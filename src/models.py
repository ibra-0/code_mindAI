from dataclasses import dataclass
from typing import Literal

Method = Literal["tfidf", "bm25", "dense", "hybrid"]
METHODS = ("tfidf", "bm25", "dense", "hybrid")


@dataclass(frozen=True)
class SourceFile:
    path: str
    text: str


@dataclass(frozen=True)
class Snapshot:
    source: str
    commit: str | None
    files: tuple[SourceFile, ...]
    source_bytes: int
    skipped: int


@dataclass(frozen=True)
class Chunk:
    id: str
    path: str
    start_line: int
    end_line: int
    text: str
    symbol: str | None = None

    @property
    def search_text(self) -> str:
        return f"{self.path.replace('/', ' ')} {self.symbol or ''}\n{self.text}"


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    rank: int
    score: float


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


@dataclass(frozen=True)
class Citation:
    label: str
    chunk_id: str
    path: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Answer:
    text: str
    abstained: bool
    citations: tuple[Citation, ...]
    retrieved: tuple[Hit, ...]
    context_chars: int
    elapsed_ms: float
    reported_labels: tuple[str, ...] = ()
    included: tuple[Hit, ...] = ()
    valid_label_count: int = 0
