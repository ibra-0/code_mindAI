from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.api.architecture import architecture_api
from src.api.schemas import AnswerabilityRequest, AskRequest, IngestRequest, RepositoryStatus, SearchRequest
from src.embeddings.embedding_model import EmbeddingModel
from src.generation.llm_provider import ProviderError, make_provider
from src.generation.rag_pipeline import answer_question
from src.ingestion.repository_loader import GITHUB, load_repository
from src.models import Answer, Hit, Turn
from src.retrieval.answerability import DEPTH, features, predict, retrieve
from src.retrieval.index import RepositoryIndex
from src.settings import ROOT, Settings, load_settings

logger = logging.getLogger(__name__)


@dataclass
class Session:
    turns: tuple[Turn, ...] = ()
    lock: Lock = field(default_factory=Lock)


@dataclass
class Job:
    status: RepositoryStatus
    index: RepositoryIndex | None = None
    sessions: dict[str, Session] = field(default_factory=dict)


@dataclass
class SearchResponse:
    results: list[Hit]
    elapsed_ms: float


@dataclass
class AskResponse:
    session_id: str
    answer: Answer


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Code MindAI", version="1.0.0", description="Source-grounded repository Q&A.")
    workspace = ROOT / "app" / "workspace"
    app.mount("/workspace", StaticFiles(directory=workspace), name="workspace")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(workspace / "index.html")

    jobs: dict[str, Job] = {}
    lock = Lock()
    worker = Lock()
    embeddings = EmbeddingModel(settings)
    provider = make_provider(settings)
    app.include_router(architecture_api(settings, provider))

    def get_job(repo_id: str) -> Job:
        with lock:
            if repo_id not in jobs:
                raise HTTPException(404, "Unknown repository ID. Index a repository first.")
            return jobs[repo_id]

    def get_index(repo_id: str, method: str) -> tuple[Job, RepositoryIndex]:
        job = get_job(repo_id)
        with lock:
            index = job.index
            if index is None:
                raise HTTPException(409, "Repository index is unavailable. Check the indexing status.")
            if method not in index.methods:
                raise HTTPException(422, "This retrieval method is disabled for the index.")
        return job, index

    def update(job: Job, **changes):
        with lock:
            job.status = job.status.model_copy(update=changes)

    def build(job: Job, source: str, revision: str | None):
        with worker:
            update(job, state="indexing", stage="reading source")
            try:
                snapshot = load_repository(source, revision)
                update(job, commit=snapshot.commit, files=len(snapshot.files), skipped=snapshot.skipped,
                       source_bytes=snapshot.source_bytes)
                index = RepositoryIndex(snapshot, settings, embeddings, lambda stage: update(job, stage=stage))
                with lock:
                    job.index = index
                    job.status = job.status.model_copy(update={
                        "state": "ready", "stage": "ready", "chunks": len(index.chunks),
                        "methods": list(index.methods),
                    })
            except ValueError as error:
                update(job, state="failed", stage="failed", error=str(error))
            except Exception:
                logger.exception("Indexing failed")
                update(job, state="failed", stage="failed",
                       error="Indexing failed. Check Git, model availability and server logs.")

    @app.get("/health")
    def health():
        return {"status": "ok", "provider": settings.provider, "dense_enabled": settings.dense_enabled,
                "local_paths_enabled": settings.local_root is not None}

    @app.post("/repositories", status_code=202, response_model=RepositoryStatus)
    def ingest(body: IngestRequest, tasks: BackgroundTasks):
        """Queue a public GitHub snapshot or a directory within the configured local root."""
        source = body.source
        if not GITHUB.fullmatch(source):
            if "://" in source:
                raise HTTPException(422, "Use https://github.com/owner/repository.")
            if settings.local_root is None:
                raise HTTPException(403, "Local paths require CODE_MIND_AI_LOCAL_ROOT on the server.")
            try:
                path = Path(source).expanduser()
                if not path.is_absolute():
                    path = settings.local_root / path
                path = path.resolve()
            except (OSError, ValueError) as error:
                raise HTTPException(422, "The local source path is invalid.") from error
            if not path.is_relative_to(settings.local_root):
                raise HTTPException(403, "The path is outside the allowed local source root.")
            source = str(path)
        status = RepositoryStatus(id=uuid4().hex, source=source, state="pending", stage="queued")
        with lock:
            if len(jobs) >= 12:
                failed = next((key for key, old in jobs.items() if old.status.state == "failed"), None)
                if failed is None:
                    raise HTTPException(429, "This demo has 12 repository slots. Restart the server to clear them.")
                del jobs[failed]
            job = jobs[status.id] = Job(status)
        tasks.add_task(build, job, source, body.revision)
        return status

    @app.get("/repositories/{repo_id}", response_model=RepositoryStatus)
    @app.get("/repositories/{repo_id}/status", response_model=RepositoryStatus)
    def metadata(repo_id: str):
        """Return repository metadata and indexing progress."""
        return get_job(repo_id).status

    @app.post("/repositories/{repo_id}/search", response_model=SearchResponse)
    def search(repo_id: str, body: SearchRequest):
        """Retrieve ranked source chunks without calling a language model."""
        _, index = get_index(repo_id, body.method)
        start = perf_counter()
        return SearchResponse(index.methods[body.method].search(body.question, body.top_k), (perf_counter() - start) * 1000)

    @app.post("/repositories/{repo_id}/answerability")
    def answerability(repo_id: str, body: AnswerabilityRequest):
        """Estimate repository answerability and dense top-five span coverage. Advisory scores only."""
        _, index = get_index(repo_id, "dense")
        path = ROOT / "results" / "answerability" / "classifier.json"
        if not path.is_file():
            raise HTTPException(503, "Missing classifier. Run python -m evaluation.train_answerability.")
        bundle = json.loads(path.read_text())
        keys = ("chunk_size", "overlap", "embedding_model", "embedding_revision")
        if (any(bundle[key] != getattr(settings, key) for key in keys)
                or bundle["depth"] != DEPTH or bundle["features"] != list(features("", [], []))):
            raise HTTPException(409, "The index settings or features differ from classifier training.")
        values, hits = retrieve(index, body.question)
        return {"predictions": predict(bundle, values), "calibrated": False,
                "dense_hits": [{"path": h.chunk.path, "start_line": h.chunk.start_line,
                                "end_line": h.chunk.end_line} for h in hits]}

    @app.post("/repositories/{repo_id}/ask", response_model=AskResponse)
    def ask(repo_id: str, body: AskRequest):
        """Answer a question and append the turn to a repository-specific session."""
        job, index = get_index(repo_id, body.method)
        session_id = body.session_id or uuid4().hex
        with lock:
            session = job.sessions.get(session_id)
            if session is None:
                if body.session_id:
                    raise HTTPException(404, "Unknown session for this repository.")
                if len(job.sessions) >= 100:
                    raise HTTPException(429, "This repository has reached the demo session limit.")
                session = job.sessions[session_id] = Session()
        try:
            with session.lock:
                answer = answer_question(index, body.question, body.method, body.top_k, settings, provider, session.turns)
                session.turns = (*session.turns, Turn(body.question, answer.text))[-8:]
        except ProviderError as error:
            if body.session_id is None:
                with lock:
                    job.sessions.pop(session_id, None)
            raise HTTPException(502, str(error)) from error
        return AskResponse(session_id, answer)

    return app


app = create_app()
