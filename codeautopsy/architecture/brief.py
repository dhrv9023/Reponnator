"""
architecture/brief.py — the repository Overview: what it is, what it is built with, where to start reading, how it works.

A briefing, not a report.  Everything is selected from what the analysis already holds (RepoBlueprint, manifest, README, import
map); no model is called and nothing is analysed again.  Every line keeps a source a reader can open, and says how it is known:

established  a rule over source or configuration found it
documented   the README or the repository description says it; not proof that the code does it
inferred     a naming or layout convention suggests it; it can be wrong

A section without evidence is empty, never filled with a guess.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Optional

from architecture import keyfiles
from architecture.guide import _kind_of
from architecture.overview import _NOT_PROSE, _README, technologies
from architecture.support import HELPER_DIRS, Index, clean, plural
from parsing.extractors.redaction import redact_text

MAX_FILES = 10
MAX_README_CHARS = 480
TRACE_DEPTH = 4

_GROUPS = [("Languages", ("Language",)), ("Frameworks and runtimes", ("Backend framework", "Frontend framework", "Runtime", "Application server")),
           ("Data stores", ("Database", "Storage", "Messaging")), ("Services and infrastructure", ("External service", "Infrastructure"))]
_BASIS = {"declared": "declared", "imported": "imported", "initialized": "set up in code", "operation": "used in code", "configured": "configured", "unknown": "found", "files": ""}
_TEST_FILE = re.compile(r"(^|/)(tests?|conftest|setup)\.py$|(^|/)test_[^/]*$|[._]test\.[^/]*$|(^|/)(tests?|__tests__)/", re.I)
_TOOL_CONFIG = re.compile(r"\.config\.[cm]?[jt]s$|(^|/)docs?/|(^|/)\.", re.I)
_AUTH = re.compile(r"^(auth|authentication|authn|authz|login|oauth|jwt|security|permissions?)$", re.I)
_AUTH_ROUTE = re.compile(r"(^|[/ ])(auth|login|signin|sign-in|logout|oauth)\b", re.I)
_SETTINGS = re.compile(r"(^|/)(settings|config|configuration)\.(py|ts|js|mjs|rb|go|php)$|(^|/)settings/(base|__init__)\.py$", re.I)
_GENERATED_NAME = re.compile(r"^(_|lambda_line_|anonymous|<)")
_START_NAMES = ("main", "index", "app", "server", "manage", "cli", "__main__", "wsgi", "asgi")
_STARTS = {"application_init": "Starts the application", "ui_mount": "Mounts the user interface", "main_module": "Runs directly as a script", "cli_command": "Runs as a command"}


# -- text the repository says about itself -----------------------------------------------------------------------------------------
def _plain(markdown: str) -> str:
    """Markdown prose without its link, emphasis and code marks."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
    text = re.sub(r"\[([^\]]+)\](\([^)]*\)|\[[^\]]*\])", r"\1", text)
    text = re.sub(r"`([^`]+)_?`_?", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)).strip()


def _shorten(text: str, limit: int) -> str:
    """Whole sentences up to ``limit``; a hard cut only when the first sentence alone is longer."""
    if len(text) <= limit:
        return text
    end = max((m.end() for m in re.finditer(r"[.!?](?=\s)", text[:limit])), default=0)
    return text[:end] if end >= 40 else text[:limit].rsplit(" ", 1)[0] + "…"


def _readme(ix: Index, folder: Path) -> tuple[Optional[str], str]:
    name = next((p for p in sorted(ix.files) if "/" not in p and _README.match(p)), None)
    if name is None:
        return None, ""
    root = (folder / "files").resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None, ""
    return name, target.read_text(encoding="utf-8", errors="replace")


def _readme_paragraph(text: str) -> Optional[tuple[str, int, int]]:
    """(text, first line, last line) of the first prose paragraph.  Badges, headings, lists, code, HTML and taglines are skipped."""
    lines, fenced, start, para = text.split("\n")[:200], False, 0, []
    for n, line in enumerate([*lines, ""], 1):
        fence = line.lstrip().startswith(("```", "~~~"))
        if not (fence or fenced or _NOT_PROSE.match(line) or line.lstrip().startswith("..")):
            start = start or n
            para.append(line.strip())
            continue
        found = _plain(" ".join(para))
        if len(found) >= 40:
            return _shorten(clean(redact_text(found), 4000), MAX_README_CHARS), start, start + len(para) - 1
        start, para, fenced = 0, [], fenced != fence
    return None


def _about(ix: Index, folder: Path, readme: tuple[Optional[str], str]) -> dict[str, Any]:
    name, text = readme
    try:
        repo = json.loads((folder / "manifest.json").read_text(encoding="utf-8")).get("repo") or {}
    except (OSError, ValueError, AttributeError):
        repo = {}
    description = clean(redact_text(str(repo.get("description") or "")), 300) or None
    found = _readme_paragraph(text) if name else None
    quote = {"text": found[0], "source": ix.link(name, found[1], found[2]).model_dump()} if found else None
    return {"description": description, "readme": quote, "code": _code_summary(ix)}


def _code_summary(ix: Index) -> Optional[str]:
    """One or two sentences about the form of the code: counted, not interpreted."""
    src = [f for f in ix.files.values() if f.kind == "source" and f.context == "application"]
    if not src:
        return None
    counted = Counter(f.language for f in src).most_common(2)
    langs = [l for i, (l, n) in enumerate(counted) if i == 0 or n * 10 >= len(src)]
    traits = {t.name for c in ix.bp.components for t in c.traits}
    forms = [w for t, w in (("ui", "a user interface"), ("http_api", "HTTP routes"), ("worker", "background workers"), ("cli", "a command-line interface")) if t in traits]
    out = f"The code is {plural(len(src), 'source file')}, mainly {' and '.join(langs)}"
    return out + (f", with {', '.join(forms[:-1])}{' and ' if len(forms) > 1 else ''}{forms[-1]}." if forms else ".")


# -- technology stack ---------------------------------------------------------------------------------------------------------------
def _imported_libraries(ix: Index, folder: Path) -> list[dict[str, Any]]:
    """Third-party packages the source imports, for a repository without a dependency manifest.  Most widely imported first."""
    try:
        edges = json.loads((folder / "parsed" / "dependency_map.json").read_text(encoding="utf-8")).get("edges", [])
    except (OSError, ValueError, AttributeError):
        return []
    local = {part for p in ix.files for part in PurePosixPath(p).with_suffix("").parts}
    where: dict[str, dict[str, int]] = defaultdict(dict)
    for e in edges:
        path = e.get("from_file")
        module = str(e.get("to_module") or "")
        if e.get("dependency_type") != "third_party" or path not in ix.files or ix.files[path].context != "application" or _TEST_FILE.search(path):
            continue
        name = module.split(".")[0] if ix.files[path].language == "Python" else "/".join(module.split("/")[:2 if module.startswith("@") else 1])
        if name and name not in local and name not in sys.stdlib_module_names and not name.startswith((".", "node:", "@/", "~")):
            where[name].setdefault(path, int(e.get("line_number") or 1))
    ranked = sorted(where.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))[:6]
    return [{"name": clean(n, 60), "basis": f"imported in {plural(len(files), 'file')}", "source": ix.link(*min(files.items())).model_dump()} for n, files in ranked]


def _in_helpers(sources: Iterable[dict[str, Any]]) -> bool:
    files = [s["file"] for s in sources]
    return bool(files) and all(HELPER_DIRS.search(f) for f in files)


def _app_operations(ix: Index) -> list[tuple[Any, list]]:
    """(data store, evidence of its operations) where application code, not only a helper script, performs them."""
    out = []
    for d in ix.bp.data_stores:
        refs = [ix.bp.evidence[i] for i in d.usage.operation if i in ix.bp.evidence]
        refs = [e for e in refs if ix.is_application(e.file) and not HELPER_DIRS.search(e.file) and not _TEST_FILE.search(e.file)]
        if refs:
            out.append((d, refs))
    return out


def _stack(ix: Index, folder: Path) -> dict[str, Any]:
    items = technologies(ix)["items"]
    grouped = {c for _, cats in _GROUPS for c in cats}

    def row(t: dict[str, Any]) -> dict[str, Any]:
        return {"name": t["name"], "basis": "used in scripts" if t["level"] in ("operation", "initialized") and _in_helpers(t["where"]) else _BASIS.get(t["level"], "found"), "source": t["where"][0] if t["where"] else None}
    groups = []
    for title, cats in _GROUPS:
        chosen = [t for t in items if t["category"] in cats]
        if title == "Languages":
            chosen.sort(key=lambda t: -ix.bp.inventory.languages.get(t["name"], 0))
        else:
            chosen.sort(key=lambda t: -t["rank"])
        if chosen:
            groups.append({"title": title, "items": [row(t) for t in chosen[:6]]})
    if not ix.bp.inventory.dependencies:
        libraries = _imported_libraries(ix, folder)
        if libraries:
            groups.insert(1, {"title": "Libraries", "items": libraries})
    return {"groups": groups, "more": [row(t) for t in items if t["category"] not in grouped][:12]}


# -- where to start reading ------------------------------------------------------------------------------------------------------------
class _Picker:
    """Collects files in reading order.  One file appears once, under the first role that finds it."""

    def __init__(self, ix: Index, readme: str = ""):
        self.ix = ix
        self.rows: list[dict[str, Any]] = []
        self.taken: set[str] = set()
        self.names: dict[str, list[str]] = defaultdict(list)
        words = set(re.findall(r"\w+", readme))

        def telling(s) -> tuple:
            """Named like the file, then named in the README, then classes, then as written."""
            return (s.name.lower() != PurePosixPath(s.file).stem.lower().replace("_", ""), s.name not in words, s.kind != "class", s.start_line)
        for s in sorted(ix.bp.symbols, key=telling):
            if s.parent is None and not _GENERATED_NAME.match(s.name):
                self.names[s.file].append(s.name)

    def usable(self, path: Optional[str]) -> bool:
        f = self.ix.files.get(path or "")
        return f is not None and f.kind == "source" and f.context == "application" and path not in self.taken and not (_TEST_FILE.search(path) or _TOOL_CONFIG.search(path))

    def defines(self, path: str) -> str:
        n = self.names.get(path, [])
        return f"Defines {', '.join(n[:3])}{f' and {len(n) - 3} more' if len(n) > 3 else ''}." if n else ""

    def add(self, path: str, role: str, why: str, basis: str = "established", line: Optional[int] = None) -> None:
        if self.usable(path) and len(self.rows) < MAX_FILES:
            self.taken.add(path)
            self.rows.append({"path": path, "role": role, "why": clean(why, 240), "basis": basis, "source": self.ix.link(path, line, line).model_dump()})


def _start_rank(path: str) -> tuple:
    p = PurePosixPath(path)
    stem = p.stem.lower()
    return (bool(HELPER_DIRS.search(path)), _START_NAMES.index(stem) if stem in _START_NAMES else len(_START_NAMES), len(p.parts), path)


def _routes(ix: Index) -> list:
    return [e for e in ix.bp.entry_points if e.type == "http_route" and e.context != "test" and e.verification == "verified" and e.route]


def _route_label(e) -> str:
    path = (e.route.full_paths or [e.route.path or "/"])[0]
    return clean(f"{e.route.method} {path}" if e.route.method else path, 80)


def _starts(ix: Index, pick: _Picker) -> list:
    """Verified start-up code outside helper folders; one entry per file.  A script deep in the tree is a tool, not the start of the application."""
    seen: dict[str, Any] = {}
    for e in ix.bp.entry_points:
        if e.type in _STARTS and e.verification == "verified" and pick.usable(e.file) and not HELPER_DIRS.search(e.file) \
                and (e.type != "main_module" or e.file.count("/") <= 1 or PurePosixPath(e.file).stem in _START_NAMES):
            seen.setdefault(e.file, e)
    return sorted(seen.values(), key=lambda e: _start_rank(e.file))


def _runnable_by_layout(ix: Index, pick: _Picker) -> list[tuple[str, str]]:
    """Top-level files that import repository code and that nothing imports: usually what a user runs.  An inference from layout."""
    importers: dict[str, set[str]] = defaultdict(set)
    imports: dict[str, list[str]] = defaultdict(list)
    for r in ix.by_type.get("imports", []):
        if r.source.kind == "file" and r.target is not None and r.target.kind == "file" and r.source.id != r.target.id:
            importers[r.target.id].add(r.source.id)
            imports[r.source.id].append(r.target.id)
    return [(p, sorted(imports[p])[0]) for p in sorted(imports) if "/" not in p and pick.usable(p) and not importers[p]]


def _readme_files(ix: Index, pick: _Picker, text: str) -> list[tuple[str, int]]:
    """Application source files the README names, with the README line: shallow ones first, then in order of mention."""
    lines = text.split("\n")
    base = Counter(PurePosixPath(p).name for p in ix.files)
    out = []
    for path in ix.files:
        if not pick.usable(path):
            continue
        name = PurePosixPath(path).name
        needle = path if base[name] > 1 else name
        if len(name) < 5 or name == "__init__.py" and needle != path:
            continue
        pattern = re.compile(rf"(?<![\w.-]){re.escape(needle)}(?![\w-])")
        at = next((n for n, line in enumerate(lines, 1) if pattern.search(line)), None)
        if at:
            out.append((path, at))
    return sorted(out, key=lambda x: (x[0].count("/"), x[1], x[0]))


def _public_modules(ix: Index, pick: _Picker) -> list[tuple[str, str]]:
    """Modules a package's ``__init__.py`` / ``index.ts`` imports from its own folder: what the package offers to its users."""
    inits = sorted((p for p in ix.files if PurePosixPath(p).stem in ("__init__", "index") and pick.usable(p)), key=lambda p: (p.count("/"), p))
    for need, init in [(n, i) for n in (2, 1) for i in inits]:                    # a package that gathers several modules first
        folder = str(PurePosixPath(init).parent)
        mods = {r.target.id for r in ix.by_type.get("imports", []) if r.source.id == init and r.target is not None and r.target.kind == "file" and str(PurePosixPath(r.target.id).parent) == folder}
        if len(mods) >= need:
            classes = Counter(s.file for s in ix.bp.symbols if s.kind == "class" and s.parent is None and not s.name.endswith(("Error", "Exception")))
            return [(init, ""), *((m, init) for m in sorted(mods, key=lambda m: (PurePosixPath(m).stem in ("exc", "exceptions", "errors"), classes[m] == 0, m)))]
    return []


def _loaded_at_start(ix: Index, starts: list[str]) -> list[tuple[str, str]]:
    """Repository files the start-up files import, taking turns between them."""
    queues = [[(r.target.id, s) for r in ix.by_type.get("imports", []) if r.source.id == s and r.target is not None and r.target.kind == "file"] for s in starts]
    return [q[i] for i in range(max(map(len, queues), default=0)) for q in queues if i < len(q)]


def _start_here(ix: Index, readme: tuple[Optional[str], str]) -> list[dict[str, Any]]:
    pick = _Picker(ix, readme[1])
    named = _readme_files(ix, pick, readme[1])
    rows = [r for r in keyfiles.rows(ix) if not HELPER_DIRS.search(r["path"])]
    has = lambda role: [r for r in rows if any(x["role"] == role for x in r["roles"])]                      # noqa: E731
    why = lambda r, role: next(x["why"][0] for x in r["roles"] if x["role"] == role and x["why"])              # noqa: E731

    for e in _starts(ix, pick)[:2]:
        pick.add(e.file, "Entry point", f"{_STARTS[e.type]}. {pick.defines(e.file)}", line=e.line)
    order = [p for p, _ in named]
    likely = sorted(_runnable_by_layout(ix, pick), key=lambda x: (order.index(x[0]) if x[0] in order else len(order), x[0]))
    if not pick.rows:
        for path, target in likely[:1 if _routes(ix) else 3]:
            pick.add(path, "Likely entry point", f"Top-level file that imports {target}; nothing imports it. {pick.defines(path)}", "inferred")
    for r in has("routing")[:1]:
        pick.add(r["path"], "Routing", f"{why(r, 'routing')}. {pick.defines(r['path'])}")

    routes = _routes(ix)
    declared, handlers = defaultdict(list), defaultdict(list)
    for e in routes:
        declared[e.file].append(e)
        handler = ix.symbols.get(e.handler_symbol or "")
        if handler is not None and handler.file != e.file and e.handler_resolution == "established":
            handlers[handler.file].append((e, handler))
    for path, es in sorted(declared.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:1 if handlers else 2]:
        pick.add(path, "Routes", f"Defines {plural(len(es), 'HTTP route')}, for example {_route_label(es[0])}.", line=min(e.line for e in es))
    for path, hs in sorted(handlers.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3]:
        pick.add(path, "Request handlers", f"Handles {plural(len(hs), 'HTTP route')}, for example {_route_label(hs[0][0])} in {hs[0][1].name}.", line=hs[0][1].start_line)

    def models_first(r: dict[str, Any]) -> tuple:
        stem = PurePosixPath(r["path"]).stem.lower()
        return (stem not in ("models", "model", "schema"), not any(x["role"] == "data_model" for x in r["roles"]), "db" not in stem and "database" not in stem, r["path"].count("/"), r["path"])
    data = sorted({r["path"]: r for r in [*has("data_model"), *has("data_access")]}.values(), key=models_first)
    for r in data[:2]:
        models = models_first(r)[0] is False or models_first(r)[1] is False
        systems = sorted(keyfiles._roles(ix).systems.get(r["path"], ()))
        pick.add(r["path"], "Data models" if models else "Database access", f"{pick.defines(r['path'])}" + (f" Works with {', '.join(systems[:2])}." if systems else ""))

    for path, n in named[:4]:
        pick.add(path, "Named in the README", f"The README refers to it (line {n}). {pick.defines(path)}", "documented")
    if not pick.rows:                                                           # a library: no start-up code, no routes, no data
        for path, init in _public_modules(ix, pick)[:7]:
            pick.add(path, "Public module" if init else "Package interface", f"Imported by {init}. {pick.defines(path)}" if init else "What the package exposes when it is imported.")
    auth = [p for p in ix.files if pick.usable(p) and any(_AUTH.match(PurePosixPath(x).stem) for x in PurePosixPath(p).parts) and pick.names.get(p)]
    for path in sorted(auth, key=lambda p: (not _AUTH.match(PurePosixPath(p).stem), p.count("/"), p))[:1]:
        pick.add(path, "Authentication", f"Judging by its name. {pick.defines(path)}", "inferred")
    for r in has("messaging")[:1]:
        pick.add(r["path"], "Background work", f"{why(r, 'messaging')}. {pick.defines(r['path'])}")
    outside = [r for r in has("integration") if "does not name" not in why(r, "integration")]
    for r in outside[:1]:
        pick.add(r["path"], "External service", f"{why(r, 'integration')}. {pick.defines(r['path'])}")
    settings = sorted((p for p in ix.files if _SETTINGS.search(p) and p.count("/") <= 1 and pick.usable(p)), key=lambda p: (p.count("/"), p))
    for path in settings[:1]:
        pick.add(path, "Settings", f"Judging by its name. {pick.defines(path)}", "inferred")
    if len(pick.rows) < 6:
        for path, by in _loaded_at_start(ix, [r["path"] for r in pick.rows if r["role"] == "Entry point"])[:5]:
            pick.add(path, "Loaded at start", f"Imported by {by}. {pick.defines(path)}")
        for e in ix.bp.entry_points:
            if e.type == "main_module" and e.verification == "verified" and len(pick.rows) < 6 and not HELPER_DIRS.search(e.file):
                pick.add(e.file, "Script", f"Runs directly as a script. {pick.defines(e.file)}", line=e.line)
    return pick.rows


# -- how it works ------------------------------------------------------------------------------------------------------------------------
def _trace(ix: Index, words: set[str]) -> Optional[dict[str, Any]]:
    """The calls written in the code between one route and a data store.  Established calls only; the shortest path of the clearest route."""
    calls, sinks = defaultdict(list), {}
    for r in ix.by_type.get("calls", []):
        if r.resolution == "established" and r.target is not None and r.source.kind == r.target.kind == "symbol":
            calls[r.source.id].append(r.target.id)
    for t in ("writes_to", "reads_from"):
        for r in ix.by_type.get(t, []):
            if r.resolution == "established" and r.source.kind == "symbol" and r.target is not None and r.target.kind == "data_store":
                sinks.setdefault(r.source.id, (r.target.id, "writes to" if t == "writes_to" else "reads from"))
    best = None
    for e in _routes(ix):
        if not e.handler_symbol or e.handler_resolution != "established" or e.handler_symbol not in ix.symbols:
            continue
        queue, seen = deque([[e.handler_symbol]]), {e.handler_symbol}
        while queue:
            path = queue.popleft()
            if path[-1] in sinks:
                # First a route the repository's own description talks about.  Then two or three functions: one shows no layers, more is hard
                # to read.  Then not sign-in, and one that writes.
                label = _route_label(e)
                about = any(w in words or w + "s" in words for w in re.findall(r"[a-z]{4,}", re.sub(r"<[^>]*>|\{[^}]*\}", "", label.lower())))
                rank = (not about, len(path) == 1, len(path) > 3, bool(_AUTH_ROUTE.search(label) or "password" in label), sinks[path[-1]][1] != "writes to", len(path), label.count("<") + label.count("{"), label, e.id)
                if best is None or rank < best[0]:
                    best = (rank, e, path)
                break
            if len(path) < TRACE_DEPTH:
                for t in sorted(set(calls[path[-1]])):
                    if t not in seen and t in ix.symbols:
                        seen.add(t)
                        queue.append([*path, t])
    if best is None:
        return None
    _, e, path = best
    store_id, verb = sinks[path[-1]]
    store = ix.stores[store_id]
    steps = [{"label": _route_label(e), "kind": "route", "source": ix.link(e.file, e.line, e.line).model_dump()}]
    steps += [{"label": clean(ix.symbols[s].qualified_name, 80), "kind": "function", "source": ix.link(ix.symbols[s].file, ix.symbols[s].start_line, ix.symbols[s].end_line).model_dump()} for s in path]
    steps.append({"label": clean((store.databases or [store.client])[0], 60), "kind": "store", "source": None})
    return {"steps": steps, "verb": verb}


def _how(ix: Index, files: list[dict[str, Any]], words: set[str]) -> dict[str, Any]:
    """Ordered steps, each only when the analysis found it.  Fewer than two do not explain a flow, so then there are none."""
    of = lambda *roles: [f for f in files if f["role"] in roles]                                                  # noqa: E731
    steps: list[dict[str, Any]] = []

    def step(title: str, text: str, sources: Iterable[dict[str, Any]], basis: str = "established") -> None:
        steps.append({"title": title, "text": clean(text, 260), "basis": basis, "sources": list(sources)[:3]})

    start = of("Entry point") or of("Likely entry point")
    if start:
        guess = start[0]["basis"] == "inferred"
        where = " and ".join(f["path"] for f in start[:2])
        step("Start", f"Probably started from {start[0]['path']}, judging by the file layout." if guess else f"Execution starts in {where}.", [f["source"] for f in start], start[0]["basis"])
    routes = _routes(ix)
    if routes:
        places = Counter(e.file for e in routes)
        first = {p: min(e.line for e in routes if e.file == p) for p in places}
        step("Requests", f"{plural(len(routes), 'HTTP route')} {'is' if len(routes) == 1 else 'are'} defined in {plural(len(places), 'file')}.", [ix.link(p, first[p], first[p]).model_dump() for p, _ in sorted(places.items(), key=lambda kv: (-kv[1], kv[0]))])
    used = _app_operations(ix)
    if used:
        names = list(dict.fromkeys(n for d, _ in used for n in (d.databases or [d.client])))
        sources = [f["source"] for f in of("Data models", "Database access")] or [ix.link(r.file, r.start_line, r.end_line).model_dump() for _, refs in used for r in refs[:1]]
        step("Data", f"The code reads or writes data through {', '.join(names[:3])}.", sources)
    work = [r for r in keyfiles.rows(ix) if any(x["role"] == "messaging" and x["resolution"] == "established" for x in r["roles"])]
    if work:
        clients = list(dict.fromkeys(b.client for b in ix.bp.brokers if b.usage_level in ("initialized", "operation")))
        step("Background work", f"Some work goes through {', '.join(clients[:2])}." if clients else "Some work runs outside the request.", [r["link"] for r in work])
    outside = [s for s in ix.bp.external_services if s.scope == "external" and s.calling_symbols]
    if outside:
        syms = [ix.symbols[i] for s in outside for i in s.calling_symbols if i in ix.symbols and ix.is_application(ix.symbols[i].file)]
        if syms:
            step("Outside services", "Requests are sent to " + ", ".join(dict.fromkeys(s.known_service or s.host or s.name for s in outside[:3])) + ".", [ix.link(s.file, s.start_line, s.end_line).model_dump() for s in syms])
    return {"steps": steps if len(steps) >= 2 else [], "trace": _trace(ix, words)}


# -- the rest ---------------------------------------------------------------------------------------------------------------------------
def _structure(ix: Index) -> list[dict[str, Any]]:
    """Folders that hold application code, two levels deep."""
    counts: Counter = Counter()
    for p, f in ix.files.items():
        if f.kind == "source" and f.context == "application":
            parts = PurePosixPath(p).parts[:-1]
            for d in range(1, min(len(parts), 2) + 1):
                counts["/".join(parts[:d])] += 1
    by_path = {c.path: c for c in ix.bp.components}
    out = []
    for path in sorted(counts):
        c = by_path.get(path)
        kind = _kind_of(c, len(ix.children.get(c.id, []))) if c else None
        out.append({"path": path, "depth": path.count("/"), "files": counts[path], "note": (clean(c.responsibility, 140) if c and c.responsibility else None if kind in (None, "Part of the application code") else kind)})
    return out[:40]


def _trace_question(steps: list[dict]) -> str:
    """Ask about the route, or about its function when the route has a ``<placeholder>``: a small model can take that for HTML and
    answer in endless tags."""
    route, handler = steps[0], steps[1]
    if "<" in route["label"] and handler["kind"] == "function":
        return f"What does {handler['label']} do in {handler['source']['file']}?"
    return f"How does {route['label']} work?"


def _questions(ix: Index, files: list[dict[str, Any]], how: dict[str, Any], readme: str) -> list[str]:
    """Example questions, each only when the analysis holds something it is about."""
    roles = {f["role"]: f for f in files}
    routes = _routes(ix)
    out = []
    if "Entry point" in roles or "Likely entry point" in roles:
        out.append("Where does the application start?")
    if "Authentication" in roles or any(_AUTH_ROUTE.search(e.route.path or "") for e in routes):
        out.append("How is authentication implemented?")
    if how["trace"]:
        out.append(_trace_question(how["trace"]["steps"]))
    if "Data models" in roles:                                      # "Where is data stored?" is too wide for a small model; this names the file
        out.append(f"Which data models are defined in {roles['Data models']['path']}?")
    elif "Database access" in roles:
        out.append(f"What does {roles['Database access']['path']} store?")
    pick = _Picker(ix, readme)
    for f in files:
        if len(out) >= 4:
            break
        names = pick.names.get(f["path"], [])
        if names and len(names[0]) > 4 and f["role"] in ("Public module", "Named in the README", "Likely entry point", "Loaded at start"):
            out.append(f"What does {names[0]} do?")
    return list(dict.fromkeys(out))[:4]


def _limits(ix: Index) -> list[str]:
    bp, out = ix.bp, []
    if bp.completeness.status == "partial":
        out.append("The analysis is incomplete, so files or relationships can be missing here.")
    bad = [f.path for f in ix.files.values() if f.kind == "source" and f.context != "test" and f.parse_status in ("failed", "missing")]
    if bad:
        out.append(f"{plural(len(bad), 'source file')} could not be parsed: {', '.join(bad[:3])}{'…' if len(bad) > 3 else ''}.")
    return out


def build_brief(ix: Index, folder: Path) -> dict[str, Any]:
    memo = f"brief:{folder}"
    if memo not in ix.memo:
        readme = _readme(ix, folder)
        about = _about(ix, folder, readme)
        words = set(re.findall(r"[a-z]{4,}", f"{about['description'] or ''} {(about['readme'] or {}).get('text', '')}".lower()))
        files = _start_here(ix, readme)
        how = _how(ix, files, words)
        s = ix.bp.snapshot
        ix.memo[memo] = {
            "repo": f"{s.owner}/{s.name}", "url": s.url, "commit_sha": s.commit_sha, "pinned": s.pinned, "about": about, "stack": _stack(ix, folder),
            "files": files, "how": how, "structure": _structure(ix), "questions": _questions(ix, files, how, readme[1]), "limits": _limits(ix),
        }
    return ix.memo[memo]                                                            # type: ignore[return-value]
