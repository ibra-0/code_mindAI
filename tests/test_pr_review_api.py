from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.models import Snapshot, SourceFile
from src.settings import Settings

TARGET = "https://github.com/owner/accounts"
PEER = "https://github.com/owner/payments"
PULL_URL = f"{TARGET}/pull/42"
REVIEW = "/architecture/impact/github"
DIFF = "/architecture/impact/diff"
BASE_TIP = "a" * 40
MERGE_BASE = "b" * 40
HEAD = "c" * 40
PEER_SHA = "d" * 40
ROUTE_PATH = "backend/app/routes.py"
MAIN_PATH = "backend/app/main.py"
CALL_PATH = "app/client.py"
CALL_SOURCE = (
    "import httpx\n\n"
    "def check_account():\n"
    '    return httpx.get("http://accounts:8000/v1/users/42")\n'
)


@pytest.fixture
def client():
    with TestClient(create_app(Settings(dense_enabled=False))) as test_client:
        yield test_client


def snapshot(source, revision, files, skipped=0):
    entries = tuple(SourceFile(path, text) for path, text in files.items())
    return Snapshot(source, revision, entries, sum(len(f.text.encode()) for f in entries), skipped)


def accounts(revision, prefix, resource):
    return snapshot(TARGET, revision, {
        MAIN_PATH: "from fastapi import FastAPI\n"
                   "from app.routes import router\n"
                   "from app.settings import settings\n\n"
                   "app = FastAPI()\n"
                   f"app.include_router(router, prefix={prefix})\n",
        ROUTE_PATH: "from fastapi import APIRouter\n\n"
                    "router = APIRouter()\n\n"
                    f'@router.get("/{resource}/{{user_id}}")\n'
                    "def account(user_id: int):\n"
                    "    return user_id\n",
    }, skipped=1)


def mock_pull(monkeypatch, before, after):
    metadata = {
        "slug": "owner/accounts", "number": 42, "url": PULL_URL, "title": "Rename users route",
        "base_sha": BASE_TIP, "merge_base": MERGE_BASE, "head_sha": HEAD,
        "changed_files": 2, "additions": 3, "deletions": 1,
    }
    reader = Mock(return_value=(metadata, before, after))
    monkeypatch.setattr("src.api.architecture.read_pull_request", reader)
    return reader


def scan(client, source, revision):
    response = client.post("/architecture/scan", json={"source": source, "revision": revision})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def read_source(client, id_, path):
    response = client.get(f"/architecture/{id_}/file", params={"path": path})
    assert response.status_code == 200, response.text
    return response.json()["text"]


def test_dynamic_route_and_diff_evidence_are_pinned(client, monkeypatch):
    before = accounts(MERGE_BASE, "settings.API_PREFIX", "users")
    after = accounts(HEAD, "settings.API_PREFIX", "members")
    reader = mock_pull(monkeypatch, before, after)

    response = client.post(REVIEW, json={"url": PULL_URL + "/files"})
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["host"] == "accounts"
    assert review["peers"] == {}
    assert review["added"] == review["removed"] == []
    assert review["pr"]["base_sha"] == BASE_TIP
    assert review["pr"]["changed_files"] == 2
    assert review["files"] == [{"path": ROUTE_PATH, "status": "modified"}]

    for side, key, revision, resource in (
        ("before", "partial_removed", MERGE_BASE, "users"),
        ("after", "partial_added", HEAD, "members"),
    ):
        [route] = review[key]
        assert route["route"].endswith(f"/{resource}/{{user_id}}")
        assert route["partial"] and route["dynamic"]
        assert route["path"] == ROUTE_PATH
        assert review[side]["commit"] == revision
        assert review[side]["source"] == TARGET
        assert review[side]["skipped"] == 1
        source = read_source(client, review[side]["id"], ROUTE_PATH)
        assert source.splitlines()[route["line"] - 1] == f'@router.get("/{resource}/{{user_id}}")'
        [mount] = route["via"]
        assert mount["path"] == MAIN_PATH
        main = read_source(client, review[side]["id"], MAIN_PATH)
        assert "prefix=settings.API_PREFIX" in main.splitlines()[mount["line"] - 1]

    params = {"before": review["before"]["id"], "after": review["after"]["id"], "path": ROUTE_PATH}
    response = client.get(DIFF, params=params)
    assert response.status_code == 200, response.text
    diff = response.json()
    assert not diff["truncated"]
    assert '-@router.get("/users/{user_id}")' in diff["lines"]
    assert '+@router.get("/members/{user_id}")' in diff["lines"]
    assert client.get(DIFF, params={**params, "path": "assets/banner.png"}).status_code == 404
    reader.assert_called_once_with(PULL_URL + "/files")


def test_static_route_reports_lost_pinned_peer_call(client, monkeypatch):
    before = accounts(MERGE_BASE, '"/v1"', "users")
    after = accounts(HEAD, '"/v1"', "members")
    reader = mock_pull(monkeypatch, before, after)
    snapshots = {
        (TARGET, BASE_TIP): accounts(BASE_TIP, '"/v1"', "base-tip-only"),
        (PEER, PEER_SHA): snapshot(PEER, PEER_SHA, {CALL_PATH: CALL_SOURCE}),
    }
    loader = Mock(side_effect=lambda source, revision, **kwargs: snapshots[source, revision])
    monkeypatch.setattr("src.api.architecture.load_repository", loader)
    target_id = scan(client, TARGET, BASE_TIP)
    peer_id = scan(client, PEER, PEER_SHA)
    services = [{"id": target_id, "host": "accounts"}, {"id": peer_id, "host": "payments"}]

    response = client.post(REVIEW, json={"url": PULL_URL, "services": services})
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["peers"] == {"payments": {"source": PEER, "commit": PEER_SHA, "id": peer_id}}
    assert review["before"]["matched"] == 1
    assert review["after"]["matched"] == 0
    [removed] = review["removed"]
    assert removed["route"] == "/v1/users/{user_id}"
    assert review["before"]["commit"] == MERGE_BASE
    assert review["after"]["commit"] == HEAD
    [caller] = removed["callers"]
    assert (caller["service"], caller["target"], caller["depth"]) == ("payments", "accounts", 1)
    assert caller["path"] == CALL_PATH
    pinned = read_source(client, review["peers"]["payments"]["id"], CALL_PATH)
    assert pinned == CALL_SOURCE
    assert "http://accounts:8000/v1/users/42" in pinned.splitlines()[caller["line"] - 1]
    review_data = client.post("/architecture/impact/review", json={"review_id": review["review_id"]}).json()
    risk = review_data["risks"][0]
    lost, consumer = (review_data["evidence"][label] for label in risk["citations"])
    assert lost["commit"] == MERGE_BASE and consumer["commit"] == PEER_SHA
    assert consumer["path"] == CALL_PATH and consumer["service"] == "payments"
    assert loader.call_count == 2
    reader.assert_called_once_with(PULL_URL)

    missing_target = client.post(REVIEW, json={"url": PULL_URL, "services": services[1:]})
    assert missing_target.status_code == 422
    assert "workspace" in missing_target.json()["detail"]
    reader.assert_called_once_with(PULL_URL)


def test_expired_workspace_fails_before_github_fetch(client, monkeypatch):
    reader = Mock()
    monkeypatch.setattr("src.api.architecture.read_pull_request", reader)
    response = client.post(REVIEW, json={"url": PULL_URL, "services": [{"id": "e" * 32, "host": "accounts"}]})
    assert response.status_code == 404
    assert "Snapshot expired" in response.json()["detail"]
    reader.assert_not_called()


def test_agent_uses_only_issued_ids_and_pinned_sources(client, monkeypatch):
    reader = mock_pull(monkeypatch, accounts(MERGE_BASE, '"/api"', "users"), accounts(HEAD, '"/api"', "members"))
    report = client.post(REVIEW, json={"url": PULL_URL}).json()
    endpoint = "/architecture/impact/review"
    body = {"review_id": report["review_id"]}
    assert client.post(endpoint, json={**body, "text": "invented"}).status_code == 422
    assert client.post(endpoint, json={"review_id": "0"*32}).status_code == 404
    assert client.post(endpoint, json={"review_id": "bad"}).status_code == 422
    result = client.post(endpoint, json=body).json()
    assert result["status"] == "offline"
    assert result["sampled"] == result["total"] == 1
    for item, side in zip(result["changes"], ["before", "after"], strict=True):
        site = result["evidence"][item["citations"][0]]
        assert site["side"] == side and site["commit"] == report[side]["commit"]
        assert site["path"] == ROUTE_PATH and site["line"] == 5 and "text" not in site
    reader.assert_called_once()
    for _ in range(12):
        client.post(REVIEW, json={"url": PULL_URL})
    assert client.post(endpoint, json=body).status_code == 404
