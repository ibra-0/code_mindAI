# PR30 v1 static regression check

Use separate local checkouts for the baseline and candidate. Record both Git
revisions and use the same Python 3.12 environment with the [runner](README.md)
dependencies. From the candidate root, set BASE to the baseline checkout:

```sh
set -e
BASE=/absolute/path/to/baseline-checkout
OUT=$(mktemp -d)
SHA=54aabd2af5e15c582e9a8bdbd5d31f6ca49d26027b86ce225e6a369f900bcc5b
(cd "$BASE" && python -m evaluation.pr30.run --modes static \
  --sha256 "$SHA" --output "$OUT/baseline.json")
python -m evaluation.pr30.run --modes static \
  --sha256 "$SHA" --output "$OUT/candidate.json"
python -m evaluation.pr30.regression "$OUT/baseline.json" "$OUT/baseline.json"
python -m evaluation.pr30.regression "$OUT/baseline.json" "$OUT/candidate.json"
```

These commands use no network or providers. The comparator needs only the
standard library. It checks the shipped cases against the [published pin](cases.md)
and requires both reports to carry that SHA-256 and one successful static row
per frozen ID with matching group and full expected labels. It ignores other
modes, summaries, timing and findings.

- **0**: no regression. Self-comparison prints two empty JSON objects under
  `regressions` and `improvements`.
- **1**: at least one new false target or lost true target (exact direct
  method/route/service triple or indirect service), or a lost correct
  ambiguous abstention (true with both sets empty).
- **2**: invalid input, including incomplete runs and failed static predictions.
  Check the indicated input before comparing again.

Changes are counts by case ID and reason. Improvements are the reverse changes;
they never cancel losses, even within one case or when aggregate scores tie.
No target values, sources or exception details are printed.
