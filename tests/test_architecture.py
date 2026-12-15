import json

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.architecture.analyze import analyze
from src.architecture.graph import Anchor, Graph
from src.architecture.retrieval import GraphIndex
from src.generation.llm_provider import ModelReply, ProviderError
from src.models import Snapshot, SourceFile
from src.settings import Settings


@pytest.fixture
def shop():
    client = TestClient(create_app(Settings(dense_enabled=False)))
    services = []
    for host in ("orders", "payments", "inventory", "accounts"):
        repo = client.post("/architecture/scan", json={"source": "example:" + host}).json()
        services.append({"id": repo["id"], "host": host})
    return client, {"services": services}


def test_trail_and_upstream_change_are_route_specific(shop):
    client, body = shop
    edges = client.post("/architecture/map", json=body).json()["edges"]
    assert len(edges) == 4 and edges[0]["handler"]["via"]
    anchor = dict(repo=0, path="app/routes.py", route=0)
    steps = client.post("/architecture/trail", json=dict(body, anchor=anchor)).json()["steps"]
    assert [(s["repo"], s["depth"]) for s in steps] == [(0, 0), (1, 1), (2, 1), (3, 2), (3, 2)]
    anchor["repo"] = 3
    result = client.post("/architecture/trail", json=dict(body, anchor=anchor, impact=True)).json()
    assert [s["repo"] for s in result["steps"]] == [3, 1, 0]
    assert result["steps"][1]["site"]["function"] == "create_charge"
    anchor["route"] = 999
    assert client.post("/architecture/trail", json=dict(body, anchor=anchor)).status_code == 422


def test_offline_qa_and_changed_hosts(shop):
    client, body = shop
    data = client.post("/architecture/ask", json=dict(body, question="How does place_order work?")).json()
    assert data["status"] == "offline" and not data["answer"]
    assert {0, 1, 2, 3} <= {s["repo"] for s in data["sources"]}
    assert any(s["reason"].startswith("2 hops") for s in data["sources"])
    assert client.post("/architecture/explain", json=dict(body, edge=999)).status_code == 422
    body["services"][2]["host"] = "payments"
    changed = client.post("/architecture/map", json=body).json()
    assert len(changed["edges"]) == 2 and len(changed["unresolved"]) == 2
    unknown = client.post("/architecture/ask", json=dict(body, question="unmatchedwordxyz")).json()
    assert unknown["status"] == "empty"


def local_index():
    files = (SourceFile("start.py", "from helper import clean as trim\ndef normalize(x):\n    return trim(x)"),
             SourceFile("helper.py", "def clean(y):\n    return y.strip()"))
    snap = Snapshot("demo", None, files, 90, 0)
    graph = Graph([("demo", analyze(snap))])
    return GraphIndex(graph, [snap], Settings())


def test_expansion_adds_a_non_matching_definition_and_sends_the_relation():
    index = local_index()
    question = "normalize"
    assert len(index.search(question, expand=False).hits) == 1
    evidence = index.search(question)
    assert any(h.chunk.symbol == "clean" for h in evidence.hits)

    class Model:
        def generate(self, messages):
            rows = json.loads(messages[-1]["content"])["evidence"]
            assert {"relation": "calls", "to": "S2"} in rows["S1"]["static_links"]
            return ModelReply("It strips whitespace.", False, ("S1", "S2"))

    result = index.describe(evidence, question, Model())
    assert result["status"] == "generated"
    assert [s["path"] for s in result["sources"] if s["label"]] == ["start.py", "helper.py"]


@pytest.mark.parametrize("reply", [ModelReply("It works.", False, ("S999",)),
                                   ModelReply("Call invented_api.", False, ("S1",)), None])
def test_walkthrough_falls_back_to_code_when_generation_fails(reply):
    class Model:
        def generate(self, messages):
            if reply is None:
                raise ProviderError("error")
            return reply

    result = local_index().explain(Model(), 0, None)
    assert result["answer"] is None and result["sources"]
    assert result["status"] == ("insufficient" if reply else "unavailable")


def test_cycles_shadowing_and_limited_trails():
    files = (SourceFile("a.py", "from b import g\ndef f(): return g()\ndef shadow(g): return g()"),
             SourceFile("b.py", "from a import f\ndef g(): return f()"))
    graph = Graph([("demo", analyze(Snapshot("demo", None, files, 90, 0)))])
    assert len([e for e in graph.links if e["kind"] == "call"]) == 2
    assert len(graph.trail(Anchor(0, "a.py"))["steps"]) == 5
    assert graph.trail(Anchor(0, "a.py"), limit=1)["truncated"]


def test_fastapi_dependency_and_annotated_repository_method():
    files = (
        SourceFile("main.py", """from fastapi import FastAPI, Depends
from helpers import Repo, filters
app = FastAPI()
@app.get("/items")
def items(repo: Repo, query=Depends(filters)):
    return repo.list_items(query)
"""),
        SourceFile("helpers.py", """def filters():
    return {}
class Repo:
    def list_items(self, query):
        return []
"""))
    graph = Graph([("shop", analyze(Snapshot("shop", None, files, 280, 0)))])
    steps = graph.trail(Anchor(0, "main.py", route=0))["steps"][1:]
    assert [s["site"]["function"] for s in steps] == ["filters", "Repo.list_items"]
    assert [graph.links[s["edge"]]["kind"] for s in steps] == ["depends", "call"]


def test_only_span_local_imports_can_expand_a_match():
    index = local_index()
    graph = index.graph
    neighbors = graph.neighbors(0, "start.py", 2, 3)
    assert [graph.links[i]["kind"] for i in neighbors] == ["call"]
    assert graph.neighbors(0, "start.py", 20, 24) == []


def test_step_uses_only_selected_request_and_handles_utf8_columns():
    files = (SourceFile("main.py", """from fastapi import FastAPI
import httpx
app = FastAPI()
def buy():
    ответ = httpx.post("http://shop/pay", json={"amount": 12})
    httpx.post("http://shop/other")
@app.post("/pay")
def receive():
    return {"status": "ok"}
"""),)
    snap = Snapshot("shop", None, files, 235, 0)
    index = GraphIndex(Graph([("shop", analyze(snap))]), [snap], Settings())

    class Inspector:
        def generate(self, messages):
            evidence = json.loads(messages[-1]["content"])["evidence"]
            assert evidence["S1"]["lines"] == [5, 5]
            assert evidence["S1"]["source"] == 'httpx.post("http://shop/pay", json={"amount": 12})'
            assert "def receive" in evidence["S2"]["source"]
            return ModelReply("It sends the amount.", False, ("S1", "S2"))

    assert index.explain(Inspector(), 0, None)["status"] == "generated"
