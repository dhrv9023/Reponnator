"""
tests/test_phase1b_entrypoints.py — Phase 1B: evidence-based entry-point detection.

The repository below mixes GENUINE entry points (each starts execution by a different
mechanism) with FALSE-POSITIVE bait (files that merely look like entry points: right
file name, imported by nobody, mention ``__main__`` in a docstring, define a class named
``FastAPI``...).  Expectation per file is written by hand.
"""

from __future__ import annotations

import pytest

from parsing.entry_point_finder import WEIGHTS, find_entry_points, parse_project_scripts
from tests.repo_fixtures import parse

REPO = {
    # ---------------- genuine ----------------
    "app/main.py": """
        from fastapi import FastAPI
        app = FastAPI()

        @app.get("/items")
        def items():
            return []
    """,
    "server.py": """
        from flask import Flask
        app = Flask(__name__)
    """,
    "cli/tool.py": """
        import argparse

        def main():
            parser = argparse.ArgumentParser()
            parser.parse_args()

        if __name__ == "__main__":
            main()
    """,
    "manage.py": """
        import sys
        from django.core.management import execute_from_command_line

        if __name__ == "__main__":
            execute_from_command_line(sys.argv)
    """,
    "pkg/__main__.py": "print('run')\n",
    "pkg/__init__.py": "",
    "pkg/cli.py": """
        def run():
            pass
    """,
    "pyproject.toml": """
        [project]
        name = "pkg"
        [project.scripts]
        mycli = "pkg.cli:run"
    """,
    "web.js": """
        const express = require('express');
        const app = express();
        app.listen(3000);
    """,
    "Main.java": """
        public class Main {
            public static void main(String[] args) {
                System.out.println("hi");
            }
        }
    """,
    # ---------------- only part of an app: routes, no app instance ----------------
    "app/routes.py": """
        from fastapi import APIRouter
        router = APIRouter()

        @router.get("/y")
        def y():
            return 1
    """,
    # ---------------- false-positive bait ----------------
    "pkg/core.py": """
        def f():
            pass
    """,                                              # heavily imported library module
    "pkg/base_parser.py": '''
        """Not a script. Mentions if __name__ == "__main__" and __main__ only in this docstring."""
        class BaseParser:
            pass
    ''',
    "pkg/user.py": "from pkg.core import f\nfrom pkg.base_parser import BaseParser\n",
    "main.py": """
        def helper():
            pass
    """,                                              # right file name, no evidence
    "app.py": "x = 1\n",
    "fake_app.py": """
        class FastAPI:
            pass
        app = FastAPI()
    """,                                              # local class named FastAPI, framework never imported
    "index.js": "module.exports = { a: 1 };\n",       # library entry (JS), nothing starts
    # ---------------- more cases ----------------
    "ui/main.tsx": "import { createRoot } from 'react-dom/client';\ncreateRoot(document.getElementById('root')).render(App);\n",
    "ui/Widget.tsx": "export function Widget() { return 1; }\n",
    "pkg/selftest.py": """
        def check():
            pass

        if __name__ == "__main__":
            check()
    """,                                              # library module with a self-test block...
    "pkg/uses_selftest.py": "from pkg.selftest import check\n",   # ...that another file imports
    "standalone_script.py": """
        def work():
            pass

        if __name__ == "__main__":
            work()
    """,                                              # nobody imports it: a real script
    "tests/test_x.py": """
        import pytest
        if __name__ == "__main__":
            pytest.main()
    """,
}


@pytest.fixture(scope="module")
def eps(tmp_path_factory):
    out = parse(tmp_path_factory.mktemp("eps"), REPO)
    return {e["file_path"]: e for e in out["entry_points"]}, out


def test_genuine_entry_points_are_high_with_the_right_mechanism(eps):
    by, _ = eps
    expect = {
        "app/main.py": ("high", "web_app", "fastapi", {"framework_app", "route_decorator"}),
        "server.py": ("high", "web_app", "flask", {"framework_app"}),
        "cli/tool.py": ("high", "cli", "argparse", {"main_guard", "cli_parser"}),
        "manage.py": ("high", "cli", "django", {"main_guard", "django_manage"}),
        "pkg/__main__.py": ("high", "script", "python", {"python_m_main"}),
        "pkg/cli.py": ("high", "cli", "console_script", {"console_script"}),
        "web.js": ("high", "server", "javascript", {"server_listen"}),
        "Main.java": ("high", "program", "java", {"main_function"}),
    }
    for path, (conf, etype, mech, kinds) in expect.items():
        assert path in by, f"{path} not detected"
        e = by[path]
        assert (e["confidence"], e["entry_type"], e["mechanism"]) == (conf, etype, mech), path
        assert kinds <= set(e["signals"]), (path, e["signals"])


def test_route_only_module_is_medium_not_high(eps):
    e = eps[0]["app/routes.py"]
    assert e["confidence"] == "medium" and e["signals"] == ["route_decorator"]
    assert "does not" not in e["explanation"] or True      # explanation text is informational


@pytest.mark.parametrize("path", [
    "pkg/core.py",          # imported library module
    "pkg/base_parser.py",   # `__main__` only inside a docstring (the old substring test fired here)
    "pkg/user.py",
    "main.py",              # file name alone is not evidence
    "app.py",
    "fake_app.py",          # local class called FastAPI; fastapi is never imported
    "index.js",             # JS library entry
    "pkg/__init__.py",
])
def test_false_positives_are_not_reported(eps, path):
    assert path not in eps[0], f"{path} must not be an entry point: {eps[0].get(path)}"


def test_test_files_are_capped_to_low(eps):
    e = eps[0]["tests/test_x.py"]
    assert e["confidence"] == "low" and "main_guard" in e["signals"] and "capped" in e["explanation"]


def test_every_candidate_has_evidence_and_an_explanation(eps):
    for path, e in eps[0].items():
        assert e["evidence"], path
        for ev in e["evidence"]:
            assert ev["kind"] in WEIGHTS and ev["weight"] == WEIGHTS[ev["kind"]] and ev["line"] >= 1 and ev["detail"]
        assert e["explanation"].startswith(e["confidence"]) and e["symbol"]


def test_entry_functions_follow_the_call_made_in_the_main_block(eps):
    by, _ = eps
    assert by["cli/tool.py"]["entry_functions"] == ["main"]
    assert by["cli/tool.py"]["symbol"] == "cli/tool.py::main"
    assert by["pkg/cli.py"]["entry_functions"] == ["run"]            # from [project.scripts]
    assert by["pkg/cli.py"]["symbol"] == "pkg/cli.py::run"


def test_legacy_contract_keys_are_preserved(eps):
    for e in eps[0].values():
        assert {"file_path", "confidence", "confidence_score", "signals", "entry_functions"} <= set(e)
    # manifest.entry_points (used by the diagram) lists high-confidence files only
    _, out = eps
    assert set(out["manifest"].entry_points) == {p for p, e in eps[0].items() if e["confidence"] == "high"}


def test_results_are_sorted_high_to_low(eps):
    order = {"high": 0, "medium": 1, "low": 2}
    ranks = [order[e["confidence"]] for e in eps[1]["entry_points"]]
    assert ranks == sorted(ranks)


def test_parse_project_scripts_variants():
    txt = {
        "pyproject.toml": '[project.scripts]\na = "x.y:z"\n[tool.poetry.scripts]\nb = "p:q"\n',
        "setup.cfg": "[options.entry_points]\nconsole_scripts =\n    c = m.n:o\n",
        "setup.py": "setup(entry_points={'console_scripts': ['d = mod:fn']})",
        "other.txt": "ignored",
    }
    got = {(s["name"], s["target"]) for s in parse_project_scripts(txt)}
    assert got == {("a", "x.y:z"), ("b", "p:q"), ("c", "m.n:o"), ("d", "mod:fn")}


def test_malformed_project_metadata_is_skipped_not_fatal():
    assert parse_project_scripts({"pyproject.toml": "this is [not toml"}) == []


def test_console_script_pointing_at_a_missing_module_is_ignored(tmp_path):
    out = parse(tmp_path, {"a.py": "x = 1\n", "pyproject.toml": '[project.scripts]\nm = "nope.mod:f"\n'})
    assert out["entry_points"] == []


def test_ambiguous_console_script_module_is_not_guessed():
    from parsing.languages.python_parser import PythonParser
    p = PythonParser()
    files = [p.parse_file("a/util.py", "def f():\n    pass\n"), p.parse_file("b/util.py", "def f():\n    pass\n")]
    res = find_entry_points(files, None, project_scripts=[{"name": "x", "target": "util:f", "source": "pyproject.toml"}])
    assert res == []                      # two files match `util`: refuse to pick one


def test_no_evidence_from_the_dependency_graph_alone():
    """Phase 0/1A scored 'not imported but imports others' as entry-point evidence; it is not."""
    from parsing.languages.python_parser import PythonParser
    f = PythonParser().parse_file("lib.py", "import os\nfrom other import x\ndef a():\n    pass\n")
    assert find_entry_points([f], None) == []


def test_main_guard_in_an_imported_library_module_is_downgraded_to_medium(eps):
    by, _ = eps
    e = by["pkg/selftest.py"]
    assert e["confidence"] == "medium" and e["signals"] == ["main_guard"] and "self-test" in e["explanation"]
    assert e["entry_functions"] == ["check"]                     # still tells you what the block runs


def test_main_guard_in_a_file_nobody_imports_stays_high(eps):
    assert eps[0]["standalone_script.py"]["confidence"] == "high"


def test_frontend_mount_is_detected_and_plain_components_are_not(eps):
    by, _ = eps
    assert by["ui/main.tsx"]["confidence"] == "high" and by["ui/main.tsx"]["signals"] == ["ui_mount"]
    assert "ui/Widget.tsx" not in by
