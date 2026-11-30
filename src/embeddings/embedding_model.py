import hashlib
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from threading import Lock, current_thread, main_thread

import numpy as np

from src.models import Chunk
from src.settings import Settings


class EmbeddingModel:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._lock = Lock()

    def encode(self, texts: list[str]) -> np.ndarray:
        # Loading is lazy so sparse retrieval works without model weights.
        with self._lock:
            if self._model is None:
                import torch
                from sentence_transformers import SentenceTransformer

                if (
                    sys.platform == "darwin"
                    and self.settings.embedding_device == "cpu"
                    and current_thread() is not main_thread()
                ):
                    # The macOS CPU build can crash in layer normalization when launched
                    # from a server worker with multiple PyTorch intra-op threads.
                    torch.set_num_threads(1)
                self._model = SentenceTransformer(
                    self.settings.embedding_model,
                    revision=self.settings.embedding_revision,
                    device=self.settings.embedding_device,
                    trust_remote_code=False,
                    model_kwargs={"use_safetensors": True},
                )
            # Unit vectors let the FAISS inner product implement cosine similarity.
            return np.asarray(self._model.encode(
                texts, batch_size=self.settings.batch_size, normalize_embeddings=True,
                show_progress_bar=False, convert_to_numpy=True,
            ), dtype=np.float32)

    def encode_chunks(self, chunks: tuple[Chunk, ...]) -> np.ndarray:
        identity = "\n".join([
            "code-with-path-and-symbol-v1",
            self.settings.embedding_model,
            str(self.settings.embedding_revision),
            *(f"{chunk.id}:{chunk.symbol}" for chunk in chunks),
        ])
        digest = hashlib.sha256(identity.encode()).hexdigest()
        directory = self.settings.cache_dir
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{digest}.npy"
        try:
            cached = np.load(path, allow_pickle=False)
            if (isinstance(cached, np.ndarray) and cached.ndim == 2 and cached.shape[1]
                    and len(cached) == len(chunks) and cached.dtype == np.float32
                    and np.allclose(np.linalg.norm(cached, axis=1), 1, atol=1e-4, rtol=0)):
                return cached
            if isinstance(cached, np.lib.npyio.NpzFile):
                cached.close()
        except (OSError, ValueError):
            pass
        vectors = self.encode([chunk.search_text for chunk in chunks])
        # Atomic publication keeps parallel index builds from reading half-written matrices.
        with NamedTemporaryFile(dir=directory, suffix=".npy", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                np.save(stream, vectors, allow_pickle=False)
                stream.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return vectors
