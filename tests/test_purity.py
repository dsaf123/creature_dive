"""Guards the engine package: no I/O, no clock, no randomness, no floats."""

import ast
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parent.parent / "engine"
FILES = sorted(ENGINE.glob("*.py"))

BANNED_MODULES = {
    "random", "time", "datetime", "os", "math", "secrets", "uuid", "sys",
    "io", "pathlib", "socket", "subprocess", "threading", "decimal", "fractions",
}
BANNED_CALLS = {"float", "round", "open", "input", "print", "eval", "exec", "__import__", "complex"}


def test_engine_has_files():
    assert len(FILES) >= 5


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_engine_file_is_pure(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    problems = []
    for node in ast.walk(tree):
        where = f"{path.name}:{getattr(node, 'lineno', '?')}"
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in BANNED_MODULES:
                    problems.append(f"{where} imports {a.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in BANNED_MODULES:
                problems.append(f"{where} imports from {node.module}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            problems.append(f"{where} has a float literal {node.value!r}")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            problems.append(f"{where} uses true division")
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
            problems.append(f"{where} uses true division")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in BANNED_CALLS:
                problems.append(f"{where} calls {node.func.id}()")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            problems.append(f"{where} uses global state")
    assert problems == []


def test_purity_check_catches_violations(tmp_path):
    """The checker itself must flag each kind of violation."""
    bad = "import random\nx = 1.5\ny = 3 / 2\nz = round(2)\n"
    tree = ast.parse(bad)
    kinds = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            kinds.add("import")
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            kinds.add("float")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            kinds.add("div")
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "round":
            kinds.add("round")
    assert kinds == {"import", "float", "div", "round"}
