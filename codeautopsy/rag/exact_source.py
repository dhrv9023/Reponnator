"""
rag/exact_source.py — retrieved chunks with the lines that are really in the file.

The index stores a function as its name, simplified decorators and body: ``@bp.route('/follow/<username>', methods=['POST'])`` is
kept as ``@bp.route``.  That is enough to find the function and not enough to answer from: the model never saw the path, and made one
up.  So after ranking, the text of each function is read again from the stored file.  Retrieval and the index are unchanged.

Six things are added, all from the analysed commit and none from a model:

* the function's exact lines, decorators included; its citation then covers the decorators too;
* the route registered for it, with the prefix from where it is included (the analysis in architecture/ resolved it);
* the definition of a constant or field that the question names, when search returned only code that uses it;
* the code of a class that the question names: its chunk in the index lists only method names, so the model described a neighbouring
  class whose code it could see;
* the code of a class or function that the question names and search did not return.  A class comes with its constructor, where its
  checks and defaults are: without it, "which separators does Signer reject?" was answered from the tests;
* constants outside any function that the question names, or whose names share two words with it (rag/named_values.py): the index does
  not hold them.
"""

from __future__ import annotations

import ast
import json
import logging
import re
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Optional

from parsing.extractors import redaction
from rag import RetrievedChunk
from rag.code_facts import defaults, first_line, function_facts, module_facts
from rag.named_values import named_values, words_of

logger = logging.getLogger(__name__)

WHOLE_FUNCTION_CHARS = 3200        # the compressor cuts a chunk at 800 tokens (about 4 characters each)
CLASS_CHARS = 2800                 # the same limit, less room for the summary that stays above the code
MAX_DEFINITIONS = 2
MAX_VALUES = 3                     # constants added because their names fit the question
MAX_NEIGHBOURS = 20
MAX_FACTS = 2                      # classes and functions described by code_facts
MAX_METHODS = 14
MAX_NAMED = 4                      # chunks added for the classes and functions a question names
_ABOUT_ERRORS = re.compile(r"\b(?:rais|throw|except|error|fail|catch|caught|handl|invalid|happens?)", re.I)
_FUNCTIONS = ("function", "method", "function_subchunk")
_KEY_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_SYMBOL = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
_TEST_FILE = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?)/|(?:^|/)test_[^/]*$|[._](?:test|spec)\.\w+$", re.I)
_NAME = re.compile(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b|\b[A-Z][A-Z0-9]{3,}\b")


def _masked(text: str) -> str:
    """Credentials masked by their own shape, as in the index.  Names such as ``secret_key: str`` stay readable."""
    text = _KEY_BLOCK.sub(redaction.MASK, text)
    return redaction._KNOWN_TOKENS.sub(redaction.MASK, redaction._USERINFO.sub(rf"\1{redaction.MASK}@", text))


class ExactSource:
    """Reads the stored files of one analysed repository.  Built with the pipeline, so it lives as long as one index."""

    def __init__(self, repo_folder: Path, rows: list[dict]):
        self._root = (repo_folder / "files").resolve()
        self._folder = repo_folder
        self._rows = {r["chunk_id"]: r for r in rows}
        try:
            manifest = json.loads((repo_folder / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
        self._hashes = {f.get("path"): f.get("sha") for f in manifest.get("files", [])}
        self._files: dict[str, tuple[list[str], dict[int, int]]] = {}
        self._routes: Optional[dict] = None
        self._parsed: dict[str, tuple[dict, dict]] = {}
        self._values: Optional[list] = None
        self._defined = defaultdict(list)
        for r in rows:
            for symbol in r.get("defined_symbols") or []:
                self._defined[symbol.rsplit(".", 1)[-1]].append(r)
        self._symbols = defaultdict(dict)               # name, short or full -> {(file, full name): its first chunk}
        for r in rows:
            full = r.get("qualified_name") or ""
            if full and r.get("chunk_type") in (*_FUNCTIONS, "class_summary"):
                for name in {full, full.rsplit(".", 1)[-1]}:
                    self._symbols[name].setdefault((r.get("file_path"), full), r)

    def restore(self, chunks: list[RetrievedChunk], seen: Optional[set] = None, question: str = "") -> list[RetrievedChunk]:
        """The same chunks in the same order.  Parts of one function become the whole function, at the best part's rank, if it is short.
        A class that ``question`` names gets its code."""
        seen, out = set() if seen is None else seen, []
        words = set(re.findall(r"\w+", question))
        for chunk in chunks:
            if (chunk.metadata.get("qualified_name") or "").rsplit(".", 1)[-1] in words:
                chunk = self._class(chunk)
            exact = self._function(chunk)
            if exact is None:
                out.append(chunk)
                continue
            restored, whole = exact
            key = (restored.metadata.get("file_path"), restored.metadata.get("start_line"), restored.metadata.get("end_line"))
            if whole and key in seen:
                continue
            seen.add(key)
            out.append(restored)
        return out

    def definitions(self, question: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Where the constants and fields named in the question are defined, unless search already found that."""
        have, out = {c.chunk_id for c in chunks}, []
        for name in dict.fromkeys(_NAME.findall(question)):
            rows = self._defined.get(name, [])
            if not rows or len(rows) > MAX_DEFINITIONS or any(r["chunk_id"] in have for r in rows):
                continue
            for r in rows:
                have.add(r["chunk_id"])
                out.append(_added(r))
        return out[:MAX_DEFINITIONS]

    def values(self, question: str, only_named: bool = False) -> list[RetrievedChunk]:
        """The constants the question names; without any, those whose names share at least two words with it, best first.  Tests are left out."""
        exact = self._named_values(question)
        if exact or only_named:
            return [self._value(v, r) for v, r in exact[:MAX_VALUES]]
        asked = words_of(question)
        fit = [(len(v.words & asked), -len(v.words - asked), v, r) for v, r in self._constants() if len(v.words & asked) > 1]
        return [self._value(v, r) for _, _, v, r in sorted(fit, key=lambda f: (f[0], f[1]), reverse=True)[:MAX_VALUES]]

    def _named_values(self, question: str) -> list:
        """(constant, a row of its file) for every constant whose exact name is in the question.  A plain word such as `version` is no name."""
        words = {w for w in re.findall(r"\w+", question) if re.search(r"[a-z0-9][A-Z]|_|^[A-Z][A-Z0-9]{2,}$", w)}
        return [(v, r) for v, r in self._constants() if v.name in words]

    def _constants(self) -> list:
        if self._values is None:
            first = {}
            for r in self._rows.values():
                first.setdefault(r.get("file_path") or "", r)
            self._values = [(v, r) for path, r in first.items() if path and not _TEST_FILE.search(path) for v in named_values(path, self._lines(r)[0])]
        return self._values

    def _value(self, v, r: dict) -> RetrievedChunk:
        text = redaction.redact_text("\n".join(self._lines(r)[0][v.start - 1:v.end]))
        return _added({**r, "chunk_id": f"value:{r['file_path']}:{v.start}", "chunk_type": "constant", "qualified_name": v.name, "start_line": v.start,
                       "end_line": v.end, "content": f"Constant: {v.name}\n\n{text}"})

    def named(self, question: str, chunks: list[RetrievedChunk], names: Iterable[str] = ()) -> list[RetrievedChunk]:
        """The classes and functions the question names, unless search already found them.  A name with several definitions is left to search."""
        have = {(c.metadata.get("file_path"), c.metadata.get("qualified_name")) for c in chunks}
        out = []
        for name in dict.fromkeys([*_SYMBOL.findall(question), *names]):
            if name not in names and not re.search(r"[A-Z_.]", name):         # "sign" and "validate" are also plain words
                continue
            found = self._symbols.get(name) or {}
            found = {k: r for k, r in found.items() if not _TEST_FILE.search(k[0] or "")} or found
            if not found or len(found) > MAX_DEFINITIONS:
                continue
            for (file, full), row in found.items():
                wanted = [((file, full), row)]
                if row.get("chunk_type") == "class_summary":
                    wanted += [((file, ctor), self._symbols[ctor][(file, ctor)]) for ctor in (f"{full}.__init__", f"{full}.constructor", f"{full}.{full}")
                               if (file, ctor) in self._symbols.get(ctor, {})]
                for key, r in wanted:
                    if key not in have:
                        have.add(key)
                        out.append(_added(r))
        return out[:MAX_NAMED]

    def known(self, question: str, names: Iterable[str] = ()) -> list[str]:
        """The names in the question that the repository defines outside its tests.  ``names``: plain words that are known to be meant as code."""
        words = [w for w in _SYMBOL.findall(question) if re.search(r"[A-Z_.]", w)]
        parts = {p for w in words for p in w.split(".") if p != w}               # Signer.sign is one name, not also every other `sign`
        found = [w for w in dict.fromkeys([*words, *names]) if w not in parts and any(not _TEST_FILE.search(k[0] or "") for k in self._symbols.get(w) or {})]
        return list(dict.fromkeys([*found, *(v.name for v, _ in self._named_values(question))]))

    def same_name(self, names: Iterable[str]) -> str:
        """A note when a short name in the question belongs to several functions, methods or classes outside the tests, or an empty string."""
        for name in names:
            found = [k for k in self._symbols.get(name) or {} if not _TEST_FILE.search(k[0] or "") and not (k[0] or "").endswith(".d.ts")] if "." not in name else []
            if len(found) > 1:
                shown = ", ".join(f"`{full}` in {file}" for file, full in found[:3]) + (f" and {len(found) - 3} more" if len(found) > 3 else "")
                return f"⚠️ `{name}` is the name of {len(found)} different things: {shown}. Ask with the full name and file if another one is meant."
        return ""

    def exceptions(self, question: str) -> str:
        """What the functions named in full in the question raise and catch, and their default values when it asks about those: one line
        each, to stand next to the question."""
        out = []
        for name in dict.fromkeys(_SYMBOL.findall(question)):
            found = {k: r for k, r in (self._symbols.get(name) or {}).items() if not _TEST_FILE.search(k[0] or "") and (k[0] or "").endswith(".py")}
            if len(found) != 1 or not re.search(r"[A-Z_.]", name):
                continue
            (_, full), row = next(iter(found.items()))
            nodes = self._parse(row)[0]
            node = nodes.get(full)
            if isinstance(node, ast.ClassDef) and re.search(r"\bdefaults?\b", question, re.I) and f"{full}.__init__" in nodes:
                full, node = f"{full}.__init__", nodes[f"{full}.__init__"]                   # the defaults of a class are those of its constructor
            said = function_facts(node) if node is not None and not isinstance(node, ast.ClassDef) else []
            if node is not None and not isinstance(node, ast.ClassDef) and re.search(r"\bdefaults?\b", question, re.I) and defaults(node):
                out.append(_masked(f"{full}() has these default values: {defaults(node)}."))
            if said and _ABOUT_ERRORS.search(question):
                out.append(_masked(f"{full}() {'; '.join(said)}."))
        return "\n".join(out[:MAX_FACTS])

    def facts(self, question: str) -> str:
        """What the parser reads about the Python classes and functions the question names (rag/code_facts.py), or an empty string."""
        out: dict[tuple, str] = {}
        names = dict.fromkeys(_SYMBOL.findall(question))
        written = [n for n in names if re.search(r"[A-Z_.]", n) and n in self._symbols]          # beside TTLCache, "timer" is a plain word
        for name in written or [n for n in names if len(n) > 4]:
            found = self._symbols.get(name) or {}
            found = {k: r for k, r in found.items() if not _TEST_FILE.search(k[0] or "") and (k[0] or "").endswith(".py")}
            if not found or len(found) > MAX_DEFINITIONS:
                continue
            for (file, full), row in found.items():
                nodes, bases = self._parse(row)
                owner = full if full in bases else full.rpartition(".")[0]
                if owner in bases:                      # a method is described with its class: a follow-up asks about its neighbours
                    text = self._class_facts(file, owner, nodes, bases, None if owner == full else {w.rsplit(".", 1)[-1] for w in _SYMBOL.findall(question)})
                    if owner == full:
                        out[(file, owner)] = text
                    else:
                        out.setdefault((file, owner), text)
                elif full in nodes:
                    others = [n for n in nodes if "." not in n and n != full and not n.startswith("_")]
                    near = f"\n  also in this file: {', '.join(others[:MAX_NEIGHBOURS])}" if others else ""
                    out.setdefault((file, full), _describe(full, nodes[full], file) + near)
        return "\n".join(list(out.values())[:MAX_FACTS])

    # ------------------------------------------------------------------

    def _parse(self, row: dict) -> tuple[dict, dict]:
        path = row.get("file_path") or ""
        if path not in self._parsed:
            self._parsed[path] = module_facts("\n".join(self._lines(row)[0]))
        return self._parsed[path]

    def _base(self, name: str) -> Optional[tuple[str, str, dict, dict]]:
        """(file, full name, definitions, bases) of a base class, when the repository defines exactly one class with this name."""
        found = [(k, r) for k, r in (self._symbols.get(name) or {}).items() if r.get("chunk_type") == "class_summary" and (k[0] or "").endswith(".py")]
        found = [f for f in found if not _TEST_FILE.search(f[0][0])] or found
        if len(found) != 1:
            return None
        (file, full), row = found[0]
        nodes, bases = self._parse(row)
        return (file, full, nodes, bases) if full in bases else None

    def _class_facts(self, file: str, name: str, nodes: dict, bases: dict, only: Optional[set] = None) -> str:
        """``only``: the methods described in full.  The others keep their names: what a neighbour raises was told as if this method did."""
        own = [n for n in nodes if n.rpartition(".")[0] == name]
        chain, inherited, at, seen = [], [], bases[name][:1], {name}
        while at and at[0] not in seen:                 # the first base only; more bases are named on the class line
            seen.add(at[0])
            chain.append(at[0])
            base = self._base(at[0])
            if base is None:
                break
            _, full, b_nodes, b_bases = base
            have = {n.rpartition(".")[2] for n in own} | set(inherited)
            inherited += [m for m in (n.rpartition(".")[2] for n in b_nodes if n.rpartition(".")[0] == full) if m not in have]
            at = b_bases[full][:1]
        lines = [f"Class {name}({', '.join(bases[name])}) in {file}" if bases[name] else f"Class {name} in {file}"]
        if len(chain) > 1:
            lines.append(f"  it derives from {', which derives from '.join(chain)}")
        short = {n: n.rpartition(".")[2] for n in own}
        lines += [f"  {_describe(short[n], nodes[n], brief=only is not None and short[n] not in only)}" for n in own[:MAX_METHODS]]
        if inherited:
            lines.append(f"  inherited and not redefined: {', '.join(inherited[:MAX_METHODS])}")
        return _masked("\n".join(lines))

    def _class(self, chunk: RetrievedChunk) -> RetrievedChunk:
        """A class summary followed by the class as written, cut at a line end when it is long.  Any other chunk is returned as it is."""
        row = self._rows.get(chunk.chunk_id)
        if row is None or row.get("chunk_type") != "class_summary":
            return chunk
        lines, _ = self._lines(row)
        start, end = row.get("start_line") or 0, row.get("end_line") or 0
        if not lines or not 1 <= start <= end <= len(lines):
            return chunk
        body = "\n".join(lines[start - 1:end])
        if len(body) > CLASS_CHARS:
            body = body[:CLASS_CHARS].rsplit("\n", 1)[0] + "\n    ...  (the class continues)"
        return replace(chunk, content=f"{(chunk.content or row.get('content', '')).rstrip()}\n\n{_masked(body)}")

    def _function(self, chunk: RetrievedChunk) -> Optional[tuple[RetrievedChunk, bool]]:
        row = self._rows.get(chunk.chunk_id)
        if row is None or row.get("chunk_type") not in _FUNCTIONS:
            return None
        lines, decorated = self._lines(row)
        start, end = row.get("start_line") or 0, row.get("end_line") or 0
        if not lines or not 1 <= start <= end <= len(lines):
            return None
        first = decorated.get(start, start)
        body = "\n".join(lines[first - 1:end])
        whole = len(body) <= WHOLE_FUNCTION_CHARS
        if not whole:                                   # a long function: the part that was found, below its real decorators
            body = "\n".join([*lines[first - 1:start - 1], chunk.content or row.get("content", "")])
        head = [f"Function: {row.get('qualified_name')}", *self._route_lines(row)]
        content = "\n".join(head) + "\n\n" + _masked(body)
        return replace(chunk, content=content, metadata={**chunk.metadata, "start_line": first}), whole

    def _lines(self, row: dict) -> tuple[list[str], dict[int, int]]:
        """(lines of the stored file, {line of a def: line of its first decorator}); empty when the file is not what was indexed."""
        path = row.get("file_path") or ""
        if row.get("sha") and self._hashes.get(path) != row["sha"]:
            return [], {}
        if path not in self._files:
            file = (self._root / path).resolve()
            if not file.is_relative_to(self._root) or not file.is_file():
                return [], {}
            text = file.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            self._files[path] = text.split("\n"), _decorators(path, text)
        return self._files[path]

    def _route_lines(self, row: dict) -> list[str]:
        if self._routes is None:
            self._routes = self._load_routes()
        return self._routes.get((row.get("file_path"), row.get("qualified_name")), [])

    def _load_routes(self) -> dict:
        found = defaultdict(list)
        try:
            from architecture.registry import load_index
            ix = load_index(self._folder)
            for e in ix.entries.values() if isinstance(ix.entries, dict) else ix.entries:
                handler = ix.symbols.get(e.handler_symbol) if e.handler_symbol else None
                if not e.route or handler is None or e.handler_resolution != "established":
                    continue
                written = e.route.path or "/"
                for path in e.route.full_paths or [written]:
                    line = f"Registered route: {e.route.method + ' ' if e.route.method else ''}{path} ({e.file}:{e.line})"
                    found[(handler.file, handler.qualified_name)].append(line)
        except Exception as exc:                        # an analysis from before this version: the code alone still answers
            logger.info("No route facts for %s: %s", self._folder.name, type(exc).__name__)
        return {k: list(dict.fromkeys(v))[:4] for k, v in found.items()}


def _describe(name: str, node: ast.AST, file: str = "", brief: bool = False) -> str:
    if isinstance(node, ast.ClassDef):
        return f"class {name}"
    said, facts = first_line(node), [] if brief else function_facts(node)
    return _masked(f"{'Function ' if file else ''}{name}(){' in ' + file if file else ''}" + (f' "{said}"' if said else "") + (f": {'; '.join(facts)}" if facts else ""))


def _added(row: dict) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=row["chunk_id"], content=row.get("content", ""), metadata=row, semantic_score=0.0, keyword_score=0.0,
                          combined_score=1.0, retrieval_source="definition", rank=0)


def _decorators(path: str, text: str) -> dict[int, int]:
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return {}
        return {n.lineno: min(d.lineno for d in n.decorator_list) for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.decorator_list}
    lines, out = text.split("\n"), {}
    for i, line in enumerate(lines):                    # other languages: annotations written on their own lines above
        if not line.lstrip().startswith("@") and i and lines[i - 1].lstrip().startswith("@"):
            j = i
            while j and lines[j - 1].lstrip().startswith("@"):
                j -= 1
            out[i + 1] = j + 1
    return out
