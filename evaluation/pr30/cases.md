# PR30 · frozen v1

SHA-256 of the exact bytes of `cases.json` (UTF-8, LF, including final newline):

`54aabd2af5e15c582e9a8bdbd5d31f6ca49d26027b86ce225e6a369f900bcc5b`

These are 30 independently hand-authored synthetic FastAPI changes, not mined PRs,
adaptations of pilot fixtures or outputs of a review system. The labels were fixed
before evaluation by reading the contracts and peer code. Each record's `reason`
states the deciding evidence or the missing fact. There are ten records per group,
interleaved; no call edges cross records. Names denote fictitious internal services.

## Evaluation boundary

Give a reviewer **only** the value of `input`, never the record, index, filename
derived from an ID, group, reason or expected output. Keep the gold file and this
key outside the reviewer's workspace. The host changes from `before` to `after`;
`peers` is a single snapshot of current clients. Each file map is relative to its
own service root. These are inert source strings, not runnable fixtures.

- **Breaking:** a shown call used to work and now fails to reach the route,
  fails validation or demonstrably breaks the client's consumption of the reply.
  Include each distinct old operation and still-affected service, not merely
  every peer mentioning the path. A caller already sending the new required
  fields is not affected.
- **Compatible:** no demonstrated or unresolved failure for the supplied clients.
  This is not a guarantee for hypothetical external users of the old API.
- **Ambiguous:** a specific missing runtime fact could change the verdict.
  Abstain rather than turning a possible dependency into a finding. Only this
  group sets `abstain` to true. Both non-breaking groups have empty finding lists.

## Evidence coordinates

A direct finding identifies the uppercase old HTTP verb, effective old template
(including router and registration prefixes, excluding query), and peer service.
Count physical lines from 1 in decoded source, including blanks and imports.
Use the method decorator's `@` line in the **old** defining file, not the function
or registration line. Use the start of the **current peer** HTTP call expression,
not a continuation URL, status check or later field access. For example, R05
combines /north and /valves with /{number}; R23 cites the opening call on line 7.

Indirect entries name upstream peers calling an affected peer endpoint that
propagates the failure, not services the host itself calls. In R11 the terminal
raises before returning to arrivals; in R23 lodge does the same for two consumers.

Verify from the repository root with `python3 -m unittest tests.test_pr30_cases`
and `sha256sum evaluation/pr30/cases.json`. The pin covers whitespace and order.
Do not tune v1 against evaluation results; version any future revision separately.
