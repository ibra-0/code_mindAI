from src.models import Chunk, Hit
from src.retrieval.lexical_reranker import CANDIDATE_DEPTH, LexicalReranker


class StubRetriever:
    def __init__(self, hits):
        self.hits = hits
        self.calls = []

    def search(self, question, k):
        self.calls.append((question, k))
        return self.hits[:k]


def test_lexical_reranking_promotes_matching_symbol_and_keeps_dense_candidates():
    common = Chunk("common", "faq.md", 1, 2, "Accounts can be registered.")
    symbol = Chunk("symbol", "users.py", 3, 4, "def register_user():\n    return User()", "register_user")
    bm25_only = Chunk("other", "tools.py", 1, 2, "register_user")
    dense = StubRetriever([Hit(common, 1, 0.60), Hit(symbol, 2, 0.53)])
    lexical = StubRetriever([Hit(bm25_only, 1, 5.1), Hit(symbol, 2, 4.9)])
    query = "What does `register_user` return?"
    results = LexicalReranker(dense, lexical).search(query, 2)
    assert [hit.chunk for hit in results] == [symbol, common]
    assert [hit.rank for hit in results] == [1, 2]
    assert dense.calls == lexical.calls == [(query, CANDIDATE_DEPTH)]


def test_lexical_reranking_preserves_dense_order_without_lexical_evidence():
    first = Chunk("z", "src/hello.py", 1, 1, "message = 'hi'")
    second = Chunk("a", "src/world.py", 1, 1, "message = 'hello'")
    dense = StubRetriever([Hit(first, 1, 0.4), Hit(second, 2, 0.4)])
    reranker = LexicalReranker(dense, StubRetriever([]))
    assert reranker.search("What is it?", 0) == []
    assert dense.calls == []
    assert [hit.chunk for hit in reranker.search("What is it?", 2)] == [first, second]
