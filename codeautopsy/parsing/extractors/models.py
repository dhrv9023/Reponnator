"""
parsing/extractors/models.py — the evidence data contract (Phase 2).

``repository_evidence.json`` is a list of *findings* (one observed fact each) and
*relationships* (typed links between symbols, findings and configured services).

Two axes are kept apart on purpose:

``observation``  WHAT KIND of fact was seen, weakest to strongest for "is this used?":
                 ``declared`` (a manifest names it) < ``imported`` < ``initialized`` (a client /
                 engine is created) < ``operation`` (a query, request, publish ... is written in code).
                 ``definition`` (route, model, task) and ``configured`` (Docker, CI ...) are
                 statements about code/config structure, not about runtime.
``confidence``   how sure we are that THIS fact is what we say it is — always a fixed value
                 looked up from a named rule (policy.py), never a guess and never from an LLM.

So a ``psycopg`` line in requirements.txt is a *high-confidence* ``declared`` finding: we are sure
it is declared, and it says nothing about whether anything talks to PostgreSQL.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from typing import Any, Optional

#: Version of repository_evidence.json.  Bump when a reader of the old layout would be misled.
EVIDENCE_SCHEMA_VERSION = 1

CATEGORIES = ("api_route", "database", "external_http", "messaging", "infrastructure", "dependency")
OBSERVATIONS = ("declared", "imported", "initialized", "operation", "definition", "configured")
#: resolved   every structured field that matters was read from source
#: partial    the fact is certain but some field is unknown (null), e.g. a dynamic URL
#: unresolved a reference (handler, mount target ...) could not be tied to a definition
RESOLUTIONS = ("resolved", "partial", "unresolved", "ambiguous")


@dataclasses.dataclass
class SourceRef:
    file: str
    start_line: int
    end_line: int
    symbol_id: Optional[str] = None     # Phase 1B id of the function containing (or being) the evidence
    context: str = "application"        # application | test | example   (from the path)


@dataclasses.dataclass
class Finding:
    category: str
    subtype: str
    name: str
    technology: Optional[str]
    source: SourceRef
    observation: str
    rule: str                            # confidence rule, see policy.CONFIDENCE
    confidence: float
    provenance: str                      # ast | config | manifest | text
    resolution: str = "resolved"
    attributes: dict[str, Any] = dataclasses.field(default_factory=dict)
    evidence: list[dict] = dataclasses.field(default_factory=list)   # [{file,start_line,end_line,snippet_hash}]
    extractor: str = ""
    id: str = ""

    def identity(self) -> str:
        """What makes this finding "the same finding": no line numbers, so an edit elsewhere in the file keeps the id."""
        return json.dumps([self.category, self.subtype, self.technology, self.source.file, self.source.symbol_id,
                           self.name, self.attributes.get("method"), self.attributes.get("path"),
                           self.attributes.get("operation"), self.attributes.get("channel")], sort_keys=True, default=str)


@dataclasses.dataclass
class Relationship:
    type: str                            # handled_by | reads_from | writes_to | calls_external | enqueues | ...
    source: str                          # symbol id, finding id
    target: Optional[str]                # symbol id, finding id; None when unresolved
    resolution: str
    confidence: float
    rule: str
    evidence: list[str] = dataclasses.field(default_factory=list)    # finding ids that justify it
    attributes: dict[str, Any] = dataclasses.field(default_factory=dict)
    id: str = ""


def _digest(prefix: str, text: str) -> str:
    return f"{prefix}_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def assign_ids(findings: list[Finding]) -> None:
    """Give every finding a reproducible id.

    id = hash(identity, n) where ``n`` numbers otherwise identical findings in source order
    (two ``requests.get`` of the same URL in one function are #0 and #1).
    """
    seen: dict[str, int] = {}
    for f in sorted(findings, key=sort_key):
        key = f.identity()
        n = seen.get(key, 0)
        seen[key] = n + 1
        f.id = _digest("ev", f"{key}#{n}")


def relationship_id(r: Relationship) -> str:
    return _digest("rel", json.dumps([r.type, r.source, r.target, r.evidence, r.attributes], sort_keys=True, default=str))


def sort_key(f: Finding):
    return (CATEGORIES.index(f.category), f.source.file, f.source.start_line, f.subtype, f.name,
            json.dumps(f.attributes, sort_keys=True, default=str))


def to_dict(x) -> dict:
    d = dataclasses.asdict(x)
    return {"id": d.pop("id"), **d}
