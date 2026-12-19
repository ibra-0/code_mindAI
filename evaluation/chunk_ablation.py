"""Explore boundary and symbol effects at fixed K and report the amount of code retrieved."""
from dataclasses import replace
import json
from statistics import mean

import torch

from evaluation.data import BENCHMARK, parser, write_json
from evaluation.metrics import retrieval_metrics
from evaluation.paired_intervals import summarize
from src.embeddings.embedding_model import EmbeddingModel
from src.ingestion.chunker import chunk_file
from src.ingestion.repository_loader import load_repository
from src.retrieval.dense_retriever import DenseRetriever
from src.settings import load_settings


def capped_prefix(hits, budget):
    """Count raw source characters. Keep only complete physical lines in rank order."""
    for hit in hits:
        chunk = hit.chunk
        if len(chunk.text) <= budget:
            yield hit
            budget -= len(chunk.text)
            continue
        lines = []
        for line in chunk.text.split("\n"):
            cost = len(line) + bool(lines)
            if cost > budget:
                break
            lines.append(line)
            budget -= cost
        if lines and "\n".join(lines).strip():
            yield replace(hit, chunk=replace(chunk, text="\n".join(lines),
                                             end_line=chunk.start_line + len(lines) - 1))
        break


def main():
    args = parser("Compare dense retrieval using fixed windows, AST boundaries and symbol names.").parse_args()
    settings = load_settings()
    benchmark = json.loads(BENCHMARK.read_text())
    snapshot = load_repository(args.source or benchmark["repository"], benchmark["commit"])
    questions = [q for q in benchmark["questions"] if q["split"] == "test" and q["answerable"]]
    torch.set_num_threads(2)
    encoder = EmbeddingModel(settings)
    k = 5
    cap = 2000
    depth = 30
    results = {}
    for variant in ("fixed", "boundaries", "symbols"):
        chunks = tuple(c for f in snapshot.files for c in chunk_file(
            f, settings.chunk_size, settings.overlap, split_at_symbols=variant != "fixed"))
        if variant == "boundaries":
            chunks = tuple(replace(c, symbol=None) for c in chunks)
        search = DenseRetriever(chunks, encoder)
        rows = {}
        for q in questions:
            ranked = search.search(q["question"], depth)
            hits = ranked[:k]
            capped = list(capped_prefix(ranked, cap))
            rows[q["id"]] = dict(**retrieval_metrics(hits, q["sources"]),
                                 source_chars=sum(len(h.chunk.text) for h in hits),
                                 capped_recall=retrieval_metrics(capped, q["sources"])["recall"],
                                 capped_chars=sum(len(h.chunk.text) for h in capped),
                                 capped_spans=[[h.chunk.path, h.chunk.start_line, h.chunk.end_line] for h in capped],
                                 spans=[[h.chunk.path, h.chunk.start_line, h.chunk.end_line] for h in hits])
        summary = {key: round(mean(row[key] for row in rows.values()), 6)
                   for key in ("hit_rate", "recall", "mrr", "source_chars", "capped_recall", "capped_chars")}
        results[variant] = dict(chunks=len(chunks), summary=summary, questions=rows)
        print(variant, len(chunks), summary)
    comparisons = {}
    for a, b in (("symbols", "fixed"), ("boundaries", "fixed"), ("symbols", "boundaries")):
        for metric in ("recall", "capped_recall"):
            changes = [results[a]["questions"][q["id"]][metric] - results[b]["questions"][q["id"]][metric]
                       for q in questions]
            comparisons[a + "_minus_" + b + "_" + metric] = summarize(changes)
    print(comparisons)
    write_json(args.output / "tables" / "chunk_ablation.json", dict(
        repository=benchmark["repository"], commit=snapshot.commit, split="test", n=len(questions), k=k,
        encoder=settings.embedding_model, revision=settings.embedding_revision, device=settings.embedding_device,
        size=settings.chunk_size, overlap=settings.overlap, source_char_cap=cap, cap_depth=depth,
        variants=results, paired_recall=comparisons))


if __name__ == "__main__":
    main()
