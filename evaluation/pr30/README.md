# PR30 v1 runner

Run from the repository root with Python 3.12 and the dependencies for the
selected modes. The frozen cases and `evaluation.pr30.modes.predict` are
separate inputs to this runner. Use the SHA-256 published at freeze time
(**not** a digest recomputed from an untrusted copy). It covers the exact
JSON bytes, including whitespace. The default is `evaluation/pr30/cases.json`;
use `--cases PATH` for another copy.

```sh
python -m evaluation.pr30.run --modes static \
  --sha256 "$FROZEN_SHA256" --output static.json

python -m evaluation.pr30.run --modes diff static graph_ai \
  --sha256 "$FROZEN_SHA256" --diff-transport v1.1 --output comparison-v1.1.json \
  --ollama-url http://127.0.0.1:11439 --model qwen2.5-coder:1.5b
```

Static runs offline with no provider, even in mixed runs. Both diff and
graph_ai (including either mode alone) require the existing
HTTPProvider with fresh Ollama settings, no API key, and environment proxies
disabled. Both explicit values above are required. Start the local server
with the model already installed separately; this CLI never pulls models.
Record the repository revision, model digest and machine alongside the
report when comparing runs.

## Diff transport versions

Keep the original v1 report. Use a **different output path** for v1.1;
the runner replaces its destination after each attempt. Reports containing
diff record `metadata.diff_transport`. Original unversioned diff reports
used v1. To reproduce that transport, use `--diff-transport v1` with a new
path: the standard provider expects a JSON string inside `answer`.

The default `v1.1` requests an object instead, using Ollama's native
`format` schema at the same loopback endpoint. Only the diff system
instruction about the answer type changes; user messages and generation
options are unchanged. All fields are required, with no extra keys, at most
20 direct claims and empty citations. The adapter serializes the returned
answer object once for the existing mode parser. It does not repair claims,
resolve contradictions, retry, or fall back to another transport. Invalid
responses fail the attempt. Graph AI still uses the standard HTTPProvider.
Compare versions separately; this is a transport change, not a scoring change.

## Report and scoring

The runner checks IDs R01–R30, ten per group, and abstention labels before
prediction. For each mode in CLI order it processes the frozen array in order,
passing a fresh copy of only `input`, the mode and the provider. Predictions
must follow the v1 contract, including sanitized findings (no raw code or
errors). The runner does not verify evidence or infer new predictions.

JSON contains `sha256`, `rows` (id, group, mode, elapsed_ms, prediction,
expected) and `summary` keyed by mode. Each mode reports:

- Micro precision and recall over per-case sets of exact (method, route,
  service) triples and separately indirect services. Evidence coordinates
  are not scoring keys. Undefined ratios are null.
- Compatible cases with any direct or indirect alert, counted once per case.
  Ambiguous abstention is the fraction of **all** ambiguous cases with
  `abstain: true` and neither direct nor indirect claims.
  Exceptions, malformed predictions and unavailable results count as failed
  calls, not abstentions: empty predictions still incur missed targets.
- First observation as cold_ms (including lazy setup), then nearest-rank
  p50_ms/p95_ms over subsequent attempts including failures. No warm-up,
  cache reset or report-writing time is included in the measured calls.
- Reported model calls and invalid evidence summed across attempts. Token
  and USD totals are null if any value is unknown; unknown_tokens and
  unknown_cost_usd count such rows. An exception without usage data
  contributes no reported calls and unknown tokens/cost.

Use a new output path in an existing directory. Each completed attempt
atomically replaces the report with the rows and summaries so far. Check
for 30 rows per requested mode before using results. Restart from scratch
after interruption, not by appending. Exit codes: 0 success, 1 execution
failure (inspect failed_calls), 2 invalid arguments or corpus, 130 Ctrl-C
during execution. A failure before the first checkpoint leaves no new report.

## Isolated tests

With pytest, httpx and python-dotenv from the repository requirements:

```sh
python -m pytest -q tests/test_pr30_run.py
```

Tests use generated fixtures and stub predictors, not the frozen cases,
parallel mode implementation or a running model.
