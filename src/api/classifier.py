"""Shared contract for single-snapshot classifier requests."""
import json

from fastapi import HTTPException

from src.retrieval.answerability import DEPTH, features, predict, retrieve
from src.settings import ROOT


def classifier(settings):
    if not settings.dense_enabled:
        raise HTTPException(422, "Enable dense indexing to check evidence.")
    path = ROOT / "results" / "answerability" / "classifier.json"
    if not path.is_file():
        raise HTTPException(503, "Missing classifier. Run python -m evaluation.train_answerability.")
    bundle = json.loads(path.read_text())
    keys = ("chunk_size", "overlap", "embedding_model", "embedding_revision")
    if (any(bundle[key] != getattr(settings, key) for key in keys)
            or bundle["depth"] != DEPTH or bundle["features"] != list(features("", [], []))):
        raise HTTPException(409, "The index settings or features differ from classifier training.")
    return bundle


def check(bundle, index, question):
    values, hits = retrieve(index, question)
    return predict(bundle, values), hits
