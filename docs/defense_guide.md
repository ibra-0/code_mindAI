# Defense guide

## Demonstration

Start Ollama, the API and Streamlit. Index the prefilled repository and show the commit and chunk counts. Ask how login works, open a citation, and inspect the contributing source lines. Use a follow-up such as “How long does it stay valid?” Then ask for a production deployment SHA or a traffic statistic. If model weights or network access are unavailable, use the local fixture and sparse extractive mode documented in the README. Use the evaluation tables to show the completed model run separately from the offline demo.

## Concepts to explain

- **Chunking.** Python AST locations keep most functions and methods together. Windows handle long symbols and other languages. Overlap recovers nearby context, although it can also return near-duplicate evidence.
- **TF-IDF and BM25.** Both use tokens from the query and corpus. TF-IDF cosine compares normalized sparse term weights. BM25 saturates within-document term frequency and adjusts for length.
- **Dense retrieval.** MiniLM maps code and questions into 384-dimensional vectors. After normalization, FAISS inner-product search returns the highest cosine similarities.
- **RRF.** Each ranked list contributes `1 / (60 + rank)`. Agreement raises a chunk without combining scores that use different scales.
- **RAG.** The model sees retrieved code and emits evidence IDs. The app resolves IDs back to line ranges from the snapshot.
- **Retrieval vs. answer quality.** A retrieved span can be relevant without covering every expected fact. Correct-looking citations also require a human support check.

## Likely questions

| Question | Suggested answer |
| --- | --- |
| Why use a general-purpose encoder? | MiniLM is a small, reproducible baseline. It can match paraphrases, but its representation may miss syntax, call graphs and long-range dependencies. |
| Why did hybrid trail dense? | RRF rewards agreement. Weak or noisy lexical rankings can displace strong dense hits, and the small sample does not establish how often this happens elsewhere. |
| Why choose K=5 when K=10 has higher recall? | K=5 was within five percentage points of the best mean development recall for dense and hybrid and sends fewer snippets. The held-out runs measure that tradeoff. |
| What prevents made-up citations? | The pipeline resolves only the IDs included in the prompt. It abstains when a grounded answer omits IDs or proposes unknown IDs. Semantic truth is evaluated separately. |
| Why does the control see the repository name? | It receives the same repository identity and question as RAG so the experiment measures the effect of supplying code. Training-data familiarity remains possible. |
| How did you avoid test leakage? | The index contains repository code, as it would in deployment. The labeled development split sets the default K. Ground-truth answers and final labels are never in model prompts. |
| How is public source treated? | The app reads static files and passes selected source as structured evidence. The model has no tool access. Instructions inside source are treated as untrusted. |
| Are the metrics statistically conclusive? | The experiment is descriptive. One codebase and 30 answerable held-out items limit confidence and generalization. |
| What distinguishes the work from the paper? | Code MindAI keeps the retrieve-then-answer design and studies retrieval baselines, a no-retrieval control and K on a separate corpus with pinned line citations. |
