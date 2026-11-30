import pytest

from evaluation.review_generation import CONDITIONS, MALFORMED, checked_context, review, summarize


def test_pinned_excerpts_must_match_source_and_boundaries():
    sources = {"app/main.py": ["def app():", "    return 1", "", "x = 2"]}
    context = "app/main.py:1-3\ndef app():\n    return 1\n\n\napp/main.py:4-4\nx = 2"
    assert checked_context(context, sources) == ["app/main.py:1-3", "app/main.py:4-4"]
    with pytest.raises(ValueError, match="differs from pinned source"):
        checked_context(context.replace("return 1", "return 3"), sources)


def test_full_trial_review_preserves_failures_and_excludes_unscorable_fields():
    gold = {"path": "app.py", "start_line": 1, "end_line": 1}
    question = {"id": "Q13", "split": "test", "question": "Which value?", "answerable": True, "sources": [gold]}
    cases = []
    judgments = {}
    for method, k in CONDITIONS:
        err = MALFORMED if method == "hybrid" else ""
        context = "app.py:1-1\nx = 1" if method == "dense" else ""
        cases.append({"id": "Q13", "method": method, "k": k, "question": "Which value?",
                      "answerable": True, "error": err, "context": context, "abstained": None if err else False,
                      "citations": "app.py:1-1" if context else "", "reported_labels": int(bool(context)),
                      "valid_labels": int(bool(context)), "elapsed_ms": None if err else 100, "context_chars": len(context)})
        if not err:
            scores = [2, 2, 2, 2, None] if context else [2, 2, None, None, None]
            judgments["Q13", method, k] = (scores, "The correct value is 1.")
    benchmark = {"questions": [question]}
    sources = {"app.py": ["x = 1"]}
    result = summarize(review(benchmark, cases, sources, judgments.copy()))
    assert result["malformed_json"].sum() == 3
    assert result.loc[result["method"] == "hybrid", "correctness_mean"].eq(0).all()
    assert result.loc[result["method"] == "hybrid", "citation_support_n"].eq(0).all()
    assert result.loc[result["method"] == "hybrid", "mean_response_ms_parsed"].isna().all()
    cases[1]["citations"] = "app.py:2-2"
    with pytest.raises(ValueError, match="outside verified prompt evidence"):
        review(benchmark, cases, sources, judgments.copy())
