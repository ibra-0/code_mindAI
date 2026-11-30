import re
from typing import Protocol

import numpy as np

from src.models import Chunk, Hit

IDENTIFIERS = re.compile(r"[^\W\d]\w*|\d+", re.UNICODE)
CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")


def tokenize(text: str) -> list[str]:
    tokens = []
    for identifier in IDENTIFIERS.findall(text):
        tokens.append(identifier.casefold())
        for part in identifier.split("_"):
            for word in CAMEL.findall(part):
                if word.casefold() != identifier.casefold():
                    tokens.append(word.casefold())
    return tokens


class Retriever(Protocol):
    def search(self, question: str, k: int) -> list[Hit]: ...


def rank_scores(chunks: tuple[Chunk, ...], scores: np.ndarray, k: int) -> list[Hit]:
    # Stable sorting keeps ties reproducible for the sorted corpus.
    indices = [int(i) for i in np.argsort(-scores, kind="stable") if scores[i] > 0][:k]
    return [Hit(chunks[i], rank, float(scores[i])) for rank, i in enumerate(indices, 1)]
