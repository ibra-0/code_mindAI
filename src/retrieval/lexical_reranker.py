"""Promote Dense candidates with supporting code, file and symbol matches."""

from dataclasses import dataclass
import re

from src.models import Hit
from src.retrieval.answerability import terms
from src.retrieval.common import Retriever

CANDIDATE_DEPTH = 40
NAME_TOKEN = re.compile(r"[\w./-]+")


@dataclass(frozen=True)
class RerankWeights:
    text: float = 0.05
    metadata: float = 0.10
    bm25: float = 0.12


def rerank_candidates(
    question: str, dense: list[Hit], lexical: list[Hit], k: int, weights: RerankWeights,
) -> list[Hit]:
    if k <= 0:
        return []
    query = terms(question)
    query_size = max(len(query), 1)
    named_references = {token for token in NAME_TOKEN.findall(question)
                        if any(separator in token[1:-1] for separator in "./_")}
    names = [re.compile(r"\b" + re.escape(name) + r"\b") for name in sorted(named_references)]
    lexical_ranks = {hit.chunk.id: hit.rank for hit in lexical}

    def score(hit: Hit) -> float:
        chunk = hit.chunk
        metadata = f"{chunk.path} {chunk.symbol or ''}"
        text_match = len(query & terms(chunk.search_text)) / query_size
        metadata_match = len(query & terms(metadata)) / query_size
        if any(name.search(metadata) or name.search(chunk.text) for name in names):
            metadata_match = 1.0
        rank = lexical_ranks.get(chunk.id)
        lexical_match = 1 / rank**0.5 if rank is not None else 0.0
        return hit.score + weights.text * text_match + weights.metadata * metadata_match + weights.bm25 * lexical_match

    # Stable sorting uses the existing Dense order as the tie-breaker.
    scored = [(score(hit), hit) for hit in dense]
    ranked = sorted(scored, key=lambda item: item[0], reverse=True)
    return [Hit(hit.chunk, rank, value) for rank, (value, hit) in enumerate(ranked[:k], 1)]


class LexicalReranker:
    def __init__(self, dense: Retriever, bm25: Retriever, weights: RerankWeights = RerankWeights()):
        self.dense = dense
        self.bm25 = bm25
        self.weights = weights

    def search(self, question: str, k: int) -> list[Hit]:
        if k <= 0:
            return []
        depth = max(k, CANDIDATE_DEPTH)
        return rerank_candidates(question, self.dense.search(question, depth),
                                 self.bm25.search(question, depth), k, self.weights)
