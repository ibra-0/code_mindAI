"""Compare static results in two frozen PR30 v1 reports offline."""

import argparse
import json
from pathlib import Path
import sys

from evaluation.pr30.run import load_cases, targets

# Published in cases.md, independent of both reports and the local JSON bytes.
FROZEN_SHA256 = "54aabd2af5e15c582e9a8bdbd5d31f6ca49d26027b86ce225e6a369f900bcc5b"
VALID_STATUSES = ("ready", "partial", "offline", "insufficient")


def load_static(path, cases):
    report = json.loads(path.read_text(encoding="utf-8"))
    if report["sha256"] != FROZEN_SHA256 or not isinstance(report["rows"], list):
        raise ValueError("Invalid report")

    results = {}
    for row in report["rows"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid row")
        if row["mode"] != "static":
            continue
        case_id = row["id"]
        case = cases[case_id]
        if case_id in results or row["group"] != case["group"]:
            raise ValueError("Duplicate ID or incorrect group")
        if json.dumps(row["expected"], sort_keys=True) != json.dumps(case["expected"], sort_keys=True):
            raise ValueError("Incorrect gold")

        prediction = row["prediction"]
        if (not isinstance(prediction, dict) or prediction["status"] not in VALID_STATUSES
                or row.get("status", prediction["status"]) not in VALID_STATUSES
                or any(item.get("error") or item.get("exception") for item in (row, prediction))
                or type(prediction["abstain"]) is not bool):
            raise ValueError("Invalid or failed prediction")
        direct, indirect = targets(prediction)
        abstained = prediction["abstain"] and not direct and not indirect
        results[case_id] = direct, indirect, abstained

    if results.keys() != cases.keys():
        raise ValueError("Incomplete static results")
    return results


def compare(cases, baseline, candidate):
    regressions, improvements = {}, {}
    for case_id, case in cases.items():
        before, after = baseline[case_id], candidate[case_id]
        losses, gains = {}, {}
        for i, gold in enumerate(targets(case["expected"])):
            kind = ("direct", "indirect")[i]
            added, removed = after[i] - before[i], before[i] - after[i]
            if added - gold:
                losses[f"new_{kind}_fp"] = len(added - gold)
            if removed & gold:
                losses[f"lost_{kind}_tp"] = len(removed & gold)
            if removed - gold:
                gains[f"removed_{kind}_fp"] = len(removed - gold)
            if added & gold:
                gains[f"new_{kind}_tp"] = len(added & gold)
        if case["group"] == "ambiguous" and before[2] != after[2]:
            if before[2]:
                losses["lost_abstention"] = 1
            else:
                gains["new_abstention"] = 1
        if losses:
            regressions[case_id] = losses
        if gains:
            improvements[case_id] = gains
    return {"regressions": regressions, "improvements": improvements}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args(argv)
    source = "frozen cases"
    try:
        pinned = load_cases(Path(__file__).with_name("cases.json"), FROZEN_SHA256)
        cases = {case["id"]: case for case in pinned}
        source = "baseline"
        baseline = load_static(args.baseline, cases)
        source = "candidate"
        candidate = load_static(args.candidate, cases)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print(f"Invalid PR30 {source}: check frozen SHA, labels and 30 static results.",
              file=sys.stderr)
        return 2

    result = compare(cases, baseline, candidate)
    print(json.dumps(result, sort_keys=True))
    return int(bool(result["regressions"]))


if __name__ == "__main__":
    sys.exit(main())
