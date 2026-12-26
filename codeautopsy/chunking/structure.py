"""
chunking/structure.py — chunks for Python code that no function or class chunk carries.

Function chunks hold bodies and class summaries hold names, so module-level assignments, class fields and setup
calls (middleware, router registration) were in no chunk at all. This module emits them:

* ``module_context``  — module-level statements;
* ``class_context``   — statements in a class body (fields, assignments, calls).

A chunk is a header followed by the exact source lines ``start_line..end_line``. Imports, ``def``/``class`` nodes
and the leading docstring are left to the chunks that already carry them. String literals assigned to
credential-like names are masked, and the chunk is marked ``redacted``. IDs are derived from the content, so the
same source always gives the same chunks. Only Python is handled; other languages get no chunks from here.
"""

from __future__ import annotations

import ast
import hashlib
import re
import uuid
from dataclasses import dataclass, field

import config
from chunking import ChunkType, CodeChunk
from chunking.tokens import count_tokens
from parsing.extractors import redaction
from utils.logger import get_logger

logger = get_logger(__name__)

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "codeautopsy:structure-chunks")
_MAX_PARTS = 20          # a generated data table must not become hundreds of chunks
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_IMPORTS = (ast.Import, ast.ImportFrom)
# ``except A, B:`` is valid from Python 3.14 (PEP 758) and a syntax error to an older ``ast``. Only a clause that
# ends its line is rewritten, so no other column on the line moves.
_BARE_EXCEPT = re.compile(r"^([ \t]*except\*?[ \t]+)(?![ \t(])([^\n:#()]*,[^\n:#()]*?)([ \t]*:[ \t]*(?:#.*)?)$", re.M)
# The LAST word of a name says what it holds: DB_PASSWORD is a credential; password_reset_route and author are not.
# Narrower than the evidence redactor's substring rule, because masked source can no longer be cited.
_CREDENTIAL_NAME = re.compile(r"(?:password|passwd|pwd|passphrase|secret|token|credential|(?:api|access|private|secret)_?key)$", re.I)


@dataclass
class _Unit:
    start: int
    end: int
    symbols: list = field(default_factory=list)
    calls: list = field(default_factory=list)


def structure_chunks(source: str, parsed_file, repo_owner: str, repo_name: str) -> list[CodeChunk]:
    """Module-level and class-level chunks for one Python file, in source order."""
    if str(parsed_file.language).lower() != "python":
        return []
    source = source.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    try:
        tree = _parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        logger.warning("No structure chunks for %s: %s", parsed_file.file_path, type(exc).__name__)
        return []

    lines = source.split("\n")
    shown, redacted = _redact(tree, lines)
    chunks = []
    for scope, node, body in _scopes(tree):
        for unit in _merge(_units(body, scope, lines), lines):
            chunks += _build(unit, scope, node, shown, redacted, parsed_file, repo_owner, repo_name)
    return sorted(chunks, key=lambda c: (c.start_line, c.end_line))


def _parse(source: str) -> ast.Module:
    try:
        return ast.parse(source)
    except SyntaxError:
        newer = _BARE_EXCEPT.sub(r"\1(\2)\3", source)      # same lines; chunk text still comes from ``source``
        if newer == source:
            raise
        return ast.parse(newer)


# ── Which statements ───────────────────────────────────────────────────────

def _scopes(tree):
    """(class scope or "", class node or None, statements) for the module and every class outside a function."""
    yield "", None, tree.body
    stack = [("", n) for n in reversed(tree.body)]
    while stack:
        prefix, node = stack.pop()
        if isinstance(node, ast.ClassDef):
            scope = f"{prefix}.{node.name}" if prefix else node.name
            yield scope, node, node.body
            stack += [(scope, n) for n in reversed(node.body)]
        elif not isinstance(node, _DEFS):
            stack += [(prefix, n) for n in reversed(_children(node))]


def _children(node) -> list:
    """Statements directly inside a compound statement (if, try, with, for, while, match)."""
    out = []
    for name in ("body", "orelse", "handlers", "finalbody", "cases"):
        for child in getattr(node, name, []) or []:
            out += child.body if isinstance(child, (ast.ExceptHandler, ast.match_case)) else [child]
    return out


def _holds_definition(node) -> bool:
    return any(isinstance(n, _DEFS) for n in ast.walk(node))


def _units(body: list, scope: str, lines: list) -> list[_Unit]:
    units: list[_Unit] = []
    floor = 0                       # last source line already spoken for
    previous = None                 # the assignment a following attribute docstring belongs to

    def visit(statements, leading):
        nonlocal floor, previous
        for index, node in enumerate(statements):
            string = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
            if string:
                if previous is not None and not (leading and index == 0):
                    previous.end = floor = node.end_lineno
                previous = None
                continue
            previous = None
            if isinstance(node, _DEFS):
                floor = node.end_lineno
                continue
            if isinstance(node, _IMPORTS) or isinstance(node, ast.Pass) or (
                    isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
                floor = node.end_lineno
                continue
            children = _children(node)
            if children and _holds_definition(node):       # keep the setup around the definitions, not them
                visit(children, False)
                continue
            if children and all(isinstance(c, (*_IMPORTS, ast.Pass)) for c in children):
                floor = node.end_lineno
                continue
            start = node.lineno
            while start - 1 > floor and lines[start - 2].lstrip().startswith("#"):
                start -= 1
            unit = _Unit(start, node.end_lineno, _symbols(node, scope), _calls(node))
            units.append(unit)
            floor = node.end_lineno
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                previous = unit

    visit(body, True)
    return units


def _dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    return ".".join([node.id, *reversed(parts)])


def _symbols(node, scope: str) -> list[str]:
    names = []
    for child in ast.walk(node):
        targets = child.targets if isinstance(child, ast.Assign) else (
            [child.target] if isinstance(child, (ast.AnnAssign, ast.AugAssign)) else [])
        for target in targets:
            for item in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]):
                if name := _dotted(item):
                    names.append(f"{scope}.{name}" if scope else name)
    return list(dict.fromkeys(names))


def _calls(node) -> list[str]:
    found = sorted((c for c in ast.walk(node) if isinstance(c, ast.Call)), key=lambda c: (c.lineno, c.col_offset))
    return list(dict.fromkeys(name for c in found if (name := _dotted(c.func))))[:20]


def _merge(units: list[_Unit], lines: list) -> list[_Unit]:
    """Join neighbours separated only by blank lines and comments while they fit one chunk."""
    budget = config.MAX_CHUNK_TOKENS - 40          # room for the header
    out: list[_Unit] = []
    for unit in units:
        last = out[-1] if out else None
        if last and all(not s.strip() or s.lstrip().startswith("#") for s in lines[last.end:unit.start - 1]) \
                and count_tokens("\n".join(lines[last.start - 1:unit.end])) <= budget:
            last.end = max(last.end, unit.end)
            last.symbols = list(dict.fromkeys(last.symbols + unit.symbols))
            last.calls = list(dict.fromkeys(last.calls + unit.calls))[:20]
        else:
            out.append(unit)
    return out


# ── Masking ────────────────────────────────────────────────────────────────

def _credential(name: str, value) -> bool:
    text = value.value if isinstance(value.value, str) else ""
    return (bool(_CREDENTIAL_NAME.search(name)) and not text.startswith("/")          # a route, not a credential
            and text.lower() != name.rsplit(".", 1)[-1].lower())                      # an enum member naming itself


def _literals(tree):
    """String constants assigned (directly, by key, by keyword or as a call default) to a credential-like name."""
    for node in ast.walk(tree):
        pairs = []
        if isinstance(node, ast.Assign):
            pairs = [(_dotted(t), node.value) for t in node.targets]
        elif isinstance(node, ast.AnnAssign):
            pairs = [(_dotted(node.target), node.value)]
        elif isinstance(node, ast.Dict):
            pairs = [(k.value, v) for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        elif isinstance(node, ast.keyword) and node.arg:
            pairs = [(node.arg, node.value)]
        for name, value in pairs:
            if isinstance(value, ast.Call):        # getenv("X_PASSWORD", "fallback"): mask the fallback
                values = value.args[1:] + [k.value for k in value.keywords if k.arg == "default"]
            else:
                values = [value]
            for v in values:
                if isinstance(v, ast.Constant) and isinstance(v.value, (str, bytes)) and v.value and _credential(name or "", v):
                    yield v


def _redact(tree, lines: list) -> tuple[list, set]:
    """A copy of the lines with credentials masked, and the numbers of the lines that changed."""
    shown = list(lines)
    for v in sorted(_literals(tree), key=lambda n: (n.lineno, n.col_offset), reverse=True):
        first, last = v.lineno - 1, v.end_lineno - 1
        head = shown[first].encode()[:v.col_offset].decode(errors="ignore")
        tail = shown[last].encode()[v.end_col_offset:].decode(errors="ignore")
        if first == last:
            shown[first] = f'{head}"{redaction.MASK}"{tail}'
        else:
            shown[first:last + 1] = [f'{head}"{redaction.MASK}"', *[""] * (last - first - 1), tail]
    for i, line in enumerate(shown):
        line = redaction._USERINFO.sub(rf"\1{redaction.MASK}@", line)
        shown[i] = redaction._KNOWN_TOKENS.sub(redaction.MASK, line)
    return shown, {i + 1 for i, (a, b) in enumerate(zip(lines, shown)) if a != b}


# ── Chunks ─────────────────────────────────────────────────────────────────

def _build(unit, scope, node, lines, redacted, parsed_file, repo_owner, repo_name) -> list[CodeChunk]:
    path = parsed_file.file_path
    if node is None:
        title = f"Module-level code: {path}"
    else:
        bases = ", ".join(filter(None, (_dotted(b) for b in node.bases)))
        title = f"Class fields: {scope}" + (f"({bases})" if bases else "")
    header = f"File: {path}\nLanguage: {parsed_file.language}\n{title}\n\n"

    parts, first = [], unit.start
    for number in range(unit.start + 1, unit.end + 1):
        if count_tokens(header + "\n".join(lines[first - 1:number])) > config.MAX_CHUNK_TOKENS:
            parts.append((first, number - 1))
            first = number
    parts.append((first, unit.end))
    if len(parts) > _MAX_PARTS:
        logger.warning("%s lines %d-%d: indexed the first %d of %d parts", path, unit.start, unit.end, _MAX_PARTS, len(parts))
        parts = parts[:_MAX_PARTS]

    decorators = [d for d in (_dotted(getattr(x, "func", x)) for x in getattr(node, "decorator_list", [])) if d]
    chunks = []
    for start, end in parts:
        content = header + "\n".join(lines[start - 1:end])
        label = f"{scope or path}::L{start}-{end}"
        identity = f"{repo_owner}/{repo_name}|{path}|{label}|{hashlib.sha256(content.encode('utf-8', 'replace')).hexdigest()}"
        words = [w for s in unit.symbols + unit.calls for w in re.split(r"[._]+", s) if len(w) > 2]
        chunks.append(CodeChunk(
            chunk_id=str(uuid.uuid5(_NAMESPACE, identity)), repo_owner=repo_owner, repo_name=repo_name,
            chunk_type=ChunkType.CLASS_CONTEXT if node is not None else ChunkType.MODULE_CONTEXT,
            file_path=path, language=parsed_file.language, start_line=start, end_line=end, sha=parsed_file.sha,
            content=content, content_preview=content[:config.MAX_CONTENT_PREVIEW_CHARS], token_count=count_tokens(content),
            name=label, qualified_name=label, parent_class=scope or None, parent_function=None,
            calls=list(unit.calls), called_by=[], imports_used=[], file_imports=[i.module for i in parsed_file.imports],
            files_this_depends_on=[], files_depending_on_this=[], complexity_score=0,
            is_entry_point=parsed_file.is_entry_point, is_constructor=False, is_private=False, is_async=False,
            decorators=decorators, architectural_patterns=[],
            search_keywords=list(dict.fromkeys(w.lower() for w in words))[:20], docstring=None,
            defined_symbols=list(unit.symbols), redacted=any(start <= n <= end for n in redacted),
        ))
    return chunks
