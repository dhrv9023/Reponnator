"""
story/schema.py — the evidence-backed story (Phase 5).

A story is a list of **claims**.  Every claim cites **facts**; every fact cites **references**.

    reference  ->  a blueprint evidence id (``ev_`` / ``be_``), a README/manifest passage (``doc_``) or an analysis total (``an_``)
    fact       ->  a sentence the code builds from references, never from a model (``F01`` ...)
    claim      ->  a sentence the model writes from facts, or a fact stated directly when the model failed or left a gap

The model sees fact ids only.  It cannot cite a reference that the fact sheet does not hold, and every claim it writes is
checked twice: by deterministic rules (story/validate.py) and by a second model call that judges whether the cited facts
support it (story/verify.py).  The second check is a filter, not a proof.

Versions recorded on every story (a story is never shown as current when one of them changed):

* ``STORY_SCHEMA_VERSION`` — shape of this file.  1 was the Phase 7 narrative (``story_output.json``); 2 is this one.
* ``FACTS_VERSION``        — rules that turn a blueprint into facts.
* ``PROMPT_VERSION``       — the two prompts in story/generate.py and story/verify.py.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

STORY_SCHEMA_VERSION = 2
FACTS_VERSION = 2
PROMPT_VERSION = "5.1"          # 5.1: claim types listed explicitly; fact kinds are not claim types

FactKind = Literal["documented", "observed", "discrepancy", "gap"]
ClaimType = Literal["documented", "observed", "inferred", "not_established"]
Support = Literal["supported", "partially_supported", "unsupported", "uncertain", "not_run"]

#: (id, number, title, what it is for).  The order is the order on the page.
SECTIONS: list[tuple[str, str, str, str]] = [
    ("mission", "01", "The Mission", "what the project says it is for, and what the code shows it does"),
    ("blueprint", "02", "The Blueprint", "components, languages and frameworks, and how the parts connect"),
    ("journey", "03", "The Journey", "how a request moves through the code, and where tracing stops"),
    ("characters", "04", "The Characters", "the data stores, external services, queues and main components"),
    ("choices", "05", "The Engineering Choices", "technologies and configuration: documented, observed and inferred kept apart"),
    ("weak_points", "06", "The Weak Points and Unknowns", "what the analysis could not establish, and where documentation and code disagree"),
    ("verdict", "07", "The Verdict", "a short summary of what is established and what is not"),
]
SECTION_IDS = [s[0] for s in SECTIONS]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ViewRef(_Model):
    """A place in the architecture views: ``?view=architecture&arch=<view>&node=<node>`` (``edge`` for a relationship, ``entry`` for the flow view)."""
    view: Literal["components", "context", "flow", "deployment"]
    node: Optional[str] = None
    edge: Optional[str] = None
    entry: Optional[str] = None
    expanded: list[str] = Field(default_factory=list)   # what must be open for the node to be visible (as architecture search gives it)
    label: str


class Reference(_Model):
    """One thing a fact rests on.  ``kind`` says how to check it."""
    id: str
    kind: Literal["evidence", "doc", "analysis"]
    label: str                                       # what it is, in a few words
    file: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    quote: Optional[str] = None                      # doc: the passage, redacted
    quote_sha: Optional[str] = None                  # doc: sha256 of the exact lines, checked against the file
    rule: Optional[str] = None                       # evidence: extractor / resolver rule
    provenance: Optional[str] = None                 # evidence: ast, config, manifest, text, static_resolution, file_inventory
    confidence: Optional[float] = None
    source_url: Optional[str] = None                 # GitHub, pinned to the analysed commit; None when not pinned
    view: Optional[ViewRef] = None


class Fact(_Model):
    id: str = Field(pattern=r"^F\d{2,3}$")
    kind: FactKind
    basis: Literal["established", "inferred", "none"] = "established"   # observed facts about an inferred link say so
    topic: str                                       # e.g. "journey.coverage"; used for the sections that must cover it
    sections: list[str]                              # where it is most useful (a hint to the model, not a limit)
    text: str
    terms: list[str] = Field(default_factory=list)   # technology and entity names this fact allows a claim to use
    references: list[str] = Field(min_length=1)
    entities: list[str] = Field(default_factory=list)   # blueprint entity ids (cmp:, db:, svc:, ep_, ...)
    counts: dict[str, int] = Field(default_factory=dict)         # values the sentence states, as data: {"deps_imported": 4, ...} (story/structured.py)
    names: dict[str, list[str]] = Field(default_factory=dict)    # name lists the sentence summarises: {"declared_only": [...], "used": [...]}
    views: list[ViewRef] = Field(default_factory=list)


class FactSheet(_Model):
    facts_version: int = FACTS_VERSION
    repo: str
    commit_sha: Optional[str]
    pinned: bool
    blueprint_hash: str
    blueprint_status: str
    facts: list[Fact]
    references: dict[str, Reference]
    digest: str = ""                                 # sha256 of facts + references


class Check(_Model):
    layer_a: Literal["passed"] = "passed"            # rejected claims never reach a story
    layer_b: Support = "not_run"
    layer_b_reason: Optional[str] = None
    notes: list[str] = Field(default_factory=list)   # e.g. "rewritten as inference after an uncertain verdict"


class Claim(_Model):
    claim_id: str
    section_id: str
    text: str
    claim_type: ClaimType
    origin: Literal["model", "fact"]                 # fact = stated directly from a fact (model failed or omitted it)
    fact_ids: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)    # every reference behind the cited facts
    blueprint_refs: list[str] = Field(default_factory=list)
    views: list[ViewRef] = Field(default_factory=list)
    strength: Literal["strong", "moderate", "limited", "none"]   # evidence strength; not a probability
    check: Check
    limitations: list[str] = Field(default_factory=list)


class RejectedClaim(_Model):
    section_id: str
    text: str
    claim_type: str
    fact_ids: list[str]
    layer: Literal["A", "B"]
    reasons: list[str]


class Section(_Model):
    id: str
    number: str
    title: str
    purpose: str
    claims: list[Claim]
    links: list[ViewRef] = Field(default_factory=list)
    note: Optional[str] = None                       # e.g. why the section holds facts only


class Generation(_Model):
    mode: Literal["model", "facts_only"]
    provider: Optional[str] = None
    model: Optional[str] = None
    fixture: bool = False                            # written by a test stand-in, not by a language model
    prompt_version: str = PROMPT_VERSION
    facts_version: int = FACTS_VERSION
    started_at: str
    duration_s: float
    calls: list[dict] = Field(default_factory=list)  # one per model call: purpose, attempt, seconds, tokens, outcome
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    verification: Literal["ran", "not_run", "failed"]
    error: Optional[str] = None                      # why the model or the verifier did not produce a result
    cache_key: str


class Story(_Model):
    schema_version: Literal[2] = STORY_SCHEMA_VERSION
    status: Literal["complete", "partial", "unverified", "facts_only"]
    status_detail: str
    repo: str
    commit_sha: Optional[str]
    pinned: bool
    blueprint_hash: str
    fact_sheet_digest: str
    generation: Generation
    sections: list[Section]
    facts: list[Fact]
    references: dict[str, Reference]                 # every reference cited by a claim
    rejected: list[RejectedClaim] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)


class StoryEnvelope(BaseModel):
    """What GET /api/story/{repo_key} returns: the story, and whether it still describes the current analysis."""
    available: bool
    is_current: bool
    stale_reasons: list[str] = Field(default_factory=list)
    legacy: bool = False                             # only an old Phase 7 narrative exists; it is not shown
    story: Optional[Story] = None
    current_blueprint_hash: Optional[str] = None
    current_commit_sha: Optional[str] = None
    history: list[dict] = Field(default_factory=list)  # earlier generations: when, status, model, hash
