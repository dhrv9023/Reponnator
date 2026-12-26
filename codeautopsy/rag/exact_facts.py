"""
rag/exact_facts.py — are the exact things an answer says written in the code the model was given?

A sentence can be close to the code and still have the route wrong; the entailment model does not see that, and a string comparison does.
Checked: route paths, code names, numbers and quoted code.  The result is only about the retrieved code: "not written there" is not
"wrong", because the thing can be elsewhere in the repository, or worked out from what is there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from http import HTTPStatus

FENCE = re.compile(r"```[^\n]*\n(.*?)(?:```|\Z)", re.S)
_TICKS = re.compile(r"`([^`\n]+)`")
_PATH = re.compile(r"(?<![\w.:/<>}\])*])(/[A-Za-z{<][\w/<>:{}.*-]*)")
_FILE = re.compile(r"\.[A-Za-z]{1,5}$")
_SNAKE = re.compile(r"\b(?:[A-Za-z][A-Za-z0-9]*_\w+|_\w{2,})\b")
_NUMBER = re.compile(r"(?<![\w.:/-])(\d{2,}|\d+\.\d+|\d+(?:\.\d+)?e-?\d+)(?![\w/-]|\.\d)")
_SPOT = re.compile(r"\(?\b(?:lines?|L)\s*\d+(?:\s*(?:-|–|to|and)\s*\d+)?\)?|:\d+(?:-\d+)?\b", re.I)
_LANGUAGE = {"none", "true", "false", "null", "self", "cls", "undefined", "this", "str", "int", "float", "bool", "dict", "list", "tuple", "set", "bytes", "string",
             "number", "boolean", "object", "get", "post", "put", "patch", "delete", "python", "javascript", "typescript"}
#: 500 -> how code writes it by name: http.StatusInternalServerError, HTTPStatus.INTERNAL_SERVER_ERROR, HttpResponseNotFound, SC_NOT_FOUND
_STATUS = {str(s.value): re.compile(r"(?:status|httpresponse|\bsc)[._:]*(?:http_)?(?:\d{3}_)?" + s.name.replace("_", "_?") + r"(?![A-Za-z])", re.I) for s in HTTPStatus}


@dataclass
class Facts:
    found: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)       # names and routes that are not written in the code found
    numbers: list[str] = field(default_factory=list)       # numbers that are not written there
    nearby: dict[str, str] = field(default_factory=dict)   # a missing route -> the similar route that is written there


def _shape(path: str) -> str:
    """``/users/<int:id>/`` and ``/users/{user_id}`` have the same shape."""
    return "/" + re.sub(r"<[^>]*>|\{[^}]*\}|(?<=/):\w+", "{}", path).strip("/. ")


def _packed(text: str) -> str:
    """Code without its spacing and its choice of quotes."""
    return re.sub(r"\s+", "", text).replace("'", '"')


class Code:
    """The code given to the model, prepared for lookups."""

    def __init__(self, text: str):
        self.text = text
        self.words = {w.lower() for w in re.findall(r"\w+", text)}
        self.packed = _packed(text)
        written = re.findall(r"""["'](\^?/?[\w<{][^"'\s]*/?[^"'\s]*|/)["']""", text) + re.findall(r"Registered route: (?:[A-Z]+ )?(\S+)", text)
        self.routes = {_shape(w): (w if w.startswith("/") else "/" + w) for w in reversed(written) if ("/" in w or "<" in w) and not _FILE.search(w) and "://" not in w}

    def has(self, name: str) -> bool:
        """``NotFound`` is written in ``HttpResponseNotFound``; a snake_case name has to be there whole."""
        return all(p in self.words or len(p) >= 6 and "_" not in p and any(w.endswith(p) for w in self.words) for p in re.findall(r"\w+", name.lower()))

    def has_number(self, number: str) -> bool:
        """Written there, or written in a smaller unit ("10 minutes" for ``600``), or as the name of that HTTP status and of no other."""
        if number in _STATUS and _STATUS[number].search(self.text):
            return True
        same = [number] if not number.isdigit() else [number, *(str(int(number) * unit) for unit in (60, 3600, 86400, 1000))]
        return any(re.search(rf"(?<![\w.]){re.escape(n)}(?![\w.]*\d)", self.text) for n in same)

    def near(self, path: str) -> str | None:
        parts = _shape(path).split("/")[1:]
        best = None
        for shape, written in self.routes.items():
            other = shape.split("/")[1:]
            short, long = sorted((parts, other), key=len)
            if any(p != "{}" for p in short) and long[len(long) - len(short):] == short and (best is None or len(shape) > len(best[0])):
                best = (shape, written)
        return best[1] if best else None


def check(sentence: str, code: Code, question: str = "") -> Facts:
    """The exact things in one sentence.  What the reader typed in the question is not a claim of the answer."""
    facts, asked = Facts(), question.lower()
    text = _SPOT.sub(" ", sentence)
    paths = [p.rstrip(".,;:") for p in _PATH.findall(text)]
    for path in dict.fromkeys(p for p in paths if not _FILE.search(p) and len(p) > 2):
        if path.lower() in asked:
            continue
        if _shape(path) in code.routes or path.strip("/") in code.text:
            facts.found.append(path)
        else:
            facts.missing.append(path)
            near = code.near(path)
            if near:
                facts.nearby[path] = near
    names = []
    for tick in _TICKS.findall(text):
        if _PATH.search(" " + tick) or " " in tick.strip() and not re.search(r"[(=.\[]", tick):
            continue
        tick = re.sub(r"\"[^\"]*\"|'[^']*'", " ", tick)
        names += re.findall(r"[A-Za-z_][\w.]*\w|[A-Za-z_]\w*", tick) if not re.fullmatch(r"[\w./-]+", tick.strip()) else [tick.strip()]
    names += _SNAKE.findall(_TICKS.sub(" ", _PATH.sub(" ", text)))
    for name in dict.fromkeys(names):
        if len(name) < 3 or name.lower() in _LANGUAGE or name.lower() in asked or not re.search(r"[A-Za-z]", name):
            continue
        (facts.found if code.has(name) else facts.missing).append(name)
    for number in dict.fromkeys(_NUMBER.findall(text)):
        if number not in asked:
            (facts.found if code.has_number(number) else facts.numbers).append(number)
    return facts


def misquoted(answer: str, code: Code) -> list[str]:
    """Lines shown as code that are not in the code found, ignoring spacing, the kind of quotes, comments and "..."."""
    out = []
    for block in FENCE.findall(answer):
        for line in block.splitlines():
            bare = re.sub(r"\s+(?:#|//).*$", "", line).strip()
            packed = _packed(bare)
            if len(packed) < 5 or bare.startswith(("#", "//", "*", "...", "$", "/*", "<!--")) or "..." in bare or not re.search(r"\w", bare):
                continue
            if packed not in code.packed and packed.rstrip(",") not in code.packed:
                out.append(bare)
    return out
