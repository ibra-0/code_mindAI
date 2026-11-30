from src.models import Hit


def overlaps(hit: Hit, span: dict) -> bool:
    chunk = hit.chunk
    return (chunk.path == span["path"] and chunk.start_line <= span["end_line"]
            and chunk.end_line >= span["start_line"])


def retrieval_metrics(hits: list[Hit], spans: list[dict]) -> dict[str, float]:
    if not spans:
        raise ValueError("Retrieval metrics require at least one annotated evidence span.")
    covered = {i for i, span in enumerate(spans) if any(overlaps(hit, span) for hit in hits)}
    first = next((rank for rank, hit in enumerate(hits, 1) if any(overlaps(hit, span) for span in spans)), None)
    return {"hit_rate": float(first is not None), "recall": len(covered) / len(spans),
            "mrr": 1 / first if first else 0.0}
