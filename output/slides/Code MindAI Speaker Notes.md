# Code MindAI defense speaker notes

Target speaking time is **11:45**, including the walkthrough. Reserve Q&A for after the presentation.

Confirm names, personal contributions and speaker assignments before rehearsing. The slide deck carries provisional role assignments. A rehearsal split is Student 1 for slides 2–4 and 9–11, Student 2 for slides 5–8 and 12, and both for the opening and close.

## 1. Code MindAI

**0:00–0:20**

- Introduce the team by name after confirming the roster. Our project asks whether a repository assistant can help a developer trace behavior and verify an answer against the source code.
- The defense covers the system, a short walkthrough and four comparisons with distinct questions.

Sources: Final Examination Instructions, pp. 1–3 · README.md

## 2. A developer question can span several files

**0:20–1:00**

- Take a developer who has just joined the project. They need to find where login turns into a token, or which service owns the endpoint called by orders. A search can find a route name, but answering the question often requires following the route into helpers and sometimes into another repository.
- We aimed to expose the code that supports an answer. We set three practical objectives: retrieve relevant spans, generate answers that cite those spans, and surface dependencies that can be checked in the browser. Onboarding motivates the design. We did not measure onboarding time.

Sources: README.md · docs/research_reference.md · evaluation/benchmark.json, Q38

## 3. Prior work on conversational code search

**1:00–1:45**

- The 2025 paper by Cherednichenko and colleagues is the closest reference. It studies conversational questions over an ERP/CRM codebase using file extraction, LLM summaries, entity extraction, OpenSearch embeddings and query rewriting.
- We reused the high-level ingestion and contextual answer pattern. We indexed original source spans, then evaluated lexical and semantic retrieval on the same frozen corpus and added an LLM-only control. TF-IDF, BM25, MiniLM embeddings and reciprocal rank fusion are established methods. The project contribution is their comparison under one protocol and the separate navigation workspace.

Sources: Cherednichenko et al. (2025), Sections 3–5, https://ceur-ws.org/Vol-3983/paper6.pdf · docs/research_reference.md · docs/evaluation.md

## 4. A pinned FastAPI repository anchors the benchmark

**1:45–2:35**

- The public MIT-licensed FastAPI RealWorld example has routes, services, settings and persistence code. It is large enough to pose cross-file questions and small enough to annotate exact evidence. The commit pin makes the source and line references reproducible.
- Q38 asks how a valid login becomes a JWT tied to a user. The expected evidence is split between the authentication route and the JWT service. Some questions ask about behavior absent from this snapshot and are used to measure abstention.
- Retrieval uses only answerable questions with labeled spans. Generation includes all held-out questions. We selected K=5 on development and reserved the 38-question test split for the comparisons.

Sources: evaluation/benchmark.json, Q38 · Pinned upstream code, https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c · docs/evaluation.md

## 5. Code snippets connect retrieval to generation

**2:35–3:30**

- Follow the top row. Ingestion reads a pinned snapshot. Python AST identifies function and class boundaries. Long spans use windows of up to 24 lines with five lines of overlap. Each chunk retains its path, symbol and source lines.
- At query time, the selected retriever ranks chunks. Dense uses normalized 384-dimensional MiniLM embeddings and exact inner-product search in FAISS. With unit vectors, that score equals cosine similarity.
- The prompt passes bounded excerpts with evidence labels. The provider returns JSON, then the application resolves cited IDs to source lines or abstains when validation fails. That validation checks the evidence labels. Human reading is needed to establish claim support.

Sources: docs/architecture.md · src/ingestion/chunker.py · src/embeddings/embedding_model.py · src/generation/rag_pipeline.py

## 6. Four rankers share one chunk collection

**3:30–4:15**

- TF-IDF and BM25 use identifier-aware lexical tokens. BM25 also accounts for document length and saturates term frequency. Dense matches the question and chunks in the learned embedding space.
- Hybrid combines BM25 and dense ranks with reciprocal rank fusion. A result contributes one over sixty plus rank in each list. This avoids combining incompatible raw scores. Agreement can help or can displace a useful result.
- Python runs indexing and evaluation. FastAPI serves the repository and architecture endpoints. Streamlit runs the repository chat while the browser workspace exposes graph navigation. Historical generation used Qwen2.5-Coder 1.5B through Ollama.

Sources: src/retrieval/ · src/api/main.py · app/streamlit_app.py · results/tables/generation_run.json

## 7. The graph connects code locations across services

**4:15–5:10**

- The architecture workspace scans syntax without running the scanned code. The analyzer records imports, direct or typed calls and FastAPI dependencies. For common HTTP clients it matches a configured host, method and resolved route path, including router prefixes.
- Forward traversal reveals candidate dependencies. Reverse traversal from a route lists candidate callers. Graph-assisted Q&A starts with workspace BM25, preserves six of eight lexical positions, and can use the remaining positions for neighbors linked from retrieved spans. Calls take priority over imports.
- Dynamic dispatch, proxy rewrites and runtime choices may produce missing or extra links. A developer should open the linked code before acting.

Sources: docs/architecture.md, Architecture workspace · src/architecture/analyze.py · src/architecture/retrieval.py

## 8. Follow orders into payments

**5:10–6:25**

- Open http://127.0.0.1:8000/ with FastAPI already running. In Code guide select orders / POST /v1/orders. Open the walkthrough and select step 2. Point to the arrow between orders and payments.
- Show the caller's JSON request carrying user_id and amount. Then show the receiving handler and open a source reference. The screenshot shows the same step and can carry the demo if the live interface is unavailable.
- Go back and select accounts / GET /v1/users/{user_id}. Toggle Change impact. Payments is a direct caller and orders reaches that route through payments. Inventory uses the separate limits endpoint.
- If time permits, ask “How does place_order use payments?” and compare the returned link with the source. The bundled shop demonstrates product behavior. The benchmark experiment uses FastAPI RealWorld.

Sources: README.md, A first change in the shop · docs/walkthrough.jpg · examples/shop/orders/app/routes.py, lines 10–13 · examples/shop/payments/app/routes.py, lines 9–16

## 9. Dense led the four-method retrieval comparison

**6:25–7:25**

- For each question, Hit Rate gives credit for any labeled span in the top K. Span Recall measures the proportion of unique labeled spans retrieved. MRR rewards an earlier first hit. A match requires the same path and overlapping lines.
- At K=5, dense led hybrid by five percentage points of mean span recall. The paired 95% bootstrap interval was −5.0 to +16.7 percentage points, which includes zero. Lexical methods had shorter warmed query times, excluding index creation.
- Q18 illustrates the trade-off. Dense placed the relevant registration branch first. BM25 placed it twentieth and hybrid moved it to eleventh. This is one explanation for a miss in the top five, alongside questions where candidate rankings agree.

Sources: results/tables/retrieval_summary.csv, test rows at K=5 · results/tables/paired_intervals.csv, dense vs hybrid span recall · docs/evaluation.md, Metrics and protocol · docs/student1_presentation_content.md, Q18

## 10. RAG scored higher in the historical generation review

**7:25–8:30**

- The archived run evaluated seven conditions on the same 38 questions with fresh context, one frozen model and temperature zero. This table shows the no-retrieval control and the two conditions at K=5. Scores are from source-checked AI-assisted review. Independent student grading is pending.
- Correctness is out of two, averaged over 30 answerable attempts per condition, with parse failures and refusals scored zero. Both RAG conditions had higher means than the control. The roughly 0.04-point hybrid over dense difference is small and descriptive.
- Across all conditions, 34 of 266 attempts returned malformed JSON. At K=5, each condition issued one system abstention in eight unanswerable cases. Every proposed evidence ID resolved in parsed RAG results at K=5. Unsupported claims still appeared, so evidence-ID validity must be interpreted as label resolution.

Sources: results/tables/generation_run.json · results/tables/generation_summary.csv · results/tables/generation_ai_assisted_summary.csv · docs/evaluation.md, Generation evaluation

## 11. The evidence budget changed the chunking ranking

**8:30–9:10**

- This exploratory comparison used dense retrieval on the same 30 questions from one RealWorld repository. With five chunks, fixed windows reached 91.7% mean span recall and AST with symbol names reached 83.9%. Fixed windows also returned about 69% more source characters.
- With a shared cap of 2,000 source characters per question, AST with symbol names reached 88.3% and fixed windows reached 77.8%. The paired difference was +10.56 percentage points, with a 95% bootstrap interval from −1.67 to +23.33. The interval includes zero.

Sources: results/figures/chunk_ablation.png · results/tables/chunk_ablation.json, fixed and symbols variants

## 12. Graph expansion slightly lifted recall and reduced hits

**9:10–10:05**

- This paired test used 30 answerable questions from the already used RealWorld benchmark, a budget of eight chunks and two versions of workspace BM25, with and without static neighbors. This implementation has a separate ranking setup from the four-method comparison. It never invokes generation.
- Recall moved from 70.56 to 71.11 percent. Hit Rate fell from 25 to 24 of 30 and MRR went from 0.6353 to 0.6306. Recall improved on Q30, Q36 and Q38, tied on 26, and fell on Q22. In Q22 the expansion displaced the only labeled hit.
- Graph minus lexical recall was +0.56 percentage points with a paired 95% bootstrap interval from −8.33 to +7.78. The benchmark has no matched cross-service HTTP edges. The shop demonstrates those links, and wider validation needs fresh multi-repository systems.

Sources: results/tables/graph_test.json · results/tables/graph_dev.json · results/tables/paired_intervals.csv, graph vs workspace lexical span recall · docs/evaluation.md, Graph retrieval experiment

## 13. Source navigation and failure cases

**10:05–10:45**

- The strongest retrieval result here is dense ranking on this single corpus. The generation review supports the value of providing evidence, while malformed outputs and weak abstention remain visible failure modes.
- Graph links let a developer trace candidate dependencies in the product. The paired result gives a mixed retrieval outcome in this benchmark. A fair next evaluation would add independently labeled systems with cross-service edges and have students grade outputs separately.
- The benchmark and model are small. Static analysis misses dynamic behavior. Neither onboarding speed nor cross-project generalization was measured.

Sources: README.md, Limitations and future work · docs/evaluation.md

## 14. Team contributions and AI assistance

**10:45–11:25**

- Confirm the roster and each student's personally completed work before presenting. The two roles on the slide are from the repository's assignment record. Replace them with specific confirmed changes, verification and results for the students actually presenting.
- The student proposed multi-repository architecture exploration, diagram-linked walkthroughs and GraphRAG. Codex helped implement the repository and architecture workspace, prepare benchmark annotations, build tests and materials, run experiments and review archived answers. Anthropic Claude suggested follow-up analyses. The generation review uses AI-assisted scores.
- The Qwen model generated responses in the archived experiment and assisted the local browser walkthrough. Students should be ready to explain the code paths and the limits of the evidence.

Sources: docs/team_responsibilities.md · docs/student1_completion_checklist.md · results/tables/generation_run.json

## 15. References

**11:25–11:45**

- Point to the original paper, upstream benchmark repository, ranking and model references, and the repository artifacts for the reported comparisons. Close by inviting questions about a source span, the benchmark design or the implementation.

Sources: docs/research_reference.md · docs/evaluation.md · results/tables/retrieval_summary.csv · results/tables/generation_ai_assisted_summary.csv · results/tables/chunk_ablation.json · results/tables/paired_intervals.csv · results/tables/graph_test.json
