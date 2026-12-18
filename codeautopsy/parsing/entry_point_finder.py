"""
parsing/entry_point_finder.py — evidence-based detection of where execution starts.

Phase 1B rewrite.  The Phase 0/1A finder scored file *names* and scanned function bodies
only, so it missed module-level declarations (``app = FastAPI()``) and flagged library
modules (``parsing/base_parser.py``) as high-confidence entry points.

Rule: a file is a candidate only if it carries **evidence** — something in the source or
in the project metadata that actually starts execution.  A file name or "nothing imports
me" never creates a candidate on its own.

Evidence kinds (``weight`` is how strongly each one says "execution starts here")
-------------------------------------------------------------------------------
=================  ======  =====================================================================
kind               weight  meaning
=================  ======  =====================================================================
``main_guard``       3     AST-verified ``if __name__ == "__main__":`` at module level
``python_m_main``    3     the file is ``__main__.py`` (what ``python -m pkg`` runs)
``console_script``   3     named as a ``console_scripts`` / ``[project.scripts]`` target
``framework_app``    3     module-level ``app = FastAPI()`` / ``Flask(...)`` / ``get_wsgi_application()``
                           ... AND the framework package is imported in the same file
``django_manage``    3     calls ``execute_from_command_line`` (Django's ``manage.py``)
``main_function``    3     compiled-language program entry: Java ``public static void main``,
                           Go/Rust/C/C++ ``main`` function (never used for Python)
``server_listen``    3     JS/TS/Go server start (``.listen(``, ``createServer(``, ``ListenAndServe``)
``ui_mount``         3     JS/TS front end mounted into the page (``createRoot(...).render``, ``ReactDOM.render``, ``createApp(...).mount``)
``route_decorator``  2     ``@app.get("/x")``-style handlers in a file importing a web framework
``cli_parser``       2     ``argparse.ArgumentParser`` / ``typer.Typer`` / ``click`` commands
``cli_argv``         1     ``process.argv`` (JS/TS)
``main_function_py`` 1     a function literally named ``main`` (Python): hint only
=================  ======  =====================================================================

Self-test downgrade: when the ONLY weight-3 evidence is ``main_guard`` and other files in the repo import
this module, the guard is almost always a demo/self-test block of a library module, so the candidate is
reported as ``medium`` (and says so).  The import graph is context for that downgrade only — never evidence.

Confidence: ``high`` = at least one weight-3 evidence; ``medium`` = weight 2 total and no
weight-3 evidence (e.g. a router/blueprint module that only defines routes — it is part of a
web application but does not start it); ``low`` = a weight-1 hint.  Files under
``tests/``, ``examples/``, ``docs/`` ... are capped at ``low``: they run code, but they are
not the application.  Files with no evidence are not reported.

Output (one dict per candidate; the first five keys are the pre-1B contract)::

    file_path, confidence, confidence_score, signals, entry_functions,
    entry_type, mechanism, symbol, evidence=[{kind, line, detail, weight}], explanation
"""

from __future__ import annotations

import configparser
import re
from pathlib import PurePosixPath
from typing import Callable, Iterable, Optional

from parsing import DependencyMap, ParsedFile
from parsing.symbol_resolver import ModuleIndex
from utils.logger import get_logger

try:                                    # Python 3.11+
    import tomllib
except ImportError:                     # pragma: no cover
    tomllib = None                      # type: ignore[assignment]

logger = get_logger(__name__)

WEIGHTS = {
    "main_guard": 3, "python_m_main": 3, "console_script": 3, "framework_app": 3, "django_manage": 3,
    "main_function": 3, "server_listen": 3, "ui_mount": 3, "route_decorator": 2, "cli_parser": 2, "cli_argv": 1,
    "main_function_py": 1,
}

# constructor / factory name -> (framework mechanism, package that must be imported in the same file)
_PY_APP_FACTORIES = {
    "FastAPI": ("fastapi", "fastapi"), "Flask": ("flask", "flask"), "Quart": ("quart", "quart"),
    "Starlette": ("starlette", "starlette"), "Sanic": ("sanic", "sanic"), "Bottle": ("bottle", "bottle"),
    "Application": ("aiohttp", "aiohttp"), "get_wsgi_application": ("django", "django"),
    "get_asgi_application": ("django", "django"), "Litestar": ("litestar", "litestar"),
}
_PY_WEB_PACKAGES = {"fastapi", "flask", "quart", "starlette", "sanic", "bottle", "aiohttp", "litestar", "django"}
_ROUTE_DECORATOR = re.compile(
    r"^@?[\w.]+\.(route|get|post|put|delete|patch|head|options|websocket|api_route|add_url_rule)(\(|$)", re.I)   # the parser stores decorators WITHOUT arguments ("router.get")
_PY_CLI_CALLS = {"ArgumentParser": "argparse", "Typer": "typer", "Fire": "fire", "OptionParser": "optparse"}
_PY_CLI_DECORATORS = {"command", "group"}      # click.command / click.group (and app.command for typer)
# one level of nested parentheses is allowed inside the call: createRoot(document.getElementById('root')).render(...)
_ARGS = r"\((?:[^()]|\([^()]*\))*\)"
_JS_UI_MOUNT = re.compile(rf"(createRoot\s*{_ARGS}\s*\.render|ReactDOM\.render\s*\(|createApp\s*{_ARGS}\s*\.mount|new\s+Vue\s*\()")
_JS_SERVER = re.compile(r"(\.listen\s*\(|createServer\s*\(|http\.ListenAndServe|ListenAndServe\s*\()")
_TEXT_NODES = {"string", "template_string", "comment", "jsx_text", "interpreted_string_literal", "raw_string_literal"}
_NON_APP_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "example", "examples", "sample",
                 "samples", "demo", "demos", "docs", "doc", "benchmark", "benchmarks", "fixtures", "scripts_test"}


def _has_import_of(pf: ParsedFile, packages: set[str] | str) -> bool:
    pkgs = {packages} if isinstance(packages, str) else packages
    return any(i.module.lstrip(".").split(".")[0] in pkgs for i in pf.imports)


def _capped_by_path(file_path: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(file_path).parts[:-1]]
    name = PurePosixPath(file_path).name.lower()
    return any(p in _NON_APP_DIRS for p in parts) or name.startswith("test_") or name.endswith("_test.py")


def _python_importers(parsed_files: list[ParsedFile], modules: ModuleIndex) -> dict[str, set[str]]:
    """``file -> {files that import it}`` from each Python file's own import statements.

    Uses the same ModuleIndex as the call resolver instead of ``DependencyMap`` (whose
    "is this import local?" flag comes from a parser heuristic and misses e.g. ``from pkg.x import y``
    when ``pkg`` looks like a third-party name).  Used only as context for the self-test downgrade.
    """
    out: dict[str, set[str]] = {}
    for pf in parsed_files:
        if pf.language != "Python":
            continue
        for imp in pf.imports:
            files = modules.relative(pf.file_path, imp.module) if imp.module.startswith(".") else modules.lookup(imp.module)
            for item in imp.imported_items:
                if item != "*":
                    files = files + (modules.lookup(f"{imp.module}.{item}") if not imp.module.startswith(".") else [])
            for f in files:
                if f != pf.file_path:
                    out.setdefault(f, set()).add(pf.file_path)
    return out


# ---------------------------------------------------------------------------
# Project metadata: console scripts
# ---------------------------------------------------------------------------

def parse_project_scripts(texts: dict[str, str]) -> list[dict]:
    """Extract ``console_scripts`` declarations from project metadata files.

    Args:
        texts: ``{repo_relative_path: file_text}`` for any of ``pyproject.toml``,
               ``setup.cfg``, ``setup.py`` (others are ignored).

    Returns:
        ``[{"name", "target": "pkg.mod:func", "source": "<path>"}]``.  Malformed files are
        skipped with a warning — metadata is optional evidence, never a reason to fail.
    """
    found: list[dict] = []

    def add(name: str, target: str, source: str) -> None:
        target = target.strip().split("[")[0].strip()          # drop extras: "pkg:func [extra]"
        if ":" in target:
            found.append({"name": name.strip(), "target": target, "source": source})

    for path, text in texts.items():
        base = PurePosixPath(path).name.lower()
        try:
            if base == "pyproject.toml" and tomllib is not None:
                data = tomllib.loads(text)
                for table in (data.get("project", {}).get("scripts", {}),
                              data.get("project", {}).get("gui-scripts", {}),
                              data.get("tool", {}).get("poetry", {}).get("scripts", {})):
                    for name, target in table.items():
                        if isinstance(target, str):
                            add(name, target, path)
            elif base == "setup.cfg":
                cp = configparser.ConfigParser()
                cp.read_string(text)
                raw = cp.get("options.entry_points", "console_scripts", fallback="")
                for line in raw.splitlines():
                    if "=" in line:
                        n, t = line.split("=", 1)
                        add(n, t, path)
            elif base == "setup.py":
                for m in re.finditer(r"""['"]([\w.\-]+)\s*=\s*([\w.]+:[\w.]+)['"]""", text):
                    add(m.group(1), m.group(2), path)
        except Exception as exc:                                # noqa: BLE001 — metadata is best effort
            logger.warning("Could not parse project metadata %s: %s", path, exc)
    return found


# ---------------------------------------------------------------------------
# Evidence collection
# ---------------------------------------------------------------------------

def _ev(kind: str, line: int, detail: str) -> dict:
    return {"kind": kind, "line": line, "detail": detail, "weight": WEIGHTS[kind]}


_TYPE_RANK = {"": 0, "script": 1, "web_routes": 2, "program": 3, "server": 3, "cli": 3, "web_app": 4}


def _claim(cur: tuple[str, str], new_type: str, new_mech: str) -> tuple[str, str]:
    """Pick the more specific (type, mechanism): web_app > cli/server/program > web_routes > script."""
    return (new_type, new_mech) if _TYPE_RANK.get(new_type, 0) > _TYPE_RANK.get(cur[0], 0) else cur


def _python_evidence(pf: ParsedFile, entry_fns: list[str]) -> tuple[list[dict], str, str]:
    """Evidence for one Python file -> (evidence, entry_type, mechanism)."""
    ev: list[dict] = []
    entry_type, mechanism = "", ""
    fn_by_name = {f.name: f for f in pf.functions if not (f.scope or f.parent_class)}

    if pf.main_block_line:
        ev.append(_ev("main_guard", pf.main_block_line, 'if __name__ == "__main__":'))
    elif pf.has_main_block and pf.parser_schema < 2:
        # Record produced before Phase 1B: only the loose substring flag exists (it also fires on
        # docstrings/comments).  Honoured for backwards compatibility, labelled as unverified.
        ev.append(_ev("main_guard", 1, "has_main_block flag from a pre-1B parser (not AST-verified)"))
    if ev:
        entry_type, mechanism = _claim((entry_type, mechanism), "script", "python")
        for site in pf.module_call_sites:
            if site.in_main_block and site.name in fn_by_name and site.kind == "direct":
                entry_fns.append(fn_by_name[site.name].qualified_name)
    if PurePosixPath(pf.file_path).name == "__main__.py":
        ev.append(_ev("python_m_main", 1, "executed by `python -m <package>`"))
        entry_type, mechanism = _claim((entry_type, mechanism), "script", "python")

    for site in pf.module_call_sites:
        last = site.name
        if last in _PY_APP_FACTORIES:
            mech, pkg = _PY_APP_FACTORIES[last]
            if _has_import_of(pf, pkg):
                ev.append(_ev("framework_app", site.line, f"{site.assigned_to or '<expr>'} = {site.chain}(...)"))
                entry_type, mechanism = _claim((entry_type, mechanism), "web_app", mech)
        elif last == "execute_from_command_line" and _has_import_of(pf, "django"):
            ev.append(_ev("django_manage", site.line, "execute_from_command_line(...)"))
            entry_type, mechanism = _claim((entry_type, mechanism), "cli", "django")
        elif last in _PY_CLI_DECORATORS and site.receiver.split(".")[0] in ("click", "typer", "app", "cli") \
                and _has_import_of(pf, {"click", "typer"}):
            ev.append(_ev("cli_parser", site.line, f"@{site.chain}(...)"))
            entry_type, mechanism = _claim((entry_type, mechanism), "cli", "click/typer")
        elif last in _PY_CLI_CALLS and _has_import_of(pf, _PY_CLI_CALLS[last]):
            ev.append(_ev("cli_parser", site.line, f"{site.chain}(...)"))
            entry_type, mechanism = _claim((entry_type, mechanism), "cli", _PY_CLI_CALLS[last])
    # argparse is normally built inside `def main()`, not at module level
    for fn in pf.functions:
        for site in fn.call_sites:
            if site.name in _PY_CLI_CALLS and _has_import_of(pf, _PY_CLI_CALLS[site.name]) and site.name == "ArgumentParser":
                ev.append(_ev("cli_parser", site.line, f"{site.chain}(...) in {fn.qualified_name}"))
                entry_type, mechanism = _claim((entry_type, mechanism), "cli", "argparse")
                if fn.qualified_name not in entry_fns:
                    entry_fns.append(fn.qualified_name)
                break

    if _has_import_of(pf, _PY_WEB_PACKAGES):
        routes = [(f, d) for f in pf.functions for d in f.decorators if _ROUTE_DECORATOR.match(d.strip())]
        if routes:
            f0, d0 = routes[0]
            ev.append(_ev("route_decorator", f0.start_line, f"{len(routes)} route handler(s), e.g. {d0.strip()[:60]}"))
            entry_type, mechanism = _claim((entry_type, mechanism), "web_routes", "web framework")
    if "main" in fn_by_name and not ev:
        ev.append(_ev("main_function_py", fn_by_name["main"].start_line, "function named main (not invoked at module level)"))
        entry_type, mechanism = _claim((entry_type, mechanism), "script", "python")
    return ev, entry_type, mechanism


def _code_only(source: str, language: str, path: str) -> str:
    """``source`` with the contents of strings, templates, JSX text and comments blanked; lines and columns are kept.

    The patterns below look for calls.  ``createServer(`` inside a tutorial text or an error message is not one
    (found in Phase 3: the Academy's own lesson pages were reported as servers).
    """
    import tree_sitter_languages

    grammar = "go" if language == "Go" else "tsx" if path.endswith((".tsx", ".jsx")) else "typescript" if language == "TypeScript" else "javascript"
    data = bytearray(source.encode("utf-8"))
    stack = [tree_sitter_languages.get_parser(grammar).parse(bytes(data)).root_node]
    while stack:
        n = stack.pop()
        if n.type in _TEXT_NODES:
            for i in range(n.start_byte, n.end_byte):
                if data[i] not in (10, 13):
                    data[i] = 32
        else:
            stack.extend(n.children)
    return data.decode("utf-8", errors="replace")


def _other_language_evidence(pf: ParsedFile, source: Optional[str], entry_fns: list[str]) -> tuple[list[dict], str, str]:
    ev: list[dict] = []
    entry_type = mechanism = ""
    lang = pf.language
    top = {f.name: f for f in pf.functions if not (f.scope or f.parent_class)}
    if lang == "Java":
        for f in pf.functions:
            if f.name == "main" and f.is_static:
                ev.append(_ev("main_function", f.start_line, "public static void main"))
                entry_fns.append(f.qualified_name)
                entry_type, mechanism = "program", "java"
    elif lang in ("Go", "Rust", "C", "C++") and "main" in top:
        f = top["main"]
        ev.append(_ev("main_function", f.start_line, f"{lang} main function"))
        entry_fns.append(f.qualified_name)
        entry_type, mechanism = "program", lang.lower()
    if source is not None and lang in ("JavaScript", "TypeScript", "Go") \
            and (_JS_SERVER.search(source) or _JS_UI_MOUNT.search(source) or "process.argv" in source):
        original = source.split("\n")
        source = _code_only(source, lang, pf.file_path)
        for no, line in enumerate(source.split("\n"), start=1):
            if _JS_SERVER.search(line):
                ev.append(_ev("server_listen", no, original[no - 1].strip()[:80]))
                entry_type, mechanism = "server", lang.lower()
                break
        if lang in ("JavaScript", "TypeScript") and not ev:
            for no, line in enumerate(source.split("\n"), start=1):
                if _JS_UI_MOUNT.search(line):
                    ev.append(_ev("ui_mount", no, original[no - 1].strip()[:80]))
                    entry_type, mechanism = "web_app", "frontend"
                    break
        if lang != "Go" and "process.argv" in source and not ev:
            no = next(i for i, l in enumerate(source.split("\n"), 1) if "process.argv" in l)
            ev.append(_ev("cli_argv", no, "reads process.argv"))
            entry_type, mechanism = "cli", lang.lower()
    return ev, entry_type, mechanism


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def find_entry_points(
    parsed_files: list[ParsedFile],
    dependency_map: Optional[DependencyMap] = None,
    source_reader: Optional[Callable[[str], Optional[str]]] = None,
    project_scripts: Optional[list[dict]] = None,
    package_dirs: Iterable[str] = (),
) -> list[dict]:
    """
    Identify repository entry points, each with the evidence that justifies it.

    Args:
        parsed_files:    All ParsedFile objects from the parse run.
        dependency_map:  Accepted for compatibility; no longer used — "nothing imports this
                         file" is not evidence that it starts anything.
        source_reader:   Optional ``path -> source text`` used for JS/TS/Go server detection
                         (those parsers do not record module-level calls).
        project_scripts: Output of :func:`parse_project_scripts` (console scripts).
        package_dirs:    See ``symbol_resolver.package_dirs_of``.

    Returns:
        Candidates sorted high -> medium -> low, then by score; see the module docstring
        for the dict layout.  Files without evidence are not reported.
    """
    py_files = [pf.file_path for pf in parsed_files if pf.language == "Python"]
    modules = ModuleIndex(py_files, package_dirs)
    imported_by = _python_importers(parsed_files, modules)
    for target, importers in ((dependency_map.reverse_adjacency if dependency_map is not None else {}) or {}).items():
        imported_by.setdefault(target, set()).update(importers)

    scripts_by_file: dict[str, list[dict]] = {}
    for sc in project_scripts or []:
        mod, _, func = sc["target"].partition(":")
        files = modules.lookup(mod)
        if len(files) == 1:
            scripts_by_file.setdefault(files[0], []).append({**sc, "func": func})
        else:
            logger.info("console script %r: module %r matched %d files; skipped", sc["name"], mod, len(files))

    results: list[dict] = []
    for pf in parsed_files:
        entry_fns: list[str] = []
        if pf.language == "Python":
            ev, entry_type, mechanism = _python_evidence(pf, entry_fns)
        else:
            src = source_reader(pf.file_path) if source_reader else None
            ev, entry_type, mechanism = _other_language_evidence(pf, src, entry_fns)
        for sc in scripts_by_file.get(pf.file_path, []):
            target_fn = next((f for f in pf.functions if f.name == sc["func"] and not f.scope), None)
            ev.append(_ev("console_script", target_fn.start_line if target_fn else 1,
                          f'{sc["name"]} = {sc["target"]}  ({sc["source"]})'))
            entry_type, mechanism = _claim((entry_type, mechanism), "cli", "console_script")
            if target_fn and target_fn.qualified_name not in entry_fns:
                entry_fns.append(target_fn.qualified_name)
        if not ev:
            continue

        strong = any(e["weight"] >= 3 for e in ev)
        total = sum(e["weight"] for e in ev)
        if strong:
            confidence = "high"
        elif total >= 2:
            confidence = "medium"
        else:
            confidence = "low"
        capped = ""
        strong_kinds = {e["kind"] for e in ev if e["weight"] >= 3}
        importers = len(imported_by.get(pf.file_path, ()))
        if strong_kinds == {"main_guard"} and importers and confidence == "high":
            confidence = "medium"
            capped = f" (downgraded to medium: imported by {importers} other file(s), so the __main__ block is probably a self-test/demo of a library module)"
        if confidence != "low" and _capped_by_path(pf.file_path):
            confidence, capped = "low", " (capped to low: test/example/docs location — runs code but is not the application)"

        kinds = sorted({e["kind"] for e in ev})
        first = ev[0]
        entry_fns = list(dict.fromkeys(entry_fns))
        fn_symbol = None
        if entry_fns:
            fn = next((f for f in pf.functions if f.qualified_name == entry_fns[0]), None)
            fn_symbol = f"{pf.file_path}::{(fn.scope + '.' if fn and fn.scope else '')}{fn.name}" if fn else None
        results.append({
            "file_path": pf.file_path,
            "confidence": confidence,
            "confidence_score": total,
            "signals": kinds,
            "entry_functions": entry_fns,
            "entry_type": entry_type or "unknown",
            "mechanism": mechanism,
            "symbol": fn_symbol or f"{pf.file_path}::<module>",
            "evidence": ev,
            "explanation": (f"{confidence} confidence: " + "; ".join(f'{e["kind"]} (line {e["line"]}: {e["detail"]})' for e in ev[:4])
                            + capped),
        })

    order = {"high": 0, "medium": 1, "low": 2}
    results.sort(key=lambda r: (order[r["confidence"]], -r["confidence_score"], r["file_path"]))
    logger.info("Entry point detection: %d candidates (%d high confidence).", len(results),
                sum(1 for r in results if r["confidence"] == "high"))
    return results
