"""Bounded in-memory source snapshots shared by the map and source inspector."""
from collections import OrderedDict
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from src.api.schemas import Question, RequestBody
from src.architecture.analyze import Analysis, analyze
from src.architecture.graph import Anchor, Graph
from src.architecture.retrieval import GraphIndex
from src.ingestion.repository_loader import GITHUB, load_repository
from src.models import Snapshot
from src.settings import ROOT

DEMO = ("orders", "payments", "inventory", "accounts")


class Scan(RequestBody):
    source: str = Field(min_length=1, max_length=1024)
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")


class Member(RequestBody):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    host: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,252}(:[0-9]{1,5})?$")


class Workspace(RequestBody):
    services: list[Member] = Field(min_length=1, max_length=8)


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


@dataclass
class Entry:
    snapshot: Snapshot
    analysis: Analysis


def architecture_api(settings, provider):
    router = APIRouter(prefix="/architecture")
    entries: OrderedDict[str, Entry] = OrderedDict()
    lock = Lock()
    capacity = BoundedSemaphore(3)
    indexes: OrderedDict[tuple, GraphIndex] = OrderedDict()
    build_lock = Lock()
    generation = BoundedSemaphore(2)

    def get_entry(key):
        with lock:
            if key not in entries:
                raise HTTPException(404, "Snapshot expired. Reload the workspace to scan again.")
            entries.move_to_end(key)
            return entries[key]

    @router.post("/scan")
    def scan(body: Scan):
        """Load a public repository or one of the bundled shop examples."""
        demo = body.source.removeprefix("example:")
        if body.source.startswith("example:") and demo in DEMO:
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
                snapshot = load_repository(source, body.revision)
                analysis = analyze(snapshot)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            key = uuid4().hex
            with lock:
                entries[key] = Entry(snapshot, analysis)
                while len(entries) > 24:
                    entries.popitem(last=False)
        return {"id": key, "name": name, "source": snapshot.source if snapshot.commit else body.source,
                "commit": snapshot.commit, "files": [f.path for f in snapshot.files],
                "skipped": snapshot.skipped, "warnings": analysis.warnings,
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

    @router.get("/{key}/file")
    def read_file(key: str, path: str):
        for file in get_entry(key).snapshot.files:
            if file.path == path:
                return {"text": file.text}
        raise HTTPException(404, "File is outside this snapshot.")

    return router
