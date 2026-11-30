import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from src.models import Chunk, Hit
from src.retrieval.common import rank_scores, tokenize


class TfidfRetriever:
    def __init__(self, chunks: tuple[Chunk, ...]):
        self.chunks = chunks
        self.vectorizer = TfidfVectorizer(tokenizer=tokenize, token_pattern=None, norm="l2", lowercase=False)
        self.matrix = self.vectorizer.fit_transform([chunk.search_text for chunk in chunks])

    def search(self, question: str, k: int) -> list[Hit]:
        query = self.vectorizer.transform([question])
        # Normalized TF-IDF makes the dot product equal cosine similarity.
        scores = np.asarray((self.matrix @ query.T).toarray()).ravel()
        return rank_scores(self.chunks, scores, k)
