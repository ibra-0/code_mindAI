# Research reference

Cherednichenko, O., Sytnikov, D., Romankiv, N., Sharonova, N., and Sytnikova, P. (2025). *AI Agent for conversational Q&A over SaaS codebase using large language models*. [CEUR Workshop Proceedings, Vol. 3983](https://ceur-ws.org/Vol-3983/paper6.pdf).

Sections 3–4 describe Python and FastAPI orchestrating file extraction, LLM summaries and domain entity extraction, embedding search in OpenSearch, and conversation storage. The query workflow uses conversational context for rewriting, retrieves fragments, checks their relevance, and generates a contextual answer. The example application is an ERP/CRM codebase.

Section 5 reports about 930 seconds per 100 files for ingestion, a mean answer time of 28 seconds, usage costs, and an illustrative invoicing answer. The reported evaluation does not provide a ranked baseline comparison or a per-question correctness and citation rubric. Its onboarding benefit is a motivation for this project. Measuring onboarding time would require a user study.

Code MindAI retains the ingestion and conversational retrieval architecture. It uses AST boundaries, unchanged source lines, local MiniLM embeddings, FAISS CPU, lexical baselines, and a compact RRF hybrid. The evaluation adds a pinned held-out question split, multi-span retrieval metrics, a no-retrieval generation control, and an explicit human rubric. Repository, infrastructure and models differ, so the paper's latency and cost are contextual figures.
