"""
config.py — CodeAutopsy Phase 1 + 2 + 3 Configuration

Central source of truth for all constants, paths, and tuning parameters.
No magic strings or numbers anywhere else in the codebase.
"""

import os
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Project versioning
# ---------------------------------------------------------------------------
CODEAUTOPSY_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Supported programming language extensions
# ---------------------------------------------------------------------------
SUPPORTED_EXTENSIONS: dict[str, list[str]] = {
    "Python":      [".py", ".pyi", ".pyw"],
    "JavaScript":  [".js", ".mjs", ".cjs", ".jsx"],
    "TypeScript":  [".ts", ".tsx"],
    "Java":        [".java"],
    "Go":          [".go"],
    "Rust":        [".rs"],
    "C":           [".c", ".h"],
    "C++":         [".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".h++"],
    "Ruby":        [".rb", ".rake", ".gemspec"],
    "PHP":         [".php", ".php3", ".php4", ".php5", ".phtml"],
    "Swift":       [".swift"],
    "Kotlin":      [".kt", ".kts"],
    "Scala":       [".scala", ".sc"],
    "Shell":       [".sh", ".bash", ".zsh", ".fish", ".ksh"],
    "R":           [".r", ".R"],
    "Elixir":      [".ex", ".exs"],
    "Haskell":     [".hs", ".lhs"],
    "Lua":         [".lua"],
    "Perl":        [".pl", ".pm", ".perl"],
    "Dart":        [".dart"],
    "C#":          [".cs"],
    "F#":          [".fs", ".fsi", ".fsx"],
    "Clojure":     [".clj", ".cljs", ".cljc"],
    "Erlang":      [".erl", ".hrl"],
    "Julia":       [".jl"],
    "Nim":         [".nim"],
    "Zig":         [".zig"],
    "OCaml":       [".ml", ".mli"],
}

# Build reverse lookup: extension → language name  (all lowercase keys)
EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ext.lower(): lang
    for lang, exts in SUPPORTED_EXTENSIONS.items()
    for ext in exts
}

# ---------------------------------------------------------------------------
# Project docs & manifests — fetched so the story engine knows what the
# project is *for*. Kept separate from SUPPORTED_EXTENSIONS because that dict
# drives Tree-sitter language selection; these files are never parsed.
# Maps lowercase filename → label stored as the file's "language" in manifest.json.
# ---------------------------------------------------------------------------
DOC_AND_MANIFEST_FILES: dict[str, str] = {
    "readme.md":        "Markdown",
    "readme.markdown":  "Markdown",
    "readme.rst":       "reStructuredText",
    "readme.txt":       "Text",
    "readme":           "Text",
    "package.json":     "JSON",
    "composer.json":    "JSON",
    "pyproject.toml":   "TOML",
    "cargo.toml":       "TOML",
    "setup.cfg":        "INI",
    "requirements.txt": "Text",
    "go.mod":           "Go Module",
    "pom.xml":          "XML",
    "build.gradle":     "Gradle",
    "build.gradle.kts": "Gradle",
    "gemfile":          "Ruby Gemfile",
    "pubspec.yaml":     "YAML",
}
README_FILENAMES: frozenset[str] = frozenset(
    name for name in DOC_AND_MANIFEST_FILES if name.startswith("readme")
)
# Root plus one directory level (monorepo sub-projects); deeper READMEs are
# usually examples or vendored packages.
MAX_DOC_DEPTH: int = 1


def is_doc_or_manifest_file(path: str) -> bool:
    """True for a root-level (or one-deep) README / package manifest."""
    p = Path(path.replace("\\", "/"))
    if len(p.parts) - 1 > MAX_DOC_DEPTH:
        return False
    return p.name.lower() in DOC_AND_MANIFEST_FILES


# ---------------------------------------------------------------------------
# Infrastructure configuration (Phase 2) — fetched for parsing/extractors only.
# Deliberately an allow-list of well-known names/locations, not "every .yml":
# arbitrary YAML is mostly test data and locale files.  These files are never
# counted as a programming language and never reach a code parser.
# ---------------------------------------------------------------------------
_K8S_DIRECTORIES: frozenset[str] = frozenset({
    "k8s", "kubernetes", "kube", "manifests", "deploy", "deployment", "deployments", "infra", "infrastructure",
})


def get_infra_file_label(path: str) -> Optional[str]:
    """Label ("Dockerfile", "YAML", "Text") for an infrastructure/requirements file worth fetching, else None."""
    p = Path(path.replace("\\", "/"))
    name, parents = p.name.lower(), [x.lower() for x in p.parts[:-1]]
    if name in ("dockerfile", "containerfile") or name.startswith("dockerfile.") or name.endswith(".dockerfile"):
        return "Dockerfile"
    if name.endswith((".yml", ".yaml")):
        compose = name.split(".")[0] in ("docker-compose", "compose") or name.startswith("docker-compose")
        workflow = parents[-2:] == [".github", "workflows"]
        if compose or workflow or name == ".gitlab-ci.yml" or _K8S_DIRECTORIES.intersection(parents):
            return "YAML"
    # A plain requirements.txt is covered by DOC_AND_MANIFEST_FILES (root / one level deep); deeper ones are left out
    # because the story context picks manifests by that exact name.
    if name.endswith(".txt") and name != "requirements.txt" and (name.startswith("requirements") or parents[-1:] == ["requirements"]):
        return "Text"
    return None

# ---------------------------------------------------------------------------
# Directory names that are always ignored (matched against any path component)
# ---------------------------------------------------------------------------
IGNORED_DIRECTORIES: frozenset[str] = frozenset({
    # JavaScript / Node
    "node_modules",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "bower_components",
    # Python
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "venv",
    "env",
    ".env",
    ".venv",
    "eggs",
    "wheels",
    ".eggs",
    ".tox",
    # Build / dist outputs
    "dist",
    "build",
    "target",
    "out",
    "bin",
    "obj",
    "_build",
    "output",
    # Test fixtures / snapshots
    "__mocks__",
    "fixtures",
    "snapshots",
    "__fixtures__",
    # Coverage
    "coverage",
    ".coverage",
    "htmlcoverage",
    ".nyc_output",
    # IDE / OS
    ".git",
    ".idea",
    ".vscode",
    ".vs",
    ".DS_Store",
    ".Trash",
    # Dependency caches
    "vendor",
    "packages",
    ".gradle",
    ".m2",
    ".cargo",
    # Temporary / misc
    "tmp",
    "temp",
    ".cache",
    "log",
    "logs",
})

# ---------------------------------------------------------------------------
# File patterns to ignore (glob-style, matched against filename only)
# ---------------------------------------------------------------------------
IGNORED_FILE_PATTERNS: list[str] = [
    # Minified / compiled assets
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.bundle.js",
    "*.chunk.js",
    # Lock files
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "Gemfile.lock",
    "cargo.lock",
    "*.sum",           # go.sum
    # Module definition files (go.mod is the intentional exception — keep it)
    # "*.mod",   # intentionally commented out — go.mod should be kept
    # Compiled objects and archives
    "*.pyc",
    "*.pyo",
    "*.class",
    "*.o",
    "*.a",
    "*.so",
    "*.dll",
    "*.dylib",
    "*.exe",
    "*.wasm",
    # Generated files
    "*.pb.go",
    "*.generated.*",
    "*_gen.go",
    "*.g.dart",
    # Other
    ".DS_Store",
    "Thumbs.db",
    "*.orig",
    "*.rej",
]

# ---------------------------------------------------------------------------
# File-size and volume limits
# ---------------------------------------------------------------------------
MAX_FILE_SIZE_BYTES: int = 500_000          # 500 KB per file
MAX_REPO_FILES: int = 5_000                 # warn threshold, not hard stop
MAX_TOTAL_SIZE_BYTES: int = 50_000_000      # 50 MB total across all files

# ---------------------------------------------------------------------------
# GitHub API
# ---------------------------------------------------------------------------
GITHUB_API_BASE_URL: str = "https://api.github.com"
REQUEST_TIMEOUT_SECONDS: int = 30
MAX_RETRIES: int = 3
RETRY_DELAY_SECONDS: float = 2.0
RATE_LIMIT_BUFFER: int = 10  # pause if fewer than this many requests remain

# ---------------------------------------------------------------------------
# Filesystem paths  (relative to the codeautopsy/ package root)
# ---------------------------------------------------------------------------
_PACKAGE_ROOT: Path = Path(__file__).parent.resolve()
#: The user's own data. Code must not use it directly: use DATA_ROOT, which tests and tools redirect.
REAL_DATA_ROOT: Path = _PACKAGE_ROOT / "data"
#: Every writable path below derives from this. CODEAUTOPSY_DATA_ROOT moves all of them at once
#: (the test suite sets it to a temporary folder before anything imports this module).
DATA_ROOT: Path = Path(os.environ.get("CODEAUTOPSY_DATA_ROOT") or REAL_DATA_ROOT).resolve()
DATA_DIR: Path = DATA_ROOT / "repos"
JOBS_DB_PATH: Path = DATA_ROOT / "jobs.db"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_FORMAT: str = "[%(asctime)s] [%(levelname)-8s] [%(name)s] — %(message)s"
LOG_DATE_FORMAT: str = "%Y-%m-%dT%H:%M:%S"
LOG_LEVEL_DEFAULT: str = "INFO"

# ---------------------------------------------------------------------------
# Binary content detection
# ---------------------------------------------------------------------------
BINARY_DETECTION_SAMPLE_BYTES: int = 8_000   # inspect first N bytes
BINARY_NULL_BYTE_THRESHOLD: float = 0.01     # >1% null bytes → binary
BINARY_NONPRINTABLE_THRESHOLD: float = 0.30  # >30% non-printable → binary

# ===========================================================================
# Phase 2 — Parsing Configuration
# ===========================================================================

# ---------------------------------------------------------------------------
# Python standard-library module names
# (used to classify imports as stdlib vs third-party vs local)
# ---------------------------------------------------------------------------
STDLIB_MODULES_PYTHON: frozenset[str] = frozenset({
    "abc", "ast", "asyncio", "base64", "binascii", "builtins", "calendar",
    "cgi", "cgitb", "chunk", "cmath", "cmd", "code", "codecs", "codeop",
    "collections", "colorsys", "compileall", "concurrent", "configparser",
    "contextlib", "contextvars", "copy", "copyreg", "cProfile", "csv",
    "ctypes", "curses", "dataclasses", "datetime", "dbm", "decimal",
    "difflib", "dis", "doctest", "email", "encodings", "enum", "errno",
    "faulthandler", "fcntl", "filecmp", "fileinput", "fnmatch", "fractions",
    "ftplib", "functools", "gc", "getopt", "getpass", "gettext", "glob",
    "grp", "gzip", "hashlib", "heapq", "hmac", "html", "http", "idlelib",
    "imaplib", "importlib", "inspect", "io", "ipaddress", "itertools",
    "json", "keyword", "lib2to3", "linecache", "locale", "logging",
    "lzma", "mailbox", "marshal", "math", "mimetypes", "mmap", "modulefinder",
    "multiprocessing", "netrc", "nis", "nntplib", "numbers", "operator",
    "optparse", "os", "ossaudiodev", "pathlib", "pdb", "pickle",
    "pickletools", "pipes", "pkgutil", "platform", "plistlib", "poplib",
    "posix", "posixpath", "pprint", "profile", "pstats", "pty", "pwd",
    "py_compile", "pyclbr", "pydoc", "queue", "quopri", "random", "re",
    "readline", "reprlib", "resource", "rlcompleter", "runpy", "sched",
    "secrets", "select", "selectors", "shelve", "shlex", "shutil", "signal",
    "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver",
    "spwd", "sqlite3", "sre_compile", "sre_constants", "sre_parse", "ssl",
    "stat", "statistics", "string", "stringprep", "struct", "subprocess",
    "sunau", "symtable", "sys", "sysconfig", "syslog", "tabnanny",
    "tarfile", "telnetlib", "tempfile", "termios", "test", "textwrap",
    "threading", "time", "timeit", "tkinter", "token", "tokenize",
    "trace", "traceback", "tracemalloc", "tty", "turtle", "turtledemo",
    "types", "typing", "unicodedata", "unittest", "urllib", "uu",
    "uuid", "venv", "warnings", "wave", "weakref", "webbrowser",
    "wsgiref", "xdrlib", "xml", "xmlrpc", "zipapp", "zipfile",
    "zipimport", "zlib", "zoneinfo", "_thread",
})

# ---------------------------------------------------------------------------
# Node.js built-in module names
# ---------------------------------------------------------------------------
STDLIB_MODULES_NODE: frozenset[str] = frozenset({
    "assert", "async_hooks", "buffer", "child_process", "cluster",
    "console", "constants", "crypto", "dgram", "diagnostics_channel",
    "dns", "domain", "events", "fs", "http", "http2", "https",
    "inspector", "module", "net", "os", "path", "perf_hooks",
    "process", "punycode", "querystring", "readline", "repl",
    "stream", "string_decoder", "timers", "tls", "trace_events",
    "tty", "url", "util", "v8", "vm", "wasi", "worker_threads",
    "zlib",
})

# ---------------------------------------------------------------------------
# Parsing limits
# ---------------------------------------------------------------------------
MAX_FUNCTION_BODY_CHARS: int     = 50_000  # truncate full_body beyond this
MAX_FILE_PARSE_TIMEOUT_SECONDS: int = 30   # abandon parse of one file
MINIFIED_LINE_LENGTH_THRESHOLD: int = 10_000  # skip if any line is this long

# ---------------------------------------------------------------------------
# Complexity counting: branching keywords per language
# ---------------------------------------------------------------------------
COMPLEXITY_KEYWORDS: dict[str, list[str]] = {
    "Python":     ["if", "elif", "for", "while", "try", "except", "with",
                   "and", "or", "assert"],
    "JavaScript": ["if", "else", "for", "while", "try", "catch", "switch",
                   "&&", "||", "??"],
    "TypeScript": ["if", "else", "for", "while", "try", "catch", "switch",
                   "&&", "||", "??"],
    "Java":       ["if", "else", "for", "while", "try", "catch", "switch",
                   "&&", "||"],
    "Go":         ["if", "else", "for", "switch", "select", "&&", "||"],
    "Rust":       ["if", "else", "for", "while", "loop", "match",
                   "&&", "||"],
    "C":          ["if", "else", "for", "while", "do", "switch",
                   "&&", "||"],
    "C++":        ["if", "else", "for", "while", "do", "switch", "try",
                   "catch", "&&", "||"],
    "Ruby":       ["if", "elsif", "unless", "while", "until", "for",
                   "rescue", "&&", "||"],
    "PHP":        ["if", "elseif", "else", "for", "foreach", "while",
                   "try", "catch", "&&", "||"],
    "Swift":      ["if", "else", "for", "while", "switch", "guard",
                   "catch", "&&", "||"],
    "Kotlin":     ["if", "else", "for", "while", "when", "try", "catch",
                   "&&", "||"],
}

# ---------------------------------------------------------------------------
# Entry point detection patterns per language
# ---------------------------------------------------------------------------
ENTRY_POINT_PATTERNS: dict[str, list[str]] = {
    "Python": [
        "if __name__", "def main", "app.run", "uvicorn.run",
        "manage.py", "wsgi.py", "asgi.py", "main.py", "app.py",
        "server.py", "run.py", "cli.py", "__main__.py",
    ],
    "JavaScript": [
        "index.js", "server.js", "app.js", "main.js",
        "bin/", "process.argv",
    ],
    "TypeScript": [
        "index.ts", "server.ts", "app.ts", "main.ts",
        "bin/", "process.argv",
    ],
    "Java": [
        "public static void main", "SpringApplication.run",
        "Application.java", "Main.java",
    ],
    "Go": [
        "func main()", "main.go",
    ],
    "Rust": [
        "fn main()", "main.rs",
    ],
    "C":   ["int main(", "main.c"],
    "C++": ["int main(", "main.cpp", "main.cc"],
}

# ---------------------------------------------------------------------------
# Architectural pattern signals: pattern name → path/content signals
# ---------------------------------------------------------------------------
ARCHITECTURAL_PATTERN_SIGNALS: dict[str, list[str]] = {
    "MVC": [
        "models/", "views/", "controllers/",
        "model.py", "view.py", "controller.py",
        "models.py", "views.py", "urls.py",          # Django
        "app/models", "app/views", "app/controllers", # Rails
    ],
    "Layered": [
        "services/", "repositories/", "handlers/",
        "service.py", "repository.py", "handler.py",
        "services.py", "repositories.py",
    ],
    "Microservices": [
        "services/", "gateway/", "docker-compose",
        "kubernetes/", "k8s/", "helm/",
    ],
    "Event-driven": [
        "events/", "handlers/", "listeners/",
        "subscribers/", "publishers/", "queue/",
        "celery", "kafka", "rabbitmq", "pubsub",
    ],
    "REST API": [
        "routes/", "endpoints/", "api/",
        "router.py", "routes.py", "serializers/",
        "@app.get", "@app.post", "@GetMapping", "@PostMapping",
    ],
    "CLI": [
        "cli/", "commands/", "click", "argparse", "typer",
        "cobra", "commander", "sys.argv",
    ],
    "Plugin/Extension": [
        "plugins/", "extensions/",
        "register_plugin", "add_extension",
    ],
    "Frontend Component": [
        "components/", "pages/",
        ".jsx", ".tsx",
        "ReactDOM", "createRoot", "Vue", "NgModule",
    ],
}

# ---------------------------------------------------------------------------
# Parsing output directory name (relative to repo folder)
# ---------------------------------------------------------------------------
PARSED_DIR_NAME: str = "parsed"
PARSE_MANIFEST_FILENAME: str = "parse_manifest.json"

# ===========================================================================
# Phase 3 — Chunking + Embedding Configuration
# ===========================================================================

# ---------------------------------------------------------------------------
# Embedding model
# ---------------------------------------------------------------------------
EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
EMBEDDING_DIMENSIONS: int = 384       # all-MiniLM-L6-v2 output size
EMBEDDING_BATCH_SIZE: int = 64        # chunks per encode() call
MAX_EMBEDDING_TOKENS: int = 256       # model wordpiece token limit

# ---------------------------------------------------------------------------
# Chunking limits
# ---------------------------------------------------------------------------
MAX_CHUNK_TOKENS: int          = 200  # target tokens per chunk (stay under model limit)
CHUNK_OVERLAP_TOKENS: int      = 40   # overlap tokens between sub-chunks
MIN_CHUNK_TOKENS: int          = 10   # skip chunks smaller than this
MAX_CONTENT_PREVIEW_CHARS: int = 200  # length of content_preview field

# ---------------------------------------------------------------------------
# ChromaDB
# ---------------------------------------------------------------------------
CHROMA_DB_PATH: str           = str(DATA_ROOT / "chroma_db")
CHROMA_COLLECTION_PREFIX: str = "codeautopsy"
# Full collection name format: codeautopsy__{owner}__{repo}

# ---------------------------------------------------------------------------
# Phase 3 Scaling — Concurrency
# ---------------------------------------------------------------------------
# Number of threads for concurrent file loading (I/O-bound).
# Rule of thumb: 4–8 for SSD, 16–32 for NFS/network storage, 1 to disable.
PHASE3_IO_WORKERS: int = 8

# Number of threads for concurrent chunk creation (CPU-bound; Chunker is stateless).
# Set to 1 to disable parallelism (useful for debugging or low-RAM environments).
# Note: Python GIL means threads share one CPU core for pure-Python work.
# For true CPU parallelism on large monorepos, switch to ProcessPoolExecutor.
PHASE3_CHUNK_WORKERS: int = 4

# ---------------------------------------------------------------------------
# Phase 3 Scaling — Incremental / Differential Chunking
# ---------------------------------------------------------------------------
# When True, only files whose SHA changed since the last run are re-chunked.
# Set to False to always process all files (equivalent to --force but for chunking only).
PHASE3_INCREMENTAL: bool = True

# Filename for the SQLite chunk registry inside each repo's chunks/ directory.
PHASE3_REGISTRY_FILENAME: str = "chunk_registry.db"

# ---------------------------------------------------------------------------
# Phase 3 Scaling — Embedding Cache
# ---------------------------------------------------------------------------
# Whether to use the persistent embedding cache (sha256(content) → vector).
EMBEDDING_CACHE_ENABLED: bool = True

# SQLite file for the shared embedding cache (one file, shared across all repos).
EMBEDDING_CACHE_PATH: str = str(DATA_ROOT / "embedding_cache.db")

# Maximum number of cached embeddings before LRU eviction triggers.
# 50,000 entries × ~1.5KB each = ~75MB of SQLite data.
EMBEDDING_CACHE_MAX_ENTRIES: int = 50_000

# ---------------------------------------------------------------------------
# Phase 3 Scaling — Retry Logic for ChromaDB writes
# ---------------------------------------------------------------------------
# Number of retry attempts for transient ChromaDB write failures.
PHASE3_CHROMA_WRITE_RETRIES: int = 3

# Delay (seconds) between ChromaDB write retries.  Doubles on each retry (exponential backoff).
PHASE3_CHROMA_RETRY_DELAY: float = 1.0

# ---------------------------------------------------------------------------
# Phase 3 Scaling — Telemetry
# ---------------------------------------------------------------------------
# Filename written to chunks/ directory after each pipeline run.
PHASE3_METRICS_FILENAME: str = "pipeline_metrics.json"

# ---------------------------------------------------------------------------
# Content templates — used by chunker.py to build chunk text
# Fill {placeholders} are replaced by _fill_template()
# ---------------------------------------------------------------------------
FUNCTION_CONTENT_TEMPLATE: str = """\
File: {file_path}
Language: {language}
Function: {qualified_name}
{decorators_line}
{signature_line}

{docstring_block}

{body}
""".strip()

CLASS_SUMMARY_CONTENT_TEMPLATE: str = """\
File: {file_path}
Language: {language}
Class: {qualified_name}
{base_classes_line}

{docstring_block}

Methods: {methods_list}
Attributes: {attributes_list}
""".strip()

FILE_SUMMARY_CONTENT_TEMPLATE: str = """\
File: {file_path}
Language: {language}
Module Summary for: {qualified_name}

Imports: {imports_summary}
Classes defined: {classes_list}
Functions defined: {functions_list}
Entry point: {is_entry_point}
{module_docstring_block}
""".strip()

IMPORT_CONTEXT_CONTENT_TEMPLATE: str = """\
File: {file_path}
Import dependencies for: {file_path}

External libraries used: {third_party_imports}
Local modules imported: {local_imports}
Standard library used: {stdlib_imports}
""".strip()


# ===========================================================================
# Phase 4 — RAG Q&A Layer Configuration
# ===========================================================================

# ---------------------------------------------------------------------------
# LLM Configuration
# ---------------------------------------------------------------------------
LLM_PROVIDER: str = "ollama"           # "ollama" (this computer), "gemini" or "groq" (cloud, only when chosen in .env: LLM_PROVIDER)
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434"      # from a container, the host's Ollama has another address
OLLAMA_MODEL: str = "phi4-mini"        # most right answers of the local models measured (project-records/evaluation/ANSWER_QUALITY_RESULTS.md); .env: OLLAMA_MODEL
# Context window asked for on every call (.env: OLLAMA_NUM_CTX). The server default on a small GPU is 4096, and a
# longer prompt is then cut from the start without any error.
OLLAMA_NUM_CTX: int = 8192
# Longest wait for one local generation (.env: OLLAMA_TIMEOUT_S). Closing the request also stops the server's work.
OLLAMA_TIMEOUT_S: float = 600.0
# Optional cloud model, used only with LLM_PROVIDER=gemini. Pinned: a "-latest" alias moves between models. Override with GEMINI_MODEL in .env.
GEMINI_MODEL: str = "gemini-3.5-flash-lite"
# Gemini models can spend hidden "thinking" tokens out of max_output_tokens
# (2,303 of a 2,400 budget on a measured story run), truncating answers.
# This headroom is added on top of every caller's visible-answer budget.
GEMINI_THINKING_HEADROOM_TOKENS: int = 8192
GEMINI_RPM_LIMIT: int = 15             # Gemini free tier rate limit
GROQ_MODEL: str = "llama-3.3-70b-versatile" # Default Groq model

# ---------------------------------------------------------------------------
# RAG Configuration
# ---------------------------------------------------------------------------
TOP_K_SEMANTIC: int = 15               # Initial heuristic — not benchmarked against recall.
                                       # Increasing this improves recall at the cost of context
                                       # window budget. Evaluate with precision@k on a fixed
                                       # Q&A set before changing.
TOP_K_KEYWORD: int = 10                # Initial heuristic paired with TOP_K_SEMANTIC.
                                       # 15 semantic + 10 keyword = 25 candidates before dedup.
HYDE_ENABLED: bool = False             # An invented code sample as a second search text. Measured on 85 questions: the deciding
                                       # code reached the prompt equally often without it, it costs a model call (2 s) for each
                                       # question, and its changing text made the evidence differ from one run to the next.
TOP_K_HYDE: int = 8                    # Initial heuristic. HyDE benefit is validated on
                                       # code-specific embedding models (CodeBERT, UniXcoder).
                                       # all-MiniLM-L6-v2 is a general sentence-pair model;
                                       # the benefit in this embedding space is unverified.
TOP_K_FINAL: int = 12                  # Initial heuristic. 15+10+8 = 33 candidates fused to
                                       # 12 — dedup rate varies by query. Not measured.
                                       # Sent to context builder after reciprocal rank fusion.

GRAPH_EXPANSION_DEPTH: int = 1         # 1 hop = direct callers/callees only.
                                       # NOTE: README references 2-hop BFS in some places;
                                       # this config controls the actual retriever behaviour.
                                       # Increasing to 2 expands context but may add noise
                                       # from unrelated transitive dependencies.
MAX_EXPANSION_CHUNKS: int = 6          # Max chunks added by graph expansion per query.
                                       # Initial heuristic — not tuned against answer quality.

# ---------------------------------------------------------------------------
# Context Window Management
# ---------------------------------------------------------------------------
MAX_CONTEXT_TOKENS: int = 3000         # Conservative limit chosen to stay within the
                                       # smallest supported model (Groq free-tier context).
                                       # At 200-token chunks, this allows ~12 chunks max.
                                       # Whether 12 chunks are sufficient for multi-file
                                       # architectural questions has not been evaluated.
MAX_ANSWER_TOKENS: int = 1000          # Max tokens in LLM answer. Initial heuristic.
CONTEXT_CHUNK_SEPARATOR: str = "\n\n---\n\n"

# ---------------------------------------------------------------------------
# Hybrid Search Weights
# ---------------------------------------------------------------------------
SEMANTIC_WEIGHT: float = 0.65          # Initial heuristic — no ablation study performed.
                                       # Rationale: conceptual questions ("how does auth work?")
                                       # are more common than exact-symbol lookups, so semantic
                                       # search is weighted higher. To evaluate: build a 50-question
                                       # eval set split between conceptual and symbol-lookup queries,
                                       # test at SEMANTIC_WEIGHT in [0.5, 0.6, 0.65, 0.7, 0.8],
                                       # report MRR. One degree of freedom — KEYWORD_WEIGHT = 1 - this.
KEYWORD_WEIGHT: float = 0.35           # Complement of SEMANTIC_WEIGHT (must sum to 1.0).

# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------
MAX_CONVERSATION_TURNS: int = 20       # max turns per session
MAX_HISTORY_TOKENS: int = 800          # max tokens from history to include
                                       # in each subsequent turn's context

# ---------------------------------------------------------------------------
# Reranking
# ---------------------------------------------------------------------------
# Off by default: on the held-out questions of the second-repository benchmark the reranker did not clear the
# bar set in advance, and it adds about 0.7 s on CPU (project-records/evaluation/RETRIEVAL_BENCHMARK.md). Opt in with RERANK_ENABLED=true.
RERANK_ENABLED: bool = os.getenv("RERANK_ENABLED", "false").strip().lower() in ("1", "true", "yes")
# Diversity selection: 1.0 = none (the ranked order is kept). Lower values showed no held-out benefit.
MMR_LAMBDA: float = float(os.getenv("MMR_LAMBDA", "1.0"))
# Weight of the symbol-name and file-path BM25 field added to the content score (0 = content only).
BM25_NAME_WEIGHT: float = float(os.getenv("BM25_NAME_WEIGHT", "0.0"))
# Make "added"/"adding" match "add" in BM25 (Porter leaves them as "ad"). Off: measured on development questions only.
BM25_REJOIN_DOUBLED_STEMS: bool = os.getenv("BM25_REJOIN_DOUBLED_STEMS", "false").strip().lower() in ("1", "true", "yes")
# A reranking call slower than this is abandoned and the fusion order is used.
RERANK_TIMEOUT_SECONDS: float = float(os.getenv("RERANK_TIMEOUT_SECONDS", "30"))
# Characters of each chunk the reranker reads (the model also truncates at 512 tokens).
RERANK_MAX_CHARS: int = 512

# ---------------------------------------------------------------------------
# Query classification keywords
# ---------------------------------------------------------------------------
WHAT_IS_KEYWORDS: list[str] = [
    "what is", "what are", "describe", "explain what",
    "tell me about", "what does"
]
HOW_DOES_KEYWORDS: list[str] = [
    "how does", "how do", "how is", "how are",
    "how to", "walk me through", "explain how"
]
WHERE_IS_KEYWORDS: list[str] = [
    "where is", "where are", "where does", "find",
    "locate", "which file", "which function"
]
WHY_IS_KEYWORDS: list[str] = [
    "why is", "why are", "why does", "why was",
    "reason for", "purpose of", "rationale"
]
WHAT_CALLS_KEYWORDS: list[str] = [
    "what calls", "who calls", "what uses",
    "what depends on", "callers of"
]
WHAT_IMPORTS_KEYWORDS: list[str] = [
    "what imports", "what does it import",
    "dependencies of", "what requires"
]
WHAT_BREAKS_KEYWORDS: list[str] = [
    "what breaks", "what would break",
    "impact of removing", "what depends on",
    "side effects of changing"
]
COMPARE_KEYWORDS: list[str] = [
    "compare", "difference between", "vs", "versus",
    "similar to", "how does X differ"
]

# ===========================================================================
# Phase 5 — LangGraph Agent (Call Graph Traversal) Configuration
# ===========================================================================

# ---------------------------------------------------------------------------
# Traversal limits
# ---------------------------------------------------------------------------
MAX_TRAVERSAL_DEPTH: int = 6           # max hops from entry point
MAX_TRAVERSAL_NODES: int = 500         # stop if graph grows beyond this
DEFAULT_LLM_BUDGET: int = 30           # Initial heuristic. Chosen to cover ~80% of
                                       # entry-point-reachable functions in a medium-size
                                       # repo (<200 files) without exceeding Groq free-tier
                                       # rate limits. Coverage-vs-cost tradeoff not formally
                                       # measured.

# ---------------------------------------------------------------------------
# Hub node detection
# ---------------------------------------------------------------------------
HUB_NODE_THRESHOLD: int = 5            # Initial heuristic. Any function with in-degree
                                       # >= 5 is flagged as an architectural hub. On stdlib-
                                       # heavy repos (e.g. Flask), utility functions like
                                       # os.path.join or jsonify may be incorrectly flagged.
                                       # Calibration per repo size or a relative threshold
                                       # (e.g. top 5% by in-degree) would be more robust.

# ---------------------------------------------------------------------------
# LLM analysis eligibility (only these get deep LLM analysis)
# ---------------------------------------------------------------------------
ANALYZE_ENTRY_POINTS: bool = True      # always analyze entry points
ANALYZE_HUBS: bool = True              # analyze hub nodes
ANALYZE_DEPTH_THRESHOLD: int = 3       # Initial heuristic — nodes at depth > 3 are
                                       # assumed to be implementation details, not
                                       # architectural concerns. Not validated.
ANALYZE_CROSS_LAYER: bool = True       # Always analyze cross-layer calls (sensible default).
MIN_COMPLEXITY_FOR_ANALYSIS: int = 3   # Initial heuristic. NOTE: the complexity score is
                                       # keyword token frequency (count of 'if', 'for', etc.
                                       # in the function body) — it is NOT cyclomatic
                                       # complexity (unique control-flow paths). A score of
                                       # 3 means the function body contains 3 branching
                                       # keywords, not that it has 3 independent paths.

# ---------------------------------------------------------------------------
# Architectural layer detection — file path signals
# ---------------------------------------------------------------------------
LAYER_SIGNALS: dict[str, list[str]] = {
    "entry":      ["main", "app", "server", "index", "run",
                   "start", "cli", "manage", "wsgi", "asgi"],
    "controller": ["controller", "handler", "router", "route",
                   "endpoint", "view", "resource"],
    "service":    ["service", "usecase", "business", "logic",
                   "manager", "processor", "orchestrator"],
    "repository": ["repository", "repo", "dao", "store",
                   "database", "db", "storage", "persistence"],
    "model":      ["model", "entity", "schema", "domain",
                   "struct", "type", "dto", "record"],
    "utility":    ["util", "helper", "common", "shared",
                   "lib", "tool", "mixin", "base"],
    "config":     ["config", "setting", "env", "constant",
                   "conf", "cfg"],
    "middleware": ["middleware", "interceptor", "filter",
                   "guard", "auth", "cors", "logging"],
    "external":   []  # assigned to unresolved/external calls
}

# ---------------------------------------------------------------------------
# Traversal output
# ---------------------------------------------------------------------------
TRAVERSAL_OUTPUT_DIR: str = "traversal"
