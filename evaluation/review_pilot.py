"""Synthetic offline Shop smoke checks, not a held-out evaluation."""
import json
import re
from math import ceil, isfinite
from statistics import median
from time import perf_counter

from src.architecture.analyze import analyze
from src.architecture.pr_review import changed_paths, review_routes
from src.architecture.shop_impact import SHOP, shop_report
from src.generation.llm_provider import ModelReply, ProviderError
from src.models import Snapshot, SourceFile

USERS = ("/v1/users/{user_id}", "payments")
LIMITS = ("/v1/limits/{user_id}", "inventory")
EXPECTED = {
    "rename": {USERS}, "alias": set(), "prefix": {USERS, LIMITS},
    "unknown": set(), "shift": set(), "baseline": set(),
    "provider_error": {USERS}, "unsupported": {USERS},
}
FAULTS = ("provider_error", "unsupported")


class FakeProvider:
    def __init__(self, case):
        self.case = case
        self.calls = 0

    def generate(self, messages):
        self.calls += 1
        if self.case == "provider_error":
            raise ProviderError("Simulated failure")
        return ModelReply("The endpoint changed.", False, ("E999",))


def _snapshot(service, files, commit):
    sources = tuple(SourceFile(path, text) for path, text in files.items())
    size = sum(len(f.text.encode()) for f in sources)
    return Snapshot(f"https://github.com/shop/{service}", commit, sources, size, 0)


def inputs(case):
    shop = shop_report("rename" if case in FAULTS else case)
    host = shop["diff"]["service"] if shop["diff"] else "accounts"
    original = shop["before"]["files"]
    before = _snapshot(host, original[host], "a" * 40)
    after = _snapshot(host, shop["after"]["files"][host], "b" * 40)
    peers = {name: _snapshot(name, original[name], f"{i:040x}")
             for i, name in enumerate(SHOP, 1) if name != host}
    report = review_routes(host, analyze(before), analyze(after),
                           {name: analyze(peer) for name, peer in peers.items()})
    for side, snap in (("before", before), ("after", after)):
        report[side].update(id=side, source=snap.source, commit=snap.commit,
                            indexed=len(snap.files), skipped=snap.skipped)
    pinned = {name: dict(id=name, source=s.source, commit=s.commit) for name, s in peers.items()}
    files = changed_paths(before, after)
    pr = dict(slug=f"shop/{host}", number=1, url=f"{before.source}/pull/1", title=case,
              base_sha=before.commit, merge_base=before.commit, head_sha=after.commit,
              changed_files=len(files), additions=0, deletions=0)
    report.update(host=host, peers=pinned, files=files, pr=pr, review_id=case,
                  review_provider="fake" if case in FAULTS else "extractive")
    return before, after, report, peers


def _valid(address, sources):
    snap = sources.get((address["service"], address["side"]))
    if not snap or address["commit"] != snap.commit:
        return False
    start, end = address["line"], address["end"]
    return (type(start) is int and type(end) is int and
            any(f.path == address["path"] and 1 <= start <= end <= len(f.text.splitlines())
                for f in snap.files))


def _anchor(address):
    return address["service"], address["path"], address["line"]


def _score(case, result, before, after, report, peers, calls):
    host = report["host"]
    sources = {(host, "before"): before, (host, "after"): after}
    sources.update({(name, "after"): snap for name, snap in peers.items()})
    evidence = result["evidence"]
    valid = {key for key, addr in evidence.items()
             if isinstance(key, str) and key and _valid(addr, sources)}
    invalid = len(evidence) - len(valid)
    checked = 0
    risks = []
    errors = []
    for section in ("changes", "risks", "tests"):
        if not isinstance(result[section], list):
            errors.append("invalid section")
            continue
        for item in result[section]:
            labels = item["citations"]
            if not isinstance(labels, list) or not labels or not valid.issuperset(labels):
                invalid += 1
                continue
            checked += 1
            if item["origin"] != "static":
                errors.append("unexpected generation")
            if section == "risks":
                risks.append({(evidence[key]["side"], _anchor(evidence[key])) for key in labels})

    direct = {
        (route["route"], call["service"]): {("before", _anchor(route)), ("after", _anchor(call))}
        for route in report["removed"] for call in route["callers"] if call["depth"] == 1
    }
    expected = EXPECTED[case]
    found = set()
    for risk in risks:
        matches = [pair for pair, anchors in direct.items() if anchors <= risk]
        if len(matches) == 1 and matches[0] in expected:
            found.add(matches[0])
    missing = len(expected - found)
    false_alarms = len(risks) - len(found)
    if direct.keys() != expected:
        errors.append("direct callers")
    if missing or false_alarms:
        errors.append("risk pairs")
    if invalid:
        errors.append("invalid evidence")
    trace = result["trace"]
    for key in ("checked", "rejected", "elapsed_ms", "model_calls"):
        if type(trace[key]) is not int or trace[key] < 0:
            errors.append("trace counts")
            break
    for key in ("plan", "limitations"):
        if not isinstance(trace[key], list) or not all(isinstance(v, str) for v in trace[key]):
            errors.append("trace lists")
            break
    if any(not note.strip() or len(note) > 200 or
           re.search(r"[/\\\n\r]|Traceback|ProviderError|Simulated failure|\.py\b", note)
           for note in trace["limitations"]):
        errors.append("unsafe limitations")
    cost = trace["cost_usd"]
    if cost is not None and (type(cost) not in (int, float) or not isfinite(cost) or cost < 0):
        errors.append("cost")
    if trace["checked"] != checked or trace["model_calls"] != calls:
        errors.append("trace mismatch")
    if case in FAULTS and not calls:
        errors.append("fault not exercised")
    if case == "unsupported":
        if trace["rejected"] < 1:
            errors.append("missing rejection")
        if "E999" in evidence:
            errors.append("unsupported citation")
    if not {"status", "sampled", "total", "partial"} <= result.keys():
        errors.append("review keys")
    return dict(missing=missing, false_alarms=false_alarms, invalid_evidence=invalid, errors=errors)


def run_pilot(review):
    rows = []
    for case in EXPECTED:
        provider = FakeProvider(case) if case in FAULTS else None
        row = dict(case=case, errors=["fixture failed"])
        try:
            args = inputs(case)
            row["errors"] = ["review failed"]
            start = perf_counter()
            try:
                result = review(*args, 12000, provider)
            finally:
                row["latency_ms"] = (perf_counter() - start) * 1000
            row["errors"] = ["invalid response"]
            row.update(_score(case, result, *args, provider.calls if provider else 0))
        except Exception:
            # Keep the stage label, never emit provider messages or repository data.
            pass
        row.update(passed=not row["errors"], model_calls=provider.calls if provider else 0)
        rows.append(row)
    times = sorted(row["latency_ms"] for row in rows if "latency_ms" in row)
    return dict(synthetic=True, passed=all(row["passed"] for row in rows), cases=rows,
                median_ms=median(times) if times else None,
                p95_ms=times[ceil(.95 * len(times)) - 1] if times else None,
                model_calls=sum(row["model_calls"] for row in rows), cost_usd=None)


def main(review=None):
    if review is None:
        try:
            from src.architecture.review_pipeline import run_review as review
        except ImportError:
            print(json.dumps({"passed": False, "error": "Review pipeline unavailable"}))
            return 2
    summary = run_pilot(review)
    print(json.dumps(summary, indent=2))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
