"""
parsing/extractors/redaction.py — nothing secret may reach repository_evidence.json.

Analysed repositories are untrusted and routinely contain real credentials.  Rules:

* connection strings are reduced to their scheme (-> technology) and a ``has_credentials`` flag;
* URLs lose userinfo, query VALUES (parameter names stay) and token-looking path segments;
* environment variables are recorded by NAME only, Kubernetes Secrets by name and key count only;
* the engine additionally passes every string attribute through :func:`redact_text`
  before writing, so an extractor that forgets is still covered;
* snippet hashes are computed over REDACTED text: hashing a raw ``PASSWORD=hunter2`` line would
  let anyone confirm a guessed password offline.

This is pattern-based and therefore best effort: a secret that looks like an ordinary word in an
ordinary field cannot be recognised.  That is why extractors copy so little free text at all.
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlsplit

MASK = "***"

_SECRET_NAME = re.compile(r"(pass(word|wd|phrase)?|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|credential|auth|dsn|signature)", re.I)
_USERINFO = re.compile(r"([a-z][a-z0-9+.\-]*://)[^/\s@'\"]+@", re.I)
_KNOWN_TOKENS = re.compile(
    r"(AKIA[0-9A-Z]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{20,}|xox[abposr]-[A-Za-z0-9-]{8,}|sk[-_](live|test|proj|ant)?[-_]?[A-Za-z0-9_-]{12,}"
    r"|rk_(live|test)_\w{8,}|AIza[0-9A-Za-z_\-]{20,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(\.[A-Za-z0-9_-]+)?)")
_BEARER = re.compile(r"\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{6,}", re.I)
_ASSIGN = re.compile(r"""(?ix)(\b[\w.-]*(?:pass(?:word|wd|phrase)?|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential)[\w.-]*\s*(?:=|:)\s*)(?!\$|\{\{|\d{1,6}[ ]*\*[ ]*\d)("[^"]*"|'[^']*'|[^\s,;&'"]+)""")
_FLAG = re.compile(r"(--?(?:password|passwd|token|secret|api-?key|requirepass)(?:=|\s+))(?!\$)(\S+)", re.I)
_LONG = re.compile(r"(?<![\w/+-])[A-Za-z0-9_+=-]{28,}(?![\w/+-])")


def is_secret_name(name: str) -> bool:
    return bool(_SECRET_NAME.search(name or ""))


def _looks_random(tok: str) -> bool:
    """Long token mixing letters and digits with many distinct characters (keys), unlike identifiers or words."""
    digits = sum(c.isdigit() for c in tok)
    return digits >= 4 and any(c.isalpha() for c in tok) and len(set(tok)) >= 12


def redact_text(text: str) -> str:
    """Mask credentials inside arbitrary text.  Idempotent."""
    if not text:
        return text
    out = _USERINFO.sub(rf"\1{MASK}@", text)
    out = _KNOWN_TOKENS.sub(MASK, out)
    out = _BEARER.sub(lambda m: f"{m.group(1)} {MASK}", out)
    out = _FLAG.sub(rf"\1{MASK}", out)
    out = _ASSIGN.sub(rf"\1{MASK}", out)
    return _LONG.sub(lambda m: MASK if _looks_random(m.group(0)) else m.group(0), out)


def safe_url(url: str) -> dict:
    """``{scheme, host, port, path, query_params, has_credentials}`` with nothing secret in it.

    ``{}`` placeholders (template holes) are allowed anywhere; a field containing one in the
    host position is reported as ``host: None`` because the destination is not static.
    """
    none = {"scheme": None, "host": None, "port": None, "path": None, "query_params": [], "has_credentials": False}
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return none
    if host and ("{" in host or "$" in host or "%" in host or host.startswith(".")):      # ".example.com": the first label was lost
        host = port = None
    segs = [MASK if _KNOWN_TOKENS.search(s) or (len(s) >= 16 and _looks_random(s)) else s for s in parts.path.split("/")]
    return {
        "scheme": parts.scheme or None, "host": host, "port": port,
        "path": redact_text("/".join(segs)) or None,
        "query_params": sorted({q.split("=")[0] for q in parts.query.split("&") if q and "{" not in q.split("=")[0]}),
        "has_credentials": "@" in parts.netloc,
    }


def dsn_info(dsn: str) -> dict:
    """Technology scheme of a connection string and whether it embeds credentials — never the string itself."""
    m = re.match(r"^([a-z][a-z0-9+.\-]*):", dsn or "", re.I)
    return {"scheme": m.group(1).lower() if m else None, "has_credentials": bool(_USERINFO.search(dsn or "") or re.search(r"password\s*=", dsn or "", re.I))}


def scrub(value):
    """Apply :func:`redact_text` to every string inside a JSON-like value (keys are left alone)."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: (MASK if isinstance(v, str) and is_secret_name(str(k)) and str(k) not in _SAFE_KEYS else scrub(v)) for k, v in value.items()}
    return value


#: attribute keys that contain a secret-ish word but hold names/flags by contract, never values
_SAFE_KEYS = {"secret_refs", "secret_name", "has_credentials", "auth_scheme"}


def optional_redact(text: Optional[str]) -> Optional[str]:
    return redact_text(text) if text is not None else None
