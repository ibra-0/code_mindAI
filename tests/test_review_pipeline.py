from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.architecture import review_pipeline
from src.architecture.pr_review import changed_paths
from src.architecture.review_pipeline import run_review
from src.generation.llm_provider import ModelReply, ProviderError
from src.generation.pr_agent import generate_review
from src.models import Snapshot, SourceFile
from src.settings import Settings


def snapshot(sha, text):
    return Snapshot("demo", sha * 40, (SourceFile("app.py", text),), len(text), 0)


def inputs(old="status_code=400", new="status_code=403"):
    before, after = snapshot("a", old), snapshot("b", new)
    report = dict(host="api", files=changed_paths(before, after), peers={},
                  before=dict(commit=before.commit), after=dict(commit=after.commit),
                  removed=[], added=[], partial_removed=[], partial_added=[])
    return before, after, report


def route(path="/users"):
    return dict(method="GET", route=path, path="app.py", line=1, end=1)


def test_offline_diff_checks_findings_not_citation_count():
    result = run_review(*inputs(), {}, 12000, None)
    trace = result["trace"]
    assert trace["plan"] == ["Compare diff hunks"]
    assert trace["model_calls"] == trace["rejected"] == 0
    assert trace["checked"] == 3 and trace["cost_usd"] is None
    assert type(trace["elapsed_ms"]) is int and trace["elapsed_ms"] >= 0
    assert result["status"] == "offline" and result["total"] == result["sampled"] == 1
    assert {(s["side"], s["commit"]) for s in result["evidence"].values()} == {
        ("before", "a" * 40), ("after", "b" * 40)}


def test_caller_priority_and_pinned_peer_even_with_same_filename():
    before, after, report = inputs('@app.get("/users")', '@app.get("/members")')
    peer = snapshot("c", "client.get('/users')")
    report["peers"]["web"] = dict(commit=peer.commit)
    caller = dict(service="web", path="app.py", line=1, end=1, depth=1)
    report["removed"] = [dict(route("/other"), line=2), dict(route(), callers=[caller])]
    report["added"] = [route("/members")]
    review = run_review(before, after, report, {"web": peer}, 12000, None)
    assert report["removed"][0]["route"] == "/other"
    assert review["trace"]["plan"] == ["Compare route contracts", "Check affected callers"]
    assert review["trace"]["checked"] == 4
    base, consumer = [review["evidence"][key] for key in review["risks"][0]["citations"]]
    assert base["commit"] == before.commit
    assert consumer == dict(commit=peer.commit, service="web", side="after", path="app.py", line=1, end=1)
    assert review["evidence"][review["changes"][1]["citations"][0]]["commit"] == after.commit

    report["peers"]["web"]["commit"] = after.commit
    rejected = run_review(before, after, report, {"web": peer}, 12000, None)
    assert rejected["trace"]["rejected"] == 2
    assert not rejected["risks"] and not rejected["tests"]
    assert all(site["service"] == "api" for site in rejected["evidence"].values())


@pytest.mark.parametrize("edit", [
    {"service": "other"}, {"side": "before"}, {"commit": "a" * 40},
    {"path": "missing.py"}, {"line": 0}, {"end": 2}, {"line": True}, {"end": 0},
])
def test_forged_binding_drops_whole_findings_and_orphaned_sources(monkeypatch, edit):
    def forged(spans, provider):
        review = generate_review(spans, provider)
        review["evidence"]["E1"].update(edit)
        return review

    monkeypatch.setattr(review_pipeline, "generate_review", forged)
    result = run_review(*inputs(), {}, 12000, None)
    assert result["trace"]["checked"] == 0 and result["trace"]["rejected"] == 3
    assert not result["evidence"]


def test_cached_commit_must_match_snapshot():
    before, after, report = inputs()
    report["before"]["commit"] = after.commit
    result = run_review(before, after, report, {}, 12000, None)
    assert not result["evidence"] and result["trace"]["rejected"] == 3


def test_partial_route_and_budget_disclose_limits_without_raw_content():
    before, after, report = inputs("", "@app.get(prefix + '/secret')\n" + "x" * 300)
    report["partial_added"] = [route("/secret")]
    report["warnings"] = ["secret app.py"]
    result = run_review(before, after, report, {}, 120, None)
    assert result["trace"]["plan"] == ["Compare partial route suffixes"]
    limits = " ".join(result["trace"]["limitations"])
    assert result["partial"] and "prefixes" in limits and "sampled" in limits
    assert "secret" not in limits and "app.py" not in limits
    assert result["trace"]["checked"] == 1


@pytest.mark.parametrize("error", [TimeoutError, ProviderError])
def test_timeout_stops_calls_and_preserves_static_findings(error):
    model = Mock()
    model.generate.side_effect = error("private/app.py")
    result = run_review(*inputs("", "start()\nstmt = delete(Item).where(Item.id == x)"), {}, 12000, model)
    assert result["status"] == "unavailable"
    assert model.generate.call_count == result["trace"]["model_calls"] == 1
    assert result["trace"]["checked"] == 2 and result["trace"]["rejected"] == 0
    assert "private" not in str(result["trace"])
    [site] = result["evidence"].values()
    assert site["line"] == site["end"] == 2


def test_forged_model_citation_and_abstention_are_distinct():
    model = Mock()
    model.generate.side_effect = [ModelReply("Unsupported", False, ("E1", "E99")),
                                  ModelReply("", True, ()), ModelReply("Try it.", False, ("E1",))]
    result = run_review(*inputs("old()", "new()"), {}, 12000, model)
    assert result["trace"]["model_calls"] == model.generate.call_count == 3
    assert result["trace"]["checked"] == result["trace"]["rejected"] == 1
    assert list(result["evidence"]) == ["E1"] and result["tests"]
    assert not result["changes"] and not result["risks"]


def test_abstention_keeps_static_findings_and_skips_filled_questions():
    model = Mock()
    model.generate.return_value = ModelReply("", True, ())
    result = run_review(*inputs(), {}, 12000, model)
    assert result["trace"]["model_calls"] == model.generate.call_count == 1
    assert result["trace"]["checked"] == 3 and result["trace"]["rejected"] == 0
    assert "abstained" in str(result["trace"]["limitations"])


def test_empty_diff_never_calls_model():
    model = Mock()
    result = run_review(*inputs("same", "same"), {}, 12000, model)
    model.generate.assert_not_called()
    assert result["status"] == "insufficient" and not result["evidence"]
    assert result["trace"]["model_calls"] == result["trace"]["checked"] == 0
    assert not result["trace"]["plan"]


def test_api_load_does_not_generate_and_review_adds_trace(monkeypatch):
    before, after, _ = inputs()
    model = Mock()
    model.generate.return_value = ModelReply("", True, ())
    monkeypatch.setattr("src.api.main.make_provider", lambda settings: model)
    reader = Mock(return_value=({}, before, after))
    monkeypatch.setattr("src.api.architecture.read_pull_request", reader)
    with TestClient(create_app(Settings(dense_enabled=False))) as client:
        report = client.post("/architecture/impact/github",
                             json={"url": "https://github.com/demo/api/pull/1"}).json()
        model.generate.assert_not_called()
        review = client.post("/architecture/impact/review", json={"review_id": report["review_id"]}).json()
    reader.assert_called_once()
    assert {"evidence", "changes", "risks", "tests", "status", "partial", "sampled", "total"} <= review.keys()
    assert review["trace"]["model_calls"] == model.generate.call_count == 1
    assert review["trace"]["checked"] == 3
