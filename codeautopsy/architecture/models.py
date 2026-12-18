"""
architecture/models.py — what a diagram needs to know, and nothing else (Phase 4).

A ``View`` is a deterministic projection of a validated RepoBlueprint.  The frontend draws it and never interprets the
blueprint itself.  Every node and edge cites evidence ids of the blueprint; a view that cites an id the blueprint does not
have is refused (see integrity.py).

Resolution of an edge
---------------------
``established``  every supporting fact is established
``mixed``        at least one established fact, plus inferred ones; ``parts`` keeps them apart
``inferred``     only inferred facts, however many there are

Ambiguous and unresolved references never become edges.  They are listed in ``View.uncertainties``.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

#: Part of the cache key.  Bump when a builder would produce another view for the same blueprint.
VIEW_VERSION = 1

ViewType = Literal["components", "context", "flow", "deployment"]
Resolution = Literal["established", "mixed", "inferred"]

#: Selects colour and legend entry.  ``collapsed`` = one node that stands for many.
Category = Literal["component", "module", "symbol", "entry", "interface", "data", "messaging", "external", "internal_endpoint",
                   "unknown_destination", "infrastructure", "automation", "collapsed"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceLink(_Model):
    """A place in the repository.  ``url`` exists only for a pinned snapshot; it names the commit, never a branch."""
    file: str
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    url: Optional[str] = None


class Fact(_Model):
    label: str
    value: str


class SymbolRef(_Model):
    id: str                                         # Phase 1B symbol id
    name: str
    kind: str
    source: SourceLink
    links: int                                      # relationships this symbol takes part in


class Part(_Model):
    """One kind of fact inside an aggregated edge."""
    type: str                                       # blueprint relationship type, or starts / delivers_to (flow view)
    resolution: Literal["established", "inferred"]
    rule: str
    meaning: str                                    # why that rule justifies the claim
    count: int


class Node(_Model):
    id: str
    label: str
    sub: str = ""                                   # second line
    kind: str                                       # "backend", "data store", "Compose service" ...
    category: Category
    parent: Optional[str] = None                    # enclosing group node
    is_group: bool = False                          # drawn as a frame
    expandable: bool = False                        # putting its id into ``expanded`` shows more
    layer: Literal["runtime", "automation"] = "runtime"
    resolution: Resolution = "established"
    confidence: float = Field(ge=0, le=1)
    strength: str                                   # confidence in words, see support.strength
    description: Optional[str] = None               # quoted from the repository, never generated
    facts: list[Fact] = Field(default_factory=list)
    sources: list[SourceLink] = Field(default_factory=list)
    sources_total: int = 0
    symbols: list[SymbolRef] = Field(default_factory=list)
    symbols_total: int = 0
    contains: list[str] = Field(default_factory=list)          # names behind a collapsed node
    warnings: list[str] = Field(default_factory=list)
    provenance: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_total: int = 0
    attributes: dict[str, Any] = Field(default_factory=dict)


class Edge(_Model):
    id: str
    source: str
    target: str
    label: str
    types: list[str]
    resolution: Resolution
    confidence: float = Field(ge=0, le=1)           # of the strongest supporting fact
    strength: str
    parts: list[Part] = Field(min_length=1)
    relationship_ids: list[str] = Field(default_factory=list)  # blueprint ``br_`` ids
    relationships_total: int = 0
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_total: int = 0
    line: Optional[int] = None                      # flow view: first line of the call in the calling function


class Candidate(_Model):
    label: str
    source: Optional[SourceLink] = None


class Uncertainty(_Model):
    """Something the analysis saw but could not establish.  Shown next to the diagram, never as an arrow."""
    kind: Literal["ambiguous", "unresolved", "unknown", "library"]
    title: str
    detail: str
    node: Optional[str] = None                      # visible node it belongs to
    count: int = 1
    candidates: list[Candidate] = Field(default_factory=list)
    sources: list[SourceLink] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class Evidence(_Model):
    """A blueprint evidence reference joined with everything a reader needs to check it."""
    id: str
    artifact: str
    producer: str
    schema_version: Optional[int]
    record_id: str
    rule: str
    meaning: Optional[str] = None
    provenance: str
    confidence: float
    strength: str
    source: Optional[SourceLink] = None


class EntryOption(_Model):
    id: str
    label: str
    type: str
    file: str
    verified: bool
    context: str
    reaches: int                                    # data stores, external services and queues it can reach statically
    functions: int                                  # functions it can reach statically


class SnapshotInfo(_Model):
    status: str
    pinned: bool
    commit_sha: Optional[str]
    url: str
    warning: Optional[str] = None


class Meta(_Model):
    owner: str
    name: str
    snapshot: SnapshotInfo
    blueprint_schema: int
    blueprint_hash: str
    blueprint_status: Literal["complete", "partial"]
    view: ViewType
    view_version: int = VIEW_VERSION
    title: str
    statement: str                                  # what this view claims, and what it does not
    warnings: list[str]
    omitted: list[str]                              # what is collapsed or left out, in words
    node_count: int
    edge_count: int


class View(_Model):
    meta: Meta
    nodes: list[Node]
    edges: list[Edge]
    uncertainties: list[Uncertainty]
    uncertainties_total: int
    evidence: dict[str, Evidence] = Field(default_factory=dict)
    expanded: list[str] = Field(default_factory=list)          # effective state; send it back to change it
    entries: list[EntryOption] = Field(default_factory=list)   # flow view
    entry: Optional[str] = None
    layers: list[str] = Field(default_factory=list)            # deployment view: layers that have content
    layer: Optional[str] = None
