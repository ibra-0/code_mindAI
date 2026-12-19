"""Compute paired percentile bootstrap intervals from archived retrieval scores."""

import csv
import json
from pathlib import Path
from random import Random
from statistics import fmean, quantiles


ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "results" / "tables"
METRICS = ("hit_rate", "recall", "mrr")
SPLIT = "test"
REPLICATES = 50_000
SEED = 2026


def add_question(scores, question_id, row):
    if question_id in scores:
        raise ValueError(f"Duplicate question ID: {question_id}")
    values = tuple(float(row[metric]) for metric in METRICS)
    if not all(0 <= value <= 1 for value in values):
        raise ValueError(f"Invalid metric value for {question_id}: {values}")
    scores[question_id] = values


def read_retrieval_scores():
    scores = {method: {} for method in ("dense", "hybrid", "bm25")}
    with (TABLES / "retrieval_per_question.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            method = row["method"]
            if row["split"] == SPLIT and int(row["k"]) == 5 and method in scores:
                add_question(scores[method], row["id"], row)
    return scores


def read_graph_scores(benchmark):
    archive = json.loads((TABLES / "graph_test.json").read_text(encoding="utf-8"))
    if (archive["split"], archive["k"], archive["repository"], archive["commit"]) != (
        SPLIT, 8, benchmark["repository"], benchmark["commit"]
    ):
        raise ValueError("The graph archive must match the pinned benchmark test split at K=8.")
    scores = {"graph": {}, "workspace_lexical": {}}
    for row in archive["questions"]:
        add_question(scores["graph"], row["id"], row["graph"])
        add_question(scores["workspace_lexical"], row["id"], row["lexical"])
    return scores


def summarize(differences):
    n = len(differences)
    rng = Random(SEED)
    sampled_means = [fmean(rng.choices(differences, k=n)) for _ in range(REPLICATES)]
    percentiles = quantiles(sampled_means, n=40, method="inclusive")
    wins = sum(delta > 0 for delta in differences)
    losses = sum(delta < 0 for delta in differences)
    return {
        "n": n,
        "effect": f"{fmean(differences):.6f}",
        "ci_95_lower": f"{percentiles[0]:.6f}",
        "ci_95_upper": f"{percentiles[-1]:.6f}",
        "wins": wins,
        "ties": n - wins - losses,
        "losses": losses,
        "bootstrap_replicates": REPLICATES,
        "seed": SEED,
    }


def main():
    benchmark = json.loads((ROOT / "evaluation" / "benchmark.json").read_text(encoding="utf-8"))
    question_ids = sorted(q["id"] for q in benchmark["questions"] if q["split"] == SPLIT and q["answerable"])
    expected_ids = set(question_ids)
    if not question_ids or len(question_ids) != len(expected_ids):
        raise ValueError("The benchmark requires a nonempty test split with unique answerable question IDs.")
    scores = {**read_retrieval_scores(), **read_graph_scores(benchmark)}
    for method, rows in scores.items():
        missing = sorted(expected_ids - rows.keys())
        unexpected = sorted(rows.keys() - expected_ids)
        if missing or unexpected:
            raise ValueError(f"Question IDs differ for {method}: missing={missing}, unexpected={unexpected}")

    results = []
    for k, method, baseline in ((5, "dense", "hybrid"), (5, "dense", "bm25"), (8, "graph", "workspace_lexical")):
        for index, metric in enumerate(METRICS):
            differences = [scores[method][qid][index] - scores[baseline][qid][index] for qid in question_ids]
            results.append({"split": SPLIT, "k": k, "method": method, "baseline": baseline,
                            "metric": metric, **summarize(differences)})

    path = TABLES / "paired_intervals.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"Wrote {len(results)} paired intervals for {len(question_ids)} test questions to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
