"""Grounding check: every code name in an answer must appear in the retrieved evidence.

If the model mentions a function, variable or file that is NOT in the code it was shown,
it invented it (a "hallucination"), and the answer should not be trusted.
"""
import re

from src.models import Hit

# `anything in backticks` - the model is explicitly quoting code
BACKTICKED = re.compile(r"`([^`\n]+)`")
# snake_case names like reserve_item or get_user_by_id (almost never normal English)
SNAKE_CASE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")
# file paths like src/api/main.py or stock.py
FILE_PATH = re.compile(r"\b[\w./-]+\.(?:py|js|jsx|ts|tsx|java|go|rs|md|json|ya?ml|toml)\b")
# a single identifier (3+ characters) inside a backticked span
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")

# Language keywords and built-ins: these can appear in code quotes without being "claims"
KEYWORDS = {
    "self", "this", "None", "True", "False", "null", "true", "false", "return", "def", "class",
    "function", "const", "let", "var", "import", "from", "and", "not", "for", "while", "async",
    "await", "new", "int", "str", "bool", "dict", "list", "float", "print", "len",
}


def code_terms(answer: str) -> set[str]:
    """Collect every code-like name the answer mentions."""
    terms = set(FILE_PATH.findall(answer)) | set(SNAKE_CASE.findall(answer))
    for span in BACKTICKED.findall(answer):
        without_paths = FILE_PATH.sub(" ", span)  # paths were already collected above
        terms.update(word for word in WORD.findall(without_paths) if word not in KEYWORDS)
    return terms


def unsupported_terms(answer: str, hits: list[Hit], repository: str = "") -> list[str]:
    """Return the code names in the answer that do NOT appear in what the model was shown.

    The prompt gives the model each chunk's path, enclosing symbol (e.g. ``CommentsRepository.add``)
    and code, plus the repository name, so all of these count as evidence.
    """
    evidence = "\n".join([repository, *(f"{hit.chunk.path}\n{hit.chunk.symbol or ''}\n{hit.chunk.text}"
                                         for hit in hits)])
    return sorted(term for term in code_terms(answer) if term not in evidence)