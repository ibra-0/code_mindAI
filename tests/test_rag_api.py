from dataclasses import replace
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from src.api.main import create_app
from src.generation.llm_provider import HTTPProvider, ModelReply, ProviderError, parse_reply
from src.generation.rag_pipeline import answer_question
from src.ingestion.repository_loader import load_repository
from src.models import Turn
from src.retrieval.index import RepositoryIndex
from src.settings import Settings, project_env
from tests.test_retrieval import FIXTURE


def test_current_project_environment_takes_precedence_over_legacy(monkeypatch):
    monkeypatch.delenv("CODE_MIND_AI_LLM_MODEL", raising=False)
    monkeypatch.setenv("CODELENS_LLM_MODEL", "legacy")
    assert project_env("LLM_MODEL") == "legacy"
    monkeypatch.setenv("CODE_MIND_AI_LLM_MODEL", "current")
    assert project_env("LLM_MODEL") == "current"


class StubProvider:
    def __init__(self, reply):
        self.reply = reply

    def generate(self, messages):
        self.messages = messages
        return self.reply


@pytest.fixture
def offline_settings():
    return replace(Settings(), dense_enabled=False, local_root=FIXTURE.parent)


def test_citations_and_history_are_grounded(offline_settings):
    index = RepositoryIndex(load_repository(str(FIXTURE)), offline_settings)
    provider = StubProvider(ModelReply("Checks stock before reserving.", False, ("S1",)))
    answer = answer_question(index, "What does it check?", "tfidf", 3, offline_settings, provider,
                             (Turn("How does reserve_item work?", "Previous answer."),))
    assert not answer.abstained and answer.citations[0].path
    assert answer.citations[0].chunk_id == answer.included[0].chunk.id
    assert "untrusted data" in provider.messages[0]["content"]
    payload = json.loads(provider.messages[1]["content"])
    assert payload["previous_questions"] == ["How does reserve_item work?"]
    assert payload["evidence"]["S1"]["source"]
    provider.reply = ModelReply("Proposed unsupported source.", False, ("S1", "S99"))
    invalid = answer_question(index, "How does reserve_item work?", "tfidf", 3, offline_settings, provider)
    assert invalid.abstained and not invalid.citations and invalid.valid_label_count == 1


def test_provider_parses_and_sends_expected_json():
    assert parse_reply('{"answer":"Yes","abstain":false,"citations":["S1"]}').citations == ("S1",)
    with pytest.raises(ProviderError):
        parse_reply('{"answer":"Yes","abstain":"false","citations":[]}')
    settings = replace(Settings(), provider="ollama", llm_model="fixture")
    provider = HTTPProvider(settings)

    def send(request):
        body = json.loads(request.content)
        assert request.url.path == "/api/chat"
        assert body["format"]["type"] == "object"
        assert body["options"]["seed"] == 42
        return httpx.Response(200, json={"message": {"content": '{"answer":"Yes","abstain":false,"citations":[]}'}})

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        provider.client.close()
        provider.client = client
        assert provider.generate([]).answer == "Yes"


def test_api_provider_uses_chat_completions():
    settings = replace(Settings(), provider="api", llm_model="fixture",
                       llm_url="https://service.example/v1", api_key="fixture-key")
    provider = HTTPProvider(settings)

    def send(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fixture-key"
        assert json.loads(request.content)["response_format"]["type"] == "json_object"
        message = {"content": '{"answer":"","abstain":true,"citations":[]}'}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        provider.client.close()
        provider.client = client
        assert provider.generate([]).abstain


def test_offline_smoke(offline_settings):
    with TestClient(create_app(offline_settings)) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/openapi.json").status_code == 200
        assert client.post("/repositories", json={"source": ".."}).status_code == 403
        queued = client.post("/repositories", json={"source": "demo"})
        assert queued.status_code == 202
        root = "/repositories/" + queued.json()["id"]
        ready = client.get(root + "/status").json()
        assert ready["state"] == "ready" and ready["files"] == 2
        assert client.get(root).json() == ready
        request = {"question": "How does reserve_item check stock?", "method": "tfidf", "top_k": 3}
        assert client.post(root + "/search", json=request).json()["results"]
        answer = client.post(root + "/ask", json=request).json()
        assert answer["answer"]["citations"]
        followup = {**request, "session_id": answer["session_id"], "question": "What does it check?"}
        assert client.post(root + "/ask", json=followup).json()["session_id"] == answer["session_id"]
        other_id = client.post("/repositories", json={"source": "demo"}).json()["id"]
        assert client.post(f"/repositories/{other_id}/ask", json=followup).status_code == 404
        assert client.post(root + "/search", json={**request, "top_k": 0}).status_code == 422
        assert client.post(root + "/search", json={**request, "method": "dense"}).status_code == 422


@pytest.mark.skipif(project_env("TEST_REAL_MODEL") != "1", reason="Requires cached MiniLM weights")
def test_dense_encoder_on_api_workers(offline_settings, tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    with TestClient(create_app(replace(offline_settings, dense_enabled=True, cache_dir=tmp_path))) as client:
        queued = client.post("/repositories", json={"source": "demo"})
        root = "/repositories/" + queued.json()["id"]
        assert client.get(root + "/status").json()["state"] == "ready"
        body = {"question": "How does reserve_item check stock?", "method": "hybrid"}
        assert client.post(root + "/ask", json=body).json()["answer"]["citations"]
