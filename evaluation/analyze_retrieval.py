"""Explain dense–hybrid differences using the locked retrieval configuration."""
import csv

from evaluation.data import load_experiment, parser
from evaluation.metrics import overlaps, retrieval_metrics


def location(hit):
    chunk = hit.chunk
    return f"{hit.rank} {chunk.path}:{chunk.start_line}-{chunk.end_line}"


def main():
    args = parser(__doc__).parse_args()
    benchmark, settings, index = load_experiment(args.source)
    rows = []
    k = 5  # Historical dev-selected cutoff. This diagnostic does not select settings.
    for question in benchmark["questions"]:
        if question["split"] != "test" or not question["answerable"]:
            continue
        query, spans = question["question"], question["sources"]
        lists = {name: index.methods[name].search(query, settings.fusion_depth)
                 for name in ("bm25", "dense", "hybrid")}
        # The fusion pool stays fixed at 30 while observing both its tail and the top five.
        recalls = {name: retrieval_metrics(hits[:k], spans)["recall"] for name, hits in lists.items()}
        for i, span in enumerate(spans, 1):
            best = {name: next((hit for hit in hits if overlaps(hit, span)), None)
                    for name, hits in lists.items()}
            rows.append({
                "id": question["id"], "span_number": i,
                "gold_span": f"{span['path']}:{span['start_line']}-{span['end_line']}",
                "dense_recall_at_5": recalls["dense"], "hybrid_recall_at_5": recalls["hybrid"],
                **{f"{name}_best_rank": hit.rank if hit else None for name, hit in best.items()},
                **{f"{name}_matching_chunk": location(hit) if hit else "" for name, hit in best.items()},
                "hybrid_top_5": " | ".join(map(location, lists["hybrid"][:k])),
            })
    path = args.output / "tables/retrieval_dense_hybrid_k5.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote rank traces for {len(rows)} annotated held-out spans to {path}")


if __name__ == "__main__":
    main()
