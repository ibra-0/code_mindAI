# Student 1 completion checklist

## Completed

- Reviewed the original paper and described the scope of the Code MindAI comparison. [Research report](student1_research_report.md)
- Validated all 50 benchmark items against the pinned commit, including 12 development and 38 held-out questions. Clarified Q42 and preserved its source ranges and split. [Benchmark audit](student1_benchmark_audit.md)
- Checked AST boundaries, overlap, line metadata, normalized MiniLM embeddings, FAISS, TF-IDF, BM25 and RRF. Fixed physical source-line handling, degenerate BM25 IDF and nonunit saved vectors. The verified index has 70 source files and 353 chunks.
- Reproduced every non-timing value in the 480 retrieval rows at K=3, 5 and 10. Kept the historical measurements and the development-selected K=5. Published a held-out rank trace for 49 annotated spans. [Retrieval figure](../results/figures/retrieval_comparison.png)
- Reviewed all 266 archived generation attempts against the pinned code and recorded 34 parse failures. Exported scores, reasons, evidence, statistics and four PNG figures. [Per-trial audit](../results/tables/generation_ai_assisted_review.csv)
- Prepared separate reviewer sheets and checked that entering a score updates only the relevant reviewer aggregate. [Workbook](../results/tables/student1_independent_review.xlsx)
- Prepared the [Russian defense guide](student1_defense_guide.md), [Russian code walkthrough](student1_code_walkthrough.md) and [English five-slide content](student1_presentation_content.md).
- Ran the full suite with cached real MiniLM weights. It passed 23 tests, with four upstream dependency warnings. Executed the notebook code cells, checked the exported workbook, and regenerated archived generation summaries and the figures.

## Partially completed

- Generation quality has a full AI-assisted evaluation. Independent human ratings are pending. Use both review tabs before comparing judgments.
- Response parsing failures were counted and included in the aggregates. Per-trial failure diagnosis is limited because the archived run records no rejected completion or stop reason.

## Pending

- Both students independently score the workbook and document agreement and reconciled judgments.
- Student 2 owns response-format diagnostics, evidence-aware abstention, and generation integration improvements. [Handoff](student2_remaining_tasks.md)

## Reproduction

Run from the project root with the environment installed and a local checkout containing the benchmark commit. The repository source can also be downloaded by omitting the `--source` flags. The first dense run needs the pinned MiniLM weights.

```bash
export HF_HOME="$PWD/.cache/hf"
export MPLCONFIGDIR="$PWD/.cache/matplotlib"
HF_HUB_OFFLINE=1 CODE_MIND_AI_TEST_REAL_MODEL=1 .venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.evaluate_retrieval --source .cache/benchmark-repo --output .cache/student1-reproduction
.venv/bin/python -m evaluation.analyze_retrieval --source .cache/benchmark-repo
.venv/bin/python -m evaluation.review_generation --source .cache/benchmark-repo
.venv/bin/python -m evaluation.plot_student1
```

The review command verifies and aggregates stored generation outputs. To reproduce the provider measurements with fresh calls, start Ollama with the recorded model and run the original generator into a clean result directory. The generation manifest records the settings and model digest. Timing and outputs can vary by runtime. [Run manifest](../results/tables/generation_run.json)

```bash
export CODE_MIND_AI_LLM_PROVIDER=ollama
export CODE_MIND_AI_LLM_MODEL=qwen2.5-coder:1.5b
.venv/bin/python -m evaluation.evaluate_generation --source .cache/benchmark-repo --output .cache/student1-reproduction
```
