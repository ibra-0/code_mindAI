"""Replay the reliability checks on the archived generation trials (no LLM calls).

Question: do the two answer checks added in PR #1 (text/flag agreement and the
grounding check) catch more unsupported answers, and how many good answers do
they block?

The archived run (results/tables/generation_trials.jsonl) was produced before
the checks existed. Each trial stores the answer the model wrote and the exact
evidence it was shown, so the checks can be applied offline and compared with
the original decision. Answer quality comes from the AI-assisted review
(results/tables/generation_ai_assisted_review.csv); those scores are labelled
as AI-assisted and are not an independent human grade.

    python -m evaluation.evaluate_checks --source .cache/benchmark-repo

--source is a checkout of the benchmark repository at the pinned commit. It is
used to recover each chunk's enclosing symbol, which the prompt showed the model
but the archived context does not store.
"""
import argparse
import csv
import re
import json
from collections import defaultdict
from pathlib import Path

from src.generation.grounding import unsupported_terms
from src.generation.rag_pipeline import says_insufficient
from src.ingestion.code_parser import python_symbols
from src.models import Chunk, Hit

ROOT = Path(__file__).resolve().parents[1]
TRIALS = ROOT / "results/tables/generation_trials.jsonl"
REVIEW = ROOT / "results/tables/generation_ai_assisted_review.csv"
OUT_ROWS = ROOT / "results/tables/checks_per_trial.csv"
OUT_SUMMARY = ROOT / "results/tables/checks_summary.csv"
OUT_FIGURE = ROOT / "results/figures/checks_effect.png"

STAGES = ("original", "+ text/flag check", "+ grounding check")


HEADER = re.compile(r"^(\S+\.\w+):(\d+)-(\d+)$", re.MULTILINE)


def symbol_lookup(source: Path):
    cache = {}

    def lookup(path: str, start: int):
        # Same rule as the chunker: the most specific symbol that contains the first line.
        if path not in cache:
            file = source / path
            cache[path] = python_symbols(file.read_text()) if file.suffix == ".py" and file.exists() else []
        parents = [s for s in cache[path] if s.start <= start <= s.end]
        return parents[-1].name if parents else None

    return lookup


def evidence_hits(context: str, lookup) -> list[Hit]:
    # The saved context holds "path:start-end" headers, each followed by that chunk's code.
    headers = list(HEADER.finditer(context))
    hits = []
    for i, m in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(context)
        path, start, stop = m.group(1), int(m.group(2)), int(m.group(3))
        chunk = Chunk(f"{path}:{start}", path, start, stop, context[m.end():end], lookup(path, start))
        hits.append(Hit(chunk, i + 1, 1.0))
    return hits


def replay(trial: dict, lookup, repository: str) -> dict:
    answer = trial["answer"] or ""
    text_refuses = says_insufficient(answer)
    invented = unsupported_terms(answer, evidence_hits(trial["context"], lookup), repository) if answer else []
    original = bool(trial["abstained"])
    return {
        "original": original,
        "+ text/flag check": original or text_refuses,
        "+ grounding check": original or text_refuses or bool(invented),
        "text_refuses": text_refuses,
        "invented_terms": "; ".join(invented),
    }


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--source", default=str(ROOT / ".cache/benchmark-repo"))
    source = Path(args.parse_args().source)
    benchmark = json.loads((ROOT / "evaluation/benchmark.json").read_text())
    repository = benchmark["repository"].rstrip("/").split("/")[-1]
    lookup = symbol_lookup(source)
    review = {(r["id"], r["method"], r["k"]): r for r in csv.DictReader(REVIEW.open())}
    rows = []
    for line in TRIALS.open():
        trial = json.loads(line)
        if trial["method"] == "llm_only" or trial["error"]:
            continue  # checks apply to RAG answers that parsed
        decision = replay(trial, lookup, repository)
        score = review.get((trial["id"], trial["method"], str(trial["k"])), {}).get("correctness_0_2", "")
        rows.append({
            "id": trial["id"], "method": trial["method"], "k": trial["k"],
            "answerable": trial["answerable"], "correctness_ai_assisted": score,
            **{f"abstained[{s}]": decision[s] for s in STAGES},
            "text_refuses": decision["text_refuses"], "invented_terms": decision["invented_terms"],
        })

    with OUT_ROWS.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    summary = []
    for stage in STAGES:
        unans = [r for r in rows if not r["answerable"]]
        ans = [r for r in rows if r["answerable"]]
        wrong = [r for r in ans if r["correctness_ai_assisted"] == "0.0"]
        right = [r for r in ans if r["correctness_ai_assisted"] == "2.0"]
        partial = [r for r in ans if r["correctness_ai_assisted"] == "1.0"]
        blocked = lambda group: sum(r[f"abstained[{stage}]"] for r in group)
        summary.append({
            "stage": stage,
            "unanswerable_abstained": f"{blocked(unans)}/{len(unans)}",
            "unanswerable_abstention_rate": round(blocked(unans) / len(unans), 3),
            "wrong_answers_blocked": f"{blocked(wrong)}/{len(wrong)}",
            "wrong_blocked_rate": round(blocked(wrong) / len(wrong), 3),
            "correct_answers_blocked": f"{blocked(right)}/{len(right)}",
            "false_refusal_rate": round(blocked(right) / len(right), 3),
            "partly_correct_blocked": f"{blocked(partial)}/{len(partial)}",
            "answerable_shown": f"{len(ans) - blocked(ans)}/{len(ans)}",
        })

    with OUT_SUMMARY.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    for row in summary:
        print(row)
    plot(summary, len(rows))


def plot(summary: list[dict], trials: int) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metrics = [("unanswerable_abstention_rate", "Unanswerable questions\ncorrectly declined", "#2a6fdb"),
               ("wrong_blocked_rate", "Wrong answers\nblocked", "#1a9e77"),
               ("false_refusal_rate", "Correct answers\nwrongly blocked", "#d95f02")]
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=200)
    width = 0.26
    for i, row in enumerate(summary):
        values = [row[m] * 100 for m, _, _ in metrics]
        xs = [j + (i - 1) * width for j in range(len(metrics))]
        bars = ax.bar(xs, values, width, label=row["stage"], color=["#bbbbbb", "#7fa7e8", "#2a6fdb"][i])
        ax.bar_label(bars, fmt="%.0f%%", fontsize=7, padding=2)
    ax.set_xticks(range(len(metrics)), [label for _, label, _ in metrics], fontsize=8)
    ax.set_ylabel("% of RAG trials")
    ax.set_ylim(0, 105)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=7, frameon=False, loc="upper right")
    ax.set_title(f"Reliability checks replayed on {trials} archived RAG answers (Qwen2.5-Coder 1.5B)", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_FIGURE)


if __name__ == "__main__":
    main()
