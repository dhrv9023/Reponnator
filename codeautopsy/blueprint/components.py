"""
blueprint/components.py — deterministic component boundaries.

Only directories can become components, and only for a stated reason:

1. ``.``  The repository is always a component (so every file has an owner).
2. **Project roots.**  A directory with its own package manifest, its own requirements.txt or Dockerfile, or one that a
   Compose file builds — if there is application source code below it.  Manifests in test, example and
   documentation directories do not count.
3. **Directories inside a project.**  The first directory level that directly holds source files (containers such as
   ``src/`` or ``src/main/java/com/acme/`` are skipped).  If there is exactly one such directory (``src/itsdangerous``,
   ``src`` of a Vite app), its own subdirectories become components too.  That is the deepest level: below it a
   component would say no more than the directory tree already does.

These directory components are called ``package`` or ``module_group``.  They are groupings taken from the repository's own
layout, not a claim that somebody designed them as modules, and never "services".

A file belongs to the deepest component whose directory contains it.  Test and example files belong to the project, not to
a component of their own; their ``context`` field tells them apart.
"""

from __future__ import annotations

import dataclasses
import posixpath
import re
from typing import Iterable

from blueprint.registry import EvidenceRegistry
from parsing.extractors.context import path_context

PACKAGE_MANIFESTS = {"package.json", "pyproject.toml", "setup.py", "setup.cfg", "cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts"}


@dataclasses.dataclass
class Boundary:
    """One component before classification."""
    path: str
    kind: str                           # repository_root | project | directory
    rule: str
    evidence: list[str]
    type: str = ""                      # fixed for directories: package | module_group
    packaged: list[str] = dataclasses.field(default_factory=list)      # evidence of package manifests


def inside(path: str, directory: str) -> bool:
    return directory == "." or path.startswith(directory + "/")


def _dir(path: str) -> str:
    return posixpath.dirname(path) or "."


def component_id(path: str) -> str:
    return f"cmp:{path}"


def find_boundaries(
    sources: dict[str, str],
    tree: Iterable[str],
    build_contexts: dict[str, list[str]],
    reg: EvidenceRegistry,
) -> dict[str, Boundary]:
    """Find all components.

    Args:
        sources:        application source files (path -> language); tests and examples excluded.
        tree:           every path of the snapshot that is not in an ignored directory, downloaded or not.  A nested
                        ``requirements.txt`` is not downloaded, but that it exists is known from the Git tree.
        build_contexts: directory -> evidence ids of the Compose services that build it.

    Returns:
        ``directory -> Boundary``; always contains ``"."``.
    """
    tree = sorted(tree)
    tree_set = set(tree)
    reasons: dict[str, dict[str, list[str]]] = {}
    for p in tree:
        name = posixpath.basename(p).lower()
        rule = ("package_manifest" if name in PACKAGE_MANIFESTS else "requirements_file" if name == "requirements.txt"
                else "dockerfile_directory" if name == "dockerfile" else None)
        if rule and path_context(p) == "application":
            reasons.setdefault(_dir(p), {}).setdefault(rule, []).append(reg.path(p))
    for d, ids in build_contexts.items():
        reasons.setdefault(d, {}).setdefault("compose_build_context", []).extend(ids)

    out: dict[str, Boundary] = {}
    for d in sorted({".", *reasons}):
        if d != "." and not any(inside(p, d) for p in sources):
            continue
        why = reasons.get(d, {})
        order = ("package_manifest", "compose_build_context", "requirements_file", "dockerfile_directory")
        rule = "repository_root" if d == "." else next(r for r in order if r in why)
        ev = sorted({i for ids in why.values() for i in ids})
        if not ev:                      # a repository without any manifest: its first file is proof that it exists
            ev = [reg.path(tree[0]) if tree else reg.structural("manifest.json", "repository", "repository_root", "file_inventory", 1.0)]
        out[d] = Boundary(d, "repository_root" if d == "." else "project", rule, ev, packaged=sorted(why.get("package_manifest", [])))

    projects = sorted(out, key=lambda d: (-len(d), d))
    owned: dict[str, list[str]] = {d: [] for d in projects}
    for p in sorted(sources):
        owned[next(d for d in projects if inside(p, d))].append(p)
    for project, paths in owned.items():
        first = _code_dirs(project, paths)
        level = list(first)
        if len(first) == 1:
            level += _code_dirs(first[0], [p for p in paths if inside(p, first[0])])
        for d in level:
            out.setdefault(d, _directory(d, paths, sources, tree_set, reg))
    return dict(sorted(out.items()))


def _code_dirs(base: str, paths: list[str]) -> list[str]:
    """The first directories below ``base``, on every branch, that directly contain one of ``paths``."""
    paths = [p for p in paths if not any(part.startswith(".") for part in p.split("/")[:-1])]      # .github, .devcontainer: tool configuration
    direct = {_dir(p) for p in paths}
    found = set()
    for p in paths:
        rel = p if base == "." else p[len(base) + 1:]
        parts = rel.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            d = "/".join(([] if base == "." else [base]) + parts[:i])
            if d in direct:
                found.add(d)
                break
    return sorted(found)


def _directory(d: str, paths: list[str], sources: dict[str, str], tree: set[str], reg: EvidenceRegistry) -> Boundary:
    direct = sorted(p for p in paths if _dir(p) == d)
    langs = {sources[p] for p in direct}
    if "Python" in langs and f"{d}/__init__.py" in tree:
        return Boundary(d, "directory", "language_package", [reg.path(f"{d}/__init__.py")], type="package")
    if langs & {"Go", "Java"}:
        return Boundary(d, "directory", "language_package", [reg.path(direct[0])], type="package")
    return Boundary(d, "directory", "source_directory", [reg.path(direct[0])], type="module_group")


def owner_of(path: str, boundaries: Iterable[str]) -> str:
    """The deepest component directory containing ``path``."""
    return max((d for d in boundaries if inside(path, d)), key=lambda d: 0 if d == "." else len(d))


def normalize_context(compose_file: str, context: str) -> str | None:
    """Directory a Compose ``build`` context points at, or None (remote URL, variable, outside the repository)."""
    if re.search(r"[$]|://|^git@", context):
        return None
    d = posixpath.normpath(posixpath.join(posixpath.dirname(compose_file), context))
    return None if d.startswith("..") or d.startswith("/") else d
