"""
rag/followup.py — what a question means inside its conversation, as text that search can use on its own.

"Which route calls it?" finds nothing useful by itself.  This module works out the subject from the user's OWN earlier questions and
writes it into the search text: "Which route calls User.follow?".  Rules only, no model call: the same conversation always gives the
same search.

What may come from where:

* the user's questions give the subject.  Only names typed by the user are looked up exactly;
* earlier answers can be wrong, so nothing they say is used as a fact.  A name from an answer is at most one more search word, and only
  if a symbol of that name exists in the index.  One exception: after "Which method does the opposite?", "it" is the method that answer
  named, because that is what the reader means, right or wrong;
* "the first method" and "the two classes" count through the names of the conversation, in the order they came up;
* a question that names its own subject starts afresh, so an old subject cannot crowd out the new one;
* when the subject cannot be known ("Compare A and B." - "What does it return?"), the reader is asked instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

MAX_WORDS, MAX_HINTS = 6, 4
CLARIFY = "I am not sure what you mean by"

_STOP = set("""a an and are as at be been being but by can could did do does doing for from had has have how i if in into is it its me my no not of
on or our please should so than that the their them then there these they this those to us was we were what when where which who whose why will
with would you your about after again all also any because before between both during each few just more most now only other out over same some such
too under until up very explain describe tell show find list give compare difference mean means happen happens exactly actually else long many much
work works working use uses used using call calls called define defined implement implemented handle handled get gets return returns
code codebase function functions method methods class classes file files module modules part thing value values line lines name project repository repo app""".split())
_CODE = re.compile(r"`([^`\n]{2,80})`|(?<![\w/])((?:[\w.-]+/)+[\w-]+\.[A-Za-z]{1,5})\b|((?<!\w)(?:(?:GET|POST|PUT|PATCH|DELETE)\s+)?/[A-Za-z][\w/<>:{}.-]*)|\b([A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)+)|\b(\w*[A-Za-z0-9]_\w+|_\w{2,})\b|\b([A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+)\b")
_FILE = re.compile(r"\.(?:py|jsx?|tsx?|go|rs|java|rb|php|c|cc|cpp|h|hpp|cs|kt|swift|json|ya?ml|toml|ini|cfg|sql|html|css|sh|md)$", re.I)
_KIND = r"(?:function|method|class|view|route|endpoint|handler|model|file|module|field|setting|variable|exception|decorator|command|job|task|part)"
_POINTS = re.compile(rf"\b(?:it|its|they|them|their|(?:this|that|these|those)(?:\s+{_KIND}s?)?(?=\s*(?:[?.!,]|$|\b(?:is|are|was|do|does|did|can|has|have|get|gets|return|returns|call|calls|raise|raises|use|uses|work|works|called|used|defined|in|from|by|with|when|on|at|for|to|so|true)\b))|(?:this|that|these|those)\s+{_KIND}s?|the\s+same\s+{_KIND})\b", re.I)
_ELLIPSIS = re.compile(r"^\s*(?:and\b|what\s+about\b|how\s+about\b|why\s*(?:not\s*)?\??\s*$|where\s*\??\s*$|when\s*\??\s*$|how\s*(?:long|many|often)?\s*\??\s*$)", re.I)
_THE = re.compile(r"\bthe\s+((?:[a-z]+\s+)?[a-z]{3,})", re.I)
_ASKS = re.compile(r"(?:what|which|where|when|who|why|how|is|are|do|does|did|can|has|show|list|explain|describe|find|compare)\b", re.I)
_RELATIVE = re.compile(r"\bthe\s+(?:opposite|reverse|inverse|other|others|former|latter|rest)\b", re.I)               # needs the subject, and is not the subject
_AND_X = re.compile(r"^\s*(?:and|(?:and\s+)?(?:what|how)\s+about)\s+([a-z]\w+)(?:\(\))?\s*\?*\s*$", re.I)                             # "And unsign?"
_NTH = re.compile(rf"\bthe\s+(first|second|third|last)\s+(?:one|{_KIND})\b", re.I)
_PAIR = re.compile(r"\b(?:(?:the|these|those)\s+two|both(?:\s+of)?(?:\s+(?:the|these|those|them))?)\b(?:\s+([a-z]+))?", re.I)
_PLURAL = re.compile(r"^(?:they|them|their|these|those)\b", re.I)
_WHICH = re.compile(rf"^\s*(?:and\s+|so\s+)?(?:which|what)\s+(?:\w+\s+)?{_KIND}\b", re.I)                        # its answer names a new subject
_THING = re.compile(r"\b(?:this|that|these|those)\s+(exception|setting|variable|field|file|module|decorator|model)s?\b", re.I)
_CASE = re.compile(r"\bin (?:that|this|such a|which) case\b|\bthen\s*\?\s*$", re.I)                                # "is the timer cleared in that case?"
_DECLINED = re.compile(r"^\W*(?:insufficient context|I don't have enough|I am not sure)", re.I)             # such an answer names nothing
_TWO = re.compile(r"\b(?:compare|difference|differ|versus|vs)\b", re.I)


@dataclass(frozen=True)
class FollowUp:
    question: str                                      # the question with its subject written out; the original text when it stands alone
    names: list[str] = field(default_factory=list)     # names the user typed, here or earlier, that this question is about
    hints: list[str] = field(default_factory=list)     # extra search words: earlier subject words, and indexed names from the last answer
    clarify: Optional[str] = None                      # ask this instead of searching
    used_history: bool = False


@dataclass
class _Subject:
    names: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    noun: str = ""
    rivals: bool = False


def _names(text: str, known: set[str]) -> list[str]:
    found = [next(g for g in m.groups() if g) for m in _CODE.finditer(text)]
    found += [w for w in re.findall(r"\b[A-Z][a-z]\w+\b", text[1:]) if w in known]                               # a class of one word: Signer
    found += [m.group(1) for m in re.finditer(r"\bdoes\s+(?:the\s+)?([a-z]\w+)\s+(?:do|return|raise)\b", text) if m.group(1) in known]
    found += [m.group(1) for m in re.finditer(rf"\bthe\s+([A-Za-z]\w+)\s+{_KIND}\b", text) if m.group(1) in known]
    found = [f.strip() for f in found]
    return [f for f in dict.fromkeys(found) if not any(f != o and not _FILE.search(o) and f in re.split(r"[.\s/]", o) for o in found)]


def _words(text: str, names: list[str]) -> list[str]:
    for n in names:
        text = text.replace(n, " ")
    words = [w for w in re.findall(r"[A-Za-z0-9][\w-]+", text) if w.lower() not in _STOP]
    return list(dict.fromkeys(words))


def _depends(text: str, names: list[str], words: list[str], earlier: str) -> bool:
    if _POINTS.search(text) or _ELLIPSIS.search(text) or _RELATIVE.search(text) or _NTH.search(text) or _PAIR.search(text) or _CASE.search(text):
        return True
    if names:
        return False
    nouns = {w for m in _THE.finditer(text) for w in m.group(1).lower().split() if w not in _STOP}                 # "the token", when the talk was about tokens
    return any(re.search(rf"\b{re.escape(n)}s?\b", earlier) for n in nouns)


def _next(before: _Subject, text: str, names: list[str], words: list[str], depends: bool) -> _Subject:
    code = [n for n in names if not _FILE.search(n)]
    noun = next((w for m in _THE.finditer(text) for w in reversed(m.group(1).lower().split()) if w not in _STOP and not w.endswith(("ed", "ing"))), "")
    if not depends:
        return _Subject(names, words[:MAX_WORDS], noun, len(code) > 1 and bool(_TWO.search(text)))
    return _Subject(names or before.names, list(dict.fromkeys([*words, *before.words]))[:MAX_WORDS], noun or before.noun, before.rivals and not names)


def _said(answer: str, known: set[str], owner: str = "") -> list[str]:
    """The indexed names an answer writes as code.  A bare method name gets the class it was asked about when that class has it."""
    if _DECLINED.match(answer):
        return []
    text = answer.split("\n---\n")[0]
    names = [a or b for a, b in re.findall(r"`([A-Za-z_][\w.]*)(?:\(\))?`|(?<![\w./`])([A-Za-z_]\w*(?:[._]\w+)+)", text)]      # `sign`, or Signer.sign and set_key without quotes
    names = [n for n in names if n in known]
    return list(dict.fromkeys(f"{owner}.{n}" if owner and f"{owner}.{n}" in known else n for n in names))


def _pair(noun: str, seen: list[str]) -> list[str]:
    """The two names of the conversation that "the two signers" can mean: classes named so, or else the last two that came up."""
    kind = re.sub(r"(?<=ss)es$|s$", "", noun.lower())
    names = [n for n in seen if not _FILE.search(n)]
    owners = list(dict.fromkeys(n.split(".")[0] if n[:1].isupper() else n for n in names))
    named = [n for n in owners if len(kind) > 3 and n.lower().endswith(kind)]
    return (named if len(named) > 1 else owners if kind == "class" else names)[-2:]


def _member(names: list[str], before: list[str], known: set[str]) -> dict[str, str]:
    """``Run`` after a question about ``Cron.Start`` is ``Cron.Run``, when that exists: bare name -> full name."""
    owners = dict.fromkeys(n.rsplit(".", 1)[0] for n in reversed(before) if "." in n and not _FILE.search(n))
    return {n: full for n in names if "." not in n for full in [next((f"{o}.{n}" for o in owners if f"{o}.{n}" in known), "")] if full}


def _named_here(text: str, before: list[str], known: set[str]) -> tuple[list[str], dict[str, str]]:
    """The names in a question, and which of them are short for a member of the class talked about before."""
    names = _names(text, known)
    short = _AND_X.match(text)
    if short and not names and _member([short.group(1)], before, known):
        names = [short.group(1)]
    return names, _member(names, before, known)


def _spelled(text: str, full: dict[str, str]) -> str:
    for bare, name in full.items():
        text = re.sub(rf"(?<![\w.]){re.escape(bare)}(?![\w.]*\w)", name, text)
    return text


def contextualize(question: str, turns: Iterable, known: Iterable[str] = ()) -> FollowUp:
    """``question`` as it has to be searched, given the ``turns`` before it (``.question``, ``.answer``) and the ``known`` symbol names."""
    known = known if isinstance(known, (set, frozenset)) else set(known)
    turns, question = list(turns or []), question.strip()

    # A short reply to our own clarifying question completes the question that was asked before it.
    if turns and turns[-1].answer.startswith(CLARIFY) and len(question.split()) <= 6 and not _ASKS.match(question):
        asked, reply = turns[-1].question, question.strip(" ?.!`")
        whole = _POINTS.sub(lambda m: reply, asked, count=1) if _POINTS.search(asked) else f"{asked} ({reply})"
        return replace(contextualize(whole, turns[:-1], known), used_history=True)

    names = _names(question, known)
    words = _words(question, names)
    if not turns:
        if not names and not words and _POINTS.search(question):
            return FollowUp(question, clarify=f"{CLARIFY} “{_POINTS.search(question).group(0)}”. Name a function, class, file or feature, and ask again.")
        return FollowUp(question, names)

    subject, earlier, seen = _Subject(), "", []         # seen: every name of the conversation, in order
    for t in turns:
        n, full = _named_here(t.question, subject.names, known)
        if not (earlier and _depends(t.question, n, [], earlier)):
            full = {}
        n = [full.get(x, x) for x in n]
        w = _words(t.question, [*n, *full])
        subject = _next(subject, t.question, n, w, bool(earlier) and _depends(t.question, n, w, earlier))
        earlier = f"{t.question} {t.answer}".lower()
        seen += [x for x in n if x not in seen]
        if _WHICH.match(t.question) and not n:
            owner = next((x.split(".")[0] for x in subject.names if "." in x), "")
            named = [x for x in _said(t.answer, known, owner) if x not in seen and x != owner]
            if named:
                subject = _Subject(named[:1], subject.words, subject.noun)
                seen.append(named[0])

    if not _depends(question, names, words, earlier):
        return FollowUp(question, names)

    names, full = _named_here(question, subject.names, known)
    if full:
        question, names = _spelled(question, full), [full.get(n, n) for n in names]
    if len(names) == 1 and subject.names and names[0] != subject.names[0] and subject.names[0] in turns[-1].question:        # "And Run?" asks the question before it again
        if re.fullmatch(rf"\s*(?:and|(?:and\s+)?(?:what|how)\s+about)\s+`?{re.escape(names[0])}`?(?:\(\))?\s*\?*\s*", question, re.I):
            return FollowUp(f"{question} ({turns[-1].question.replace(subject.names[0], names[0])})", names, [], used_history=True)

    pointer, pair = _POINTS.search(question), _PAIR.search(question)
    if subject.rivals and not names and not pair and pointer and _PLURAL.match(pointer.group(0)):                              # "Compare A and B." - "What do they return?"
        both = [n for n in subject.names if not _FILE.search(n)][:2]
        return FollowUp(f"{question} ({', '.join(both)})", both, [], used_history=True)
    if pointer and subject.rivals and not names and not pair:
        pair = [f"`{n}`" for n in subject.names if not _FILE.search(n)][:2]
        return FollowUp(question, clarify=f"{CLARIFY} “{pointer.group(0)}”: {pair[0]} or {pair[1]}?", used_history=True)

    if _CASE.search(question) and not names:            # the case is what the question before it asked about
        before = contextualize(turns[-1].question, turns[:-1], known)
        if not before.clarify:
            return FollowUp(f"{question} ({before.question})", before.names, before.hints, used_history=True)

    nth, thing = _NTH.search(question), _THING.search(question)
    if nth and seen:
        i = {"first": 0, "second": 1, "third": 2, "last": -1}[nth.group(1).lower()]
        if i < len(seen):
            return FollowUp(question[:nth.start()] + seen[i] + question[nth.end():], list(dict.fromkeys([*names, seen[i]])), [], used_history=True)
    if (pair or thing) and not names:                   # "that exception", "both exceptions": what the last answer named; "the two signers": what was talked about
        said = [n for n in _said(turns[-1].answer, known) if n not in seen][:MAX_HINTS]
        noun = (pair.group(1) or "") if pair else ""
        two = _pair(noun, seen) if pair else subject.names[:1]
        about = two if pair and len(two) == 2 and not re.match(r"exception|error", noun, re.I) else [*subject.names[:1], *said]
        if about:
            return FollowUp(f"{question} ({', '.join(about)})", [n for n in about if n in seen], said, used_history=True)

    subjects = [n for n in subject.names if n not in names]
    if subjects:
        lead = next((n for n in subjects if not _FILE.search(n)), subjects[0])
        possessive = pointer and pointer.group(0).lower() in ("its", "their")
        relative = _RELATIVE.search(question)
        if not pointer and relative and relative.group(0).lower().endswith(("opposite", "reverse", "inverse")):
            return FollowUp(f"{question[:relative.end()]} of {lead}{question[relative.end():]}", [*names, lead], [], used_history=True)
        text = question[:pointer.start()] + lead + ("'s" if possessive else "") + question[pointer.end():] if pointer else f"{question} ({lead})"
        return FollowUp(text, [*names, lead], [], used_history=True)

    if pointer and subject.noun and pointer.group(0).lower() in ("it", "they", "them"):
        question = f"{question[:pointer.start()]}the {subject.noun}{question[pointer.end():]}"
    extra = [w for w in subject.words if w.lower() not in question.lower()]
    text = f"{question.rstrip()} ({' '.join(extra)})" if extra else question
    said = _said(turns[-1].answer, known)
    if pointer and not (names or words or extra or said):
        return FollowUp(question, clarify=f"{CLARIFY} “{pointer.group(0)}”. Name a function, class, file or feature, and ask again.", used_history=True)
    return FollowUp(text, names, list(dict.fromkeys(said))[:MAX_HINTS], used_history=True)
