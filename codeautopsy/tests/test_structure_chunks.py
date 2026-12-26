"""Module-level and class-level chunks (chunking/structure.py), and how evidence matches are classified."""

import ast
import hashlib

import config
from chunking import ChunkType
from chunking.chunker import Chunker
from chunking.splitter import Splitter
from chunking.structure import structure_chunks
from eval import retrieval_benchmark as bench
from parsing.parser_registry import get_parser_for_language

SOURCE = '''"""Module docstring."""

import os
from typing import Annotated

from web import App, Router, Serializer

# how long a cached page lives
CACHE_SECONDS: int = 300
Shout = Annotated[str, Serializer(lambda v: v.upper())]

__registry: dict[str, type] = {
    "fast": FastEngine,
    "slow": SlowEngine,
}


@register
class Settings(Base):
    """Application settings."""

    ENGINE: str = "lite"  # 'lite' or 'full'
    JOURNAL: bool = False
    UPSTREAM_URL: str | None = None
    """Optional upstream."""

    def engine(self):
        local_only = 1
        return local_only

    class Inner:
        DEPTH = 2


app = App()
app.add_middleware(Compress, level=6)
router = Router()
router.include_router(users.router)

if not PRODUCTION:
    app.add_middleware(Cors, origins=["http://localhost"])

    def debug_only():
        pass

if __name__ == "__main__":
    app.run()
'''


def parsed(source, path="pkg/settings.py"):
    return get_parser_for_language("Python", path).parse_file(path, source)


def chunks_of(source, path="pkg/settings.py"):
    return structure_chunks(source, parsed(source, path), "o", "r")


def holding(chunks, line):
    return [c for c in chunks if line in c.content]


def test_module_and_class_statements_are_indexed_verbatim():
    chunks, lines = chunks_of(SOURCE), SOURCE.split("\n")
    for wanted in ("CACHE_SECONDS: int = 300", "Shout = Annotated[str, Serializer(lambda v: v.upper())]", '"slow": SlowEngine,',
                   'ENGINE: str = "lite"', "JOURNAL: bool = False", "UPSTREAM_URL: str | None = None", '"""Optional upstream."""',
                   "DEPTH = 2", "app.add_middleware(Compress, level=6)", "router.include_router(users.router)",
                   "app.add_middleware(Cors", "app.run()", "# how long a cached page lives"):
        assert holding(chunks, wanted), wanted
    for chunk in chunks:                                            # header, then exactly the lines it claims
        assert chunk.content.split("\n\n", 1)[1] == "\n".join(lines[chunk.start_line - 1:chunk.end_line])


def test_kinds_symbols_calls_and_class_decorators():
    chunks = chunks_of(SOURCE)
    [fields] = holding(chunks, "JOURNAL: bool")
    assert fields.chunk_type is ChunkType.CLASS_CONTEXT and fields.parent_class == "Settings"
    assert {"Settings.ENGINE", "Settings.JOURNAL", "Settings.UPSTREAM_URL"} <= set(fields.defined_symbols)
    assert fields.decorators == ["register"] and "Class fields: Settings(Base)" in fields.content
    assert holding(chunks, "DEPTH = 2")[0].parent_class == "Settings.Inner"
    [setup] = holding(chunks, "level=6")
    assert setup.chunk_type is ChunkType.MODULE_CONTEXT and setup.parent_class is None
    assert "app.add_middleware" in setup.calls and "router.include_router" in setup.calls
    assert "__registry" in holding(chunks, "FastEngine")[0].defined_symbols


def test_nothing_already_carried_by_another_chunk_is_repeated():
    chunks = chunks_of(SOURCE)
    for elsewhere in ("local_only", "def debug_only", "from web import", "Module docstring", "Application settings"):
        assert not holding(chunks, elsewhere), elsewhere


def test_function_and_class_chunks_are_unchanged():
    def shape(chunks):
        return [(c.chunk_type, c.qualified_name, c.content) for c in chunks]

    file = parsed(SOURCE)
    before = Chunker().create_chunks_from_file(file, "o", "r")
    after = Chunker().create_chunks_from_file(file, "o", "r", source=SOURCE)
    assert shape(after)[:len(before)] == shape(before)
    new = after[len(before):]
    assert new and {c.chunk_type for c in new} <= {ChunkType.MODULE_CONTEXT, ChunkType.CLASS_CONTEXT}
    assert not {c.qualified_name for c in new} & {c.qualified_name for c in before}   # name lookup is unaffected


def test_ids_and_order_are_deterministic():
    first, second = chunks_of(SOURCE), chunks_of(SOURCE)
    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert [c.start_line for c in first] == sorted(c.start_line for c in first)
    assert len({c.chunk_id for c in first}) == len(first)
    assert chunks_of(SOURCE, "pkg/other.py")[0].chunk_id != first[0].chunk_id
    assert [c.chunk_id for c in chunks_of(SOURCE.replace("\n", "\r\n"))] == [c.chunk_id for c in first]


def test_a_long_statement_is_split_by_line_without_losing_any():
    source = "TABLE = {\n" + "".join(f'    "key_number_{i}": "value number {i}",\n' for i in range(120)) + "}\n"
    chunks = chunks_of(source)
    assert len(chunks) > 1 and all(c.token_count <= config.MAX_CHUNK_TOKENS for c in chunks)
    assert chunks[0].start_line == 1 and chunks[-1].end_line == 122
    assert all(b.start_line == a.end_line + 1 for a, b in zip(chunks, chunks[1:]))
    assert Splitter().split_large_chunks(chunks) == chunks
    wide = chunks_of("NAMES = [" + ", ".join(f'"name{i}"' for i in range(200)) + "]\n")
    assert Splitter().split_large_chunks(wide)[0].content.endswith('"name199"]')      # one long line is kept whole


def test_credential_literals_are_masked_and_marked():
    source = ('import os\n\nDB_PASSWORD = "hunter2-dummy"\nTOKEN = os.getenv("TOKEN", "dummy-fallback")\n'
              'CONFIG = {"api_key": "dummy-api-value"}\nDSN_URL = "postgres://u:dummy-pw@host/db"\n'
              'AUTH_HEADER: str = "X-User"\nSECRET: str\nclient = Client(secret="dummy-kw")\n')
    chunks = chunks_of(source)
    text = "\n".join(c.content for c in chunks)
    for leaked in ("hunter2-dummy", "dummy-fallback", "dummy-api-value", "dummy-pw", "dummy-kw"):
        assert leaked not in text
    for kept in ('os.getenv("TOKEN"', 'AUTH_HEADER: str = "X-User"', "SECRET: str"):
        assert kept in text
    assert any(c.redacted for c in chunks) and not any(c.redacted for c in chunks_of(SOURCE))


def test_values_that_only_look_credential_related_are_left_alone():
    source = ('author = "Ada Lovelace"\nSMTP_AUTH_STRATEGY = "TLS"\nauth_logout = "/auth/logout"\n'
              'password_reset_token = "/users/reset"\nclass Kind:\n    PASSWORD = "PASSWORD"\n'
              'headers = dict(authorization="Bearer")\ntokenized = "a b c"\n')
    chunks = chunks_of(source)
    assert chunks and not any(c.redacted or "***" in c.content for c in chunks)


def test_other_languages_and_broken_files_yield_nothing():
    assert structure_chunks("const a = 1;", parsed("", "a.py").__class__(
        file_path="a.js", language="JavaScript", sha="", size_bytes=1, total_lines=1), "o", "r") == []
    assert structure_chunks("def broken(:\n", parsed(""), "o", "r") == []


def test_a_newer_except_clause_does_not_cost_the_file_its_chunks():
    source = 'try:\n    import fast\nexcept ImportError, OSError:  # 3.14 syntax\n    fast = None\nLIMIT = 3\n'
    chunks = chunks_of(source)
    assert holding(chunks, "except ImportError, OSError:") and holding(chunks, "LIMIT = 3")


# ── Evidence classification ────────────────────────────────────────────────

LINE = "    JOURNAL: bool = False"


def ref(symbol="Settings.JOURNAL", line=24, text=LINE):
    return {"file": "a.py", "symbol": symbol, "anchor": "JOURNAL: bool", "line": line, "grade": 2,
            "line_sha": hashlib.sha256(text.strip().encode()).hexdigest()[:16]}


def chunk(content, kind="class_context", name="x", start=20, end=30, **extra):
    return {"chunk_id": name, "file_path": "a.py", "content": content, "chunk_type": kind,
            "qualified_name": name, "start_line": start, "end_line": end, **extra}


def test_exact_source_needs_the_whole_line_inside_the_chunk_range():
    assert bench.classify(chunk("h\n\n" + LINE), ref()) == bench.EXACT
    assert bench.classify(chunk(LINE, start=24, end=24), ref()) == bench.EXACT
    for outside in ({"start": 25}, {"end": 23}):
        assert bench.classify(chunk(LINE, **outside), ref()) == bench.NONE
    assert bench.classify(chunk("    JOURNAL: bool"), ref()) == bench.NONE                    # part of the line
    assert bench.classify(chunk(LINE) | {"file_path": "b.py"}, ref()) == bench.NONE


def test_only_the_part_of_a_split_chunk_that_holds_the_line_is_exact():
    def part(content, n):
        return chunk(content, "function_subchunk", f"p{n}", is_subchunk=True, parent_function="f")

    found = bench.evidence([{"id": "q", "refs": [ref("f")]}], [part("x = 1", 1), part(LINE, 2)])["q"][0]
    assert found[bench.EXACT] == {"p2"} and found[bench.METADATA] == {"p1"}


def test_summaries_count_only_when_they_explain_and_never_as_exact():
    cls = ref("Settings", text="class Settings(Base):")
    explained = chunk('Class: Settings\n"""Reads the settings."""', "class_summary", "Settings", docstring="Reads the settings.")
    bare = chunk("Class: Settings\nMethods: engine", "class_summary", "Settings", docstring=None)
    assert bench.classify(explained, cls) == bench.SUMMARY
    assert bench.classify(bare, cls) == bench.METADATA
    module = ref(None, text="app.add_middleware(Compress)")
    assert bench.classify(chunk("Imports: Compress", "import_context", "a.py::imports"), module) == bench.METADATA
    assert bench.classify(chunk("Imports: Compress", "file_summary", "a.py", docstring=""), module) == bench.METADATA
    question = {"id": "q", "refs": [cls]}
    truth, problems = bench.resolve([question], [explained, bare])
    assert truth == {"q": [(2, set())]} and problems == []
    assert bench.score_ranking(["Settings"], truth["q"])["recall@5"] == 0                    # no exact credit


def test_a_label_marked_not_indexed_is_fine_once_the_index_holds_it():
    truth, problems = bench.resolve([{"id": "q", "refs": [ref() | {"not_indexed": True}]}], [chunk(LINE)])
    assert truth["q"] == [(2, {"x"})] and problems == []
    assert len(bench.resolve([{"id": "q", "refs": [ref()]}], [])[1]) == 1
