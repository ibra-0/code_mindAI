"""Generate one dense top-five baseline per question for paired classifier replay."""
import argparse
import hashlib
import json
from pathlib import Path

import httpx

from evaluation.answerability_features import OUT, datasets, validate
from evaluation.data import write_json
from src.generation.llm_provider import ReplyFormatError, make_provider
from src.generation.rag_pipeline import answer_from_hits
from src.ingestion.chunker import chunk_file
from src.ingestion.repository_loader import load_repository
from src.models import Hit
from src.settings import Settings

RUN = OUT.parent / "paired_rag"
MODEL = "qwen2.5-coder:1.5b"


def trials(folder=RUN):
    path = folder / "trials.jsonl"
    rows = {}
    if path.exists():
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if row["id"] in rows:
                raise ValueError("Duplicate trial")
            rows[row["id"]] = row
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--local", type=Path, help="Local pinned clones as in answerability_features")
    cli.add_argument("--port", type=int, default=11434)
    cli.add_argument("--output", type=Path, default=RUN)
    args = cli.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    settings = Settings(provider="ollama", llm_url=url, llm_model=MODEL)
    api = make_provider(settings)
    tags = httpx.get(url + "/api/tags").raise_for_status().json()["models"]
    digest = next(m["digest"] for m in tags if m["name"] == MODEL)
    audit = OUT / "retrieval.json"
    retrieved = json.loads(audit.read_text())
    info = json.loads((OUT / "manifest.json").read_text())
    manifest = dict(model=MODEL, digest=digest, seed=settings.seed, temperature=settings.temperature,
                    max_tokens=settings.max_tokens, context_window=settings.context_window,
                    context_chars=settings.context_chars, retrieval="dense@5",
                    retrieval_sha256=hashlib.sha256(audit.read_bytes()).hexdigest(),
                    inputs={k: v["sha256"] for k, v in info["repositories"].items()})
    run = args.output / "run.json"
    if run.exists() and json.loads(run.read_text()) != manifest:
        raise ValueError("Different run configuration. Use a new output directory.")
    write_json(run, manifest)
    saved = trials(args.output)
    for repo, data, sha in datasets():
        if sha != manifest["inputs"][repo]:
            raise ValueError("Labels and retrieval snapshot differ")
        src = str(args.local / repo) if args.local else data["repository"]
        snapshot = load_repository(src, data["commit"])
        validate(snapshot, data["questions"])
        chunks = {(c.path, c.start_line, c.end_line): c for f in snapshot.files
                  for c in chunk_file(f, settings.chunk_size, settings.overlap)}
        for q in data["questions"]:
            key = q["id"]
            if key in saved:
                continue
            ranked = retrieved[key]
            if ranked["repo"] != repo or len(ranked["dense"]) != 5:
                raise ValueError(key)
            hits = [Hit(chunks[tuple(span)], rank, 0.0) for rank, span in enumerate(ranked["dense"], 1)]
            row = dict(repo=repo, id=key, answer="", citations=[], included=[])
            try:
                reply = answer_from_hits(hits, q["question"], data["repository"], settings, api)
                row.update(status="abstain" if reply.abstained else "shown", answer=reply.text,
                           citations=[c.label for c in reply.citations],
                           included=[[h.chunk.path, h.chunk.start_line, h.chunk.end_line] for h in reply.included])
            except ReplyFormatError as exc:
                row.update(status="error", error=exc.kind)
            with (args.output / "trials.jsonl").open("a") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            saved[key] = row
            print(len(saved), key, row["status"], flush=True)


if __name__ == "__main__":
    main()
