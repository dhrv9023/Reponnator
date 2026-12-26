"""
architecture/page_models.py — the contract of the Overview, Key Files and file-inspector endpoints.

The builders in overview.py and keyfiles.py return plain dicts; these models say exactly what those dicts contain.  FastAPI
validates every response against them (so a builder that drifts becomes a visible 500 in tests, not a broken page), and the
OpenAPI document describes them for clients.  ``extra="forbid"`` makes a new, undocumented field an error.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

Res = Literal["established", "inferred"]
Tab = Literal["overview", "flow", "files", "explorer"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Link(_M):
    file: str
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    url: Optional[str] = None


class Technology(_M):
    name: str
    version: Optional[str] = None
    category: str
    level: str
    status: str
    rank: int
    meaning: str
    note: Optional[str] = None
    where: list[Link]
    evidence_ids: list[str]
    evidence_total: int
    strength: str


class OtherDependency(_M):
    name: str
    level: str
    status: str


class Technologies(_M):
    items: list[Technology]
    other_dependencies: list[OtherDependency]
    other_dependencies_total: int
    rules: str


class Language(_M):
    name: str
    files: int


class ReadmeQuote(_M):
    text: str
    source: Link


class Intro(_M):
    repo: str
    summary: str
    commit_sha: Optional[str] = None
    pinned: bool
    url: str
    languages: list[Language]
    counts: dict[str, int]
    status: str
    status_reasons: list[str]
    warning: Optional[str] = None
    summary_note: str
    readme: Optional[ReadmeQuote] = None


class KeyFileRef(_M):
    path: str
    role: str


class DependsOn(_M):
    id: str
    name: str
    resolution: str


class StructureNode(_M):
    id: str
    name: str
    path: str
    depth: int
    kind: str
    type: str
    responsibility: Optional[str] = None
    traits: list[str]
    files: int
    symbols: int
    key_files: list[KeyFileRef]
    systems: list[str]
    depends_on: list[DependsOn]
    why: str
    evidence_ids: list[str]
    strength: str
    resolution: Res
    warnings: list[str]
    link: Optional[Link] = None


class Structure(_M):
    nodes: list[StructureNode]
    omitted: int
    total_components: int
    note: str


class CorePreview(_M):
    path: str
    language: str
    what: str
    why: str
    tier: int
    resolution: Res
    strength: str
    link: Link
    role: str


class CoreFiles(_M):
    preview: list[CorePreview]
    total: int


class Observation(_M):
    id: str
    title: str
    detail: str
    evidence_ids: list[str]
    tab: Tab


class Overview(_M):
    intro: Intro
    technologies: Technologies
    structure: Structure
    core_files: CoreFiles
    observations: list[Observation]


class FileRole(_M):
    role: str
    label: str
    why: list[str]
    resolution: Res
    evidence_ids: list[str]
    evidence_total: int


class KeyFile(_M):
    path: str
    language: str
    component: str
    component_id: str
    kind: str
    tier: int
    tier_label: str
    is_script: bool
    resolution: Res
    strength: str
    what: str
    why: str
    roles: list[FileRole]
    symbols: int
    link: Link


class Facet(_M):
    role: str
    label: str
    tier: int
    count: int


class KeyFilesPage(_M):
    total: int
    matched: int
    without_role: int
    offset: int
    files: list[KeyFile]
    facets: list[Facet]
    tiers: dict[int, str]
    test_files: int
    not_assigned: str


class Neighbour(_M):
    path: str
    types: dict[str, int]
    established: int
    inferred: int


class SymbolRow(_M):
    name: str
    kind: str
    source: Link


class Excerpt(_M):
    first_line: int
    lines: list[str]
    total_lines: int
    truncated: bool


class EvidenceRow(_M):
    id: str
    artifact: str
    producer: str
    schema_version: Optional[int] = None
    record_id: str
    rule: str
    meaning: Optional[str] = None
    provenance: str
    confidence: float
    strength: str
    source: Optional[Link] = None


class FileDetail(_M):
    path: str
    language: str
    context: str
    kind: str
    link: Link
    row: Optional[KeyFile] = None
    symbols: list[SymbolRow]
    symbols_total: int
    excerpt: Optional[Excerpt] = None
    outgoing: list[Neighbour]
    incoming: list[Neighbour]
    systems: list[str]
    related: list[str]
    evidence: list[EvidenceRow]
    not_a_role: str


Basis = Literal["established", "documented", "inferred"]


class About(_M):
    description: Optional[str] = None               # as written on GitHub
    readme: Optional[ReadmeQuote] = None            # first prose paragraph, without Markdown marks
    code: Optional[str] = None                      # counted from the files


class StackItem(_M):
    name: str
    basis: str                                      # how it is known: "declared", "imported", "used in code" ...
    source: Optional[Link] = None


class StackGroup(_M):
    title: str
    items: list[StackItem]


class Stack(_M):
    groups: list[StackGroup]
    more: list[StackItem]


class StartFile(_M):
    path: str
    role: str
    why: str
    basis: Basis
    source: Link


class HowStep(_M):
    title: str
    text: str
    basis: Basis
    sources: list[Link]


class TraceStep(_M):
    label: str
    kind: Literal["route", "function", "store"]
    source: Optional[Link] = None


class Trace(_M):
    steps: list[TraceStep]
    verb: Literal["reads from", "writes to"]


class How(_M):
    steps: list[HowStep]
    trace: Optional[Trace] = None


class Folder(_M):
    path: str
    depth: int
    files: int
    note: Optional[str] = None


class Brief(_M):
    repo: str
    url: str
    commit_sha: Optional[str] = None
    pinned: bool
    about: About
    stack: Stack
    files: list[StartFile]
    how: How
    structure: list[Folder]
    questions: list[str]
    limits: list[str]
