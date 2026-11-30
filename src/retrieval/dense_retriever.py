import numpy as np

from src.embeddings.embedding_model import EmbeddingModel
from src.models import Chunk, Hit


class DenseRetriever:
    def __init__(self, chunks: tuple[Chunk, ...], embeddings: EmbeddingModel):
        import faiss

        self.chunks = chunks
        self.embeddings = embeddings
        vectors = np.ascontiguousarray(embeddings.encode_chunks(chunks), dtype=np.float32)
        # Inner product over unit vectors is cosine similarity. IndexFlatIP is exact CPU search.
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    def search(self, question: str, k: int) -> list[Hit]:
        vector = np.ascontiguousarray(self.embeddings.encode([question]), dtype=np.float32)
        scores, indices = self.index.search(vector, min(k, len(self.chunks)))
        return [Hit(self.chunks[i], rank, float(score))
                for rank, (i, score) in enumerate(zip(indices[0], scores[0]), 1)]
