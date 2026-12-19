# Paired retrieval uncertainty

From the project root, run `python3 -m evaluation.paired_intervals` to regenerate [the CSV](../results/tables/paired_intervals.csv). The script uses Python’s standard library and reads the archived [per-question retrieval scores](../results/tables/retrieval_per_question.csv), [graph ablation scores](../results/tables/graph_test.json), and [benchmark labels](../evaluation/benchmark.json). It checks that every method has exactly one row for each of the same 30 answerable test questions. The graph comparison uses the workspace lexical retrieval baseline at the same context depth.

Each effect is the mean of the per-question differences, computed as the first method’s score minus the second’s. Hit rate measures whether at least one labeled span was retrieved, recall measures the fraction of labeled spans retrieved per question, and MRR is the mean reciprocal rank of the first matching result. Wins, ties, and losses count positive, zero, and negative differences in that order. Effects and interval endpoints use the original 0–1 scale.

Each of 50,000 bootstrap replicates draws 30 question IDs with replacement and averages their paired differences. The same draws are reused across comparisons and metrics by restoring the pseudorandom generator to seed 2026 for each row. The 2.5th and 97.5th percentiles of the replicate means, with linear interpolation, form the two-sided 95% percentile interval.

| Comparison | Metric | Effect | 95% interval | Wins / ties / losses |
| --- | --- | ---: | ---: | ---: |
| Dense − hybrid at K=5 | Hit rate | +0.0333 | [−0.0667, 0.1333] | 2 / 27 / 1 |
| Dense − hybrid at K=5 | Recall | +0.0500 | [−0.0500, 0.1667] | 3 / 25 / 2 |
| Dense − hybrid at K=5 | MRR | +0.0711 | [−0.0722, 0.2189] | 6 / 19 / 5 |
| Dense − BM25 at K=5 | Hit rate | +0.2000 | [0.0333, 0.3667] | 7 / 22 / 1 |
| Dense − BM25 at K=5 | Recall | +0.2611 | [0.0833, 0.4389] | 12 / 16 / 2 |
| Dense − BM25 at K=5 | MRR | +0.3894 | [0.2089, 0.5572] | 20 / 8 / 2 |
| Graph − workspace lexical at K=8 | Hit rate | −0.0333 | [−0.1000, 0.0000] | 0 / 29 / 1 |
| Graph − workspace lexical at K=8 | Recall | +0.0056 | [−0.0833, 0.0778] | 3 / 26 / 1 |
| Graph − workspace lexical at K=8 | MRR | −0.0048 | [−0.0143, 0.0000] | 0 / 29 / 1 |

On this benchmark, each dense–BM25 interval lies above zero. Every dense–hybrid and graph interval includes zero. The graph hit-rate and MRR differences each come from one question, which leads to discrete bootstrap distributions and endpoints at zero.

These intervals describe question-level uncertainty conditional on the archived retrieval settings, the fixed evidence labels, and a single repository snapshot. The unadjusted intervals apply individually to each metric and comparison. Related questions may share evidence and violate the bootstrap’s independent-question assumption. With 30 questions and many ties, percentile intervals have limited resolution. Generalizing to other repositories or question distributions requires independent evaluation data.
