"""
parsing/extractors/context.py — the read-only repository view every extractor works on.

The one hard question all source extractors share is **"what library object is this receiver?"**
``client.get("/x")`` is an HTTP request, a cache read, a route or a dict lookup depending on what
``client`` is.  :meth:`RepoContext.origin` answers it by following evidence only:

    import binding -> constructor the variable was assigned from -> declared type -> the same in another file

and returns a dotted library path such as ``httpx.AsyncClient`` or ``sqlalchemy.create_engine.connect``.
When nothing explains the receiver it returns ``None``; extractors must then not claim the library.

Reused from Phase 1B: ``SymbolIndex`` (symbol ids) and, for Python, ``Resolver`` import bindings and
re-export following, so there is a single interpretation of Python imports in the code base.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Callable, Iterable, Optional

from parsing import ParsedFile
from parsing.extractors.facts import Expr, FileFacts, collect_facts, iter_scopes
from parsing.extractors.models import Finding, SourceRef
from parsing.extractors.policy import confidence
from parsing.extractors.redaction import redact_text
from parsing.symbol_resolver import PY_BUILTINS, Resolver
from parsing.symbols import Symbol

MAX_SOURCE_BYTES = 500_000       # same limit as ingestion (config.MAX_FILE_SIZE_BYTES)
MAX_CONFIG_BYTES = 300_000
MAX_TRACE = 10                   # hops when following variables / files / re-exports

_TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "testing", "testdata"}
_EXAMPLE_DIRS = {"example", "examples", "sample", "samples", "demo", "demos", "docs", "doc", "benchmarks", "benchmark"}


@dataclasses.dataclass(frozen=True)
class Origin:
    """Where an expression comes from.

    ``path``  library path (``httpx.AsyncClient.get``) or ``@<file>::<name>[.member]`` for something
              defined in this repository.
    ``how``   ``import`` (traced through imports/constructors) or ``type`` (only a declared type was found).
    ``call``  the innermost constructor/factory call on the way (its arguments hold prefix/baseURL ...),
              and ``file`` the file it is written in.  ``(file, call.start)`` identifies an object.
    """
    path: str
    how: str = "import"
    call: Optional[Expr] = None
    file: str = ""
    targs: str = ""                         # generic arguments of a declared type: "User, Long"
    alts: tuple[str, ...] = ()              # Java wildcard imports: other possible paths

    def extend(self, parts: list[str]) -> "Origin":
        if not parts:
            return self
        tail = "." + ".".join(parts)
        return dataclasses.replace(self, path=self.path + tail, alts=tuple(a + tail for a in self.alts))

    def under(self, *prefixes: str) -> bool:
        """True if the path equals or is inside one of the dotted ``prefixes``."""
        return any(p == x or p.startswith(x + ".") for x in prefixes for p in (self.path, *self.alts))

    def after(self, prefix: str) -> Optional[str]:
        """The part of the path behind ``prefix`` ("" if equal), or None."""
        for p in (self.path, *self.alts):
            if p == prefix:
                return ""
            if p.startswith(prefix + "."):
                return p[len(prefix) + 1:]
        return None

    @property
    def local(self) -> Optional[tuple[str, str]]:
        """``(file, dotted name)`` when the origin is a definition in this repository."""
        return tuple(self.path[1:].split("::", 1)) if self.path.startswith("@") and "::" in self.path else None  # npm scopes also start with "@"

    @property
    def key(self) -> Optional[tuple[str, int]]:
        return (self.file, self.call.start) if self.call is not None else None


@dataclasses.dataclass
class Text:
    """What is statically known about a string expression."""
    value: Optional[str]                    # text, with ``{}`` for run-time parts; None if nothing is known
    static: bool                            # True: ``value`` is the complete literal
    env: list[str] = dataclasses.field(default_factory=list)    # names of environment variables involved


def path_context(path: str) -> str:
    """``application``, ``test`` or ``example``, judged by directory and file name only."""
    parts = {p.lower() for p in PurePosixPath(path).parts[:-1]}
    name = PurePosixPath(path).name.lower()
    return ("test" if parts & _TEST_DIRS or re.match(r"(test_|conftest)|.*(_test|\.test|\.spec)\.\w+$|.*tests?\.java$", name)
            else "example" if parts & _EXAMPLE_DIRS else "application")


class RepoContext:
    def __init__(self, parsed_files: list[ParsedFile], read: Callable[[str], Optional[str]], inventory: list[str], package_dirs: Iterable[str] = ()):
        """
        Args:
            parsed_files: Phase 1B output (symbols, Python imports).
            read:         ``path -> text`` for any ingested file (None when unreadable).
            inventory:    every ingested path, code and configuration alike.
            package_dirs: see ``symbol_resolver.package_dirs_of``.
        """
        self.files = {pf.file_path: pf for pf in parsed_files}
        self.resolver = Resolver(sorted(parsed_files, key=lambda p: p.file_path), package_dirs)
        self.index = self.resolver.index
        self._read = read
        self.inventory = sorted(inventory)
        self.warnings: list[dict] = []
        self.facts: dict[str, FileFacts] = {}
        self._lines: dict[str, list[str]] = {}
        self._origin_memo: dict[tuple[str, int], Optional[Origin]] = {}
        self._dirs: dict[str, list[str]] = defaultdict(list)
        self._class_files: dict[str, list[str]] = defaultdict(list)
        self.go_modules: dict[str, str] = {}              # module path -> directory of its go.mod
        self.unsupported_languages: dict[str, int] = defaultdict(int)

    # ------------------------------------------------------------------ loading
    def load_sources(self) -> None:
        """Walk every parsed source file once.  A file that fails is reported and skipped."""
        for p in self.inventory:
            if PurePosixPath(p).name == "go.mod":
                m = re.search(r"^module\s+(\S+)", self.text(p) or "", re.M)
                if m:
                    parent = str(PurePosixPath(p).parent)
                    self.go_modules[m.group(1)] = "" if parent == "." else parent
        for path, pf in sorted(self.files.items()):
            text = self.text(path, MAX_SOURCE_BYTES)
            if text is None:
                continue
            try:
                f = collect_facts(path, pf.language, text)
            except Exception as exc:                       # noqa: BLE001 — one bad file must not stop the rest
                self.warn("source_walk_failed", path, type(exc).__name__)
                continue
            if f is None:
                self.unsupported_languages[pf.language] += 1
                continue
            if f.truncated:
                self.warn("file_truncated", path, "syntax tree larger than the node limit; later code was not inspected")
            self.facts[path] = f
            self._dirs[str(PurePosixPath(path).parent)].append(path)
            for c in f.classes:
                self._class_files[c.name].append(path)

    def text(self, path: str, limit: int = MAX_CONFIG_BYTES) -> Optional[str]:
        text = self._read(path)
        if text is None:
            self.warn("unreadable", path, "file listed in the manifest but missing on disk")
            return None
        if len(text) > limit:
            self.warn("file_too_large", path, f"{len(text)} characters > {limit}; skipped")
            return None
        if path not in self._lines:
            self._lines[path] = text.splitlines()
        return text

    def warn(self, kind: str, path: str, detail: str) -> None:
        w = {"kind": kind, "file": path, "detail": redact_text(detail)}
        if w not in self.warnings:
            self.warnings.append(w)

    # ------------------------------------------------------------------ symbols
    def symbol_at(self, path: str, line: int) -> Optional[Symbol]:
        """Innermost Phase 1B function/method whose lines contain ``line``."""
        best = None
        for s in self.index.by_file.get(path, []):
            if s.start_line <= line <= s.end_line and (best is None or s.end_line - s.start_line < best.end_line - best.start_line):
                best = s
        return best

    def symbol_named(self, path: str, dotted: str) -> Optional[str]:
        """Symbol id for ``name`` or ``Class.name`` defined in ``path`` (Go: in any file of the package)."""
        for p in [path] + (self._dirs[str(PurePosixPath(path).parent)] if path.endswith(".go") else []):
            sid = f"{p}::{dotted}"
            if sid in self.index.symbols:
                return sid
        return None

    def class_def(self, origin: Optional[Origin]):
        """``(file, ClassFact)`` when ``origin`` is a class of this repository."""
        if origin is None or origin.local is None:
            return None
        file, name = origin.local
        c = next((c for c in self.facts[file].classes if c.name == name), None) if file in self.facts else None
        return (file, c) if c else None

    # ------------------------------------------------------------------ findings
    def ref(self, path: str, start: int, end: Optional[int] = None, symbol: Optional[str] = None) -> SourceRef:
        sid = symbol
        if sid is None:
            s = self.symbol_at(path, start)
            sid = s.symbol_id if s else None
        return SourceRef(path, start, end or start, sid, path_context(path))

    def span(self, path: str, start: int, end: int) -> dict:
        """Pointer to source lines plus a hash of their redacted text (the text itself is never stored)."""
        lines = self._lines.get(path, [])[start - 1:end]
        text = redact_text("\n".join(x.strip() for x in lines))
        return {"file": path, "start_line": start, "end_line": end, "snippet_hash": hashlib.sha256(text.encode()).hexdigest()[:16]}

    def finding(self, category: str, subtype: str, name: str, technology: Optional[str], path: str, start: int, end: int,
                observation: str, rule: str, /, *, provenance: str = "ast", resolution: str = "resolved",
                symbol: Optional[str] = None, **attributes) -> Finding:
        """Build a finding.  Leading parameters are positional-only so ``path=``/``name=`` can be attributes."""
        return Finding(category=category, subtype=subtype, name=name, technology=technology,
                       source=self.ref(path, start, end, symbol), observation=observation, rule=rule,
                       confidence=confidence(rule), provenance=provenance, resolution=resolution,
                       attributes=attributes, evidence=[self.span(path, start, end)])

    # ------------------------------------------------------------------ origins
    def origin(self, e: Optional[Expr], path: str, hops: int = 0) -> Optional[Origin]:
        """Trace an expression to a library or repository definition (None = unknown)."""
        if e is None or hops > MAX_TRACE:
            return None
        memo = (path, id(e))
        if memo in self._origin_memo:
            return self._origin_memo[memo]
        self._origin_memo[memo] = None                    # cycle guard: x = x.y
        self._origin_memo[memo] = out = self._origin(e, path, hops)
        return out

    def receiver(self, call: Expr) -> Optional[Expr]:
        """The object a method is called on: ``a.b`` for ``a.b.c()``; None for a bare call."""
        c = call.callee
        if c is None or c.kind != "name":
            return None
        if len(c.parts) == 1:
            return c.base
        key = "_recv"
        if not hasattr(call, key):
            setattr(call, key, dataclasses.replace(c, parts=c.parts[:-1]))
        return getattr(call, key)

    def _origin(self, e: Expr, path: str, hops: int) -> Optional[Origin]:
        f = self.facts[path]
        if e.kind == "call":
            o = self.origin(e.callee, path, hops + 1)
            if o is not None and o.local is not None:
                o = self._returned(o, hops) or o          # conn = get_connection()
                if o.local is None:
                    return o
            return dataclasses.replace(o, call=e, file=path) if o else None
        if e.kind == "other" and e.value == "or":         # a || b
            return self.origin(e.args[0], path, hops + 1) or self.origin(e.args[1], path, hops + 1)
        if e.kind != "name":
            return None
        if e.base is not None:
            o = self.origin(e.base, path, hops + 1)
            return o.extend(e.parts) if o else None
        parts = e.parts
        for k in range(len(parts), 0, -1):                # longest bound prefix: self.client.get -> self.client
            o = self._bound(f, ".".join(parts[:k]), e.scope, e.start, hops)
            if o is not None:
                return o.extend(parts[k:])
            if o is None and self._is_bound(f, ".".join(parts[:k]), e.scope):
                return None                               # a variable we know nothing about shadows imports
        o = self._imported(f, parts, hops)
        if o is not None:
            return o
        return self._defined(f, parts)

    def _returned(self, fn: Origin, hops: int) -> Optional[Origin]:
        """Library origin of what a repository function returns or yields (``@contextmanager`` helpers included).

        Only when every non-null return resolves to the same origin; one unknown return makes the result unknown.
        """
        file, dotted = fn.local
        cls, _, name = dotted.rpartition(".")
        if file not in self.facts or "." in cls or hops > MAX_TRACE:
            return None
        scopes = [s for s in self.facts[file].scopes if s.name == name and s.cls == cls and s.returns]
        if len(scopes) != 1:
            return None
        found = [self.origin(r, file, hops + 1) for r in scopes[0].returns if r.kind != "null"]
        paths = {o.path if o else None for o in found}
        return found[0] if len(paths) == 1 and None not in paths and found[0].local is None else None

    def _is_bound(self, f: FileFacts, name: str, scope: int) -> bool:
        return any(name in s.values or name in s.types for s in iter_scopes(f, scope))

    def _bound(self, f: FileFacts, name: str, scope: int, at: int, hops: int) -> Optional[Origin]:
        """Origin of a variable from its assignments or declared type (innermost scope wins)."""
        for s in iter_scopes(f, scope):
            if name in s.values:
                # A name re-used in its own initialiser (r = r.group()) must look at the earlier binding.
                values = [v for v in s.values[name] if v.kind != "null" and not (v.start <= at < v.end)]
                found = {o.path: o for o in (self.origin(v, f.path, hops + 1) for v in values) if o}
                if len(found) == 1:
                    return next(iter(found.values()))
                if len(found) > 1:
                    return None                           # conflicting evidence: do not choose
            if name in s.types:
                return self.type_origin(s.types[name], f.path)
            if name in s.values:
                return None
        head, _, rest = name.partition(".")
        owner = next((s for s in iter_scopes(f, scope) if s.cls or head in s.types), None)
        if head in ("self", "this", "cls") and rest and owner is not None:
            return self._attribute(f, owner.cls, name, rest, hops)
        if f.language == "Java" and owner is not None and not rest:
            return self._attribute(f, owner.cls, name, name, hops)        # fields are used without `this.`
        if f.language == "Go" and rest and "." not in rest:               # s.db -> field of the receiver struct
            t = next((s.types[head] for s in iter_scopes(f, scope) if head in s.types), None)
            for p in self._dirs[str(PurePosixPath(f.path).parent)] if t else []:
                for c in self.facts[p].classes:
                    if c.name == t and rest in c.fields:
                        return self.type_origin(c.fields[rest], p)
        return None

    def _attribute(self, f: FileFacts, cls: str, target: str, attr: str, hops: int) -> Optional[Origin]:
        """``self.x`` / ``this.x``: every assignment in the class must agree; else the declared field type."""
        values = [v for t, v, sc in f.assigned if t == target and f.scopes[sc].cls == cls and v.kind != "null"]
        fact = next((c for c in f.classes if c.name == cls), None)
        if fact and attr in fact.body and fact.body[attr].kind != "null":
            values.append(fact.body[attr])
        found = {o.path: o for o in (self.origin(v, f.path, hops + 1) for v in values) if o}
        if len(found) == 1:
            return next(iter(found.values()))
        if not found and fact and attr in fact.fields:
            return self.type_origin(fact.fields[attr], f.path)
        if not values and f"{f.path}::{cls}.{attr}" in self.index.symbols:
            return Origin(f"@{f.path}::{cls}.{attr}")         # a method of the same class: self._connect
        return None

    def type_origin(self, text: str, path: str) -> Optional[Origin]:
        """Origin of a declared type: ``Optional[Session]``, ``Repository<User>``, ``*gorm.DB``, ``chi.Router``."""
        t = text.strip().strip("\"'").lstrip("*&[]").strip()
        m = re.fullmatch(r"(?:typing\.)?(?:Optional|Annotated)\[([^,\]]+(?:\[.*\])?).*\]", t)
        if m:
            t = m.group(1).strip()
        opts = [x.strip() for x in t.split("|") if x.strip() not in ("None", "null", "undefined", "")] if "<" not in t else [t]
        if len(opts) != 1:
            return None
        m = re.match(r"^([\w.$:]+)\s*(?:[<\[](.*)[>\]])?$", opts[0])
        if not m:
            return None
        f = self.facts[path]
        parts = m.group(1).replace("::", ".").split(".")
        o = self._imported(f, parts, 0) or self._defined(f, parts)
        return dataclasses.replace(o, how="type", targs=m.group(2) or "", call=None) if o else None

    # -- imports
    def _imported(self, f: FileFacts, parts: list[str], hops: int) -> Optional[Origin]:
        if f.language == "Python":
            return self._imported_py(f, parts, hops)
        root, rest = parts[0], parts[1:]
        if root in f.imports:
            mod, member = f.imports[root]
            if f.language in ("JavaScript", "TypeScript"):
                target = self.js_module(f.path, mod)
                if target is not None:
                    return self._js_export(target, member, rest, hops)
                if mod.startswith("."):
                    return None
                return Origin(".".join([mod.removeprefix("node:")] + ([] if member in (None, "default") else [member]) + rest))
            if f.language == "Go":
                o = self._go_package(mod, rest)
                return o or Origin(".".join([mod] + rest))
            return Origin(".".join([mod] + ([member] if member else []) + rest))
        if f.language == "Java" and root[:1].isupper() and not self._class_files.get(root):
            wild = [m for m, mem in f.imports.values() if mem == "*"]
            if wild:
                return Origin(".".join([wild[0], *parts]), alts=tuple(".".join([w, *parts]) for w in wild[1:]))
        if f.language == "Rust" and rest and root.islower() and root not in ("self", "crate", "super"):
            return Origin(".".join(parts))                # fully qualified crate path: reqwest::get
        return None

    def _imported_py(self, f: FileFacts, parts: list[str], hops: int) -> Optional[Origin]:
        b = self.resolver.bindings(f.path)
        root, rest = parts[0], parts[1:]
        if root in b.members:
            mb = b.members[root]
            if mb.external:
                return Origin(".".join([mb.module, mb.member] + rest))
            hit = self.resolver.resolve_member_binding(mb)
            if hit is None:
                return None
            kind, val = hit
            if kind == "function":
                return Origin(f"@{val.file_path}::{val.name}").extend(rest)
            if kind == "class":
                return Origin(f"@{val[0]}::{val[1]}").extend(rest)
            if kind == "module" and rest:
                return self._py_module_member(val, rest, hops)
            if kind == "unknown":
                return self._py_module_member(mb.files, [mb.member] + rest, hops)
            return None
        if root in b.modules:
            mod = b.modules[root]
            if mod.external:
                return Origin(".".join([mod.dotted] + rest))
            for k in range(len(rest), 0, -1):              # import app.db; app.db.session
                files = self.resolver.modules.lookup(".".join([mod.dotted] + rest[:k - 1]))
                if files:
                    return self._py_module_member(files, rest[k - 1:], hops)
            return None
        stars = [i.module for i in self.files[f.path].imports if i.imported_items == ["*"] and not self.resolver.modules.lookup(i.module)
                 and not i.module.startswith(".")]
        if len(stars) == 1 and not self._defined(f, parts) and root not in PY_BUILTINS:
            return Origin(".".join([stars[0]] + parts))    # from tkinter import *  -> the only possible source
        return None

    def _py_module_member(self, files: list[str], parts: list[str], hops: int) -> Optional[Origin]:
        """A name at module level of another repo file: variable, function, class or re-export."""
        if len(files) != 1 or files[0] not in self.facts or hops > MAX_TRACE:
            return None
        f = self.facts[files[0]]
        o = self._bound(f, parts[0], 0, -1, hops + 1)
        if o is not None:
            return o.extend(parts[1:])
        hit = self._defined(f, parts)
        return hit or self._imported_py(f, parts, hops + 1)

    def js_module(self, importer: str, spec: str) -> Optional[str]:
        """Repo file for a RELATIVE JS/TS import (path aliases such as ``@/x`` are not resolved)."""
        if not spec.startswith("."):
            return None
        parts = list(PurePosixPath(importer).parts[:-1])
        for seg in spec.split("/"):
            if seg == "..":
                if not parts:
                    return None
                parts.pop()
            elif seg not in (".", ""):
                parts.append(seg)
        base = "/".join(parts)
        stem = re.sub(r"\.(js|jsx|mjs|cjs)$", "", base)
        for cand in [base] + [f"{s}{x}" for s in (stem, base) for x in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")] + \
                    [f"{base}/index{x}" for x in (".ts", ".tsx", ".js", ".jsx")]:
            if cand in self.facts:
                return cand
        return None

    def _js_export(self, file: str, member: Optional[str], rest: list[str], hops: int) -> Optional[Origin]:
        f = self.facts[file]
        if member is None or (member == "default" and rest and "default" not in f.exports):
            if not rest:
                return None
            member, rest = rest[0], rest[1:]
        e = f.exports.get(member)
        if e is None or hops > MAX_TRACE:
            return None
        if e.kind == "dict" and rest and e.get(rest[0]) is not None:      # module.exports = { getUsers }
            e, rest = e.get(rest[0]), rest[1:]
        o = self.origin(e, file, hops + 1)
        if o is None and e.kind == "func":                                # exports.getUsers = (req, res) => ...
            o = Origin(f"@{file}::{member}")
        return o.extend(rest) if o else None

    def _go_package(self, import_path: str, rest: list[str]) -> Optional[Origin]:
        """Symbol of a package inside this repo.

        The module path must come from a ``go.mod``: a directory that merely has the same last segment as a
        library (``gin/`` vs ``github.com/gin-gonic/gin``) is not that library.
        """
        if not rest:
            return None
        for module, root in self.go_modules.items():
            if import_path != module and not import_path.startswith(module + "/"):
                continue
            d = "/".join(x for x in (root, import_path[len(module) + 1:]) if x) or "."
            if d in self._dirs and any(p.endswith(".go") for p in self._dirs[d]):
                for p in self._dirs[d]:
                    o = self._bound(self.facts[p], rest[0], 0, -1, 1) or self._defined(self.facts[p], rest[:1])
                    if o:
                        return o.extend(rest[1:])
                return Origin(f"@{self._dirs[d][0]}::{rest[0]}").extend(rest[1:])
        return None

    # -- definitions
    def _defined(self, f: FileFacts, parts: list[str]) -> Optional[Origin]:
        """A function/class of the same file (Go: package; Java: unique class in the repo) or a JS global."""
        root = parts[0]
        paths = [f.path] + ([p for p in self._dirs[str(PurePosixPath(f.path).parent)] if p != f.path] if f.language == "Go" else [])
        for p in paths:
            if root in self.index.module_funcs.get(p, {}) or any(c.name == root for c in self.facts[p].classes):
                return Origin(f"@{p}::{root}").extend(parts[1:])
            if p != f.path and self._is_bound(self.facts[p], root, 0):      # Go package-level variable in a sibling file
                o = self._bound(self.facts[p], root, 0, -1, 1)
                return o.extend(parts[1:]) if o else None
        if f.language == "Java" and len(self._class_files.get(root, [])) == 1:
            return Origin(f"@{self._class_files[root][0]}::{root}").extend(parts[1:])
        if f.language in ("JavaScript", "TypeScript") and root in ("fetch", "process", "window", "globalThis"):
            parts = parts[1:] if root in ("window", "globalThis") and len(parts) > 1 else parts
            return Origin("global." + ".".join(parts))
        return None

    # ------------------------------------------------------------------ strings
    def env_name(self, e: Optional[Expr], path: str) -> Optional[str]:
        """Environment variable read by this expression (name only; values/defaults are never returned)."""
        if e is None:
            return None
        if e.kind == "other" and e.value == "or":
            return self.env_name(e.args[0], path)
        chain = e.chain
        m = re.fullmatch(r"(?:process\.env|import\.meta\.env)\.\[?(\w+)\]?", chain) if e.kind == "name" else None
        if m:
            return m.group(1)
        m = re.fullmatch(r"(?:os\.)?environ\.\[(\w+)\]", chain) if e.kind == "name" else None
        if m:
            return m.group(1)
        if e.kind == "call" and re.fullmatch(r"(os\.)?getenv|(os\.)?environ\.get|os\.(Getenv|LookupEnv)|System\.getenv|(std\.)?env\.var|config|env(\.\w+)?", chain):
            if chain in ("config",) and not (self.origin(e.callee, path) or Origin("")).under("decouple"):
                return None
            return e.args[0].value if e.args and e.args[0].kind == "str" else None
        return None

    def string(self, e: Optional[Expr], path: str, hops: int = 0) -> Text:
        """Statically known text of an expression; follows single-assignment constants, never guesses."""
        if e is None or hops > 6:
            return Text(None, False)
        env = self.env_name(e, path)
        if env:
            return Text(None, False, [env])
        if e.kind == "str":
            return Text(e.value, True)
        if e.kind == "tmpl":
            subs = [self.string(a, path, hops + 1) for a in e.args]
            if e.flavour == "concat":                      # rebuild from the two operands
                vals = [s.value if s.value is not None else "{}" for s in subs]
                return Text("".join(vals), all(s.static for s in subs), [n for s in subs for n in s.env])
            out, static, names = e.value, bool(e.args), []
            pieces = out.split("{}")
            if len(pieces) == len(subs) + 1:
                out = pieces[0]
                for s, tail in zip(subs, pieces[1:]):
                    out += (s.value if s.value is not None else "{}") + tail
                static = all(s.static for s in subs)
                names = [n for s in subs for n in s.env]
            else:
                static = False
            return Text(out, static, names)
        if e.kind == "other" and e.value == "or":
            parts = [self.string(a, path, hops + 1) for a in e.args]
            return Text(None, False, [n for p in parts for n in p.env])
        if e.kind == "call" and e.name in ("Sprintf", "format") and (e.args or e.callee.base is not None):
            fmt = e.args[0] if e.name == "Sprintf" or (e.args and e.callee.base is None) else e.callee.base
            if fmt is not None and fmt.kind in ("str", "tmpl"):
                return Text(re.sub(r"%[+#]?[svdqtfx]|\{[\w.]*\}", "{}", fmt.value), False)
        if e.kind == "call" and e.chain in ("URI.create", "URL", "url.Parse", "str", "String", "text") and e.args:
            return self.string(e.args[0], path, hops + 1)
        if e.kind == "name" and e.base is None:
            v, where = self._constant(e, path)
            if v is not None and v is not e:
                return self.string(v, where, hops + 1)
        return Text(None, False)

    def _constant(self, e: Expr, path: str) -> tuple[Optional[Expr], str]:
        """The single value bound to a name, here or (Python/JS) in the repo module it is imported from."""
        f = self.facts[path]
        name = ".".join(e.parts)
        for s in iter_scopes(f, e.scope):
            if name in s.values:
                return (s.values[name][0], path) if len(s.values[name]) == 1 else (None, path)
            if name in s.types:
                return None, path
        if e.parts[0] in ("self", "this") and len(e.parts) == 2:
            cls = next((s.cls for s in iter_scopes(f, e.scope) if s.cls), "")
            vals = [v for t, v, sc in f.assigned if t == name and f.scopes[sc].cls == cls]
            fact = next((c for c in f.classes if c.name == cls), None)
            if fact and e.parts[1] in fact.body:
                vals.append(fact.body[e.parts[1]])
            return (vals[0], path) if len(vals) == 1 else (None, path)
        if f.language == "Java" and len(e.parts) == 1:
            vals = [c.body[name] for c in f.classes if name in c.body]
            return (vals[0], path) if len(vals) == 1 else (None, path)
        if len(e.parts) == 1 and f.language == "Python":
            mb = self.resolver.bindings(path).members.get(name)
            if mb is not None and len(mb.files) == 1 and mb.files[0] in self.facts:
                vals = self.facts[mb.files[0]].scopes[0].values.get(mb.member, [])
                return (vals[0], mb.files[0]) if len(vals) == 1 else (None, path)
        if len(e.parts) == 1 and name in f.imports:
            target = self.js_module(path, f.imports[name][0]) if f.language in ("JavaScript", "TypeScript") else None
            if target:
                vals = self.facts[target].scopes[0].values.get(f.imports[name][1] or "", [])
                return (vals[0], target) if len(vals) == 1 else (None, path)
        return None, path

    # ------------------------------------------------------------------ functions
    def function_ref(self, e: Optional[Expr], path: str) -> Optional[str]:
        """Phase 1B symbol id of the function an expression names, or None."""
        o = self.origin(e, path)
        if o is None or o.local is None:
            return None
        return self.symbol_named(*o.local)

