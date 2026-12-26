"""Optional second read for cases where the returned span missed nearby code."""
from src.ingestion.chunker import chunk_file, source_lines
from src.models import Hit, Snapshot


def expand_short_files(hits: list[Hit], snapshot: Snapshot) -> list[Hit]:
    """Keep rank order. Only collapse duplicate paths when returning their entire text."""
    files = {f.path: f for f in snapshot.files}
    expanded = set()
    results = []
    for hit in hits:
        path = hit.chunk.path
        if path in expanded:
            continue
        chunk = hit.chunk
        file = files[path]
        if len(file.text) <= 4000 and len(source_lines(file.text)) <= 100:
            whole = chunk_file(file, size=100, overlap=0, split_at_symbols=False)
            if whole:
                chunk = whole[0]
                expanded.add(path)
        results.append(Hit(chunk, len(results) + 1, hit.score))
    return results
