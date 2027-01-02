# Code MindAI local workspace and research

[Back to the project](../README.md) · [Open the public beta](https://codemind-impact.indigolark66.chatgpt.site/)

This guide covers the local Python application and its research history. The browser beta has a separate release cycle. Its buttons, file limits and model options differ.

[Exam checklist](exam_readiness.md) · [IEEE report](../output/pdf/Code_MindAI_IEEE.pdf) · [Defense slides](../output/slides/Code%20MindAI%20Final%20Defense.pptx) · [Sources and AI assistance](resources.md)

Follow a FastAPI request across repositories, see both ends of a call, and find who depends on an endpoint before changing it. Open the **[architecture workspace](http://127.0.0.1:8000/)** after starting FastAPI. The built-in shop works offline. Connect a model for step explanations and graph-assisted Q&A.

![Clickable service map and source navigation in the shop example](workspace-overview.png)

**After the defense** · [Search experiment on 130 answerable questions](quality_experiment.md) · [Languages and file support](languages.md) · [DeepWiki comparison in Russian](deepwiki_ru.md). The submitted PDF and earlier experiments describe the original system.

**Research question** · Does following static dependencies help find the right source lines? The [paired retrieval experiment](evaluation.md#graph-retrieval-experiment) reports gains and failures on the same 30 questions.

**Answerability Classifier** · [Study and demo](answerability.md) · [Comparison chart](../results/answerability/comparison.png) · [Results](../results/answerability/summary.csv). We trained classifiers on 200 questions across five Python repositories. Holding out each repository in turn, logistic regression reached 74.8% balanced accuracy predicting whether the top five dense results overlap every annotated span. A cosine threshold reached 63.1%. A question-only control performed best on the separate repository answerability task, highlighting possible wording bias. The original RealWorld retrieval and generation experiments below keep their original sample sizes.

Code MindAI answers natural-language questions about a public GitHub repository or a local source directory. Its Streamlit chat shows the source spans used in an answer, links GitHub citations to the indexed commit, and lets users inspect the ranked snippets. The project addresses onboarding questions that otherwise require searching documentation, API routes, helpers, and data models by hand.

This AI Fundamentals project adapts the ingestion and conversational retrieval approach described by Cherednichenko et al. It studies four retrieval methods using the same corpus and adds a no-retrieval generation control. [Original 2025 paper](https://ceur-ws.org/Vol-3983/paper6.pdf) · [Paper analysis](research_reference.md)

```mermaid
flowchart LR
    R[Repository snapshot] --> C[Read-only chunking]
    R --> S[Static dependencies]
    S --> W[Interactive map and change impact]
    W --> Q[Walkthrough and GraphRAG]
    C --> Q
    Q --> G
    C --> T[TF-IDF or BM25]
    C --> D[MiniLM and FAISS]
    T --> F[Ranked evidence]
    D --> F
    U[Streamlit chat] <--> A[FastAPI and session state]
    A --> F
    F --> G[LLM with evidence]
    G --> V[Resolve citations]
    V --> A
```

## Quick start

Use Python 3.12, Git, and a platform with a compatible FAISS and PyTorch wheel. The pinned dependencies were installed and tested on Apple Silicon with macOS 15 and Python 3.12. The first dense run downloads the pinned MiniLM weights from Hugging Face. [Verified macOS environment](../results/tables/environment_macos_arm64.txt)

```bash
git clone https://github.com/ibra-0/code_mindAI.git
cd code_mindAI
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Start FastAPI from the project root.

```bash
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

### Read a repository

Open [FastAPI RealWorld](http://127.0.0.1:8000/?repo=nsidnev/fastapi-realworld-example-app) and click **Open**, or paste another public GitHub URL or `owner/repo` into the top bar.

1. Under **Overview**, use the diagram to open a call or a module. **Where to start** suggests files based on their names. The file tree opens a full-height source view. The **Overview** tab returns to your reading position.
2. Choose **CI/CD workflows → Deploy**. Open the push trigger or the image publication step to inspect the exact YAML. This outline reads selected GitHub Actions events, branch and path filters, job names and steps without running a workflow. Complex YAML can fall back to source only. See the full file for conditions, ordering and omitted entries.
3. In **Code guide**, switch **Graph** to **Code search** and ask “Which workflow publishes the Docker image and which branch triggers it?” This ranks up to 40 semantic candidates using file, identifier and BM25 matches and returns up to five excerpts. MiniLM is required. A generation provider is optional. Review the links before relying on an answer. If the model declines, **Retry with full short files** can send more surrounding code to the provider for another attempt. A retry can still be wrong.

The interface runs locally. Restart the API after installing updated dependencies. Public hosting would require separate access controls, session isolation, resource limits and a privacy review. Configured external generation providers receive selected source snippets and questions.

### Explore multiple services

1. Visit [the map](http://127.0.0.1:8000/). The four small [shop services](../examples/shop) are source examples parsed on demand. Click the POST arrow from orders to payments to inspect both files. **Route prefixes** opens the lines where the router was registered. Select a service to see its routes and incoming callers.
2. Choose **Repositories** and paste up to eight public GitHub repository URLs, one per line. Treat each repository as one service. If a client calls `http://payments:8000/v1/charges`, set the receiving repository's host to `payments` or `payments:8000`. An explicit port takes priority. Click **Open workspace**.
3. Choose **Modules** to see Python imports, direct calls, typed methods and FastAPI dependencies around a file. Use the file tree and **Modules** to change the center. On narrow screens the folder button opens the tree. The explorer contains files accepted by the ingestion filters. GitHub links refer to the exact scanned commit.

The [analyzer](../src/architecture/analyze.py) reads syntax without running the source. It matches common requests and httpx calls to reachable FastAPI decorators by configured host, HTTP method and path, including nested router prefixes and simple path parameters. A match is a static candidate. Runtime configuration, proxies, indirect clients, conditional branches, duplicate names and test code can cause missing or extra links. Notes show unresolved calls and parsing limitations. A `{?}` prefix marks a partially known route excluded from matching. The module view shows up to eight files at a time. Each tab starts on the example. The server keeps the last 24 map snapshots in memory.

### Review a public GitHub pull request

Paste a URL like `https://github.com/fastapi/full-stack-fastapi-template/pull/1179` into the top bar and choose **Open**, or [open the real example](http://127.0.0.1:8000/#pr/fastapi/full-stack-fastapi-template/1179). The app fetches public metadata, finds the merge base and compares two pinned source archives without executing code. Select a file to switch between **Diff**, **Before** and **After**. Open a route or its registration in **Review notes** to inspect the exact code. A `{?}` prefix means only the suffix is known. These partial routes cannot establish a caller match.

To check other services, open the target repository and its clients together under **Repositories**, set their HTTP hosts, then paste the PR URL. The other snapshots stay pinned while the target changes. A fresh link reloads the PR from GitHub without the previous workspace. This feature uses public access only. The repository size limits and ingestion filters apply to both snapshots. The preview can omit files or truncate large diffs. Follow **Full diff** for GitHub's view. No LLM or embedding model is required.

### Review a simulated Shop PR

Open [PR Impact](http://127.0.0.1:8000/#impact/rename) to compare two versions of the four Shop services. The demo edits a copy in memory. It works offline without an LLM. The public repository field still opens the regular explorer.

1. Switch between **Before** and **After**. Renaming the accounts route leaves a request from payments without a matching handler. Select **orders** in Review notes to see the upstream call. Select a diff line to inspect the corresponding version.
2. Choose **Keep both routes** to restore compatibility or **Change API prefix** to see two affected clients. **Unknown host** shows where the analysis cannot resolve a request. **Shift line numbers** and **No changes** are controls.
3. Return to **Services** for the original map. The comparison covers statically matched HTTP methods and paths. It does not verify payloads or execute requests. The suggested checks are written for these examples.

### A first change in the shop

1. In **Code guide**, choose `orders / POST /v1/orders`. Start **AI Walkthrough** and select step 2. Inspect the `user_id` and `amount` sent to payments. Open a source reference to see the exact lines. Select a step again to restore its arrow.
2. Choose **Start over**. Select `accounts / GET /v1/users/{user_id}` and **Change impact**. Payments calls this endpoint directly. Orders calls payments. Inventory uses a different accounts endpoint, so this specific change has a different review list from editing the whole accounts file.
3. Ask **How does place_order use payments?** under **Ask the graph**. Compare the related links with the cited code. Queries work best with a route, identifier or terms that appear in the repository. Each question starts fresh.

With the default provider the guide displays **Code walkthrough** and retrieved evidence without synthesis. For AI explanations [configure a provider](#generation-and-local-paths) and restart FastAPI. Opening a walkthrough step or selecting **Explain** sends just the relevant excerpts to that provider. See [how the graph works](architecture.md#architecture-workspace).

### Repository chat

For the single-repository chat, open another terminal with the environment activated and run

```bash
python -m streamlit run app/streamlit_app.py
```

Open the default [Streamlit address](http://127.0.0.1:8501) or [interactive API docs](http://127.0.0.1:8000/docs). Index the prefilled FastAPI RealWorld repository. Try “How does login verify a submitted email and password?” or “Where does the PostgreSQL connection pool live?” Expand the retrieved source and follow a citation to the pinned commit.

With a dense index, **Evidence check** in Streamlit shows two estimates and still requests an answer. **Require evidence** skips generation if either estimate is negative or unavailable. Both modes use standalone questions and the top five MiniLM matches. Choose **Standard chat** for follow-up context and other retrieval methods. In the architecture workspace, select **Check evidence** or **Require evidence** next to the question box and choose one service. **Graph** keeps the original multi-service search.

For independent grading, download the [offline review form](../output/review/Code_MindAI_Review.html) with **Download raw file** and open it in a browser. All 163 displayed replies and their source excerpts are embedded. Save judgments and export JSON before closing the file. Each reviewer should use a separate browser profile or device.

The [paired RAG experiment](paired_rag.md) compares the outcomes on 200 queries. Open [blind review](http://127.0.0.1:8000/review) on the default API server to inspect the actual snippets, record independent ratings and export JSON. The browser keeps those ratings locally. The [experiment results](../results/paired_rag/summary.csv) reflect AI-assisted review.

### Generation and local paths

The default `extractive` provider displays the top source excerpt without an LLM. For generated answers, start Ollama locally, run `ollama pull qwen2.5-coder:1.5b`, and set these values in `.env`.

```dotenv
CODE_MIND_AI_LLM_PROVIDER=ollama
CODE_MIND_AI_LLM_URL=http://127.0.0.1:11434
CODE_MIND_AI_LLM_MODEL=qwen2.5-coder:1.5b
```

An OpenAI-compatible endpoint can use `CODE_MIND_AI_LLM_PROVIDER=api`, a base URL ending in `/v1`, and `CODE_MIND_AI_LLM_MODEL` plus `CODE_MIND_AI_LLM_API_KEY` where required. The adapter expects Chat Completions with JSON object mode and the generation options shown in the configuration. Code excerpts and questions are sent to the configured provider.

Set `CODE_MIND_AI_LOCAL_ROOT` to an allowed parent directory to enable local indexing through the API. Set `CODE_MIND_AI_DENSE=0` for sparse-only, offline operation with a local directory. For example, start the app with `CODE_MIND_AI_LOCAL_ROOT=./tests/fixtures CODE_MIND_AI_DENSE=0` and ingest `{"source":"demo"}` in the API docs. Local Git roots index committed blobs. A plain directory has no commit hash. Repository state and chat sessions are stored in memory and reset when the API restarts.

Use [configs/default.toml](../configs/default.toml) for chunk size, overlap, embedding batch size, RRF, and generation settings. Environment overrides include `CODE_MIND_AI_CONFIG`, `CODE_MIND_AI_DEVICE` (`cpu`, `cuda`, `mps`), `CODE_MIND_AI_EMBEDDING_MODEL`, `CODE_MIND_AI_EMBEDDING_REVISION`, and `CODE_MIND_AI_CACHE`. FAISS runs on CPU even when embeddings use a GPU.

Existing `CODELENS_*` settings remain available. The corresponding `CODE_MIND_AI_*` setting takes precedence when both are set.

### API sequence

| Request | Purpose |
| --- | --- |
| `POST /architecture/scan` | Read a public source URL and optional commit in `revision`, or a built-in source such as `example:orders` |
| `POST /architecture/map` | Resolve one to eight `services` with snapshot `id` and `host` |
| `GET /architecture/impact/shop/{scenario}` | Compare Shop sources for `rename`, `alias`, `prefix`, `unknown`, `shift` or `baseline` |
| `POST /architecture/impact/github` | Submit a public PR `url` and optional scanned `services` with hosts, including the PR repository |
| `GET /architecture/impact/diff` | Preview one indexed `path` using the returned `before` and `after` snapshot IDs |
| `POST /architecture/trail` | Follow a route or file `anchor` with the same `services`. Set `impact` to true for incoming links |
| `POST /architecture/explain` | Explain a map `edge` ID or a file `anchor` in the workspace |
| `POST /architecture/ask` | Retrieve code and links for a `question` about these `services` |
| `GET /architecture/{key}/file?path=...` | Inspect an accepted source file from the snapshot |
| `GET /health` | Check service and configured provider |
| `POST /repositories` | Submit `source` and optionally a full commit SHA as `revision` |
| `GET /repositories/{id}/status` | Poll until the job reaches `ready` or `failed` |
| `GET /repositories/{id}` | Read commit, counts, and available methods |
| `POST /repositories/{id}/search` | Submit `question`, `method`, and `top_k` for ranked chunks |
| `POST /repositories/{id}/ask` | Use the search fields and reuse the returned `session_id` for follow-ups |

## Experiments

The [benchmark](../evaluation/benchmark.json) contains 50 source-checked questions on the MIT-licensed FastAPI RealWorld example at [commit 029eb77](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c). The 12-question development split contains 10 answerable questions. The 38-question held-out split contains 30 answerable and 8 unanswerable questions. All methods see the same 70 indexed files and 353 chunks.

- **Retrieval.** Compare Hit Rate, evidence-span Recall and MRR at K=3, 5, and 10. A hit overlaps a labeled span in the same file. Query latency includes encoding for dense and hybrid. Development mean dense and hybrid recall selected K=5, the smallest K within five points of the best.
- **Generation.** Compare LLM only, dense RAG, and hybrid RAG at the selected K with the same model and generation parameters. Capture runtime, citation-ID validity and abstention automatically. Use the rubric for correctness, grounding, and citation support.
- **Top-K sensitivity.** Compare recall, answer quality, context length, and response time as K changes. Reviewers can score the same held-out questions across the six RAG configurations.

```bash
python -m evaluation.evaluate_retrieval --output .cache/reproduction
CODE_MIND_AI_LLM_PROVIDER=ollama CODE_MIND_AI_LLM_MODEL=qwen2.5-coder:1.5b \
  python -m evaluation.evaluate_generation --output .cache/reproduction
python -m pytest -q
```

The scripts accept `--source /path/to/checkout` for a local copy of the pinned commit and `--output /path/to/results` for an independent run. Run retrieval first in the same output directory. Use a fresh output directory if changing generation settings. See the [evaluation protocol](evaluation.md).

The default tests include an offline API and Streamlit smoke test. After caching the MiniLM weights, run `HF_HUB_OFFLINE=1 CODE_MIND_AI_TEST_REAL_MODEL=1 python -m pytest -q` to include the real encoder regression test.

### Held-out retrieval at K=5

| Method | Hit Rate | Span Recall | MRR | Mean query time |
| --- | ---: | ---: | ---: | ---: |
| TF-IDF | 73.33% | 54.44% | 0.434 | 0.20 ms |
| BM25 | 76.67% | 57.78% | 0.461 | 0.35 ms |
| Dense | 96.67% | 83.89% | 0.850 | 4.19 ms |
| Hybrid | 93.33% | 78.89% | 0.779 | 4.72 ms |

Dense led every measured cutoff on span recall. Its recall rose from 81.11% at K=3 to 90.00% at K=10. Hybrid rose from 73.89% to 85.00%. Fusion can move helpful dense hits down when the lexical ranking places other chunks first. [Full retrieval table](../results/tables/retrieval_summary.csv) · [Comparison chart](../results/figures/retrieval_comparison.png)

### Held-out generation at the selected K=5

Qwen2.5-Coder 1.5B ran through Ollama 0.40.18 for 266 trials across 38 held-out questions and seven conditions. Thirty-four trials returned malformed model JSON. The table reports response time and evidence length among parsed responses and abstention among all eight unanswerable attempts per condition.

| Condition | Parsed | System abstentions | Mean response | Mean evidence |
| --- | ---: | ---: | ---: | ---: |
| LLM only | 38/38 | 1/8 | 1.31 s | 0 chars |
| Dense RAG | 33/38 | 1/8 | 2.54 s | 2,583 chars |
| Hybrid RAG | 33/38 | 1/8 | 2.40 s | 2,868 chars |

Every proposed evidence ID resolved at K=5 on parsed RAG responses. The model still generated unsupported claims, including a retry interval for an unimplemented payment webhook. At K=10, mean evidence exceeded 5,500 characters for both RAG methods and mean response time rose to 3.42 s for dense and 3.72 s for hybrid. Neither marked any of the eight unanswerable questions as abstentions at K=10.

A full source-checked AI-assisted assessment covered all 266 archived attempts. At K=5, mean correctness was **0.77/2 for LLM only, 1.33/2 for Dense RAG, and 1.37/2 for Hybrid RAG** across 30 answerable attempts per condition. Failed parses and refusals on answerable questions score zero. Independent student grading remains pending. [AI-assisted result table](../results/tables/generation_ai_assisted_summary.csv) · [Generation comparison](../results/figures/generation_conditions.png) · [Top-K chart](../results/figures/generation_top_k.png) · [Independent review workbook](../results/tables/student1_independent_review.xlsx)

The Student 1 audit validated all 50 benchmark items and reproduced all 480 non-timing retrieval observations. It clarified the Q42 expected answer about slug updates, preserving its original split and source ranges. The original retrieval, generation and pilot CSVs remain available alongside the new assessment. [Student 1 report](student1_research_report.md) · [Audit and correction log](student1_benchmark_audit.md) · [Completion checklist](student1_completion_checklist.md)

## Limitations and future work

MiniLM is an English text encoder. Its context limit can truncate long code chunks, and embeddings alone do not represent syntax, types, execution, or call graphs. Lexical tokenization preserves full identifiers and splits common casing conventions, though exact names can still be obscured by noisy matches. Evidence-ID validation establishes that a cited snippet was available. A reviewer still needs to check whether it supports the answer.

The application [indexes additional languages and configuration files](languages.md). Only Python and FastAPI support the static call map. GitHub archives are bounded and inspected in memory without running code or unpacking files to disk. The filename and content filters are heuristic. Indexing does not traverse submodules or follow repository symlinks. The local demo uses one API process and places limits on repository slots and sessions. The early retrieval experiment covers one project. The classifier and reranking studies cover five Python projects.

Future work includes a code-trained encoder, symbol-aware multi-hop retrieval, a second repository, and independently scored answers from both students.

## Project map and team

| Path | Contents |
| --- | --- |
| `src/ingestion`, `src/embeddings`, `src/retrieval` | Static source processing and four retrieval methods |
| `src/generation`, `src/api`, `app` | Evidence-grounded generation, backend, and Streamlit client |
| `evaluation`, `notebooks`, `results` | Benchmark, experiment scripts, walkthroughs, tables, and figures |
| `tests`, `docs` | Offline checks, technical report, presentation outline, and defense guide |

Student 1 owns preprocessing, embeddings, retrieval, benchmark verification, and experimental interpretation. Student 2 owns ingestion, prompt and provider integration, API and UI, and end-to-end testing. See [team responsibilities](team_responsibilities.md), [technical report](technical_report.md), [presentation outline](presentation_outline.md), and [defense guide](defense_guide.md).
