from rank_bm25 import BM25Okapi

from src.models import Chunk, Hit
from src.retrieval.common import rank_scores, tokenize


class Bm25Retriever:
    def __init__(self, chunks: tuple[Chunk, ...]):
        self.chunks = chunks
        # Treat path and symbol as lexical fields in the same searchable document.
        self.index = BM25Okapi([tokenize(chunk.search_text) for chunk in chunks])
        # Okapi's common-term IDF floor can itself be nonpositive in small corpora.
        # Keep real matches distinguishable from zero-score chunks without adding weight
        # to terms whose IDF is already positive.
        for term, weight in self.index.idf.items():
            if weight <= 0:
                self.index.idf[term] = 1e-12

    def search(self, question: str, k: int) -> list[Hit]:
        return rank_scores(self.chunks, self.index.get_scores(list(dict.fromkeys(tokenize(question)))), k)
