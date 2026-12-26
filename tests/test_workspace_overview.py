import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.architecture.overview import workflow_outline
from src.settings import Settings
from tests.test_retrieval import KeywordVectors

PATH = ".github/workflows/deploy.yml"
WORKFLOW = """name: Publish
on:
  push:
    branches: [master]
  pull_request:
    paths: [src/**]
jobs:
  build:
    name: Build container
    steps:
      - uses: actions/checkout@v3
      - name: Publish container
        run: docker push example
"""


def test_workflow_events_and_step_locations():
    data = workflow_outline(PATH, WORKFLOW)
    assert not data["partial"]
    assert data["name"] == "Publish"
    assert data["events"] == [
        {"name": "push", "filters": ["branches master"], "line": 3},
        {"name": "pull_request", "filters": ["paths src/**"], "line": 5},
    ]
    assert data["jobs"] == [{"name": "Build container", "line": 8, "steps": [
        {"name": "actions/checkout@v3", "line": 11}, {"name": "Publish container", "line": 12}]}]


@pytest.mark.parametrize("invalid", [
    "name: [", "on: push\non: release\njobs: {build: {}}", "on: &a [*a]", "on: [push]\njobs: []",
])
def test_unreadable_outline_does_not_block_file_inspection(invalid):
    data = workflow_outline(PATH, invalid)
    assert data["partial"] and data["path"] == PATH
    assert not data["jobs"] and not data["events"]


def test_scan_and_ranked_search_use_the_same_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr("src.api.architecture.ROOT", tmp_path)
    # Use a bundled fixture path so the public endpoint still rejects arbitrary paths.
    root = tmp_path / "examples/shop/orders"
    (root / PATH).parent.mkdir(parents=True)
    (root / PATH).write_text(WORKFLOW)
    monkeypatch.setattr("src.api.main.EmbeddingModel", lambda _: KeywordVectors())
    with TestClient(create_app(Settings())) as client:
        data = client.post("/architecture/scan", json={"source": "example:orders"}).json()
        assert data["workflows"] == [workflow_outline(PATH, WORKFLOW)]
        payload = {"id": data["id"], "question": "Which step publishes the container?"}
        result = client.post("/architecture/ranked-ask", json=payload).json()
        assert result["status"] == "offline" and result["predictions"] is None
        assert result["sources"][0]["path"] == PATH
        assert result["sources"][0]["reason"] == "Reranked match 1"
        assert client.post("/architecture/ranked-ask", json=dict(payload, strict=True)).status_code == 422
        assert client.post("/architecture/ranked-ask", json=dict(payload, id="0"*32)).status_code == 404


def test_expand_keeps_large_file_hits_and_merges_short_file_matches():
    from src.ingestion.chunker import chunk_file
    from src.models import Hit, Snapshot, SourceFile
    from src.retrieval.context import expand_short_files

    short = SourceFile("main.py", "start = 1\n" * 45 + "end = 2\n")
    long = SourceFile("more.rs", "let a = 1;\n" * 101)
    data = Snapshot("test", None, (short, long), 0, 0)
    hits = [Hit(chunk, i, 1.0 / i) for i, chunk in enumerate(
        chunk_file(short)[:2] + chunk_file(long)[:2], 1)]
    result = expand_short_files(hits, data)
    assert len(result) == 3
    assert result[0].chunk.end_line == 46
    assert result[0].chunk.text.endswith("end = 2")
    assert [h.chunk for h in result[1:]] == [h.chunk for h in hits[2:]]
    assert [h.rank for h in result] == [1, 2, 3]
