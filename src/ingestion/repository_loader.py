import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile
from dataclasses import dataclass, field

import httpx

from src.models import Snapshot, SourceFile

GITHUB = re.compile(r"https://github\.com/([\w-]+)/([\w.-]+?)(?:\.git)?/?", re.ASCII)
SHA = re.compile(r"[a-f0-9]{40}")
EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".md", ".mdx"}
EXPANDED_EXTENSIONS = EXTENSIONS | {
    ".go", ".java", ".rs", ".kt", ".kts", ".cs", ".rb", ".php", ".swift",
    ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp",
    ".sh", ".bash", ".ps1", ".sql", ".proto", ".graphql", ".gql",
    ".yml", ".yaml", ".json", ".toml", ".xml", ".ini", ".cfg", ".tf", ".rst",
}
BUILD_FILES = {
    "dockerfile", "containerfile", "makefile", "justfile", "gemfile", "rakefile",
    "go.mod", "cmakelists.txt", "jenkinsfile",
}
LOCK_FILES = {
    "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "composer.lock",
    "deno.lock", "bun.lock", "cargo.lock", "go.sum", "yarn.lock",
}
EXCLUDED = {
    "node_modules", "vendor", "bower_components", "dist", "build", "coverage",
    "site-packages", "venv", "env", "__pycache__", "generated", "secrets", "credentials",
}
EXPANDED_EXCLUDED = EXCLUDED | {
    "target", "obj", "cmakefiles", "cmake-build-debug", "cmake-build-release",
    "__snapshots__", "test-results",
}
GENERATED_SUFFIXES = (".min.js", ".bundle.js", ".generated.ts", ".generated.js", ".gen.ts")
EXPANDED_GENERATED_SUFFIXES = GENERATED_SUFFIXES + (
    ".pb.go", ".generated.go", ".generated.rs", ".generated.cs", ".g.cs", ".designer.cs",
)
CONFIG_EXTENSIONS = {".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".tf"}
SENSITIVE_NAME = re.compile(r"(?:^|[._-])(?:env|dotenv|secrets?|credentials?|private[_-]?key)(?:[._-]|$)", re.I)
TOKEN_PATTERN = (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-[a-zA-Z0-9_-]{16})|AKIA[A-Z0-9]{16}"
)
TOKEN_TEXT = re.compile(TOKEN_PATTERN, re.I)
SENSITIVE_TEXT = re.compile(
    TOKEN_PATTERN + r"|(?:password|secret_key|api_key|access_token)\s*[:=]\s*['\"][^'\"]{16,}['\"]", re.I
)
ENV_REFERENCE_PATTERN = (
    r"\$\{\{[ \t]*(?:(?:secrets|env|vars|inputs)\.[\w-]+|github\.token)[ \t]*\}\}"
    r"|\$\{[A-Za-z_]\w*\}|\$[A-Za-z_]\w*"
)
SECRET_KEY_PATTERN = (
    r"(?:[\w-]+[_-])?(?:password|api[_-]?key|access[_-]?token|secret(?:[_-]?key)?|"
    r"private[_-]?key|client[_-]?secret)"
)
CONFIG_SECRET = re.compile(
    rf"""(?:^[ \t]*(?:(?:ARG|ENV|-)[ \t]+)?|[{{,][ \t]*)['"]?{SECRET_KEY_PATTERN}"""
    rf"""['"]?[ \t]*[:=][ \t]*(?P<value>"[^"\n]*"|'[^'\n]*'|"""
    rf"""(?:{ENV_REFERENCE_PATTERN})(?=[ \t]*(?:[,}}#]|$))|[^\s,}}#]+)""",
    re.I | re.M,
)
ENV_REFERENCE = re.compile(ENV_REFERENCE_PATTERN)
WORKFLOW_SECRET = re.compile(
    rf"""(?P<prefix>(?P<indent> *)['"]?{SECRET_KEY_PATTERN}['"]? *: *)"""
    r"(?P<value>[^\r\n]*)(?P<ending>\r\n|\n|\r)?",
    re.I,
)
WORKFLOW_VALUE = re.compile(
    rf"""(?P<value>"[^"\\\r\n]*"|'[^'\r\n]*'|{ENV_REFERENCE_PATTERN}|[\w./@%^+=?-]+)"""
    r"(?:[ \t]+#.*)?[ \t]*"
)


@dataclass(frozen=True)
class Limits:
    max_archive: int = 25_000_000
    max_repository: int = 60_000_000
    max_file: int = 240_000
    max_entries: int = 30_000
    max_source: int = 8_000_000


def allowed_directory(parts: list[str], expanded: bool) -> bool:
    if expanded and parts in ([".github"], [".github", "workflows"]):
        return True
    excluded = EXPANDED_EXCLUDED if expanded else EXCLUDED
    return all(part and not part.startswith(".") and part.lower() not in excluded for part in parts)


def dockerfile(name: str) -> bool:
    return (
        name in {"dockerfile", "containerfile"}
        or name.startswith(("dockerfile.", "containerfile."))
        or name.endswith((".dockerfile", ".containerfile"))
    )


def allowed(path: str, *, expanded: bool = False) -> bool:
    parts = path.split("/")
    name = parts[-1].lower()
    suffix = PurePosixPath(path).suffix.lower()
    if not allowed_directory(parts[:-1], expanded):
        return False
    if "\\" in path or any(ord(char) < 32 for char in path) or SENSITIVE_NAME.search(name):
        return False
    if expanded and parts[0] == ".github":
        return len(parts) == 3 and not name.startswith(".") and suffix in {".yml", ".yaml"}
    if expanded and parts == [".gitlab-ci.yml"]:
        return True
    extensions = EXPANDED_EXTENSIONS if expanded else EXTENSIONS
    generated = EXPANDED_GENERATED_SUFFIXES if expanded else GENERATED_SUFFIXES
    return (
        bool(name) and not name.startswith(".") and not name.endswith(generated)
        and (not expanded or name not in LOCK_FILES)
        and (suffix in extensions or (expanded and (name in BUILD_FILES or dockerfile(name))))
    )


def has_config_literal(text: str, *, redacted: bool = False) -> bool:
    for match in CONFIG_SECRET.finditer(text):
        value = match.group("value").strip("""'" """)
        if redacted and value == "[redacted]":
            continue
        if value and value.lower() not in {"null", "none", "true", "false", "~"} and not ENV_REFERENCE.fullmatch(value):
            return True
    return False


def redact_workflow(text: str) -> str | None:
    """Redact simple YAML mapping values while preserving physical source lines."""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        assignment = WORKFLOW_SECRET.fullmatch(line)
        if not assignment:
            continue
        match = WORKFLOW_VALUE.fullmatch(assignment["value"])
        if not match:
            return None
        # A more deeply indented next line may continue a YAML scalar.
        for j in range(i + 1, len(lines)):
            following = lines[j]
            content = following.lstrip()
            if content and not content.startswith("#"):
                if len(following) - len(content) > len(assignment["indent"]):
                    return None
                break
        if not ENV_REFERENCE.fullmatch(match["value"].strip("""'" """)):
            lines[i] = f'{assignment["prefix"]}"[redacted]"{assignment["ending"] or ""}'
    return "".join(lines)


@dataclass
class Collector:
    limits: Limits
    expanded: bool = False
    files: dict[str, SourceFile] = field(default_factory=dict)
    entries: int = 0
    total: int = 0
    source_bytes: int = 0

    def consider(self, path: str, size: int) -> bool:
        self.entries += 1
        self.total += size
        if self.entries > self.limits.max_entries or self.total > self.limits.max_repository:
            raise ValueError("Repository exceeds the entry or uncompressed size limit.")
        return size <= self.limits.max_file and allowed(path, expanded=self.expanded)

    def add(self, path: str, data: bytes) -> None:
        if len(data) > self.limits.max_file:
            return
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return
        binary = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text)
        if binary or not text.strip():
            return
        name = PurePosixPath(path).name.lower()
        is_config = self.expanded and (PurePosixPath(name).suffix in CONFIG_EXTENSIONS or dockerfile(name))
        if is_config:
            if TOKEN_TEXT.search(text):
                return
            is_workflow = path.startswith(".github/workflows/") or path == ".gitlab-ci.yml"
            if is_workflow:
                text = redact_workflow(text)
                if text is None:
                    return
            if has_config_literal(text, redacted=is_workflow):
                return
        if not is_config and SENSITIVE_TEXT.search(text):
            return
        if path in self.files:
            raise ValueError("Repository contains a duplicate source path.")
        if self.source_bytes + len(data) > self.limits.max_source:
            raise ValueError("Repository exceeds the indexable source size limit.")
        self.files[path] = SourceFile(path, text)
        self.source_bytes += len(data)

    def finish(self, source: str, commit: str | None) -> Snapshot:
        if not self.files:
            raise ValueError("No supported source files passed the ingestion filters.")
        files = tuple(self.files[path] for path in sorted(self.files))
        return Snapshot(source, commit, files, self.source_bytes, self.entries - len(files))


def download(client: httpx.Client, url: str, maximum: int) -> bytes:
    output = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for block in response.iter_bytes(chunk_size=65536):
            if len(output) + len(block) > maximum:
                raise ValueError("GitHub download exceeds its size limit.")
            output.extend(block)
    return bytes(output)


def read_github(owner: str, repo: str, revision: str | None, limits: Limits, *, expanded: bool = False) -> Snapshot:
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("Invalid GitHub repository path.")
    slug = f"{owner}/{repo}"
    collector = Collector(limits, expanded)
    try:
        with httpx.Client(timeout=30, follow_redirects=False, headers={"User-Agent": "Code-MindAI"}) as client:
            commit = revision
            if commit is None:
                response = client.get(f"https://api.github.com/repos/{slug}/commits/HEAD",
                                      headers={"Accept": "application/vnd.github.sha"})
                response.raise_for_status()
                commit = response.text.strip()
            if not SHA.fullmatch(commit):
                raise ValueError("GitHub did not return a full commit hash.")
            archive = download(client, f"https://codeload.github.com/{slug}/zip/{commit}", limits.max_archive)
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            for member in zipped.infolist():
                _, _, path = member.filename.partition("/")
                mode = (member.external_attr >> 16) & 0o170000
                if collector.consider(path, member.file_size) and not member.is_dir() and mode in {0, 0o100000}:
                    with zipped.open(member) as stream:
                        collector.add(path, stream.read(limits.max_file + 1))
    except httpx.HTTPStatusError as error:
        raise ValueError(f"GitHub returned HTTP {error.response.status_code}. Check visibility, URL, revision or rate limits.") from error
    except (httpx.RequestError, zipfile.BadZipFile, RuntimeError) as error:
        raise ValueError("Could not download or read the GitHub source archive.") from error
    return collector.finish(f"https://github.com/{slug}", commit)


def git(path: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(path), *args],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
    ).stdout


def read_local(path: Path, revision: str | None, limits: Limits, *, expanded: bool = False) -> Snapshot:
    root = path.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Local source path must be a directory.")
    collector = Collector(limits, expanded)
    try:
        top = Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").strip()))
    except subprocess.CalledProcessError:
        top = None
    commit = None
    if top == root:
        try:
            commit = git(root, "rev-parse", "--verify", f"{revision or 'HEAD'}^{{commit}}").decode().strip()
            entries = git(root, "ls-tree", "-rzl", commit).split(b"\0")
            for entry in filter(None, entries):
                metadata, name = entry.split(b"\t", 1)
                mode, kind, blob, size = metadata.split()
                relative = os.fsdecode(name)
                if collector.consider(relative, int(size) if size != b"-" else 0) and kind == b"blob" and mode in {b"100644", b"100755"}:
                    collector.add(relative, git(root, "cat-file", "blob", blob.decode()))
        except (subprocess.SubprocessError, OSError) as error:
            raise ValueError("Could not read the requested local Git snapshot.") from error
    elif revision:
        raise ValueError("A revision requires a local Git repository root.")
    else:
        def walk_error(error: OSError) -> None:
            raise ValueError("Could not scan the local source directory.") from error

        for directory, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
            current = Path(directory)
            for dirname in dirs:
                collector.consider((current / dirname).relative_to(root).as_posix(), 0)
            dirs[:] = sorted(d for d in dirs if allowed_directory(
                                 list((current / d).relative_to(root).parts), expanded)
                             and not (current / d).is_symlink())
            for name in sorted(names):
                candidate = current / name
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                relative = candidate.relative_to(root).as_posix()
                if collector.consider(relative, candidate.stat().st_size):
                    with candidate.open("rb") as stream:
                        data = stream.read(limits.max_file + 1)
                    if len(data) <= limits.max_file:
                        collector.add(relative, data)
    return collector.finish(str(root), commit)


def load_repository(source: str, revision: str | None = None, limits: Limits = Limits(), *,
                    expanded: bool = False) -> Snapshot:
    if revision is not None and not SHA.fullmatch(revision):
        raise ValueError("Revision must be a full 40-character lowercase Git commit hash.")
    match = GITHUB.fullmatch(source)
    if match:
        return read_github(*match.groups(), revision, limits, expanded=expanded)
    if "://" in source:
        raise ValueError("Use a public https://github.com/owner/repository URL.")
    return read_local(Path(source), revision, limits, expanded=expanded)
