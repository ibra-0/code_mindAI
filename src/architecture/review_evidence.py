"""Collect a bounded set of source spans from the two pinned PR snapshots."""
from difflib import SequenceMatcher
import re

from src.architecture.impact import service_rounds
from src.models import Snapshot

TEST_PATH = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_|[._](test|spec)\.", re.I)
MAX_FILES = 12
MAX_SPANS = 14
MAX_LINES = 18


def collect_evidence(before: Snapshot, after: Snapshot, host: str, report: dict,
                     peers: dict[str, Snapshot], budget: int) -> dict:
    """Prefer route changes and affected calls, then sample hunks across changed paths."""
    versions = {"before": before, "after": after}
    index = {(host, side): {f.path: f.text for f in snap.files} for side, snap in versions.items()}
    for name, snap in peers.items():
        index[name, "after"] = {f.path: f.text for f in snap.files}
    spans, seen, covered = [], {}, set()
    remaining = min(12000, budget)
    partial = any(w.endswith("caller list truncated.") for w in report.get("warnings", []))
    lines_cache = {}

    def include(service, side, path, start, end, reason):
        nonlocal remaining, partial
        key = service, side, path
        if path not in index.get((service, side), {}):
            partial = True
            return
        if key not in lines_cache:
            lines_cache[key] = index[service, side][path].replace("\r\n", "\n").replace("\r", "\n").split("\n")
        lines = lines_cache[key]
        start, end = max(1, start), min(end, len(lines))
        if end - start + 1 > MAX_LINES:
            end = start + MAX_LINES - 1
            partial = True
        if reason.startswith(("added ", "removed ", "partial_", "unresolved prefix")):
            for n in range(start, end):
                if lines[n].startswith(("@", "class ", "def ", "async def ")) and n > start:
                    end = n
                    break
        while end >= start and not lines[end - 1].strip():
            end -= 1
        if end < start:
            partial = True
            return
        site = key, start, end, reason
        if site in seen:
            return seen[site]
        if len(spans) >= MAX_SPANS or remaining < 120:
            partial = True
            return
        text = "\n".join(lines[start - 1:end])
        cap = min(1700, remaining)
        if len(text) > cap:
            partial = True
            text = text[:cap]
            end = start + text.count("\n")
        remaining -= len(text)
        snap = versions[side] if service == host else peers[service]
        spans.append(dict(id=f"E{len(spans)+1}", service=service, side=side, path=path,
                          line=start, end=end, commit=snap.commit, reason=reason[:240], text=text))
        if service == host:
            covered.add(path)
        seen[site] = spans[-1]
        return spans[-1]

    routes = []
    for group in ("removed", "added", "partial_removed", "partial_added", "uncertain_removed"):
        for route in report.get(group, []):
            if len(routes) == 4:
                partial = True
                break
            routes.append((group, route))

    def anchor(group, route):
        side = "before" if group.endswith("removed") else "after"
        label = "unresolved prefix; route may remain" if group == "uncertain_removed" else group
        return include(host, side, route["path"], route["line"], route["end"] + 14,
                       f"{label} {route['method']} {route['route']}")

    sampled_services = set()

    def include_direct(route, call):
        old = anchor("removed", route)
        if old is None:
            return False
        caller = include(call["service"], "after", call["path"], call["line"], call["end"],
                         "direct caller")
        if caller is None:
            return False
        if old["id"] not in caller.setdefault("route_ids", []):
            caller["route_ids"].append(old["id"])
        sampled_services.add(call["service"])
        return True

    repeated, upstream = [], []
    for group, route in routes:
        if group == "removed":
            has_pair = False
            for call in route.get("callers", []):
                if call["depth"] != 1:
                    upstream.append(call)
                elif has_pair:
                    repeated.append((route, call))
                else:
                    has_pair = include_direct(route, call)
    repeated.sort(key=lambda pair: pair[1]["service"] in sampled_services)
    for route, call in service_rounds(repeated, lambda pair: pair[1]["service"]):
        include_direct(route, call)
    for group, route in routes:
        anchor(group, route)
    for call in upstream:
        include(call["service"], "after", call["path"], call["line"], call["end"], "upstream caller")
    files = report["files"]
    ordered = sorted(files, key=lambda f: (not TEST_PATH.search(f["path"]), f["path"] in covered,
                                           not f["path"].endswith(".py"), f["path"]))
    # Keep test-heavy PRs from crowding out the implementation.
    tests = [f for f in ordered if TEST_PATH.search(f["path"])]
    implementation = [f for f in ordered if not TEST_PATH.search(f["path"])]
    ordered = implementation[:2] + tests[:2] + implementation[2:] + tests[2:]
    hunks = []
    for change in ordered[:MAX_FILES]:
        path = change["path"]
        old, new = (index[host, side].get(path, "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
                    for side in versions)
        if len(old) * len(new) > 12_000_000:
            partial = True
            continue
        blocks = []
        for tag, i, j, k, l in SequenceMatcher(None, old, new).get_opcodes():
            if tag == "equal":
                continue
            for side, first, last in (("after", k, l), ("before", i, j)):
                lines = new if side == "after" else old
                while first < last and not lines[first].strip():
                    first += 1
                while last > first and not lines[last-1].strip():
                    last -= 1
                if first == last:
                    continue
                if last - first > MAX_LINES:
                    partial = True
                if any(s["service"] == host and s["path"] == path and s["side"] == side
                       and s["line"] <= first + 1 and s["end"] >= last for s in spans):
                    continue
                blocks.append((side, first+1, min(last, first+MAX_LINES), (i, k)))
        if blocks:
            hunks.append((path, blocks))
    for n in range(max((len(b) for _, b in hunks), default=0)):
        for path, blocks in hunks:
            if n >= len(blocks):
                continue
            side, start, end, hunk = blocks[n]
            label = "test" if TEST_PATH.search(path) else "change"
            count = len(spans)
            include(host, side, path, start, end, f"{label} {'added' if side == 'after' else 'removed'}")
            if len(spans) > count:
                spans[-1]["hunk"] = hunk
        if len(spans) == MAX_SPANS or remaining < 120:
            partial = True
            break
    sampled = sum(f["path"] in covered for f in files)
    return dict(spans=spans, sampled=sampled, total=len(files), partial=partial or sampled < len(files))
