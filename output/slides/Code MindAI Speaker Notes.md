# Code MindAI defense speaker notes

Target speaking time is **11:25**, including the walkthrough. Reserve Q&A for after the presentation.

| Slides | Presenter |
| --- | --- |
| 1–8 | Ibrakhim Razyyev |
| 9–12 | Mukhitdin Yerbolat |
| 13–15 | Narikbay Azamat |
| 16 | All three presenters |
| 17 | Ibrakhim Razyyev |

Presenter assignments are for rehearsal. Use slide 16 to describe work you actually completed.

## 1. Code MindAI

**0:00–0:20 · Ibrakhim Razyyev**

- Introduce Ibrakhim Razyyev, Mukhitdin Yerbolat and Narikbay Azamat. Our project asks whether a repository assistant can help a developer trace behavior and verify an answer against the source code.
- We will trace a request through the system and assess how a classifier changes which answers users see.

Sources

- Final Examination Instructions, pp. 1–3
- README.md

## 2. A developer question can span several files

**0:20–0:55 · Ibrakhim Razyyev**

- Take a developer who has just joined the project. They need to find where login turns into a token, or which service owns the endpoint called by orders. A search can find a route name, but answering the question often requires following the route into helpers and sometimes into another repository.
- We aimed to expose the code that supports an answer. We set three practical objectives: retrieve relevant spans, generate answers that cite those spans, and surface dependencies that can be checked in the browser. Onboarding motivates the design. We did not measure onboarding time.

Sources

- README.md
- docs/research_reference.md
- evaluation/benchmark.json, Q38

## 3. Prior work on conversational code search

**0:55–1:25 · Ibrakhim Razyyev**

- The 2025 paper by Cherednichenko and colleagues is the closest reference. It studies conversational questions over an ERP/CRM codebase using file extraction, LLM summaries, entity extraction, OpenSearch embeddings and query rewriting.
- We reused the high-level ingestion and contextual answer pattern. We indexed original source spans, then evaluated lexical and semantic retrieval on the same frozen corpus and added an LLM-only control. TF-IDF, BM25, MiniLM embeddings and reciprocal rank fusion are established methods. The project contribution is their comparison under one protocol and the separate navigation workspace.

Sources

- Cherednichenko et al. (2025), Sections 3–5, https://ceur-ws.org/Vol-3983/paper6.pdf
- docs/research_reference.md
- docs/evaluation.md

## 4. The benchmark covers five Python repositories

**1:25–2:12 · Ibrakhim Razyyev**

- FastAPI RealWorld is the original study. It has 50 questions, including 38 test questions and 30 answerable test questions. The original retrieval and generation results use those splits. The commit pin makes source lines reproducible.
- The expanded benchmark adds Flask, Requests, Click and Starlette. Across 200 questions, the annotations mark 130 answerable and 70 unanswerable from the pinned source. Each answerable item has labeled source spans. Codex helped prepare these annotations.
- In the classifier evaluation, all questions from one repository stay together in the test fold. We train and tune on the other four. Every question gets one prediction made without training on that repository.

Sources

- evaluation/benchmark.json
- results/answerability/manifest.json
- docs/answerability.md

## 5. Code snippets connect retrieval to generation

**2:12–2:57 · Ibrakhim Razyyev**

- Follow the top row. Ingestion reads a pinned snapshot. Python AST identifies function and class boundaries. Long spans use windows of up to 24 lines with five lines of overlap. Each chunk retains its path, symbol and source lines.
- At query time, the selected retriever ranks chunks. Dense uses normalized 384-dimensional MiniLM embeddings and exact inner-product search in FAISS. With unit vectors, that score equals cosine similarity.
- The prompt passes bounded excerpts with evidence labels. The provider returns JSON, then the application resolves cited IDs to source lines or abstains when validation fails. That validation checks the evidence labels. Human reading is needed to establish claim support.

Sources

- docs/architecture.md
- src/ingestion/chunker.py
- src/embeddings/embedding_model.py
- src/generation/rag_pipeline.py

## 6. Four rankers share one chunk collection

**2:57–3:29 · Ibrakhim Razyyev**

- TF-IDF and BM25 use identifier-aware lexical tokens. BM25 also accounts for document length and saturates term frequency. Dense matches the question and chunks in the learned embedding space.
- Hybrid combines BM25 and dense ranks with reciprocal rank fusion. A result contributes one over sixty plus rank in each list. This avoids combining incompatible raw scores. Agreement can help or can displace a useful result.
- Python runs indexing and evaluation. FastAPI serves the repository and architecture endpoints. Streamlit runs the repository chat while the browser workspace exposes graph navigation. Historical generation used Qwen2.5-Coder 1.5B through Ollama.

Sources

- src/retrieval/
- src/api/main.py
- app/streamlit_app.py
- results/tables/generation_run.json

## 7. The graph connects code locations across services

**3:29–4:09 · Ibrakhim Razyyev**

- The architecture workspace scans syntax without running the scanned code. The analyzer records imports, direct or typed calls and FastAPI dependencies. For common HTTP clients it matches a configured host, method and resolved route path, including router prefixes.
- Forward traversal reveals candidate dependencies. Reverse traversal from a route lists candidate callers. Graph-assisted Q&A starts with workspace BM25, preserves six of eight lexical positions, and can use the remaining positions for neighbors linked from retrieved spans. Calls take priority over imports.
- Dynamic dispatch, proxy rewrites and runtime choices may produce missing or extra links. A developer should open the linked code before acting.

Sources

- docs/architecture.md, Architecture workspace
- src/architecture/analyze.py
- src/architecture/retrieval.py

## 8. Follow orders into payments

**4:09–5:19 · Ibrakhim Razyyev**

- Open the local architecture workspace with FastAPI already running. In Code guide select orders / POST /v1/orders. Open the walkthrough and select step 2. Point to the arrow between orders and payments.
- Show the caller's JSON request carrying user_id and amount. Then show the receiving handler and open a source reference. The screenshot shows the same step and can carry the demo if the live interface is unavailable.
- In the question mode menu select Check evidence and choose orders. Ask how place_order calls payments. Open a retrieved line range, then explain that Require evidence skips generation if either classifier returns a negative prediction.
- The shop is a product demo. The paired generation results use only the five pinned benchmark repositories.

Sources

- README.md, A first change in the shop
- docs/walkthrough.jpg
- README.md, Repository chat
- examples/shop/orders/app/routes.py, lines 10–13
- examples/shop/payments/app/routes.py, lines 9–16

## 9. Dense led the four-method retrieval comparison

**5:19–6:03 · Mukhitdin Yerbolat**

- For each question, Hit Rate gives credit for any labeled span in the top K. Span Recall measures the proportion of unique labeled spans retrieved. MRR rewards an earlier first hit. A match requires the same path and overlapping lines.
- At K=5, dense led hybrid by five percentage points of mean span recall. The paired 95% bootstrap interval was −5.0 to +16.7 percentage points, which includes zero. Lexical methods had shorter warmed query times, excluding index creation.
- Q18 illustrates the trade-off. Dense placed the relevant registration branch first. BM25 placed it twentieth and hybrid moved it to eleventh. This is one explanation for a miss in the top five, alongside questions where candidate rankings agree.

Sources

- results/tables/retrieval_summary.csv, test rows at K=5
- results/tables/paired_intervals.csv, dense vs hybrid span recall
- docs/evaluation.md, Metrics and protocol
- docs/student1_presentation_content.md, Q18

## 10. RAG scored higher in the historical generation review

**6:03–6:42 · Mukhitdin Yerbolat**

- The archived run evaluated seven conditions on the same 38 questions with fresh context, one frozen model and temperature zero. This table shows the no-retrieval control and the two conditions at K=5. Its correctness scores come from source-checked AI-assisted grading. Mukhitdin’s manual labels on slide 14 come from the later 200-query run.
- Correctness is out of two, averaged over 30 answerable attempts per condition, with parse failures and refusals scored zero. Both RAG conditions had higher means than the control. The roughly 0.04-point hybrid over dense difference is small and descriptive.
- Across all conditions, 34 of 266 attempts returned malformed JSON. At K=5, each condition issued one system abstention in eight unanswerable cases. Every proposed evidence ID resolved in parsed RAG results at K=5. Unsupported claims still appeared, so evidence-ID validity must be interpreted as label resolution.

Sources

- results/tables/generation_run.json
- results/tables/generation_summary.csv
- results/tables/generation_ai_assisted_summary.csv
- docs/evaluation.md, Generation evaluation

## 11. The evidence budget changed the chunking ranking

**6:42–7:09 · Mukhitdin Yerbolat**

- This exploratory comparison used dense retrieval on the same 30 questions from one RealWorld repository. With five chunks, fixed windows reached 91.7% mean span recall and AST with symbol names reached 83.9%. Fixed windows also returned about 69% more source characters.
- With a shared cap of 2,000 source characters per question, AST with symbol names reached 88.3% and fixed windows reached 77.8%. The paired difference was +10.56 percentage points, with a 95% bootstrap interval from −1.67 to +23.33. The interval includes zero.

Sources

- results/figures/chunk_ablation.png
- results/tables/chunk_ablation.json, fixed and symbols variants

## 12. Graph expansion slightly lifted recall and reduced hits

**7:09–7:39 · Mukhitdin Yerbolat**

- This paired test used 30 answerable questions from the already used RealWorld benchmark, a budget of eight chunks and two versions of workspace BM25, with and without static neighbors. This implementation has a separate ranking setup from the four-method comparison. It never invokes generation.
- Recall moved from 70.56 to 71.11 percent. Hit Rate fell from 25 to 24 of 30 and MRR went from 0.6353 to 0.6306. Recall improved on Q30, Q36 and Q38, tied on 26, and fell on Q22. In Q22 the expansion displaced the only labeled hit.
- Graph minus lexical recall was +0.56 percentage points with a paired 95% bootstrap interval from −8.33 to +7.78. The benchmark has no matched cross-service HTTP edges. The shop demonstrates those links, and wider validation needs fresh multi-repository systems. Hand over to Narikbay for the classifiers.

Sources

- results/tables/graph_test.json
- results/tables/graph_dev.json
- results/tables/paired_intervals.csv, graph vs workspace lexical span recall
- docs/evaluation.md, Graph retrieval experiment

## 13. Search signals improve coverage prediction

**7:39–8:43 · Narikbay Azamat**

- We fit two binary models. Answerability asks whether the pinned source contains the answer. Coverage asks whether the top five dense chunks overlap every labeled source span. A positive coverage label requires an answerable question. Overlap is an evidence proxy.
- Features summarize MiniLM and BM25 matches, including scores, gaps between ranks, matching terms and overlap between the retrievers. Nested validation takes place inside the training repositories. Balanced accuracy averages the recall of the positive and negative classes.
- Logistic regression reaches 74.8 percent balanced accuracy on coverage, versus 63.1 for a dense score threshold. The question-only model reaches 79.7 percent on answerability, versus 77.4 for logistic regression using search features. That control suggests wording carries signals about the labels.

Sources

- docs/answerability.md
- results/answerability/summary.csv
- src/retrieval/answerability.py

## 14. Strict checking lowers the unsupported share

**8:43–9:48 · Narikbay Azamat**

- We generated one reply per query with local Qwen and Dense top five. We then applied the held-out classifier decisions to the saved replies. Passing both checks keeps the original reply.
- In the full run, AI-assisted review found an unsupported claim in 99 of 163 shown replies. Both checks retained 30 of those 99 and withheld 24 supported replies. The flagged share is among the replies users would see.
- Mukhitdin manually reviewed the first 50 shown replies, 34 from RealWorld and 16 from Flask. On these replies the strict policy would hide 18 of 25 unsupported replies and 14 of 23 supported replies. His judgments match the AI review on 44 cases. Six differences remain open. This subset records one reviewer’s judgments on two repositories.

Sources

- docs/paired_rag.md, Protocol and results
- results/paired_rag/summary.csv
- results/answerability/predictions.csv
- evaluation/reviews/human/mukhitdin_first_50.json
- results/paired_rag/mukhitdin_first_50_summary.json

## 15. Evidence supports navigation and exposes tradeoffs

**9:48–10:28 · Narikbay Azamat**

- Dense ranked the relevant lines best in the original RealWorld retrieval comparison. The shop demo shows how opening linked lines lets a developer verify a dependency. The graph retrieval comparison was mixed.
- The strict classifier removes some weak answers and some useful ones. For regular use, show the evidence estimates and let users inspect the code. A citation can resolve to a line that fails to support a particular claim.
- The five-repository study uses one local generator and AI-assisted judgments. Mukhitdin reviewed 50 displayed replies from the beginning of that run. The review has one person and two repositories, so it gives no estimate of agreement between students or a human grading rate for all 200 queries. Dynamic behavior and cross-service retrieval accuracy still need evaluation.

Sources

- docs/evaluation.md
- docs/answerability.md
- docs/paired_rag.md

## 16. Team contributions and AI assistance

**10:28–11:10 · All three presenters**

- Ibrakhim describes his confirmed work on the repository workspace proposal. Mukhitdin describes the generation checks and how he reviewed the first 50 replies against source excerpts. Narikbay describes his own confirmed contributions. Allow roughly 14 seconds each.
- The project includes multi-repository architecture exploration, diagram-linked walkthroughs and GraphRAG. Codex helped implement the repository and architecture workspace, annotate the benchmark, fit the classifiers, run experiments and review benchmark replies. Anthropic Claude suggested follow-up analyses. The full replay figures use AI-assisted judgments, with a separate manual review of 50 displayed replies.
- The Qwen model generated responses in the archived experiment and assisted the local browser walkthrough. Students should be ready to explain the code paths and the limits of the evidence.

Sources

- docs/team_responsibilities.md
- docs/student1_completion_checklist.md
- docs/paired_rag.md
- results/tables/generation_run.json
- results/paired_rag/mukhitdin_first_50_summary.json

## 17. References

**11:10–11:25 · Ibrakhim Razyyev**

- Point to the original paper, the pinned benchmark repositories and the published prediction and outcome tables. Close by inviting questions about a source span, the benchmark design or the implementation.

Sources

- docs/research_reference.md
- docs/evaluation.md
- results/tables/retrieval_summary.csv
- results/tables/generation_ai_assisted_summary.csv
- results/tables/chunk_ablation.json
- results/tables/paired_intervals.csv
- results/tables/graph_test.json
- results/answerability/manifest.json
- results/answerability/summary.csv
- results/paired_rag/summary.csv
- results/paired_rag/mukhitdin_first_50_summary.json
