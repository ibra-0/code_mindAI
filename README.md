# Code MindAI

**Who still calls the endpoint you’re about to delete?** Paste a public GitHub pull request, add the Python clients you want to check, and follow a FastAPI change to the exact lines worth reviewing.

[**Try the public beta**](https://codemind-impact.indigolark66.chatgpt.site/) · [Watch the 90-second demo](https://raw.githubusercontent.com/ibra-0/code_mindAI/main/docs/demo/Code-MindAI.mp4) · [English captions](docs/demo/Code-MindAI.en.srt) · [Run locally](#run-locally)

[![Open WebUI PR 24790 proposed removing a search endpoint. Three supplied client files use the same HTTP method and path.](docs/demo/possible-callers.jpg)](https://codemind-impact.indigolark66.chatgpt.site/)

## Try a review in under a minute

1. Open the [beta](https://codemind-impact.indigolark66.chatgpt.site/) and select **Use this PR**. It fills in [Open WebUI #24790](https://github.com/open-webui/open-webui/pull/24790) and three pinned client files. The guided demo also works without downloading a model.
2. Choose **Analyze** for a fresh check against GitHub. Open [the original handler](https://github.com/open-webui/open-webui/blob/359590ca9d06ee89f616b8a3caebdade93f6228b/backend/open_webui/routers/retrieval.py#L2426) and compare it with [server.py](https://github.com/tekmora/knowledge/blob/69c83d32624cda860490213659b4a62f3d3d85a0/apps/ai/kb-mcp/files/server.py#L109-L113), [wake_listener.py](https://github.com/Bikuraut1/friday-local-ai-assistant/blob/fd368148c44b989501bec1cec3c2c8ad4e059b0d/voice/wake_listener.py#L605-L610) and [search_knowledge_base_tool.py](https://github.com/blue126/mentor-agent/blob/41ef741dcee65c2c0f95f027954478ffd40fd37c/mentor-agent-service/app/tools/search_knowledge_base_tool.py#L67).
3. Check the configured host. The three files use the same method and path, but the base URL can change at runtime. The PR closed without merging. No production failure was observed or implied.

**What would you test?** Replay one valid search against the base and proposed revisions in a test environment. Compare the response status and body. If the client gets a 404, can the user tell that search failed, or does it look like an empty result?

## Bring your own code

| Start with | What to do |
| --- | --- |
| A public GitHub PR | Paste the PR URL. For a cross-repository check, add up to four public Python file links under **Add client files to PR**. Use **Review & diff** to inspect the change. |
| A public GitHub repository | Paste its URL or `owner/repo`. Explore the dependency map, ask a question and check the cited lines. |
| A sample application | Choose **Shop demo** and follow an order across four small services. |

The strongest coverage is Python and FastAPI. The analyzer checks the files it can read, including any client links you supply. It cannot discover every consumer on GitHub. Generated clients, dynamic routes, proxies and incomplete snapshots can hide calls. Check the evidence before merging.

**Public beta.** You can use it as a guest. The browser fetches public files from GitHub and parses them without running the repository. Optional models download on demand. Signing in saves your last 20 links and timestamps. Usage analytics are opt-in. Use the in-app feedback buttons to send a category without attaching your code or repository URL.

## Help test a real change

Try a PR you already reviewed. Did the report find the caller you expected? **Rate this report** takes one click to open. For a reproducible miss or false alarm, [share a public example](https://github.com/ibra-0/code_mindAI/issues/new?template=impact-report.yml). Leave out credentials, private URLs and production data.

## Run locally

This repository contains the local Python workspace and evaluation code. The hosted browser beta is released separately. For the local app, use Python 3.12 and Git.

```bash
git clone https://github.com/ibra-0/code_mindAI.git
cd code_mindAI
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

Open [the local workspace](http://127.0.0.1:8000/). The built-in Shop example runs offline after installation. See the [setup and model guide](docs/local-guide.md#quick-start) for platform requirements, repository chat and optional model providers.

## How it works

- [Static analysis](src/architecture/analyze.py) follows supported FastAPI router registrations and HTTP calls.
- [PR review](docs/ai_review.md) connects the diff to source evidence and suggested checks.
- [Evaluation cases](evaluation/pr30/README.md) document the scenarios used to test change impact.

Code MindAI started as a two-person AI Fundamentals project. The [local guide and experiments](docs/local-guide.md) preserve the original research, including the retrieval benchmarks, model limitations, [team responsibilities](docs/team_responsibilities.md) and [project report](output/pdf/Code_MindAI_IEEE.pdf).
