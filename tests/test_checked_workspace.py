import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.generation.llm_provider import ModelReply
from src.settings import Settings
from tests.test_retrieval import KeywordVectors


@pytest.mark.parametrize("answerable,covered,strict,expected", [
    (False, True, True, "blocked"),
    (True, False, True, "blocked"),
    (False, False, False, "answered"),
    (True, True, True, "answered"),
])
def test_checked_ask_uses_only_selected_snapshot(monkeypatch, answerable, covered, strict, expected):
    calls = []

    class Provider:
        def generate(self, messages):
            calls.append(messages)
            return ModelReply("A payment is requested.", False, ("S1",))

    monkeypatch.setattr("src.api.main.EmbeddingModel", lambda _: KeywordVectors())
    monkeypatch.setattr("src.api.main.make_provider", lambda _: Provider())
    monkeypatch.setattr("src.api.classifier.predict", lambda *_: {
        "answerable": {"positive": answerable}, "covered": {"positive": covered}})
    with TestClient(create_app(Settings())) as client:
        repo = client.post("/architecture/scan", json={"source": "example:orders"}).json()
        payload = {"id": repo["id"], "question": "How are payments used?", "strict": strict}
        response = client.post("/architecture/checked-ask", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == expected and 1 <= len(data["sources"]) <= 5
        assert len(calls) == int(expected == "answered")
        assert bool(data["answer"]) == bool(calls)
        assert all(hit["path"] in repo["files"] and hit["line"] <= hit["end"] for hit in data["sources"])
        assert data["sources"][0]["label"] == ("S1" if calls else None)


def test_no_dense_mode_does_not_call_provider():
    with TestClient(create_app(Settings(dense_enabled=False))) as client:
        repo = client.post("/architecture/scan", json={"source": "example:accounts"}).json()
        payload = {"id": repo["id"], "question": "Who handles account limits?"}
        assert client.post("/architecture/checked-ask", json=payload).status_code == 422
        payload["id"] = "0" * 32
        assert client.post("/architecture/checked-ask", json=payload).status_code == 404
