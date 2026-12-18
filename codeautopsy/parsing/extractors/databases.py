"""
parsing/extractors/databases.py — database clients, models and the operations actually written in code.

Finding subtypes (category ``database``), kept apart on purpose:

    ``connection``    an engine/client/pool/session factory is created        (observation: initialized)
    ``model``         an ORM entity / document class, with its table if literal (definition)
    ``repository``    a Spring Data interface / TypeORM repository              (definition)
    ``operation``     read | write | update | delete | execute                  (operation)
    ``transaction``   begin / commit / rollback / @Transactional                (operation)

Importing ``sqlalchemy`` produces NONE of these; declared packages are reported by manifests.py in the
``dependency`` category, with a usage ladder that links back to what is found here.

``technology`` is the library (SQLAlchemy, Prisma ...); ``attributes.database`` is the server engine
(PostgreSQL ...) and is null unless the driver, the DSN scheme or a literal says so — SQLAlchemy alone does
not tell you which database is used.

Raw SQL is classified by its leading verb; the statement is never stored, only verb and table names.
Connection strings are reduced to their scheme (redaction.dsn_info).
"""

from __future__ import annotations

import re
from typing import Optional

from parsing.extractors.base import Extractor, cover
from parsing.extractors.context import Origin, Text
from parsing.extractors.facts import ClassFact, Expr, FileFacts
from parsing.extractors.models import Finding
from parsing.extractors.redaction import dsn_info

SCHEME_DB = {"postgres": "PostgreSQL", "postgresql": "PostgreSQL", "mysql": "MySQL", "mariadb": "MariaDB", "sqlite": "SQLite", "mongodb": "MongoDB",
             "redis": "Redis", "rediss": "Redis", "mssql": "SQL Server", "oracle": "Oracle", "cockroachdb": "CockroachDB", "pgx": "PostgreSQL",
             "sqlite3": "SQLite", "better-sqlite3": "SQLite", "clickhouse": "ClickHouse"}

# origin prefix of a client constructor -> (technology, server database or None)
_CONNECT: dict[str, tuple[str, Optional[str]]] = {
    "sqlalchemy.create_engine": ("SQLAlchemy", None), "sqlalchemy.ext.asyncio.create_async_engine": ("SQLAlchemy", None),
    "sqlalchemy.engine.create_engine": ("SQLAlchemy", None), "sqlmodel.create_engine": ("SQLModel", None), "flask_sqlalchemy.SQLAlchemy": ("SQLAlchemy", None),
    "sqlite3.connect": ("sqlite3", "SQLite"), "aiosqlite.connect": ("aiosqlite", "SQLite"),
    "psycopg2.connect": ("psycopg2", "PostgreSQL"), "psycopg.connect": ("psycopg", "PostgreSQL"), "psycopg.AsyncConnection.connect": ("psycopg", "PostgreSQL"),
    "psycopg_pool.ConnectionPool": ("psycopg", "PostgreSQL"), "psycopg_pool.AsyncConnectionPool": ("psycopg", "PostgreSQL"),
    "asyncpg.connect": ("asyncpg", "PostgreSQL"), "asyncpg.create_pool": ("asyncpg", "PostgreSQL"),
    "pymysql.connect": ("PyMySQL", "MySQL"), "MySQLdb.connect": ("mysqlclient", "MySQL"), "mysql.connector.connect": ("mysql-connector", "MySQL"),
    "pymongo.MongoClient": ("PyMongo", "MongoDB"), "motor.motor_asyncio.AsyncIOMotorClient": ("Motor", "MongoDB"),
    "redis.Redis": ("redis-py", "Redis"), "redis.StrictRedis": ("redis-py", "Redis"), "redis.from_url": ("redis-py", "Redis"), "redis.asyncio.Redis": ("redis-py", "Redis"),
    "redis.asyncio.from_url": ("redis-py", "Redis"), "redis.Redis.from_url": ("redis-py", "Redis"),
    "chromadb.Client": ("ChromaDB", "ChromaDB"), "chromadb.PersistentClient": ("ChromaDB", "ChromaDB"), "chromadb.HttpClient": ("ChromaDB", "ChromaDB"),
    # JS / TS
    "@prisma/client.PrismaClient": ("Prisma", None), "typeorm.DataSource": ("TypeORM", None), "typeorm.createConnection": ("TypeORM", None),
    "sequelize.Sequelize": ("Sequelize", None), "pg.Pool": ("node-postgres", "PostgreSQL"), "pg.Client": ("node-postgres", "PostgreSQL"),
    "mysql.createConnection": ("mysql", "MySQL"), "mysql.createPool": ("mysql", "MySQL"), "mysql2.createConnection": ("mysql2", "MySQL"),
    "mysql2.createPool": ("mysql2", "MySQL"), "mysql2/promise.createConnection": ("mysql2", "MySQL"), "mysql2/promise.createPool": ("mysql2", "MySQL"),
    "mongoose.connect": ("Mongoose", "MongoDB"), "mongoose.createConnection": ("Mongoose", "MongoDB"), "mongodb.MongoClient": ("mongodb", "MongoDB"),
    "sqlite3.Database": ("node-sqlite3", "SQLite"), "better-sqlite3": ("better-sqlite3", "SQLite"), "ioredis": ("ioredis", "Redis"), "ioredis.Redis": ("ioredis", "Redis"),
    "redis.createClient": ("node-redis", "Redis"), "knex": ("Knex", None),
    # Java
    "java.sql.DriverManager.getConnection": ("JDBC", None), "com.zaxxer.hikari.HikariDataSource": ("HikariCP", None),
    "com.mongodb.client.MongoClients.create": ("MongoDB Java Driver", "MongoDB"),
    # Go
    "database/sql.Open": ("database/sql", None), "github.com/jmoiron/sqlx.Open": ("sqlx", None), "github.com/jmoiron/sqlx.Connect": ("sqlx", None),
    "gorm.io/gorm.Open": ("GORM", None), "github.com/jackc/pgx/v5.Connect": ("pgx", "PostgreSQL"), "github.com/jackc/pgx/v4.Connect": ("pgx", "PostgreSQL"),
    "github.com/jackc/pgx/v5/pgxpool.New": ("pgx", "PostgreSQL"), "github.com/jackc/pgx/v4/pgxpool.Connect": ("pgx", "PostgreSQL"),
    "go.mongodb.org/mongo-driver/mongo.Connect": ("mongo-go-driver", "MongoDB"), "github.com/redis/go-redis/v9.NewClient": ("go-redis", "Redis"),
    # Rust
    "sqlx.PgPool.connect": ("sqlx", "PostgreSQL"), "sqlx.MySqlPool.connect": ("sqlx", "MySQL"), "sqlx.SqlitePool.connect": ("sqlx", "SQLite"),
    "sqlx.postgres.PgPoolOptions.new.connect": ("sqlx", "PostgreSQL"), "diesel.PgConnection.establish": ("Diesel", "PostgreSQL"),
    "diesel.pg.PgConnection.establish": ("Diesel", "PostgreSQL"), "diesel.SqliteConnection.establish": ("Diesel", "SQLite"),
}
# types that identify a client when only a declared type is available (dependency injection)
_TYPES: dict[str, tuple[str, Optional[str]]] = {
    "sqlalchemy.orm.Session": ("SQLAlchemy", None), "sqlalchemy.ext.asyncio.AsyncSession": ("SQLAlchemy", None), "sqlmodel.Session": ("SQLModel", None),
    "sqlalchemy.engine.Connection": ("SQLAlchemy", None), "sqlite3.Connection": ("sqlite3", "SQLite"), "sqlite3.Cursor": ("sqlite3", "SQLite"),
    "aiosqlite.Connection": ("aiosqlite", "SQLite"), "asyncpg.Connection": ("asyncpg", "PostgreSQL"), "asyncpg.Pool": ("asyncpg", "PostgreSQL"),
    "psycopg.Connection": ("psycopg", "PostgreSQL"), "typeorm.Repository": ("TypeORM", None), "typeorm.EntityManager": ("TypeORM", None),
    "pg.PoolClient": ("node-postgres", "PostgreSQL"), "java.sql.Connection": ("JDBC", None), "java.sql.Statement": ("JDBC", None),
    "java.sql.PreparedStatement": ("JDBC", None), "javax.sql.DataSource": ("JDBC", None),
    "org.springframework.jdbc.core.JdbcTemplate": ("Spring JDBC", None), "org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate": ("Spring JDBC", None),
    "jakarta.persistence.EntityManager": ("JPA", None), "javax.persistence.EntityManager": ("JPA", None), "org.hibernate.Session": ("Hibernate", None),
    "org.springframework.data.mongodb.core.MongoTemplate": ("Spring Data MongoDB", "MongoDB"),
    "org.springframework.data.redis.core.StringRedisTemplate": ("Spring Data Redis", "Redis"), "org.springframework.data.redis.core.RedisTemplate": ("Spring Data Redis", "Redis"),
    "database/sql.DB": ("database/sql", None), "database/sql.Tx": ("database/sql", None), "github.com/jmoiron/sqlx.DB": ("sqlx", None),
    "gorm.io/gorm.DB": ("GORM", None), "github.com/jackc/pgx/v5.Conn": ("pgx", "PostgreSQL"), "github.com/jackc/pgx/v5/pgxpool.Pool": ("pgx", "PostgreSQL"),
    "go.mongodb.org/mongo-driver/mongo.Collection": ("mongo-go-driver", "MongoDB"), "go.mongodb.org/mongo-driver/mongo.Database": ("mongo-go-driver", "MongoDB"),
    "@prisma/client.PrismaClient": ("Prisma", None),
}
_SESSIONS = ("sqlalchemy.orm.sessionmaker", "sqlalchemy.ext.asyncio.async_sessionmaker", "sqlalchemy.orm.Session", "sqlalchemy.ext.asyncio.AsyncSession", "sqlmodel.Session",
             "sqlalchemy.orm.scoped_session")

_SA = {"query": "read", "scalars": "execute", "scalar": "execute", "get": "read", "add": "write", "add_all": "write", "merge": "write", "delete": "delete", "execute": "execute",
       "bulk_save_objects": "write", "bulk_insert_mappings": "write", "bulk_update_mappings": "update", "exec": "execute"}
_SQL_CALLS = {"execute", "executemany", "executescript", "fetch", "fetchrow", "fetchval", "query", "queryRow", "Query", "QueryRow", "Exec", "QueryContext", "QueryRowContext",
              "ExecContext", "Get", "Select", "NamedExec", "MustExec", "Queryx", "prepareStatement", "executeQuery", "executeUpdate", "prepare", "run", "all", "each", "exec",
              "raw", "queryForObject", "queryForList", "update", "batchUpdate", "Raw", "Prepare", "createNativeQuery", "createQuery", "$queryRaw", "$executeRaw",
              "$queryRawUnsafe", "$executeRawUnsafe", "query_row", "copy_records_to_table"}
_MONGO = {"find": "read", "find_one": "read", "findOne": "read", "aggregate": "read", "count_documents": "read", "countDocuments": "read", "distinct": "read",
          "insert_one": "write", "insert_many": "write", "insertOne": "write", "insertMany": "write", "update_one": "update", "update_many": "update", "updateOne": "update",
          "updateMany": "update", "replace_one": "update", "replaceOne": "update", "find_one_and_update": "update", "findOneAndUpdate": "update", "delete_one": "delete",
          "delete_many": "delete", "deleteOne": "delete", "deleteMany": "delete", "bulk_write": "write", "bulkWrite": "write",
          "Find": "read", "FindOne": "read", "Aggregate": "read", "InsertOne": "write", "InsertMany": "write", "UpdateOne": "update", "UpdateMany": "update",
          "DeleteOne": "delete", "DeleteMany": "delete", "CountDocuments": "read"}
_MONGOOSE = {**_MONGO, "findById": "read", "exists": "read", "create": "write", "findByIdAndUpdate": "update", "findByIdAndDelete": "delete", "findOneAndDelete": "delete"}
_REDIS = {"get": "read", "mget": "read", "hget": "read", "hgetall": "read", "lrange": "read", "smembers": "read", "exists": "read", "set": "write", "setex": "write", "hset": "write",
          "lpush": "write", "rpush": "write", "sadd": "write", "incr": "update", "expire": "update", "delete": "delete", "del": "delete", "Get": "read", "Set": "write", "Del": "delete"}
_PRISMA = {"findUnique": "read", "findFirst": "read", "findMany": "read", "findUniqueOrThrow": "read", "findFirstOrThrow": "read", "count": "read", "aggregate": "read", "groupBy": "read",
           "create": "write", "createMany": "write", "update": "update", "updateMany": "update", "upsert": "write", "delete": "delete", "deleteMany": "delete"}
_TYPEORM = {"find": "read", "findOne": "read", "findOneBy": "read", "findBy": "read", "findAndCount": "read", "count": "read", "save": "write", "insert": "write", "update": "update",
            "delete": "delete", "remove": "delete", "softDelete": "delete", "query": "execute", "createQueryBuilder": "execute"}
_SEQUELIZE = {"findAll": "read", "findOne": "read", "findByPk": "read", "findAndCountAll": "read", "count": "read", "create": "write", "bulkCreate": "write", "update": "update",
              "upsert": "write", "destroy": "delete", "findOrCreate": "write"}
_DJANGO = {"all": "read", "get": "read", "filter": "read", "exclude": "read", "first": "read", "count": "read", "values": "read", "create": "write", "bulk_create": "write",
           "get_or_create": "write", "update_or_create": "write", "raw": "execute"}
_GORM = {"Find": "read", "First": "read", "Take": "read", "Last": "read", "Scan": "read", "Count": "read", "Pluck": "read", "Create": "write", "Save": "write", "Update": "update",
         "Updates": "update", "Delete": "delete"}
_JPA = {"find": "read", "getReference": "read", "persist": "write", "merge": "write", "remove": "delete", "save": "write", "findAll": "read", "insert": "write", "findOne": "read",
        "findById": "read"}
_CHROMA = {"query": "read", "get": "read", "add": "write", "upsert": "write", "update": "update", "delete": "delete", "count": "read"}
_TX = {"commit", "rollback", "begin", "begin_nested", "Begin", "BeginTx", "Commit", "Rollback", "transaction", "$transaction", "BEGIN", "Beginx", "start_transaction", "Transaction",
       "setAutoCommit"}

_ENTITY = ("jakarta.persistence.Entity", "javax.persistence.Entity", "typeorm.Entity", "org.springframework.data.mongodb.core.mapping.Document")
_SPRING_REPO = re.compile(r"^(Jpa|Crud|PagingAndSorting|Mongo|ReactiveCrud|ReactiveMongo|ListCrud)Repository<\s*([\w.]+)")
_SQL = re.compile(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*(\w+)", re.S)
_TABLE = re.compile(r"\b(?:from|join|into|update|table(?:\s+if\s+(?:not\s+)?exists)?)\s+[\"'`\[]?([A-Za-z_][\w.]*)", re.I)
_VERB = {"select": "read", "with": "read", "insert": "write", "replace": "write", "copy": "write", "update": "update", "delete": "delete", "truncate": "delete",
         "create": "schema", "alter": "schema", "drop": "schema", "pragma": "config", "begin": "transaction", "commit": "transaction", "rollback": "transaction"}


def classify_sql(sql: str) -> tuple[Optional[str], list[str]]:
    """``(operation, tables)`` of a SQL text; operation None when the first word is not a SQL verb."""
    m = _SQL.match(sql or "")
    verb = m.group(1).lower() if m else ""
    op = _VERB.get(verb)
    if op is None:
        return None, []
    if verb == "with":                                    # a CTE may feed a write
        w = re.search(r"\)\s*(insert|update|delete)\b", sql, re.I)
        op = _VERB[w.group(1).lower()] if w else "read"
    skip = {"select", "set", "values", "if", "only"}
    return op, sorted({t for t in _TABLE.findall(sql) if t.lower() not in skip})[:10]


class DatabaseExtractor(Extractor):
    name = "databases"
    version = "1.0"
    coverage = [
        cover("Python", "SQLAlchemy / SQLModel", ["create_engine", "sessionmaker/Session", "declarative models + __tablename__", "session.query/add/delete/execute(select|insert|update|delete|text)", "commit/rollback/begin"],
              ["relationships", "session obtained from an untyped helper", "Query chains after .query()"]),
        cover("Python", "Django ORM", ["models.Model classes", "Model.objects.<op>()"], ["instance.save()/delete()", "custom managers", "settings.DATABASES engine"]),
        cover("Python", "sqlite3 / aiosqlite / psycopg / asyncpg / PyMySQL", ["connect/pool", "cursor()", "execute*/fetch* with SQL text", "commit/rollback"], ["SQL built by helper functions (verb unknown)"]),
        cover("Python", "PyMongo / Motor / redis-py / ChromaDB", ["client creation", "collection operations", "key operations"], ["collections passed as untyped parameters"]),
        cover("JavaScript/TypeScript", "Prisma", ["new PrismaClient()", "prisma.<model>.<op>()", "$queryRaw/$executeRaw", "$transaction"], ["schema.prisma models (not parsed)"]),
        cover("JavaScript/TypeScript", "TypeORM / Sequelize / Mongoose", ["DataSource/createConnection", "@Entity classes", "Repository<T> fields", "getRepository", "define()/model()", "static model operations"], ["query builder chains", "instance.save()"]),
        cover("JavaScript/TypeScript", "pg / mysql / mysql2 / sqlite3 / better-sqlite3 / mongodb / ioredis", ["client/pool creation", "query/execute/run/all with SQL text", "collection operations"], ["clients returned by factories in node_modules"]),
        cover("Java", "JDBC / Spring JDBC / JPA / Hibernate / Spring Data", ["DriverManager.getConnection", "prepareStatement/executeQuery/JdbcTemplate with SQL text", "@Entity/@Document + @Table", "EntityManager operations", "JpaRepository<T,ID> interfaces and calls on injected repositories", "@Transactional", "@Query"],
              ["application.properties datasources", "criteria API"]),
        cover("Go", "database/sql / sqlx / pgx / GORM / mongo-driver", ["Open/Connect", "Query/Exec with SQL text", "struct fields and parameters of type *sql.DB / *gorm.DB", "gorm operations", "Begin/Commit"], ["repositories behind interfaces", "gorm tags"]),
        cover("Rust", "sqlx / Diesel", ["Pool::connect", "query!/query/query_as with SQL text", "diesel::insert_into/update/delete"], ["Diesel query DSL reads", "#[derive(Queryable)] models"]),
    ]

    def extract(self) -> None:
        self.models: dict[tuple[str, str], Finding] = {}           # (file, class) -> model finding
        for path, f in self.ctx.facts.items():
            self.files_inspected.add(path)
            self._models(path, f)
        self._seen: set[tuple[str, int, int]] = set()
        for path, f in self.ctx.facts.items():
            # call -> the call chained onto its result: session.query(X) -> .filter() -> .delete()
            self._chained = {id(c.callee.base): c for c in f.calls if c.callee is not None and c.callee.base is not None}
            for c in f.calls:
                self._call(path, f, c)
            if f.language == "Java":
                self._java_annotations(path, f)

    # ------------------------------------------------------------------ models
    def _models(self, path: str, f: FileFacts) -> None:
        for c in f.classes:
            tech, table, db = None, None, None
            if f.language == "Python":
                tech, table = self._python_model(path, c)
            elif f.language == "Go" and any((o := self.ctx.type_origin(e, path)) and o.under("gorm.io/gorm.Model") for e in c.embeds):
                tech = "GORM"
            elif f.language in ("JavaScript", "TypeScript") and c.bases:
                o = self.ctx.type_origin(c.bases[0], path)
                tech = "Sequelize" if o and o.under("sequelize.Model") else None
            elif f.language == "Java":
                for b in c.bases:
                    m = _SPRING_REPO.match(b)
                    if m:
                        mongo = "Mongo" in m.group(1)
                        self.models[(path, c.name)] = self.add(self.ctx.finding(
                            "database", "repository", c.name, "Spring Data MongoDB" if mongo else "Spring Data JPA", path, c.line, c.end_line, "definition", "ast_import_resolved",
                            database="MongoDB" if mongo else None, entity=m.group(2)))
            if tech:
                self._model(path, c.name, tech, c.line, c.end_line, table, db)
        for a in f.annotations:
            if a.target_kind != "class":
                continue
            o = self.ctx.origin(a.expr, path)
            if o and o.under(*_ENTITY):
                table = self._annotation_text(a.expr, path, "name", "collection", "value")
                for b in f.annotations:
                    if b.target_kind == "class" and b.target_name == a.target_name and b.expr.name == "Table":
                        table = self._annotation_text(b.expr, path, "name") or table
                tech = "TypeORM" if o.under("typeorm") else "Spring Data MongoDB" if "mongodb" in o.path else "JPA"
                self._model(path, a.target_name, tech, a.expr.line, a.target_end, table, "MongoDB" if "mongodb" in o.path else None)
        for target, v, sc in f.assigned:                  # const User = mongoose.model("User", schema) / sequelize.define("User", ...)
            if v.kind == "call" and v.name in ("model", "define") and v.args and v.args[0].kind == "str":
                o = self.ctx.origin(self.ctx.receiver(v), path) or (self.ctx.origin(v.callee, path) if v.name == "model" else None)
                if o and (o.under("mongoose") or (v.name == "define" and o.under("sequelize"))):
                    mongoose = o.under("mongoose")
                    fnd = self._model(path, v.args[0].value, "Mongoose" if mongoose else "Sequelize", v.line, v.end_line, None, "MongoDB" if mongoose else None)
                    self.models[(path, f"#{v.start}")] = fnd

    def _model(self, path, name, tech, start, end, table, db) -> Finding:
        fnd = self.add(self.ctx.finding("database", "model", name, tech, path, start, end, "definition", "ast_import_resolved", table=table, database=db))
        self.models[(path, name)] = fnd
        return fnd

    def _python_model(self, path: str, c: ClassFact, depth: int = 0) -> tuple[Optional[str], Optional[str]]:
        t = c.body.get("__tablename__")
        table = self.ctx.string(t, path).value if t is not None else None
        for b in c.bases:
            o = self.ctx.type_origin(b, path)
            if o is None:
                continue
            if o.under("django.db.models.Model", "django.db.models.base.Model"):
                return "Django ORM", None
            if o.under("sqlmodel.SQLModel"):
                return ("SQLModel", table) if c.kwargs.get("table") is not None else (None, None)
            if o.under("flask_sqlalchemy.SQLAlchemy.Model") or o.path.endswith(".declarative_base") and o.under("sqlalchemy"):
                return "SQLAlchemy", table
            if o.under("sqlalchemy.orm.DeclarativeBase"):
                return None, None                         # the Base class itself is not a table
            d = self.ctx.class_def(o)
            if d and depth < 6 and d[1] is not c:
                if any((x := self.ctx.type_origin(bb, d[0])) and x.under("sqlalchemy.orm.DeclarativeBase") for bb in d[1].bases):
                    return "SQLAlchemy", table
                tech, _ = self._python_model(d[0], d[1], depth + 1)
                if tech:
                    return tech, table
        return None, None

    def _annotation_text(self, e: Expr, path: str, *keys: str) -> Optional[str]:
        cand = [e.args[0]] if e.args else []
        cand = [x for a in cand for x in ([a] if a.kind != "dict" else [a.get(k) for k in keys])] + [e.kwargs.get(k) for k in keys]
        return next((t.value for t in (self.ctx.string(x, path) for x in cand if x is not None) if t.static), None)

    # ------------------------------------------------------------------ calls
    def _call(self, path: str, f: FileFacts, c: Expr) -> None:
        o = self.ctx.origin(c.callee, path)
        if o is None:
            return
        if self._connection(path, c, o):
            return
        recv = self.ctx.origin(self.ctx.receiver(c), path)
        if o.local is not None:
            self._model_call(path, c, o)
            return
        if self._defined_model_call(path, c, recv):
            return
        rule = "ast_typed_receiver" if recv is not None and recv.how == "type" else "ast_import_resolved"
        hit = self._client(recv)
        if hit is None:
            self._library_function(path, c, o)
            return
        tech, db, rest = hit
        self._client_call(path, c, recv, tech, db, rest, rule)

    def _connection(self, path: str, c: Expr, o: Origin) -> bool:
        key = o.path
        if f"{key}" in ("sequelize", "better-sqlite3", "ioredis", "knex") and c.flavour != "new" and key != "knex":
            return False
        made_by = self.ctx.origin(o.call.callee, o.file) if o.call is not None else None
        if made_by is not None and made_by.path == key:
            return False                                    # SessionLocal() uses the factory; it does not configure a new one
        hit = _CONNECT.get(key) or ({"sequelize": ("Sequelize", None)}.get(key) if c.flavour == "new" else None)
        if hit is None:
            if key in _SESSIONS and (c.args or c.kwargs or "maker" in key):
                self.add(self.ctx.finding("database", "connection", o.path.split(".")[-1], "SQLModel" if o.under("sqlmodel") else "SQLAlchemy", path, c.line, c.end_line, "initialized",
                                          "ast_import_resolved", database=None, role="session"))
                return True
            return False
        tech, db = hit
        args = [*c.args, *c.kwargs.values()]
        dsn: Optional[Text] = None
        dialect = None
        for a in args:
            items = [v for _, v in a.pairs] if a.kind == "dict" else [a]
            if a.kind == "call" and a.args:                # gorm.Open(postgres.Open(dsn)), DataSource(url)
                ao = self.ctx.origin(a.callee, path)
                m = re.match(r"gorm\.io/driver/(\w+)\.Open", ao.path) if ao else None
                dialect = m.group(1) if m else dialect
                items = [a, *a.args]
            for k, v in a.pairs:
                if k in ("type", "dialect", "client") and v.kind == "str":
                    dialect = v.value
            for it in items:
                t = self.ctx.string(it, path)
                if t.env and dsn is None:
                    dsn = t
                elif t.value is not None and ("://" in t.value or t.value.startswith(("jdbc:", "sqlite:"))):
                    dsn = t
        if key.startswith(("database/sql.", "github.com/jmoiron/sqlx.")) and c.args and c.args[0].kind == "str":
            dialect = c.args[0].value
        info = dsn_info(dsn.value.removeprefix("jdbc:")) if dsn and dsn.value else {"scheme": None, "has_credentials": False}
        scheme = (info["scheme"] or "").split("+")[0]
        db = db or SCHEME_DB.get(scheme) or SCHEME_DB.get(dialect or "")
        known = dsn is not None or db is not None
        self.add(self.ctx.finding("database", "connection", key.split(".")[-1] if "." in key else tech, tech, path, c.line, c.end_line, "initialized",
                                  "ast_import_resolved" if known else "ast_partial", resolution="resolved" if known else "partial",
                                  database=db, role="client", dsn_scheme=info["scheme"], has_credentials=info["has_credentials"], env_vars=sorted(set(dsn.env)) if dsn else []))
        return True

    def _client(self, o: Optional[Origin]) -> Optional[tuple[str, Optional[str], str]]:
        """``(technology, database, remainder of the path behind the client)`` when ``o`` is a known client."""
        if o is None:
            return None
        for table in (_CONNECT, _TYPES):
            for prefix, (tech, db) in table.items():
                rest = o.after(prefix)
                if rest is not None:
                    if db is None and table is _CONNECT and o.call is None and "." not in prefix:
                        continue
                    return tech, db, rest
        for prefix in _SESSIONS:
            rest = o.after(prefix)
            if rest is not None:
                return ("SQLModel" if prefix.startswith("sqlmodel") else "SQLAlchemy"), None, rest
        rest = o.after("sequelize")
        return ("Sequelize", None, rest) if rest is not None and o.call is not None else None

    def _op(self, path: str, c: Expr, tech: str, db: Optional[str], op: str, rule: str, target: Optional[str] = None, raw_sql: bool = False,
            model: Optional[Finding] = None, tables: Optional[list[str]] = None, known: bool = True) -> None:
        if (path, c.start, c.end) in self._seen:
            return
        self._seen.add((path, c.start, c.end))
        target = target or (tables[0] if tables and len(tables) == 1 else None)
        sub = "transaction" if op == "transaction" else "operation"
        fnd = self.add(self.ctx.finding("database", sub, f"{op} {target}" if target and sub == "operation" else op if sub == "operation" else c.name, tech, path, c.line, c.end_line, "operation",
                                        rule if known else "ast_partial", resolution="resolved" if known else "partial",
                                        operation=op, database=db, api=c.name, target=target, tables=tables or [], raw_sql=raw_sql))
        rel = {"read": "reads_from", "write": "writes_to", "update": "writes_to", "delete": "writes_to", "schema": "writes_to"}.get(op)
        if rel:
            self.link(rel, fnd.source.symbol_id, fnd, fnd, operation=op)
        if model is not None:
            self.link("uses_model", fnd.source.symbol_id, model, fnd, operation=op)

    def _sql(self, path: str, c: Expr, tech: str, db: Optional[str], rule: str) -> bool:
        """Operation from SQL text in the first string-like argument."""
        for a in c.args[:3]:
            t = self.ctx.string(a, path)
            if t.value is None and a.kind == "dict":
                t = self.ctx.string(a.get("text") or a.get("sql"), path)
            if t.value is None:
                continue
            op, tables = classify_sql(t.value)
            if op:
                self._op(path, c, tech, db, op, rule, raw_sql=True, tables=tables)
                return True
        return False

    def _client_call(self, path: str, c: Expr, recv: Origin, tech: str, db: Optional[str], rest: str, rule: str) -> None:
        n = c.name
        if n in _TX:
            self._op(path, c, tech, db, "transaction", rule)
            return
        last = rest.split(".")[-1].strip("[]") if rest else None
        if tech in ("SQLAlchemy", "SQLModel"):
            op = _SA.get(n)
            if op is None or last not in (None, "session", "connect", "begin", "Session"):
                return                                      # .execute(...).scalars() works on a result, not on the session
            arg = c.args[0] if c.args else None
            if op == "execute":
                kind, model, tables, raw = self._statement(arg, path)
                self._op(path, c, tech, db, kind or "execute", rule, target=model.name if model else None, raw_sql=raw, model=model, tables=tables, known=kind is not None)
                return
            model = self._model_of(arg, path)
            if n == "query":                                 # the end of the chain decides: query(X).filter().delete()
                outer = self._chained.get(id(c))
                while outer is not None:
                    op = {"delete": "delete", "update": "update"}.get(outer.name, op)
                    outer = self._chained.get(id(outer))
            self._op(path, c, tech, db, op, rule, target=model.name if model else None, model=model)
        elif db == "MongoDB" and tech != "Mongoose" and n in _MONGO:
            coll = last
            if recv.call is not None and recv.call.name in ("collection", "Collection", "get_collection") and recv.call.args:
                coll = self.ctx.string(recv.call.args[0], recv.file).value
            self._op(path, c, tech, db, _MONGO[n], rule, target=coll or None, known=bool(coll))
        elif db == "Redis" and n in _REDIS:
            self._op(path, c, tech, db, _REDIS[n], rule)
        elif tech == "ChromaDB" and recv.call is not None and recv.call.name in ("get_collection", "get_or_create_collection", "create_collection") and n in _CHROMA:
            e = recv.call.kwargs.get("name") or (recv.call.args[0] if recv.call.args else None)
            coll = self.ctx.string(e, recv.file).value
            self._op(path, c, tech, db, _CHROMA[n], rule, target=coll, known=coll is not None)
        elif tech == "Prisma":
            if n in _PRISMA and last and "." not in rest:
                self._op(path, c, tech, db, _PRISMA[n], rule, target=last)
            elif n.startswith(("$queryRaw", "$executeRaw")) and not self._sql(path, c, tech, db, rule):
                self._op(path, c, tech, db, "execute", rule, raw_sql=True, known=False)
        elif tech == "TypeORM" and n in _TYPEORM:
            ent = recv.targs or None
            if recv.call is not None and recv.call.name == "getRepository" and recv.call.args:
                ent = recv.call.args[0].chain
            if ent is None and not rest and recv.how != "type":
                return
            self._op(path, c, tech, db, _TYPEORM[n], rule, target=ent, known=_TYPEORM[n] != "execute")
        elif tech == "GORM" and n in _GORM | {"Raw": "", "Exec": ""}:
            if n in ("Raw", "Exec"):
                self._sql(path, c, tech, db, rule)
                return
            model = next((m for m in (self._model_of(a, path) for a in c.args) if m), None)
            self._op(path, c, tech, db, _GORM[n], rule, target=model.name if model else None, model=model)
        elif tech in ("JPA", "Hibernate", "Spring Data MongoDB") and n in _JPA:
            cls = next((a.value or a.chain.removesuffix(".class") for a in c.args if a.chain.endswith(".class")), None)
            self._op(path, c, tech, db, _JPA[n], rule, target=cls)
        elif n in _SQL_CALLS:
            if self._sql(path, c, tech, db, rule) or not c.args or n in ("all", "run", "Get", "Select", "update", "prepare", "each"):
                return
            self._op(path, c, tech, db, "execute", rule, raw_sql=True, known=False)

    def _statement(self, e: Optional[Expr], path: str) -> tuple[Optional[str], Optional[Finding], list[str], bool]:
        """What ``session.execute(<e>)`` runs: ``(operation, model, tables, raw_sql)``."""
        hops = 0
        while e is not None and hops < 12:
            hops += 1
            if e.kind == "name" and e.base is None:
                v, where = self.ctx._constant(e, path)
                if v is None:
                    return None, None, [], False
                e, path = v, where
                continue
            if e.kind in ("str", "tmpl"):
                op, tables = classify_sql(e.value)
                return op, None, tables, True
            if e.kind != "call":
                return None, None, [], False
            if e.callee.base is not None:                    # select(User).where(...) -> look at select(User)
                e = e.callee.base
                continue
            o = self.ctx.origin(e.callee, path)
            if o is None or not o.under("sqlalchemy", "sqlmodel"):
                return None, None, [], False
            if e.name == "text":
                t = self.ctx.string(e.args[0], path) if e.args else Text(None, False)
                op, tables = classify_sql(t.value or "")
                return op, None, tables, True
            op = {"select": "read", "insert": "write", "update": "update", "delete": "delete"}.get(e.name)
            return op, self._model_of(e.args[0] if e.args else None, path), [], False
        return None, None, [], False

    def _model_of(self, e: Optional[Expr], path: str) -> Optional[Finding]:
        """Model finding for ``User``, ``User(...)``, ``User.id``, ``&user`` or a variable holding ``User(...)``."""
        if e is None:
            return None
        o = self.ctx.origin(e, path)
        if o is None or o.local is None:
            return None
        file, name = o.local
        return self.models.get((file, name.split(".")[0]))

    def _model_call(self, path: str, c: Expr, o: Origin) -> None:
        """Operations written on a model/repository of this repo: ``User.objects.filter()``, ``userRepo.findAll()``."""
        file, dotted = o.local
        head, *mid = dotted.split(".")
        model = self.models.get((file, head))
        if model is None or not mid:
            return
        recv = self.ctx.origin(self.ctx.receiver(c), path)
        rule = "ast_typed_receiver" if recv and recv.how == "type" else "ast_import_resolved"
        tech, db, n = model.technology, model.attributes.get("database"), mid[-1]
        if tech == "Django ORM" and mid[0] == "objects" and len(mid) >= 2:
            first = mid[1]                                    # objects.filter(...).delete(): the last call decides
            op = {"update": "update", "delete": "delete"}.get(n) if len(mid) > 2 else _DJANGO.get(first)
            if op:
                self._op(path, c, tech, db, op, rule, target=model.name, model=model)
        elif tech == "Sequelize" and len(mid) == 1 and n in _SEQUELIZE:
            self._op(path, c, tech, db, _SEQUELIZE[n], rule, target=model.name, model=model)
        elif model.subtype == "repository" and len(mid) == 1:
            op = ("read" if re.match(r"(find|get|read|query|count|exists|stream|search)", n) else "write" if re.match(r"(save|insert)", n)
                  else "delete" if re.match(r"(delete|remove)", n) else None)
            if op:
                self._op(path, c, tech, db, op, rule, target=model.attributes.get("entity"), model=model)

    def _library_function(self, path: str, c: Expr, o: Origin) -> None:
        """Operations that are library functions or calls on a model variable, not methods of a client object."""
        if o.under("sqlx.query", "sqlx.query_as", "sqlx.query_scalar"):
            if o.path.count(".") == 1 and not self._sql(path, c, "sqlx", None, "ast_import_resolved"):
                for a in c.args:                             # query_as!(User, "SELECT ...")
                    if a.kind == "str" and classify_sql(a.value)[0]:
                        self._op(path, c, "sqlx", None, classify_sql(a.value)[0], "ast_import_resolved", raw_sql=True, tables=classify_sql(a.value)[1])
        elif o.path in ("diesel.insert_into", "diesel.update", "diesel.delete"):
            t = c.args[0] if c.args else None
            table = next((p for p in reversed(t.parts if t is not None and t.kind == "name" else []) if p != "table"), None)
            self._op(path, c, "Diesel", None, {"insert_into": "write"}.get(c.name, c.name), "ast_import_resolved", target=table)

    def _defined_model_call(self, path: str, c: Expr, recv: Optional[Origin]) -> bool:
        """``User.find()`` where ``User = mongoose.model("User", ...)`` or ``sequelize.define("User", ...)``."""
        if recv is None or recv.call is None or recv.call.name not in ("model", "define") or not recv.call.args:
            return False
        tech, names = ("Mongoose", _MONGOOSE) if recv.under("mongoose") else ("Sequelize", _SEQUELIZE) if recv.under("sequelize") else (None, {})
        if tech is None or c.name not in names or recv.path.split(".")[-1] not in ("model", "define"):
            return False
        m = self.models.get((recv.file, f"#{recv.call.start}"))
        self._op(path, c, tech, "MongoDB" if tech == "Mongoose" else None, names[c.name], "ast_import_resolved",
                 target=m.name if m else self.ctx.string(recv.call.args[0], recv.file).value, model=m)
        return True

    # ------------------------------------------------------------------ Java annotations
    def _java_annotations(self, path: str, f: FileFacts) -> None:
        for a in f.annotations:
            o = self.ctx.origin(a.expr, path)
            if o is None:
                continue
            if a.expr.name == "Transactional" and o.under("org.springframework.transaction.annotation", "jakarta.transaction", "javax.transaction"):
                self.add(self.ctx.finding("database", "transaction", a.target_name, "Spring" if o.under("org.springframework") else "JTA", path, a.expr.line, a.target_end, "operation",
                                          "ast_annotation", operation="transaction", api="@Transactional", database=None, scope=a.target_kind))
            elif a.expr.name == "Query" and o.under("org.springframework.data"):
                t = self._annotation_text(a.expr, path, "value")
                op, tables = classify_sql(t or "")
                if op:
                    self.add(self.ctx.finding("database", "operation", f"{op} {tables[0]}" if len(tables) == 1 else op, "Spring Data JPA", path, a.expr.line, a.target_end, "operation",
                                              "ast_annotation", operation=op, api="@Query", tables=tables, target=tables[0] if len(tables) == 1 else None, raw_sql=True, database=None))
