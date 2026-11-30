from pathlib import Path

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from src.api.main import create_app
from src.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


def test_streamlit_index_and_chat(monkeypatch):
    fixtures = ROOT / "tests/fixtures"
    with TestClient(create_app(Settings(dense_enabled=False, local_root=fixtures))) as client:
        def request(method, url, json=None, timeout=None):
            route = url.split("http://127.0.0.1:8000", 1)[1]
            if method == "POST" and route == "/repositories":
                json = {"source": "demo"}
            return client.request(method, route, json=json)

        monkeypatch.setenv("CODE_MIND_AI_API_URL", "http://127.0.0.1:8000")
        monkeypatch.setattr("httpx.request", request)
        ui = AppTest.from_file(str(ROOT / "app/streamlit_app.py")).run()
        assert not ui.exception
        ui.button[0].click().run()
        assert not ui.exception
        assert any(metric.label == "Chunks" for metric in ui.metric)
        ui.chat_input[0].set_value("How does reserve_item check stock?").run()
        assert not ui.exception
        assert any("reserve_item" in text.value for text in ui.text)
        assert any("Retrieved source" in expander.label for expander in ui.expander)
        assert len(ui.session_state["conversations"]) == 1
