import hashlib
from pathlib import PurePosixPath

from src.ingestion.code_parser import python_symbols
from src.models import Chunk, SourceFile


def source_lines(text: str) -> list[str]:
    """Split physical source lines with the same newline conventions as Python AST."""
    # str.splitlines() also splits Unicode separators inside string literals.
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def chunk_file(file: SourceFile, size: int = 24, overlap: int = 5, *,
               split_at_symbols: bool = True) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("Chunk overlap must be nonnegative and smaller than chunk size.")
    lines = source_lines(file.text)
    use_ast = split_at_symbols and PurePosixPath(file.path).suffix.lower() == ".py"
    symbols = python_symbols(file.text) if use_ast else []
    # Partition at symbol starts and ends. The most specific Python symbol labels each region.
    boundaries = sorted({1, len(lines) + 1, *(s.start for s in symbols), *(s.end + 1 for s in symbols)})
    chunks = []
    for beginning, stop in zip(boundaries, boundaries[1:]):
        parents = [s for s in symbols if s.start <= beginning <= s.end]
        symbol = parents[-1].name if parents else None
        first = beginning
        while first < stop:
            last = min(first + size - 1, stop - 1)
            text = "\n".join(lines[first - 1:last])
            if text.strip():
                identity = f"{file.path}\0{first}\0{last}\0{text}"
                chunk_id = hashlib.sha256(identity.encode("utf-8", errors="surrogateescape")).hexdigest()[:24]
                chunks.append(Chunk(chunk_id, file.path, first, last, text, symbol))
            if last == stop - 1:
                break
            first = last + 1 - overlap
    return chunks
