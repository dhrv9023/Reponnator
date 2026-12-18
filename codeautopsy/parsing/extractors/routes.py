"""
parsing/extractors/routes.py — HTTP routes, their handlers, and how routers are mounted.

Finding subtypes (category ``api_route``)
    ``http_endpoint``   one METHOD + path with its handler reference
    ``viewset``         Django REST Framework ``router.register`` (endpoints are generated at run time)
    ``router_mount``    include_router / register_blueprint / app.use("/x", router) / include()
    ``middleware``      middleware registration

What makes something a route: the *receiver* was traced to a web framework (``app`` <- ``FastAPI()``), or a
framework annotation was imported.  A name like ``get_user`` or ``cache.get("/x")`` is never enough.
When only the shape fits (framework imported in the file, path-like first argument, receiver unknown) the
route is reported with the weaker rule ``ast_shape_only``.

Prefixes: a router object is identified by the constructor call that created it, so mounts in other files
find it.  ``path`` is what is written at the route; ``full_paths`` is what static mounting proves.  A
router nobody mounts keeps ``mount: "not_found"`` — its real URL is unknown and we say so.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Optional

from parsing.extractors.base import Extractor, cover
from parsing.extractors.context import Origin, Text
from parsing.extractors.facts import Annotation, Expr, FileFacts
from parsing.extractors.models import Finding
from parsing.symbols import split_symbol_id

VERBS = {"get", "post", "put", "delete", "patch", "head", "options"}
MAX_MOUNT_DEPTH = 8

_FASTAPI = ("fastapi", "starlette")
_FLASK = ("flask.Flask", "flask.Blueprint", "flask.app.Flask", "quart.Quart", "quart.Blueprint")
_EXPRESS = ("express",)
_KOA = ("@koa/router", "koa-router")
_FASTIFY = ("fastify",)
_SPRING = "org.springframework.web.bind.annotation"
_GIN, _ECHO = "github.com/gin-gonic/gin", "github.com/labstack/echo"
_CHI, _MUX = "github.com/go-chi/chi", "github.com/gorilla/mux"
_DJANGO_URLS = ("django.urls", "django.conf.urls")


def _tech(o: Optional[Origin]) -> Optional[str]:
    if o is None:
        return None
    for tech, prefixes in (("FastAPI", ("fastapi",)), ("Starlette", ("starlette",)), ("Flask", ("flask",)), ("Quart", ("quart",)),
                           ("Express", _EXPRESS), ("Koa", (*_KOA, "koa")), ("Fastify", _FASTIFY)):
        if o.under(*prefixes):
            return tech
    for tech, pkg in (("Gin", _GIN), ("Echo", _ECHO), ("chi", _CHI), ("gorilla/mux", _MUX)):
        if re.match(re.escape(pkg) + r"(/v\d+)?(\.|$)", o.path):
            return tech
    return "net/http" if o.under("net/http") else None


def join_path(*parts: Optional[str]) -> str:
    """Concatenate prefixes the way routers do: exactly one slash between segments."""
    out = ""
    for p in parts:
        if p:
            out = out.rstrip("/") + "/" + p.lstrip("/")
    return out or "/"


@dataclasses.dataclass
class _Mount:
    child: tuple
    parent: Optional[tuple]
    prefix: Optional[str]                # None: prefix exists but is computed at run time
    parent_own: Optional[str] = ""       # prefix the PARENT router was constructed with


class RouteExtractor(Extractor):
    name = "routes"
    version = "1.0"
    coverage = [
        cover("Python", "FastAPI / Starlette", ["@app.<verb>(path)", "@router.<verb>(path)", "@app.api_route(methods=)", "@app.websocket", "APIRouter(prefix=)",
                                                  "add_api_route()", "subclasses of APIRouter", "include_router(router, prefix=) across files", "add_middleware"],
              ["class-based views", "app.mount() sub-applications", "Depends()-based auth"]),
        cover("Python", "Flask / Quart", ["@app.route(path, methods=)", "@app.<verb>", "Blueprint(url_prefix=)", "register_blueprint(url_prefix=)", "add_url_rule"],
              ["MethodView", "Flask-RESTful resources"]),
        cover("Python", "Django", ["path()", "re_path()", "url()", "include('module.urls')", "views.func / Class.as_view()", "DRF router.register"],
              ["HTTP methods of a view (reported as null)", "i18n_patterns", "@action endpoints of viewsets"]),
        cover("JavaScript/TypeScript", "Express / Fastify", ["app.<verb>(path, ...handlers)", "router.route(path).get().post()", "app.use(prefix, router) across files", "app.use(middleware)"],
              ["routes registered in loops or from config objects", "path aliases (@/routes)", "fastify.route({})"]),
        cover("JavaScript/TypeScript", "Koa (@koa/router)", ["router.<verb>(path, handler)", "new Router({prefix})", "app.use(router.routes())"], ["nested routers"]),
        cover("TypeScript", "NestJS", ["@Controller(prefix)", "@Get/@Post/...(path)"], ["setGlobalPrefix", "versioning", "RouterModule"]),
        cover("Java", "Spring MVC / WebFlux", ["@RequestMapping on class and method", "@GetMapping/@PostMapping/@PutMapping/@DeleteMapping/@PatchMapping", "several paths/methods"],
              ["RouterFunction DSL", "server.servlet.context-path", "JAX-RS"]),
        cover("Go", "net/http", ["http.HandleFunc / Handle", "ServeMux", "\"GET /path\" patterns (Go 1.22)"], ["handlers that switch on r.Method"]),
        cover("Go", "Gin / Echo / chi / gorilla-mux", ["<VERB>(path, handler)", "Group(prefix)", "chi Route(prefix, func)", "chi Method verbs", "mux HandleFunc().Methods()"],
              ["chi Mount of another package's router", "mux PathPrefix().Subrouter()"]),
    ]

    def extract(self) -> None:
        self.mounts: list[_Mount] = []
        self.routes: list[tuple[Finding, Optional[tuple], Optional[str]]] = []     # finding, router key, router's own prefix
        for path, f in self.ctx.facts.items():
            self.files_inspected.add(path)
            if f.language == "Python":
                self._python(path, f)
                self._django(path, f)
            elif f.language in ("JavaScript", "TypeScript"):
                self._js(path, f)
                self._nest(path, f)
            elif f.language == "Java":
                self._spring(path, f)
            elif f.language == "Go":
                self._go(path, f)
        self._apply_mounts()

    # ------------------------------------------------------------------ shared
    def _route(self, path: str, start: int, end: int, tech: Optional[str], rule: str, method: Optional[str], url: Text,
               handler: Optional[Expr] = None, handler_symbol: Optional[str] = None, handler_name: Optional[str] = None,
               key: Optional[tuple] = None, own_prefix: Optional[str] = "", symbol: Optional[str] = None, **extra) -> Finding:
        defined_in = None
        if handler is not None:
            handler_symbol = self.ctx.function_ref(handler, path)
            ho = self.ctx.origin(handler, path)
            defined_in = ho.local[0] if ho and ho.local else None      # known file even when Phase 1B has no symbol for it
            handler_name = "<inline>" if handler.kind == "func" else handler.chain or None
        shown = url.value
        if rule != "ast_shape_only" and not url.static:
            rule = "ast_partial"
        resolution = ("partial" if not url.static else "resolved" if handler_symbol or handler_name == "<inline>" else "unresolved")
        fnd = self.add(self.ctx.finding(
            "api_route", "http_endpoint", f"{method or 'ANY'} {shown if shown is not None else '<dynamic>'}", tech, path, start, end,
            "definition", rule, resolution=resolution, symbol=symbol,
            method=method, path=shown, full_paths=[], mount=None, handler=handler_name, handler_symbol=handler_symbol,
            handler_defined_in=split_symbol_id(handler_symbol)[0] if handler_symbol else defined_in, **extra))
        self.link("handled_by", fnd, handler_symbol, fnd, handler=handler_name)
        self.routes.append((fnd, key, own_prefix))
        return fnd

    def _mount(self, path: str, call: Expr, tech: Optional[str], child: Optional[Origin], parent: Optional[Origin], prefix: Optional[Text], label: str,
               child_key: Optional[tuple] = None, parent_key: Optional[tuple] = None) -> None:
        ck = child_key or (child.key if child else None)
        pk = parent_key or (parent.key if parent else None)
        pv = "" if prefix is None else (prefix.value if prefix.static else None)
        self.add(self.ctx.finding("api_route", "router_mount", label, tech, path, call.line, call.end_line, "configured", "ast_import_resolved" if ck else "ast_shape_only",
                                  resolution="resolved" if ck and pv is not None else "partial" if ck else "unresolved",
                                  path=prefix.value if prefix else None, mounted=label, mounted_defined_in=ck[0] if ck else None))
        if ck:
            self.mounts.append(_Mount(ck, pk, pv, self._own_prefix(parent, path)[0]))

    def _middleware(self, path: str, call: Expr, tech: Optional[str], e: Expr, rule: str = "ast_import_resolved") -> None:
        name = e.chain or "<inline>"
        self.add(self.ctx.finding("api_route", "middleware", name, tech, path, call.line, call.end_line, "configured", rule,
                                  handler=name, handler_symbol=self.ctx.function_ref(e, path)))

    def _apply_mounts(self) -> None:
        """Fill ``full_paths`` / ``mount`` once every file's mounts are known."""
        by_child: dict[tuple, list[_Mount]] = {}
        for m in self.mounts:
            by_child.setdefault(m.child, []).append(m)

        def prefixes(key: Optional[tuple], depth: int = 0, seen: tuple = ()) -> list[Optional[str]]:
            if key is None or key not in by_child or key in seen or depth > MAX_MOUNT_DEPTH:
                return [""]
            return [None if None in (up, m.parent_own, m.prefix) else join_path(up, m.parent_own, m.prefix) if (up or m.parent_own or m.prefix) else ""
                    for m in by_child[key] for up in prefixes(m.parent, depth + 1, (*seen, key))]

        for fnd, key, own in self.routes:
            a = fnd.attributes
            kind = a.pop("_router", None)             # "app" | "router" | None (unknown receiver)
            mounted = key in by_child
            a["mount"] = "application" if kind == "app" else "mounted" if mounted else "not_found" if kind == "router" else "unknown"
            if a["path"] is None or fnd.resolution == "partial" or own is None:
                continue
            if a["mount"] in ("application", "mounted"):
                a["full_paths"] = sorted({join_path(p, own, a["path"]) for p in prefixes(key) if p is not None})
            else:                                       # only the part that is certain
                a["known_suffix"] = join_path(own, a["path"])
            fnd.name = f"{a['method'] or 'ANY'} {a['full_paths'][0] if len(a['full_paths']) == 1 else a.get('known_suffix') or a['path'] or '/'}"

    # ------------------------------------------------------------------ FastAPI / Flask
    def _python(self, path: str, f: FileFacts) -> None:
        web = {i.module.split(".")[0] for i in self.ctx.files[path].imports} & {"fastapi", "starlette", "flask", "quart"}
        for a in f.annotations:
            c = a.expr
            if a.target_kind != "function" or c.kind != "call" or c.name not in VERBS | {"route", "api_route", "websocket"}:
                continue
            recv = self.ctx.receiver(c)
            o = self._framework(self.ctx.origin(recv, path))
            url_e = c.args[0] if c.args else c.kwargs.get("path") or c.kwargs.get("rule")
            url = self.ctx.string(url_e, path)
            if o is not None and (o.under(*_FASTAPI) or o.under(*_FLASK)):
                tech, rule = _tech(o), "ast_typed_receiver" if o.how == "type" else "ast_import_resolved"
            elif o is None and web and url.value is not None and (url.value.startswith("/") or url.value == ""):
                tech, rule = None, "ast_shape_only"
            else:
                continue
            sym = self.ctx.symbol_at(path, a.target_line)
            sid = sym.symbol_id if sym else None
            own, kind = self._own_prefix(o, path)
            for m in self._methods(c, path):
                self._route(path, c.line, a.target_end, tech, rule, m, url, handler_symbol=sid, handler_name=a.target_name, symbol=sid,
                            key=o.key if o else None, own_prefix=own, _router=kind)
        for c in f.calls:
            if c.name not in ("include_router", "register_blueprint", "add_url_rule", "add_middleware", "add_api_route"):
                continue
            o = self._framework(self.ctx.origin(self.ctx.receiver(c), path))
            tech = _tech(o)
            if tech is None and not web:
                continue
            if c.name in ("include_router", "register_blueprint") and c.args:
                px = c.kwargs.get("prefix") or c.kwargs.get("url_prefix")
                child = self._framework(self.ctx.origin(c.args[0], path))
                self._mount(path, c, tech or _tech(child), child, o, self.ctx.string(px, path) if px else None, c.args[0].chain or "<expr>")
            elif c.name == "add_middleware" and c.args and tech:
                self._middleware(path, c, tech, c.args[0])
            elif c.name in ("add_url_rule", "add_api_route") and c.args and tech:
                i = 2 if c.name == "add_url_rule" else 1
                view = c.kwargs.get("view_func") or c.kwargs.get("endpoint") or (c.args[i] if len(c.args) > i else None)
                own, kind = self._own_prefix(o, path)
                for m in self._methods(c, path):
                    self._route(path, c.line, c.end_line, tech, "ast_import_resolved", m, self.ctx.string(c.args[0], path), handler=view,
                                key=o.key, own_prefix=own, _router=kind)

    def _framework(self, o: Optional[Origin]) -> Optional[Origin]:
        """An instance of ``class MyRouter(fastapi.APIRouter)`` behaves as an APIRouter: substitute the library base."""
        for _ in range(4):
            d = self.ctx.class_def(o)
            if d is None:
                return o
            base = next((b for b in (self.ctx.type_origin(x, d[0]) for x in d[1].bases) if b), None)
            if base is None:
                return o
            o = dataclasses.replace(base, call=o.call, file=o.file, how=o.how)
        return o

    def _methods(self, c: Expr, path: str) -> list[Optional[str]]:
        if c.name == "websocket":
            return ["WEBSOCKET"]
        if c.name in VERBS:
            return [c.name.upper()]
        ms = c.kwargs.get("methods")
        if ms is None:
            return ["GET"]                              # documented default of Flask route() and FastAPI api_route()
        vals = [self.ctx.string(x, path) for x in ms.args] if ms.kind == "list" else []
        return [v.value.upper() for v in vals if v.static and v.value] if vals and all(v.static for v in vals) else [None]

    def _own_prefix(self, o: Optional[Origin], path: str) -> tuple[Optional[str], Optional[str]]:
        """(prefix given to the router's constructor, "app"|"router"|None); prefix None = computed at run time."""
        if o is None or o.call is None:
            return "", None
        kind = "router" if o.path.split(".")[-1] in ("APIRouter", "Blueprint", "Router") or o.under(*_KOA) else "app"
        e = o.call.kwargs.get("prefix") or o.call.kwargs.get("url_prefix")
        if e is None and o.call.args and o.call.args[0].kind == "dict":
            e = o.call.args[0].get("prefix")
        if e is None:
            return "", kind
        t = self.ctx.string(e, o.file)
        return (t.value if t.static else None), kind

    # ------------------------------------------------------------------ Django
    def _django(self, path: str, f: FileFacts) -> None:
        patterns = [v for t, v, sc in f.assigned if t == "urlpatterns" and sc == 0]
        inside = [(v.start, v.end) for v in patterns]
        key = ("django", path)
        for c in f.calls:
            o = self.ctx.origin(c.callee, path)
            if o is None:
                continue
            if c.name == "register" and o.under("rest_framework.routers") and len(c.args) >= 2:
                t = self.ctx.string(c.args[0], path)
                self.add(self.ctx.finding("api_route", "viewset", t.value or "<dynamic>", "Django REST Framework", path, c.line, c.end_line, "definition",
                                          "ast_import_resolved", resolution="partial", path=t.value, handler=c.args[1].chain,
                                          note="endpoints are generated by the router at run time"))
                continue
            if c.name not in ("path", "re_path", "url") or not o.under(*_DJANGO_URLS) or len(c.args) < 2:
                continue
            if not any(s <= c.start and c.end <= e for s, e in inside):
                continue
            url, view = self.ctx.string(c.args[0], path), c.args[1]
            if view.kind == "call" and view.name == "include":
                target = self.ctx.string(view.args[0], path) if view.args else Text(None, False)
                files = self.ctx.resolver.modules.lookup(target.value) if target.static and target.value else []
                ck = ("django", files[0]) if len(files) == 1 else None
                self._mount(path, c, "Django", None, None, url, target.value or view.args[0].chain if view.args else "<expr>", child_key=ck, parent_key=key)
                continue
            sym = self.ctx.function_ref(view.callee if view.kind == "call" else view, path)
            name = view.chain
            if view.kind == "call" and view.name == "as_view":                     # ProductView.as_view() -> the class
                name = ".".join(view.callee.parts[:-1])
                co = self.ctx.origin(self.ctx.receiver(view), path)
                sym = self.ctx.symbol_named(*co.local) if co and co.local else None
            self._route(path, c.line, c.end_line, "Django", "ast_import_resolved", None, url, handler_symbol=sym, handler_name=name or None,
                        key=key, _router="app", regex=c.name != "path", route_name=self.ctx.string(c.kwargs.get("name"), path).value)

    # ------------------------------------------------------------------ Express / Koa / Fastify
    def _js(self, path: str, f: FileFacts) -> None:
        for c in f.calls:
            if c.callee is None or c.name not in VERBS | {"all", "use"}:
                continue
            recv = self.ctx.receiver(c)
            o = self.ctx.origin(recv, path)
            if o is None or not o.under(*_EXPRESS, *_KOA, *_FASTIFY, "koa"):
                continue
            tech, rule = _tech(o), "ast_typed_receiver" if o.how == "type" else "ast_import_resolved"
            if c.name == "use":
                self._js_use(path, c, o, tech)
                continue
            url_e, handlers, obj = (c.args[0] if c.args else None), c.args[1:], o
            if ".route" in o.path or (recv is not None and recv.base is not None):       # router.route("/x").get(a).post(b)
                b = recv if recv is not None and recv.kind == "call" else recv.base if recv is not None else None
                while b is not None and b.kind == "call" and b.name != "route":
                    b = b.callee.base if b.callee else None
                if b is None or b.kind != "call" or b.name != "route":
                    continue
                url_e, handlers, obj = (b.args[0] if b.args else None), c.args, self.ctx.origin(self.ctx.receiver(b), path)
            if not handlers:
                continue                                  # express: app.get("setting") reads a setting
            url = self.ctx.string(url_e, path)
            if url.value is None and url_e is not None and url_e.kind in ("list", "func", "other") and not url.env:
                url = Text(None, False)
            own, kind = self._own_prefix(obj, path)
            h = handlers[-1]
            self._route(path, c.line, c.end_line, tech, rule, None if c.name == "all" else c.name.upper(), url, handler=h,
                        key=obj.key if obj else None, own_prefix=own, _router=kind,
                        middleware=[x.chain or "<inline>" for x in handlers[:-1]])

    def _js_use(self, path: str, c: Expr, o: Origin, tech: Optional[str]) -> None:
        args = list(c.args)
        prefix = None
        if args and args[0].kind in ("str", "tmpl"):
            prefix = self.ctx.string(args.pop(0), path)
        for a in args:
            ao = self.ctx.origin(a, path)
            if ao is not None and ao.under(*_KOA) and ao.path.endswith((".routes", ".allowedMethods")):
                if ao.path.endswith(".routes") and a.kind == "call":
                    self._mount(path, c, tech, self.ctx.origin(self.ctx.receiver(a), path), o, prefix, a.chain)
            elif ao is not None and ao.call is not None and (ao.path in ("express.Router", "express") or ao.under(*_KOA)):
                self._mount(path, c, tech, ao, o, prefix, a.chain or "<expr>")
            elif ao is None and prefix is not None and a.kind == "name":
                self._mount(path, c, tech, None, o, prefix, a.chain)          # may be a router we cannot see: keep it unresolved
            else:
                self._middleware(path, c, tech, a)

    # ------------------------------------------------------------------ NestJS
    def _nest(self, path: str, f: FileFacts) -> None:
        ctrl: dict[str, Text] = {}
        for a in f.annotations:
            o = self.ctx.origin(a.expr, path)
            if a.target_kind == "class" and o and o.under("@nestjs/common.Controller"):
                e = a.expr.args[0] if a.expr.kind == "call" and a.expr.args else None
                if e is not None and e.kind == "dict":
                    e = e.get("path")
                ctrl[a.target_name] = self.ctx.string(e, path) if e is not None else Text("", True)
        for a in f.annotations:
            if a.target_kind != "function" or a.cls not in ctrl or a.expr.kind != "call":
                continue
            o = self.ctx.origin(a.expr, path)
            verb = (o.after("@nestjs/common") or "").lower() if o else ""
            if verb not in VERBS | {"all"}:
                continue
            url = self.ctx.string(a.expr.args[0], path) if a.expr.args else Text("", True)
            self._annotated(path, a, "NestJS", None if verb == "all" else verb.upper(), ctrl[a.cls], url)

    def _annotated(self, path: str, a: Annotation, tech: str, method: Optional[str], prefix: Text, url: Text, rule: str = "ast_annotation") -> None:
        sym = self.ctx.symbol_at(path, a.target_line)
        sid = sym.symbol_id if sym else None
        self._route(path, a.expr.line, a.target_end, tech, rule, method, url, handler_symbol=sid, handler_name=f"{a.cls}.{a.target_name}", symbol=sid,
                    own_prefix=prefix.value if prefix.static else None, _router="app", controller=a.cls)

    # ------------------------------------------------------------------ Spring
    def _spring(self, path: str, f: FileFacts) -> None:
        ctrl: dict[str, list[Text]] = {}
        stereo: set[str] = set()
        feign = {a.target_name for a in f.annotations if a.target_kind == "class" and a.expr.name == "FeignClient"}
        for a in f.annotations:
            if a.target_kind != "class":
                continue
            o = self.ctx.origin(a.expr, path)
            if a.expr.name in ("RestController", "Controller") and o and o.under(_SPRING, "org.springframework.stereotype"):
                stereo.add(a.target_name)
            if a.expr.name == "RequestMapping" and o and o.under(_SPRING):
                ctrl[a.target_name] = self._spring_paths(a.expr, path)
        for a in f.annotations:
            o = self.ctx.origin(a.expr, path)
            if a.target_kind != "function" or not a.expr.name.endswith("Mapping") or o is None or not o.under(_SPRING) or a.cls in feign:
                continue                                  # @GetMapping inside @FeignClient describes an OUTGOING call
            verb = a.expr.name.removesuffix("Mapping").lower()
            if verb == "request":
                m = a.expr.kwargs.get("method")
                methods = [x.name for x in (m.args if m and m.kind == "list" else [m] if m else [])] or [None]
            elif verb in VERBS:
                methods = [verb.upper()]
            else:
                continue
            for px in ctrl.get(a.cls, [Text("", True)]):
                for url in self._spring_paths(a.expr, path):
                    for m in methods:
                        self._annotated(path, a, "Spring", m, px, url, "ast_annotation" if a.cls in stereo else "ast_shape_only")

    def _spring_paths(self, e: Expr, path: str) -> list[Text]:
        v = e.args[0] if e.args else e.kwargs.get("value") or e.kwargs.get("path")
        if v is None:
            return [Text("", True)]
        return [self.ctx.string(x, path) for x in (v.args if v.kind == "list" else [v])]

    # ------------------------------------------------------------------ Go
    def _go(self, path: str, f: FileFacts) -> None:
        blocks = []                                        # chi: r.Route("/x", func(r chi.Router) {...}) and r.Group(func...)
        for c in f.calls:
            if c.name in ("Route", "Group") and c.args and c.args[-1].kind == "func":
                blocks.append((c.args[-1].start, c.args[-1].end, self.ctx.string(c.args[0], path) if c.name == "Route" else Text("", True), c))
        for c in f.calls:
            if c.callee is None or c.flavour:
                continue
            o = self.ctx.origin(self.ctx.receiver(c), path)
            tech = _tech(o)
            if tech is None or o is None:
                continue
            rule = "ast_typed_receiver" if o.how == "type" else "ast_import_resolved"
            if c.name == "Use":
                for a in c.args:
                    self._middleware(path, c, tech, a, rule)
                continue
            method, url_i, handler = None, 0, c.args[-1] if c.args else None
            if tech == "net/http":
                if c.name not in ("HandleFunc", "Handle") or len(c.args) < 2 or not (o.path == "net/http" or "ServeMux" in o.path):
                    continue
            elif tech == "gorilla/mux":
                if c.name not in ("HandleFunc", "Handle") or len(c.args) < 2:
                    continue
            elif c.name.lower() in VERBS | {"any", "all"}:
                method = c.name.upper() if c.name.lower() in VERBS else None
            elif c.name in ("Handle", "Add", "Method", "MethodFunc") and len(c.args) >= 3:
                method, url_i = self.ctx.string(c.args[0], path).value, 1
            else:
                continue
            if len(c.args) < 2 or handler is None:
                continue
            url = self.ctx.string(c.args[url_i], path)
            if tech == "Echo":
                handler = c.args[url_i + 1]               # echo: e.GET(path, handler, middleware...)
            if tech == "net/http" and url.static and url.value and re.match(r"^[A-Z]+ /", url.value):
                method, p = url.value.split(" ", 1)
                url = Text(p, True)
            if tech == "gorilla/mux":
                outer = next((x for x in f.calls if x.name == "Methods" and x.callee and x.callee.base is c), None)
                method = self.ctx.string(outer.args[0], path).value if outer and len(outer.args) == 1 else None
            if handler.kind == "call" and handler.args and handler.name in ("HandlerFunc", "WrapF", "WrapH"):
                handler = handler.args[0]
            prefix, root = self._go_prefix(path, c, o, blocks)
            self._route(path, c.line, c.end_line, tech, rule, method, url, handler=handler, own_prefix=prefix, _router="app" if root else None)

    def _go_prefix(self, path: str, c: Expr, o: Origin, blocks: list) -> tuple[Optional[str], bool]:
        """Prefix from Group()/Route() nesting, and whether the chain reached a router created in view."""
        parts: list[Text] = []
        file, cur = path, o
        for _ in range(MAX_MOUNT_DEPTH):
            if cur is None or cur.call is None or cur.call.name != "Group" or not cur.call.args or cur.call.args[0].kind == "func":
                break
            parts.insert(0, self.ctx.string(cur.call.args[0], cur.file))
            file, cur = cur.file, self.ctx.origin(self.ctx.receiver(cur.call), cur.file)
        outer = sorted((b for b in blocks if b[0] <= c.start and c.end <= b[1]), key=lambda b: b[0])
        root = cur is not None and cur.call is not None
        if outer and not root:
            top = self.ctx.origin(self.ctx.receiver(outer[0][3]), path)
            root = top is not None and top.call is not None
        texts = [b[2] for b in outer] + parts
        return (None if any(not t.static for t in texts) else join_path(*[t.value for t in texts]) if texts else ""), root or (o.path == "net/http")
