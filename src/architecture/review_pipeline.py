"""Plan a bounded review and verify source addresses, not the truth of claims."""
from time import perf_counter_ns

import httpx

from src.architecture.review_evidence import collect_evidence
from src.generation.llm_provider import LLMProvider, ProviderError
from src.generation.pr_agent import DELETE_FILTER, QUESTIONS, generate_review
from src.models import Snapshot


def _plan(report):
    checks = []
    planned = report.copy()
    if report["removed"] or report["added"]:
        checks.append("Compare route contracts")
        if any(route.get("callers") for route in report["removed"]):
            checks.append("Check affected callers")
            # Spend the limited route slots and primary model focus on callers first.
            planned["removed"] = sorted(report["removed"], key=lambda r: not r.get("callers"))
    if report["partial_removed"] or report["partial_added"]:
        checks.append("Compare partial route suffixes")
    if not checks and report["files"]:
        checks.append("Compare diff hunks")
    return checks, planned


class _Meter:
    def __init__(self, provider):
        self.provider = provider
        self.calls = self.candidates = self.abstentions = 0

    def generate(self, messages):
        self.calls += 1
        try:
            reply = self.provider.generate(messages)
        except (TimeoutError, httpx.TimeoutException) as error:
            raise ProviderError("Model timed out.") from error
        if reply.abstain:
            self.abstentions += 1
        else:
            self.candidates += 1
        return reply


def _addresses(spans, before, after, report, peers):
    host = report["host"]
    sources = {}

    def register(service, side, snapshot, pin):
        if (snapshot.commit and pin.get("commit") == snapshot.commit
                and pin.get("source", snapshot.source) == snapshot.source):
            sources[service, side] = snapshot

    register(host, "before", before, report["before"])
    register(host, "after", after, report["after"])
    for name, snapshot in peers.items():
        if name != host:
            pin = report["peers"].get(name, {}) if "peers" in report else {"commit": snapshot.commit}
            register(name, "after", snapshot, pin)

    issued = {}
    lengths = {}
    for span in spans:
        snap = sources.get((span["service"], span["side"]))
        if not snap or snap.commit != span["commit"]:
            continue
        key = span["service"], span["side"], span["path"]
        if key not in lengths:
            source = next((f for f in snap.files if f.path == span["path"]), None)
            if source is None:
                continue
            text = source.text.replace("\r\n", "\n").replace("\r", "\n")
            lengths[key] = text.count("\n") + int(bool(text) and not text.endswith("\n"))
        start, end = span["line"], span["end"]
        if not (type(start) is int and type(end) is int and 1 <= start <= end <= lengths[key]):
            continue
        address = {k: span[k] for k in ("service", "side", "commit", "path", "line", "end")}
        issued[span["id"]] = address
        # Static deletion checks cite a single line inside the issued excerpt.
        match = DELETE_FILTER.search(span["text"])
        if match and span["side"] == "after":
            line = start + span["text"][:match.start(1)].count("\n")
            if line <= end:
                issued[span["id"] + "-filter"] = dict(address, line=line, end=line)
    return issued


def _verify(review, issued):
    def valid(label):
        if not isinstance(label, str) or label not in issued:
            return False
        site = review["evidence"].get(label)
        return site == issued[label] and type(site["line"]) is int and type(site["end"]) is int

    evidence = {}
    checked = rejected = 0
    for section in QUESTIONS:
        kept = []
        for item in review[section]:
            labels = item.get("citations")
            if not isinstance(labels, list) or not labels or not all(map(valid, labels)):
                rejected += 1
                continue
            kept.append(item)
            evidence.update((label, issued[label]) for label in labels)
            checked += 1
        review[section] = kept
    review["evidence"] = evidence
    if rejected and review["status"] in ("ready", "partial"):
        review["status"] = "partial" if checked else "insufficient"
    return checked, rejected


def run_review(before: Snapshot, after: Snapshot, report: dict, peers: dict[str, Snapshot],
               budget: int, provider: LLMProvider | None) -> dict:
    started = perf_counter_ns()
    plan, planned = _plan(report)
    sample = collect_evidence(before, after, report["host"], planned, peers, budget)
    spans = sample.pop("spans")
    issued = _addresses(spans, before, after, report, peers)
    meter = _Meter(provider)
    review = generate_review(spans, meter if provider is not None else None)
    generated = sum(item.get("origin") == "ai" for key in QUESTIONS for item in review[key])
    checked, rejected = _verify(review, issued)
    # The agent already discards replies with unsupported text or unseen IDs.
    rejected += max(0, meter.candidates - generated)

    limits = ["Source addresses are checked, not the truth of findings."]
    if sample["partial"]:
        limits.append("Only part of the diff or caller evidence was sampled.")
    if (report.get("warnings") or before.skipped or after.skipped or any(s.skipped for s in peers.values())
            or report.get("pr", {}).get("changed_files", 0) > sample["total"]):
        limits.append("Static analysis or indexed file coverage is incomplete.")
    if report["partial_added"] or report["partial_removed"]:
        limits.append("Some route prefixes are unresolved.")
    if not spans:
        limits.append("No usable excerpts were sampled.")
    if provider is None:
        limits.append("Model offline. Static checks only.")
    if meter.calls > meter.candidates + meter.abstentions:
        limits.append("Model unavailable or timed out. Generation stopped.")
    if meter.abstentions:
        limits.append("The model abstained on some checks.")
    if rejected:
        limits.append("Unsupported findings were discarded.")
    trace = dict(plan=plan, checked=checked, rejected=rejected, limitations=limits,
                 elapsed_ms=(perf_counter_ns() - started) // 1_000_000,
                 model_calls=meter.calls, cost_usd=None)
    return dict(review, **sample, trace=trace)
