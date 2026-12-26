"""
tests/evidence_fixtures.py — hand-labelled synthetic repositories for the Phase 2 extractors.

Each repository mixes genuine evidence with TRAPS: code that looks like a route / query / request / queue but
is not.  ``EXPECTED_*`` lists everything that must be found, written by reading the source — not copied from the
extractor's output.  Anything found beyond it counts as a false positive.

Tuples are ``(file, ...)`` so a finding attributed to the wrong file also fails.
"""

# ======================================================================================================
# ROUTES — (file, METHOD or None, full path (or suffix when never mounted), handler symbol / name)
# ======================================================================================================

ROUTES = {
    # --- FastAPI, routers mounted from another file, nested prefixes
    "fa/main.py": """
        from fastapi import FastAPI
        from fa import orders, items as items_mod
        app = FastAPI()
        API = "/api"
        app.include_router(orders.router, prefix=API)
        app.include_router(items_mod.router, prefix="/api/v2")

        @app.get("/health")
        def health():
            return {}

        @app.api_route("/multi", methods=["GET", "POST"])
        def multi():
            return {}
    """,
    "fa/orders.py": """
        from fastapi import APIRouter
        from fa.lines import router as lines_router
        router = APIRouter(prefix="/orders")
        router.include_router(lines_router, prefix="/lines")

        @router.post("")
        async def create_order():
            return 1

        @router.get("/{order_id}")
        async def get_order(order_id: int):
            return 1
    """,
    "fa/lines.py": """
        from fastapi import APIRouter
        router = APIRouter()

        @router.delete("/{line}")
        def drop_line(line):
            return 1
    """,
    "fa/items.py": """
        from fastapi import APIRouter
        router = APIRouter()

        @router.get("/items")
        def list_items():
            return []
    """,
    "fa/orphan.py": """
        from fastapi import APIRouter
        router = APIRouter(prefix="/ghost")

        @router.get("/never-mounted")
        def never():
            return 1
    """,
    "fa/traps.py": """
        from fastapi import FastAPI
        cache = {}
        class Client:
            def get(self, path): ...
        client = Client()

        def get_users():                # name looks like a route
            return cache.get("/users")  # dict lookup with a path-like key

        @cache_result("/x")             # unknown decorator
        def post_route():
            return client.get("/remote")
    """,
    # --- Flask
    "fl/app.py": """
        from flask import Flask
        from fl.admin import bp
        app = Flask(__name__)
        app.register_blueprint(bp, url_prefix="/admin")

        @app.route("/")
        def index():
            return ""

        @app.route("/form", methods=["GET", "POST"])
        def form():
            return ""

        def legacy():
            return ""
        app.add_url_rule("/legacy", view_func=legacy)
    """,
    "fl/admin.py": """
        from flask import Blueprint
        bp = Blueprint("admin", __name__)

        @bp.get("/stats")
        def stats():
            return ""
    """,
    # --- Django
    "dj/urls.py": """
        from django.urls import include, path, re_path
        from dj import views
        urlpatterns = [
            path("products/", views.products),
            path("detail/<int:pk>/", views.Detail.as_view()),
            re_path(r"^old/$", views.gone),
            path("shop/", include("dj.shop.urls")),
        ]
        not_patterns = path("ignored/", views.products)
    """,
    "dj/views.py": """
        class Detail:
            def get(self, request): ...
        def products(request): ...
    """,
    "dj/shop/__init__.py": "",
    "dj/shop/urls.py": """
        from django.urls import path
        from .views import cart
        urlpatterns = [path("cart/", cart)]
    """,
    "dj/shop/views.py": "def cart(request): ...\n",
    # --- Express
    "ex/server.js": """
        const express = require('express');
        const users = require('./routes/users');
        const { auth } = require('./auth');
        const app = express();
        app.use(auth);
        app.use('/users', users);
        app.get('/ping', (req, res) => res.send('ok'));
        app.get('env');
        app.listen(3000);
    """,
    "ex/auth.js": "function auth(req, res, next) { next(); }\nmodule.exports = { auth };\n",
    "ex/routes/users.js": """
        const { Router } = require('express');
        const ctrl = require('../controllers');
        const router = Router();
        router.get('/', ctrl.list);
        router.route('/:id').put(ctrl.update).delete(missingHandler);
        module.exports = router;
    """,
    "ex/controllers.js": "exports.list = (req, res) => res.json([]);\nfunction update(req, res) {}\nexports.update = update;\n",
    # --- TypeScript: typed parameter, NestJS
    "ts/register.ts": """
        import { Express } from 'express';
        import { show } from './handlers';
        const map = new Map<string, string>();
        export function register(app: Express) {
            app.post('/typed', show);
            map.get('/not-a-route');
        }
    """,
    "ts/handlers.ts": "export function show(req: any, res: any) {}\n",
    "ts/order.controller.ts": """
        import { Controller, Get, Post } from '@nestjs/common';
        @Controller('orders')
        export class OrderController {
            @Post()
            create() {}
            @Get(':id')
            one() {}
            helper() {}
        }
    """,
    "ts/fake.controller.ts": """
        import { Get } from './my-decorators';
        export class Fake {
            @Get('x')
            x() {}
        }
    """,
    # --- Koa
    "koa/app.js": """
        const Koa = require('koa');
        const Router = require('@koa/router');
        const app = new Koa();
        const router = new Router({ prefix: '/k' });
        router.get('/a', async ctx => { ctx.body = 1; });
        app.use(router.routes());
    """,
    # --- Spring
    "sp/UserController.java": """
        package sp;
        import org.springframework.web.bind.annotation.*;
        @RestController
        @RequestMapping("/users")
        public class UserController {
            @GetMapping("/{id}")
            public String one(String id) { return id; }
            @RequestMapping(value = {"/a", "/b"}, method = RequestMethod.POST)
            public String multi() { return ""; }
            public String getAll() { return ""; }
        }
    """,
    "sp/BillingClient.java": """
        package sp;
        import org.springframework.cloud.openfeign.FeignClient;
        import org.springframework.web.bind.annotation.GetMapping;
        @FeignClient(name = "billing", url = "https://billing.example.com")
        public interface BillingClient {
            @GetMapping("/invoices")
            String invoices();
        }
    """,
    # --- Go
    "gin/main.go": """
        package main
        import "github.com/gin-gonic/gin"
        func list(c *gin.Context) {}
        func main() {
            r := gin.Default()
            v1 := r.Group("/v1")
            admin := v1.Group("/admin")
            r.GET("/ping", list)
            admin.POST("/users", list)
            r.Run()
        }
    """,
    "std/main.go": """
        package main
        import "net/http"
        func hello(w http.ResponseWriter, r *http.Request) {}
        func main() {
            mux := http.NewServeMux()
            mux.HandleFunc("GET /hello", hello)
            http.HandleFunc("/any", hello)
            http.Get("/not-a-route")
        }
    """,
    "chi/main.go": """
        package main
        import "github.com/go-chi/chi/v5"
        func show(w any, r any) {}
        func main() {
            r := chi.NewRouter()
            r.Route("/articles", func(r chi.Router) {
                r.Get("/{id}", show)
            })
        }
    """,
    "echo/main.go": """
        package main
        import "github.com/labstack/echo/v4"
        func show(c echo.Context) error { return nil }
        func main() {
            e := echo.New()
            e.PUT("/e/:id", show)
        }
    """,
}

EXPECTED_ROUTES = {
    ("fa/main.py", "GET", "/health", "fa/main.py::health"),
    ("fa/main.py", "GET", "/multi", "fa/main.py::multi"),
    ("fa/main.py", "POST", "/multi", "fa/main.py::multi"),
    ("fa/orders.py", "POST", "/api/orders", "fa/orders.py::create_order"),
    ("fa/orders.py", "GET", "/api/orders/{order_id}", "fa/orders.py::get_order"),
    ("fa/lines.py", "DELETE", "/api/orders/lines/{line}", "fa/lines.py::drop_line"),
    ("fa/items.py", "GET", "/api/v2/items", "fa/items.py::list_items"),
    ("fa/orphan.py", "GET", "?/ghost/never-mounted", "fa/orphan.py::never"),            # "?" = mount unknown
    ("fl/app.py", "GET", "/", "fl/app.py::index"),
    ("fl/app.py", "GET", "/form", "fl/app.py::form"),
    ("fl/app.py", "POST", "/form", "fl/app.py::form"),
    ("fl/app.py", "GET", "/legacy", "fl/app.py::legacy"),
    ("fl/admin.py", "GET", "/admin/stats", "fl/admin.py::stats"),
    ("dj/urls.py", None, "/products/", "dj/views.py::products"),
    ("dj/urls.py", None, "/detail/<int:pk>/", "dj/views.py::Detail"),
    ("dj/urls.py", None, "/^old/$", "views.gone"),                                        # handler does not exist: kept, unresolved
    ("dj/shop/urls.py", None, "/shop/cart/", "dj/shop/views.py::cart"),
    ("ex/server.js", "GET", "/ping", "<inline>"),
    # Label corrected on 2026-12-26 with the owner's approval. It was "ctrl.list" (unresolved), because the parser then had no symbol for
    # `exports.list = (..) => ..`.  The fixture defines that handler in ex/controllers.js, so the resolved name is the true answer.
    ("ex/routes/users.js", "GET", "/users/", "ex/controllers.js::list"),
    ("ex/routes/users.js", "PUT", "/users/:id", "ex/controllers.js::update"),
    ("ex/routes/users.js", "DELETE", "/users/:id", "missingHandler"),
    ("ts/register.ts", "POST", "?/typed", "ts/handlers.ts::show"),                       # app is a parameter: which app is unknown
    ("ts/order.controller.ts", "POST", "/orders", "ts/order.controller.ts::OrderController.create"),
    ("ts/order.controller.ts", "GET", "/orders/:id", "ts/order.controller.ts::OrderController.one"),
    ("koa/app.js", "GET", "/k/a", "<inline>"),
    ("sp/UserController.java", "GET", "/users/{id}", "sp/UserController.java::UserController.one"),
    ("sp/UserController.java", "POST", "/users/a", "sp/UserController.java::UserController.multi"),
    ("sp/UserController.java", "POST", "/users/b", "sp/UserController.java::UserController.multi"),
    ("gin/main.go", "GET", "/ping", "gin/main.go::list"),
    ("gin/main.go", "POST", "/v1/admin/users", "gin/main.go::list"),
    ("std/main.go", "GET", "/hello", "std/main.go::hello"),
    ("std/main.go", None, "/any", "std/main.go::hello"),
    ("chi/main.go", "GET", "/articles/{id}", "chi/main.go::show"),
    ("echo/main.go", "PUT", "/e/:id", "echo/main.go::show"),
}

# ======================================================================================================
# DATABASES — (file, subtype, operation or None, target, library)
# ======================================================================================================

DATABASES = {
    "requirements.txt": "sqlalchemy==2.0\npsycopg2-binary>=2.9\npymongo\n",
    "py/db.py": """
        import os
        from sqlalchemy import create_engine
        from sqlalchemy.orm import declarative_base, sessionmaker
        engine = create_engine("postgresql+psycopg2://app:s3cretPw9@db:5432/shop")
        replica = create_engine(os.environ["REPLICA_URL"])
        SessionLocal = sessionmaker(bind=engine)
        Base = declarative_base()
        def get_db():
            db = SessionLocal()
            try:
                yield db
            finally:
                db.close()
    """,
    "py/models.py": """
        from py.db import Base
        class User(Base):
            __tablename__ = "users"
        class NotAModel:
            __tablename__ = "nope"
    """,
    "py/repo.py": """
        from sqlalchemy import select, text, update
        from sqlalchemy.orm import Session
        from py.models import User
        from py.db import SessionLocal
        def read(db: Session):
            return db.execute(select(User).where(User.id == 1)).scalars().all()
        def rename(db: Session):
            db.execute(update(User).values(name="x"))
            db.commit()
        def create():
            session = SessionLocal()
            user = User()
            session.add(user)
        def raw(db: Session):
            db.execute(text("DELETE FROM audit_log WHERE id = 1"))
        def dynamic(db: Session, stmt):
            db.execute(stmt)
    """,
    "py/import_only.py": "import sqlalchemy\nimport pymongo\n",
    "py/lite.py": """
        import sqlite3
        def run(table):
            conn = sqlite3.connect("app.db")
            cur = conn.cursor()
            cur.execute("SELECT * FROM events e JOIN users u ON u.id = e.uid")
            cur.execute(f"INSERT INTO {table} VALUES (1)")
            conn.commit()
    """,
    "py/mongo.py": """
        from pymongo import MongoClient
        client = MongoClient("mongodb://localhost")
        users = client["shop"]["users"]
        def add(doc):
            users.insert_one(doc)
            client.shop.orders.find({})
    """,
    "py/traps.py": """
        class Session:
            def add(self, x): ...
            def execute(self, q): ...
        def f(items, queue):
            s = Session()
            s.add(1)
            s.execute("SELECT 1 FROM fake")
            items.add(2)
            queue.delete("x")
            return {}.get("select")
    """,
    "dj/models.py": """
        from django.db import models
        class Product(models.Model):
            name = models.CharField(max_length=10)
    """,
    "dj/views.py": """
        from dj.models import Product
        def products(request):
            Product.objects.create(name="a")
            return Product.objects.filter(name="a")
        def purge():
            Product.objects.filter(name="a").delete()
    """,
    "js/prisma.ts": """
        import { PrismaClient } from '@prisma/client';
        export const prisma = new PrismaClient();
    """,
    "js/users.ts": """
        import { prisma } from './prisma';
        export async function listUsers() { return prisma.user.findMany(); }
        export async function addOrder(d: any) { return prisma.order.create({ data: d }); }
        export function local(list: any[]) { return list.find(x => x); }
    """,
    "js/pg.js": """
        const { Pool } = require('pg');
        const pool = new Pool({ connectionString: process.env.DATABASE_URL });
        async function load(id) { return pool.query('SELECT * FROM carts WHERE id = $1', [id]); }
        module.exports = { load };
    """,
    "js/cat.js": """
        const mongoose = require('mongoose');
        const Cat = mongoose.model('Cat', new mongoose.Schema({ name: String }));
        async function kittens() { await Cat.deleteMany({}); return Cat.find(); }
    """,
    "js/type.ts": """
        import { Entity, Repository } from 'typeorm';
        @Entity('people')
        export class Person {}
        export class PersonService {
            constructor(private readonly repo: Repository<Person>) {}
            all() { return this.repo.find(); }
        }
    """,
    "java/User.java": """
        package java;
        import jakarta.persistence.*;
        @Entity
        @Table(name = "app_user")
        public class User {}
    """,
    "java/UserRepository.java": """
        package java;
        import org.springframework.data.jpa.repository.JpaRepository;
        public interface UserRepository extends JpaRepository<User, Long> {}
    """,
    "java/UserService.java": """
        package java;
        import org.springframework.jdbc.core.JdbcTemplate;
        import org.springframework.transaction.annotation.Transactional;
        public class UserService {
            private final UserRepository users;
            private final JdbcTemplate jdbc;
            @Transactional
            public void remove(Long id) { users.deleteById(id); }
            public void touch() { jdbc.update("UPDATE app_user SET seen = now()"); }
            public void log() { System.out.println("select"); }
        }
    """,
    "go/store.go": """
        package store
        import (
            "database/sql"
            "os"
        )
        type Store struct { db *sql.DB }
        func Open() (*sql.DB, error) { return sql.Open("postgres", os.Getenv("PG_DSN")) }
        func (s *Store) All() { s.db.Query("SELECT id FROM widgets") }
        func (s *Store) Add() { s.db.Exec("INSERT INTO widgets(id) VALUES (1)") }
    """,
    "go/orm.go": """
        package store
        import "gorm.io/gorm"
        type Gadget struct { gorm.Model }
        func Save(db *gorm.DB) {
            g := Gadget{}
            db.Create(&g)
        }
    """,
    "rs/main.rs": """
        use sqlx::PgPool;
        async fn load(pool: &PgPool) {
            sqlx::query("SELECT * FROM tickets").fetch_all(pool).await;
        }
    """,
}

EXPECTED_DATABASES = {
    ("py/db.py", "connection", None, None, "SQLAlchemy"),                # create_engine(literal)
    ("py/db.py", "connection", None, "env", "SQLAlchemy"),               # create_engine(os.environ[...])
    ("py/db.py", "connection", None, "session", "SQLAlchemy"),           # sessionmaker
    ("py/models.py", "model", None, "users", "SQLAlchemy"),
    ("py/repo.py", "operation", "read", "User", "SQLAlchemy"),
    ("py/repo.py", "operation", "update", "User", "SQLAlchemy"),
    ("py/repo.py", "transaction", "transaction", None, "SQLAlchemy"),
    ("py/repo.py", "operation", "write", "User", "SQLAlchemy"),
    ("py/repo.py", "operation", "delete", "audit_log", "SQLAlchemy"),
    ("py/repo.py", "operation", "execute", None, "SQLAlchemy"),          # statement arrives as a parameter: verb unknown
    ("py/lite.py", "connection", None, None, "sqlite3"),
    ("py/lite.py", "operation", "read", None, "sqlite3"),                # two tables -> no single target
    ("py/lite.py", "operation", "write", None, "sqlite3"),               # table name computed
    ("py/lite.py", "transaction", "transaction", None, "sqlite3"),
    ("py/mongo.py", "connection", None, None, "PyMongo"),
    ("py/mongo.py", "operation", "write", "users", "PyMongo"),
    ("py/mongo.py", "operation", "read", "orders", "PyMongo"),
    ("dj/models.py", "model", None, None, "Django ORM"),
    ("dj/views.py", "operation", "write", "Product", "Django ORM"),
    ("dj/views.py", "operation", "read", "Product", "Django ORM"),
    ("dj/views.py", "operation", "delete", "Product", "Django ORM"),
    ("js/prisma.ts", "connection", None, None, "Prisma"),
    ("js/users.ts", "operation", "read", "user", "Prisma"),
    ("js/users.ts", "operation", "write", "order", "Prisma"),
    ("js/pg.js", "connection", None, "env", "node-postgres"),
    ("js/pg.js", "operation", "read", "carts", "node-postgres"),
    ("js/cat.js", "model", None, None, "Mongoose"),
    ("js/cat.js", "operation", "delete", "Cat", "Mongoose"),
    ("js/cat.js", "operation", "read", "Cat", "Mongoose"),
    ("js/type.ts", "model", None, "people", "TypeORM"),
    ("js/type.ts", "operation", "read", "Person", "TypeORM"),
    ("java/User.java", "model", None, "app_user", "JPA"),
    ("java/UserRepository.java", "repository", None, None, "Spring Data JPA"),
    ("java/UserService.java", "transaction", "transaction", None, "Spring"),
    ("java/UserService.java", "operation", "delete", "User", "Spring Data JPA"),
    ("java/UserService.java", "operation", "update", "app_user", "Spring JDBC"),
    ("go/store.go", "connection", None, "env", "database/sql"),
    ("go/store.go", "operation", "read", "widgets", "database/sql"),
    ("go/store.go", "operation", "write", "widgets", "database/sql"),
    ("go/orm.go", "model", None, None, "GORM"),
    ("go/orm.go", "operation", "write", "Gadget", "GORM"),
    ("rs/main.rs", "operation", "read", "tickets", "sqlx"),
}

# ======================================================================================================
# EXTERNAL HTTP — (file, subtype, METHOD, host, path, scope)
# ======================================================================================================

HTTP = {
    "py/calls.py": """
        import os
        import requests
        import httpx
        from requests import Session
        BASE = "https://api.github.com"
        def static():
            return requests.get("https://api.stripe.com/v1/charges?key=sk_live_abcdefghijklmnop", timeout=3)
        def constant(user):
            return requests.get(f"{BASE}/users/{user}")
        def from_env():
            return requests.post(os.environ["BILLING_URL"] + "/pay", json={})
        def dynamic(url):
            return requests.request("DELETE", url)
        def internal():
            return httpx.get("http://inventory:8080/stock")
        async def client():
            async with httpx.AsyncClient(base_url="https://hooks.example.org") as c:
                await c.put("/notify")
        def session():
            s = Session()
            return s.get("http://127.0.0.1:9000/health")
    """,
    "py/import_only.py": "import requests\nimport httpx\nimport aiohttp\n",
    "py/traps.py": """
        import requests
        cache = {}
        def send_request(url):
            return url
        def f(repo):
            send_request("https://evil.example.com")
            cache.get("https://not-a-call.example.com")
            repo.get("/x")
            raise requests.HTTPError("https://docs.example.com")
    """,
    "py/url.py": """
        from urllib.request import Request, urlopen
        def go():
            req = Request("https://data.example.net/feed", data=b"x", method="POST")
            return urlopen(req)
    """,
    "web/api.ts": """
        import axios from 'axios';
        const api = axios.create({ baseURL: process.env.API_URL });
        export const login = () => api.post('/login');
        export const me = () => fetch('/api/me');
        export const push = (b: any) => fetch('https://push.example.com/send', { method: 'POST', body: b });
        export const direct = () => axios({ method: 'put', url: 'https://user:pa55@files.example.com/x' });
        export function fetchLocal(map: Map<string, string>) { return map.get('https://nope.example.com'); }
    """,
    "web/shadow.js": """
        function fetch(x) { return x; }
        fetch('https://shadowed.example.com');
    """,
    "java/Pay.java": """
        package java;
        import org.springframework.web.client.RestTemplate;
        public class Pay {
            private final RestTemplate rest = new RestTemplate();
            private static final String HOST = "https://pay.example.com";
            public String go(String id) { return rest.getForObject(HOST + "/p/" + id, String.class); }
        }
    """,
    "java/Feign.java": ROUTES["sp/BillingClient.java"].replace("BillingClient", "Feign"),
    "go/call.go": """
        package call
        import (
            "fmt"
            "net/http"
        )
        func Do(id string) {
            http.Get("https://go.example.com/a")
            req, _ := http.NewRequest("PATCH", fmt.Sprintf("https://go.example.com/b/%s", id), nil)
            http.DefaultClient.Do(req)
        }
    """,
    "rs/main.rs": """
        async fn f() {
            let c = reqwest::Client::new();
            c.delete("https://rs.example.com/z").send().await;
        }
    """,
}

EXPECTED_HTTP = {
    ("py/calls.py", "request", "GET", "api.stripe.com", "/v1/charges", "external"),
    ("py/calls.py", "request", "GET", "api.github.com", "/users/{}", "external"),
    ("py/calls.py", "request", "POST", None, "/pay", "unknown"),
    ("py/calls.py", "request", "DELETE", None, None, "unknown"),
    ("py/calls.py", "request", "GET", "inventory", "/stock", "internal"),
    ("py/calls.py", "client", None, "hooks.example.org", None, "external"),
    ("py/calls.py", "request", "PUT", "hooks.example.org", "/notify", "external"),
    ("py/calls.py", "client", None, None, None, "unknown"),
    ("py/calls.py", "request", "GET", "127.0.0.1", "/health", "internal"),
    ("py/url.py", "request", "POST", "data.example.net", "/feed", "external"),
    ("web/api.ts", "client", None, None, None, "unknown"),
    ("web/api.ts", "request", "POST", None, "/login", "unknown"),
    ("web/api.ts", "request", "GET", None, "/api/me", "same_origin"),
    ("web/api.ts", "request", "POST", "push.example.com", "/send", "external"),
    ("web/api.ts", "request", "PUT", "files.example.com", "/x", "external"),
    ("java/Pay.java", "client", None, None, None, "unknown"),
    ("java/Pay.java", "request", "GET", "pay.example.com", "/p/{}", "external"),
    ("java/Feign.java", "declared_client", "GET", "billing.example.com", "/invoices", "external"),
    ("go/call.go", "request", "GET", "go.example.com", "/a", "external"),
    ("go/call.go", "request", "PATCH", "go.example.com", "/b/{}", "external"),
    ("rs/main.rs", "client", None, None, None, "unknown"),
    ("rs/main.rs", "request", "DELETE", "rs.example.com", "/z", "external"),
}

# ======================================================================================================
# MESSAGING — (file, subtype, channel or None, technology)
# ======================================================================================================

MESSAGING = {
    "cel/app.py": """
        from celery import Celery
        app = Celery("shop", broker="redis://:hunter2@cache:6379/0")
        app.conf.beat_schedule = {
            "nightly": {"task": "cel.tasks.cleanup", "schedule": 3600.0},
        }
    """,
    "cel/tasks.py": """
        from celery import shared_task
        from cel.app import app
        @app.task(queue="mail")
        def send_email(to): ...
        @shared_task
        def cleanup(): ...
    """,
    "cel/api.py": """
        from cel.tasks import send_email
        def signup():
            send_email.delay("a")
        class Timer:
            def delay(self, ms): ...
        def wait(t):
            Timer().delay(5)
            t.delay(1)
    """,
    "rq_app/jobs.py": """
        from redis import Redis
        from rq import Queue
        q = Queue("reports", connection=Redis())
        def build(): ...
        def submit():
            q.enqueue(build)
    """,
    "kaf/events.py": """
        from kafka import KafkaConsumer, KafkaProducer
        TOPIC = "orders"
        producer = KafkaProducer(bootstrap_servers="k:9092")
        def emit(v, name):
            producer.send(TOPIC, v)
            producer.send(name, v)
        def listen():
            for m in KafkaConsumer("orders"):
                print(m)
    """,
    "rab/worker.py": """
        import pika
        def on_msg(ch, m, p, b): ...
        def run():
            conn = pika.BlockingConnection(pika.ConnectionParameters("mq"))
            ch = conn.channel()
            ch.basic_publish(exchange="", routing_key="jobs", body=b"x")
            ch.basic_consume(queue="jobs", on_message_callback=on_msg)
    """,
    "web/bg.py": """
        from fastapi import BackgroundTasks, FastAPI
        app = FastAPI()
        def audit(): ...
        @app.post("/x")
        def x(tasks: BackgroundTasks):
            tasks.add_task(audit)
    """,
    "traps/aio.py": """
        import asyncio
        import httpx
        async def fetch():
            async with httpx.AsyncClient() as c:
                await c.get("https://x.example.com")
            await asyncio.gather(fetch())
        def send(producer, queue):
            producer.send("t")
            queue.put(1)
    """,
    "js/queue.ts": """
        import { Queue, Worker } from 'bullmq';
        export const video = new Queue('video');
        export async function upload() { await video.add('transcode', {}); }
        new Worker('video', async job => {});
    """,
    "js/kafka.js": """
        const { Kafka } = require('kafkajs');
        const kafka = new Kafka({ brokers: ['k:9092'] });
        const producer = kafka.producer();
        const consumer = kafka.consumer({ groupId: 'g' });
        async function run() {
            await producer.send({ topic: 'audit', messages: [] });
            await consumer.subscribe({ topic: 'audit' });
        }
    """,
    "js/cron.js": "const cron = require('node-cron');\nfunction tick() {}\ncron.schedule('*/5 * * * *', tick);\n",
    "java/Listener.java": """
        package java;
        import org.springframework.kafka.annotation.KafkaListener;
        import org.springframework.kafka.core.KafkaTemplate;
        import org.springframework.scheduling.annotation.Scheduled;
        public class Listener {
            private final KafkaTemplate<String, String> template;
            @KafkaListener(topics = "payments")
            public void on(String m) {}
            @KafkaListener(topics = "${app.topic}")
            public void configured(String m) {}
            public void send() { template.send("payments", "x"); }
            @Scheduled(cron = "0 0 * * * *")
            public void hourly() {}
        }
    """,
    "go/k.go": """
        package k
        import kafka "github.com/segmentio/kafka-go"
        func Run() {
            r := kafka.NewReader(kafka.ReaderConfig{Topic: "metrics"})
            r.ReadMessage(nil)
            ch := make(chan int)
            go func() { ch <- 1 }()
        }
    """,
}

EXPECTED_MESSAGING = {
    ("cel/app.py", "broker_client", None, "Celery"),
    ("cel/app.py", "scheduled_task", None, "Celery beat"),
    ("cel/tasks.py", "task", "mail", "Celery"),
    ("cel/tasks.py", "task", None, "Celery"),
    ("cel/api.py", "producer", "mail", "Celery"),
    ("rq_app/jobs.py", "broker_client", "reports", "RQ"),
    ("rq_app/jobs.py", "producer", "reports", "RQ"),
    ("kaf/events.py", "broker_client", None, "kafka-python"),            # producer and consumer objects
    ("kaf/events.py", "producer", "orders", "kafka-python"),
    ("kaf/events.py", "producer", None, "kafka-python"),                 # topic is a parameter
    ("kaf/events.py", "consumer", "orders", "kafka-python"),
    ("rab/worker.py", "broker_client", None, "pika"),
    ("rab/worker.py", "producer", "jobs", "pika"),
    ("rab/worker.py", "consumer", "jobs", "pika"),
    ("web/bg.py", "background_task", None, "FastAPI BackgroundTasks"),
    ("js/queue.ts", "broker_client", "video", "BullMQ"),
    ("js/queue.ts", "producer", "video", "BullMQ"),
    ("js/queue.ts", "consumer", "video", "BullMQ"),
    ("js/kafka.js", "broker_client", None, "KafkaJS"),
    ("js/kafka.js", "producer", "audit", "KafkaJS"),
    ("js/kafka.js", "consumer", "audit", "KafkaJS"),
    ("js/cron.js", "scheduled_task", None, "node-cron"),
    ("java/Listener.java", "consumer", "payments", "Spring Kafka"),
    ("java/Listener.java", "consumer", None, "Spring Kafka"),            # ${property}: not a literal topic
    ("java/Listener.java", "producer", "payments", "Spring Kafka"),
    ("java/Listener.java", "scheduled_task", None, "Spring"),
    ("go/k.go", "broker_client", "metrics", "kafka-go"),
    ("go/k.go", "consumer", "metrics", "kafka-go"),
}

# ======================================================================================================
# INFRASTRUCTURE — (file, subtype, name)
# ======================================================================================================

INFRA = {
    "Dockerfile": """
        ARG NODE=20
        FROM node:${NODE} AS build
        WORKDIR /app
        RUN npm ci && \\
            npm run build
        FROM nginx:1.27
        COPY --from=build /app/dist /usr/share/nginx/html
        ENV API_TOKEN=abc123supersecret MODE=prod
        EXPOSE 80 443
        HEALTHCHECK --interval=5s CMD curl -f http://localhost/ || exit 1
        USER nginx
        CMD ["nginx", "-g", "daemon off;"]
    """,
    "broken/Dockerfile": "RUN echo no-from\n",
    "docker-compose.yml": """
        x-env: &env
          LOG_LEVEL: info
        services:
          api:
            build: ./api
            ports: ["8000:8000"]
            environment:
              <<: *env
              DATABASE_URL: postgres://app:hunter2@db:5432/app
            depends_on:
              db:
                condition: service_healthy
              queue:
                condition: service_started
            networks: [back]
          db:
            image: postgres:16
            environment:
              - POSTGRES_PASSWORD=hunter2
            volumes: ["pgdata:/var/lib/postgresql/data"]
            networks: [back]
          queue:
            image: rabbitmq:3-management
          ghost:
            image: busybox
            depends_on: [missing]
        volumes:
          pgdata:
        networks:
          back:
    """,
    ".github/workflows/ci.yml": """
        name: CI
        on:
          push:
            branches: [main]
          pull_request:
        jobs:
          test:
            runs-on: ubuntu-latest
            services:
              pg:
                image: postgres:16
            steps:
              - uses: actions/checkout@v4
              - run: pytest -q
          deploy:
            needs: test
            runs-on: ubuntu-latest
            environment: production
            steps:
              - uses: aws-actions/amazon-ecs-deploy-task-definition@v1
                env:
                  KEY: ${{ secrets.AWS_KEY }}
    """,
    ".github/workflows/broken.yml": "name: [unclosed\njobs: {\n",
    "k8s/app.yaml": """
        apiVersion: apps/v1
        kind: Deployment
        metadata: {name: api}
        spec:
          replicas: 2
          template:
            metadata:
              labels: {app: api}
            spec:
              containers:
                - name: api
                  image: registry.example.com/api:1
                  ports: [{containerPort: 8000}]
                  envFrom:
                    - secretRef: {name: api-secret}
                    - configMapRef: {name: absent}
        ---
        apiVersion: v1
        kind: Service
        metadata: {name: api}
        spec:
          selector: {app: api}
          ports: [{port: 80}]
        ---
        apiVersion: v1
        kind: Secret
        metadata: {name: api-secret}
        data:
          password: aHVudGVyMg==
        ---
        apiVersion: networking.k8s.io/v1
        kind: Ingress
        metadata: {name: web}
        spec:
          rules:
            - host: shop.example.com
              http:
                paths:
                  - path: /
                    backend: {service: {name: api, port: {number: 80}}}
    """,
    "k8s/values.yaml": "replicas: 2\nkind: not-a-resource\n",
    "deploy/template.yaml": "{{- if .Values.x }}\napiVersion: v1\n{{ end }}\n",
}

EXPECTED_INFRA = {
    ("Dockerfile", "container_build", "build"), ("Dockerfile", "container_build", "stage-1"),
    ("docker-compose.yml", "compose_service", "api"), ("docker-compose.yml", "compose_service", "db"), ("docker-compose.yml", "compose_service", "queue"),
    ("docker-compose.yml", "compose_service", "ghost"), ("docker-compose.yml", "compose_volume", "pgdata"), ("docker-compose.yml", "compose_network", "back"),
    (".github/workflows/ci.yml", "ci_workflow", "CI"), (".github/workflows/ci.yml", "ci_job", "test"), (".github/workflows/ci.yml", "ci_job", "deploy"),
    ("k8s/app.yaml", "k8s_resource", "Deployment/api"), ("k8s/app.yaml", "k8s_resource", "Service/api"), ("k8s/app.yaml", "k8s_resource", "Secret/api-secret"),
    ("k8s/app.yaml", "k8s_resource", "Ingress/web"),
}

# ======================================================================================================
# MANIFESTS — (file, name, version, scope)
# ======================================================================================================

MANIFESTS = {
    "requirements.txt": "fastapi==0.115.0\nuvicorn[standard]>=0.30,<1  # server\nrequests\n-r other.txt\n--index-url https://u:p@pypi.example.com\npywin32; sys_platform == 'win32'\n",
    "requirements-dev.txt": "pytest\n",
    "svc/pyproject.toml": """
        [project]
        name = "svc"
        requires-python = ">=3.11"
        dependencies = ["celery>=5", "httpx"]
        [project.optional-dependencies]
        postgres = ["asyncpg"]
        dev = ["ruff"]
        [project.scripts]
        svc = "svc.cli:main"
    """,
    "poetry/pyproject.toml": """
        [tool.poetry.dependencies]
        python = "^3.11"
        flask = "^3.0"
        redis = {version = "5.0", extras = ["hiredis"]}
        [tool.poetry.group.dev.dependencies]
        black = "*"
    """,
    "old/setup.py": """
        from setuptools import setup
        setup(name="old", install_requires=["six>=1.0"])
    """,
    "dyn/setup.py": """
        from setuptools import setup
        setup(name="dyn", install_requires=open("r.txt").read().split())
    """,
    "web/package.json": """
        {"name": "web", "scripts": {"build": "vite build", "deploy": "TOKEN=abc123secret vercel"},
         "dependencies": {"express": "^4.19.0", "axios": "1.7.0"},
         "devDependencies": {"vite": "^5.0.0"}, "engines": {"node": ">=20"}}
    """,
    "web/app.js": "const express = require('express');\nconst app = express();\napp.get('/', (q, r) => r.end());\n",
    "bad/package.json": "{not json",
    "go.mod": """
        module example.com/x
        go 1.22
        require (
            github.com/gin-gonic/gin v1.10.0
            golang.org/x/text v0.14.0 // indirect
        )
    """,
    "rs/Cargo.toml": """
        [package]
        name = "rs"
        [dependencies]
        reqwest = { version = "0.12", features = ["json"] }
        [dev-dependencies]
        mockito = "1"
    """,
    "jv/pom.xml": """
        <project xmlns="http://maven.apache.org/POM/4.0.0">
          <properties><pg.version>42.7.3</pg.version><java.version>21</java.version></properties>
          <dependencies>
            <dependency><groupId>org.postgresql</groupId><artifactId>postgresql</artifactId><version>${pg.version}</version></dependency>
            <dependency><groupId>org.junit</groupId><artifactId>junit</artifactId><scope>test</scope></dependency>
          </dependencies>
        </project>
    """,
    "gr/build.gradle": "dependencies {\n    implementation 'com.google.guava:guava:33.0'\n    testImplementation(\"org.mockito:mockito-core\")\n}\n",
}

EXPECTED_MANIFESTS = {
    ("requirements.txt", "fastapi", "==0.115.0", "runtime"), ("requirements.txt", "uvicorn", ">=0.30,<1", "runtime"), ("requirements.txt", "requests", None, "runtime"),
    ("requirements.txt", "pywin32", None, "runtime"), ("requirements-dev.txt", "pytest", None, "dev"),
    ("svc/pyproject.toml", "celery", ">=5", "runtime"), ("svc/pyproject.toml", "httpx", None, "runtime"), ("svc/pyproject.toml", "asyncpg", None, "optional"), ("svc/pyproject.toml", "ruff", None, "dev"),
    ("poetry/pyproject.toml", "flask", "^3.0", "runtime"), ("poetry/pyproject.toml", "redis", "5.0", "runtime"), ("poetry/pyproject.toml", "black", "*", "dev"),
    ("old/setup.py", "six", ">=1.0", "runtime"),
    ("web/package.json", "express", "^4.19.0", "runtime"), ("web/package.json", "axios", "1.7.0", "runtime"), ("web/package.json", "vite", "^5.0.0", "dev"),
    ("go.mod", "github.com/gin-gonic/gin", "v1.10.0", "runtime"), ("go.mod", "golang.org/x/text", "v0.14.0", "indirect"),
    ("rs/Cargo.toml", "reqwest", "0.12", "runtime"), ("rs/Cargo.toml", "mockito", "1", "dev"),
    ("jv/pom.xml", "org.postgresql:postgresql", "42.7.3", "runtime"), ("jv/pom.xml", "org.junit:junit", None, "dev"),
    ("gr/build.gradle", "com.google.guava:guava", "33.0", "runtime"), ("gr/build.gradle", "org.mockito:mockito-core", None, "dev"),
}


# ------------------------------------------------------------------------------------------------------
# Projections: finding -> comparable tuple
# ------------------------------------------------------------------------------------------------------

def route_key(f):
    a = f["attributes"]
    url = a["full_paths"][0] if a["full_paths"] else "?" + a["known_suffix"]
    return (f["source"]["file"], a["method"], url, a["handler_symbol"] or a["handler"])


def database_key(f):
    a = f["attributes"]
    target = {"model": a.get("table"), "connection": "session" if a.get("role") == "session" else "env" if a.get("env_vars") else None}.get(f["subtype"], a.get("target"))
    return (f["source"]["file"], f["subtype"], a.get("operation"), target, f["technology"])


def http_key(f):
    a = f["attributes"]
    return (f["source"]["file"], f["subtype"], a["method"], a["host"], a["path"], a["destination_scope"])


def messaging_key(f):
    return (f["source"]["file"], f["subtype"], f["attributes"]["channel"], f["technology"])


def infra_key(f):
    return (f["source"]["file"], f["subtype"], f["name"])


def manifest_key(f):
    return (f["source"]["file"], f["name"], f["attributes"]["version"], f["attributes"]["scope"])


#: category -> (repository, expected, projection, finding category, subtypes considered)
LABELLED = {
    "routes": (ROUTES, EXPECTED_ROUTES, route_key, "api_route", {"http_endpoint"}),
    "databases": (DATABASES, EXPECTED_DATABASES, database_key, "database", None),
    "external_http": (HTTP, EXPECTED_HTTP, http_key, "external_http", None),
    "messaging": (MESSAGING, EXPECTED_MESSAGING, messaging_key, "messaging", None),
    "infrastructure": (INFRA, EXPECTED_INFRA, infra_key, "infrastructure", None),
    "manifests": (MANIFESTS, EXPECTED_MANIFESTS, manifest_key, "dependency", {"package"}),
}
