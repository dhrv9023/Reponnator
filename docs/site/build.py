"""
docs/site/build.py — makes index.html from EXPLAIN_IT.md, COMPLETE_GUIDE.md, THE_FULL_STORY.md, template.html and trace.json.

    codeautopsy/venv/Scripts/python.exe docs/site/build.py

The three documents hold all text; the list of files at the end is read from the source code. After a change, run this again; do not edit index.html by hand. The result is one file without
any outside request, so it opens by double-click. Needs `markdown-it-py`, which the backend's environment already contains.
"""

import ast
import html
import json
import re
import sys
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
CAREER = "--without-career" not in sys.argv          # leaves out the section made from career.md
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
TESTS = [(129, 1, "May"), (799, 8, "19 Dec"), (861, 8, ""), (893, 8, "20"), (1040, 10, ""), (1045, 11, "21"), (1105, 12, "22"), (1117, 13, "23"), (1186, 14, "25"), (1251, 15, ""),
         (1311, 16, ""), (1403, 17, ""), (1427, 18, "26"), (1501, 20, "")]          # number of tests, chapter of the story, day where it changes
FOLDERS = {"api": "HTTP interface and background jobs", "ingestion": "Step 1: fetch", "parsing": "Steps 2 and 3: parse and collect evidence", "blueprint": "Step 4: one checked document",
           "chunking": "Steps 5 and 6: pieces, embeddings, index", "graph": "The call graph in memory", "rag": "Answering questions", "prompts": "The text sent to the model",
           "architecture": "Overview and structure views", "story": "The detailed report", "diagram": "The older diagram", "agent": "The command-line experiment", "utils": "Helpers",
           "eval": "Measurements", "tests": "Tests", "": "Start and settings"}
WEB = {"": "Start of the app", "app": "Header, colours, state of a repository", "api": "Requests to the backend", "architecture": "Structure and dependency map", "components": "Screens", "hooks": "Shared behaviour",
       "academy": "Learning pages"}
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


def tests() -> str:
    top = max(n for n, _, _ in TESTS)
    bars = "".join(f'<li><a href="#chapter-{chapter}" style="height:{n / top * 100:.1f}%" data-tip="{n:,} tests, chapter {chapter}">{f"<b>{n:,}</b>" if i in (0, 1, len(TESTS) - 1) else ""}</a><i>{day}</i></li>'
                   for i, (n, chapter, day) in enumerate(TESTS))
    rows = "".join(f"<tr><td>{chapter}</td><td>{n:,}</td></tr>" for n, chapter, _ in TESTS)
    return (f'<figure class="growth"><figcaption>Backend tests at the points where the story names a number. Select a bar to read what happened there.</figcaption><ol>{bars}</ol>'
            f'<details><summary>The same as a table</summary><table><thead><tr><th>Chapter</th><th>Tests</th></tr></thead><tbody>{rows}</tbody></table></details></figure>')


def first_paragraph(text: str, limit: int = 420) -> str:
    text = re.sub(r"\n[-=]{3,}\n", ": ", (text or "").strip()).split("\n\n")[0]
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def words(text: str) -> str:
    return re.sub(r"``?([^`]+)``?", r"<code>\1</code>", html.escape(text))


def signature(node) -> str:
    text = ", ".join(a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs] if a.arg not in ("self", "cls"))
    return f"{node.name}({text})"


def python_file(path: Path) -> tuple[str, list[tuple[str, str]]]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    rows = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            rows.append((f"class {node.name}", first_paragraph(ast.get_docstring(node), 200)))
            rows += [(f"{node.name}.{signature(n)}", first_paragraph(ast.get_docstring(n), 200)) for n in node.body
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__") and (ast.get_docstring(n) or not n.name.startswith("_"))]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (ast.get_docstring(node) or not node.name.startswith("_")):
            rows.append((signature(node), first_paragraph(ast.get_docstring(node), 200)))
    about = re.sub(r"^[\w/]+\.py\s*(?:—|-|:)*\s*", "", first_paragraph(ast.get_docstring(tree)))
    return about, rows


def web_file(path: Path) -> tuple[str, list[tuple[str, str]]]:
    text = path.read_text(encoding="utf-8")
    note = re.match(r"\s*/\*\*?(.*?)\*/", text, re.S)
    about = first_paragraph(re.sub(r"^\s*\*", "", note[1], flags=re.M)) if note else ""
    return about, [(f"{kind} {name}", "") for kind, name in re.findall(r"^export (?:default )?(?:async )?(function|const|class|type|interface)\s+(\w+)", text, re.M)]


def code_reference() -> str:
    """Every source file with what it says about itself, read from the source."""
    out, total = [], 0
    for title, base, folders, pattern, read in (("Backend: codeautopsy/", ROOT / "codeautopsy", FOLDERS, "*.py", python_file), ("Frontend: codeautopsy-web/src/", ROOT / "codeautopsy-web" / "src", WEB, "*.ts*", web_file)):
        out.append(f"<h3>{title}</h3>")
        for folder, meaning in folders.items():
            files = sorted((base / folder).rglob(pattern)) if folder else sorted(base.glob(pattern))
            files = [f for f in files if not {"fixtures", "__pycache__", "venv", "data"} & set(f.relative_to(base).parts) and f.stat().st_size]
            total += len(files)
            entries = ""
            for f in files:
                about, rows = read(f)
                name, lines = f.relative_to(base).as_posix(), len(f.read_text(encoding="utf-8").splitlines())
                if folder == "tests":                                                   # one line for each of the test functions would say little
                    count = sum(r[0].split(".")[-1].startswith("test_") for r in rows)
                    about, rows = f"{about} ({count} test functions)" if count else about, []
                table = "".join(f"<tr><td><code>{html.escape(a)}</code></td><td>{words(b)}</td></tr>" for a, b in rows)
                table = f'<div class="table" tabindex="0"><table><tbody>{table}</tbody></table></div>' if table else ""
                entries += f'<h4><code>{name}</code> <small>{lines:,} lines</small></h4>' + (f"<p>{words(about)}</p>" if about else "") + table
            out.append(f'<details class="files"><summary><b>{folder + "/" if folder else "top folder"}</b> {meaning} <i>{len(files)} files</i></summary>{entries}</details>')
    intro = (f"<p>All {total} source files, read from the code itself when this page was made. The descriptions are the comments that stand in the files, so they are shorter and more technical than the guide. "
             "Open a folder, or use the search, to find out what a file or a function is for.</p>")
    return f'<section id="code" data-title="Every file"><h2>Every file and function</h2>{intro}{"".join(out)}</section>'


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


DOCS = {"EXPLAIN_IT.md": "explain", "COMPLETE_GUIDE.md": "top", "THE_FULL_STORY.md": "story"}


def load(name: str) -> str:
    """A document without its title.  Figures become placeholders."""
    text = (HERE.parent / name).read_text(encoding="utf-8").split("\n", 1)[1]
    text = re.sub(r"<!-- figure: (map|pipeline|question) -->\n```text\n.*?\n```", lambda m: f"@@{m[1]}@@", text, flags=re.S)
    text = re.sub(r"<!-- figure: trace -->\n(.*?)(?=\n### )", lambda m: f"@@trace@@\n\n@@open@@\n\n{m[1]}\n\n@@close@@\n", text, flags=re.S)
    text = re.sub(r"<!-- figure: (quality|tests) -->", r"@@\1@@\n", text)
    if "<!-- figure" in text:
        raise SystemExit(f"a figure in {name} is not known here")
    return text


def link(m: re.Match) -> str:
    """Links between the three documents stay on the page; other files are one folder up."""
    file, _, place = m[1].partition("#")
    if file in DOCS:
        number = re.match(r"(\d+)-", place)
        return f'href="#{f"s{number[1]}" if number else place or DOCS[file]}"'
    return f'href="../{m[1]}"'


def render(text: str) -> str:
    page = MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    figures = {"map": MAP, "pipeline": pipeline(), "question": question(), "quality": quality(), "tests": tests(),
               "trace": '<div id="trace" class="trace"><p>The interactive recording needs JavaScript. The first question is described below.</p></div>',
               "open": "<details><summary>The first recording as text</summary>", "close": "</details>"}
    page = re.sub(r"<p>@@(\w+)@@</p>", lambda m: figures[m[1]], page)
    page = re.sub(r"(?<!<details>)<table>(?!<thead><tr><th>Chapter</th><th>Tests)", '<div class="table" tabindex="0"><table>', page)
    page = re.sub(r"</table>(?!</details>)", "</table></div>", page)
    return re.sub(r'href="(?!https?:|#)([^"]+)"', link, page)


def deeper(page: str) -> str:
    """A whole document becomes one section, so its headings go one level down."""
    return re.sub(r"<(/?)h([23])>", lambda m: f"<{m[1]}h{int(m[2]) + 1}>", page)


def quiz(page: str, title: str) -> str:
    """The answers below this heading open one at a time."""
    head, test = page.split(f"<h3>{title}</h3>")
    test, rest = test.split("<h3>", 1)
    test = re.sub(r"<li><strong>(.*?)</strong>\s*(.*?)</li>", r"<li><details><summary>\1</summary><p>\2</p></details></li>", test, flags=re.S)
    return f"{head}<h3>{title}</h3>{test.replace('<ol>', '<ol class=\"quiz\">')}<h3>{rest}"


def build() -> str:
    explain = f'<section id="explain" data-title="Explain it"><h2>Explain it, so that anybody understands</h2>{quiz(deeper(render(load("EXPLAIN_IT.md"))), "Test yourself")}</section>'
    story = f'<section id="story" data-title="The full story"><h2>The full story: from the first idea to version 1.0</h2>{deeper(render(load("THE_FULL_STORY.md")))}</section>'
    career = quiz(quiz(deeper(render(load("site/career.md"))), "Questions for an AI engineer"), "Questions for AI infrastructure") if CAREER else ""
    career = career and f'<section id="career" data-title="Resume and interviews"><h2>Resume and interviews</h2>{career}</section>'
    guide = render("## " + load("COMPLETE_GUIDE.md").split("\n## ", 1)[1])                 # its introduction is in the template
    guide = re.sub(r"<h2>(\d+)\. (.*?)</h2>", lambda m: f'</section><section id="s{m[1]}" data-title="{html.escape(re.sub("<[^>]+>", "", m[2]))}"><h2><i>{m[1]}</i>{m[2]}</h2>', guide)
    guide = guide.replace("</section>", "", 1) + "</section>"
    before, after = guide.split('<section id="s16"')
    page = f'{explain}{before}{story}<section id="s16"{after}{code_reference()}{career}'

    used = set()

    def h3(m: re.Match) -> str:
        plain = html.unescape(re.sub("<[^>]+>", "", m[1]))
        step, asked, chapter = re.match(r"Step (\d)", plain), re.match(r"(\d+)\. ", plain), re.match(r"Chapter (\d+)", plain)
        name = f"step-{step[1]}" if step else f"q{asked[1]}" if asked else f"chapter-{chapter[1]}" if chapter else slug(plain)
        while name in used or f'id="{name}"' in page:
            name += "-2"
        used.add(name)
        return f'<h3 id="{name}"><a href="#{name}">{m[1]}</a></h3>'

    page = re.sub(r"<h3>(.*?)</h3>", h3, page)
    missing = [a for a in re.findall(r'href="#([^"]+)"', page) if a != "top" and f'id="{a}"' not in page]
    if missing:
        raise SystemExit(f"links without a target: {missing}")

    nav = []
    for name, title, body in re.findall(r'<section id="([^"]+)" data-title="([^"]*)">(.*?)</section>', page, flags=re.S):
        number = name[1:] if re.fullmatch(r"s\d+", name) else ""
        group = GROUPS.get(int(number)) if number else {"explain": "Begin here", "story": None, "code": "The code", "career": "For applications"}[name]
        if group:
            nav.append(f'<li class="group">{group}</li>')
        parts = "".join(f'<li><a href="#{i}">{re.sub("<[^>]+>", "", t)}</a></li>' for i, t in re.findall(r'<h3 id="([^"]+)"><a [^>]*>(.*?)</a></h3>', body))
        nav.append(f'<li><a href="#{name}"><i>{number}</i>{title}</a>{f"<ol>{parts}</ol>" if parts else ""}</li>')
    trace = json.dumps(json.loads((HERE / "trace.json").read_text(encoding="utf-8")), ensure_ascii=False).replace("</", "<\\/")
    result = (HERE / "template.html").read_text(encoding="utf-8")
    if not CAREER:
        result = re.sub(r"\s*<li><a href=\"#career\">.*?</li>", "", result)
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
