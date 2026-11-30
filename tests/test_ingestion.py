from io import BytesIO
import subprocess
from zipfile import ZipFile

import httpx
import pytest

from src.ingestion.chunker import chunk_file
from src.ingestion.repository_loader import Limits, load_repository
from src.models import SourceFile


def test_local_filters_and_limits(tmp_path):
    (tmp_path / "main.py").write_text("def answer():\n    return 42\n")
    (tmp_path / "zero.py").write_bytes(b"abc\x00data")
    (tmp_path / ".env.md").write_text("configuration\n")
    (tmp_path / "fake_credentials.py").write_text("placeholder\n")
    (tmp_path / "binary.md").write_bytes(b"\xff\xfe")
    (tmp_path / "large.ts").write_text("x" * 80)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/example.js").write_text("let a = 1;")
    (tmp_path / "linked.py").symlink_to(tmp_path / "main.py")
    snapshot = load_repository(str(tmp_path), limits=Limits(max_file=60))
    assert snapshot.commit is None
    assert [file.path for file in snapshot.files] == ["main.py"]
    with pytest.raises(ValueError, match="entry or uncompressed"):
        load_repository(str(tmp_path), limits=Limits(max_repository=2))


def test_git_uses_pinned_tracked_blobs(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], stderr=subprocess.DEVNULL)

    git("init", "--quiet")
    file = tmp_path / "demo.py"
    file.write_text("answer = 1\n")
    git("add", "demo.py")
    git("-c", "user.email=fixture@example.invalid", "-c", "user.name=Fixture", "commit", "-qm", "fixture")
    commit = git("rev-parse", "HEAD").decode().strip()
    file.write_text("answer = 2\n")
    snapshot = load_repository(str(tmp_path), commit)
    assert snapshot.commit == commit
    assert snapshot.files[0].text == "answer = 1\n"
    assert file.read_text() == "answer = 2\n"


@pytest.mark.parametrize("source", [
    "http://github.com/org/repo", "https://github.com.evil.invalid/org/repo",
    "https://github.com/org/repo/blob/main/a.py", "https://github.com/org/repo?download=1",
])
def test_non_repository_url_is_rejected(source):
    with pytest.raises(ValueError, match="public https"):
        load_repository(source)


def test_chunker_metadata_and_overlap():
    file = SourceFile("example.py", "import os\n\nclass C:\n    @staticmethod\n    def run():\n        x = 1\n        return x\n")
    chunks = chunk_file(file, 3, 1)
    assert [(c.start_line, c.end_line, c.symbol) for c in chunks] == [
        (1, 2, None), (3, 3, "C"), (4, 6, "C.run"), (6, 7, "C.run"),
    ]
    assert chunks == chunk_file(file, 3, 1)
    assert len({c.id for c in chunks}) == len(chunks)
    fallback = chunk_file(SourceFile("broken.py", "def broken(\nx\ny\nz"), 3, 1)
    assert [(c.start_line, c.end_line) for c in fallback] == [(1, 3), (3, 4)]


def test_github_download_uses_a_pinned_archive(monkeypatch):
    commit = "a" * 40
    archive = BytesIO()
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("repo-sha/main.ts", "export const answer = 42;\n")
        zipped.writestr("repo-sha/../untrusted.py", "outside = True\n")
        zipped.writestr("repo-sha/.env.md", "secret settings\n")
    original_client = httpx.Client

    def send(request):
        if request.url.host == "api.github.com":
            assert request.url.path == f"/repos/owner/repo/commits/{commit}"
            return httpx.Response(200, text=commit)
        assert request.url.host == "codeload.github.com"
        assert request.url.path == f"/owner/repo/zip/{commit}"
        return httpx.Response(200, content=archive.getvalue())

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(send), **kwargs))
    snapshot = load_repository("https://github.com/owner/repo.git", commit)
    assert snapshot.source == "https://github.com/owner/repo"
    assert snapshot.commit == commit
    assert [file.path for file in snapshot.files] == ["main.ts"]
    with pytest.raises(ValueError, match="download exceeds"):
        load_repository("https://github.com/owner/repo", commit, limits=Limits(max_archive=1))


def test_python_chunks_keep_physical_lines_and_case_insensitive_suffix():
    file = SourceFile("script.PY", 'message = "a\u2028b"\r\ndef greet():\r\n    return message\r\n')
    chunks = chunk_file(file, size=4, overlap=1)
    assert [(c.start_line, c.end_line, c.symbol) for c in chunks] == [(1, 1, None), (2, 3, "greet")]
    assert chunks[0].text == 'message = "a\u2028b"'
