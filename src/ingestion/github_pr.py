"""Resolve public GitHub pull requests to pinned source snapshots."""

import re
from urllib.parse import urlsplit

import httpx

from src.ingestion.repository_loader import SHA, load_repository
from src.models import Snapshot

OWNER = r"[A-Za-z0-9-]{1,39}"
REPOSITORY = r"[A-Za-z0-9_.-]{1,100}"
SLUG = re.compile(rf"({OWNER})/({REPOSITORY})")
PULL_PATH = re.compile(rf"/({OWNER})/({REPOSITORY})/pull/([1-9][0-9]{{0,9}})(?:/files)?/?")
PULL_URL_ERROR = "Use a public GitHub pull request URL like https://github.com/owner/repository/pull/123."


def parse_pull_url(url: str) -> tuple[str, int]:
    url = url.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError(PULL_URL_ERROR)
    try:
        parsed = urlsplit(url)
    except ValueError as error:
        raise ValueError(PULL_URL_ERROR) from error
    match = PULL_PATH.fullmatch(parsed.path)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or not match:
        raise ValueError(PULL_URL_ERROR)
    owner, repo, number = match.groups()
    if repo in {".", ".."}:
        raise ValueError(PULL_URL_ERROR)
    return f"{owner}/{repo}", int(number)


def _status_error(response: httpx.Response, resource: str) -> ValueError:
    status = response.status_code
    if status == 429 or (status == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0"
        or "retry-after" in response.headers
        or "rate limit" in response.text.lower()
    )):
        return ValueError("GitHub's public API rate limit was reached. Wait and try again.")
    if status in {401, 403, 404}:
        return ValueError(f"GitHub could not access {resource} (HTTP {status}). Check that the PR and its commits are public and available.")
    if response.is_redirect:
        return ValueError("GitHub redirected the request. Open the pull request on GitHub and paste its current URL.")
    return ValueError(f"GitHub could not return {resource} (HTTP {status}). Check the PR on GitHub and try again.")


def _github_json(client: httpx.Client, path: str, resource: str, **kwargs) -> dict:
    try:
        response = client.get(f"https://api.github.com/repos/{path}", **kwargs)
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise _status_error(error.response, resource) from error
    except httpx.RequestError as error:
        raise ValueError(f"Could not contact GitHub for {resource}. Check your connection and retry.") from error
    try:
        data = response.json()
    except ValueError as error:
        raise ValueError(f"GitHub returned invalid data for {resource}. Try again.") from error
    if not isinstance(data, dict):
        raise ValueError(f"GitHub returned invalid data for {resource}. Try again.")
    return data


def _commit(data: object, name: str) -> str:
    sha = data.get("sha") if isinstance(data, dict) else None
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError(f"GitHub did not return a full commit hash for the {name}. Check the PR on GitHub and try again.")
    return sha


def _fork_slug(head: dict, slug: str) -> str | None:
    repo = head.get("repo")
    if not isinstance(repo, dict) or repo.get("private") is not False:
        return None
    name = repo.get("full_name")
    match = SLUG.fullmatch(name) if isinstance(name, str) else None
    if match and match[2] not in {".", ".."} and name.lower() != slug.lower():
        return name
    return None


def _object_unavailable(error: ValueError) -> bool:
    cause = error.__cause__
    return isinstance(cause, httpx.HTTPStatusError) and cause.response.status_code in {404, 422}


def _merge_base(client: httpx.Client, slug: str, base: str, head: str, fork: str | None) -> str:
    path = f"{slug}/compare"
    resource = "the merge base for the pinned PR commits"
    try:
        comparison = _github_json(client, f"{path}/{base}...{head}", resource, params={"per_page": 1})
    except ValueError as error:
        if not fork or not _object_unavailable(error):
            raise
        base_owner = slug.split("/")[0]
        fork_owner = fork.split("/")[0]
        comparison = _github_json(
            client, f"{path}/{base_owner}:{base}...{fork_owner}:{head}", resource, params={"per_page": 1},
        )
    return _commit(comparison.get("merge_base_commit"), "merge base")


def _load_snapshot(slug: str, sha: str, name: str, *, fork: str | None = None) -> Snapshot:
    try:
        try:
            return load_repository(f"https://github.com/{slug}", sha, expanded=True)
        except ValueError as error:
            if not fork or not _object_unavailable(error):
                raise
            return load_repository(f"https://github.com/{fork}", sha, expanded=True)
    except ValueError as error:
        raise ValueError(f"Could not load the PR {name} snapshot ({sha}). {error}") from error


def read_pull_request(url: str) -> tuple[dict, Snapshot, Snapshot]:
    slug, number = parse_pull_url(url)
    with httpx.Client(
        timeout=30,
        follow_redirects=False,
        headers={"User-Agent": "Code-MindAI", "Accept": "application/vnd.github+json"},
    ) as client:
        pull = _github_json(client, f"{slug}/pulls/{number}", "the pull request")
        base_sha = _commit(pull.get("base"), "base branch tip")
        head = pull.get("head")
        head_sha = _commit(head, "PR head")
        stats = {key: pull.get(key) for key in ("changed_files", "additions", "deletions")}
        if any(type(value) is not int or value < 0 for value in stats.values()):
            raise ValueError("GitHub did not return valid PR change counts. Check the PR on GitHub and try again.")
        title = pull.get("title")
        if not isinstance(title, str):
            raise ValueError("GitHub did not return a PR title. Check the PR on GitHub and try again.")
        fork = _fork_slug(head, slug)
        merge_base = _merge_base(client, slug, base_sha, head_sha, fork)
        if merge_base == head_sha and stats["changed_files"] > 0:
            raise ValueError(
                "GitHub reports changed files, but the merge base is the PR head. "
                "Check whether the original PR comparison is still available on GitHub."
            )

    metadata = {
        "slug": slug,
        "number": number,
        "url": f"https://github.com/{slug}/pull/{number}",
        "title": title,
        "base_sha": base_sha,
        "merge_base": merge_base,
        "head_sha": head_sha,
        **stats,
    }
    before = _load_snapshot(slug, merge_base, "merge base")
    after = _load_snapshot(slug, head_sha, "head", fork=fork)
    return metadata, before, after
