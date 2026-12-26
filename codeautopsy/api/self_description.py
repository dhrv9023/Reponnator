"""
api/self_description.py — "What does this project do?", answered in the repository's own words.

The code index holds source code, not the README, so search cannot answer this question.  The answer is the text the Overview shows
(architecture/brief.py): a quotation with its lines, no language model.  Only a question about the project as a whole is caught;
everything else, and a repository that does not describe itself, goes through retrieval as usual.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

from api.models import Citation
from api.source_window import read_window
from architecture.brief import build_brief
from architecture.registry import load_index

logger = logging.getLogger(__name__)

_WHOLE = r"(?:this|the|your)\s+(?:project|repo|repository|codebase|code\s*base|app|application|library|package|software|tool)"
_ASKS = [
    r"(?:so\s+)?what(?:\s+is|'s|s)\s+{it}(?:\s+(?:for|about|used\s+for|supposed\s+to\s+do))?",
    r"what\s+does\s+{it}\s+(?:actually\s+)?do",
    r"what(?:\s+is|'s|s)\s+the\s+(?:main\s+)?(?:purpose|goal|aim|point|idea)\s+(?:of|behind)\s+{it}",
    r"(?:please\s+)?(?:describe|explain|summari[sz]e|tell\s+me\s+about|give\s+me\s+an?\s+(?:overview|summary)\s+of)\s+{it}",
]


def is_about_the_project(question: str, name: str) -> bool:
    text = re.sub(r"\s+", " ", question.replace("’", "'")).strip(" ?.!").lower()
    it = rf"(?:{_WHOLE}|{re.escape(name.lower())})"
    return any(re.fullmatch(p.replace("{it}", it), text) for p in _ASKS)


def describe(folder: Path) -> Optional[tuple[str, list[Citation]]]:
    """(answer, citations) from the README and the GitHub description, or None when neither says anything."""
    try:
        brief = build_brief(load_index(folder), folder)
    except Exception as exc:                                   # no usable analysis: the ordinary pipeline answers
        logger.info("No self-description for %s: %s", folder.name, type(exc).__name__)
        return None
    about, citations = brief["about"], []
    said = []
    if about["description"]:
        said.append(f"The project describes itself on GitHub as: “{about['description']}”")
    if about["readme"]:
        source = about["readme"]["source"]
        said.append(f"Its {source['file']} says: “{about['readme']['text']}”")
        window = read_window(folder, source["file"], source["start_line"], source["end_line"])
        if window is not None:
            at = source["start_line"] - window["first_line"]
            snippet = "\n".join(window["lines"][at:at + source["end_line"] - source["start_line"] + 1])
            citations.append(Citation(filename=source["file"], line_start=source["start_line"], line_end=source["end_line"], snippet=snippet,
                                      commit_sha=window["commit_sha"], source_url=source["url"], named=True))
    if not said:
        return None
    if about["code"]:
        said.append(about["code"])
    return "\n\n".join(said), citations
