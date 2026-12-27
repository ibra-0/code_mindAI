# Offline review pilot (contract v1)

This is a **synthetic regression smoke test**, not a held-out evaluation.
From the repository root with Python 3.12 and the project dependencies installed:

```sh
python -m pytest -q tests/test_review_pilot.py
python -m evaluation.review_pilot
```

The command prints one JSON object. Exit 0 means all eight cases passed,
1 means a case failed, and 2 means the pipeline could not be imported.
Until the parallel pipeline lands, only the harness tests can pass: they
inject a stub using the existing evidence collector and review generator
with synthetic trace fields. The command never substitutes that stub.

## Inputs and expectations

The pilot rebuilds snapshots from the files returned by `shop_report`.
It uses the edited service (accounts for baseline), fixed synthetic commits,
unchanged pinned peers, and a 12,000-character budget. It calls
`review_routes` and `changed_paths` as the GitHub cache does. Cache IDs,
PR metadata and URLs are placeholders; addition/deletion counts are zero.
No GitHub fetch, configured model, credentials or API server is needed.

| Case | Expected removed GET route → direct caller |
| --- | --- |
| rename | /v1/users/{user_id} → payments |
| prefix | /v1/users/{user_id} → payments; /v1/limits/{user_id} → inventory |
| alias, unknown, shift, baseline | none |
| provider_error, unsupported | same as rename |

Orders is upstream, not direct. An unresolved host is not proof of a
removed endpoint. The first six cases use no provider. The last two must
actually call a local fake that raises `ProviderError` or returns an unknown
ID, E999. Both must retain static coverage without generated findings;
the latter must record at least one rejection.

The direct pairs in the report must match the table. Each expected pair
needs a separate risk citing both the old route and the pinned call site
by service, side, file and starting line. Duplicate or unmatched valid
risks count as false alarms. Invalid evidence counts bad addresses (including
unused ones) plus findings with missing or invalid citations. All addresses
must resolve to the pinned commit and an inclusive, one-based line range.
The trace's checked count is the number of valid findings across changes,
risks and tests, not the number of citations or a guarantee of correctness.
The pilot checks trace shape, common limitation leaks and observed fake calls.
It emits only fixed labels, flags and metrics, never findings or exception text.

Median and nearest-rank p95 measure one timed review call per case, including
failed calls but excluding fixture construction and scoring. Cost is unknown
(`null`); fake calls do not measure billing. No latency threshold, real provider,
live PR, HTTP integration, semantic accuracy, full English/redaction audit or
generalization check is included. Re-run the command after pipeline integration.
