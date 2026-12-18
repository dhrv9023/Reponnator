"""
parsing/extractors/manifests.py — what the project DECLARES it depends on.

Finding subtypes (category ``dependency``)
    ``package``   a direct dependency: name, version constraint as written, scope (runtime | dev | optional | peer | build | indirect)
    ``runtime``   a required language/runtime version (python, node, go, java)
    ``script``    a named project script (package.json scripts, console scripts) with its command redacted

A declared package proves a declaration.  ``attributes.usage`` (filled by engine.py after all extractors ran)
says how far up the ladder declared -> imported -> initialized -> operation the code actually goes.

Lockfiles are deliberately not read: they list transitive packages, which says nothing about this
project's own choices (ingestion also skips them).  ``go.mod`` marks indirect modules itself.
"""

from __future__ import annotations

import configparser
import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath
from typing import Optional

from parsing.extractors.base import Extractor, cover
from parsing.extractors.redaction import redact_text

MAX_DEPS_PER_FILE = 2_000

# package -> (technology, kind).  Only used to LABEL a declaration.
KNOWN = {
    # python
    "fastapi": ("FastAPI", "web_framework"), "flask": ("Flask", "web_framework"), "django": ("Django", "web_framework"), "starlette": ("Starlette", "web_framework"),
    "djangorestframework": ("Django REST Framework", "web_framework"), "aiohttp": ("aiohttp", "http_client"), "requests": ("requests", "http_client"), "httpx": ("httpx", "http_client"),
    "sqlalchemy": ("SQLAlchemy", "database"), "sqlmodel": ("SQLModel", "database"), "psycopg": ("psycopg", "database"), "psycopg2": ("psycopg2", "database"), "psycopg2-binary": ("psycopg2", "database"),
    "asyncpg": ("asyncpg", "database"), "pymongo": ("PyMongo", "database"), "motor": ("Motor", "database"), "redis": ("Redis client", "database"), "aiosqlite": ("aiosqlite", "database"),
    "pymysql": ("PyMySQL", "database"), "chromadb": ("ChromaDB", "database"), "celery": ("Celery", "messaging"), "rq": ("RQ", "messaging"), "kafka-python": ("kafka-python", "messaging"),
    "confluent-kafka": ("confluent-kafka", "messaging"), "aiokafka": ("aiokafka", "messaging"), "pika": ("pika", "messaging"), "apscheduler": ("APScheduler", "messaging"),
    "langchain": ("LangChain", "ai_framework"), "langgraph": ("LangGraph", "ai_framework"), "torch": ("PyTorch", "ai_framework"), "tensorflow": ("TensorFlow", "ai_framework"),
    "sentence-transformers": ("sentence-transformers", "ai_framework"), "openai": ("OpenAI SDK", "sdk"), "anthropic": ("Anthropic SDK", "sdk"), "google-generativeai": ("Google Generative AI SDK", "sdk"),
    "pytest": ("pytest", "testing"), "uvicorn": ("Uvicorn", "server"), "gunicorn": ("Gunicorn", "server"), "pydantic": ("Pydantic", "library"),
    # js
    "express": ("Express", "web_framework"), "koa": ("Koa", "web_framework"), "@koa/router": ("Koa", "web_framework"), "fastify": ("Fastify", "web_framework"), "@nestjs/core": ("NestJS", "web_framework"), "@nestjs/common": ("NestJS", "web_framework"),
    "next": ("Next.js", "web_framework"), "react": ("React", "ui_framework"), "vue": ("Vue", "ui_framework"), "@angular/core": ("Angular", "ui_framework"), "svelte": ("Svelte", "ui_framework"),
    "axios": ("axios", "http_client"), "got": ("got", "http_client"), "@prisma/client": ("Prisma", "database"), "typeorm": ("TypeORM", "database"), "sequelize": ("Sequelize", "database"),
    "mongoose": ("Mongoose", "database"), "mongodb": ("mongodb", "database"), "pg": ("node-postgres", "database"), "mysql2": ("mysql2", "database"), "mysql": ("mysql", "database"), "ioredis": ("ioredis", "database"),
    "better-sqlite3": ("better-sqlite3", "database"), "sqlite3": ("node-sqlite3", "database"), "bullmq": ("BullMQ", "messaging"), "bull": ("Bull", "messaging"), "kafkajs": ("KafkaJS", "messaging"),
    "amqplib": ("amqplib", "messaging"), "node-cron": ("node-cron", "messaging"), "vite": ("Vite", "build_tool"), "typescript": ("TypeScript", "language"), "jest": ("Jest", "testing"), "vitest": ("Vitest", "testing"), "tailwindcss": ("Tailwind CSS", "ui_framework"),
    # go / rust (module path / crate)
    "github.com/gin-gonic/gin": ("Gin", "web_framework"), "github.com/labstack/echo/v4": ("Echo", "web_framework"), "github.com/go-chi/chi/v5": ("chi", "web_framework"), "github.com/gorilla/mux": ("gorilla/mux", "web_framework"),
    "gorm.io/gorm": ("GORM", "database"), "github.com/jmoiron/sqlx": ("sqlx", "database"), "github.com/jackc/pgx/v5": ("pgx", "database"), "github.com/lib/pq": ("pq", "database"), "github.com/segmentio/kafka-go": ("kafka-go", "messaging"),
    "github.com/rabbitmq/amqp091-go": ("amqp091-go", "messaging"), "sqlx": ("sqlx", "database"), "diesel": ("Diesel", "database"), "reqwest": ("reqwest", "http_client"), "axum": ("Axum", "web_framework"), "actix-web": ("Actix Web", "web_framework"), "tokio": ("Tokio", "library"),
    # java (artifactId)
    "spring-boot-starter-web": ("Spring MVC", "web_framework"), "spring-boot-starter-webflux": ("Spring WebFlux", "web_framework"), "spring-boot-starter-data-jpa": ("Spring Data JPA", "database"),
    "spring-boot-starter-jdbc": ("Spring JDBC", "database"), "spring-boot-starter-data-mongodb": ("Spring Data MongoDB", "database"), "postgresql": ("PostgreSQL JDBC driver", "database"), "spring-kafka": ("Spring Kafka", "messaging"), "spring-boot-starter-amqp": ("Spring AMQP", "messaging"),
}
#: import root when it differs from the package name
IMPORT_NAME = {"psycopg2-binary": "psycopg2", "djangorestframework": "rest_framework", "kafka-python": "kafka", "confluent-kafka": "confluent_kafka", "python-dotenv": "dotenv", "pyyaml": "yaml", "pygithub": "github", "beautifulsoup4": "bs4",
               "scikit-learn": "sklearn", "pillow": "PIL", "google-generativeai": "google.generativeai", "rank-bm25": "rank_bm25", "opencv-python": "cv2", "python-multipart": "multipart", "pyjwt": "jwt"}


def norm_py(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class ManifestExtractor(Extractor):
    name = "manifests"
    version = "1.0"
    coverage = [
        cover("Python", "requirements*.txt / pyproject.toml / setup.cfg / setup.py", ["PEP 508 names, extras, versions, markers", "PEP 621, optional-dependencies, PEP 735 groups, Poetry", "install_requires literals", "requires-python"], ["-r includes are not followed (each file is read on its own)", "dynamic setup.py code", "Pipfile"]),
        cover("JavaScript/TypeScript", "package.json", ["dependencies, devDependencies, peerDependencies, optionalDependencies", "engines", "scripts"], ["lockfiles", "workspaces resolution"]),
        cover("Java", "pom.xml / build.gradle(.kts)", ["direct <dependencies> with ${property} versions", "implementation/api/testImplementation strings"], ["parent POM / BOM versions", "version catalogs"]),
        cover("Go", "go.mod", ["require with // indirect", "go version"], ["replace directives"]),
        cover("Rust", "Cargo.toml", ["dependencies, dev-, build-dependencies", "rust-version"], ["workspace inheritance"]),
    ]

    def extract(self) -> None:
        handlers = {"package.json": self._package_json, "pyproject.toml": self._pyproject, "setup.cfg": self._setup_cfg, "cargo.toml": self._cargo, "go.mod": self._go_mod, "pom.xml": self._pom,
                    "build.gradle": self._gradle, "build.gradle.kts": self._gradle, "setup.py": self._setup_py}
        for path in self.ctx.inventory:
            n = PurePosixPath(path).name.lower()
            fn = handlers.get(n) or (self._requirements if re.fullmatch(r"(requirements[\w.\-]*|[\w.\-]*requirements)\.txt", n) or (n.endswith(".txt") and PurePosixPath(path).parent.name == "requirements") else None)
            if fn is None:
                continue
            text = self.ctx.text(path)
            if text is None:
                continue
            self.files_inspected.add(path)
            self._count = 0
            try:
                fn(path, text)
            except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError, configparser.Error) as exc:
                self.ctx.warn("malformed_manifest", path, type(exc).__name__)

    # ------------------------------------------------------------------ helpers
    def _line(self, path: str, needle: str, after: int = 0) -> int:
        """First line mentioning ``needle`` as a whole token (structured parsers drop positions)."""
        rx = re.compile(r"(?<![\w@/.-])" + re.escape(needle) + r"(?![\w/-])")
        for i, line in enumerate(self.ctx._lines.get(path, [])[after:], after + 1):
            if rx.search(line):
                return i
        return 1

    def _dep(self, path: str, name: str, version: Optional[str], scope: str, ecosystem: str, line: Optional[int] = None, rule: str = "manifest_parsed", **extra) -> None:
        self._count += 1
        if self._count > MAX_DEPS_PER_FILE:
            self.ctx.warn("too_many_dependencies", path, f"only the first {MAX_DEPS_PER_FILE} were read")
            return
        key = norm_py(name) if ecosystem == "pypi" else name
        tech, kind = KNOWN.get(key) or KNOWN.get(name.split(":")[-1]) or (None, None)
        line = line or self._line(path, name.split(":")[-1])
        version = redact_text(version.strip()) if version and version.strip() else None
        self.add(self.ctx.finding("dependency", "package", name, tech, path, line, line, "declared", rule, provenance="manifest", ecosystem=ecosystem, version=version, scope=scope, kind=kind, usage=None, **extra))

    def _runtime(self, path: str, name: str, version: str, line: Optional[int] = None) -> None:
        line = line or self._line(path, version)
        self.add(self.ctx.finding("dependency", "runtime", name, name, path, line, line, "declared", "manifest_parsed", provenance="manifest", version=version))

    def _script(self, path: str, name: str, command: str, kind: str) -> None:
        line = self._line(path, name)
        self.add(self.ctx.finding("dependency", "script", name, None, path, line, line, "declared", "manifest_parsed", provenance="manifest", command=redact_text(command), kind=kind))

    # ------------------------------------------------------------------ Python
    def _pep508(self, path: str, spec: str, scope: str, line: Optional[int] = None, rule: str = "manifest_parsed", **extra) -> None:
        m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(?:@\s*\S+|\(?([^;)]*)\)?)?\s*(?:;\s*(.*))?$", spec)
        if m:
            self._dep(path, m.group(1), m.group(3), scope, "pypi", line, rule, marker=(m.group(4) or "").strip() or None, **extra)

    def _requirements(self, path: str, text: str) -> None:
        low = path.lower()
        scope = "dev" if re.search(r"(dev|test|lint|docs|ci)", low.rsplit("/", 1)[-1].replace("requirements", "")) else "runtime"
        for no, raw in enumerate(text.splitlines(), 1):
            line = re.sub(r"(^|\s)#.*$", "", raw).strip()
            if not line or line.startswith("-"):
                continue                                          # -r, -e, --index-url (may carry credentials)
            if "://" in line and "@" not in line.split("://")[0]:
                self.ctx.warn("unsupported_requirement", path, f"line {no}: direct URL requirement without a name")
                continue
            self._pep508(path, re.split(r"\s--hash", line)[0], scope, no)

    def _pyproject(self, path: str, text: str) -> None:
        d = tomllib.loads(text)
        proj = d.get("project", {})
        for s in proj.get("dependencies", []):
            self._pep508(path, s, "runtime")
        for group, specs in {**proj.get("optional-dependencies", {}), **d.get("dependency-groups", {})}.items():
            dev = group in d.get("dependency-groups", {}) or re.search(r"dev|test|lint|doc", group)
            for s in (x for x in specs if isinstance(x, str)):
                self._pep508(path, s, "dev" if dev else "optional", group=group)
        if proj.get("requires-python"):
            self._runtime(path, "python", proj["requires-python"])
        poetry = d.get("tool", {}).get("poetry", {})
        groups = {"runtime": poetry.get("dependencies", {}), "dev": {**poetry.get("dev-dependencies", {}), **{k: v for g in poetry.get("group", {}).values() for k, v in g.get("dependencies", {}).items()}}}
        for scope, deps in groups.items():
            for name, v in deps.items():
                ver = v if isinstance(v, str) else v.get("version") if isinstance(v, dict) else None
                if name == "python":
                    self._runtime(path, "python", ver or "*")
                else:
                    self._dep(path, name, ver, scope, "pypi")
        for name, target in {**proj.get("scripts", {}), **poetry.get("scripts", {})}.items():
            if isinstance(target, str):
                self._script(path, name, target, "console_script")

    def _setup_cfg(self, path: str, text: str) -> None:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read_string(text)
        for s in cp.get("options", "install_requires", fallback="").splitlines():
            if s.strip():
                self._pep508(path, s, "runtime")
        for group, specs in (cp.items("options.extras_require") if cp.has_section("options.extras_require") else []):
            for s in specs.splitlines():
                if s.strip():
                    self._pep508(path, s, "dev" if re.search(r"dev|test|doc", group) else "optional", group=group)
        if cp.get("options", "python_requires", fallback=""):
            self._runtime(path, "python", cp.get("options", "python_requires"))

    def _setup_py(self, path: str, text: str) -> None:
        """Literal ``install_requires`` only, read from the syntax tree.  setup.py is never executed."""
        f = self.ctx.facts.get(path)
        for c in (x for x in (f.calls if f else []) if x.name == "setup"):
            req = c.kwargs.get("install_requires")
            if req is not None and req.kind == "name":
                req, _ = self.ctx._constant(req, path)
            if req is None:
                continue
            if req.kind != "list":
                self.ctx.warn("dynamic_manifest", path, "install_requires is computed at run time")
                continue
            for x in (x for x in req.args if x.kind == "str"):
                self._pep508(path, x.value, "runtime", x.line, "manifest_text")

    # ------------------------------------------------------------------ JS
    def _package_json(self, path: str, text: str) -> None:
        d = json.loads(text)
        for key, scope in (("dependencies", "runtime"), ("devDependencies", "dev"), ("peerDependencies", "peer"), ("optionalDependencies", "optional")):
            start = self._line(path, f'"{key}"'.strip('"')) - 1 if d.get(key) else 0
            for name, v in (d.get(key) or {}).items():
                self._dep(path, name, v if isinstance(v, str) else None, scope, "npm", self._line(path, name, start))
        for name, v in (d.get("engines") or {}).items():
            self._runtime(path, name, str(v), self._line(path, name, self._line(path, "engines") - 1))
        for name, cmd in (d.get("scripts") or {}).items():
            if isinstance(cmd, str):
                self._script(path, name, cmd, "npm_script")

    # ------------------------------------------------------------------ Java
    def _pom(self, path: str, text: str) -> None:
        if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
            self.ctx.warn("malformed_manifest", path, "DOCTYPE/ENTITY declarations are not accepted")
            return
        root = ET.fromstring(text)
        ns = re.match(r"\{.*\}", root.tag)
        q = ns.group(0) if ns else ""
        props = {c.tag.replace(q, ""): (c.text or "") for c in root.findall(f"{q}properties/*")}
        for dep in root.findall(f"{q}dependencies/{q}dependency"):
            g, a, v, s = ((dep.findtext(f"{q}{t}") or "").strip() for t in ("groupId", "artifactId", "version", "scope"))
            if a:
                m = re.fullmatch(r"\$\{(.+)\}", v)
                self._dep(path, f"{g}:{a}", props.get(m.group(1)) if m else v, {"test": "dev", "provided": "build"}.get(s, "runtime"), "maven")
        jv = props.get("java.version") or props.get("maven.compiler.source")
        if jv:
            self._runtime(path, "java", jv)

    def _gradle(self, path: str, text: str) -> None:
        scopes = {"implementation": "runtime", "api": "runtime", "compile": "runtime", "runtimeOnly": "runtime", "testImplementation": "dev", "testRuntimeOnly": "dev", "compileOnly": "build", "annotationProcessor": "build", "kapt": "build"}
        for no, line in enumerate(text.splitlines(), 1):
            m = re.match(r"""^\s*(\w+)\s*\(?\s*(?:platform\()?["']([\w.\-]+):([\w.\-]+)(?::([^"'@]+))?["']""", line)
            if m and m.group(1) in scopes:
                self._dep(path, f"{m.group(2)}:{m.group(3)}", m.group(4), scopes[m.group(1)], "maven", no, "manifest_text")

    # ------------------------------------------------------------------ Go / Rust
    def _go_mod(self, path: str, text: str) -> None:
        block = False
        for no, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            if line.startswith("go "):
                self._runtime(path, "go", line[3:].strip(), no)
            if line.startswith("require ("):
                block = True
                continue
            if block and line.startswith(")"):
                block = False
            m = re.match(r"^(?:require\s+)?([\w.\-]+\.[\w.\-]+/\S+)\s+(v\S+)(\s*//\s*indirect)?", line) if block or line.startswith("require ") else None
            if m:
                self._dep(path, m.group(1), m.group(2), "indirect" if m.group(3) else "runtime", "go", no)

    def _cargo(self, path: str, text: str) -> None:
        d = tomllib.loads(text)
        for key, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev"), ("build-dependencies", "build")):
            for name, v in d.get(key, {}).items():
                self._dep(path, name, v if isinstance(v, str) else v.get("version") if isinstance(v, dict) else None, scope, "cargo")
        rv = d.get("package", {}).get("rust-version")
        if isinstance(rv, str):
            self._runtime(path, "rust", rv)
