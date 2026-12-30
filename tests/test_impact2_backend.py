from unittest.mock import Mock

import pytest

from src.architecture.analyze import analyze
from src.architecture.pr_review import changed_paths, review_routes
from src.architecture.review_evidence import MAX_SPANS, collect_evidence
from src.architecture.review_pipeline import run_review
from src.generation.llm_provider import ModelReply
from src.models import Snapshot, SourceFile


APP = "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
OLD = APP + '@app.get("/v1/items/{id}")\ndef items(id): pass\n'
DYNAMIC = APP + '''router = APIRouter(prefix=runtime)
@router.get("/items/{key}")
def items(key): pass
app.include_router(router)
'''
CALL = 'requests.get("http://api/v1/items/42")\n'


def inputs(consumers, old=OLD, new=APP):
    def snap(pin, text):
        return Snapshot("repo", pin * 40, (SourceFile("app.py", text),), len(text), 0)

    before, after = snap("a", old), snap("b", new)
    peers = {name: snap("c", text) for name, text in consumers.items()}
    report = review_routes("api", analyze(before), analyze(after),
                           {name: analyze(peer) for name, peer in peers.items()})
    report.update(host="api", files=changed_paths(before, after))
    report["before"]["commit"] = before.commit
    report["after"]["commit"] = after.commit
    return before, after, report, peers


def pairs(review, section):
    return [[review["evidence"][label] for label in item["citations"]] for item in review[section]]


def test_all_sites_but_not_upstream():
    web = APP + 'import requests\n@app.get("/cart")\ndef cart():\n' + ("    " + CALL) * 4
    args = inputs({"web": web, "mobile": "import requests\n" + CALL,
                   "proxy": 'import requests\nrequests.get("http://web/cart")'})
    assert args[2]["removed"][0]["callers"][-1]["depth"] == 2
    review = run_review(*args, 12000, None)
    assert pairs(review, "risks") == pairs(review, "tests")
    sites = pairs(review, "risks")
    assert len(sites) == 5
    assert {(s["service"], s["line"]) for _, s in sites} == {
        ("mobile", 2), *(("web", n) for n in range(6, 10))}
    for old, current in sites:
        assert (old["side"], old["line"], old["commit"]) == ("before", 3, "a" * 40)
        assert (current["side"], current["commit"]) == ("after", "c" * 40)


def test_missing_anchor_and_shared_call_line_never_shift_association():
    old = OLD + '@app.get("/x")\ndef x(): pass\n@app.get("/y")\ndef y(): pass\n'
    calls = 'import requests\n' + CALL + 'requests.get("http://api/x"); requests.get("http://api/y")'
    args = inputs({"web": calls}, old)
    routes = args[2]["removed"]
    routes[1]["path"] = "missing.py"
    routes[0]["callers"] *= 2
    review = run_review(*args, 12000, None)
    assert review["partial"]
    assert [(a["line"], b["line"]) for a, b in pairs(review, "risks")] == [(3, 2), (7, 3)]
    routes[1]["path"] = "app.py"
    review = run_review(*args, 12000, None)
    assert [(a["line"], b["line"]) for a, b in pairs(review, "tests")] == [(3, 2), (5, 3), (7, 3)]


def test_graph_overflow_and_tight_budget_prioritize_distinct_services():
    before, after, report, peers = inputs({"web": "import requests\n" + CALL * 15,
                                          "mobile": "import requests\n" + CALL})
    for budget, expected in [(12000, 12), (215, 2)]:
        sample = collect_evidence(before, after, "api", report, peers, budget)
        assert len(sample["spans"]) <= MAX_SPANS
        assert sum(len(s["text"]) for s in sample["spans"]) <= budget
        review = run_review(before, after, report, peers, budget, None)
        assert review["partial"] and len(review["risks"]) == len(review["tests"]) == expected
        assert {b["service"] for _, b in pairs(review, "risks")} == {"web", "mobile"}


def test_busy_route_does_not_crowd_out_another_route_on_the_same_service():
    old = OLD + '@app.get("/health")\ndef health(): pass\n'
    web = "import requests\n" + CALL * 12 + 'requests.get("http://api/health")\n'
    args = inputs({"web": web}, old=old)
    report = args[2]
    assert [len(route["callers"]) for route in report["removed"]] == [12, 1]

    before, after, _, peers = args
    sample = collect_evidence(before, after, "api", report, peers, 12000)
    assert [(span["side"], span["line"]) for span in sample["spans"][:4]] == [
        ("before", 3), ("after", 2), ("before", 5), ("after", 14)]
    review = run_review(*args, 12000, None)
    sites = pairs(review, "risks")
    assert sites == pairs(review, "tests")
    assert review["partial"]
    assert {(anchor["line"], call["line"]) for anchor, call in sites} == {
        (5, 14), *((3, line) for line in range(2, 13))}
    assert len(sites) == MAX_SPANS - 2


def test_dynamic_suffix_retains_callers_without_feeding_model_a_removal():
    args = inputs({"web": "import requests\n" + CALL}, new=DYNAMIC)
    report = args[2]
    assert not report["removed"] and report["partial_added"]
    route, = report["uncertain_removed"]
    assert route["route"] == "/v1/items/{id}" and route["callers"][0]["service"] == "web"
    assert any("unresolved prefix" in w for w in report["warnings"])
    provider = Mock()
    provider.generate.return_value = ModelReply("", True, ())
    review = run_review(*args, 12000, provider)
    assert not review["risks"] and not review["tests"]
    assert provider.generate.called
    for call in provider.generate.call_args_list:
        prompt = call.args[0][-1]["content"]
        assert "removed GET" not in prompt and "direct caller" not in prompt


@pytest.mark.parametrize("new,peer", [
    (DYNAMIC.replace(".get(", ".post("), APP),
    (DYNAMIC.replace("/items/", "/tems/"), APP),
    (DYNAMIC.replace("{key}", "{key:int}"), APP),
    (APP, DYNAMIC),
])
def test_unrelated_prefix_does_not_hide_real_removal(new, peer):
    args = inputs({"web": "import requests\n" + CALL, "other": peer}, new=new)
    assert not args[2].get("uncertain_removed")
    assert len(run_review(*args, 12000, None)["risks"]) == 1


@pytest.mark.parametrize("path,method,mount,peer,uncertain", [
    ("/v1", "get", "", False, True),
    ("/api/v1", "get", "/api", False, True),
    ("/apiv1", "get", "/api", False, False),
    ("/other/v1", "get", "/api", False, False),
    ("/v1", "post", "", False, False),
    ("/v1", "get", "", True, False),
])
def test_dynamic_empty_suffix_respects_known_prefix(path, method, mount, peer, uncertain):
    old = APP + f'@app.get("{path}")\ndef items(): pass\n'
    dynamic = APP + ('router = APIRouter(prefix=runtime)\n'
                     f'@router.{method}("")\ndef items(): pass\n'
                     f'app.include_router(router, prefix="{mount}")\n')
    consumers = {"web": f'import requests\nrequests.get("http://api{path}")\n'}
    if peer:
        consumers["other"] = dynamic
    args = inputs(consumers, old=old, new=APP if peer else dynamic)
    report = args[2]
    assert bool(report.get("uncertain_removed")) == uncertain
    assert bool(report["removed"]) != uncertain
    assert len(run_review(*args, 12000, None)["risks"]) == int(not uncertain)
