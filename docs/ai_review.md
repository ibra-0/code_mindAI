# AI Review Agent

Open a public GitHub pull request in Code MindAI. Use **Run AI review** above the diff to request an explanation, potential regressions and suggested tests. Each finding has a source button. Select it to open the matching version in the viewer, then use the filename to open those lines on GitHub. The Shop demo remains independent.

Try [FastAPI #1179](https://github.com/fastapi/full-stack-fastapi-template/pull/1179). Look at the new self-delete route, its item ownership filter, and both versions of the HTTP status in the permissions check. Check that deleting one user's data leaves the other user's items intact.

## Run locally

With the project dependencies installed, start Ollama with an installed model. Set the model tag to the one available on your machine.

```sh
CODE_MIND_AI_LLM_PROVIDER=ollama \
CODE_MIND_AI_LLM_URL=http://127.0.0.1:11434 \
CODE_MIND_AI_LLM_MODEL=qwen2.5-coder:1.5b \
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

The default extractive mode exposes **Run checks** and runs only the available static rules. The existing API provider also works. When enabled, the configured endpoint receives selected source snippets, filenames and change labels on request. The application never executes the submitted PR, runs its tests or posts its findings back to GitHub.

## API and limits

1. POST `/architecture/impact/github` with `{"url":"https://github.com/fastapi/full-stack-fastapi-template/pull/1179"}`. This pins the merge base, head and optional workspace peers. Save the returned `review_id`.
2. POST `/architecture/impact/review` with `{"review_id":"<id from step 1>"}`. The ID expires when the report or a required snapshot leaves the in-process cache, including after a restart. Reopen the PR on a 404.
3. Each item in `changes`, `risks` and `tests` has `text`, `origin` and `citations`. Resolve citations through the response's `evidence` map. Its entries identify a service, commit, side, path and inclusive line range. Source addresses never come from model output.

Static rules inspect selected FastAPI route changes, callers, dependency additions, HTTP status changes and filtered deletes. They are heuristics. The collector samples up to 12 changed paths for diffs plus route and caller context, 14 spans and 12,000 source characters. It skips expensive comparisons. The file count refers to indexed changes and can differ from GitHub's count. The model focuses on the first selected route or a small group of related before/after hunks, with test samples for test suggestions. It makes up to three requests, using specific static checks for risks or tests where already available.

Results can be partial. An unavailable model or unsupported answer leaves static findings visible. Citation checks verify that the referenced excerpts were supplied, not the truth of an interpretation. Review the linked code before acting. A missing finding does not establish safety.

Run the offline regression suite with `python -m pytest -q tests/test_pr_agent.py tests/test_pr_review_api.py`.
