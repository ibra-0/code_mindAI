from collections import defaultdict

from src.models import Chunk, Hit
from src.retrieval.common import Retriever


class HybridRetriever:
    def __init__(self, lexical: Retriever, dense: Retriever, constant: int = 60, depth: int = 30):
        self.retrievers = (lexical, dense)
        self.constant = constant
        self.depth = depth

    def search(self, question: str, k: int) -> list[Hit]:
        scores: dict[str, float] = defaultdict(float)
        chunks: dict[str, Chunk] = {}
        for retriever in self.retrievers:
            for hit in retriever.search(question, max(k, self.depth)):
                # Reciprocal rank fusion combines rank positions across incomparable score scales.
                scores[hit.chunk.id] += 1 / (self.constant + hit.rank)
                chunks[hit.chunk.id] = hit.chunk
        keys = sorted(scores, key=lambda key: (-scores[key], key))[:k]
        return [Hit(chunks[key], rank, scores[key]) for rank, key in enumerate(keys, 1)]
