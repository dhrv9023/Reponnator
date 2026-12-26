"""
tests/evidence_heldout.py — a second labelled repository, written AFTER the extractors and labelled BEFORE they
first ran on it, in idioms the development fixtures (evidence_fixtures.py) do not use.

Its first-run score is the number to quote for "how well does this generalise" (see project-records/EVIDENCE.md); cases that
remain wrong are kept in ``KNOWN_MISSES`` with the reason, not deleted.
"""

FILES = {
    # a layered FastAPI service with factory function, class-based repository, settings object
    "svc/app.py": """
        from fastapi import FastAPI
        from .api import users
        from .api.billing import billing_router as billing

        def create_app() -> FastAPI:
            application = FastAPI(title="svc")
            application.include_router(users.router)
            application.include_router(billing, prefix="/billing")
            return application

        app = create_app()

        @app.get("/version")
        def version():
            return 1
    """,
    "svc/__init__.py": "",
    "svc/api/__init__.py": "",
    "svc/api/users.py": """
        import fastapi
        from svc.repository import UserRepository
        from svc.notify import welcome

        router = fastapi.APIRouter(prefix="/users", tags=["users"])

        @router.get(path="/{user_id}")
        def read_user(user_id: int, repo: UserRepository = fastapi.Depends()):
            return repo.by_id(user_id)

        @router.post("/", status_code=201)
        def add_user(payload: dict, repo: UserRepository = fastapi.Depends()):
            repo.insert(payload)
            welcome.apply_async(args=[payload["mail"]], countdown=5)
    """,
    "svc/api/billing.py": """
        from fastapi import APIRouter
        from svc.gateway import PaymentGateway
        billing_router = APIRouter()

        @billing_router.put("/charge")
        def charge():
            return PaymentGateway().charge(1)
    """,
    "svc/repository.py": """
        import psycopg

        DSN = "postgresql://svc:pw@pg/svc"

        class UserRepository:
            def __init__(self):
                self._conn = psycopg.connect(DSN)

            def by_id(self, user_id):
                with self._conn.cursor() as cur:
                    cur.execute("select id, mail from accounts where id = %s", (user_id,))
                    return cur.fetchone()

            def insert(self, row):
                sql = "insert into accounts (mail) values (%s)"
                with self._conn.cursor() as cur:
                    cur.execute(sql, (row["mail"],))
                self._conn.commit()
    """,
    "svc/gateway.py": """
        import os
        import requests

        class PaymentGateway:
            base = "https://api.paypal.com/v2"

            def __init__(self):
                self.http = requests.Session()
                self.http.headers["Authorization"] = "Bearer " + os.environ["PAYPAL_TOKEN"]

            def charge(self, amount):
                return self.http.post(f"{self.base}/payments", json={"amount": amount})
    """,
    "svc/notify.py": """
        import celery
        queue_app = celery.Celery(__name__, broker="amqp://guest@mq//")

        @queue_app.task(name="notify.welcome", bind=True, max_retries=3)
        def welcome(self, mail):
            pass
    """,
    "svc/utils.py": """
        import functools

        class Registry:
            def __init__(self):
                self.handlers = {}
            def get(self, name):
                return self.handlers.get(name)
            def post(self, path):
                return lambda fn: fn

        registry = Registry()

        @registry.post("/not-http")
        def plugin():
            pass

        @functools.lru_cache
        def query(text="SELECT 1"):
            return text
    """,
    # Express in TypeScript with default-exported router and async wrapper
    "web/src/index.ts": """
        import express, { Request, Response } from 'express';
        import productRoutes from './products/routes';
        import { connect } from './db';

        const server = express();
        server.use(express.json());
        server.use('/api/products', productRoutes);
        server.get('/healthz', (_req: Request, res: Response) => { res.sendStatus(200); });
        connect().then(() => server.listen(process.env.PORT));
    """,
    "web/src/products/routes.ts": """
        import { Router } from 'express';
        import { ProductController } from './controller';
        const r = Router();
        const controller = new ProductController();
        const wrap = (fn: any) => (req: any, res: any, next: any) => fn(req, res).catch(next);
        r.get('/', wrap(controller.index));
        r.patch('/:sku', controller.rename);
        export default r;
    """,
    "web/src/products/controller.ts": """
        import { Product } from './model';
        import got from 'got';
        export class ProductController {
            async index(req: any, res: any) { res.json(await Product.find({})); }
            async rename(req: any, res: any) {
                await Product.updateOne({ sku: req.params.sku }, req.body);
                await got.post('https://search.example.io/reindex');
            }
        }
    """,
    "web/src/products/model.ts": """
        import { Schema, model } from 'mongoose';
        const schema = new Schema({ sku: String });
        export const Product = model('Product', schema);
    """,
    "web/src/db.ts": """
        import mongoose from 'mongoose';
        export const connect = () => mongoose.connect(process.env.MONGO_URL as string);
    """,
    # Go service split over packages
    "go.mod": "module example.org/shop\n\ngo 1.22\n\nrequire github.com/gin-gonic/gin v1.10.0\n",
    "cmd/api/main.go": """
        package main
        import (
            "github.com/gin-gonic/gin"
            "example.org/shop/internal/handlers"
            "example.org/shop/internal/storage"
        )
        func main() {
            router := gin.New()
            store := storage.New()
            h := handlers.Handler{Store: store}
            api := router.Group("/api")
            {
                api.GET("/carts/:id", h.GetCart)
                api.DELETE("/carts/:id", h.DropCart)
            }
            router.Run(":8080")
        }
    """,
    "internal/handlers/cart.go": """
        package handlers
        import (
            "net/http"
            "github.com/gin-gonic/gin"
            "example.org/shop/internal/storage"
        )
        type Handler struct { Store *storage.Store }
        func (h Handler) GetCart(c *gin.Context) {
            c.JSON(http.StatusOK, h.Store.Find(c.Param("id")))
        }
        func (h Handler) DropCart(c *gin.Context) {
            resp, err := http.Post("http://audit.internal/log", "text/plain", nil)
            _, _ = resp, err
        }
    """,
    "internal/storage/store.go": """
        package storage
        import (
            "context"
            "github.com/jackc/pgx/v5/pgxpool"
        )
        type Store struct { pool *pgxpool.Pool }
        func New() *Store {
            p, _ := pgxpool.New(context.Background(), "postgres://shop@db/shop")
            return &Store{pool: p}
        }
        func (s *Store) Find(id string) string {
            s.pool.QueryRow(context.Background(), "SELECT body FROM carts WHERE id = $1", id)
            return ""
        }
    """,
    # Spring with constructor injection and WebClient
    "jv/src/main/java/InvoiceController.java": """
        package demo;
        import org.springframework.web.bind.annotation.PatchMapping;
        import org.springframework.web.bind.annotation.PathVariable;
        import org.springframework.web.bind.annotation.RequestMapping;
        import org.springframework.web.bind.annotation.RestController;
        @RestController
        @RequestMapping(path = "/invoices")
        public class InvoiceController {
            private final InvoiceRepository repo;
            private final TaxClient tax;
            public InvoiceController(InvoiceRepository repo, TaxClient tax) { this.repo = repo; this.tax = tax; }
            @PatchMapping(path = "/{id}/pay")
            public void pay(@PathVariable Long id) {
                Invoice i = repo.findById(id).orElseThrow();
                repo.save(i);
                tax.rate("DE");
            }
        }
    """,
    "jv/src/main/java/Invoice.java": "package demo;\nimport javax.persistence.Entity;\n@Entity\npublic class Invoice { }\n",
    "jv/src/main/java/InvoiceRepository.java": """
        package demo;
        import org.springframework.data.repository.CrudRepository;
        interface InvoiceRepository extends CrudRepository<Invoice, Long> { }
    """,
    "jv/src/main/java/TaxClient.java": """
        package demo;
        import org.springframework.web.reactive.function.client.WebClient;
        public class TaxClient {
            private final WebClient client = WebClient.create("https://tax.example.eu");
            public String rate(String c) {
                return client.get().uri("/rates/" + c).retrieve().bodyToMono(String.class).block();
            }
        }
    """,
}

EXPECTED = {
    "routes": {
        ("svc/app.py", "GET", "/version", "svc/app.py::version"),
        ("svc/api/users.py", "GET", "/users/{user_id}", "svc/api/users.py::read_user"),
        ("svc/api/users.py", "POST", "/users/", "svc/api/users.py::add_user"),
        ("svc/api/billing.py", "PUT", "/billing/charge", "svc/api/billing.py::charge"),
        ("web/src/index.ts", "GET", "/healthz", "<inline>"),
        ("web/src/products/routes.ts", "GET", "/api/products/", "wrap"),
        ("web/src/products/routes.ts", "PATCH", "/api/products/:sku", "web/src/products/controller.ts::ProductController.rename"),
        ("cmd/api/main.go", "GET", "/api/carts/:id", "internal/handlers/cart.go::Handler.GetCart"),
        ("cmd/api/main.go", "DELETE", "/api/carts/:id", "internal/handlers/cart.go::Handler.DropCart"),
        ("jv/src/main/java/InvoiceController.java", "PATCH", "/invoices/{id}/pay", "jv/src/main/java/InvoiceController.java::InvoiceController.pay"),
    },
    "databases": {
        ("svc/repository.py", "connection", None, None, "psycopg"),
        ("svc/repository.py", "operation", "read", "accounts", "psycopg"),
        ("svc/repository.py", "operation", "write", "accounts", "psycopg"),
        ("svc/repository.py", "transaction", "transaction", None, "psycopg"),
        ("web/src/products/model.ts", "model", None, None, "Mongoose"),
        ("web/src/products/controller.ts", "operation", "read", "Product", "Mongoose"),
        ("web/src/products/controller.ts", "operation", "update", "Product", "Mongoose"),
        ("web/src/db.ts", "connection", None, "env", "Mongoose"),
        ("internal/storage/store.go", "connection", None, None, "pgx"),
        ("internal/storage/store.go", "operation", "read", "carts", "pgx"),
        ("jv/src/main/java/Invoice.java", "model", None, None, "JPA"),
        ("jv/src/main/java/InvoiceRepository.java", "repository", None, None, "Spring Data JPA"),
        ("jv/src/main/java/InvoiceController.java", "operation", "read", "Invoice", "Spring Data JPA"),
        ("jv/src/main/java/InvoiceController.java", "operation", "write", "Invoice", "Spring Data JPA"),
    },
    "external_http": {
        ("svc/gateway.py", "client", None, None, None, "unknown"),
        ("svc/gateway.py", "request", "POST", "api.paypal.com", "/v2/payments", "external"),
        ("web/src/products/controller.ts", "request", "POST", "search.example.io", "/reindex", "external"),
        ("internal/handlers/cart.go", "request", "POST", "audit.internal", "/log", "internal"),
        ("jv/src/main/java/TaxClient.java", "client", None, "tax.example.eu", None, "external"),
        ("jv/src/main/java/TaxClient.java", "request", "GET", "tax.example.eu", "/rates/{}", "external"),
    },
    "messaging": {
        ("svc/notify.py", "broker_client", None, "Celery"),
        ("svc/notify.py", "task", None, "Celery"),
        ("svc/api/users.py", "producer", None, "Celery"),
    },
}

#: (category, expected tuple) -> why it is still not found
KNOWN_MISSES: dict = {}
