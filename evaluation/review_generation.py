"""Verify the saved trials against the pinned source and publish the AI-assisted review."""
from collections import Counter
import csv
import json
from pathlib import Path
import re

import pandas as pd

from evaluation.data import BENCHMARK, RESULTS, parser
from src.ingestion.chunker import source_lines
from src.ingestion.repository_loader import load_repository

CONDITIONS = (("llm_only", 0), ("dense", 3), ("dense", 5), ("dense", 10),
              ("hybrid", 3), ("hybrid", 5), ("hybrid", 10))
CRITERIA = ("correctness", "completeness", "groundedness", "citation_support", "abstention")
JUDGMENTS = Path(__file__).with_name("reviews") / "student1_judgments.txt"
SPAN = r"([^\s:]+\.(?:py|js|jsx|ts|tsx|md|mdx)):(\d+)-(\d+)"
HEADER = re.compile(rf"^{SPAN}\n", re.MULTILINE)
CITATION = re.compile(SPAN)
MALFORMED = "The model did not return the requested answer and citation JSON."


def span_label(span):
    return f"{span['path']}:{span['start_line']}-{span['end_line']}"


def checked_context(context, sources):
    headers = list(HEADER.finditer(context))
    if context and (not headers or headers[0].start()):
        raise ValueError("Saved prompt evidence has no leading source header.")
    spans = []
    for i, header in enumerate(headers):
        path, first, last = header.groups()
        start, end = int(first), int(last)
        next_header = headers[i + 1].start() - 2 if i + 1 < len(headers) else len(context)
        snippet = context[header.end():next_header]
        if (path not in sources or not 1 <= start <= end <= len(sources[path])
                or snippet != "\n".join(sources[path][start - 1:end])):
            raise ValueError(f"Saved excerpt differs from pinned source at {path}:{first}-{last}.")
        spans.append(f"{path}:{first}-{last}")
    return spans


def read_judgments(path=JUDGMENTS):
    judgments = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        qid, variants, raw, rationale = line.split("|", 3)
        if not re.fullmatch(r"[012-]{5}", raw) or not rationale.strip():
            raise ValueError(f"Invalid rubric entry for {qid}.")
        for slot in variants.split(","):
            if not slot.isdigit() or not 1 <= int(slot) <= len(CONDITIONS):
                raise ValueError(f"Unknown condition for {qid}.")
            condition = CONDITIONS[int(slot) - 1]
            key = (qid, *condition)
            if key in judgments:
                raise ValueError(f"Duplicate rubric entry for {key}.")
            judgments[key] = ([None if char == "-" else int(char) for char in raw], rationale)
    return judgments


def review(benchmark, trials, sources, judgments):
    held_out = {q["id"]: q for q in benchmark["questions"] if q["split"] == "test"}
    expected_keys = {(qid, method, k) for qid in held_out for method, k in CONDITIONS}
    keys = [(r["id"], r["method"], r["k"]) for r in trials]
    if set(keys) != expected_keys or len(keys) != len(expected_keys):
        raise ValueError("Saved run must contain each held-out question/condition exactly once.")

    rows = []
    unused = set(judgments)
    for row in sorted(trials, key=lambda r: (r["id"], CONDITIONS.index((r["method"], r["k"])))):
        q = held_out[row["id"]]
        method, k = row["method"], row["k"]
        key = (q["id"], method, k)
        if row["question"] != q["question"] or row["answerable"] != q["answerable"]:
            raise ValueError(f"Saved question or answerability differs from benchmark for {q['id']}.")
        evidence = checked_context(row["context"], sources)
        citations = row["citations"].split("; ") if row["citations"] else []
        if not all(CITATION.fullmatch(c) and c in evidence for c in citations):
            raise ValueError(f"Published citation outside verified prompt evidence for {key}.")
        if method == "llm_only" and (evidence or citations):
            raise ValueError("The no-context condition contains evidence.")
        failed = bool(row["error"])
        if failed or row["abstained"]:
            status = "malformed_json" if row["error"] == MALFORMED else "provider_error" if failed else "system_abstention"
            score = [0, 0, None, None, None] if q["answerable"] else [None, None, None, None, 0 if failed else 2]
            reason = ("No answer was available for review because the response parser rejected the output."
                      if status == "malformed_json" else
                      "No answer was available because the provider returned an error." if failed else
                      "The displayed fallback abstains. The pinned source contains an answer."
                      if q["answerable"] else "The displayed fallback acknowledges insufficient evidence.")
        else:
            status = "answer_shown"
            if key not in judgments:
                raise ValueError(f"Missing AI-assisted assessment for {key}.")
            score, reason = judgments[key]
            unused.remove(key)

        applicable = [q["answerable"], q["answerable"],
                      status == "answer_shown" and method != "llm_only",
                      status == "answer_shown" and method != "llm_only", not q["answerable"]]
        if [value is not None for value in score] != applicable:
            raise ValueError(f"Inconsistent score applicability for {key}.")
        rows.append({
            "id": q["id"], "method": method, "k": k, "answerable": q["answerable"],
            "reviewer": "Codex AI-assisted adjudication", "status": status,
            **{f"{name}_0_2": value for name, value in zip(CRITERIA, score)},
            "rationale": reason, "gold_evidence": "; ".join(map(span_label, q["sources"])),
            "context_evidence": "; ".join(evidence), "published_citations": row["citations"],
            "reported_labels": row["reported_labels"], "valid_labels": row["valid_labels"],
            "elapsed_ms": row["elapsed_ms"], "context_chars": None if failed else row["context_chars"],
        })
    if unused:
        raise ValueError(f"Unused assessments for {sorted(unused)}")
    return pd.DataFrame(rows)


def summarize(frame):
    rows = []
    for (method, k), group in frame.groupby(["method", "k"], sort=False):
        failed = group["status"].isin(["provider_error", "malformed_json"])
        parsed = group[~failed]
        unanswerable = group[~group["answerable"]]
        proposed = parsed[parsed["reported_labels"] > 0]
        item = {
            "method": method, "k": k, "attempts": len(group), "parsed": len(parsed),
            "provider_errors": int(failed.sum()), "malformed_json": int(group["status"].eq("malformed_json").sum()),
            "malformed_rate": float(group["status"].eq("malformed_json").mean()),
            "unanswerable_n": len(unanswerable),
            "system_abstentions_unanswerable": int(unanswerable["status"].eq("system_abstention").sum()),
            "clear_abstentions_unanswerable": int(unanswerable["abstention_0_2"].eq(2).sum()),
            "fully_correct_answerable": int(group["correctness_0_2"].eq(2).sum()),
            "citation_id_validity": (proposed["valid_labels"] / proposed["reported_labels"]).mean(),
            "citation_proposing_n": len(proposed),
            "mean_response_ms_parsed": parsed["elapsed_ms"].mean(),
            "median_response_ms_parsed": parsed["elapsed_ms"].median(),
            "mean_context_chars_parsed": parsed["context_chars"].mean(),
        }
        for criterion in CRITERIA:
            scores = group[f"{criterion}_0_2"]
            item[f"{criterion}_mean"] = scores.mean()
            item[f"{criterion}_n"] = scores.count()
        rows.append(item)
    return pd.DataFrame(rows)


def validate_benchmark(benchmark, snapshot):
    questions = benchmark["questions"]
    ids = [q["id"] for q in questions]
    if ids != [f"Q{i:02}" for i in range(1, 51)] or len({q["question"].strip() for q in questions}) != len(ids):
        raise ValueError("Expected 50 unique, sequentially identified benchmark questions.")
    if Counter((q["split"], q["answerable"]) for q in questions) != {
            ("dev", True): 10, ("dev", False): 2, ("test", True): 30, ("test", False): 8}:
        raise ValueError("Benchmark split does not match the recorded study protocol.")
    sources = {file.path: source_lines(file.text) for file in snapshot.files}
    rows = []
    for q in questions:
        if bool(q["sources"]) != q["answerable"]:
            raise ValueError(f"Inconsistent answerability for {q['id']}.")
        for span in q["sources"]:
            path, a, b = span["path"], span["start_line"], span["end_line"]
            if not 1 <= a <= b <= len(sources.get(path, [])) or not any(s.strip() for s in sources[path][a - 1:b]):
                raise ValueError(f"Invalid span for {q['id']}: {span_label(span)}")
        rows.append({"id": q["id"], "split": q["split"], "answerable": q["answerable"], "commit": snapshot.commit,
                     "assessment": "clarified_q42" if q["id"] == "Q42" else "confirmed",
                     "verified_answer_or_missing_evidence": q["expected_answer"],
                     "verified_spans": "; ".join(map(span_label, q["sources"]))})
    return sources, rows


def main():
    command = parser(__doc__)
    command.add_argument("--input", type=Path, default=RESULTS, help="Directory holding the original results")
    args = command.parse_args()
    benchmark = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    tables = args.input / "tables"
    manifest = json.loads((tables / "generation_run.json").read_text(encoding="utf-8"))
    snapshot = load_repository(args.source or benchmark["repository"], benchmark["commit"])
    if not snapshot.commit == manifest["commit"] == benchmark["commit"]:
        raise ValueError("Run, source and benchmark must reference the same commit.")
    sources, audit = validate_benchmark(benchmark, snapshot)
    trials = [json.loads(line) for line in (tables / "generation_trials.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(trials) != manifest["target_trials"]:
        raise ValueError("Saved trial count differs from the run manifest.")
    frame = review(benchmark, trials, sources, read_judgments())
    destination = args.output / "tables"
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "benchmark_validation.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=audit[0])
        writer.writeheader()
        writer.writerows(audit)
    frame.to_csv(destination / "generation_ai_assisted_review.csv", index=False)
    aggregate = summarize(frame)
    aggregate.to_csv(destination / "generation_ai_assisted_summary.csv", index=False, float_format="%.6f")
    print(f"Verified {len(audit)} benchmark questions and reviewed {len(frame)} saved trials.")
    print(aggregate[["method", "k", "parsed", "malformed_json", "correctness_mean", "completeness_mean",
                     "groundedness_mean", "citation_support_mean", "clear_abstentions_unanswerable"]].to_string(index=False))


if __name__ == "__main__":
    main()
