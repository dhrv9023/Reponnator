"""
blueprint/imports.py — which repository file does an import statement name?

The import statements (file, module, items, line) come from ``parsed/dependency_map.json``.  Its ``to_file`` column is
NOT taken over: when the path does not fit, that builder falls back to "the only file with this name anywhere", which is
a guess by name.  Here the module path is resolved by the rules of the language only:

* Python — the Phase 1B ``ModuleIndex`` (dotted path under an import root, relative imports, submodules as items)
* JavaScript / TypeScript — relative specifiers, with the usual extensions and ``index`` files
* Go — the module path of a ``go.mod`` in the repository, which names a directory (a package)
* Java — the fully qualified name as a path suffix
* C / C++ — ``#include "x.h"`` relative to the including file

Everything else (``@/alias`` specifiers, Rust ``crate::`` paths ...) stays unresolved and is counted.
"""

from __future__ import annotations

import dataclasses
import posixpath
import re

from blueprint.sources import Sources
from parsing.symbol_resolver import ModuleIndex, package_dirs_of

_JS_EXT = (".ts", ".tsx", ".d.ts", ".js", ".jsx", ".mjs", ".cjs")


@dataclasses.dataclass
class ImportFact:
    """One import statement and the repository files it names."""
    record_id: str
    from_file: str
    module: str
    line: int
    targets: list[str]                  # files; each is certain unless ``ambiguous``
    package_dir: str | None             # Go: the imported directory
    ambiguous: bool
    status: str                         # established | ambiguous | external | unresolved


def resolve_imports(src: Sources) -> tuple[list[ImportFact], int]:
    """Resolve every import statement.

    Returns:
        ``(facts, rejected)`` where ``rejected`` counts targets of the import graph that were matched by file name only
        and are therefore not used.
    """
    files = {f["path"] for f in src.manifest.get("files", [])}
    lang = {f["path"]: f.get("language", "") for f in src.manifest.get("files", [])}
    modules = ModuleIndex([p for p in files if lang[p] == "Python"], package_dirs_of(src.manifest))
    go_roots = {}
    for p in sorted(files):
        if posixpath.basename(p) == "go.mod" and (m := re.search(r"^module\s+(\S+)", src.read(p) or "", re.M)):
            go_roots[m.group(1)] = posixpath.dirname(p)
    java: dict[str, list[str]] = {}
    for p in sorted(files):
        if lang[p] == "Java":
            java.setdefault(posixpath.basename(p), []).append(p)
    go_dirs = {posixpath.dirname(p) for p in files if lang[p] == "Go"}

    facts: list[ImportFact] = []
    rejected = 0
    seen: dict[str, int] = {}
    for e in sorted(src.imports.get("edges", []), key=lambda e: (e["from_file"], e["line_number"], e["to_module"], e["imported_items"])):
        frm, mod, items = e["from_file"], e["to_module"].strip("'\""), e["imported_items"]
        targets, package_dir, ambiguous, local = [], None, False, e["dependency_type"] == "local"
        if lang.get(frm) == "Python":
            targets, ambiguous, local = _python(modules, frm, mod, items)
        elif lang.get(frm) in ("JavaScript", "TypeScript"):
            local = mod.startswith(".")
            targets = _js(files, frm, mod) if local else []
        elif lang.get(frm) == "Go":
            root = next((r for r in sorted(go_roots, key=len, reverse=True) if mod == r or mod.startswith(r + "/")), None)
            local = root is not None
            if root is not None:
                d = posixpath.join(go_roots[root], mod[len(root):].strip("/")).strip("/")
                package_dir = d if d in go_dirs else None
        elif lang.get(frm) == "Java":
            tail = mod.replace(".", "/") + ".java"
            targets = [p for p in java.get(posixpath.basename(tail), []) if p == tail or p.endswith("/" + tail)]
            ambiguous, local = len(targets) > 1, bool(targets)
        elif lang.get(frm) in ("C", "C++") and local:
            p = posixpath.normpath(posixpath.join(posixpath.dirname(frm), mod))
            targets = [p] if p in files else []
        targets = [t for t in targets if t != frm]
        if e.get("to_file") and e["to_file"] not in targets and e["to_file"] != frm:
            rejected += 1
        base = f"{frm}|{mod}|{','.join(items)}"
        n = seen[base] = seen.get(base, -1) + 1
        status = "ambiguous" if ambiguous else "established" if targets or package_dir is not None else "unresolved" if local else "external"
        facts.append(ImportFact(f"{base}#{n}", frm, mod, e["line_number"], targets, package_dir, ambiguous, status))
    return facts, rejected


def _python(modules: ModuleIndex, frm: str, mod: str, items: list[str]) -> tuple[list[str], bool, bool]:
    """``(targets, ambiguous, is_local)`` of one Python import."""
    relative = mod.startswith(".")
    find = (lambda m: modules.relative(frm, m)) if relative else modules.lookup
    base = find(mod)
    if len(base) > 1:
        return base, True, True
    names = [i for i in items if i != "*"]
    subs = {i: f for i in names for f in [find(mod + ("" if mod.endswith(".") else ".") + i)] if len(f) == 1}
    targets = [f[0] for f in subs.values()]
    if base and (not names or len(subs) < len(names)):          # at least one item is defined in the module itself
        targets.append(base[0])
    return sorted(set(targets)), False, relative or bool(base) or bool(targets) or modules.is_namespace(mod)


def _js(files: set[str], frm: str, spec: str) -> list[str]:
    p = posixpath.normpath(posixpath.join(posixpath.dirname(frm), spec))
    stem = re.sub(r"\.(js|jsx|mjs|cjs)$", "", p)                # TypeScript sources import "./x.js" and mean x.ts
    for cand in (p, *(p + x for x in _JS_EXT), *(stem + x for x in _JS_EXT), *(f"{p}/index{x}" for x in _JS_EXT)):
        if cand in files:
            return [cand]
    return []
