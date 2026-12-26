from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx

from src.architecture.analyze import analyze
from src.architecture.graph import Graph
from src.architecture.retrieval import GraphIndex
from src.ingestion.chunker import chunk_file
from src.ingestion.repository_loader import Limits, load_repository
from src.settings import Settings


def write_files(root: Path, files: dict[str, str]) -> None:
    for path, source in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")


def test_expanded_workflow_search_returns_source_lines_and_keeps_python_symbols(tmp_path):
    files = {
        "main.py": "def greet():\n    return 'hello'\n",
        "cmd/main.go": "package main\nfunc main() {}\n",
        "src/Main.java": "public class Main {}\n",
        "src/lib.rs": "pub fn ready() -> bool { true }\n",
        "Dockerfile.dev": "FROM python:3.12\n",
        "go.mod": "module project.example/test\n",
        "README.rst": "Project documentation\n",
        ".github/workflows/publish.yml": (
            "name: Publish docs\non: push\nenv:\n  API_KEY: ${{ secrets.DOCS_KEY }}\n"
            "jobs:\n  deploy:\n    steps:\n      - run: publish-docs\n"
        ),
        ".gitlab-ci.yml": "test:\n  script: pytest\n",
    }
    write_files(tmp_path, files)
    assert [f.path for f in load_repository(str(tmp_path)).files] == ["main.py"]
    snapshot = load_repository(str(tmp_path), expanded=True)
    assert {file.path for file in snapshot.files} == set(files)
    analysis = analyze(snapshot)
    graph = Graph([("example", analysis)])
    index = GraphIndex(graph, [snapshot], Settings())
    hit = index.search("publish-docs", k=1).hits[0]
    assert index.paths[hit.chunk.path] == (0, ".github/workflows/publish.yml")
    assert (hit.chunk.start_line, hit.chunk.end_line) == (1, 8)
    assert "publish-docs" in hit.chunk.text
    assert not graph.links
    assert [c.symbol for c in chunk_file(index.sources[(0, "main.py")])] == ["greet"]


def test_expanded_mode_skips_generated_hidden_large_and_sensitive_files(tmp_path):
    write_files(tmp_path, {
        "docs.md": "# Docs\n",
        "settings.yaml": "password: direct-example-value\n",
        "app.json": '{"client_secret": "direct-example-value"}\n',
        "Dockerfile": "ENV API_KEY=direct-example-value\n",
        "runtime.toml": 'api_key = "${RUNTIME_VALUE}"\n',
        "pkg/api.pb.go": "package pkg\n",
        "target/lib.rs": "fn main() {}\n",
        "package-lock.json": '{"lockfileVersion": 3}\n',
        ".github/other.yml": "allowed: false\n",
        ".github/workflows/.hidden.yml": "name: hidden\n",
        ".github/workflows/private-key.yaml": "name: filtered\n",
        ".other/a.go": "package main\n",
        "oversize.java": "x" * 61,
    })
    snapshot = load_repository(str(tmp_path), limits=Limits(max_file=60), expanded=True)
    assert [file.path for file in snapshot.files] == ["docs.md", "runtime.toml"]


def test_workflow_redacts_simple_literals_and_skips_ambiguous_values(tmp_path):
    write_files(tmp_path, {
        ".github/workflows/check.yml": (
            "name: Check\nenv:\n  DB_PASSWORD: demo-value\n"
            "  API_KEY: '${{ secrets.DOCS_KEY }}'\n  CLIENT_SECRET: 'another demo value'\n"
            "jobs: {}\n"
        ),
        ".github/workflows/block.yml": "env:\n  DB_PASSWORD: |\n    some value\n",
        ".github/workflows/folded.yml": "env:\n  DB_PASSWORD: the\n    rest of the value\n",
        ".github/workflows/inline.yml": "env: { DB_PASSWORD: demo-value }\n",
        ".github/workflows/expression.yml": "env:\n  DB_PASSWORD: ${{ 'demo-value' }}\n",
    })
    snapshot = load_repository(str(tmp_path), expanded=True)
    assert [file.path for file in snapshot.files] == [".github/workflows/check.yml"]
    assert snapshot.files[0].text.splitlines() == [
        "name: Check", "env:", '  DB_PASSWORD: "[redacted]"',
        "  API_KEY: '${{ secrets.DOCS_KEY }}'", '  CLIENT_SECRET: "[redacted]"', "jobs: {}",
    ]


def test_expanded_github_archive_allows_workflows_without_opening_other_hidden_paths(monkeypatch):
    commit = "b" * 40
    archive = BytesIO()
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("repo-sha/src/lib.rs", "pub fn ready() -> bool { true }\n")
        zipped.writestr("repo-sha/.github/workflows/check.yaml", "name: Check\n")
        zipped.writestr("repo-sha/.github/workflows/../hidden.yaml", "name: Hidden\n")
        zipped.writestr("repo-sha/sub/.github/workflows/check.yaml", "name: Nested\n")
        zipped.writestr("repo-sha/target/generated.rs", "pub fn ignored() {}\n")
    original_client = httpx.Client

    def send(request):
        if request.url.host == "api.github.com":
            return httpx.Response(200, text=commit)
        assert request.url.path == f"/owner/repo/zip/{commit}"
        return httpx.Response(200, content=archive.getvalue())

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(send), **kwargs))
    snapshot = load_repository("https://github.com/owner/repo", expanded=True)
    assert snapshot.commit == commit
    assert [file.path for file in snapshot.files] == [".github/workflows/check.yaml", "src/lib.rs"]
