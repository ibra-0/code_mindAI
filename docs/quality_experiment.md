# Comparing source retrieval with lexical reranking

The reranker uses the same MiniLM model, BM25 index and source chunks as the existing search. It takes the first 40 Dense results and reorders them using query-term overlap, file and symbol matches, explicit code names, and BM25 rank. It returns five source chunks in this experiment and requires no generation model.

| Search method | Hit@5 | Span Recall@5 | All spans found | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 76.92% | 63.04% | 51.54% | 0.547 |
| Existing hybrid (RRF) | 86.92% | 73.77% | 62.31% | 0.703 |
| Dense | 86.15% | 72.46% | 60.00% | 0.681 |
| Lexical reranking (weights selected on four other repos) | 89.23% | 76.27% | 64.62% | 0.730 |
| Lexical reranking (fixed exploratory weights) | 91.54% | 78.19% | 66.92% | 0.740 |

The comparison uses all 130 answerable questions from the five-repository set. Each search uses the same pinned Git revisions and the same legacy file scope. Each of the first five results can match an annotated span by overlapping at least one line in the same file. Hit@5 is the fraction of questions with any such match. Span Recall@5 averages the fraction of spans found for each question. MRR@5 averages the reciprocal rank of the first match, with zero for a miss.

The grouped experiment holds out each repository in turn. It picks weights by maximizing macro-average span recall on the other four repositories, with MRR breaking ties. Its recall improvement over Dense is **3.81 percentage points**. A paired bootstrap across questions within the five fixed repositories gives a 95% interval of **+0.51 to +7.23 points**. The fixed coefficients were chosen after exploring this benchmark and give **+5.73 points** with an exploratory interval of **+2.37 to +9.41 points**. The candidate scoring rule and its grid were developed using this benchmark. The intervals describe variation across questions from these repositories under fixed predictions, and a new repository set is needed for independent validation.

| Repository | Answerable questions | Dense span recall | RRF span recall | Reranking span recall (grouped) |
| --- | ---: | ---: | ---: | ---: |
| RealWorld FastAPI | 40 | 84.17% | 80.42% | 87.50% |
| Flask | 23 | 66.81% | 66.23% | 69.86% |
| Requests | 23 | 62.32% | 66.67% | 68.12% |
| Click | 22 | 65.15% | 78.03% | 67.80% |
| Starlette | 22 | 75.00% | 72.73% | 79.55% |

Existing hybrid outperformed the grouped reranker on Click, where adding candidates outside the Dense pool may help. These measurements test source retrieval. Answer accuracy, unsupported claims, abstention and cross-language performance require separate evaluations. The historical coverage classifier estimates a target defined on the first five Dense hits and should keep that input if exposed alongside reranking.

## Expanded file scope

The updated application also indexes workflows, configuration and further source and documentation formats. Running the same questions against the expanded corpus gives the following results. The gold spans still describe the original questions about these Python projects.

| Search method | Hit@5 | Span Recall@5 | All spans found | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 68.46% | 56.12% | 46.15% | 0.505 |
| Existing hybrid (RRF) | 86.15% | 70.88% | 58.46% | 0.673 |
| Dense | 84.62% | 70.79% | 59.23% | 0.638 |
| Lexical reranking (weights selected on four other repos) | 90.00% | 75.63% | 65.38% | 0.722 |
| Lexical reranking (fixed exploratory weights) | 90.77% | 76.01% | 65.38% | 0.704 |

The grouped recall gain over Dense is **4.83 points**, with a within-benchmark paired 95% interval of **+1.47 to +8.23 points**. Adding files lowered Dense recall on the existing questions. The larger corpus also lets users ask about newly indexed material such as CI workflows. This benchmark contains no new questions about that material.

**Code search** in the browser runs the fixed exploratory setting for one repository. **Graph** uses a separate lexical and graph pipeline. The experiment compares retrieval methods on one repository at a time. It does not estimate a gain over the default graph mode. The original classifiers still score Dense results, and their historical performance has not been revalidated on the larger corpus.

Full results including per-project scores, snapshot sizes and selected weights are available for the [original index](../results/reranking/legacy.json) and the [expanded index](../results/reranking/expanded.json).

## Reproduce

With the repository dependencies installed, run the experiment against the pinned public snapshots.

```bash
python -m evaluation.evaluate_lexical_reranking --output .cache/lexical_reranking.json
```

For an offline run, put the Git clones with the pinned commits in one directory using the dataset names `realworld`, `flask`, `requests`, `click` and `starlette`. Add `--local path/to/clones` and point `HF_HOME` to a cache containing the pinned MiniLM revision. Use `--current-corpus` to experiment with all files allowed by the current ingestion configuration.
