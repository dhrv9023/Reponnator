"""
tests/blueprint_fixtures.py — synthetic repositories with hand-written expected blueprints (Phase 3).

The expectations were written from the source text of each repository, before the builder was run on them.  They list
EVERYTHING that should be there: a missing entry and an extra one both fail.  Strings like ``pw_...`` are planted
secrets; test_phase3_blueprint.py checks that none reaches the output.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from typing import Optional

from ingestion.file_filter import get_doc_file_label, get_file_language, should_fetch_file
from ingestion.snapshot import git_blob_sha

COMMIT = "c0ffee" + "0" * 34
TREE = "7ee" + "0" * 37
SECRETS = ["pw_redis_91", "pw_pg_4432", "pw_env_777", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"]


def make_repo(root: Path, files: dict[str, str], name: str = "shop", pinned: bool = True) -> Path:
    """Write what ingestion would have written: the real filter decides which files are downloaded and which are only listed."""
    repo = root / f"acme__{name}"
    entries, skipped = [], []
    for rel, src in files.items():
        data = textwrap.dedent(src).lstrip("\n").encode("utf-8")
        ok, reason = should_fetch_file(rel, len(data))
        if not ok or not data:
            skipped.append({"path": rel, "reason": reason if not ok else "content fetch returned None (binary, empty, or API error)", "size_bytes": len(data)})
            continue
        target = repo / "files" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries.append({"path": rel, "language": get_file_language(rel) or get_doc_file_label(rel) or "Unknown", "size_bytes": len(data), "sha": git_blob_sha(data)})
    manifest = {"repo": {"owner": "acme", "name": name}, "files": entries, "skipped_files": skipped, "fetch_timestamp": "2026-01-01T00:00:00Z"}
    if pinned:
        manifest["snapshot"] = {"schema_version": 1, "status": "pinned", "url": f"https://github.com/acme/{name}", "owner": "acme", "name": name, "default_branch": "main",
                                "commit_sha": COMMIT, "tree_sha": TREE, "tree_truncated": False, "files_verified": len(entries), "ingested_at": "2026-01-01T00:00:00Z"}
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return repo


def normalize(bp: dict) -> dict:
    """The comparable core of a blueprint: entry points by name instead of hash, infrastructure as kind/name."""
    ep = {e["id"]: f"{e['type']} {e['name']}" for e in bp["entry_points"]}
    infra = {i["id"]: f"{i['kind']} {i['name']}" for i in bp["infrastructure"]}

    def ref(r: Optional[dict]):
        return None if r is None else ep.get(r["id"]) or infra.get(r["id"]) or r["id"]

    return {
        "status": bp["completeness"]["status"],
        "components": {c["id"]: (c["type"], c["parent_id"], [t["name"] for t in c["traits"]]) for c in bp["components"]},
        "entry_points": {(e["type"], e["name"], e["verification"], e["handler_symbol"]) for e in bp["entry_points"]},
        "data_stores": {d["id"]: (d["usage_level"], d["databases"], d["operations"], d["targets"]) for d in bp["data_stores"]},
        "external_services": {s["id"]: (s["scope"], s["methods"]) for s in bp["external_services"]},
        "channels": {c["id"]: (c["link"], c["producers"], c["consumers"]) for c in bp["channels"]},
        "brokers": {b["id"]: (b["usage_level"], b["systems"]) for b in bp["brokers"]},
        "infrastructure": set(infra.values()),
        "dependencies": {(d["component_id"], d["name"]): d["usage_level"] for d in bp["inventory"]["dependencies"]},
        "relationships": {(r["type"], ref(r["source"]), ref(r["target"]) if r["resolution"] != "ambiguous" else tuple(ref(c) for c in r["candidates"]), r["resolution"]) for r in bp["relationships"]},
        "unknowns": {(u["kind"], ref({"id": u["subject"]})) for u in bp["unknowns"]},
    }


E, I, A, U = "established", "inferred", "ambiguous", "unresolved"

# ===========================================================================
# A — simple Python application
# ===========================================================================
SIMPLE = {
    "requirements.txt": "fastapi==0.110\nhttpx>=0.27\npsycopg2-binary\n",
    "app/__init__.py": '"""Order API."""\n',
    "app/main.py": """
        from fastapi import FastAPI
        from app.services import create_order

        app = FastAPI()

        @app.post("/orders")
        def post_order(item: str):
            return create_order(item)
        """,
    "app/services.py": """
        import sqlite3
        import httpx

        def save(item):
            conn = sqlite3.connect("orders.db")
            conn.execute("INSERT INTO orders (item) VALUES (?)", (item,))
            conn.commit()

        def create_order(item):
            save(item)
            httpx.post("https://api.payments.example.com/charge", json={"item": item})
            return {"ok": True}
        """,
    "tests/test_app.py": """
        import sqlite3
        from app.services import create_order

        def test_it():
            sqlite3.connect("only-in-a-test.db").execute("SELECT * FROM secret_table")
            assert create_order("x")
        """,
}
EXPECTED_SIMPLE = {
    "status": "complete",
    "components": {"cmp:.": ("backend", None, ["http_api"]), "cmp:app": ("package", "cmp:.", ["http_api"])},
    "entry_points": {("http_route", "POST /orders", "verified", "app/main.py::post_order"), ("application_init", "app/main.py", "verified", None)},
    "data_stores": {"db:.:sqlite3": ("operation", ["SQLite"], {"transaction": 1, "write": 1}, ["orders"]), "db:.:psycopg2": ("declared", [], {}, [])},
    "external_services": {"svc:api.payments.example.com": ("external", ["POST"])},
    "channels": {}, "brokers": {}, "infrastructure": set(),
    "dependencies": {("cmp:.", "fastapi"): "initialized", ("cmp:.", "httpx"): "operation", ("cmp:.", "psycopg2-binary"): "declared"},
    "relationships": {
        ("contains", "cmp:.", "cmp:app", E),
        ("imports", "app/main.py", "app/services.py", E), ("imports", "tests/test_app.py", "app/services.py", E),
        ("calls", "app/main.py::post_order", "app/services.py::create_order", E), ("calls", "app/services.py::create_order", "app/services.py::save", E),
        ("calls", "tests/test_app.py::test_it", "app/services.py::create_order", E),
        ("serves_route", "app/main.py::post_order", "http_route POST /orders", E),
        ("connects_to", "app/services.py::save", "db:.:sqlite3", E), ("writes_to", "app/services.py::save", "db:.:sqlite3", E),
        ("calls_external", "app/services.py::create_order", "svc:api.payments.example.com", E),
    },
    "unknowns": set(),
}

# ===========================================================================
# B — asynchronous application
# ===========================================================================
ASYNC = {
    "requirements.txt": "celery\nsqlalchemy\n",
    "worker/celery_app.py": """
        from celery import Celery

        app = Celery("jobs", broker="redis://:pw_redis_91@cache:6379/0")
        """,
    "worker/tasks.py": """
        from sqlalchemy import create_engine, text
        from worker.celery_app import app

        engine = create_engine("postgresql://svc:pw_pg_4432@db/app")

        @app.task(queue="reports")
        def build_report(day):
            with engine.connect() as conn:
                conn.execute(text("INSERT INTO reports (day) VALUES (:day)"), {"day": day})

        @app.task
        def cleanup():
            return None
        """,
    "web/api.py": """
        from worker.tasks import build_report

        def request_report(day):
            build_report.delay(day)

        async def refresh():
            return 1

        async def page():
            return await refresh()
        """,
    "docker-compose.yml": """
        services:
          worker:
            build: .
            command: celery -A worker.celery_app worker
            depends_on: [cache, db]
          cache:
            image: redis:7
          db:
            image: postgres:16
            environment:
              POSTGRES_PASSWORD: pw_env_777
        """,
}
EXPECTED_ASYNC = {
    "status": "complete",
    "components": {"cmp:.": ("worker", None, ["worker", "containerized"]), "cmp:web": ("module_group", "cmp:.", []), "cmp:worker": ("module_group", "cmp:.", ["worker"])},
    "entry_points": {("worker_task", "build_report", "verified", "worker/tasks.py::build_report"), ("worker_task", "cleanup", "verified", "worker/tasks.py::cleanup")},
    "data_stores": {"db:.:SQLAlchemy": ("operation", ["PostgreSQL"], {"write": 1}, ["reports"])},
    "external_services": {},
    "channels": {"chan:Celery:reports": (I, ["web/api.py::request_report"], ["worker/tasks.py::build_report"]), "chan:Celery:?.": (U, [], ["worker/tasks.py::cleanup"])},
    "brokers": {"broker:.:Celery": ("operation", ["Redis"])},
    "infrastructure": {"compose_service worker", "compose_service cache", "compose_service db"},
    "dependencies": {("cmp:.", "celery"): "operation", ("cmp:.", "sqlalchemy"): "operation"},
    "relationships": {
        ("contains", "cmp:.", "cmp:web", E), ("contains", "cmp:.", "cmp:worker", E),
        ("imports", "web/api.py", "worker/tasks.py", E), ("imports", "worker/tasks.py", "worker/celery_app.py", E), ("depends_on", "cmp:web", "cmp:worker", E),
        ("calls", "web/api.py::page", "web/api.py::refresh", E),
        ("enqueues", "web/api.py::request_report", "worker/tasks.py::build_report", E),
        ("publishes_to", "web/api.py::request_report", "chan:Celery:reports", E),
        ("consumes_from", "worker/tasks.py::build_report", "chan:Celery:reports", E), ("consumes_from", "worker/tasks.py::cleanup", "chan:Celery:?.", E),
        ("connects_to", "worker/celery_app.py", "broker:.:Celery", E), ("connects_to", "worker/tasks.py", "db:.:SQLAlchemy", E),
        ("writes_to", "worker/tasks.py::build_report", "db:.:SQLAlchemy", E),
        ("depends_on", "compose_service worker", "compose_service cache", E), ("depends_on", "compose_service worker", "compose_service db", E),
        ("configured_by", "cmp:.", "compose_service worker", E),
    },
    "unknowns": {("channel_link", "chan:Celery:?.")},
}

# ===========================================================================
# C — frontend / backend monorepo
# ===========================================================================
MONOREPO = {
    "package.json": '{"private": true, "workspaces": ["frontend"]}\n',
    "frontend/package.json": '{\n  "name": "shop-web",\n  "dependencies": {"react": "^18"}\n}\n',
    "frontend/src/main.tsx": """
        import { createRoot } from "react-dom/client";
        import App from "./App";

        createRoot(document.getElementById("root")!).render(<App />);
        """,
    "frontend/src/App.tsx": """
        import React from "react";
        import { loadOrders } from "./api/orders";

        export default function App() {
          loadOrders();
          return <p>Call http.createServer( to start a server</p>;
        }
        """,
    "frontend/src/api/orders.ts": """
        export async function loadOrders() {
          return fetch("/api/orders");
        }
        """,
    "backend/pyproject.toml": '[project]\nname = "shop-api"\ndependencies = ["flask"]\n',
    "backend/Dockerfile": "FROM python:3.12\nCOPY . /srv\nCMD [\"flask\", \"run\"]\n",
    "backend/shop/__init__.py": "",
    "backend/shop/web.py": """
        from flask import Flask

        app = Flask(__name__)

        @app.get("/api/orders")
        def list_orders():
            return []
        """,
    "docker-compose.yml": """
        services:
          api:
            build: ./backend
          web:
            build: ./frontend
            depends_on: [api]
        """,
}
EXPECTED_MONOREPO = {
    "status": "complete",
    "components": {
        "cmp:.": ("repository", None, ["packaged"]),
        "cmp:backend": ("backend", "cmp:.", ["http_api", "packaged", "containerized"]), "cmp:backend/shop": ("package", "cmp:backend", ["http_api"]),
        "cmp:frontend": ("frontend", "cmp:.", ["ui", "packaged", "containerized"]), "cmp:frontend/src": ("module_group", "cmp:frontend", ["ui"]), "cmp:frontend/src/api": ("module_group", "cmp:frontend/src", []),
    },
    "entry_points": {("http_route", "GET /api/orders", "verified", "backend/shop/web.py::list_orders"), ("application_init", "backend/shop/web.py", "verified", None), ("ui_mount", "frontend/src/main.tsx", "verified", None)},
    "data_stores": {}, "channels": {}, "brokers": {},
    "external_services": {"svc:same-origin:frontend": ("internal", ["GET"])},
    "infrastructure": {"compose_service api", "compose_service web", "container_build stage-0"},
    "dependencies": {("cmp:backend", "flask"): "initialized", ("cmp:frontend", "react"): "imported"},
    "relationships": {
        ("contains", "cmp:.", "cmp:backend", E), ("contains", "cmp:.", "cmp:frontend", E), ("contains", "cmp:backend", "cmp:backend/shop", E), ("contains", "cmp:frontend", "cmp:frontend/src", E), ("contains", "cmp:frontend/src", "cmp:frontend/src/api", E),
        ("imports", "frontend/src/main.tsx", "frontend/src/App.tsx", E), ("imports", "frontend/src/App.tsx", "frontend/src/api/orders.ts", E),
        ("depends_on", "cmp:frontend/src", "cmp:frontend/src/api", E),
        ("calls", "frontend/src/App.tsx::App", "frontend/src/api/orders.ts::loadOrders", I),
        ("serves_route", "backend/shop/web.py::list_orders", "http_route GET /api/orders", E),
        ("calls_external", "frontend/src/api/orders.ts::loadOrders", "svc:same-origin:frontend", E),
        ("depends_on", "compose_service web", "compose_service api", E), ("built_from", "compose_service api", "container_build stage-0", E),
        ("configured_by", "cmp:backend", "compose_service api", E), ("configured_by", "cmp:backend", "container_build stage-0", E), ("configured_by", "cmp:frontend", "compose_service web", E),
    },
    "unknowns": set(),
}

# ===========================================================================
# D — library
# ===========================================================================
LIBRARY = {
    "pyproject.toml": '[project]\nname = "mathx"\nrequires-python = ">=3.10"\n',
    "src/mathx/__init__.py": '"""mathx/__init__.py — Small vector maths."""\nfrom .core import Vector\n',
    "src/mathx/core.py": """
        from mathx.util import clean

        class Base:
            def norm(self):
                return 0

        class Vector(Base):
            def length(self):
                return clean(self.norm())
        """,
    "src/mathx/util.py": "def clean(x):\n    return round(x, 6)\n",
    "tests/test_core.py": "from mathx import Vector\n\ndef test_vector():\n    assert Vector().length() == 0\n",
}
EXPECTED_LIBRARY = {
    "status": "complete",
    "components": {"cmp:.": ("library", None, ["packaged"]), "cmp:src/mathx": ("package", "cmp:.", [])},
    "entry_points": set(), "data_stores": {}, "external_services": {}, "channels": {}, "brokers": {}, "infrastructure": set(), "dependencies": {},
    "relationships": {
        ("contains", "cmp:.", "cmp:src/mathx", E),
        ("imports", "src/mathx/__init__.py", "src/mathx/core.py", E), ("imports", "src/mathx/core.py", "src/mathx/util.py", E), ("imports", "tests/test_core.py", "src/mathx/__init__.py", E),
        ("inherits", "src/mathx/core.py::Vector", "src/mathx/core.py::Base", E),
        ("calls", "src/mathx/core.py::Vector.length", "src/mathx/core.py::Base.norm", E), ("calls", "src/mathx/core.py::Vector.length", "src/mathx/util.py::clean", E),
        ("calls", "tests/test_core.py::test_vector", "src/mathx/core.py::Vector", E),
    },
    "unknowns": set(),
}

# ===========================================================================
# E — incomplete and ambiguous
# ===========================================================================
MESSY = {
    "run.py": """
        import requests
        from helpers import load

        def fetch(url):
            return requests.get(url)

        def main():
            load()
            missing_everywhere()
            return fetch("x")
        """,
    "one/helpers.py": "def load():\n    return 1\n",
    "two/helpers.py": "def load():\n    return 2\n",
    "deploy.sh": "#!/bin/sh\necho deploy\n",
    "schema.sql": "CREATE TABLE t (id int);\n",
}
EXPECTED_MESSY = {
    "status": "complete",
    "components": {"cmp:.": ("unknown", None, []), "cmp:one": ("module_group", "cmp:.", []), "cmp:two": ("module_group", "cmp:.", [])},
    # label corrected after the first run: Phase 1B reports an uncalled main() as a hint and names no handler
    "entry_points": {("main_module", "run.py", "candidate", None)},
    "data_stores": {}, "channels": {}, "brokers": {}, "infrastructure": set(), "dependencies": {},
    "external_services": {"svc:?:.:requests": ("unknown", ["GET"])},
    "relationships": {
        ("contains", "cmp:.", "cmp:one", E), ("contains", "cmp:.", "cmp:two", E),
        ("imports", "run.py", ("one/helpers.py", "two/helpers.py"), A),
        ("calls", "run.py::main", ("one/helpers.py::load", "two/helpers.py::load"), A), ("calls", "run.py::main", "run.py::fetch", E),
        ("calls_external", "run.py::fetch", "svc:?:.:requests", E),
    },
    "unknowns": {("component_type", "cmp:."), ("http_destination", "svc:?:.:requests"), ("unsupported_language", "Shell")},
}

GOLDEN = {"simple": (SIMPLE, EXPECTED_SIMPLE), "async": (ASYNC, EXPECTED_ASYNC), "monorepo": (MONOREPO, EXPECTED_MONOREPO), "library": (LIBRARY, EXPECTED_LIBRARY), "messy": (MESSY, EXPECTED_MESSY)}
