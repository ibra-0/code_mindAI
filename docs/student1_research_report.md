# Student 1 research report

## 1. Introduction

Code MindAI answers questions about an unfamiliar codebase with source evidence. Onboarding questions often combine natural-language intent with symbols, route composition and control flow dispersed across files. The study measures which retrieval methods surface the required code and how different amounts of evidence affect a local language model’s answers.

## 2. Research paper overview

Cherednichenko et al. describe conversational question answering over a SaaS ERP/CRM codebase. Their workflow extracts source elements, enriches them with Claude-generated summaries and domain entities, indexes OpenAI embeddings in OpenSearch, and can reformulate a question after assessing retrieved relevance. They report ingestion and answer latency, cost, and an illustrative invoicing answer. Their environment and corpus differ from ours. [Original paper, sections 3–6](https://ceur-ws.org/Vol-3983/paper6.pdf)

## 3. Project objective and contribution

Our implementation uses the same retrieve-then-answer principle. It indexes unchanged source with line spans, uses MiniLM and local FAISS, and compares lexical, semantic and rank-fused retrieval under a fixed budget. Our experimental contribution is the pinned annotated benchmark, split-based cutoff selection, ranked retrieval baselines, matched generation conditions, and a source-checked rubric audit of the saved run. The study is descriptive and does not measure onboarding time.

## 4. Code preprocessing and chunking

The pinned FastAPI RealWorld snapshot yields 70 files and 353 chunks. `python_symbols` extracts functions, classes and class members with decorator-inclusive spans. `chunk_file` partitions at symbol boundaries and windows each region at up to 24 lines with five lines of overlap, falling back to windows for other languages or invalid ASTs. Paths and symbol names join the source for indexing. Evidence retains original line contents and inclusive physical line numbers. Boundary splitting and overlap can separate logic or return near-duplicate snippets.

## 5. Embedding model

`all-MiniLM-L6-v2` embeds queries and source into 384-dimensional vectors normalized to unit length. FAISS `IndexFlatIP` ranks by inner product, equivalent to cosine for unit vectors. The model was trained for general sentence similarity. It can bridge wording differences, but source syntax, graph structure, and cross-file semantics are absent from its objective. Long token sequences can be truncated by the encoder. [Pinned MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)

## 6. Retrieval algorithms

- **TF-IDF** weights lexical terms and computes cosine similarity using unit sparse vectors.
- **BM25** combines inverse document frequency, term-frequency saturation, and document-length normalization. Both lexical methods use the same identifier tokenization.
- **Dense** uses MiniLM and exact FAISS cosine-equivalent ranking.
- **Hybrid** combines up to 30 BM25 and dense hits per list with unweighted RRF. Each candidate gets `1/(60+r)` per list in which it appears.

## 7. Experimental methodology

The source is pinned at `029eb7781c60d5f563ee8990a0cbfb79b244538c`. Of 50 questions, 12 are development and 38 held out. The candidate values K=3, 5 and 10 gave mean development dense/hybrid span recall of 75.83%, 85.00% and 90.00%. The fixed five-point rule selected K=5, the smallest K within five percentage points of the best development result. All retrieval conditions use the same 30 answerable held-out items. The eight unanswerable items are included in generation. There was no held-out tuning of the ranker.

Qwen2.5-Coder 1.5B via Ollama answered each held-out question in seven conditions. The control saw the question and repository name. Dense and Hybrid RAG each used K=3, 5 and 10. Generation settings were shared, condition order rotated, and history was empty. Grounded and control instructions differ as needed by their evidence conditions. The saved trial answers were reviewed using pinned source, model-visible context, and published citations. Independent student review is pending. [Benchmark audit](student1_benchmark_audit.md) · [Generation rubric](evaluation.md)

## 8. Evaluation metrics

Hit Rate@K is the fraction of queries with a relevant hit. Recall@K averages the fraction of annotated spans recovered per query. MRR@K averages the reciprocal rank of the first relevant hit, with zero for no hit. A retrieved range is relevant when it overlaps an annotated span in the same file. Measurement uses warm query time, including query encoding where applicable.

The 0–2 generation rubric grades correctness and completeness on all answerable attempts. Malformed returns and abstentions on answerable questions score zero. Groundedness and semantic citation support apply to displayed RAG answers. Citation-ID validity checks whether the model-proposed labels resolve to included context. Abstention is measured with both the system flag and clearly expressed insufficiency in the displayed answer. Mean response time and context size use parsed outputs because failed trials do not retain these fields.

## 9. Actual experimental results

| Retrieval, K=5 | Hit Rate@5 | Span Recall@5 | MRR@5 | Mean ms |
| --- | ---: | ---: | ---: | ---: |
| TF-IDF | 73.33% | 54.44% | 0.434 | 0.20 |
| BM25 | 76.67% | 57.78% | 0.461 | 0.35 |
| Dense | 96.67% | 83.89% | 0.850 | 4.19 |
| Hybrid | 93.33% | 78.89% | 0.779 | 4.72 |

The original 480 per-query retrieval combinations reproduced all non-timing values both before and after the Student 1 fixes. Dense Recall@3, @5 and @10 was 81.11%, 83.89% and 90.00%. Hybrid was 73.89%, 78.89% and 85.00%. Latency values in the table come from the original baseline and vary by run. [Retrieval table](../results/tables/retrieval_summary.csv) · [Retrieval figure](../results/figures/retrieval_comparison.png)

| Generation, K=5 for RAG | Correct /2 | Complete /2 | Grounded /2 | Citation support /2 | Malformed /38 | Flagged / clear abstentions of 8 | Mean parsed time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LLM only | 0.77 | 0.63 | — | — | 0 | 1 / 2 | 1.31 s |
| Dense RAG | 1.33 | 1.17 | 1.16 | 1.16 | 5 | 1 / 1 | 2.54 s |
| Hybrid RAG | 1.37 | 1.23 | 1.19 | 1.16 | 5 | 1 / 2 | 2.40 s |

There were 34 parser failures among 266 attempts (12.78%). At K=5, proposed citation IDs resolved in every proposing parsed trial in both RAG conditions, while average citation support remained 1.16/2. Dense K=3→10 increased mean evidence from 1,497 to 5,529 characters and mean time from 2.50 to 3.42 s. Hybrid increased from 1,755 to 5,631 characters and 2.25 to 3.72 s. Correctness at K=3, 5 and 10 was 1.43, 1.33 and 1.13 for Dense, and 1.40, 1.37 and 1.30 for Hybrid. These are retrospective held-out observations. K=5 remains the development-selected primary comparison. [Full AI-assisted results](../results/tables/generation_ai_assisted_summary.csv) · [Top-K figure](../results/figures/generation_top_k.png)

## 10. Error analysis

- On **Q18**, the registration branch is dense rank 1, BM25 rank 20 and hybrid rank 11. Hybrid's top five include registration tests and general credential checks. **Q27**'s persistent-write span goes from dense rank 1 and BM25 rank 29 to hybrid rank 7. Paraphrase matching and lower dependence on exact tokens plausibly help dense search here. This experiment did not isolate tokenizer or model effects.
- On **Q13**, the application constructor is dense rank 8, BM25 rank 1 and hybrid rank 1. On **Q26**, fusion raises the article insertion and tag creation span from dense rank 6 to hybrid rank 2. Across the 30 questions at K=5, Dense has higher span recall on three and Hybrid on two, with 25 ties. Unweighted RRF favors agreement between rankings and can displace a high dense match when lexical relevance is weaker. [Rank trace](../results/tables/retrieval_dense_hybrid_k5.csv)
- **Q19** retrieves the leaf `/feed` decorator but omits the `/articles` mount in the top-five context. All RAG answers give the leaf path. **Q42** retrieves both labeled spans at K=5 in both methods. Dense’s answer still contradicts the slug-replacement behavior, and Hybrid’s response fails to parse. On **Q50**, both RAG conditions give invented retry timers with resolved but irrelevant citations.
- **Schema and abstention.** Qwen2.5-Coder 1.5B can omit cross-file steps, contradict itself, and invent specifics. The 34 rejected trials share a parser error message. The historical run preserved neither raw failed completions nor stop reasons, so truncation, invalid syntax and schema mismatches cannot be individually counted. The 280-token cap and context complexity are possible contributors. Valid IDs only prove availability in context. **Q43** in Dense K=10 explicitly declines in prose while its system flag remains false. [Per-trial evidence and scores](../results/tables/generation_ai_assisted_review.csv)

## 11. Limitations

The study uses one small repository, one local language model and one AI-assisted adjudicator. There are eight unanswerable held-out questions, so one case changes the abstention rate by 12.5 points. The held-out questions share repository concepts with development, and pretraining exposure is unknown. Line overlap and annotator coverage approximate retrieval relevance. A valid ID need not support the accompanying claim. Reported generation latency excludes parser failures. Model size may contribute to mistakes, but this experiment did not compare model sizes. The small difference between Dense and Hybrid RAG correctness does not establish a general ranking.

## 12. Conclusion

The locked MiniLM dense baseline had the highest evidence recall at all tested K. At development-selected K=5, both RAG conditions improved AI-reviewed correctness over the no-retrieval control, while abstention and structured output remained unreliable. Higher K supplied more evidence at higher latency without improving answer correctness in this run. Independent review, multi-repository evaluation and evidence-aware generation are the next research steps.

## 13. References

1. Cherednichenko, O., Sytnikov, D., Romankiv, N., Sharonova, N., and Sytnikova, P. (2025). *AI Agent for conversational Q&A over SaaS codebase using large language models*. CEUR Workshop Proceedings, Vol. 3983. [Paper](https://ceur-ws.org/Vol-3983/paper6.pdf)
2. Sentence Transformers. *all-MiniLM-L6-v2*. Model card at the pinned revision. [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)
3. Sidnev, N., and contributors. *FastAPI RealWorld example app*, MIT, pinned commit. [Source](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c)
