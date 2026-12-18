"""
blueprint/models.py — the RepoBlueprint schema (Phase 3).

One validated document that connects what the earlier stages found.  Three rules shape it:

1. **Every relationship cites evidence.**  ``evidence_ids`` point into ``RepoBlueprint.evidence``, which points at
   the artifact record the fact came from.  A relationship without evidence does not validate.
2. **Identity is content, not chance.**  Ids are the Phase 1B symbol id, the Phase 2 finding id, a path, or a hash
   of what the entity *is*.  There are no UUIDs and no counters that depend on iteration order.
3. **Unknown is a value.**  ``None``, ``"unknown"``, ``unresolved`` and the ``unknowns`` list say what was not
   established.  Nothing is filled in to look complete.

Where each kind of id comes from:

==================  ==============================================  ==============================
entity              id                                              source of identity
==================  ==============================================  ==============================
component           ``cmp:<directory>`` (``cmp:.`` = repository)    the directory
file                repository-relative path                        manifest.json
symbol              ``<file>::<scope>.<name>``                      Phase 1B, unchanged
evidence (Phase 2)  ``ev_<16 hex>``                                 Phase 2, unchanged
evidence (other)    ``be_<16 hex>``                                 hash of (artifact, record id)
data store          ``db:<component>:<client>``                     component + client library
broker              ``broker:<component>:<client>``                 component + client library
channel             ``chan:<system>:<name>``                        messaging system + literal name
external service    ``svc:<host>`` / ``svc:env:...`` / ``svc:?...`` host, env variable or calling component
infrastructure      ``infra:<ev id>``                               the Phase 2 finding
entry point         ``ep_<16 hex>``                                 hash of (type, file, record)
relationship        ``br_<16 hex>``                                 hash of (type, source, target, variant)
==================  ==============================================  ==============================

``schema_version`` must be bumped when a reader of the old layout would be misled.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ingestion.snapshot import Snapshot

#: History: 1 — Phase 3.  2 — Phase 4: ``Symbol.unresolved_calls`` and ``library_calls``, so that a reader can say where
#: and why a path through the code stops being known.  Nothing else changed.
BLUEPRINT_SCHEMA_VERSION = 2

Resolution = Literal["established", "inferred", "ambiguous", "unresolved"]
UsageLevel = Literal["declared", "imported", "initialized", "operation", "unknown"]
Context = Literal["application", "test", "example"]
Confidence = float

EntityKind = Literal["component", "file", "symbol", "entry_point", "data_store", "broker", "channel",
                     "external_service", "infrastructure"]

#: ``repository`` = a root that only contains other components; ``module_group`` = a directory of code with no
#: package semantics of its own.  There is deliberately no ``service``, ``data`` or ``infrastructure`` component type:
#: nothing in static evidence separates a "service" from a backend that a Compose file happens to build (see traits),
#: data stores and infrastructure are their own entities.
ComponentType = Literal["repository", "application", "frontend", "backend", "worker", "cli", "library",
                        "package", "module_group", "unknown"]

RelationshipType = Literal[
    "contains",         # component -> component, CI workflow -> job
    "imports",          # file -> file
    "depends_on",       # component -> component (aggregated imports); Compose service / CI job -> same
    "calls",            # symbol -> symbol
    "inherits",         # class symbol -> class symbol
    "serves_route",     # handler symbol -> entry point
    "mounts",           # file -> file (router), Compose service -> volume
    "reads_from",       # symbol | file -> data store
    "writes_to",        # symbol | file -> data store (insert, update, delete, schema changes)
    "connects_to",      # symbol | file -> data store / broker it opens or uses without a known direction; service -> network; k8s routing
    "calls_external",   # symbol | file -> external service
    "publishes_to",     # symbol | file -> channel
    "consumes_from",    # symbol | file -> channel
    "enqueues",         # symbol | file -> task symbol
    "schedules",        # symbol | file -> symbol
    "configured_by",    # component -> Compose service / Dockerfile; workload -> ConfigMap / Secret name
    "built_from",       # Docker stage -> stage, Compose service -> Dockerfile
]

EntryPointType = Literal["http_route", "application_init", "ui_mount", "cli_command", "main_module", "worker_task",
                         "scheduled_task", "event_consumer"]


class _Model(BaseModel):
    """Unknown keys are errors: a typo or a newer layout must not be read as valid."""
    model_config = ConfigDict(extra="forbid")


# ===========================================================================
# Evidence
# ===========================================================================

class SourceArtifact(_Model):
    """One input file of the builder.  Evidence references name it instead of repeating version and commit."""
    name: str                                       # "parsed/call_graph.json"
    status: Literal["ok", "missing", "unreadable", "incompatible"]
    required: bool
    schema_version: Optional[int] = None
    producer: str                                   # which stage writes it
    digest: Optional[str] = None                    # sha256 of its content without timestamps and timings
    detail: Optional[str] = None


class EvidenceRef(_Model):
    """A pointer to the record a fact came from.  ``artifact`` says which stage observed it.

    ``ev_`` ids are Phase 2 findings.  ``be_`` ids are blueprint references to records of other artifacts; they are
    never presented as Phase 2 findings.  Schema version and commit are looked up through ``artifact`` and the
    snapshot (:meth:`RepoBlueprint.describe_evidence` joins them).
    """
    id: str = Field(pattern=r"^(ev|be)_[0-9a-f]{16}$")
    artifact: str
    record_id: str                                  # key of the record inside the artifact
    file: Optional[str] = None
    start_line: Optional[int] = Field(default=None, ge=1)
    end_line: Optional[int] = Field(default=None, ge=1)
    rule: str                                       # extractor rule or resolver rule that produced the record
    provenance: Literal["ast", "config", "manifest", "text", "static_resolution", "file_inventory"]
    confidence: Confidence = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _origin_matches_prefix(self) -> "EvidenceRef":
        if self.id.startswith("ev_") != (self.artifact == "parsed/repository_evidence.json"):
            raise ValueError("ev_ ids belong to repository_evidence.json, be_ ids to every other artifact")
        if (self.end_line or 0) < (self.start_line or 0):
            raise ValueError("end_line before start_line")
        return self


# ===========================================================================
# Inventory
# ===========================================================================

class FileEntry(_Model):
    """One ingested file.  Origin: ``manifest.json``."""
    path: str
    language: str
    kind: Literal["source", "other"]                # other = documentation, manifests, configuration
    context: Context
    blob_sha: str
    size_bytes: int = Field(ge=0)
    parse_status: Literal["parsed", "failed", "missing", "not_applicable"]
    component_id: str


class UnresolvedCall(_Model):
    """A call whose target was not established.  Not a relationship: it has no target and must not be drawn as one."""
    name: str                                       # as written, e.g. "self.repo.save"
    reason: str                                     # Phase 1B reason, or "name_only" (see builder.structure)
    line: Optional[int] = Field(default=None, ge=1) # None when the parser does not know the exact line


class Symbol(_Model):
    """A function, method or class.  Id and lines are Phase 1B's, origin ``parsed/call_graph.json``."""
    id: str
    qualified_name: str
    name: str
    kind: Literal["function", "method", "class"]
    file: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    parent: Optional[str] = None                    # enclosing class or function symbol
    component_id: str
    evidence_ids: list[str] = Field(default_factory=list)      # Phase 2 findings located in this symbol
    unresolved_calls: list[UnresolvedCall] = Field(default_factory=list)
    library_calls: int = 0                          # calls into imported external packages: known, but outside the repository


class Dependency(_Model):
    """A declared package.  ``usage_level`` keeps Phase 2's ladder: declared < imported < initialized < operation."""
    name: str
    ecosystem: str
    version: Optional[str] = None
    scope: str
    technology: Optional[str] = None
    kind: Optional[str] = None
    usage_level: UsageLevel
    imported_in_files: Optional[int] = None
    component_id: str
    evidence_ids: list[str] = Field(min_length=1)


class Framework(_Model):
    """A framework, with how far its use was observed.  ``declared`` alone means exactly that."""
    name: str
    kind: str
    usage_level: UsageLevel
    component_id: str
    evidence_ids: list[str] = Field(min_length=1)


class Inventory(_Model):
    languages: dict[str, int]                       # language -> ingested source files
    frameworks: list[Framework]
    runtimes: list[dict[str, Any]]                  # {name, version, component_id, evidence_ids}
    dependencies: list[Dependency]
    files: list[FileEntry]


# ===========================================================================
# Components and entry points
# ===========================================================================

class Trait(_Model):
    """One thing a component demonstrably does.  ``type`` is only a summary of these."""
    name: Literal["http_api", "ui", "worker", "cli", "packaged", "containerized"]
    evidence_ids: list[str] = Field(min_length=1)


class Component(_Model):
    id: str = Field(pattern=r"^cmp:.+$")
    name: str
    path: str                                       # "." for the repository root
    type: ComponentType
    boundary: Literal["repository_root", "project", "directory"]
    parent_id: Optional[str] = None
    boundary_rule: str                              # why this directory is a component
    classification_rule: str                        # why it has this type
    confidence: Confidence = Field(ge=0, le=1)      # of the classification
    traits: list[Trait] = Field(default_factory=list)
    languages: dict[str, int] = Field(default_factory=dict)
    file_paths: list[str] = Field(default_factory=list)        # files owned directly, not those of child components
    symbol_count: int = 0                           # RepoBlueprint.symbols_of(id) lists them
    responsibility: Optional[str] = None            # quoted from the package docstring; never generated
    responsibility_evidence_id: Optional[str] = None
    evidence_ids: list[str] = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)


class RouteInfo(_Model):
    method: Optional[str] = None                    # None = any method
    path: Optional[str] = None
    full_paths: list[str] = Field(default_factory=list)        # with the prefixes of known mounts
    framework: Optional[str] = None


class EntryPoint(_Model):
    """A place where execution enters the repository's code.

    ``verification`` is ``verified`` only when the evidence itself starts execution; weaker candidates stay
    ``candidate`` and are never promoted.
    """
    id: str = Field(pattern=r"^ep_[0-9a-f]{16}$")
    type: EntryPointType
    name: str
    file: str
    line: int = Field(ge=1)
    component_id: str
    handler_symbol: Optional[str] = None
    handler_resolution: Literal["established", "unresolved", "no_symbol"]     # no_symbol: module-level or inline code
    verification: Literal["verified", "candidate"]
    context: Context
    confidence: Confidence = Field(ge=0, le=1)
    route: Optional[RouteInfo] = None
    schedule: Optional[str] = None
    evidence_ids: list[str] = Field(min_length=1)


# ===========================================================================
# External systems
# ===========================================================================

class ClientUsage(_Model):
    """Evidence per rung of the ladder, so "declared" can never be read as "used"."""
    declared: list[str] = Field(default_factory=list)
    initialized: list[str] = Field(default_factory=list)
    operation: list[str] = Field(default_factory=list)
    definition: list[str] = Field(default_factory=list)        # models, repositories


class DataStore(_Model):
    """Use of one database client by one component.  Not a server: two components may reach the same database."""
    id: str
    client: str                                     # "aiosqlite", "SQLAlchemy"
    databases: list[str] = Field(default_factory=list)         # engines established by evidence; empty = unknown
    unidentified_connections: int = 0               # connections whose engine is decided at run time: the list above may be incomplete
    component_id: str
    usage_level: UsageLevel
    operations: dict[str, int] = Field(default_factory=dict)   # read / write / update / delete / ... -> occurrences
    targets: list[str] = Field(default_factory=list)           # tables, collections, models named in code
    usage: ClientUsage
    confidence: Confidence = Field(ge=0, le=1)


class ExternalService(_Model):
    """A destination of outgoing HTTP.  ``scope`` is never ``external`` unless the host was read from the code."""
    id: str
    name: str
    host: Optional[str] = None
    scope: Literal["external", "internal", "unknown"]
    base_urls: list[str] = Field(default_factory=list)         # scheme + host only
    known_service: Optional[str] = None
    env_vars: list[str] = Field(default_factory=list)          # names only
    clients: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)
    calling_symbols: list[str] = Field(default_factory=list)
    confidence: Confidence = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1)


class Broker(_Model):
    """Use of one messaging client by one component."""
    id: str
    client: str                                     # "Celery", "KafkaJS"
    systems: list[str] = Field(default_factory=list)           # "Redis", "Kafka"; empty = unknown
    component_id: str
    usage_level: UsageLevel
    usage: ClientUsage
    confidence: Confidence = Field(ge=0, le=1)


class Channel(_Model):
    """A queue or topic.  Sides are matched by the same literal name in the same system, hence ``inferred``."""
    id: str
    name: Optional[str] = None                      # None = the code does not say; such a channel links nothing
    system: str
    kind: Optional[str] = None                      # queue | pubsub
    producers: list[str] = Field(default_factory=list)         # symbol ids, or file paths for module-level code
    consumers: list[str] = Field(default_factory=list)
    link: Literal["inferred", "unresolved"]         # inferred = both sides seen; unresolved = one side missing
    evidence_ids: list[str] = Field(min_length=1)


class Infrastructure(_Model):
    """Something a configuration file describes.  ``runtime`` is constant: static analysis cannot see a deployment."""
    id: str
    kind: str                                       # compose_service, container_build, ci_workflow, k8s_resource ...
    name: str
    technology: Optional[str] = None
    file: str
    context: Context
    status: Literal["configured"] = "configured"
    runtime: Literal["not_observed"] = "not_observed"
    attributes: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(min_length=1)


# ===========================================================================
# Relationships
# ===========================================================================

class EntityRef(_Model):
    kind: EntityKind
    id: str


class Relationship(_Model):
    id: str = Field(pattern=r"^br_[0-9a-f]{16}$")
    type: RelationshipType
    source: EntityRef
    target: Optional[EntityRef] = None              # None unless exactly one target is known
    candidates: list[EntityRef] = Field(default_factory=list)  # ambiguous only
    resolution: Resolution
    confidence: Confidence = Field(ge=0, le=1)
    rule: str
    evidence_ids: list[str] = Field(min_length=1)
    explanation: Optional[str] = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _target_fits_resolution(self) -> "Relationship":
        if self.resolution in ("established", "inferred"):
            if self.target is None or self.candidates:
                raise ValueError(f"{self.resolution} relationship needs exactly one target")
        elif self.target is not None:
            raise ValueError(f"{self.resolution} relationship must not name a target")
        if self.resolution == "ambiguous" and len(self.candidates) < 2:
            raise ValueError("ambiguous relationship needs at least two candidates")
        return self


# ===========================================================================
# Completeness
# ===========================================================================

class Unknown(_Model):
    """Something the analysis noticed and could not establish."""
    kind: str
    subject: str
    detail: str
    evidence_ids: list[str] = Field(default_factory=list)


class Stage(_Model):
    name: str
    status: Literal["ok", "partial", "failed", "missing"]
    version: Optional[str] = None
    detail: Optional[str] = None


class Completeness(_Model):
    """What was and was not understood.  Counts only: there is deliberately no overall score.

    ``status`` answers "did every stage finish on everything it supports?".  It does not say how many calls were
    resolved (``calls``) nor what the analysis cannot see by design (``limitations``).
    """
    status: Literal["complete", "partial"]
    reasons: list[str]                              # why it is partial
    stages: list[Stage]
    missing_artifacts: list[str]
    files: dict[str, Any]
    calls: dict[str, Any]
    imports: dict[str, int]
    entities: dict[str, int]
    findings: dict[str, int]
    relationships_by_type: dict[str, int]
    relationships_by_resolution: dict[str, int]
    limitations: list[str]
    warnings: list[str]


# ===========================================================================
# The document
# ===========================================================================

class Generation(_Model):
    """Facts about this run.  Not part of the content hash."""
    generated_at: str
    duration_ms: float


class RepoBlueprint(_Model):
    schema_version: Literal[2] = 2
    content_hash: str = ""                          # sha256 of everything except generation and ingestion circumstances
    generation: Generation
    snapshot: Snapshot
    content_fingerprint: str                        # hash of all (path, blob sha) pairs
    reproducible: bool                              # pinned to a commit: someone else can rebuild exactly this
    analyzer_versions: dict[str, str]
    sources: list[SourceArtifact]
    completeness: Completeness
    inventory: Inventory
    components: list[Component]
    entry_points: list[EntryPoint]
    data_stores: list[DataStore]
    external_services: list[ExternalService]
    brokers: list[Broker]
    channels: list[Channel]
    infrastructure: list[Infrastructure]
    symbols: list[Symbol]
    relationships: list[Relationship]
    unknowns: list[Unknown]
    coverage: list[dict[str, Any]]                  # Phase 2's supported / unsupported pattern table
    confidence_rules: dict[str, dict[str, Any]]     # rule -> {value, meaning}
    evidence: dict[str, EvidenceRef]

    # ------------------------------------------------------------------ views
    def describe_evidence(self, evidence_id: str) -> dict[str, Any]:
        """Everything known about one evidence id, joined with its artifact's schema version and the source commit."""
        ref = self.evidence[evidence_id]
        src = next(s for s in self.sources if s.name == ref.artifact)
        return {**ref.model_dump(), "schema_version": src.schema_version, "producer": src.producer,
                "commit_sha": self.snapshot.commit_sha}

    def symbols_of(self, component_id: str) -> list[Symbol]:
        """Symbols in files the component owns directly."""
        return [s for s in self.symbols if s.component_id == component_id]
