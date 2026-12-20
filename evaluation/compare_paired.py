"""Compare the same generated answers under pre-generation abstention policies."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from evaluation.answerability_features import OUT, datasets
from evaluation.generate_paired import RUN, trials

POLICIES = ("rag", "answerable_only", "covered_only", "strict")
VERDICTS = ("supported", "unsupported", "unsure")


def predictions(labels):
    decisions = {}
    with (OUT / "predictions.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["model"] != "logistic":
                continue
            key, target = row["id"], row["target"]
            repo, q = labels[key]
            values = decisions.setdefault(key, {})
            if (target not in ("answerable", "covered") or target in values or row["repo"] != repo
                    or row["predicted"] not in ("0", "1") or float(row["cutoff"]) != 0.5
                    or (target == "answerable" and int(row["actual"]) != int(q["answerable"]))):
                raise ValueError(f"Inconsistent held-out prediction for {key}")
            values[target] = bool(int(row["predicted"]))
    if set(decisions) != set(labels) or any(len(d) != 2 for d in decisions.values()):
        raise ValueError("Missing held-out decisions")
    return decisions


def read_reviews(paths, records, *, require_complete):
    reviews = {}
    shown = {key for key, row in records.items() if row["status"] == "shown"}
    for path in paths:
        for row in json.loads(path.read_text()):
            key = row["id"]
            if (key not in shown or key in reviews or row["verdict"] not in VERDICTS
                    or row["answer"] != records[key]["answer"]):
                raise ValueError(f"Stale, duplicate or invalid review for {key}")
            reviews[key] = row["verdict"]
    if require_complete and set(reviews) != shown:
        raise ValueError(f"Missing reviews for {sorted(shown - reviews.keys())}")
    if not reviews:
        raise ValueError("No reviews found")
    return reviews


def compare(records, decisions, reviews, labels):
    rows = []
    for key, trial in records.items():
        repo, q = labels[key]
        if (trial["repo"] != repo or trial["status"] not in ("shown", "abstain", "error")
                or (trial["status"] == "shown" and key not in reviews)):
            raise ValueError(f"Invalid trial or missing review for {key}")
        a, c = decisions[key]["answerable"], decisions[key]["covered"]
        baseline = reviews.get(key, trial["status"])
        rows.append(dict(id=key, repo=repo, label=int(q["answerable"]), rag=baseline,
                         answerable_only=baseline if a else "blocked", covered_only=baseline if c else "blocked",
                         strict=baseline if a and c else "blocked"))
    return rows


def summarize(rows, name):
    for policy in POLICIES:
        counts = Counter(r[policy] for r in rows)
        shown = sum(counts[k] for k in VERDICTS)
        certain = shown - counts["unsure"]
        yield dict(repo=name, policy=policy, n=len(rows), generated=len(rows)-counts["blocked"], shown=shown,
                   **{k: counts[k] for k in (*VERDICTS, "blocked", "abstain", "error")},
                   unsupported_per_query=round(counts["unsupported"]/len(rows), 6),
                   unsupported_per_shown=round(counts["unsupported"]/shown, 6) if shown else "",
                   unsupported_per_decided_answer=round(counts["unsupported"]/certain, 6) if certain else "",
                   shown_on_unanswerable=sum(not r["label"] and r[policy] in VERDICTS for r in rows),
                   supported_on_answerable=sum(r["label"] and r[policy] == "supported" for r in rows))


def save(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--human", type=Path, help="Analyze a browser export separately, on reviewed answers only")
    args = cli.parse_args()
    records = trials()
    run = json.loads((RUN / "run.json").read_text())
    labels = {}
    for repo, data, digest in datasets():
        if run["inputs"][repo] != digest:
            raise ValueError(f"Question set changed for {repo}")
        labels.update({q["id"]: (repo, q) for q in data["questions"]})
    if (set(labels) != set(records)
            or hashlib.sha256((OUT / "retrieval.json").read_bytes()).hexdigest() != run["retrieval_sha256"]):
        raise ValueError("Incomplete run or changed retrieval")
    decisions = predictions(labels)
    ai = read_reviews(sorted(RUN.glob("ai_*.json")), records, require_complete=True)
    if args.human:
        reviews = read_reviews([args.human], records, require_complete=False)
        subset = {key: records[key] for key in reviews}
        print("Only manually reviewed baseline answers. No population estimates.")
        print("Exact agreement with AI review:", sum(grade == ai[key] for key, grade in reviews.items()), "/", len(reviews))
        rows = compare(subset, decisions, reviews, labels)
    else:
        rows = compare(records, decisions, ai, labels)
    summary = list(summarize(rows, "all"))
    for row in summary:
        print(row)
    if not args.human:
        for repo in sorted({r["repo"] for r in rows}):
            summary.extend(summarize([r for r in rows if r["repo"] == repo], repo))
        save(RUN / "paired.csv", rows)
        save(RUN / "summary.csv", summary)


if __name__ == "__main__":
    main()
