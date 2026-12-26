"""
rag/named_values.py — constants written outside any function: ``const defaultRetryOptions = {…}``, ``#define VECTOR_DELIMITER ','``.

The index holds functions and classes, so "how often is a request retried by default?" found the code that uses the default and not the
line that sets it.  The names of such constants are compared with the words of the question; two words in common are needed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_LINES = 16
MAX_FILE_CHARS = 400_000
_NAME = r"([A-Za-z_$][\w$]*)"
_START = {
    "py": re.compile(rf"^{_NAME}\s*(?::[^=\n]+)?=(?!=)\s*\S"),
    "js": re.compile(rf"^(?:export\s+)?(?:const|let|var)\s+{_NAME}\s*(?::[^=\n]+)?=(?!=|>)\s*\S"),
    "c": re.compile(rf"^\s*#\s*define\s+{_NAME}(?!\()\s+\S|^\s*(?:(?:static|inline|extern)\s+)*const(?:expr)?\s+[\w:<>\s*&]*?\b{_NAME}\s*(?:\[\w*\])?\s*=(?!=)"),
    "java": re.compile(rf"^\s*(?:(?:public|private|protected|static|final)\s+)*static\s+(?:final\s+)?[\w<>\[\], ]+\s{_NAME}\s*=(?!=)"),
    "go": re.compile(rf"^(?:const|var)\s+{_NAME}\b[^=\n]*=(?!=)"),
}
_GO_BLOCK = re.compile(r"^(?:const|var)\s*\(\s*$")
_GO_IN_BLOCK = re.compile(rf"^\t{_NAME}\b[^=\n]*=(?!=)\s*\S")
_KIND = {"py": "py", "js": "js", "jsx": "js", "mjs": "js", "cjs": "js", "ts": "js", "tsx": "js", "mts": "js", "c": "c", "h": "c", "cc": "c", "cpp": "c", "cxx": "c",
         "hpp": "c", "hh": "c", "java": "java", "go": "go"}
_FUNCTION = re.compile(r"=\s*(?:async\s*)?(?:function\b|\([^()]*\)\s*(?::[^=]+)?=>|\w+\s*=>)")
_STOP = set("""a an and are as at be by can could did do does for from get had has have how if in into is it its many many me much my no not of on or our set
that the their then there this to use used uses using was we what when where which who why will with would you your function method class value file code""".split())


@dataclass(frozen=True)
class NamedValue:
    name: str
    start: int
    end: int
    words: frozenset


def stem(word: str) -> str:
    """``retried``, ``retries``, ``retrying`` and ``retry`` are one word here."""
    w = word.lower()
    for ending, instead in (("ied", "y"), ("ies", "y"), ("ing", ""), ("ed", ""), ("es", "e"), ("s", "")):
        if w.endswith(ending) and len(w) - len(ending) + len(instead) >= 3 and not w.endswith("ss"):
            return (w[:-len(ending)] + instead).rstrip("e")
    return w.rstrip("e") if len(w) > 3 else w


def words_of(text: str) -> frozenset:
    """The stems in a name or a sentence: ``defaultRetryOptions`` → default, retry, option."""
    parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", text)
    return frozenset(stem(p) for p in parts if len(p) > 1 and p.lower() not in _STOP)


def named_values(path: str, lines: list[str]) -> list[NamedValue]:
    """The constants of one file, each with the lines it covers."""
    kind = _KIND.get(path.rsplit(".", 1)[-1].lower())
    if kind is None or sum(map(len, lines)) > MAX_FILE_CHARS:
        return []
    out, block = [], False
    for i, line in enumerate(lines):
        if kind == "go":                                              # const ( … ) with one name on each line
            block = bool(_GO_BLOCK.match(line)) or block and not line.startswith(")")
        m = (_GO_IN_BLOCK if block else _START[kind]).match(line)
        if not m or _FUNCTION.search(line):
            continue
        name, depth, end = next(g for g in m.groups() if g), 0, i
        for end in range(i, min(i + MAX_LINES, len(lines))):          # to the closing bracket; brackets inside strings are rare enough here
            depth += sum(lines[end].count(c) for c in "([{") - sum(lines[end].count(c) for c in ")]}")
            if depth <= 0 and not lines[end].rstrip().endswith(("\\", "=")):
                break
        out.append(NamedValue(name, i + 1, end + 1, words_of(name)))
    return out
