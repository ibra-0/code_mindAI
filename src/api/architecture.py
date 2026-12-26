"""Bounded in-memory source snapshots shared by the map and source inspector."""
from collections import OrderedDict
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from src.api.classifier import check, classifier
from src.api.schemas import Question, RequestBody
from src.architecture.analyze import Analysis, analyze
from src.architecture.graph import Anchor, Graph
from src.architecture.overview import workflows
from src.architecture.pr_review import changed_paths, file_diff, review_routes
from src.architecture.review_evidence import collect_evidence
from src.architecture.retrieval import GraphIndex
from src.architecture.shop_impact import EDITS, SHOP, shop_report
from src.generation.llm_provider import ProviderError
from src.generation.pr_agent import generate_review
from src.generation.rag_pipeline import answer_from_hits
from src.ingestion.github_pr import parse_pull_url, read_pull_request
from src.ingestion.repository_loader import GITHUB, load_repository
from src.models import Snapshot
from src.retrieval.context import expand_short_files
from src.retrieval.index import RepositoryIndex
from src.retrieval.lexical_reranker import LexicalReranker
from src.settings import ROOT


class Scan(RequestBody):
    source: str = Field(min_length=1, max_length=1024)
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")


class Member(RequestBody):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    host: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,252}(:[0-9]{1,5})?$")


class Workspace(RequestBody):
    services: list[Member] = Field(min_length=1, max_length=8)


class PullReview(RequestBody):
    url: str = Field(min_length=1, max_length=1024)
    services: list[Member] = Field(default_factory=list, max_length=8)


class AgentReview(RequestBody):
    review_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Location(RequestBody):
    repo: int = Field(ge=0, lt=8)
    path: str = Field(min_length=1)
    line: int = Field(default=1, ge=1)
    route: int | None = Field(default=None, ge=0)


class Trail(Workspace):
    anchor: Location
    impact: bool = False


class Explain(Workspace):
    edge: int | None = Field(default=None, ge=0)
    anchor: Location | None = None


class Ask(Workspace):
    question: Question


class SingleAsk(RequestBody):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    question: Question


class RankedAsk(SingleAsk):
    expand: bool = False


class CheckedAsk(SingleAsk):
    strict: bool = False


@dataclass
class Entry:
    snapshot: Snapshot
    analysis: Analysis


def architecture_api(settings, provider, embeddings):
    router = APIRouter(prefix="/architecture")
    entries: OrderedDict[str, Entry] = OrderedDict()
    pulls: OrderedDict[str, dict] = OrderedDict()
    lock = Lock()
    capacity = BoundedSemaphore(3)
    indexes: OrderedDict[tuple, GraphIndex] = OrderedDict()
    dense_indexes: OrderedDict[str, RepositoryIndex] = OrderedDict()
    dense_lock = Lock()
    build_lock = Lock()
    generation = BoundedSemaphore(2)

    def get_entry(key):
        with lock:
            if key not in entries:
                raise HTTPException(404, "Snapshot expired. Reload the workspace to scan again.")
            entries.move_to_end(key)
            return entries[key]

    def remember(entry):
        key = uuid4().hex
        with lock:
            entries[key] = entry
            while len(entries) > 24:
                entries.popitem(last=False)
        return key

    @router.post("/scan")
    def scan(body: Scan):
        """Load a public repository or one of the bundled shop examples."""
        demo = body.source.removeprefix("example:")
        if body.source.startswith("example:") and demo in SHOP:
            source = str(ROOT / "examples" / "shop" / demo)
            name = demo
        else:
            match = GITHUB.fullmatch(body.source)
            if not match:
                raise HTTPException(422, "Enter a public https://github.com/owner/repository URL.")
            name = match[2]
            source = body.source
        with capacity:
            try:
                snapshot = load_repository(source, body.revision, expanded=True)
                analysis = analyze(snapshot)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            key = remember(Entry(snapshot, analysis))
        return {"id": key, "name": name, "source": snapshot.source if snapshot.commit else body.source,
                "commit": snapshot.commit, "files": [f.path for f in snapshot.files],
                "workflows": workflows(snapshot), "skipped": snapshot.skipped, "warnings": analysis.warnings,
                "routes": analysis.routes, "imports": analysis.imports, "calls": len(analysis.calls)}

    def workspace(body: Workspace):
        # The order and host mapping are part of the graph, even for the same IDs.
        key = tuple((item.id, item.host) for item in body.services)
        entries_here = [get_entry(item.id) for item in body.services]
        with build_lock:
            if key not in indexes:
                graph = Graph([(item.host, entry.analysis)
                               for item, entry in zip(body.services, entries_here)])
                indexes[key] = GraphIndex(graph, [entry.snapshot for entry in entries_here], settings)
                if len(indexes) > 2:
                    indexes.popitem(last=False)
            indexes.move_to_end(key)
            return indexes[key]

    @router.get("/impact/shop/{scenario}")
    def impact_demo(scenario: str):
        """Compare the original Shop sources with a named in-memory edit."""
        if scenario not in EDITS:
            raise HTTPException(404, "Unknown Shop change.")
        with capacity:
            try:
                return shop_report(scenario)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error

    @router.post("/impact/github")
    def review_pull(body: PullReview):
        """Compare the PR's merge base and head with optional pinned workspace peers."""
        try:
            slug, _ = parse_pull_url(body.url)
            target = f"https://github.com/{slug}".lower()
            members = {m.host.lower(): get_entry(m.id) for m in body.services}
            matched = [host for host, e in members.items() if e.snapshot.source.lower() == target]
            if members and (len(matched) != 1 or len(members) != len(body.services)
                            or any(not e.snapshot.commit for e in members.values())):
                raise ValueError("Use a workspace with this public repository and unique service hosts.")
            host = matched[0] if matched else slug.split("/")[1].lower()
            peers = {h: e for h, e in members.items() if h != host}
            with capacity:
                pr, before, after = read_pull_request(body.url)
                old, new = analyze(before), analyze(after)
                report = review_routes(host, old, new, {h: e.analysis for h, e in peers.items()})
                files = changed_paths(before, after)
                for side, snapshot, analysis in (("before", before, old), ("after", after, new)):
                    report[side].update(id=remember(Entry(snapshot, analysis)), source=snapshot.source,
                                        commit=snapshot.commit, indexed=len(snapshot.files), skipped=snapshot.skipped)
                pinned = {h: dict(source=e.snapshot.source, commit=e.snapshot.commit,
                                  id=next(m.id for m in body.services if m.host.lower() == h))
                          for h, e in peers.items()}
                key = uuid4().hex
                report.update(pr=pr, host=host, peers=pinned, files=files,
                              review_id=key, review_provider=settings.provider)
                with lock:
                    pulls[key] = report
                    while len(pulls) > 12:
                        pulls.popitem(last=False)
                return report
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/impact/review")
    def agent_review(body: AgentReview):
        """Only accept a server-issued PR reference. Never accept client-supplied evidence."""
        with lock:
            report = pulls.get(body.review_id)
        if not report:
            raise HTTPException(404, "Review expired. Reopen the pull request.")
        with capacity:
            before, after = (get_entry(report[side]["id"]).snapshot for side in ("before", "after"))
            peers = {name: get_entry(peer["id"]).snapshot for name, peer in report["peers"].items()}
            sample = collect_evidence(before, after, report["host"], report, peers, settings.context_chars)
        spans = sample.pop("spans")
        with generation:
            review = generate_review(spans, provider)
        return dict(review, **sample)

    @router.get("/impact/diff")
    def review_diff(before: str, after: str, path: str):
        """Preview changes from already scanned sources without another GitHub call."""
        with capacity:
            left, right = get_entry(before), get_entry(after)
            try:
                return file_diff(left.snapshot, right.snapshot, path)
            except ValueError as error:
                raise HTTPException(404, str(error)) from error

    @router.post("/map")
    def build_map(body: Workspace):
        """Match HTTP call sites to routes across just the selected snapshots."""
        graph = workspace(body).graph
        return {"edges": graph.links[:graph.http_count], "local": graph.links[graph.http_count:],
                "unresolved": graph.unresolved, "provider": settings.provider}

    @router.post("/trail")
    def trail(body: Trail):
        """Trace outward dependencies or inspect callers upstream of a change."""
        index = workspace(body)
        if (body.anchor.repo, body.anchor.path) not in index.sources:
            raise HTTPException(422, "Select an indexed file.")
        try:
            return index.graph.trail(Anchor(**body.anchor.model_dump()), body.impact)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/explain")
    def explain(body: Explain):
        """Generate a grounded explanation for exactly one selected step."""
        anchor = Anchor(**body.anchor.model_dump()) if body.anchor else None
        try:
            with generation:
                return workspace(body).explain(provider, body.edge, anchor)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/ask")
    def ask(body: Ask):
        """Retrieve lexical seeds and their static graph neighbors before generation."""
        with generation:
            index = workspace(body)
            evidence = index.search(body.question)
            return index.describe(evidence, body.question, provider)

    @router.post("/ranked-ask")
    def ranked_ask(body: RankedAsk):
        """Opt-in code search. Classifier thresholds apply only to original Dense hits."""
        return single_repo_answer(body)

    @router.post("/checked-ask")
    def checked_ask(body: CheckedAsk):
        return single_repo_answer(body)

    def single_repo_answer(body: RankedAsk | CheckedAsk):
        checked = isinstance(body, CheckedAsk)
        entry = get_entry(body.id)
        if not settings.dense_enabled:
            raise HTTPException(422, "Enable dense indexing or use graph search.")
        bundle = classifier(settings) if checked else None
        try:
            with dense_lock:
                if body.id not in dense_indexes:
                    dense_indexes[body.id] = RepositoryIndex(entry.snapshot, settings, embeddings)
                    if len(dense_indexes) > 2:
                        dense_indexes.popitem(last=False)
                dense_indexes.move_to_end(body.id)
                index = dense_indexes[body.id]
            if checked:
                predictions, hits = check(bundle, index, body.question)
            else:
                ranker = LexicalReranker(index.methods["dense"], index.methods["bm25"])
                predictions, hits = None, ranker.search(body.question, 5)
                if body.expand:
                    hits = expand_short_files(hits, entry.snapshot)
        except (ValueError, OSError, RuntimeError) as error:
            raise HTTPException(503, "Dense index unavailable. Check MiniLM weights or use graph search.") from error
        status, answer, cited = "offline", "", {}
        if checked and body.strict and not all(predictions[k]["positive"] for k in ("answerable", "covered")):
            status = "blocked"
        elif provider:
            try:
                with generation:
                    name = entry.snapshot.source if entry.snapshot.commit else "Shop demo service"
                    result = answer_from_hits(hits, body.question, name, settings, provider)
                hits = result.included
                if result.abstained:
                    status = "insufficient"
                else:
                    answer, status = result.text, "answered"
                    cited = {c.chunk_id: c.label for c in result.citations}
            except ProviderError:
                status = "unavailable"
        reason = "Dense" if checked else "Reranked"
        sources = [dict(path=h.chunk.path, line=h.chunk.start_line, end=h.chunk.end_line,
                        label=cited.get(h.chunk.id), reason=f"{reason} match {h.rank}") for h in hits]
        return dict(predictions=predictions, status=status, answer=answer, sources=sources)

    @router.get("/{key}/file")
    def read_file(key: str, path: str):
        for file in get_entry(key).snapshot.files:
            if file.path == path:
                return {"text": file.text}
        raise HTTPException(404, "File is outside this snapshot.")

    return router
