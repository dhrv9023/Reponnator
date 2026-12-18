"""
architecture/api_links.py — which backend route an HTTP request of the same repository goes to (Phase 5).

A request is linked to a route only if

* the request stays inside the system (relative URL, ``localhost``, a private address, a service name) — a request to a
  public host is never matched to a local route;
* its HTTP method is known and equal (a route without a method accepts any);
* every path segment matches: equal text, or a route parameter (``{id}``, ``<id>``, ``:id``) against anything.  A part of
  the request that is computed at run time (``{}``) only matches a route parameter, never a fixed segment: ``/repos/{}``
  could be ``/repos/ingest``, and that is not known;
* exactly one verified route matches.  Several → listed as ambiguous; none → listed as unmatched.

The result is always ``inferred`` (rule ``api_route_match``): the code names an address, it cannot show which process
answers there.  Nothing is matched by function or file name.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Optional

from architecture.support import Index

RULE = "api_route_match"          # meaning: support.DERIVED_RULES
CONFIDENCE = 0.7
_PARAM = re.compile(r"^(\{[^}]*\}|<[^>]*>|:\w+)$")


@dataclasses.dataclass(frozen=True)
class ApiLink:
    request: str                     # Phase 2 finding id of the request
    entry: str                       # entry point id of the route
    source_file: str
    source_symbol: Optional[str]     # None for module-level code
    method: str
    path: str
    route: str                       # "GET /api/repos/{repo_key}"
    evidence: tuple[str, ...]        # request finding + route evidence


@dataclasses.dataclass
class Matching:
    links: list[ApiLink]
    ambiguous: list[tuple[str, list[str]]]       # (request finding id, matching entry ids)
    unmatched: list[str]                         # request finding ids inside the system that match no route


def _segments(path: str) -> list[str]:
    return [s for s in path.split("?")[0].strip("/").split("/") if s]


def path_matches(request: str, route: str) -> bool:
    """True if a request path can only mean this route path (see module docstring)."""
    a, b = _segments(request), _segments(route)
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if _PARAM.match(y):
            continue
        if "{" in x or x != y:
            return False
    return True


def match(ix: Index) -> Matching:
    routes = [e for e in ix.bp.entry_points if e.route is not None and e.verification == "verified" and e.context == "application"]
    found = Matching([], [], [])
    for f in sorted(ix.evidence_findings("external_http"), key=lambda f: f["id"]):
        a = f["attributes"]
        if f["subtype"] != "request" or f["source"]["context"] != "application" or not a.get("path") or a.get("destination_scope") not in ("internal", "same_origin"):
            continue
        method = (a.get("method") or "").upper()
        hits = [e for e in routes if method and (e.route.method is None or e.route.method.upper() == method) and any(path_matches(a["path"], p) for p in (e.route.full_paths or [e.route.path or ""]))]
        if len(hits) == 1:
            e = hits[0]
            found.links.append(ApiLink(f["id"], e.id, f["source"]["file"], f["source"]["symbol_id"] if f["source"]["symbol_id"] in ix.symbols else None, method, a["path"],
                                       f"{e.route.method or 'ANY'} {(e.route.full_paths or [e.route.path or '?'])[0]}", (f["id"], *e.evidence_ids)))
        elif hits:
            found.ambiguous.append((f["id"], [e.id for e in hits]))
        else:
            found.unmatched.append(f["id"])
    return found
