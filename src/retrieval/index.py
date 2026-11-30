from collections.abc import Callable

from src.embeddings.embedding_model import EmbeddingModel
from src.ingestion.chunker import chunk_file
from src.models import Method, Snapshot
from src.retrieval.bm25_retriever import Bm25Retriever
from src.retrieval.common import Retriever
from src.retrieval.dense_retriever import DenseRetriever
from src.retrieval.hybrid_retriever import HybridRetriever
from src.retrieval.tfidf_retriever import TfidfRetriever
from src.settings import Settings


class RepositoryIndex:
    def __init__(self, snapshot: Snapshot, settings: Settings, embeddings: EmbeddingModel | None = None,
                 progress: Callable[[str], None] | None = None):
        self.snapshot = snapshot
        if progress:
            progress("chunking")
        chunks = []
        for file in snapshot.files:
            chunks.extend(chunk_file(file, settings.chunk_size, settings.overlap))
            if len(chunks) > 25_000:
                raise ValueError("Repository exceeds the 25,000 chunk limit.")
        self.chunks = tuple(chunks)
        if not self.chunks:
            raise ValueError("No source chunks could be built.")
        if progress:
            progress("lexical indexing")
        bm25 = Bm25Retriever(self.chunks)
        self.methods: dict[Method, Retriever] = {"tfidf": TfidfRetriever(self.chunks), "bm25": bm25}
        if settings.dense_enabled:
            if progress:
                progress("embedding and vector indexing")
            dense = DenseRetriever(self.chunks, embeddings or EmbeddingModel(settings))
            self.methods.update(dense=dense, hybrid=HybridRetriever(bm25, dense, settings.rrf_constant, settings.fusion_depth))
