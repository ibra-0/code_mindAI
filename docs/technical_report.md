# Code MindAI technical report

This earlier summary covers the original experiments. The [IEEE draft](../output/pdf/Code_MindAI_IEEE.pdf) also includes the dependency graph, the chunking comparison, uncertainty and references.

## Abstract

Code MindAI is a repository question-answering assistant for developer onboarding. It compares TF-IDF, BM25, MiniLM with FAISS, and reciprocal rank fusion. A pinned benchmark evaluates ranked retrieval, and a matched local-language-model experiment studies dense and hybrid evidence against a no-retrieval control.

## Methods

The system indexes unchanged Python, JavaScript, TypeScript, and Markdown source with one-based line ranges. It uses Python AST boundaries and overlapping windows. Sparse retrievers tokenize paths, symbols, and source. The dense retriever indexes normalized MiniLM vectors using FAISS inner product. The hybrid method merges BM25 and dense ranks. FastAPI exposes status, search and chat routes. The generator accepts a bounded evidence payload and the application resolves its evidence IDs to source citations.

The benchmark uses the MIT-licensed FastAPI RealWorld repository at commit `029eb7781c60d5f563ee8990a0cbfb79b244538c`. It comprises 50 questions, with 12 for development and 38 held out. Retrieval is evaluated on 30 answerable held-out questions. The eight other held-out questions measure abstention. A same-file line overlap defines relevance. K=5 was selected using development evidence-span recall. [Evaluation protocol](evaluation.md)

## Results

Dense was highest on evidence-span recall at all three cutoffs. At K=5, dense reached 83.89%, hybrid 78.89%, BM25 57.78%, and TF-IDF 54.44%. Dense also reached MRR 0.850. Increasing K to 10 recovered more evidence while lexical retrieval was faster on this host. [Retrieval summary](../results/tables/retrieval_summary.csv)

Qwen2.5-Coder 1.5B via Ollama 0.40.18 was evaluated in 266 trials. Thirty-four RAG trials returned malformed JSON. At K=5, parsed outputs averaged 1.31 s for LLM only, 2.54 s for dense RAG and 2.40 s for hybrid RAG. Each condition flagged one of eight unanswerable attempts as an abstention. At K=10 both RAG conditions flagged none. Average evidence length in parsed outputs approximately doubled from K=5 to K=10 and mean response time rose by 0.88 s for dense and 1.33 s for hybrid.

A full source-checked AI-assisted review of the archived run evaluated correctness, completeness, groundedness, citation support and abstention. At K=5, mean correctness out of 2 was 0.77 for LLM only, 1.33 for Dense RAG and 1.37 for Hybrid RAG, with zero for failed and abstaining answerable attempts. Both RAG methods averaged 1.16/2 for citation support on displayed answers. The original small pilot is retained as a historical exploratory result. Independent student grading remains pending. [Student 1 research report](student1_research_report.md) · [Full generation results](../results/tables/generation_ai_assisted_summary.csv)

## Interpretation

Dense ranking appears useful for this question set, and fusion is sensitive to the quality of its lexical component. Line overlap approximates retrieval relevance. Short snippets may omit a necessary condition or inter-file behavior. The comparison uses one repository, one embedding model and one local generation model. The benchmark may reflect the wording choices of its authors. Neither latency nor accuracy establishes an onboarding outcome. A follow-up could add a second repository, stronger code embeddings, and independent student annotation of answer quality.

The project is inspired by the 2025 Codebase Q&A paper and studies a distinct corpus and runtime. [Reference analysis](research_reference.md)
