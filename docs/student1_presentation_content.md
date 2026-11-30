# Five slides for Student 1

## Slide 1. Repository Q&A with verifiable evidence

**On slide**

- Onboarding questions often need code from several files.
- Cherednichenko et al. (2025) combine source retrieval with conversational generation.
- Code MindAI studies how retrieval method and evidence budget affect answer quality.

**Suggested visual** — Repository snapshot → ranked code excerpts → generated answer with citations.

**Speaker notes** — “The paper enriches source with model-generated summaries and uses OpenSearch. We index unchanged source with exact line ranges. Our contribution is the controlled comparison on a pinned, annotated benchmark.”

## Slide 2. From source to vectors

**On slide**

- 70 files and 353 chunks from a pinned FastAPI repository.
- Python AST boundaries, up to 24 lines per window and five lines of overlap.
- MiniLM produces 384-dimensional unit vectors. FAISS performs exact cosine-equivalent search.

**Suggested visual** — Show one decorated route, highlight its chunk boundary, then draw query and chunk vectors.

**Speaker notes** — “We add the path and symbol name for search while preserving source text and line numbers for citations. Unit normalization turns cosine search into inner-product search. MiniLM is a general text encoder and can miss code-specific relationships.”

## Slide 3. Four retrieval methods on the same corpus

**On slide**

- TF-IDF uses sparse term weights and cosine similarity.
- BM25 adjusts for term frequency and chunk length.
- Dense matches semantic embeddings.
- Hybrid merges BM25 and Dense ranks using `1/(60 + rank)`.

**Suggested visual** — Q18 rank movement from Dense 1 and BM25 20 to Hybrid 11. Use Q13 as a counterexample in the notes.

**Speaker notes** — “Fusion favors agreement. That can promote useful chunks that both methods rank highly. For Q18, it promoted registration-related tests and helpers while the exact registration branch fell outside K=5.”

## Slide 4. Experimental protocol and metrics

**On slide**

- 50 questions, with 12 development and 38 held out.
- Retrieval uses 30 answerable held-out questions and tests K=3, 5 and 10.
- Development selected K=5. Generation compares LLM Only, Dense RAG and Hybrid RAG.
- Hit Rate, span Recall, MRR, latency, and an answer rubric covering correctness and evidence.

**Suggested visual** — A split diagram showing 12 development and 38 held-out questions. Mark eight held-out questions as unanswerable.

**Speaker notes** — “One matching span is enough for a hit. Recall counts all unique labeled spans, and MRR rewards early hits. The matched generation run has seven conditions and 266 attempts. A source-checked AI rubric includes failures in answerable correctness. Student judgments remain pending.”

## Slide 5. Results and limits

**On slide**

- Recall@5 was 54.44% TF-IDF, 57.78% BM25, 83.89% Dense and 78.89% Hybrid.
- Correctness at K=5 was 0.77, 1.33 and 1.37 out of 2 for LLM Only, Dense RAG and Hybrid RAG.
- 34 of 266 attempts failed response parsing. Both RAG methods flagged one of eight unanswerable questions at K=5.
- K=10 supplied more evidence and increased latency, with no correctness gain in this run.

**Suggested figures** — [Retrieval comparison](../results/figures/retrieval_comparison.png) and [generation comparison](../results/figures/generation_conditions.png). Keep the [reliability plot](../results/figures/generation_failure_abstention.png) as a backup.

**Speaker notes** — “Dense had the highest recall on this corpus. Both RAG variants outscored the control in the AI-assisted review. The difference between the two RAG methods is small. Q42 shows that an answer can still contradict the source even when retrieval covers both expected spans.”
