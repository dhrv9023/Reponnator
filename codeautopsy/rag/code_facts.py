"""
rag/code_facts.py — what a parser can read from Python code and a small model often gets wrong.

A 3B model asked whether ``validate`` raises for a bad signature reads ``except BadSignature: return False`` and answers yes, whatever the
prompt says.  Which exceptions leave a function, which are caught and what happens then, and what a class inherits are in the syntax
tree, so they are read there and written next to the code.  Nothing is guessed: what the tree does not settle is left out.

The text is data from the repository.  It is parsed and never run.
"""

from __future__ import annotations

import ast
from typing import Iterator, Optional

MAX_TEXT = 70          # characters of a condition, a call or a docstring line
MAX_ITEMS = 6          # exceptions or handlers listed for one function
_ANY = {"Exception", "BaseException", ""}
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _short(node: ast.AST) -> str:
    text = " ".join(ast.unparse(node).split())
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rstrip() + "…"


def _name(node: Optional[ast.AST]) -> str:
    """The name of an exception or base class: ``exc.BadData("x")`` → ``BadData``."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Subscript):
        node = node.value
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _caught(handler: ast.ExceptHandler) -> list[str]:
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return [_name(k) for k in kinds]


def _raises(body: list[ast.stmt], condition: str = "", caught: tuple = (), elif_: bool = False) -> Iterator[tuple[ast.Raise, str, bool]]:
    """(raise, the nearest condition above it, is it caught in the same function)."""
    for i, s in enumerate(body):
        if isinstance(s, _SCOPES):
            continue
        if isinstance(s, ast.Raise):
            name, before = _name(s.exc), body[i - 1] if i else None
            if isinstance(before, ast.If) and not before.orelse and isinstance(before.body[-1], ast.Return):
                condition = f"unless `{_short(before.test)}`"        # if ok: return … / raise
            yield s, condition, bool(s.exc) and any(c == name or c in _ANY for c in caught)
        elif isinstance(s, ast.If):
            yield from _raises(s.body, f"if `{_short(s.test)}`", caught)
            chained = len(s.orelse) == 1 and isinstance(s.orelse[0], ast.If)
            other = "if none of the conditions before it holds" if elif_ else f"unless `{_short(s.test)}`"
            yield from _raises(s.orelse, condition if chained else other, caught, chained)
        elif isinstance(s, ast.Try) or type(s).__name__ == "TryStar":
            here = tuple(n for h in s.handlers for n in _caught(h))
            yield from _raises(s.body, condition, caught + here)
            for h in s.handlers:
                yield from _raises(h.body, f"after catching {' or '.join(n or 'anything' for n in _caught(h))}", caught)
            yield from _raises(s.orelse, condition, caught)
            yield from _raises(s.finalbody, condition, caught)
        else:
            for field in ("body", "orelse"):
                yield from _raises(getattr(s, field, None) or [], condition, caught)
            for case in getattr(s, "cases", None) or []:
                yield from _raises(case.body, f"for case `{_short(case.pattern)}`", caught)


def _own(body: list[ast.stmt]) -> Iterator[ast.AST]:
    """Every node of a function, without the functions and classes written inside it."""
    todo = list(body)
    while todo:
        node = todo.pop(0)
        if not isinstance(node, _SCOPES):
            yield node
            todo.extend(ast.iter_child_nodes(node))


def _handlers(body: list[ast.stmt]) -> Iterator[str]:
    for t in _own(body):
        if not isinstance(t, ast.Try) and type(t).__name__ != "TryStar":
            continue
        for h in t.handlers:
            what = " or ".join(n or "any exception" for n in _caught(h))
            first = t.body[0]
            where = f" from `{_short(first.value if isinstance(first, (ast.Expr, ast.Assign, ast.Return)) and first.value else first)}`" \
                if len(t.body) <= 2 and not isinstance(first, (ast.If, ast.For, ast.While, ast.With, ast.Try)) else ""
            raised = [n for n in _own(h.body) if isinstance(n, ast.Raise)]
            last = h.body[-1]
            if isinstance(last, ast.Return):
                then = f"returns `{_short(last.value) if last.value else 'None'}`"
            elif isinstance(last, ast.Raise):
                then = "raises it again" if last.exc is None else f"raises {_name(last.exc) or _short(last.exc)} instead"
            else:
                then = "goes on"
            stays = isinstance(last, ast.Return) and not raised
            yield f"does not raise {what} to its caller: it catches {what}{where} and {then}" if stays else f"catches {what}{where} and {then}"


def function_facts(node: ast.AST) -> list[str]:
    """What the function raises and catches, one short statement each."""
    when: dict[str, list[str]] = {}
    for r, condition, inside in _raises(node.body):
        if r.exc is None:
            continue
        name = _name(r.exc)
        what = name if name[:1].isupper() else f"`{_short(r.exc)}`"      # a variable that holds an exception
        when.setdefault(what, []).append((condition or "at one place") + (" (caught in the same function)" if inside else ""))
    out = []
    for what, conditions in when.items():
        conditions = list(dict.fromkeys(conditions))
        out.append(f"raises {what}" + ("" if conditions == ["at one place"] else " " + ", or ".join(conditions[:MAX_ITEMS])))
    return [*out, *dict.fromkeys(_handlers(node.body))][:MAX_ITEMS]


def defaults(node: ast.AST) -> str:
    """The parameters that have a default value: ``override=False, encoding='utf-8'``."""
    a = node.args
    plain = [*a.posonlyargs, *a.args]
    pairs = [*zip(plain[len(plain) - len(a.defaults):], a.defaults), *((k, d) for k, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None)]
    return ", ".join(f"{p.arg}={_short(d)}" for p, d in pairs)


def first_line(node: ast.AST) -> str:
    """The first sentence of the docstring."""
    text = " ".join((ast.get_docstring(node) or "").split("\n\n")[0].split()).split(". ")[0].rstrip(".")
    return text if len(text) <= MAX_TEXT + 30 else text[:MAX_TEXT + 30].rstrip() + "…"


def module_facts(text: str) -> tuple[dict[str, ast.AST], dict[str, list[str]]]:
    """({full name: its last definition}, {class: names of its bases}); empty when the file does not parse."""
    found: dict[str, ast.AST] = {}
    bases: dict[str, list[str]] = {}

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[prefix + n.name] = n              # the last one: @overload stubs come before the implementation
            elif isinstance(n, ast.ClassDef):
                found[prefix + n.name] = n
                bases[prefix + n.name] = [b for b in map(_name, n.bases) if b]
                visit(n.body, f"{prefix}{n.name}.")
            elif isinstance(n, (ast.If, ast.Try)):
                visit([*n.body, *n.orelse], prefix)

    try:
        visit(ast.parse(text).body, "")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}, {}
    return found, bases
