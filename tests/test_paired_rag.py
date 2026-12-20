import json

from fastapi.testclient import TestClient
import pytest

from evaluation.compare_paired import compare, read_reviews, summarize
from src.api.main import create_app
from src.settings import Settings


def test_filter_removes_good_and_bad_answers_and_separates_errors():
    outcomes = ["unsupported", "supported", "unsure", "abstain", "error", "supported"]
    trials = {i: dict(repo="x", status=status if status in ("abstain", "error") else "shown")
              for i, status in enumerate(outcomes)}
    labels = {i: ("x", {"answerable": i != 0}) for i in trials}
    decisions = {i: {"answerable": i != 0, "covered": i != 1} for i in trials}
    reviews = {i: outcomes[i] for i in trials if trials[i]["status"] == "shown"}
    rows = compare(trials, decisions, reviews, labels)
    rag, a, c, strict = summarize(rows, "x")
    assert rag["shown"] == 4 and rag["unsupported_per_decided_answer"] == 0.333333
    assert a["unsupported"] == 0 and a["supported"] == 2
    assert c["unsupported"] == 1 and c["supported"] == 1
    assert strict["shown"] == 2 and strict["blocked"] == 2 and strict["supported"] == 1
    assert strict["error"] == strict["abstain"] == strict["unsure"] == 1
    assert strict["unsupported_per_query"] == 0


def test_export_rejects_stale_or_duplicate_reviews(tmp_path):
    path = tmp_path / "human.json"
    records = {"x": dict(answer="answer", status="shown"), "y": dict(answer="other", status="shown")}
    row = dict(id="x", answer="answer", verdict="supported")
    path.write_text(json.dumps([row]))
    assert read_reviews([path], records, require_complete=False) == {"x": "supported"}
    with pytest.raises(ValueError, match="Missing reviews"):
        read_reviews([path], records, require_complete=True)
    for bad in ([row, row], [dict(row, answer="old")], [dict(row, verdict="true")]):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            read_reviews([path], records, require_complete=False)


def test_review_is_blind_and_only_shows_sent_context():
    with TestClient(create_app(Settings())) as client:
        assert client.get("/review").status_code == 200
        records = client.get("/review/items").json()
        assert records and len({r["id"] for r in records}) == len(records)
        for row in records:
            assert set(row) == {"repo", "question", "answer", "evidence", "gold", "expected_answer", "id"}
            assert row["answer"] and any(s["cited"] for s in row["evidence"])
            for i, item in enumerate(row["evidence"], 1):
                assert item["label"] == f"S{i}"
                assert item["text"] and item["url"].startswith("https://github.com/")


def test_archived_outcomes_match_trials_and_blind_judgments():
    import csv
    from evaluation.compare_paired import RUN, datasets, predictions, trials

    labels = {q["id"]: (name, q) for name, data, _ in datasets() for q in data["questions"]}
    records = trials()
    assert len(records) == len(labels) == 200
    reviews = read_reviews(sorted(RUN.glob("ai_*.json")), records, require_complete=True)
    paired = compare(records, predictions(labels), reviews, labels)
    with (RUN / "summary.csv").open() as f:
        saved = list(csv.DictReader(f))
    expected = list(summarize(paired, "all"))
    for repo in sorted({x["repo"] for x in paired}):
        expected.extend(summarize([x for x in paired if x["repo"] == repo], repo))
    assert [{k: str(v) for k, v in x.items()} for x in expected] == saved
    for row in saved:
        assert int(row["shown"]) == sum(int(row[k]) for k in ("supported", "unsupported", "unsure"))
        assert int(row["n"]) == sum(int(row[k]) for k in ("shown", "blocked", "error", "abstain"))
