"""
story/tech.py — technology names, for two narrow jobs (Phase 5).

1. Find which technologies a README *names* (documented), and which the blueprint *observes* (a client, a dependency, a
   framework, configuration).  A technology that is named but not observed becomes a discrepancy fact.
2. Ground claims: a claim that names a technology must cite a fact that names it (story/validate.py).

The list is short and hand-written on purpose.  A name missing here is simply not checked; nothing is guessed from it.
Names that are also ordinary English words (Express, Spring, Go, Rust...) are matched case-sensitively.
"""

from __future__ import annotations

import re
from typing import Iterable

# canonical name -> (pattern, case_sensitive, category)
_TECH: dict[str, tuple[str, bool, str]] = {
    # data stores
    "PostgreSQL": (r"\bpostgres(?:ql)?\b|\bpsycopg2?\b|\basyncpg\b|\bpg8000\b", False, "data store"),
    "MySQL": (r"\bmysql\b|\bmariadb\b|\bpymysql\b", False, "data store"),
    "SQLite": (r"\bsqlite3?\b|\baiosqlite\b", False, "data store"),
    "Redis": (r"\bredis\b|\baioredis\b", False, "data store"),
    "MongoDB": (r"\bmongo(?:db)?\b|\bpymongo\b|\bmongoose\b|\bmotor\b", False, "data store"),
    "Elasticsearch": (r"\belastic ?search\b|\bopensearch\b", False, "data store"),
    "Cassandra": (r"\bcassandra\b|\bscylla(?:db)?\b", False, "data store"),
    "DynamoDB": (r"\bdynamo(?:db)?\b", False, "data store"),
    "ChromaDB": (r"\bchroma(?:db)?\b", False, "data store"),
    "Pinecone": (r"\bpinecone\b", False, "data store"),
    "Qdrant": (r"\bqdrant\b", False, "data store"),
    "Weaviate": (r"\bweaviate\b", False, "data store"),
    "Neo4j": (r"\bneo4j\b", False, "data store"),
    "Memcached": (r"\bmemcached?\b", False, "data store"),
    "Amazon S3": (r"\bS3\b|\bboto3\b", True, "data store"),
    # messaging
    "Kafka": (r"\bkafka(?:js)?\b|\bconfluent_kafka\b", False, "broker"),
    "RabbitMQ": (r"\brabbitmq\b|\bamqp\b|\bpika\b|\bamqplib\b", False, "broker"),
    "Celery": (r"\bcelery\b", False, "broker"),
    "NATS": (r"\bNATS\b|\bnats-py\b", True, "broker"),
    "Amazon SQS": (r"\bSQS\b", True, "broker"),
    # infrastructure
    "Docker": (r"\bdocker(?:file|-compose| compose)?\b", False, "infrastructure"),
    "Kubernetes": (r"\bkubernetes\b|\bk8s\b|\bhelm\b", False, "infrastructure"),
    "Terraform": (r"\bterraform\b", False, "infrastructure"),
    "GitHub Actions": (r"\bgithub actions\b|\.github/workflows", False, "infrastructure"),
    # frameworks and protocols
    "FastAPI": (r"\bfastapi\b", False, "framework"),
    "Flask": (r"\bflask\b", False, "framework"),
    "Django": (r"\bdjango\b", False, "framework"),
    "Express": (r"\bExpress(?:\.js)?\b|\bexpressjs\b", True, "framework"),
    "NestJS": (r"\bnest(?:js|\.js)\b", False, "framework"),
    "Spring": (r"\bSpring(?: Boot)?\b", True, "framework"),
    "React": (r"\breact\b", False, "framework"),
    "Vue": (r"\bvue(?:\.js)?\b", False, "framework"),
    "Angular": (r"\bangular\b", False, "framework"),
    "Next.js": (r"\bnext\.js\b|\bnextjs\b", False, "framework"),
    "Vite": (r"\bvite\b", False, "framework"),
    "GraphQL": (r"\bgraphql\b", False, "protocol"),
    "gRPC": (r"\bgrpc\b", False, "protocol"),
    "WebSocket": (r"\bwebsockets?\b|\bsocket\.io\b", False, "protocol"),
    "LangChain": (r"\blangchain\b", False, "framework"),
    "LangGraph": (r"\blanggraph\b", False, "framework"),
    # model providers
    "OpenAI": (r"\bopenai\b|\bgpt-[345]", False, "model provider"),
    "Gemini": (r"\bgemini\b|google[.-]generativeai|google[.-]genai", False, "model provider"),
    "Anthropic": (r"\banthropic\b|\bclaude\b", False, "model provider"),
    "Groq": (r"\bgroq\b", False, "model provider"),
    "Ollama": (r"\bollama\b", False, "model provider"),
    "Hugging Face": (r"\bhugging ?face\b|\btransformers\b|\bsentence[-_]transformers\b", False, "model provider"),
    # languages
    "Python": (r"\bpython\b", False, "language"),
    "TypeScript": (r"\btypescript\b", False, "language"),
    "JavaScript": (r"\bjavascript\b|\bnode\.?js\b", False, "language"),
    "Go": (r"\bGo\b|\bGolang\b", True, "language"),
    "Rust": (r"\bRust\b", True, "language"),
    "Java": (r"\bJava\b", True, "language"),
    "Kotlin": (r"\bkotlin\b", False, "language"),
    "Ruby": (r"\bRuby\b", True, "language"),
    "PHP": (r"\bPHP\b", True, "language"),
    "C#": (r"\bC#|\.NET\b", True, "language"),
}
_COMPILED = {name: re.compile(p, 0 if cs else re.I) for name, (p, cs, _) in _TECH.items()}

#: categories whose absence from the code is worth reporting when a README names them
DISCREPANCY_CATEGORIES = {"data store", "broker", "infrastructure", "framework", "protocol", "model provider"}


def category(name: str) -> str:
    return _TECH[name][2]


def mentions(text: str) -> set[str]:
    """Canonical technology names found in a text."""
    return {name for name, rx in _COMPILED.items() if rx.search(text or "")}


def mentions_all(texts: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for t in texts:
        out |= mentions(t)
    return out


LEVELS = ["unknown", "declared", "imported", "initialized", "configured", "operation"]


def observed(bp) -> dict[str, dict]:
    """Technologies the blueprint shows: ``name -> {"evidence": [...], "level": ..., "seen_as": [...]}``.

    ``level`` is the strongest use seen: ``declared`` (only listed in a manifest), ``imported``, ``initialized``,
    ``configured`` (infrastructure files) or ``operation`` (the code calls it).  Sources: data store clients and engines,
    brokers, dependencies, frameworks, runtimes, infrastructure, external services, and languages of ingested source files.
    """
    seen: dict[str, dict] = {}

    def add(texts: Iterable[str], ids: Iterable[str], level: str, label: str) -> None:
        ids = list(ids)
        for name in mentions_all(texts):
            s = seen.setdefault(name, {"evidence": [], "level": "unknown", "seen_as": []})
            s["evidence"] += [i for i in ids if i not in s["evidence"]]
            if LEVELS.index(level if level in LEVELS else "unknown") > LEVELS.index(s["level"]):
                s["level"] = level
            if label not in s["seen_as"]:
                s["seen_as"].append(label)

    for d in bp.data_stores:
        add([d.client, *d.databases], [*d.usage.operation, *d.usage.initialized, *d.usage.definition, *d.usage.declared], d.usage_level, f"data store client {d.client}")
    for b in bp.brokers:
        add([b.client, *b.systems], [*b.usage.operation, *b.usage.initialized, *b.usage.definition, *b.usage.declared], b.usage_level, f"broker client {b.client}")
    for dep in bp.inventory.dependencies:
        add([dep.name, dep.technology or ""], dep.evidence_ids, dep.usage_level, f"dependency {dep.name} ({dep.usage_level})")
    for fw in bp.inventory.frameworks:
        add([fw.name], fw.evidence_ids, fw.usage_level, f"framework {fw.name} ({fw.usage_level})")
    for rt in bp.inventory.runtimes:
        add([str(rt.get("name", ""))], rt.get("evidence_ids") or [], "configured", f"runtime {rt.get('name')}")
    for i in bp.infrastructure:
        add([i.kind.replace("_", " "), i.technology or "", i.file], i.evidence_ids, "configured", f"{i.kind} {i.name}")
    for s in bp.external_services:
        add([s.name, s.host or "", s.known_service or ""], s.evidence_ids, "operation", f"HTTP calls to {s.host or s.name}")
    for lang in sorted({f.language for f in bp.inventory.files if f.kind == "source"}):
        add([lang], [], "operation", f"{lang} source files")
    return seen


def vocabulary_hits(text: str) -> set[str]:
    """Technology names a claim uses; a claim must cite a fact that allows each of them."""
    return mentions(text)


def names_in(text: str, names: Iterable[str]) -> set[str]:
    """Which of these entity names appear in a text as whole words (case-insensitive)."""
    found = set()
    for n in names:
        if len(n) >= 4 and re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w-])", text, re.I):
            found.add(n)
    return found
