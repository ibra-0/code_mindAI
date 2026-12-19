"""Validate the five pinned datasets and build the input table for grouped evaluation."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from evaluation.data import BENCHMARK, RESULTS, write_json
from evaluation.metrics import retrieval_metrics
from src.embeddings.embedding_model import EmbeddingModel
from src.ingestion.chunker import source_lines
from src.ingestion.repository_loader import load_repository
from src.retrieval.answerability import DEPTH, retrieve
from src.retrieval.index import RepositoryIndex
from src.settings import ROOT, Settings

DATA = ROOT / "evaluation" / "answerability_data"
OUT = RESULTS / "answerability"
SIZES = {"realworld": (50, 40), "flask": (38, 23), "requests": (38, 23),
         "click": (37, 22), "starlette": (37, 22)}


def datasets():
    ids, texts, urls = set(), set(), set()
    for name, (count, positives) in SIZES.items():
        path = BENCHMARK if name == "realworld" else DATA / f"{name}.json"
        data = json.loads(path.read_text(encoding="utf8"))
        questions = data["questions"]
        if len(questions) != count or sum(q["answerable"] for q in questions) != positives:
            raise ValueError(f"Incorrect label counts in {path}")
        if data["repository"] in urls:
            raise ValueError("Repeated repository")
        urls.add(data["repository"])
        for q in questions:
            norm = " ".join(q["question"].lower().split()).rstrip("?")
            if not norm or norm in texts or q["id"] in ids:
                raise ValueError(f"Empty or duplicate item {q['id']}")
            if (q["answerable"] is not bool(q["sources"]) or not q["expected_answer"].strip()
                    or not q["category"].strip()):
                raise ValueError(f"Inconsistent annotation {q['id']}")
            ids.add(q["id"])
            texts.add(norm)
        yield name, data, hashlib.sha256(path.read_bytes()).hexdigest()


def validate(snapshot, questions):
    lines = {f.path: source_lines(f.text) for f in snapshot.files}
    for q in questions:
        for s in q["sources"]:
            code = lines.get(s["path"], [])
            start, end = s["start_line"], s["end_line"]
            if not 1 <= start <= end <= len(code) or not "".join(code[start-1:end]).strip():
                raise ValueError(f"Unavailable span {q['id']} {s}")


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, help="Directory with pinned Git clones named by dataset")
    args = parser.parse_args()
    config = Settings()
    torch.set_num_threads(2)
    encoder = EmbeddingModel(config)
    rows, audit, manifest = [], {}, {}
    for name, data, digest in datasets():
        source = str(args.local / name) if args.local else data["repository"]
        snapshot = load_repository(source, data["commit"])
        if snapshot.commit != data["commit"]:
            raise ValueError(f"Revision mismatch for {name}")
        validate(snapshot, data["questions"])
        index = RepositoryIndex(snapshot, config, encoder)
        print(name, len(snapshot.files), len(index.chunks), flush=True)
        manifest[name] = dict(repository=data["repository"], commit=snapshot.commit, license=data["license"],
                              files=len(snapshot.files), chunks=len(index.chunks), questions=len(data["questions"]),
                              sha256=digest, positives=sum(q["answerable"] for q in data["questions"]))
        for q in data["questions"]:
            x, dense = retrieve(index, q["question"])
            metrics = retrieval_metrics(dense, q["sources"]) if q["sources"] else {}
            rows.append(dict(repo=name, id=q["id"], answerable=int(q["answerable"]),
                             covered=int(metrics.get("recall") == 1.0), **x))
            audit[q["id"]] = dict(repo=name, metrics=metrics,
                                  dense=[[h.chunk.path, h.chunk.start_line, h.chunk.end_line] for h in dense])
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / "features.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256((OUT / "features.csv").read_bytes()).hexdigest()
    write_json(OUT / "manifest.json", dict(repositories=manifest, depth=DEPTH, table_sha256=digest,
               embedding_model=config.embedding_model, embedding_revision=config.embedding_revision,
               chunk_size=config.chunk_size, overlap=config.overlap, features=list(x)))
    write_json(OUT / "retrieval.json", audit)


if __name__ == "__main__":
    main()
