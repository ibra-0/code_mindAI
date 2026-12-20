# Source and assistance register

This register accompanies the [IEEE report](../output/pdf/Code_MindAI_IEEE.pdf). Its reference numbers follow the report. Dependency versions are pinned in [requirements.txt](../requirements.txt).

## Research and data

- [1] Sillito, Murphy and De Volder, [Questions Programmers Ask During Software Evolution Tasks](https://www.cs.ubc.ca/~murphy/papers/other/asking-answering-fse06.pdf). Motivation for dependency and change-impact questions.
- [2] Lewis et al., [Retrieval-Augmented Generation](https://arxiv.org/abs/2005.11401). Context for retrieval followed by generation.
- [3] Cherednichenko et al., [AI Agent for conversational Q&A over SaaS codebase](https://ceur-ws.org/Vol-3983/paper6.pdf). Project inspiration and [scope of adaptation](research_reference.md).
- [4] Zhang et al., [RepoCoder](https://aclanthology.org/2023.emnlp-main.151/). Related application of retrieval across code files.
- [5] Robertson and Zaragoza, [BM25 and beyond](https://doi.org/10.1561/1500000019). Lexical scoring.
- [6] Reimers and Gurevych, [Sentence-BERT](https://aclanthology.org/D19-1410/). Independent vector representations.
- [7] Cormack, Clarke and Buettcher, [Reciprocal rank fusion](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf). Rank aggregation.
- [8] Nik Sidnev, [FastAPI RealWorld snapshot](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c). [MIT license](../evaluation/benchmark_source_license.txt) covers the upstream code excerpts. The team benchmark and expected spans were prepared with AI assistance for this project. The [shop examples](../examples/shop) are separate synthetic fixtures.
- [9] [Flask snapshot](https://github.com/pallets/flask/tree/2c1b30d0503cfb064f1cb252e6614a06915a362a) under [BSD-3-Clause](../results/paired_rag/licenses/flask.txt).
- [10] [Requests snapshot](https://github.com/psf/requests/tree/b25c87d7cb8d6a18a37fa12442b5f883f9e41741) under [Apache-2.0](../results/paired_rag/licenses/requests.txt).
- [11] [Click snapshot](https://github.com/pallets/click/tree/fd183b2ced1cb5857784fe7fb22f4982f671f098) under [BSD-3-Clause](../results/paired_rag/licenses/click.txt).
- [12] [Starlette snapshot](https://github.com/encode/starlette/tree/cb8f84f5284dc301ca7a31eb732b9e140769dd48) under [BSD-3-Clause](../results/paired_rag/licenses/starlette.txt).
- [13] Sentence Transformers, [all-MiniLM-L6-v2 at the exact revision](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41). Frozen encoder.
- [14] Douze et al., [The Faiss library](https://arxiv.org/abs/2401.08281). Vector indexing.
- [15] Qwen Team, [Qwen2.5-Coder](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct), served by [Ollama](https://ollama.com/library/qwen2.5-coder:1.5b). [Run manifest](../results/tables/generation_run.json) gives the local model digest and generation settings for the original study. The [paired replay manifest](../results/paired_rag/run.json) records the later run separately.

## Project, AI assistance and reporting

- [16] [Code MindAI](https://github.com/ibra-0/code_mindAI), including [team record](team_responsibilities.md), [archived review](../results/tables/generation_ai_assisted_review.csv) and [evaluation protocol](evaluation.md). The retained CODELENS environment variable names support an earlier project name.
- [17] OpenAI [Codex](https://openai.com/codex/) assisted with the code under `src/` and `app/`, shop examples, evaluation and tests, data annotation, review, statistical analyses, figures and defense materials. See the team record for division of responsibilities. Archived correctness scores use AI-assisted adjudication. They are separate from the student review workbook.
- [18] Anthropic [Claude](https://claude.ai/), feedback supplied by the student. Suggestions informed the paired bootstrap, fixed-window comparison and review plan.
- Report preparation used [IEEEtran](https://ctan.org/pkg/ieeetran) with [Tectonic](https://tectonic-typesetting.github.io/). The screenshot shows the local Code MindAI demo. Tables and figures use the project's archived or explicitly identified exploratory runs. The course brief is Prof. Pakizar Shamoi, KBTU, Final Examination Instructions, Fall 2026.

## Implementation dependencies

[Python](https://www.python.org/) supplies the [AST parser](https://docs.python.org/3/library/ast.html) and the standard library used for the paired bootstrap. The table links to the exact direct package releases.

| Package and version | Use |
|---|---|
| [fastapi 0.135.1](https://pypi.org/project/fastapi/0.135.1/) | API routes |
| [uvicorn 0.41.0](https://pypi.org/project/uvicorn/0.41.0/) | ASGI server |
| [streamlit 1.55.0](https://pypi.org/project/streamlit/1.55.0/) | Repository chat UI |
| [httpx 0.28.1](https://pypi.org/project/httpx/0.28.1/) | GitHub and model HTTP clients |
| [pydantic 2.12.5](https://pypi.org/project/pydantic/2.12.5/) | Input and response validation |
| [python-dotenv 1.2.2](https://pypi.org/project/python-dotenv/1.2.2/) | Configuration |
| [numpy 2.4.3](https://pypi.org/project/numpy/2.4.3/) | Vector operations |
| [pandas 2.3.3](https://pypi.org/project/pandas/2.3.3/) | Evaluation tables |
| [matplotlib 3.10.8](https://pypi.org/project/matplotlib/3.10.8/) | Result charts |
| [scikit-learn 1.8.0](https://pypi.org/project/scikit-learn/1.8.0/) | TF-IDF, logistic regression, random forests and grouped validation |
| [rank-bm25 0.2.2](https://pypi.org/project/rank-bm25/0.2.2/) | BM25 |
| [torch 2.10.0](https://pypi.org/project/torch/2.10.0/) | Model inference |
| [sentence-transformers 5.2.3](https://pypi.org/project/sentence-transformers/5.2.3/) | Sentence embeddings |
| [transformers 4.57.6](https://pypi.org/project/transformers/4.57.6/) | Model loading |
| [faiss-cpu 1.13.2](https://pypi.org/project/faiss-cpu/1.13.2/) | CPU vector search |
| [pytest 9.0.2](https://pypi.org/project/pytest/9.0.2/) | Automated checks |
