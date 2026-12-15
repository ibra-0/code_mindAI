"""Paired retrieval ablation on the pinned RealWorld corpus. No LLM or embedding downloads."""
from collections import Counter
from dataclasses import replace
import json
from statistics import mean

from evaluation.data import BENCHMARK, parser, write_json
from evaluation.metrics import retrieval_metrics
from src.architecture.analyze import analyze
from src.architecture.graph import Graph
from src.architecture.retrieval import GraphIndex
from src.ingestion.chunker import source_lines
from src.ingestion.repository_loader import load_repository
from src.settings import load_settings


def compare(index, questions, k=8):
    rows = []
    for item in questions:
        if not item["answerable"]:
            continue
        row = {"id": item["id"], "category": item["category"]}
        for name, expand in (("lexical", False), ("graph", True)):
            evidence = index.search(item["question"], k, expand=expand)
            # Strip the workspace namespace only for comparison with the original labels.
            hits = [replace(hit, chunk=replace(hit.chunk, path=index.paths[hit.chunk.path][1]))
                    for hit in evidence.hits]
            row[name] = retrieval_metrics(hits, item["sources"])
            row[name]["spans"] = [[hit.chunk.path, hit.chunk.start_line, hit.chunk.end_line] for hit in hits]
        rows.append(row)
    if not rows:
        raise ValueError("The split has no answerable questions.")
    metrics = ("hit_rate", "recall", "mrr")
    summary = {name: {metric: round(mean(r[name][metric] for r in rows), 6) for metric in metrics}
               for name in ("lexical", "graph")}
    delta = [r["graph"]["recall"] - r["lexical"]["recall"] for r in rows]
    summary.update(n=len(rows), improved=sum(d > 0 for d in delta), tied=delta.count(0),
                   regressed=sum(d < 0 for d in delta))
    return {"k": k, "summary": summary, "questions": rows}


def main():
    cli = parser("Measure what adding graph neighbors changes at the same context depth.")
    cli.add_argument("--split", choices=["dev", "test"], default="dev")
    args = cli.parse_args()
    benchmark = json.loads(BENCHMARK.read_text())
    snapshot = load_repository(args.source or benchmark["repository"], benchmark["commit"])
    lengths = {f.path: len(source_lines(f.text)) for f in snapshot.files}
    questions = [q for q in benchmark["questions"] if q["split"] == args.split]
    for q in questions:
        for s in q["sources"]:
            if not 1 <= s["start_line"] <= s["end_line"] <= lengths.get(s["path"], 0):
                raise ValueError(f"Missing evidence span for {q['id']}")
    graph = Graph([("realworld", analyze(snapshot))])
    settings = load_settings()
    result = compare(GraphIndex(graph, [snapshot], settings), questions)
    result.update(repository=benchmark["repository"], commit=snapshot.commit, split=args.split,
                  files=len(lengths), chunk_size=settings.chunk_size, overlap=settings.overlap,
                  links=dict(Counter(e["kind"] for e in graph.links)))
    path = args.output / "tables" / f"graph_{args.split}.json"
    write_json(path, result)
    print(path, result["links"], result["summary"])


if __name__ == "__main__":
    main()
