"""Build source excerpts for the blind paired RAG review from pinned commits."""
import argparse
import json
from pathlib import Path

from evaluation.answerability_features import OUT, datasets, validate
from evaluation.data import write_json
from evaluation.generate_paired import RUN
from src.ingestion.chunker import source_lines
from src.ingestion.repository_loader import load_repository


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--local", type=Path)
    args = cli.parse_args()
    retrieved = json.loads((OUT / "retrieval.json").read_text())
    items = {}
    for name, data, _ in datasets():
        src = str(args.local / name) if args.local else data["repository"]
        snapshot = load_repository(src, data["commit"])
        validate(snapshot, data["questions"])
        sources = {f.path: source_lines(f.text) for f in snapshot.files}

        def snippet(path, start_line, end_line):
            lines = sources[path]
            if not 1 <= start_line <= end_line <= len(lines):
                raise ValueError(path)
            return dict(path=path, start_line=start_line, end_line=end_line,
                        text="\n".join(lines[start_line-1:end_line]),
                        url=f"{data['repository']}/blob/{data['commit']}/{path}#L{start_line}-L{end_line}")

        for q in data["questions"]:
            key = q["id"]
            items[key] = dict(id=key, repo=name, question=q["question"], expected_answer=q["expected_answer"],
                              gold=[snippet(**s) for s in q["sources"]],
                              evidence=[snippet(*s) for s in retrieved[key]["dense"]])
    write_json(RUN / "excerpts.json", items)


if __name__ == "__main__":
    main()
