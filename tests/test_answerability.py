"""Checks for the archived evaluation, logistic export and advisory API."""
import json

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from evaluation.train_answerability import COLUMNS, OUT, TARGETS, estimator, inputs, summarize
from src.api.main import create_app
from src.retrieval.answerability import predict
from src.settings import Settings
from tests.test_retrieval import FIXTURE, KeywordVectors


def test_archive_has_one_prediction_per_method_and_item():
    frame, info = inputs()
    assert len(frame) == frame.id.nunique() == 200
    assert frame.repo.nunique() == 5 and frame.answerable.sum() == 130
    assert set(COLUMNS).isdisjoint({"answerable", "covered", "repo", "id", "question"})
    audit = json.loads((OUT / "retrieval.json").read_text())
    for row in frame.itertuples():
        item = audit[row.id]
        assert item["repo"] == row.repo and len(item["dense"]) == info["depth"]
        assert row.covered == (item["metrics"].get("recall") == 1.0)
    predictions = pd.read_csv(OUT / "predictions.csv")
    assert set(predictions.target) == set(TARGETS)
    assert predictions.groupby(["target", "model"]).ngroups == 14
    for (target, _), group in predictions.groupby(["target", "model"]):
        joined = group.merge(frame, on=["repo", "id"], validate="one_to_one")
        assert len(joined) == len(group) == len(frame)
        assert (joined.actual == joined[target]).all()
        assert (joined.predicted == (joined.score >= joined.cutoff)).all()
    pd.testing.assert_frame_equal(summarize(predictions, ["target", "model"]),
                                  pd.read_csv(OUT / "summary.csv").drop(columns="mean_repo_ba"), atol=1e-6)


def test_export_matches_refit():
    frame, info = inputs()
    bundle = json.loads((OUT / "classifier.json").read_text())
    assert bundle["table_sha256"] == info["table_sha256"]
    for target in TARGETS:
        model = estimator("logistic", bundle["models"][target]["C"])
        x = frame[COLUMNS].to_numpy()
        expected = model.fit(x, frame[target]).predict_proba(x)[:, 1]
        scores = [predict(bundle, row)[target]["score"] for row in frame[COLUMNS].to_dict("records")]
        np.testing.assert_allclose(expected, scores, atol=1e-7)


@pytest.mark.parametrize("options,expected", [({}, 200), ({"dense_enabled": False}, 422), ({"overlap": 3}, 409)])
def test_advisory_predictions(monkeypatch, options, expected):
    monkeypatch.setattr("src.api.main.EmbeddingModel", lambda _: KeywordVectors())
    client = TestClient(create_app(Settings(local_root=FIXTURE.parent, **options)))
    repo = client.post("/repositories", json={"source": FIXTURE.name}).json()["id"]
    url = f"/repositories/{repo}/answerability"
    response = client.post(url, json={"question": "How does reserve_item check stock?"})
    assert response.status_code == expected
    if expected == 200:
        result = response.json()
        assert 0 < len(result["dense_hits"]) <= 5 and not result["calibrated"]
        assert set(result["predictions"]) == set(TARGETS)
        for value in result["predictions"].values():
            assert 0 <= value["score"] <= 1 and value["positive"] == (value["score"] >= 0.5)
