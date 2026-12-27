import json
import socket
import sys
from statistics import median

import pytest

from evaluation.review_pilot import inputs, main
from src.architecture.review_evidence import collect_evidence
from src.generation.pr_agent import generate_review
from src.models import Snapshot


def stub(before, after, report, peers, budget, provider):
    sample = collect_evidence(before, after, report["host"], report, peers, budget)
    review = generate_review(sample.pop("spans"), provider)
    count = sum(len(review[key]) for key in ("changes", "risks", "tests"))
    trace = dict(plan=["Check addresses"], checked=count, elapsed_ms=1, limitations=[],
                 rejected=int(report["review_id"] == "unsupported"),
                 model_calls=provider.calls if provider else 0, cost_usd=None)
    return dict(review, **sample, trace=trace)


def test_cached_shape_and_fixed_pins():
    before, after, report, peers = inputs("unknown")
    assert report["host"] == "payments"
    assert report["files"] == [{"path": "app/routes.py", "status": "modified"}]
    assert {"removed", "added", "partial_added", "partial_removed"} <= report.keys()
    for side, snap in (("before", before), ("after", after)):
        assert isinstance(snap, Snapshot)
        assert report[side]["commit"] == snap.commit
        assert "files" not in report[side]
    assert before.commit != after.commit
    assert peers.keys() == {"orders", "accounts", "inventory"}
    assert peers == inputs("unknown")[3]
    for name, peer in peers.items():
        assert len(peer.commit) == 40 and report["peers"][name]["commit"] == peer.commit


def test_offline_summary(monkeypatch, capsys):
    def offline(*args):
        pytest.fail("Unexpected network connection")

    monkeypatch.setattr(socket.socket, "connect", offline)
    assert main(stub) == 0
    output = capsys.readouterr().out
    assert "app/routes.py" not in output and "http://" not in output
    summary = json.loads(output)
    rows = summary["cases"]
    assert [row["case"] for row in rows] == [
        "rename", "alias", "prefix", "unknown", "shift", "baseline", "provider_error", "unsupported"
    ]
    assert all(row["passed"] for row in rows)
    assert [row["model_calls"] for row in rows] == [0] * 6 + [1, 1]
    assert summary["model_calls"] == 2 and summary["cost_usd"] is None
    times = [row["latency_ms"] for row in rows]
    assert summary["median_ms"] == median(times)
    assert summary["p95_ms"] == max(times)


def test_failures_are_independent_and_redacted(capsys):
    def broken(before, after, report, peers, budget, provider):
        case = report["review_id"]
        if case == "baseline":
            raise RuntimeError("private detail")
        if case == "provider_error":
            provider = None
        result = stub(before, after, report, peers, budget, provider)
        if case == "rename":
            result["risks"].clear()
        elif case == "alias":
            result["risks"].append(result["changes"][0])
        elif case == "prefix":
            first, second = result["risks"]
            first["citations"][1] = second["citations"][1]
        elif case == "unknown":
            result["evidence"]["E1"]["commit"] = "private detail"
        elif case == "shift":
            result["trace"]["limitations"] = ["private detail/app.py"]
        elif case == "unsupported":
            result["trace"]["rejected"] = 0
            result["changes"][0]["citations"] = ["E999"]
        return result

    assert main(broken) == 1
    output = capsys.readouterr().out
    assert "private detail" not in output
    cases = {row["case"]: row for row in json.loads(output)["cases"]}
    assert not any(row["passed"] for row in cases.values())
    assert cases["rename"]["missing"] == cases["prefix"]["missing"] == 1
    assert cases["alias"]["false_alarms"] == 1
    assert cases["unknown"]["invalid_evidence"] > 0
    assert "fault not exercised" in cases["provider_error"]["errors"]
    assert "missing rejection" in cases["unsupported"]["errors"]
    assert cases["unsupported"]["invalid_evidence"] == 1


@pytest.mark.parametrize("change", [
    {"line": 0}, {"end": 9999}, {"side": "before"}, {"service": "orders-missing"},
    {"path": "missing.py"}, {"commit": "b" * 40},
])
def test_invalid_peer_addresses(change, capsys):
    def corrupt(*args):
        result = stub(*args)
        for address in result["evidence"].values():
            if address["service"] == "payments" and args[2]["host"] == "accounts":
                address.update(change)
        return result

    assert main(corrupt) == 1
    assert json.loads(capsys.readouterr().out)["cases"][0]["invalid_evidence"] > 0


def test_missing_pipeline_is_not_a_pass(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "src.architecture.review_pipeline", None)
    assert main() == 2
    assert not json.loads(capsys.readouterr().out)["passed"]
