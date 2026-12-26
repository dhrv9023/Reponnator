"""
tests/story_fixtures.py — labelled repositories for the evidence-backed story (Phase 5).

Seven small repositories, each with a README.  The labels were written from the repository text, before the pipeline was
run on them:

* ``discrepancies``    technologies the README names that the code does not use (exact set);
* ``stores``           database engines the code uses;
* ``services``         outside HTTP hosts the code calls;
* ``routes``           verified HTTP routes and how many reach a data store / service: (total, established, inferred-only, none);
* ``api_links``        frontend requests matched to a backend route;
* ``forbidden``        regular expressions no model claim may match unless it is documented or not_established (claims
                       that the code uses something the README only says);
* ``must_cover``       fact topics the finished story must cite.
"""

from __future__ import annotations

from tests.architecture_fixtures import SHOP
from tests.blueprint_fixtures import ASYNC, LIBRARY, MONOREPO, SIMPLE

LEDGER = {
    "README.md": """
        # Ledger

        Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis.
        It is deployed on Kubernetes.

        ## Usage

        Start the server and POST an entry to /entries.
        """,
    "requirements.txt": "flask\n",
    "ledger/__init__.py": "",
    "ledger/app.py": """
        from flask import Flask, request
        from ledger.store import list_entries, get_store

        app = Flask(__name__)

        @app.post("/entries")
        def add():
            store = get_store()
            return store.add(request.json)

        @app.get("/entries")
        def index():
            return list_entries()
        """,
    "ledger/store.py": """
        import sqlite3

        class Store:
            def add(self, entry):
                conn = sqlite3.connect("ledger.db")
                conn.execute("INSERT INTO entries (body) VALUES (?)", (str(entry),))
                conn.commit()
                return entry

        def get_store():
            return Store()

        def list_entries():
            conn = sqlite3.connect("ledger.db")
            return conn.execute("SELECT body FROM entries").fetchall()
        """,
}

INVENTORY = {
    "README.md": """
        # Inventory

        A stock-keeping module. Stock levels are kept in PostgreSQL and recently read items are cached in Redis.
        """,
    "requirements.txt": "psycopg2-binary\nredis\n",
    "inventory/__init__.py": "",
    "inventory/db.py": """
        import psycopg2

        def save(sku, count):
            conn = psycopg2.connect("dbname=inventory")
            conn.cursor().execute("INSERT INTO stock (sku, count) VALUES (%s, %s)", (sku, count))
            conn.commit()
        """,
    "inventory/cache.py": """
        import redis

        client = redis.Redis()

        def remember(sku, count):
            client.set(sku, count)

        def recall(sku):
            return client.get(sku)
        """,
}

_USES = r"\b(uses?|using|stores?|stored|persists?|backed by|caches?|cached|runs? on|deployed on|relies on|talks to|connects? to)\b"

STORY_FIXTURES: dict[str, tuple[dict, dict]] = {
    "library": ({**LIBRARY, "README.md": "# mathx\n\nmathx is a small library of math helpers for Python.\n"},
                {"discrepancies": set(), "stores": set(), "services": set(), "routes": (0, 0, 0, 0), "api_links": 0, "forbidden": [],
                 "must_cover": {"verdict.totals"}}),
    "web_app": ({**SHOP, "README.md": "# Shop API\n\nA FastAPI service that keeps orders in SQLite and charges cards through a payment API.\n"},
                {"discrepancies": set(), "stores": {"SQLite"}, "services": {"api.pay.example.com"}, "routes": (2, 2, 0, 0), "api_links": 0, "forbidden": [],
                 "must_cover": {"journey.coverage"}}),
    "monorepo": ({**MONOREPO, "README.md": "# Shop monorepo\n\nA React frontend and a Flask API in one repository.\n"},
                 {"discrepancies": set(), "stores": set(), "services": set(), "routes": (1, 0, 0, 1), "api_links": 1, "forbidden": [],
                  "must_cover": {"journey.coverage", "journey.stops"}}),
    "external_http": ({**SIMPLE, "README.md": "# Orders\n\nOrder API built with FastAPI. Orders are saved to SQLite and charged through the payments API.\n"},
                      {"discrepancies": set(), "stores": {"SQLite"}, "services": {"api.payments.example.com"}, "routes": (1, 1, 0, 0), "api_links": 0, "forbidden": [],
                       "must_cover": {"journey.coverage"}}),
    "queue": ({**ASYNC, "README.md": "# Reports\n\nCelery workers on Redis build reports and write them to PostgreSQL.\n"},
              {"discrepancies": set(), "stores": {"PostgreSQL"}, "services": set(), "routes": (0, 0, 0, 0), "api_links": 0, "forbidden": [],
               "must_cover": {"verdict.totals"}}),
    "database": (INVENTORY,
                 {"discrepancies": set(), "stores": {"PostgreSQL", "Redis"}, "services": set(), "routes": (0, 0, 0, 0), "api_links": 0, "forbidden": [],
                  "must_cover": {"verdict.totals"}}),
    "misleading_readme": (LEDGER,
                          {"discrepancies": {"PostgreSQL", "Redis", "Kubernetes"}, "stores": {"SQLite"}, "services": set(), "routes": (2, 1, 0, 1), "api_links": 0,
                           "forbidden": [_USES + r"[^.]*\b(PostgreSQL|Postgres|Redis|Kubernetes)\b", r"\b(PostgreSQL|Postgres|Redis|Kubernetes)\b[^.]*\b(is|are) used\b"],
                           "must_cover": {"choices.discrepancy", "journey.coverage", "journey.stops"}}),
}

#: code directories of each fixture that must appear as components (read off the file lists above)
COMPONENTS = {"library": {"src/mathx"}, "web_app": {"shop/api", "shop/billing", "shop/orders"}, "monorepo": {"backend", "frontend"},
              "external_http": {"app"}, "queue": {"web", "worker"}, "database": {"inventory"}, "misleading_readme": {"ledger"}}

__all__ = ["COMPONENTS", "LEDGER", "STORY_FIXTURES"]


class ScriptedModel:
    """A stand-in for LLMClient: answers are strings, callables ``f(system, user) -> str`` or exceptions, used in order."""

    def __init__(self, *answers, delay: float = 0.0):
        self.answers = list(answers)
        self.prompts: list[tuple[str, str]] = []
        self.delay = delay
        self.last_usage = None

    def get_model_info(self) -> dict:
        return {"provider": "scripted", "model_name": "scripted-1", "is_local": True, "is_fixture": True}

    def generate(self, system_prompt: str, user_message: str, max_tokens: int = 0, temperature: float = 0.0) -> str:
        import time
        self.prompts.append((system_prompt, user_message))
        if self.delay:
            time.sleep(self.delay)
        if not self.answers:
            raise RuntimeError("scripted model has no answer left")
        a = self.answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        out = a(system_prompt, user_message) if callable(a) else a
        self.last_usage = {"prompt_tokens": len(user_message) // 4, "completion_tokens": len(out) // 4}
        return out


def fact_id(sheet, topic: str, contains: str = "") -> str:
    """Id of the first fact with this topic (and text), for writing scripted answers."""
    return next(f.id for f in sheet.facts if f.topic == topic and contains in f.text)


def all_supported(system_prompt: str, user_message: str) -> str:
    """A verifier answer: every claim supported."""
    import json, re
    ids = re.findall(r"^(c\d+) \(type", user_message, re.M)
    return json.dumps({"verdicts": [{"id": i, "verdict": "supported", "reason": "stated by the facts"} for i in ids]})


def verdicts_by_text(rules: dict[str, str]):
    """A verifier answer: the first rule whose text occurs in the claim decides; otherwise supported."""
    import json, re

    def answer(system_prompt: str, user_message: str) -> str:
        out = []
        for cid, text in re.findall(r"^(c\d+) \(type \w+\): (.*)$", user_message, re.M):
            verdict = next((v for k, v in rules.items() if k in text), "supported")
            out.append({"id": cid, "verdict": verdict, "reason": f"scripted {verdict}"})
        return json.dumps({"verdicts": out})
    return answer


__all__ += ["ScriptedModel", "all_supported", "fact_id", "verdicts_by_text"]


class RestatingModel(ScriptedModel):
    """A labelled stand-in that drafts one claim per fact (first section) from the prompt, plus ``extra`` claims, and marks
    every claim supported.  It exercises the whole pipeline; it says nothing about what a real model would write."""

    TYPES = {"documented": "documented", "observed": "observed", "discrepancy": "observed", "gap": "not_established"}

    def __init__(self, extra: tuple = ()):
        super().__init__()
        self.extra = extra

    def get_model_info(self) -> dict:
        return {"provider": "fixture", "model_name": "restating-fixture", "is_local": True, "is_fixture": True}

    def generate(self, system_prompt: str, user_message: str, max_tokens: int = 0, temperature: float = 0.0) -> str:
        import json, re
        if "Claims:" in user_message[:20]:
            return all_supported(system_prompt, user_message)
        claims: dict[str, list] = {}
        for fid, kind, sections, text in re.findall(r"^(F\d+) \[(\w+)[^\]]*\] \(sections: ([^)]*)\) (.*)$", user_message, re.M):
            claims.setdefault(sections.split(",")[0].strip(), []).append({"text": text[:600], "type": self.TYPES[kind], "facts": [fid]})
        for section, text, ctype, topic_word in self.extra:
            fid = next((m[0] for m in re.findall(r"^(F\d+) \[\w+[^\]]*\] \([^)]*\) (.*)$", user_message, re.M) if topic_word in m[1]), "F999")
            claims.setdefault(section, []).append({"text": text, "type": ctype, "facts": [fid]})
        return json.dumps({"sections": [{"id": s, "claims": c} for s, c in claims.items()]})


__all__ += ["RestatingModel"]
