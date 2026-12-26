from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest

from src.ingestion.github_pr import parse_pull_url, read_pull_request

URL = "https://github.com/owner/repo/pull/42"
PULLS = "/repos/owner/repo/pulls/42"
BASE = "a" * 40
HEAD = "b" * 40
MERGE_BASE = "c" * 40
COMPARE = f"/repos/owner/repo/compare/{BASE}...{HEAD}"
LOOKUP = {"merge_base_commit": {"sha": MERGE_BASE}}


def mock_github(monkeypatch, responses):
    client = httpx.Client
    calls = []

    def send(request):
        assert request.url.scheme == "https"
        assert "Authorization" not in request.headers
        key = request.url.host, request.url.path
        calls.append(key)
        response = responses[key]
        if isinstance(response, httpx.Response):
            return response
        if isinstance(response, bytes):
            return httpx.Response(200, content=response)
        return httpx.Response(200, json=response)

    transport = httpx.MockTransport(send)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))
    return calls


def pull(**overrides):
    return {
        "title": "Change a route",
        "base": {"sha": BASE},
        "head": {"sha": HEAD},
        "changed_files": 2,
        "additions": 20,
        "deletions": 3,
        **overrides,
    }


def archive(route):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as zipped:
        zipped.writestr("repo-sha/main.go", f'package main\nconst Route = "{route}"\n')
    return buffer.getvalue()


@pytest.mark.parametrize("suffix", ["", "/", "?tab=files", "/files/#diff-123", "/files?x=1#diff-123"])
def test_parse_pull_url(suffix):
    assert parse_pull_url(URL + suffix) == ("owner/repo", 42)


@pytest.mark.parametrize("url", [
    "http://github.com/owner/repo/pull/42",
    "https://github.com.example/owner/repo/pull/42",
    "https://github.com@evil.example/owner/repo/pull/42",
    "https://evil.example@github.com/owner/repo/pull/42",
    "https://github.com:443/owner/repo/pull/42",
    "https://git\nhub.com/owner/repo/pull/42",
    "https://github.com/owner/../pull/42",
    "https://github.com/owner/repo/issues/42",
    "https://github.com/owner/repo/pull/0",
    "https://github.com/owner/repo/pull/42/files/extra",
])
def test_parse_rejects_non_pull_urls(url):
    with pytest.raises(ValueError, match="Use a public GitHub pull request URL"):
        parse_pull_url(url)


def test_reads_pinned_archives_for_a_merged_pr_with_a_deleted_fork(monkeypatch):
    responses = {
        ("api.github.com", PULLS): pull(state="closed", merged=True, head={"sha": HEAD, "repo": None}),
        ("api.github.com", COMPARE): LOOKUP,
        ("codeload.github.com", f"/owner/repo/zip/{MERGE_BASE}"): archive("/old"),
        ("codeload.github.com", f"/owner/repo/zip/{HEAD}"): archive("/new"),
    }
    calls = mock_github(monkeypatch, responses)
    metadata, before, after = read_pull_request(URL + "/files?x=1#diff-123")
    assert calls == list(responses)
    assert metadata == {
        "slug": "owner/repo", "number": 42, "url": URL, "title": "Change a route",
        "base_sha": BASE, "merge_base": MERGE_BASE, "head_sha": HEAD,
        "changed_files": 2, "additions": 20, "deletions": 3,
    }
    assert before.commit == MERGE_BASE
    assert before.files[0].path == "main.go"
    assert 'Route = "/old"' in before.files[0].text
    assert after.commit == HEAD
    assert 'Route = "/new"' in after.files[0].text


def test_falls_back_to_public_fork_for_a_pinned_head(monkeypatch):
    responses = {
        ("api.github.com", PULLS): pull(head={"sha": HEAD, "repo": {"full_name": "contributor/fork", "private": False}}),
        ("api.github.com", COMPARE): httpx.Response(404),
        ("api.github.com", f"/repos/owner/repo/compare/owner:{BASE}...contributor:{HEAD}"): LOOKUP,
        ("codeload.github.com", f"/owner/repo/zip/{MERGE_BASE}"): archive("/old"),
        ("codeload.github.com", f"/owner/repo/zip/{HEAD}"): httpx.Response(404),
        ("codeload.github.com", f"/contributor/fork/zip/{HEAD}"): archive("/new"),
    }
    calls = mock_github(monkeypatch, responses)
    _, before, after = read_pull_request(URL)
    assert calls == list(responses)
    assert before.source == "https://github.com/owner/repo"
    assert after.source == "https://github.com/contributor/fork"
    assert after.commit == HEAD


@pytest.mark.parametrize("status, headers", [(429, {}), (403, {"x-ratelimit-remaining": "0"})])
def test_rate_limit_returns_actionable_error(monkeypatch, status, headers):
    mock_github(monkeypatch, {("api.github.com", PULLS): httpx.Response(status, headers=headers)})
    with pytest.raises(ValueError, match="rate limit was reached. Wait and try again"):
        read_pull_request(URL)


def test_rejects_a_branch_name_in_place_of_a_full_hash(monkeypatch):
    mock_github(monkeypatch, {("api.github.com", PULLS): pull(head={"sha": "main"})})
    with pytest.raises(ValueError, match="full commit hash for the PR head"):
        read_pull_request(URL)


def test_unavailable_archive_reports_pinned_revision(monkeypatch):
    mock_github(monkeypatch, {
        ("api.github.com", PULLS): pull(),
        ("api.github.com", COMPARE): LOOKUP,
        ("codeload.github.com", f"/owner/repo/zip/{MERGE_BASE}"): httpx.Response(404),
    })
    with pytest.raises(ValueError, match=rf"merge base snapshot \({MERGE_BASE}\).*HTTP 404"):
        read_pull_request(URL)


def test_collapsed_comparison_with_changed_files_is_rejected(monkeypatch):
    mock_github(monkeypatch, {
        ("api.github.com", PULLS): pull(state="closed", merged=True),
        ("api.github.com", COMPARE): {"merge_base_commit": {"sha": HEAD}},
    })
    with pytest.raises(ValueError, match="merge base is the PR head"):
        read_pull_request(URL)
