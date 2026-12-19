import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from src.api.main import create_app
from src.settings import ROOT, Settings
from tests.test_retrieval import FIXTURE, KeywordVectors


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setenv("CODE_MIND_AI_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setattr("src.api.main.EmbeddingModel", lambda _: KeywordVectors())
    verdict = {"answerable": True, "covered": True}
    calls = []
    with TestClient(create_app(Settings(local_root=FIXTURE.parent))) as client:
        def request(method, url, json=None, timeout=None):
            route = url.split("http://127.0.0.1:8000", 1)[1]
            calls.append((route, json))
            if method == "POST" and route == "/repositories":
                json = {"source": FIXTURE.name}
            if route.endswith("/answerability"):
                if not verdict:
                    return httpx.Response(503, request=httpx.Request(method, url),
                                          json={"detail": "Classifier unavailable."})
                response = client.request(method, route, json=json)
                data = response.json()
                for key, value in verdict.items():
                    data["predictions"][key]["positive"] = value
                return httpx.Response(200, request=httpx.Request(method, url), json=data)
            return client.request(method, route, json=json)

        monkeypatch.setattr("httpx.request", request)
        ui = AppTest.from_file(str(ROOT / "app/streamlit_app.py")).run()
        ui.button[0].click().run()
        assert not ui.exception
        yield ui, verdict, calls


def test_default_advisory_generates_even_with_low_coverage(chat):
    ui, verdict, calls = chat
    verdict["covered"] = False
    assert ui.radio[0].value == "Evidence check"
    question = "How does reserve_item check stock?"
    ui.chat_input[0].set_value(question).run()
    posts = [(url.rsplit("/", 1)[1], json) for url, json in calls if url.endswith(("/answerability", "/ask"))]
    assert posts == [("answerability", {"question": question}), ("ask", {
        "question": question, "method": "dense", "top_k": 5, "session_id": None, "standalone": True,
    })]
    assert any(item.value == "May be incomplete" for item in ui.text)
    assert any("Retrieved source" in item.label for item in ui.expander)
    assert not ui.exception


@pytest.mark.parametrize("failed_check", ["answerable", "covered", None])
def test_required_evidence_skips_generation_and_persists_verdict(chat, failed_check):
    ui, verdict, calls = chat
    if failed_check is None:
        verdict.clear()
    else:
        verdict[failed_check] = False
    ui.radio[0].set_value("Require evidence").run()
    ui.chat_input[0].set_value("How does reserve_item check stock?").run()
    assert any(route.endswith("/answerability") for route, _ in calls)
    assert not any(route.endswith("/ask") for route, _ in calls)
    expected = "Evidence check unavailable" if failed_check is None else "Answer skipped"
    assert expected in ui.warning[0].value
    if failed_check is not None:
        assert any("Ranked source" in item.label for item in ui.expander)
    ui.radio[0].set_value("Standard chat").run()
    assert expected in ui.warning[0].value
    assert not ui.exception


def test_switching_modes_preserves_the_standard_chat_session(chat):
    ui, _, calls = chat
    ui.radio[0].set_value("Standard chat").run()
    ui.chat_input[0].set_value("How does reserve_item check stock?").run()
    session, = [c["session"] for c in ui.session_state["conversations"].values()]
    assert session
    ui.radio[0].set_value("Require evidence").run()
    ui.chat_input[0].set_value("How does reserve_item check stock?").run()
    ui.radio[0].set_value("Standard chat").run()
    ui.chat_input[0].set_value("What is its return value?").run()
    asks = [payload for path, payload in calls if path.endswith("/ask")]
    assert len(asks) == 3
    assert asks[1]["standalone"] and asks[1]["session_id"] is None
    assert asks[2]["session_id"] == session and not asks[2].get("standalone")
    assert not ui.exception
