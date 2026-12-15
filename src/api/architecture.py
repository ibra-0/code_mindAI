"""Bounded in-memory source snapshots shared by the map and source inspector."""
from collections import OrderedDict
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from src.api.schemas import RequestBody
from src.architecture.analyze import Analysis, analyze, connect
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


@dataclass
class Entry:
    snapshot: Snapshot
    analysis: Analysis


def architecture_api():
    router = APIRouter(prefix="/architecture")
    entries: OrderedDict[str, Entry] = OrderedDict()
    lock = Lock()
    capacity = BoundedSemaphore(3)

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

    @router.post("/map")
    def build_map(body: Workspace):
        """Match HTTP call sites to routes across just the selected snapshots."""
        services = [(item.host, get_entry(item.id).analysis) for item in body.services]
        edges, unresolved = connect(services)
        return {"edges": edges, "unresolved": unresolved}

    @router.get("/{key}/file")
    def read_file(key: str, path: str):
        for file in get_entry(key).snapshot.files:
            if file.path == path:
                return {"text": file.text}
        raise HTTPException(404, "File is outside this snapshot.")

    return router
