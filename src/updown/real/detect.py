"""Whether a strategy splits or merges, so that the real bot can ask for what this needs
before it starts."""

from __future__ import annotations

import ast
from pathlib import Path

from updown.strategies.base import Strategy

PAIRS = ("split", "merge")


def makes_pairs(strategy: Strategy) -> bool:
    """A strategy can say it with `makes_pairs = True` or `False`. Without that, its code is
    read, with the functions of its file that it calls."""
    said = getattr(strategy, "makes_pairs", None)
    if said is not None:
        return bool(said)
    for cls in type(strategy).__mro__:
        if cls in (Strategy, object):
            break
        if _class_makes_pairs(cls):
            return True
    return False


def _file_of(cls: type) -> str:
    for value in vars(cls).values():
        function = getattr(value, "__func__", getattr(value, "fget", value))
        if code := getattr(function, "__code__", None):
            return code.co_filename
    return ""


def _class_makes_pairs(cls: type) -> bool:
    try:
        tree = ast.parse(Path(_file_of(cls)).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return False
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    todo = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls.__name__]
    while todo:
        root = todo.pop()
        views = {"view"} | {
            node.args.args[1].arg
            for node in ast.walk(root)
            if isinstance(node, ast.FunctionDef) and node.name == "decide" and node.args.args[1:]
        }
        for node in ast.walk(root):
            if isinstance(node, ast.Attribute) and node.attr in PAIRS:
                if isinstance(node.value, ast.Name) and node.value.id in views:
                    return True
            elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Order":
                values = [*node.args, *(k.value for k in node.keywords)]
                if any(isinstance(v, ast.Constant) and v.value in PAIRS for v in values):
                    return True
            elif isinstance(node, ast.Name) and node.id in functions:
                todo.append(functions.pop(node.id))
    return False
