"""
tests/test_readme_ingestion.py — Regression tests for README / manifest handling.

Bug: READMEs and package manifests were dropped at ingestion, so the story
engine had to guess a repository's purpose from code fragments alone.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))


# ===========================================================================
# Ingestion filter
# ===========================================================================

class TestDocFileFilter:

    def test_root_readme_fetched(self):
        from ingestion.file_filter import should_fetch_file
        assert should_fetch_file("README.md", 4096) == (True, "ok")

    @pytest.mark.parametrize("path", [
        "readme.rst", "README", "package.json", "pyproject.toml",
        "Cargo.toml", "go.mod", "requirements.txt", "web/package.json",
        "backend/README.md",
    ])
    def test_root_and_one_deep_docs_fetched(self, path):
        from ingestion.file_filter import should_fetch_file
        assert should_fetch_file(path, 2048) == (True, "ok")

    def test_vendored_readme_rejected(self):
        from ingestion.file_filter import should_fetch_file
        ok, _ = should_fetch_file("vendor/some_dep/README.md", 2048)
        assert not ok

    def test_ignored_directory_wins_over_doc_status(self):
        from ingestion.file_filter import should_fetch_file
        ok, reason = should_fetch_file("src/node_modules/pkg/README.md", 2048)
        assert not ok
        ok, reason = should_fetch_file("node_modules/README.md", 2048)
        assert not ok
        assert "ignored directory" in reason

    def test_too_deep_readme_rejected(self):
        from ingestion.file_filter import should_fetch_file
        ok, reason = should_fetch_file("docs/guide/README.md", 2048)
        assert not ok
        assert "extension" in reason

    def test_non_purpose_docs_and_lockfiles_rejected(self):
        from ingestion.file_filter import should_fetch_file
        assert not should_fetch_file("CHANGELOG.md", 2048)[0]
        assert not should_fetch_file("package-lock.json", 2048)[0]

    def test_doc_size_limit_still_applies(self):
        from config import MAX_FILE_SIZE_BYTES
        from ingestion.file_filter import should_fetch_file
        ok, reason = should_fetch_file("README.md", MAX_FILE_SIZE_BYTES + 1)
        assert not ok
        assert "too large" in reason

    def test_docs_get_label_but_no_language(self):
        """Docs get a manifest label, but never a code language (keeps stats clean)."""
        from ingestion.file_filter import get_doc_file_label, get_file_language
        assert get_doc_file_label("README.md") == "Markdown"
        assert get_doc_file_label("pyproject.toml") == "TOML"
        assert get_doc_file_label("src/app.py") is None
        assert get_file_language("README.md") is None

    def test_docs_excluded_from_language_stats(self):
        from ingestion.language_detector import detect_languages
        result = detect_languages([
            {"path": "README.md", "size": 9000},
            {"path": "package.json", "size": 9000},
            {"path": "app.py", "size": 1000},
        ])
        assert list(result["languages"]) == ["Python"]

    def test_parser_skips_doc_files(self, tmp_path):
        """Docs are stored in manifest.json `files` but must never reach a parser."""
        from parsing.parse_orchestrator import parse_repository

        files = {
            "README.md": "# Tool\n\ndef looks_like_code(): pass\n",
            "pyproject.toml": '[project]\nname = "tool"\n',
            "tool.py": "def run():\n    return 1\n",
        }
        (tmp_path / "files").mkdir()
        for rel, body in files.items():
            (tmp_path / "files" / rel).write_text(body)
        (tmp_path / "manifest.json").write_text(json.dumps({
            "repo": {"owner": "o", "name": "tool"},
            "files": [
                {"path": "README.md", "language": "Markdown", "sha": "r", "size_bytes": 40},
                {"path": "pyproject.toml", "language": "TOML", "sha": "p", "size_bytes": 30},
                {"path": "tool.py", "language": "Python", "sha": "t", "size_bytes": 30},
            ],
        }))

        manifest = parse_repository(tmp_path, force_reparse=True)

        assert manifest.total_files_parsed == 1
        parsed_paths = [
            json.loads(p.read_text())["file_path"]
            for p in (tmp_path / "parsed" / "files").glob("*.json")
        ]
        assert parsed_paths == ["tool.py"]


# ===========================================================================
# Story context — README excerpt
# ===========================================================================

_README = """\
# VoiceGuard

[![CI](https://github.com/x/y/actions/workflows/ci.yml/badge.svg)](https://github.com/x/y/actions) [![PyPI](https://img.shields.io/pypi/v/voiceguard.svg)](https://pypi.org/p/voiceguard)
![logo](docs/logo.png)

VoiceGuard detects AI-generated deepfake speech in real time. It extracts MFCC
features with librosa and classifies clips with a lightweight LSTM, exposing the
detector through a FastAPI service that call-centre software can query.

## Installation

```bash
pip install voiceguard
```

## Usage

```python
from voiceguard import Detector
score = Detector().score("call.wav")
```

## License

MIT, see LICENSE for the full text which is long and irrelevant.
"""


def _write_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    """Minimal Phase 1 + Phase 2 layout containing *files*."""
    from ingestion.file_filter import get_doc_file_label, get_file_language

    (tmp_path / "files").mkdir()
    entries = []
    for rel, body in files.items():
        dest = tmp_path / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf-8")
        entries.append({
            "path": rel,
            "language": get_file_language(rel) or get_doc_file_label(rel) or "Unknown",
            "size_bytes": len(body),
            "sha": rel,
        })
    (tmp_path / "manifest.json").write_text(json.dumps({
        "repo": {"owner": "o", "name": "voiceguard", "description": ""},
        "language_analysis": {"primary_language": "Python", "languages": {}},
        "files": entries,
    }))
    parsed = tmp_path / "parsed"
    parsed.mkdir()
    (parsed / "parse_manifest.json").write_text(json.dumps({"repo_owner": "o", "repo_name": "voiceguard"}))
    (parsed / "call_graph.json").write_text(json.dumps({"edges": [], "adjacency": {}, "reverse_adjacency": {}}))
    (parsed / "dependency_map.json").write_text(json.dumps({"edges": []}))
    (parsed / "patterns.json").write_text(json.dumps([]))
    (parsed / "entry_points.json").write_text(json.dumps([]))
    return tmp_path


class TestReadmeExcerpt:

    def test_excerpt_loaded_and_cleaned(self, tmp_path):
        from story.context_builder import StoryContextBuilder

        repo = _write_repo(tmp_path, {"README.md": _README, "voiceguard/core.py": "x = 1\n"})
        excerpt = StoryContextBuilder(repo)._load_readme_excerpt()

        assert "detects AI-generated deepfake speech" in excerpt
        assert "badge.svg" not in excerpt and "shields.io" not in excerpt
        assert "logo.png" not in excerpt
        assert "pip install" not in excerpt, "install-only fences must be stripped"
        assert 'Detector().score("call.wav")' in excerpt, "usage examples must be kept"
        assert "irrelevant" not in excerpt, "license section must be dropped"

    def test_excerpt_capped(self, tmp_path):
        from story.context_builder import README_CHAR_BUDGET, StoryContextBuilder

        long_readme = "# Big\n\n" + ("This sentence describes the project at length.\n" * 400)
        repo = _write_repo(tmp_path, {"README.md": long_readme})
        excerpt = StoryContextBuilder(repo)._load_readme_excerpt()

        assert 0 < len(excerpt) <= README_CHAR_BUDGET + 40

    def test_root_readme_preferred_over_nested(self, tmp_path):
        from story.context_builder import StoryContextBuilder

        repo = _write_repo(tmp_path, {
            "web/README.md": "# Web\n\nThe frontend.\n",
            "README.md": _README,
        })
        excerpt = StoryContextBuilder(repo)._load_readme_excerpt()

        assert excerpt.startswith("# VoiceGuard")

    def test_missing_readme_returns_empty(self, tmp_path):
        from story.context_builder import StoryContextBuilder

        repo = _write_repo(tmp_path, {"app.py": "print('hi')\n"})
        builder = StoryContextBuilder(repo)

        assert builder._load_readme_excerpt() == ""
        context = builder.build()
        assert context.readme_excerpt == ""
        assert context.readme_quality == "missing"

    def test_unreadable_readme_falls_back(self, tmp_path):
        """Listed in the manifest but missing on disk → warning + empty, no exception."""
        from story.context_builder import StoryContextBuilder

        repo = _write_repo(tmp_path, {"README.md": _README})
        (repo / "files" / "README.md").unlink()

        assert StoryContextBuilder(repo)._load_readme_excerpt() == ""

    def test_readme_quality(self):
        from story.context_builder import clean_readme, readme_quality

        assert readme_quality(clean_readme(_README)) == "substantive"
        assert readme_quality(clean_readme("# my-project\n\n```bash\npip install my-project\n```\n")) == "thin"
        assert readme_quality("") == "missing"

    def test_manifest_summarised(self, tmp_path):
        from story.context_builder import StoryContextBuilder

        pkg = json.dumps({
            "name": "voiceguard-ui", "description": "Dashboard for VoiceGuard",
            "scripts": {"dev": "vite"}, "dependencies": {"react": "^18", "wavesurfer.js": "^7"},
        })
        repo = _write_repo(tmp_path, {"README.md": _README, "web/package.json": pkg})
        manifests = StoryContextBuilder(repo)._load_project_manifests()

        assert manifests[0]["path"] == "web/package.json"
        assert "wavesurfer.js" in manifests[0]["content"]
        assert "vite" not in manifests[0]["content"], "scripts are noise"


class TestCodeClues:

    def test_clues_from_docstrings_routes_and_imports(self, tmp_path):
        from story.context_builder import StoryContextBuilder

        repo = _write_repo(tmp_path, {"app.py": "x = 1\n"})
        per_file = repo / "parsed" / "files"
        per_file.mkdir()
        (per_file / "a.json").write_text(json.dumps({
            "file_path": "voiceguard/api.py",
            "module_docstring": "HTTP service that scores uploaded audio clips for deepfake speech.",
            "functions": [{
                "name": "score", "qualified_name": "api.score",
                "decorators": ['@app.post("/score")'], "full_body": "",
            }],
            "classes": [],
            "imports": [
                {"module": "fastapi", "is_third_party": True},
                {"module": "librosa.feature", "is_third_party": True},
            ],
        }))
        (per_file / "b.json").write_text(json.dumps({
            "file_path": "tests/test_api.py",
            "module_docstring": "Tests for the API module, should not be a clue.",
            "functions": [], "classes": [],
            "imports": [{"module": "pytest", "is_third_party": True}],
        }))

        clues = "\n".join(StoryContextBuilder(repo).build().code_clues)

        assert "scores uploaded audio clips" in clues
        assert "POST /score" in clues
        assert "librosa" in clues and "fastapi" in clues
        assert "pytest" not in clues and "should not be a clue" not in clues


# ===========================================================================
# Story prompt
# ===========================================================================

def _context(**overrides):
    from story import StoryContext
    base = dict(
        repo_name="o/voiceguard", primary_language="Python", total_files=3,
        total_functions=5, total_classes=1, detected_pattern="REST API",
        entry_points=[], core_utilities=[], top_modules=[], has_circular_deps=False,
        complexity_hotspots=[], architectural_signals=[],
        repo_description="Deepfake voice detector",
    )
    base.update(overrides)
    return StoryContext(**base)


def _prompt(context) -> str:
    from story.repponator import Repponator
    return Repponator._build_user_prompt(object.__new__(Repponator), context)


class TestStoryPrompt:

    def test_readme_in_prompt_before_source(self):
        context = _context(
            readme_excerpt="VoiceGuard detects AI-generated deepfake speech.",
            readme_quality="substantive",
            file_contents=[{"path": "a.py", "language": "Python", "content": "x = 1"}],
        )
        prompt = _prompt(context)

        assert "VoiceGuard detects AI-generated deepfake speech." in prompt
        assert "Repository Description: Deepfake voice detector" in prompt
        assert prompt.index("--- PROJECT'S OWN README") < prompt.index("--- ACTUAL SOURCE CODE")
        assert "ground truth" in prompt

    def test_missing_readme_stated(self):
        prompt = _prompt(_context())
        assert "No README found in this repository." in prompt
        assert "ground truth" not in prompt

    def test_thin_readme_treated_as_hint(self):
        prompt = _prompt(_context(readme_excerpt="# voiceguard", readme_quality="thin"))
        assert "# voiceguard" in prompt
        assert "hint" in prompt.lower()
        assert "ground truth" not in prompt

    def test_code_clues_in_prompt(self):
        prompt = _prompt(_context(code_clues=["HTTP routes: POST /score"]))
        assert "POST /score" in prompt

    def test_response_schema_unchanged(self):
        """The JSON contract consumed by _parse_response and the frontend must not drift."""
        prompt = _prompt(_context())
        for key in ("project_summary", "tech_stack", "primary_commitment", "origin_story",
                    "how_it_flows", "key_modules", "design_tensions", "founding_metaphor", "verdict"):
            assert f'"{key}"' in prompt
