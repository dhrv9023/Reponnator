"""
parsing/extractors/base.py — the contract every extractor implements.

An extractor is a class with a ``name``, a ``version`` (bump it when its output changes for the same
input), a ``coverage`` table (what it supports AND what it knowingly does not) and ``extract()``.
It reads the shared :class:`RepoContext`, fills ``self.findings`` / ``self.links`` and never writes
files, never mutates the context and never raises for malformed *repository* input — that is
reported through ``ctx.warn``.  If it does raise, the engine isolates it (engine.py).
"""

from __future__ import annotations

import dataclasses
from typing import Optional, Union

from parsing.extractors.context import RepoContext
from parsing.extractors.models import Finding

End = Union[Finding, str, None]


@dataclasses.dataclass
class Link:
    """A relationship before ids exist: ends are findings or Phase 1B symbol ids (None = unresolved)."""
    type: str
    source: End
    target: End
    rule: str
    because: list[Finding]
    attributes: dict


class Extractor:
    name = "base"
    version = "1.0"
    #: rows: {"language", "framework", "patterns": [...], "unsupported": [...]}
    coverage: list[dict] = []

    def __init__(self, ctx: RepoContext):
        self.ctx = ctx
        self.findings: list[Finding] = []
        self.links: list[Link] = []
        self.files_inspected: set[str] = set()

    def extract(self) -> None:
        raise NotImplementedError

    def add(self, f: Finding) -> Finding:
        f.extractor = self.name
        self.findings.append(f)
        return f

    def link(self, type_: str, source: End, target: End, because: Finding, rule: Optional[str] = None, **attributes) -> None:
        if source is None:
            return                              # nothing to attach the relationship to
        self.links.append(Link(type_, source, target, rule or ("rel_symbol" if target is not None else "rel_unresolved"), [because], attributes))


def cover(language: str, framework: str, patterns: list[str], unsupported: Optional[list[str]] = None) -> dict:
    return {"language": language, "framework": framework, "patterns": patterns, "unsupported": unsupported or []}
