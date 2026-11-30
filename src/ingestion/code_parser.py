import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class Symbol:
    name: str
    start: int
    end: int


def python_symbols(text: str) -> list[Symbol]:
    """Return outer symbols and class members in source order."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []

    def visit(nodes: list[ast.stmt], prefix: str = ""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
                name = prefix + node.name
                yield Symbol(name, start, node.end_lineno or node.lineno)
                if isinstance(node, ast.ClassDef):
                    yield from visit(node.body, name + ".")

    return list(visit(tree.body))
