# Benchmark validation

Source commit `029eb7781c60d5f563ee8990a0cbfb79b244538c` was checked against the local Git objects, benchmark manifest, retrieval configuration and generation manifest. I inspected the expected facts and code excerpts for all 40 answerable questions and reviewed the scope of all 10 unanswerable questions. The output lists the checked ranges and the result per question. The full review script also validates the archived generation prompt excerpts and citation ranges against source at the same commit. [Question-by-question audit](../results/tables/benchmark_validation.csv) · [Pinned repository](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c)

## Correction log

| Item | Original assumption | Verified clarification | Experimental impact |
| --- | --- | --- | --- |
| Q42 | A supplied title produces a replacement slug. | The route computes a candidate only for a truthy title. The repository replaces the current slug only if the candidate is truthy. Empty inputs or candidates can retain the previous slug. | Corrected expected wording only. The question, answerability label, split, source paths and spans are unchanged. Historical generation rows retain their originally stored expected text. The new review uses the clarified answer. |

Q42 is evidenced by `app/api/routes/articles/articles_resource.py:95–105` and `app/db/repositories/articles.py:74–78`. No other expected answers, ranges or split assignments changed. Some expected answers include optional explanatory context. For example Q17 asks for the header name, so “Authorization” answers it fully even without the parsing details from the reference answer.

## Unanswerable items

- Q11 and Q43 concern production telemetry, Q46 a deployed revision, Q47 an incident record, Q48 billing and Q49 personnel approval. A source snapshot cannot establish these runtime or external records.
- Q12 concerns a deployed credential. Reading settings and sample configuration establishes how settings are supplied, while the actual deployed value remains undetermined.
- Q44 asks for live Kubernetes identifiers. The commit contains deployment examples and settings, but no evidence of live cluster identity.
- Q45 and Q50 ask about a particular moderation threshold and Stripe retry behavior. A search of the pinned source and tests found no implementation establishing either feature.

## Split and relevance

The development set has 10 answerable and two unanswerable questions. The held-out set has 30 answerable and eight unanswerable questions. The split has 50 distinct question texts. Items can mention the same repository components. For example Q02 and Q38 concern JWTs but ask for different facts. The source is shared across conditions, while ranking settings are selected on development questions alone. Benchmark labels are absent from the index and generation prompts. Ranking relevance uses positive inclusive line overlap in the same file, which can count a fragment missing the line needed to complete an answer. The annotated spans identify expected evidence and allow additional supporting code during rubric review.
