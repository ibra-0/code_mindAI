from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from evaluation.metrics import retrieval_metrics
from src.ingestion.repository_loader import load_repository
from src.models import Chunk, Hit
from src.retrieval.common import tokenize
from src.retrieval.index import RepositoryIndex
from src.settings import Settings

FIXTURE = Path(__file__).parent / "fixtures/demo"


class KeywordVectors:
    """Fixed unit vectors for testing FAISS and fusion entirely offline."""

    def encode(self, texts):
        rows = np.asarray([[float("reserve" in text), 1.0] for text in texts], dtype=np.float32)
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)

    def encode_chunks(self, chunks):
        return self.encode([chunk.search_text for chunk in chunks])


def test_all_retrievers_return_consistent_hits():
    index = RepositoryIndex(load_repository(str(FIXTURE)), Settings(), KeywordVectors())
    assert set(index.methods) == {"tfidf", "bm25", "dense", "hybrid"}
    for retriever in index.methods.values():
        hits = retriever.search("reserve_item stock", 2)
        assert 1 <= len(hits) <= 2
        assert [hit.rank for hit in hits] == list(range(1, len(hits) + 1))
        assert all(hit.chunk.start_line > 0 and hit.chunk.id for hit in hits)
        assert hits == retriever.search("reserve_item stock", 2)
    assert tokenize("getHTTPResponse reserve_item") == [
        "gethttpresponse", "get", "http", "response", "reserve_item", "reserve", "item",
    ]


def test_span_recall_deduplicates_overlapping_chunks():
    hits = [Hit(Chunk("a", "wrong.py", 1, 5, "text"), 1, 1),
            Hit(Chunk("b", "right.py", 2, 4, "text"), 2, 0.9),
            Hit(Chunk("c", "right.py", 3, 5, "text"), 3, 0.8)]
    spans = [{"path": "right.py", "start_line": 4, "end_line": 6},
             {"path": "other.py", "start_line": 1, "end_line": 5}]
    assert retrieval_metrics(hits, spans) == {"hit_rate": 1, "recall": 0.5, "mrr": 0.5}


def test_embedding_cache_reuses_saved_vectors(tmp_path, monkeypatch):
    from src.embeddings.embedding_model import EmbeddingModel

    embeddings = EmbeddingModel(replace(Settings(), cache_dir=tmp_path))
    chunks = (Chunk("a", "app.py", 1, 1, "return reserve"),)
    monkeypatch.setattr(embeddings, "encode", KeywordVectors().encode)
    computed = embeddings.encode_chunks(chunks)
    monkeypatch.setattr(embeddings, "encode", lambda _: pytest.fail("cache was not reused"))
    np.testing.assert_array_equal(computed, embeddings.encode_chunks(chunks))


def test_bm25_common_term_still_matches_in_tiny_corpus():
    from src.retrieval.bm25_retriever import Bm25Retriever

    chunks = tuple(Chunk(str(i), "shared.py", i, i, "shared") for i in (1, 2))
    retriever = Bm25Retriever(chunks)
    assert [hit.chunk for hit in retriever.search("shared", 5)] == list(chunks)
    assert not retriever.search("absent", 5)


def test_embedding_cache_rebuilds_nonunit_vectors(tmp_path, monkeypatch):
    from src.embeddings.embedding_model import EmbeddingModel

    embeddings = EmbeddingModel(replace(Settings(), cache_dir=tmp_path))
    chunks = (Chunk("a", "app.py", 1, 1, "return reserve"),)
    monkeypatch.setattr(embeddings, "encode", KeywordVectors().encode)
    expected = embeddings.encode_chunks(chunks)
    cache, = tmp_path.glob("*.npy")
    np.save(cache, expected * 2, allow_pickle=False)
    np.testing.assert_array_equal(embeddings.encode_chunks(chunks), expected)
    np.testing.assert_array_equal(np.load(cache, allow_pickle=False), expected)
