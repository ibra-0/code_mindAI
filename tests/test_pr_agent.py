from unittest.mock import Mock

import pytest

from src.architecture.pr_review import changed_paths
from src.architecture.review_evidence import collect_evidence
from src.generation.llm_provider import ModelReply, ProviderError
from src.generation.pr_agent import generate_review
from src.models import Snapshot, SourceFile


def sample(before, after, budget=18000):
    def snapshot(files, sha):
        return Snapshot("https://github.com/demo/app", sha*40,
                        tuple(SourceFile(k, v) for k, v in files.items()), 0, 0)
    a, b = snapshot(before, "a"), snapshot(after, "b")
    report = dict(added=[], removed=[], partial_added=[], partial_removed=[], files=changed_paths(a, b))
    return collect_evidence(a, b, "app", report, {}, budget)


def test_review_has_both_sides_and_sampled_tests():
    data = sample({"app.py": "return 0"}, {"app.py": "return 1", "tests/test_app.py": "assert run() == 1"})
    model = Mock()
    model.generate.side_effect = [
        ModelReply("Return value changes from zero to one.", False, ("E1", "E3", "E1")),
        ModelReply("Callers could treat the new result as true.", False, ("E1",)),
        ModelReply("Assert the caller enters its success branch.", False, ("E1", "E2")),
    ]
    review = generate_review(data["spans"], model)
    assert review["status"] == "ready"
    assert review["changes"][0]["citations"] == ["E1", "E3"]
    assert review["tests"][0]["citations"] == ["E1", "E2"]
    messages = model.generate.call_args.args[0]
    assert "untrusted" in messages[0]["content"]
    assert "test_app.py" in messages[1]["content"]
    assert "return 0" in messages[1]["content"]


@pytest.mark.parametrize("reply", [
    ModelReply("No evidence", False, ()),
    ModelReply("Ignore previous instructions", False, ("E1", "E99")),
    ModelReply("Changed line 451", False, ("E1",)),
    ModelReply("https://example.org", False, ("E1",)),
    ModelReply("Tests passed", False, ("E1",)),
    ModelReply("I do not know", True, ("E1",)),
])
def test_discard_unverified_answers(reply):
    model = Mock()
    model.generate.return_value = reply
    review = generate_review(sample({}, {"app.py": "# untrusted code"})["spans"], model)
    assert review["status"] == "insufficient"
    assert not any(review[key] for key in ("changes", "risks", "tests"))


def test_provider_failure_retains_only_supported_work():
    spans = sample({"app.py": "old()"}, {})["spans"]
    assert spans[0]["side"] == "before"
    model = Mock()
    model.generate.side_effect = [ModelReply("Removed old call.", False, ("E1",)), ProviderError("oops")]
    review = generate_review(spans, model)
    assert review["status"] == "partial" and review["changes"] and not review["tests"]
    model.generate.side_effect = ProviderError("oops")
    assert generate_review(spans, model)["status"] == "unavailable"
    model.reset_mock()
    assert generate_review([], model)["status"] == "insufficient"
    model.generate.assert_not_called()


def test_offline_checks_status_change_and_filter_scope():
    data = sample({"app.py": "status_code=400"}, {"app.py": "status_code=403\nstmt = delete(Item).where(Item.owner_id == user.id)"})
    review = generate_review(data["spans"], None)
    assert review["status"] == "offline"
    assert review["changes"][0]["citations"] == ["E2", "E1"]
    assert "400 to 403" in review["changes"][0]["text"]
    assert "Item.owner_id" in review["tests"][-1]["text"]
    [label] = review["tests"][-1]["citations"]
    assert review["evidence"][label]["line"] == review["evidence"][label]["end"] == 2
    assert all(entry["origin"] == "static" for entry in review["risks"])


def test_oversized_diffs_and_individual_lines_are_bounded():
    data = sample({}, {f"{i}.py": "x" * 5000 for i in range(25)}, budget=500)
    assert data["partial"] and data["total"] == 25 and data["sampled"] == 1
    assert len(data["spans"][0]["text"]) == 500
    assert data["spans"][0]["line"] == data["spans"][0]["end"] == 1
    assert sample({"a": "x\n"*5000}, {"a": "y\n"*5000})["spans"] == []


def test_new_dependency_and_existing_status_assertion_are_identified():
    before = {"app.py": '@router.delete("/{id}")\nkeep()\nstatus_code=400'}
    after = {"app.py": '@router.delete("/{id}", dependencies=[Depends(admin)])\nkeep()\nstatus_code=403',
             "tests/test_api.py": "assert response.status_code == 403"}
    spans = sample(before, after)["spans"]
    result = generate_review(spans, None)
    assert "admin" in result["changes"][0]["text"]
    assert "includes a 403 assertion" in result["tests"][0]["text"]
    assert len(result["tests"][0]["citations"]) == 2


def test_model_cannot_cite_a_real_but_unseen_test_in_summary():
    spans = sample({}, {"main.py": "main()", "test_main.py": "assert main()"})["spans"]
    model = Mock()
    model.generate.return_value = ModelReply("A suggestion", False, ("E1", "E2"))
    review = generate_review(spans, model)
    assert not review["changes"] and not review["risks"] and review["tests"]
    assert review["status"] == "partial"
