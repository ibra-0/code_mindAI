from copy import deepcopy
import json
from pathlib import Path

import pytest

from evaluation.pr30 import regression, run


@pytest.fixture
def report():
    sha = regression.FROZEN_SHA256
    cases = run.load_cases(Path(run.__file__).with_name("cases.json"), sha)
    return {"sha256": sha, "rows": [
        {"id": case["id"], "group": case["group"], "mode": "static",
         "expected": case["expected"],
         "prediction": dict(deepcopy(case["expected"]), status="ready")}
        for case in cases
    ]}


@pytest.fixture
def check(tmp_path, capsys):
    def invoke(before, after, code):
        paths = []
        for name, data in (("baseline", before), ("candidate", after)):
            path = tmp_path / name
            path.write_text(json.dumps(data), encoding="utf-8")
            paths.append(str(path))
        assert regression.main(paths) == code
        out, err = capsys.readouterr()
        assert "PRIVATE" not in out + err
        if code == 2:
            assert not out and err
        else:
            assert not err
            return json.loads(out)
    return invoke


def test_ignores_order_other_modes_and_summary(report, check):
    other = deepcopy(report)
    other["rows"].reverse()
    other["rows"].append({"mode": "diff", "status": "unavailable", "error": "PRIVATE"})
    other["summary"] = {"static": {"failed_calls": 30}}
    assert check(report, other, 0) == {"regressions": {}, "improvements": {}}


@pytest.mark.parametrize("kind", ["direct", "indirect"])
def test_lost_hit_and_recovery(report, check, kind):
    changed = deepcopy(report)
    row = next(r for r in changed["rows"] if r["expected"][kind])
    row["prediction"][kind].pop()
    assert check(report, changed, 1)["regressions"] == {row["id"]: {f"lost_{kind}_tp": 1}}
    assert check(changed, report, 0)["improvements"] == {row["id"]: {f"new_{kind}_tp": 1}}


@pytest.mark.parametrize("kind,target", [
    ("direct", {"method": "GET", "route": "/PRIVATE", "service": "extra"}),
    ("indirect", "PRIVATE"),
])
def test_equal_totals_do_not_hide_false_positive_swap(report, check, kind, target):
    first, second = [r for r in report["rows"] if r["group"] == "compatible"][:2]
    other = deepcopy(report)
    first["prediction"][kind].append(target)
    next(r for r in other["rows"] if r["id"] == second["id"])["prediction"][kind].append(target)
    assert check(report, other, 1) == {
        "regressions": {second["id"]: {f"new_{kind}_fp": 1}},
        "improvements": {first["id"]: {f"removed_{kind}_fp": 1}},
    }


def test_replacing_one_false_target_with_another_still_fails(report, check):
    row = next(r for r in report["rows"] if r["group"] == "compatible")
    row["prediction"]["indirect"] = ["old"]
    other = deepcopy(report)
    row["prediction"]["indirect"] = ["new"]
    assert check(other, report, 1) == {
        "regressions": {row["id"]: {"new_indirect_fp": 1}},
        "improvements": {row["id"]: {"removed_indirect_fp": 1}},
    }


@pytest.mark.parametrize("change", [{"abstain": False}, {"indirect": ["PRIVATE"]}])
def test_ambiguous_requires_empty_abstention(report, check, change):
    other = deepcopy(report)
    row = next(r for r in other["rows"] if r["group"] == "ambiguous")
    row["prediction"].update(change)
    assert check(report, other, 1)["regressions"][row["id"]]["lost_abstention"] == 1
    assert check(other, report, 0)["improvements"][row["id"]]["new_abstention"] == 1


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(sha256="0" * 64),
    lambda d: d["rows"].pop(),
    lambda d: d["rows"].append(d["rows"][0]),
    lambda d: d["rows"].__setitem__(0, d["rows"][1]),
    lambda d: d["rows"][0].update(id="PRIVATE"),
    lambda d: d["rows"][0].update(group="PRIVATE"),
    lambda d: d["rows"][0]["expected"].update(indirect=["PRIVATE"]),
    lambda d: d["rows"][0]["expected"].update(abstain=0),
    lambda d: d["rows"][0].update(error="PRIVATE"),
    lambda d: d["rows"][0].update(status="unavailable"),
    lambda d: d["rows"][0]["prediction"].update(status="unavailable"),
    lambda d: d["rows"][0]["prediction"].update(status="error"),
    lambda d: d["rows"][0]["prediction"].update(exception="PRIVATE"),
    lambda d: d["rows"][0]["prediction"].update(abstain=1),
    lambda d: d["rows"][0]["prediction"].update(direct=[{}]),
    lambda d: d["rows"][0]["prediction"].update(indirect="PRIVATE"),
])
def test_invalid_even_if_both_reports_agree(report, check, mutate):
    bad = deepcopy(report)
    mutate(bad)
    check(report, bad, 2)
    check(bad, bad, 2)
