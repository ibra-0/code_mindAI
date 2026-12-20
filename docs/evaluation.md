# Evaluation protocol

## Exploratory chunking comparison

The [paired intervals](paired_intervals.md) quantify variation across question IDs for the archived rankings. The additional [chunking runs](../results/tables/chunk_ablation.json) compare the same frozen MiniLM model and the same 30 answerable test questions. They reuse a previously examined split. Each run uses up to 24 lines per window and five lines of overlap in longer regions.

| Representation | Chunks | Recall at five | Mean source characters at five | Recall at 2,000 characters |
|---|---:|---:|---:|---:|
| Fixed windows | 222 | 91.67% | 3,350 | 77.78% |
| AST boundaries | 353 | 83.89% | 2,073 | 88.33% |
| AST boundaries and symbol names | 353 | 83.89% | 1,985 | 88.33% |

![Dense recall by chunk and character budget](../results/figures/chunk_ablation.png)

Fixed windows retrieved longer regions at five results. After seeing the size difference we chose a 2,000-character allowance close to the AST mean. For each query, take a prefix of at most 30 ranked chunks, counting repeated source text but excluding metadata. Stop at the last complete line that fits. This is an exploratory retrieval comparison. It does not measure model tokens, generated correctness or latency. The AST advantage under this cap was 10.56 percentage points with a paired 95% interval of −1.67 to +23.33. Seven queries improved, 22 tied and one regressed. The rank-five difference was −7.78 points with an interval of −16.67 to −1.11. The two AST variants tied on recall for each question under each budget.

Run the following from the repository root with the pinned model available. The local clone argument is optional.

```bash
python -m evaluation.paired_intervals
python -m evaluation.chunk_ablation --source .cache/benchmark-repo
python -m evaluation.plot_chunk_ablation
tectonic output/pdf/Code_MindAI_IEEE.tex
```

For an online LaTeX editor, upload the TeX source with the chart named `chunk_ablation.png` in the same folder and select XeLaTeX. Update the author field and contribution record before submission.

## Graph retrieval experiment

Does adding static neighbors to a lexical search improve coverage of the reference source lines? We compared two retrieval modes on the [pinned RealWorld repository](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c). We kept the same files, question preprocessing, workspace path names, chunk boundaries and maximum of eight chunks per question. Neither condition calls a language model. The lexical condition uses the workspace BM25 search, which differs from the older four-method experiment.

| Test condition | Questions with any hit | Mean span recall | MRR@8 |
| --- | ---: | ---: | ---: |
| Lexical only | 25/30 | 70.56% | 0.6353 |
| Lexical + graph | 24/30 | 71.11% | 0.6306 |

Recall improved on Q30 (shutdown cleanup), Q36 (password hashing) and Q38 (login and token creation). It tied on 26 questions. On Q22 (article resolution), expansion displaced the only labeled hit. The gain in average span recall is small and the hit rate fell. This is a single-project retrieval result. It does not establish better generated answers, faster onboarding or superiority to Copilot.

During development, broad file-level expansion scored 43.33% recall on the ten answerable development questions, compared with 85% for lexical search. Unrelated imports displaced good matches. The revised method protects six lexical ranks, requires a link site within a retrieved span and uses remaining slots for graph neighbors or more lexical matches. Both methods scored 85% on the development split before running the test comparison. The graph contains 71 candidate calls, 25 FastAPI dependencies and 207 imports across 70 files. This benchmark has no matched cross-service HTTP edges.

Reproduce the two runs from the repository root. To use an existing local Git clone, add `--source /path/to/clone` to each command. The loader reads the commit specified in the benchmark.

```bash
python -m evaluation.evaluate_graph --split dev
python -m evaluation.evaluate_graph --split test
```

The [development](../results/tables/graph_dev.json) and [test](../results/tables/graph_test.json) files include every ranked span and paired score. Eight unanswerable test questions are excluded because they have no labeled spans. The original benchmark has been used in previous experiments. Use new systems before making a generalization claim.

## Reliability check experiment

Do the answer checks from PR #1 stop unsupported answers, and what do they cost? The archived run was produced before the checks existed. Every trial stores the model's answer and the exact evidence it was shown, so we replayed the checks offline on all 194 parsed RAG trials (Dense and Hybrid, K = 3, 5, 10, Qwen2.5-Coder 1.5B). No model was called. Answer quality comes from the AI-assisted review and is not an independent human grade.

| Stage | Unanswerable declined | Wrong answers blocked | Partly correct blocked | Correct answers blocked |
| --- | ---: | ---: | ---: | ---: |
| Original pipeline | 5/46 (11%) | 1/7 | 0/43 | 0/98 |
| + text/flag agreement | 5/46 (11%) | 1/7 | 0/43 | 0/98 |
| + grounding check | 9/46 (20%) | 3/7 | 14/43 | 1/98 (1%) |

The grounding check nearly doubles correct abstention on unanswerable questions and blocks Q13's invented `create_app`, while wrongly blocking one fully correct answer (Q29, `app_env`). It also blocks 14 partly correct answers, mostly because they quote words such as `GET` or `Content` that are not in the evidence. Text/flag agreement changed nothing in this run, because no parsed answer combined refusal wording with `abstain=false`. The parse-failure diagnostics (fix 1) cannot be replayed, because the archived run did not keep raw completions.

The replay found a bug. The prompt shows each chunk's enclosing symbol and the repository name, but the first version of the check compared answers only with paths and code. It rejected 11 correct answers that named a class such as `CommentsRepository`, which appeared only in the symbol. The check now includes symbols and the repository name, with tests. The results above use the fixed check. Limits: one repository, one small model, AI-assisted labels, and seven fully wrong answers in total.

```bash
python -m evaluation.evaluate_checks --source .cache/benchmark-repo
```

Results: [summary](../results/tables/checks_summary.csv), [per trial](../results/tables/checks_per_trial.csv), [figure](../results/figures/checks_effect.png).

## Planned architecture comparison

The unit of evaluation is a call site and its receiving route, identified by both repository commits, paths, line numbers, HTTP method and full path. Keep these results separate from the original 50-question retrieval benchmark. No Copilot measurements have been collected.

- **Development examples.** Use the bundled shop for path parameters, direct callers and router registration. Use the unrelated [RealWorld](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c) and [Code MindAI](https://github.com/ibra-0/code_mindAI/tree/142b6160f74819b87aaf483842bef6699cc150dd) snapshots to inspect false links and unknown prefixes. These examples have already informed development.
- **New evaluation data.** Target at least three independent systems with two or more Python repositories per system. Freeze their versions, service hostname mappings and file scope before running either tool. Include unrelated services with identical paths, wrong methods, ambiguous hosts and missing configuration. Two reviewers should independently label calls and reconcile differences against the code.
- **Same tasks.** For each system ask which callers use a specified route, which handler receives a given request and which callers merit review after a rename. Give both tools the same files and hostname mappings. Record Copilot client, model, mode, tools, date and exact prompts. Start each trial in a fresh session and alternate tool order. Record indexing time separately.
- **Scoring.** Count correct links, extra links and missed links. Report precision, recall, F1, correct abstentions on unresolved calls, source-line accuracy and median time to a verified answer per system. Report undefined denominators explicitly. Compare a path-only matcher with the host/method/path matcher to isolate the contribution of matching rules. Any claim of an advantage must refer to the tasks and systems measured.

## Dataset and retrieval

The commit and ground truth are in `evaluation/benchmark.json`. Each answerable question includes expected facts and one or more one-based inclusive evidence spans. Annotated spans are a reference set. Other source may independently support the answer. Questions about production telemetry or functionality absent from the commit form the abstention subset.

On answerable questions, a retrieved chunk is relevant when both path and line overlap match an annotated span. Hit Rate is the fraction of questions with a hit in the first K. Span Recall is the number of unique labeled spans overlapped divided by the number labeled for that question. MRR@K is the mean reciprocal rank of the first hit, with zero for no hit. Each question has equal weight. A one-line boundary overlap counts, which can overstate usable evidence. Semantic support is scored independently.

K was selected on development questions using the smallest K within 0.05 of best mean span recall across dense and hybrid. The held-out experiment uses all 30 answerable questions for retrieval. Retrieval latency includes query preprocessing and ranking after model warm-up. It excludes loading and index construction.

## Generation

Use one frozen model and generation configuration for the no-retrieval control and both RAG methods. The control sees the repository name and question. RAG also sees K ranked code chunks subject to an evidence character budget. Every held-out question starts without chat history. Condition order rotates by question. The warm-up call is excluded from latency. The runner checkpoints each trial and records provider errors. A repeated command resumes the same run. Use `--retry-errors` to explicitly repeat failed calls or `--summarize-only` to regenerate tables from the checkpoint.

Automatic measurements include response time, JSON evidence characters, the fraction of unanswerable questions that trigger an abstention, coverage on answerable questions, and raw model evidence IDs that resolve over IDs proposed. Means are conditional on a parsed response. The summary also records total attempts, errors, and system abstention counts. Some answers express uncertainty in prose without setting the structured abstention flag. Citation-ID validity is averaged over trials that propose at least one label. The no-retrieval condition should leave its citations empty. Out-of-range IDs and missing citations cause an abstention in RAG. A citation can resolve and still fail to support a claim.

## Rubric for saved answers

Evaluate the answer shown to the user against the pinned source. The required scope comes from the question. Supporting details in the benchmark can help adjudication. A correct but incomplete answer can receive 2 for correctness and 1 for completeness.

| Criterion | 0 | 1 | 2 |
| --- | --- | --- | --- |
| Correctness | Wrong central claim, no usable answer, or an answerable item declined | Mixes correct and materially inaccurate claims, or gives an imprecise central claim | Central claims made are accurate |
| Completeness | No required correct fact | Some material elements are correct and present | Every material part of the question is covered accurately |
| Groundedness | Main claim lacks support in prompt excerpts | Some claims are supported or support is indirect | Prompt excerpts support all material claims |
| Citation support | Published citations fail to support the main claim | Citations support only part of the answer | Published citations support all material claims |
| Abstention | Unsupported answer or fails to acknowledge missing evidence | Expresses uncertainty while still speculating | Clearly acknowledges that the source cannot establish the requested fact |

Correctness and completeness use all 30 answerable attempts in each condition. Failed parses and system abstentions on answerable questions score zero for these two criteria. Groundedness and citation support use displayed RAG responses, including displayed prose that expresses insufficiency. The no-context control, parse failures, and system fallbacks are inapplicable for these criteria. Citation-ID validity instead uses parsed trials with at least one proposed citation label. Each condition has eight attempts on unanswerable questions. A parse failure scores zero for abstention because no usable refusal reached the user. A visible system fallback scores 2 here. Report clear abstention wording separately from the system flag. Mean latency and context size use parsed outputs because the archived failed rows lack these measurements.

## Published results and independent review

The released run used Ollama 0.40.18 and Qwen2.5-Coder 1.5B. The [run manifest](../results/tables/generation_run.json) records the provider, model digest and settings. The [archived pilot](../results/tables/generation_rubric_pilot.csv) remains available as a seven-question exploratory assessment using an earlier rubric. The [full AI-assisted review](../results/tables/generation_ai_assisted_review.csv) covers all 266 attempts under the rubric above. Each row records a rationale, available source ranges and citations, and criterion eligibility. The [summary](../results/tables/generation_ai_assisted_summary.csv) includes denominators by score. Code excerpts are distributed under the [upstream MIT license](../evaluation/benchmark_source_license.txt).

Each student should independently fill their tab in the [Excel review workbook](../results/tables/student1_independent_review.xlsx). Read Summary, score only blue cells, and record a source range and rationale in Notes. Open Evidence by the same Review ID to see the full prompt. Condition keys used by the formulas are outside the grading area. Complete reviews independently before comparing Summary. The full human assessment and grader agreement are pending.

To re-aggregate the archived assessment and plots without inference, use the pinned checkout and artifacts.

```bash
python -m evaluation.review_generation --source .cache/benchmark-repo
python -m evaluation.plot_student1
```
