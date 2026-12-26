"""
docs/site/build.py — makes index.html from COMPLETE_GUIDE.md, template.html and trace.json.

    codeautopsy/venv/Scripts/python.exe docs/site/build.py

The guide is the only text. After a change to it, run this again; do not edit index.html by hand. The result is one file without
any outside request, so it opens by double-click. Needs `markdown-it-py`, which the backend's environment already contains.
"""

import html
import json
import re
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).parent
GROUPS = {1: "Start", 4: "How it works", 8: "Reference", 13: "Results and history", 16: "Practical"}

MAP = """<figure class="map"><ol>
<li><b>Browser</b><span><a href="#s11">React screens</a></span></li>
<li><b>Backend</b><span><a href="#s8">FastAPI and background jobs</a></span></li>
<li class="wide"><b>Work</b><span><a href="#s4">Analyse a repository</a><a href="#s6">Show it</a><a href="#s5">Answer questions</a></span></li>
<li><b>Models on this computer</b><span><i>MiniLM: search</i><i>DeBERTa: checking</i><i>phi4-mini: writing</i></span></li>
<li><b>Storage</b><span><a href="#s9">Files, JSON, SQLite, ChromaDB</a></span></li>
<li class="out"><b>Outside</b><span><i>GitHub</i><i>Gemini or Groq, only if you choose them</i></span></li>
</ol><figcaption>Only the parts in the dashed frame are not on your computer. Select a part to read about it.</figcaption></figure>"""

PIPELINE = [("Fetch", "one commit, verified", "manifest.json, files/", "step-1"), ("Parse", "functions, classes, calls", "call_graph.json", "step-2"),
            ("Evidence", "routes, databases, queues", "repository_evidence.json", "step-3"), ("Blueprint", "one checked document", "repo_blueprint.json", "step-4"),
            ("Chunk", "pieces a developer knows", "chunks.jsonl", "step-5"), ("Index", "meaning and keywords", "chroma_db/", "step-6")]
QUESTION = ["Cache", "Understand", "Search twice", "Merge by rank", "Add neighbours", "Read the real lines", "Choose what fits", "Write the prompt", "Model answers", "Guard checks", "List sources"]
RESULTS = [("phi4-mini", "local, default", 30, 4, 11), ("qwen2.5:3b", "local, faster", 24, 9, 12), ("gemini-3.5-flash-lite", "cloud, optional", 40, 3, 2)]


def pipeline() -> str:
    steps = "".join(f'<li><a href="#{target}"><b>{name}</b><span>{what}</span><code>{file.replace('_', '_<wbr>')}</code></a></li>' for name, what, file, target in PIPELINE)
    return f'<figure class="steps"><ol>{steps}</ol><figcaption>Under each step: what it leaves on the disk.</figcaption></figure>'


def question() -> str:
    steps = "".join(f'<li><a href="#q{i}">{name}</a></li>' for i, name in enumerate(QUESTION, 1))
    return f'<figure class="strip"><ol>{steps}</ol></figure>'


def quality() -> str:
    rows = ""
    for name, kind, *counts in RESULTS:
        bars = "".join(f'<span class="{c}" style="flex-grow:{n}" tabindex="0" data-tip="{name}: {n} of 45 {label}"><em>{n}</em></span>'
                       for c, label, n in zip(("right", "partly", "wrong"), ("right", "partly right", "wrong"), counts))
        rows += f'<div class="bar"><p><b>{name}</b> {kind}</p><div>{bars}</div></div>'
    key = '<p class="key"><span class="right">Right</span><span class="partly">Partly right</span><span class="wrong">Wrong</span></p>'
    return f'<figure class="quality">{key}{rows}<figcaption>45 answers per model, graded without knowing the model.</figcaption></figure>'


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def build() -> str:
    text = (HERE.parent / "COMPLETE_GUIDE.md").read_text(encoding="utf-8")
    text = text.split("\n## ", 1)[1]                                             # the title and the introduction are in the template
    text = "## " + text
    figures = {"map": MAP, "pipeline": pipeline(), "question": question()}
    text = re.sub(r"<!-- figure: (map|pipeline|question) -->\n```text\n.*?\n```", lambda m: f"@@{m[1]}@@", text, flags=re.S)
    text = re.sub(r"<!-- figure: trace -->\n(.*?)(?=\n### )", lambda m: f"@@trace@@\n\n@@open@@\n\n{m[1]}\n\n@@close@@\n", text, flags=re.S)
    text = text.replace("<!-- figure: quality -->", "@@quality@@\n")
    figures |= {"quality": quality(), "trace": '<div id="trace" class="trace"><p>The interactive recording needs JavaScript. The first question is described below.</p></div>',
                "open": "<details><summary>The first recording as text</summary>", "close": "</details>"}
    if "<!-- figure" in text:
        raise SystemExit("a figure of the guide is not known here")

    page = MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    page = re.sub(r"<p>@@(\w+)@@</p>", lambda m: figures[m[1]], page)
    page = page.replace("<table>", '<div class="table" tabindex="0"><table>').replace("</table>", "</table></div>")
    page = re.sub(r'href="(?!https?:|#)([^"]+)"', lambda m: f'href="{"../" + m[1]}"', page)          # the guide is one folder up

    nav, used = [], set()

    def h2(m: re.Match) -> str:
        number, title = m[1], m[2]
        if int(number) in GROUPS:
            nav.append(f"<li class=\"group\">{GROUPS[int(number)]}</li>")
        nav.append(f'<li><a href="#s{number}"><i>{number}</i>{title}</a></li>')
        return f'</section><section id="s{number}" data-title="{html.escape(re.sub("<[^>]+>", "", title))}"><h2><i>{number}</i>{title}</h2>'

    def h3(m: re.Match) -> str:
        plain = re.sub("<[^>]+>", "", m[1])
        step, asked = re.match(r"Step (\d)", plain), re.match(r"(\d+)\. ", plain)
        name = f"step-{step[1]}" if step else f"q{asked[1]}" if asked else slug(plain)
        while name in used:
            name += "-2"
        used.add(name)
        return f'<h3 id="{name}"><a href="#{name}">{m[1]}</a></h3>'

    page = re.sub(r"<h2>(\d+)\. (.*?)</h2>", h2, page).replace("</section>", "", 1) + "</section>"
    page = re.sub(r"<h3>(.*?)</h3>", h3, page)
    missing = [a for a in re.findall(r'href="#([^"]+)"', page) if f'id="{a}"' not in page]
    if missing:
        raise SystemExit(f"links without a target: {missing}")
    trace = json.dumps(json.loads((HERE / "trace.json").read_text(encoding="utf-8")), ensure_ascii=False).replace("</", "<\\/")
    result = (HERE / "template.html").read_text(encoding="utf-8")
    for key, value in {"NAV": "".join(nav), "BODY": page, "TRACE": trace}.items():
        result = result.replace(f"@@{key}@@", value)
    ids = re.findall(r'\sid="([^"]+)"', result)
    if len(ids) != len(set(ids)):
        raise SystemExit(f"used twice as an id: {sorted({i for i in ids if ids.count(i) > 1})}")
    if "@@" in result:
        raise SystemExit("a placeholder was not filled: " + result[result.index("@@"):][:40])
    return result


if __name__ == "__main__":
    (HERE / "index.html").write_text(build(), encoding="utf-8", newline="\n")
    print("written:", HERE / "index.html")
