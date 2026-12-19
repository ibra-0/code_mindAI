"""Read-only blind review of the local, fixed public benchmark."""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from src.settings import ROOT

router = APIRouter()
FOLDER = ROOT / "results/paired_rag"
PAGE = ROOT / "app/review.html"


def available():
    return PAGE.is_file() and all((FOLDER / file).is_file() for file in ("trials.jsonl", "excerpts.json"))


@router.get("/review", include_in_schema=False)
def review():
    return FileResponse(PAGE)


@router.get("/review/items")
def items():
    """Hide policy and classifier decisions until after independent grading."""
    if not available():
        raise HTTPException(503, "Review data unavailable. Build the paired RAG experiment first.")
    excerpts = json.loads((FOLDER / "excerpts.json").read_text())
    result = []
    for line in (FOLDER / "trials.jsonl").read_bytes().splitlines(keepends=True):
        # Allow refresh during generation without reading an unfinished record.
        if not line.endswith(b"\n"):
            continue
        row = json.loads(line)
        if row["status"] != "shown":
            continue
        source = excerpts[row["id"]]
        chunks = {(s["path"], s["start_line"], s["end_line"]): s for s in source["evidence"]}
        evidence = []
        for i, span in enumerate(row["included"], 1):
            label = f"S{i}"
            evidence.append(dict(chunks[tuple(span)], label=label, cited=label in row["citations"]))
        result.append(dict(source, answer=row["answer"], evidence=evidence))
    return result
