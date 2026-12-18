"""
tests/architecture_fixtures.py — repositories with hand-written expected diagrams (Phase 4).

Each expectation lists every node and every arrow of one view.  They were written from the repository text before the
builders were run on it.  Arrows are ``(from, to, relationship types, resolution)``; ``E`` established, ``I`` inferred, ``M`` mixed.
"""

from __future__ import annotations

from tests.blueprint_fixtures import ASYNC, LIBRARY, MESSY, MONOREPO, SIMPLE

E, I, M = "established", "inferred", "mixed"

# --- a project with sub-components, databases, an external API, a branch, an inferred call and a dead end -------------------
SHOP = {
    "requirements.txt": "fastapi\nsqlalchemy\nrequests\nredis\n",
    "shop/__init__.py": "",
    "shop/api/__init__.py": "",
    "shop/api/app.py": """
        from fastapi import FastAPI
        from shop.orders.service import place_order, list_orders

        app = FastAPI()

        @app.post("/orders")
        def create(body: dict):
            return place_order(body)

        @app.get("/orders")
        def index():
            return list_orders()
        """,
    "shop/orders/__init__.py": "",
    "shop/orders/service.py": """
        from shop.orders.store import Store
        from shop.billing.client import charge

        def validate(body):
            return bool(body)

        def place_order(body):
            if not validate(body):
                return None
            store = Store()
            store.save(body)
            charge(body)
            body.audit.track("order")
            return body

        def list_orders():
            return Store().all()
        """,
    "shop/orders/store.py": """
        import sqlite3

        class Store:
            def __init__(self):
                self.conn = sqlite3.connect("shop.db")

            def save(self, body):
                conn = sqlite3.connect("shop.db")
                conn.execute("INSERT INTO orders (body) VALUES (?)", (body,))

            def all(self):
                conn = sqlite3.connect("shop.db")
                return conn.execute("SELECT * FROM orders").fetchall()
        """,
    "shop/billing/__init__.py": "",
    "shop/billing/client.py": """
        import requests

        def charge(body):
            return requests.post("https://api.pay.example.com/charge", json=body)
        """,
}

# expected default component view: the three packages of shop/
SHOP_COMPONENTS = {
    "nodes": {"cmp:shop/api", "cmp:shop/orders", "cmp:shop/billing", "db:.:sqlite3", "svc:api.pay.example.com"},
    "groups": {"cmp:."},          # corrected after the first run: shop/ holds only an empty __init__.py, which Phase 3 treats as a container
    "edges": {
        ("cmp:shop/api", "cmp:shop/orders", ("calls", "imports"), E), ("cmp:shop/orders", "cmp:shop/billing", ("calls", "imports"), E),
        ("cmp:shop/orders", "db:.:sqlite3", ("connects_to", "reads_from", "writes_to"), E), ("cmp:shop/billing", "svc:api.pay.example.com", ("calls_external",), E),
    },
}
SHOP_CONTEXT = {
    "nodes": {"in:http:cmp:.", "prj:.", "db:.:sqlite3", "svc:api.pay.example.com"},
    "groups": {"system"},
    "edges": {
        ("in:http:cmp:.", "prj:.", ("serves_route",), E), ("prj:.", "db:.:sqlite3", ("connects_to", "reads_from", "writes_to"), E), ("prj:.", "svc:api.pay.example.com", ("calls_external",), E),
    },
}
_S, _T = "sym:shop/orders/service.py::", "sym:shop/orders/store.py::"
# corrected after the first run: validate() leads to no system, so it is counted on place_order until that is expanded
# POST /orders.  store.save is resolved through the local constructor, which Phase 1B calls inferred.
SHOP_FLOW = {
    "nodes": {"entry:POST /orders", "sym:shop/api/app.py::create", f"{_S}place_order", f"{_T}Store.__init__", f"{_T}Store.save", "sym:shop/billing/client.py::charge", "db:.:sqlite3", "svc:api.pay.example.com"},
    "groups": set(),
    "edges": {
        ("entry:POST /orders", "sym:shop/api/app.py::create", ("serves_route",), E), ("sym:shop/api/app.py::create", f"{_S}place_order", ("calls",), E),
        (f"{_S}place_order", f"{_T}Store.__init__", ("calls",), E), (f"{_S}place_order", f"{_T}Store.save", ("calls",), I), (f"{_S}place_order", "sym:shop/billing/client.py::charge", ("calls",), E),
        (f"{_T}Store.__init__", "db:.:sqlite3", ("connects_to",), E), (f"{_T}Store.save", "db:.:sqlite3", ("connects_to", "writes_to"), E), ("sym:shop/billing/client.py::charge", "svc:api.pay.example.com", ("calls_external",), E),
    },
}

# --- deployment: everything the extractors know ----------------------------------------------------------------------------
DEPLOY = {
    "app/main.py": "print('x')\n",
    "Dockerfile": "FROM node:20 AS build\nRUN npm ci\nFROM nginx:1.27\nCOPY --from=build /app /srv\nEXPOSE 80\nCMD [\"nginx\"]\n",
    "docker-compose.yml": """
        services:
          web:
            build: .
            ports: ["80:80"]
            networks: [front]
            depends_on: [db, ghost]
          db:
            image: postgres:16
            networks: [front]
            volumes: ["data:/var/lib/postgresql"]
        networks:
          front: {}
        volumes:
          data: {}
        """,
    "k8s/app.yaml": """
        apiVersion: apps/v1
        kind: Deployment
        metadata: {name: web}
        spec:
          selector: {matchLabels: {app: web}}
          template:
            metadata: {labels: {app: web}}
            spec:
              containers:
                - name: web
                  image: registry.example.com/web:1
        ---
        apiVersion: v1
        kind: Service
        metadata: {name: web}
        spec:
          selector: {app: web}
          ports: [{port: 80}]
        ---
        apiVersion: networking.k8s.io/v1
        kind: Ingress
        metadata: {name: edge}
        spec:
          rules:
            - host: shop.example.com
              http: {paths: [{path: /, backend: {service: {name: web, port: {number: 80}}}}]}
        """,
    ".github/workflows/ci.yml": """
        name: CI
        on: [push]
        jobs:
          test:
            runs-on: ubuntu-latest
            steps: [{run: pytest}]
          deploy:
            runs-on: ubuntu-latest
            needs: [test]
            steps: [{run: kubectl apply -f k8s}]
        """,
    ".gitlab-ci.yml": """
        stages: [build, test]
        compile:
          stage: build
          script: [make]
        check:
          stage: test
          needs: [compile]
          script: [pytest]
        """,
}
# nodes and arrows by "kind name" (their ids are Phase 2 hashes)
DEPLOY_RUNTIME = {
    "nodes": {"Docker build stage build", "Docker build stage stage-1", "Compose service web", "Compose service db", "Compose network front", "Compose volume data", "Deployment web", "Service web", "Ingress edge", "module group app", "unknown shop"},
    "groups": {"configuration file Dockerfile", "configuration file Docker Compose", "configuration file Kubernetes"},
    "edges": {
        ("Docker build stage stage-1", "Docker build stage build", ("built_from",), E), ("Compose service web", "Docker build stage stage-1", ("built_from",), E), ("Compose service web", "Compose service db", ("depends_on",), E),
        ("Compose service web", "Compose network front", ("connects_to",), E), ("Compose service db", "Compose network front", ("connects_to",), E), ("Compose service db", "Compose volume data", ("mounts",), E),
        ("Ingress edge", "Service web", ("connects_to",), E), ("Service web", "Deployment web", ("connects_to",), E), ("unknown shop", "Compose service web", ("configured_by",), E), ("unknown shop", "Docker build stage stage-1", ("configured_by",), E),
    },
}
DEPLOY_RUNTIME["nodes"].discard("module group app")          # no configuration file builds app/ itself
DEPLOY_AUTOMATION = {
    # corrected after the first run: a GitLab file has no name of its own
    "nodes": {"CI job test", "CI job deploy", "CI job compile", "CI job check"}, "groups": {"CI workflow CI", "CI workflow .gitlab-ci.yml"},
    "edges": {("CI job deploy", "CI job test", ("depends_on",), E), ("CI job check", "CI job compile", ("depends_on",), E)},
}

ASYNC_CONTEXT = {
    "nodes": {"prj:.", "db:.:SQLAlchemy", "broker:.:Celery", "chan:Celery:reports", "chan:Celery:?.", "cfg cache", "cfg db"},
    "groups": {"system"},
    "edges": {
        ("prj:.", "db:.:SQLAlchemy", ("connects_to", "writes_to"), E), ("prj:.", "broker:.:Celery", ("connects_to",), E), ("prj:.", "chan:Celery:reports", ("consumes_from", "publishes_to"), E), ("prj:.", "chan:Celery:?.", ("consumes_from",), E),
        ("prj:.", "cfg cache", ("depends_on",), E), ("prj:.", "cfg db", ("depends_on",), E),
    },
}
MONOREPO_COMPONENTS = {
    "nodes": {"cmp:frontend", "cmp:backend", "svc:same-origin:frontend"}, "groups": {"cmp:."},
    "edges": {("cmp:frontend", "svc:same-origin:frontend", ("calls_external",), E),
              ("cmp:frontend", "cmp:backend", ("calls_api",), I)},     # Phase 5: fetch("/api/orders") fits the only GET /api/orders route; which server answers is not in the code
}
_F = "file:src/mathx/"
LIBRARY_COMPONENTS = {
    "nodes": {f"{_F}__init__.py", f"{_F}core.py", f"{_F}util.py"}, "groups": {"cmp:.", "cmp:src/mathx"},
    "edges": {(f"{_F}__init__.py", f"{_F}core.py", ("imports",), E), (f"{_F}core.py", f"{_F}util.py", ("calls", "imports"), E)},
}

#: name -> (repository, build_view arguments, expectation)
GOLDEN_VIEWS = {
    "shop components": (SHOP, {"view": "components"}, SHOP_COMPONENTS),
    "shop context": (SHOP, {"view": "context"}, SHOP_CONTEXT),
    "shop flow": (SHOP, {"view": "flow", "entry": "POST /orders"}, SHOP_FLOW),
    "library components": (LIBRARY, {"view": "components"}, LIBRARY_COMPONENTS),
    "monorepo components": (MONOREPO, {"view": "components"}, MONOREPO_COMPONENTS),
    "async context": (ASYNC, {"view": "context"}, ASYNC_CONTEXT),
    "deployment runtime": (DEPLOY, {"view": "deployment", "layer": "runtime"}, DEPLOY_RUNTIME),
    "deployment automation": (DEPLOY, {"view": "deployment", "layer": "automation"}, DEPLOY_AUTOMATION),
}

# --- labels that try to break a diagram -----------------------------------------------------------------------------------------
HOSTILE_NAMES = ['"]; click A "javascript:alert(1)', "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "end\nsubgraph x", "a|b{c}(d)[e]", "graph TD; A-->B", "%%{init: {'theme':'x'}}%%", "‮gnp.exe", "x" * 5000]

__all__ = ["ASYNC", "GOLDEN_VIEWS", "HOSTILE_NAMES", "LIBRARY", "MESSY", "MONOREPO", "SHOP", "SIMPLE", "DEPLOY"]
