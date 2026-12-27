"""Run the frozen PR30 benchmark without passing labels to prediction modes."""

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter

MODES = ("diff", "static", "graph_ai")
AI_MODES = {"diff", "graph_ai"}
GROUPS = ("breaking", "compatible", "ambiguous")
OLLAMA_URL = "http://127.0.0.1:11439"
MODEL = "qwen2.5-coder:1.5b"
DIRECT = ("method", "route", "service")
CLAIM_PATTERNS = {
    "method": r"^[A-Z]{1,16}$",
    "route": r"^/[a-zA-Z0-9_./~%:{}+-]{0,255}$",
    "service": r"^[a-z0-9][a-z0-9_.-]{0,62}$",
}


def strict_object(**properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


DIFF_SCHEMA = strict_object(
    answer=strict_object(direct={
        "type": "array", "maxItems": 20,
        "items": strict_object(**{
            name: {"type": "string", "pattern": pattern}
            for name, pattern in CLAIM_PATTERNS.items()
        }),
    }),
    abstain={"type": "boolean"},
    citations={"type": "array", "maxItems": 0, "items": {"type": "string"}},
)


def load_cases(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("SHA-256 mismatch")
    cases = json.loads(raw)
    if not isinstance(cases, list) or len(cases) != 30:
        raise ValueError("Expected 30 cases")
    if {c["id"] for c in cases} != {f"R{i:02}" for i in range(1, 31)}:
        raise ValueError("Invalid case IDs")
    if Counter(c["group"] for c in cases) != {group: 10 for group in GROUPS}:
        raise ValueError("Invalid groups")
    for case in cases:
        data, expected = case["input"], case["expected"]
        if not isinstance(data, dict) or set(data) != {"host", "before", "after", "peers"}:
            raise ValueError("Invalid input")
        if expected["abstain"] is not (case["group"] == "ambiguous"):
            raise ValueError("Invalid abstention label")
        targets(expected)
    return cases


def targets(result):
    if not isinstance(result["direct"], list) or not isinstance(result["indirect"], list):
        raise ValueError("Invalid target lists")
    direct = {tuple(item[key] for key in DIRECT) for item in result["direct"]}
    indirect = set(result["indirect"])
    if not all(isinstance(x, str) for triple in direct for x in triple) or not all(
        isinstance(x, str) for x in indirect
    ):
        raise ValueError("Invalid target")
    return direct, indirect


def local_provider():
    import httpx
    from src.generation.llm_provider import HTTPProvider
    from src.settings import Settings

    provider = HTTPProvider(Settings(provider="ollama", llm_url=OLLAMA_URL, llm_model=MODEL))
    # Never route local benchmark inputs via an environment proxy.
    provider.client.close()
    provider.client = httpx.Client(timeout=120, trust_env=False)
    return provider


def diff_reply(content):
    from src.generation.llm_provider import ModelReply

    value = json.loads(content)
    if (not isinstance(value, dict) or value.keys() != {"answer", "abstain", "citations"}
            or type(value["abstain"]) is not bool or value["citations"] != []):
        raise ValueError("Invalid diff envelope")
    answer = value["answer"]
    if not isinstance(answer, dict) or answer.keys() != {"direct"}:
        raise ValueError("Invalid diff answer")
    claims = answer["direct"]
    if not isinstance(claims, list) or len(claims) > 20:
        raise ValueError("Invalid diff claims")
    for claim in claims:
        if (not isinstance(claim, dict) or claim.keys() != CLAIM_PATTERNS.keys()
                or not all(isinstance(claim[k], str) and re.fullmatch(pattern, claim[k])
                           for k, pattern in CLAIM_PATTERNS.items())):
            raise ValueError("Invalid diff claim")
    # Leave contradictions and duplicates intact for the mode to adjudicate.
    return ModelReply(json.dumps(answer, separators=(",", ":")), value["abstain"], ())


class NativeDiffProvider:
    def __init__(self, provider):
        self.client = provider.client
        self.settings = provider.settings

    def generate(self, messages):
        import httpx
        from src.generation.llm_provider import ProviderError

        system, user = messages
        old = "a string containing JSON of the form"
        if system["role"] != "system" or user["role"] != "user" or old not in system["content"]:
            raise ProviderError("Unexpected diff prompt.")
        prompt = system["content"].replace(old, "an object of the form")
        settings = self.settings
        payload = {
            "model": MODEL, "stream": False, "format": DIFF_SCHEMA,
            "messages": [dict(system, content=prompt), user],
            "options": {"temperature": settings.temperature, "seed": settings.seed,
                        "num_predict": settings.max_tokens, "num_ctx": settings.context_window},
        }
        try:
            response = self.client.post(OLLAMA_URL + "/api/chat", json=payload)
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict) or "error" in body or body.get("done", True) is not True:
                raise ValueError
            return diff_reply(body["message"]["content"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError):
            raise ProviderError("Invalid local diff response.") from None


def unavailable():
    return dict(status="unavailable", direct=[], indirect=[], abstain=False, findings=[],
                invalid_evidence=0, model_calls=0, tokens=None, cost_usd=None)


def normalize(result):
    status = result["status"]
    if status not in ("ready", "partial", "offline", "insufficient", "unavailable"):
        raise ValueError("Invalid status")
    prediction = unavailable()
    prediction["status"] = status
    for key in ("invalid_evidence", "model_calls", "tokens", "cost_usd"):
        value = result[key]
        if value is None and key in ("tokens", "cost_usd"):
            continue
        if type(value) is not int and not (key == "cost_usd" and type(value) is float):
            raise ValueError("Invalid usage")
        if value < 0 or not math.isfinite(value):
            raise ValueError("Invalid usage")
        prediction[key] = value
    if status == "unavailable":
        return prediction
    if type(result["abstain"]) is not bool or not isinstance(result["findings"], list):
        raise ValueError("Invalid prediction")
    direct, indirect = targets(result)
    prediction.update(
        direct=[dict(zip(DIRECT, key)) for key in sorted(direct)],
        indirect=sorted(indirect),
        abstain=result["abstain"],
    )
    for finding in result["findings"]:
        item = {key: finding[key] for key in ("section", "text", "origin")}
        item["sources"] = [
            {key: source[key] for key in ("service", "side", "path", "line", "end", "commit")}
            for source in finding["sources"]
        ]
        prediction["findings"].append(item)
    json.dumps(prediction, allow_nan=False)
    return prediction


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def micro(pairs):
    hits = predicted = expected = 0
    for actual, gold in pairs:
        hits += len(actual & gold)
        predicted += len(actual)
        expected += len(gold)
    return {"tp": hits, "fp": predicted - hits, "fn": expected - hits,
            "precision": ratio(hits, predicted), "recall": ratio(hits, expected)}


def summarize(rows):
    predictions = [row["prediction"] for row in rows]
    pairs = [(targets(row["prediction"]), targets(row["expected"])) for row in rows]
    compatible = [r["prediction"] for r in rows if r["group"] == "compatible"]
    ambiguous = [r["prediction"] for r in rows if r["group"] == "ambiguous"]
    warm = sorted(r["elapsed_ms"] for r in rows[1:])

    def percentile(q):
        return warm[math.ceil(len(warm) * q) - 1] if warm else None

    metrics = {
        "cases": len(rows),
        "failed_calls": sum(p["status"] == "unavailable" for p in predictions),
        "direct": micro((p[0], e[0]) for p, e in pairs),
        "indirect": micro((p[1], e[1]) for p, e in pairs),
        "compatible_false_alarms": sum(bool(p["direct"] or p["indirect"]) for p in compatible),
        "ambiguous_abstention": ratio(
            sum(p["abstain"] is True and not p["direct"] and not p["indirect"] for p in ambiguous),
            len(ambiguous),
        ),
        "cold_ms": rows[0]["elapsed_ms"],
        "p50_ms": percentile(0.50),
        "p95_ms": percentile(0.95),
        "model_calls": sum(p["model_calls"] for p in predictions),
        "invalid_evidence": sum(p["invalid_evidence"] for p in predictions),
    }
    for key in ("tokens", "cost_usd"):
        known = [p[key] for p in predictions if p[key] is not None]
        metrics[f"unknown_{key}"] = len(rows) - len(known)
        metrics[key] = sum(known) if len(known) == len(rows) else None
    return metrics


def checkpoint(output, report):
    file = NamedTemporaryFile(dir=output.parent, mode="w", encoding="utf-8", delete=False)
    path = Path(file.name)
    try:
        with file:
            json.dump(report, file, allow_nan=False)
        path.replace(output)
    finally:
        path.unlink(missing_ok=True)


def predict_case(data, mode, provider):
    from evaluation.pr30.modes import predict

    return predict(data, mode, provider)


def evaluate(args, cases, predict):
    report = {"sha256": args.sha256, "rows": [], "summary": {}}
    if "diff" in args.modes:
        report["metadata"] = {"diff_transport": args.diff_transport}
    for mode in args.modes:
        provider = None
        rows = []
        try:
            for case in cases:
                data = deepcopy(case["input"])
                start = perf_counter()
                try:
                    if mode in AI_MODES and provider is None:
                        provider = local_provider()
                        if mode == "diff" and args.diff_transport == "v1.1":
                            provider = NativeDiffProvider(provider)
                    result = predict(data, mode, provider)
                    elapsed = perf_counter() - start
                    prediction = normalize(result)
                except Exception:
                    elapsed = perf_counter() - start
                    prediction = unavailable()
                row = {"id": case["id"], "group": case["group"], "mode": mode,
                       "elapsed_ms": elapsed * 1000, "prediction": prediction,
                       "expected": case["expected"]}
                rows.append(row)
                report["rows"].append(row)
                report["summary"][mode] = summarize(rows)
                checkpoint(args.output, report)
        finally:
            if provider is not None:
                provider.client.close()
    return int(any(m["failed_calls"] for m in report["summary"].values()))


def main(argv=None, *, predict=predict_case):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--modes", required=True, choices=MODES, nargs="+")
    parser.add_argument("--ollama-url")
    parser.add_argument("--model")
    parser.add_argument("--diff-transport", choices=("v1", "v1.1"), default="v1.1")
    args = parser.parse_args(argv)
    args.sha256 = args.sha256.lower()
    if len(set(args.modes)) != len(args.modes):
        parser.error("Duplicate mode")
    if AI_MODES.intersection(args.modes) and (args.ollama_url, args.model) != (OLLAMA_URL, MODEL):
        parser.error(f"diff and graph_ai require --ollama-url {OLLAMA_URL} --model {MODEL}")
    try:
        if args.output.resolve() == args.cases.resolve():
            parser.error("Output must not replace cases")
        cases = load_cases(args.cases, args.sha256)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        parser.error("Check the cases file, SHA-256 and PR30 v1 schema")
    try:
        return evaluate(args, cases, predict)
    except KeyboardInterrupt:
        return 130
    except Exception:
        print("PR30 runner failed. Check mode dependencies and output path.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
