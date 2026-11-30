import argparse
from dataclasses import replace
import json
from pathlib import Path
import platform

import numpy as np

from src.ingestion.repository_loader import load_repository
from src.ingestion.chunker import source_lines
from src.retrieval.index import RepositoryIndex
from src.settings import ROOT, load_settings

BENCHMARK = ROOT / "evaluation/benchmark.json"
RESULTS = ROOT / "results"
TOP_K = (3, 5, 10)


def parser(description: str) -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description=description)
    command.add_argument("--source", help="Optional local checkout of the pinned GitHub repository")
    command.add_argument("--output", type=Path, default=RESULTS)
    return command


def load_experiment(source: str | None):
    benchmark = json.loads(BENCHMARK.read_text())
    settings = replace(load_settings(), dense_enabled=True)
    np.random.seed(settings.seed)
    import torch

    torch.manual_seed(settings.seed)
    if settings.embedding_device == "cpu":
        torch.set_num_threads(2)
    snapshot = load_repository(source or benchmark["repository"], benchmark["commit"])
    paths = {file.path: source_lines(file.text) for file in snapshot.files}
    for question in benchmark["questions"]:
        for span in question["sources"]:
            if span["path"] not in paths or not 1 <= span["start_line"] <= span["end_line"] <= len(paths[span["path"]]):
                raise ValueError(f"{question['id']} contains an unavailable benchmark span: {span}")
    index = RepositoryIndex(snapshot, settings)
    return benchmark, settings, index


def metadata(benchmark, settings, index):
    return {
        "repository": benchmark["repository"], "commit": index.snapshot.commit,
        "files": len(index.snapshot.files), "chunks": len(index.chunks),
        "embedding_model": settings.embedding_model, "embedding_revision": settings.embedding_revision,
        "device": settings.embedding_device, "python": platform.python_version(),
        "system": platform.platform(), "chunk_size": settings.chunk_size, "overlap": settings.overlap,
        "rrf_constant": settings.rrf_constant, "fusion_depth": settings.fusion_depth, "seed": settings.seed,
    }


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
