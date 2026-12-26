"""
rag/tokenization.py — BM25 tokens for source code and questions about it.

The same function tokenizes chunks and queries. For each identifier it keeps the whole name, so an exact lookup
still matches on a rare token, and adds its words. Every token is stemmed, whole names included: a name typed
in lowercase ("tavilysearchapiwrapper") must produce the same token as the one indexed from the source.

    TavilySearchAPIWrapper -> tavilysearchapiwrapp, tavili, search, api, wrapper
    parseHTTPResponse      -> parsehttprespons, pars, http, respons
    process_payment        -> process_pay, process, payment

Word boundaries: "_", ".", any punctuation, lower→Upper, the end of an acronym (HTTP|Response) and letter↔digit
(model|2|config; the letters of a trailing number are also kept: oauth2 → oauth). One-letter parts and bare
numbers inside an identifier are dropped as noise. Plain words are only lowercased and stemmed.

The BM25 index is built in memory from chunks.jsonl each time a retriever loads, so there is no stored index to
migrate. TOKENIZER_VERSION is part of the answer-cache key: change it whenever the tokens change.
"""

import re
from functools import lru_cache

TOKENIZER_VERSION = "identifier-2"      # 1 was: lowercase, split on spaces, stem

_RUN = re.compile(r"\w+(?:\.\w+)*")
_WORD = re.compile(r"[A-Z]+s(?![a-z])|[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_TRAILING_NUMBER = re.compile(r"([A-Za-z]{2,}?)\d+")

try:
    from nltk.stem import PorterStemmer
    _stemmer = PorterStemmer()
except Exception:                       # unstemmed tokens still match each other
    _stemmer = None


@lru_cache(maxsize=200_000)
def _stem(word: str) -> str:
    return _stemmer.stem(word) if _stemmer else word


def _stem_rejoined(word: str) -> str:
    """Porter cuts a doubled final consonant from "added" and "adding" but not from "add", so they never match."""
    stem = _stem(word)
    return stem + stem[-1] if len(stem) == 2 and word.startswith(stem + stem[-1]) else stem


def tokenize(text: str, stem=_stem) -> list[str]:
    """Tokens of ``text``, in order, repeats kept (BM25 counts them)."""
    tokens: list[str] = []
    for run in _RUN.findall(text):
        segments = run.split(".")
        if len(segments) > 1:
            tokens.append(stem(run.lower()))
        for segment in segments:
            core = segment.strip("_")
            if not core:
                continue
            if not core.isascii():
                tokens.append(core.lower())
                continue
            words = _WORD.findall(core)
            if words == [core]:                                   # an ordinary word or a number
                if len(core) > 1 or core.isdigit():
                    tokens.append(stem(core.lower()))
                continue
            tokens.append(stem(segment.lower()))                 # the whole identifier
            for piece in core.split("_"):
                if piece and piece != segment and len(_WORD.findall(piece)) > 1:
                    tokens.append(stem(piece.lower()))
                    number = _TRAILING_NUMBER.fullmatch(piece)
                    if number:
                        tokens.append(stem(number.group(1).lower()))
            tokens.extend(stem(w.lower()) for w in words if len(w) > 1 and not w.isdigit())
    return tokens


def tokenize_rejoined(text: str) -> list[str]:
    """``tokenize`` with "added"/"adding" kept as "add". Opt-in: BM25_REJOIN_DOUBLED_STEMS."""
    return tokenize(text, _stem_rejoined)


def whitespace_tokenize(text: str) -> list[str]:
    """Version 1, kept so the benchmark can measure the change."""
    return [_stem(t) for t in text.lower().split()]
