"""Static comparison and bounded source views for a public PR."""
from difflib import unified_diff

from src.architecture.analyze import Analysis
from src.architecture.impact import compare_analyses
from src.models import Snapshot


def changed_paths(before: Snapshot, after: Snapshot) -> list[dict]:
    old = {f.path: f.text for f in before.files}
    new = {f.path: f.text for f in after.files}
    return [
        {"path": path, "status": "added" if path not in old else "removed" if path not in new else "modified"}
        for path in sorted(old.keys() | new.keys()) if old.get(path) != new.get(path)
    ]


def _partial_routes(host: str, old: Analysis, new: Analysis) -> list[dict]:
    """A known suffix under a runtime prefix is evidence, never a resolved endpoint."""
    def key(r):
        return r["method"], r["route"], r["function"], r["path"]
    existing = {key(r) for r in old.routes if r["dynamic"]}
    return [dict(r, service=host, partial=True) for r in new.routes
            if r["dynamic"] and key(r) not in existing]


def review_routes(host: str, old: Analysis, new: Analysis, peers: dict[str, Analysis]) -> dict:
    report = compare_analyses({host: old, **peers}, {host: new, **peers})
    for side in ("before", "after"):
        summary = report[side]
        summary["route_count"] = len(summary.pop("routes"))
        del summary["calls"]
    report["partial_added"] = _partial_routes(host, old, new)
    report["partial_removed"] = _partial_routes(host, new, old)
    return report


def file_diff(before: Snapshot, after: Snapshot, path: str) -> dict:
    """Compare only the requested file, with bounded work on repetitive inputs."""
    def source(snapshot):
        return next((f.text for f in snapshot.files if f.path == path), None)

    old, new = source(before), source(after)
    if old is None and new is None:
        raise ValueError("File is outside the indexed sources.")
    left, right = (text.splitlines(keepends=True) if text else [] for text in (old, new))
    if len(left) * len(right) > 25_000_000:
        return {"lines": [], "truncated": True}
    lines = []
    for i, line in enumerate(unified_diff(left, right, n=3)):
        if i < 2:
            continue
        if len(lines) >= 500 or len(line) > 4000:
            return {"lines": lines, "truncated": True}
        lines.append(line.rstrip("\r\n"))
    return {"lines": lines, "truncated": False}
