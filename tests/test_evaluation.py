import pandas as pd

from evaluation.evaluate_generation import summarize


def test_generation_error_and_abstention_denominators():
    trials = pd.DataFrame([
        {"id": "Q01", "method": "dense", "k": 5, "answerable": True,
         "abstained": False, "error": "", "valid_labels": 2, "reported_labels": 2,
         "elapsed_ms": 200.0, "context_chars": 3000},
        {"id": "Q02", "method": "dense", "k": 5, "answerable": False,
         "abstained": True, "error": "", "valid_labels": 0, "reported_labels": 0,
         "elapsed_ms": 100.0, "context_chars": 3000},
        {"id": "Q03", "method": "dense", "k": 5, "answerable": False,
         "abstained": None, "error": "Invalid JSON", "valid_labels": 0, "reported_labels": 0,
         "elapsed_ms": None, "context_chars": 0},
    ])
    result = summarize(trials, 5).iloc[0]
    assert result["attempts"] == 3
    assert result["n"] == 2 and result["provider_errors"] == 1
    assert result["unanswerable_n"] == 2 and result["unanswerable_abstained"] == 1
    assert result["unanswerable_abstention"] == 1
    assert result["answerable_coverage"] == 1
    assert result["response_ms"] == 150
    assert result["citation_id_validity"] == 1
