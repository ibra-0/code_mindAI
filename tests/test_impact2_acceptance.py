"""Offline acceptance tests for route retirement and caller evidence."""
from collections import Counter

import pytest

from src.architecture.analyze import analyze
from src.architecture.pr_review import changed_paths, review_routes
from src.architecture.review_pipeline import run_review
from src.models import Snapshot, SourceFile


def snapshot(host, revision, text):
    return Snapshot(host, revision * 40, (SourceFile("api.py", text),), len(text), 0)


def endpoint(path, name="items"):
    return f'@app.get("{path}")\ndef {name}():\n    return []\n'


APP = "from fastapi import FastAPI\napp = FastAPI()\n"
OLD = APP + endpoint("/v1/items")


def client(*paths):
    return "import httpx\ndef fetch():\n" + "".join(
        f'    httpx.get("http://store{path}")\n' for path in paths
    )


def review(peers, *, old=OLD, new=APP, budget=12000, available=None):
    before = snapshot("store", "a", old)
    after = snapshot("store", "b", new)
    report = review_routes("store", analyze(before), analyze(after),
                           {name: analyze(peer) for name, peer in peers.items()})
    report.update(host="store", files=changed_paths(before, after),
                  peers={name: dict(source=p.source, commit=p.commit) for name, p in peers.items()})
    for side, snap in (("before", before), ("after", after)):
        report[side].update(source=snap.source, commit=snap.commit)
    result = run_review(before, after, report, peers if available is None else available,
                        budget, provider=None)
    assert result["trace"]["model_calls"] == 0
    return report, result


def route(line=3):
    return ("store", "before", "a" * 40, "api.py", line, line + 2)


def caller(peer, line):
    return (peer.source, "after", peer.commit, "api.py", line, line)


def assert_pairs(result, *expected):
    def address(label):
        site = result["evidence"][label]
        return tuple(site[k] for k in ("service", "side", "commit", "path", "line", "end"))

    def pairs(section):
        actual = []
        for item in result[section]:
            assert len(item["citations"]) == 2
            actual.append(frozenset(map(address, item["citations"])))
        return Counter(actual)

    sections = ("risks", "tests")
    assert {s: pairs(s) for s in sections} == dict.fromkeys(sections, Counter(map(frozenset, expected)))


def test_distinct_sites_in_one_file_and_across_peers_exclude_upstream():
    web = snapshot("web", "c", client("/v1/items", "/v1/items") +
                   "def home():\n    return fetch()\n")
    job = snapshot("job", "d", client("/v1/items"))
    report, result = review({"web": web, "job": job})
    [removed] = report["removed"]
    assert sorted((c["service"], c["line"], c["depth"]) for c in removed["callers"]) == [
        ("job", 3, 1), ("web", 3, 1), ("web", 4, 1), ("web", 6, 2)]
    assert_pairs(result, (route(), caller(web, 3)), (route(), caller(web, 4)),
                 (route(), caller(job, 3)))


def test_independent_routes_keep_their_own_callers():
    web = snapshot("web", "c", client("/prices", "/v1/items", "/prices"))
    report, result = review({"web": web}, old=OLD + endpoint("/prices", "prices"))
    assert {r["route"]: sorted(c["line"] for c in r["callers"])
            for r in report["removed"]} == {"/prices": [3, 5], "/v1/items": [4]}
    assert_pairs(result, (route(), caller(web, 4)), (route(6), caller(web, 3)),
                 (route(6), caller(web, 5)))


def test_stale_peer_revision_cannot_support_a_break():
    web = snapshot("web", "c", client("/v1/items"))
    stale = snapshot("web", "e", client("/v1/items"))
    report, result = review({"web": web}, available={"web": stale})
    assert len(report["removed"][0]["callers"]) == 1
    assert_pairs(result)


@pytest.mark.parametrize("count", [12, 13])
def test_graph_bound_and_overflow(count):
    web = snapshot("web", "c", client(*(["/v1/items"] * count)))
    report, result = review({"web": web})
    [removed] = report["removed"]
    sites = removed["callers"]
    assert len(sites) == len({s["line"] for s in sites}) == 12
    if count > 12:
        assert report["warnings"] and result["partial"]
    assert_pairs(result, *((route(), caller(web, s["line"])) for s in sites))


@pytest.mark.parametrize("missing", [True, False], ids=["missing-peer", "limited-budget"])
def test_incomplete_evidence_only_cites_available_pairs(missing):
    web = snapshot("web", "c", client("/v1/items"))
    job = snapshot("job", "d", client("/v1/items"))
    report, result = review({"web": web, "job": job}, available={"job": job} if missing else None,
                            budget=12000 if missing else 120)
    assert len(report["removed"][0]["callers"]) == 2
    assert result["partial"]
    if missing:
        assert_pairs(result, (route(), caller(job, 3)))
    else:
        assert_pairs(result)


def dynamic(method="get", suffix="/items"):
    return (APP + "from fastapi import APIRouter\n"
            "router = APIRouter()\n"
            f'@router.{method}("{suffix}")\ndef listing():\n    return []\n'
            "app.include_router(router, prefix=runtime_prefix())\n")


def test_possible_retention_preserves_route_and_callers_without_confirming_removal():
    peers = {"web": snapshot("web", "c", client("/v1/items", "/v1/items"))}
    confirmed, _ = review(peers)
    report, _ = review(peers, new=dynamic())
    [partial] = report["partial_added"]
    assert partial["partial"] and partial["dynamic"]
    assert (partial["service"], partial["method"], partial["route"]) == ("store", "GET", "{?}/items")
    assert not report["removed"]
    [uncertain] = report["uncertain_removed"]
    [original] = confirmed["removed"]
    assert len(original["callers"]) == 2
    assert {key: uncertain[key] for key in original} == original


def test_unresolved_prefix_adds_a_warning():
    confirmed, _ = review({})
    report, _ = review({}, new=dynamic())
    assert set(report["warnings"]) - set(confirmed["warnings"])


def test_uncertainty_does_not_hide_a_separate_confirmed_break():
    web = snapshot("web", "c", client("/v1/items", "/prices"))
    _, result = review({"web": web}, old=OLD + endpoint("/prices", "prices"), new=dynamic())
    assert_pairs(result, (route(6), caller(web, 4)))


@pytest.mark.parametrize("path,method,suffix", [
    ("/v1/items", "post", "/items"),
    ("/v1/items", "get", "/products"),
    ("/v1/myitems", "get", "/items"),
])
def test_dynamic_prefix_requires_matching_method_and_whole_suffix(path, method, suffix):
    web = snapshot("web", "c", client(path))
    report, result = review({"web": web}, old=APP + endpoint(path), new=dynamic(method, suffix))
    assert len(report["partial_added"]) == 1
    assert not report.get("uncertain_removed", [])
    [removed] = report["removed"]
    assert removed["route"] == path
    assert_pairs(result, (route(), caller(web, 3)))


def test_matching_dynamic_route_on_another_host_is_irrelevant():
    web = snapshot("web", "c", client("/v1/items"))
    report, result = review({"web": web, "other": snapshot("other", "d", dynamic())})
    assert not report.get("uncertain_removed", [])
    assert len(report["removed"]) == 1
    assert_pairs(result, (route(), caller(web, 3)))
