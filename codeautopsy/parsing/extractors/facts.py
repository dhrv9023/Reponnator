"""
parsing/extractors/facts.py — one syntax-tree walk per file, shared by every source extractor.

Why a separate layer: the Phase 1B ``ParsedFile`` keeps what call-graph resolution needs, but not
call ARGUMENTS, decorator arguments, JS default-import names, Go import aliases or declared
types — exactly what "is this ``app.get('/x')`` a route or a dict lookup?" depends on.  Instead of
letting each extractor re-parse files with its own queries, this module turns a file into
:class:`FileFacts` once; extractors then only match over plain Python objects.

Everything is normalised to one small expression type, :class:`Expr`, so extractors are mostly
language-neutral.  Languages: Python, JavaScript, TypeScript/TSX, Java, Go, Rust.

Only syntax is read.  Nothing is imported, evaluated or executed.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Iterator, Optional

import tree_sitter_languages

MAX_EXPR_DEPTH = 25          # nested expressions beyond this become Expr("other")
MAX_NODES = 400_000          # per file; pathological/minified input is cut off (and reported)


@dataclasses.dataclass(eq=False)
class Expr:
    """A normalised expression.

    ``str``    ``value`` is the literal text
    ``tmpl``   ``value`` has ``{}`` where a run-time value goes (f-string, template, concatenation)
    ``name``   ``parts``: ``a.b["c"].d`` -> ``["a", "b", "[c]", "d"]``; ``base`` is set when the chain
               starts at a call or literal (``f().x`` -> base=<f()>, parts=["x"])
    ``call``   ``callee`` (a name Expr), ``args``, ``kwargs``.  ``new X()``, Rust macros and Go composite
               literals are calls too (see ``flavour``)
    ``list`` / ``dict``   ``args`` / ``pairs``
    ``func``   an inline function; its byte range is ``start``..``end``
    ``num`` ``bool`` ``null`` ``other``
    """
    kind: str
    line: int = 0
    end_line: int = 0
    start: int = 0
    end: int = 0
    value: str = ""
    parts: list[str] = dataclasses.field(default_factory=list)
    base: Optional["Expr"] = None
    callee: Optional["Expr"] = None
    args: list["Expr"] = dataclasses.field(default_factory=list)
    kwargs: dict[str, "Expr"] = dataclasses.field(default_factory=dict)
    pairs: list[tuple[str, "Expr"]] = dataclasses.field(default_factory=list)
    scope: int = 0                       # index into FileFacts.scopes
    flavour: str = ""                    # calls: "new" | "macro" | "composite"; tmpl/str: "concat" (args = operands)

    @property
    def name(self) -> str:
        """Last identifier of a name, or of a call's callee."""
        e = self.callee if self.kind == "call" and self.callee is not None else self
        return e.parts[-1] if e.parts else ""

    @property
    def chain(self) -> str:
        e = self.callee if self.kind == "call" and self.callee is not None else self
        return ".".join(e.parts)

    def get(self, key: str) -> Optional["Expr"]:
        """Value for ``key`` in a dict literal."""
        return next((v for k, v in self.pairs if k == key), None)


@dataclasses.dataclass
class Scope:
    parent: int                          # -1 for the module scope
    start: int
    end: int
    name: str = ""
    cls: str = ""
    types: dict[str, str] = dataclasses.field(default_factory=dict)          # declared param/local types
    values: dict[str, list[Expr]] = dataclasses.field(default_factory=dict)  # every value bound to a name
    returns: list[Expr] = dataclasses.field(default_factory=list)            # every returned / yielded value


@dataclasses.dataclass
class Annotation:
    """A decorator / Java annotation, attached to what it decorates."""
    expr: Expr                           # a call Expr, or a name Expr when written without arguments
    target_kind: str                     # function | class
    target_name: str
    target_line: int
    target_end: int
    cls: str = ""                        # enclosing class of a decorated method


@dataclasses.dataclass
class ClassFact:
    name: str
    bases: list[str]
    line: int
    end_line: int
    body: dict[str, Expr] = dataclasses.field(default_factory=dict)          # class-level ``x = <expr>``
    fields: dict[str, str] = dataclasses.field(default_factory=dict)         # field -> declared type
    embeds: list[str] = dataclasses.field(default_factory=list)              # Go embedded structs
    kwargs: dict[str, Expr] = dataclasses.field(default_factory=dict)        # class X(Base, table=True)


@dataclasses.dataclass
class FileFacts:
    path: str
    language: str
    calls: list[Expr] = dataclasses.field(default_factory=list)
    annotations: list[Annotation] = dataclasses.field(default_factory=list)
    classes: list[ClassFact] = dataclasses.field(default_factory=list)
    scopes: list[Scope] = dataclasses.field(default_factory=list)
    #: local name -> (module, member | None).  Python bindings come from Phase 1B instead (context.py).
    imports: dict[str, tuple[str, Optional[str]]] = dataclasses.field(default_factory=dict)
    exports: dict[str, Expr] = dataclasses.field(default_factory=dict)       # JS: exported name | "default" -> value
    assigned: list[tuple[str, Expr, int]] = dataclasses.field(default_factory=list)   # (dotted target, value, scope)
    truncated: bool = False


def iter_scopes(f: FileFacts, scope: int) -> Iterator[Scope]:
    """``scope`` and its ancestors, innermost first (lexical lookup order)."""
    while scope >= 0:
        s = f.scopes[scope]
        yield s
        scope = s.parent


def unquote(s: str) -> str:
    s = s.strip()
    return s[1:-1] if len(s) >= 2 and s[0] in "\"'`" and s[-1] == s[0] else s


class _Walker:
    """Base walker: explicit stack (no recursion limit issues), memoised expression conversion."""

    grammar = ""
    call_types: frozenset = frozenset()
    func_types: frozenset = frozenset()

    def __init__(self, path: str, language: str, source: bytes):
        self.src = source
        self.f = FileFacts(path=path, language=language)
        self.memo: dict[tuple[int, int, str], Expr] = {}
        self.scope = 0

    # ---- helpers
    def t(self, n) -> str:
        return self.src[n.start_byte:n.end_byte].decode("utf-8", errors="replace") if n is not None else ""

    def mk(self, n, kind: str, **kw) -> Expr:
        return Expr(kind, n.start_point[0] + 1, n.end_point[0] + 1, n.start_byte, n.end_byte, scope=self.scope, **kw)

    def run(self) -> FileFacts:
        tree = tree_sitter_languages.get_parser(self.grammar).parse(self.src)
        self.f.scopes.append(Scope(-1, 0, len(self.src)))
        stack = [(tree.root_node, 0, "")]
        seen = 0
        while stack:
            n, scope, cls = stack.pop()
            seen += 1
            if seen > MAX_NODES:
                self.f.truncated = True
                break
            self.scope = scope
            if n.type in self.func_types:
                name = self.func_name(n)
                self.f.scopes.append(Scope(scope, n.start_byte, n.end_byte, name, cls, self.param_types(n)))
                scope = self.scope = len(self.f.scopes) - 1
            cls = self.visit(n, cls) or cls
            if n.type in ("return_statement", "yield", "yield_expression") and scope and n.named_children:
                v = n.named_children[0]
                self.f.scopes[scope].returns.append(self.expr(v.named_children[0] if v.type == "expression_list" and v.named_children else v))
            if n.type in self.call_types:
                self.f.calls.append(self.expr(n))
            stack.extend((c, scope, cls) for c in reversed(n.children))
        self.f.calls.sort(key=lambda c: (c.start, -c.end))
        return self.f

    def bind(self, target: str, value: Expr) -> None:
        if target:
            self.f.scopes[self.scope].values.setdefault(target, []).append(value)
            self.f.assigned.append((target, value, self.scope))

    def declare(self, name: str, type_text: str) -> None:
        if name and type_text:
            self.f.scopes[self.scope].types[name] = type_text

    def func_name(self, n) -> str:
        return self.t(n.child_by_field_name("name"))

    def param_types(self, n) -> dict[str, str]:
        return {}

    def visit(self, n, cls: str) -> Optional[str]:
        """Record imports/bindings/classes; return a class name when ``n`` opens one."""
        return None

    def expr(self, n, depth: int = 0) -> Expr:
        if n is None:
            return Expr("other")
        if depth > MAX_EXPR_DEPTH:
            return self.mk(n, "other")
        key = (n.start_byte, n.end_byte, n.type)
        if key not in self.memo:
            self.memo[key] = self.convert(n, depth)
        return self.memo[key]

    def convert(self, n, d: int) -> Expr:
        raise NotImplementedError

    def join(self, n, left: Expr, right: Expr) -> Expr:
        """String concatenation; unknown operands become ``{}`` (only if a string is involved)."""
        if not ({left.kind, right.kind} & {"str", "tmpl"}):
            return self.mk(n, "other")
        txt = "".join(x.value if x.kind in ("str", "tmpl") else "{}" for x in (left, right))
        return self.mk(n, "str" if left.kind == right.kind == "str" else "tmpl", value=txt, args=[left, right], flavour="concat")

    def member(self, n, obj: Expr, part: str) -> Expr:
        if obj.kind == "name":
            return self.mk(n, "name", parts=[*obj.parts, part], base=obj.base)
        return self.mk(n, "name", parts=[part], base=obj)


# ===========================================================================
# Python
# ===========================================================================

class PythonWalker(_Walker):
    grammar = "python"
    call_types = frozenset({"call"})
    func_types = frozenset({"function_definition", "lambda"})

    def param_types(self, n) -> dict[str, str]:
        out = {}
        params = n.child_by_field_name("parameters")
        for p in (params.named_children if params is not None else []):
            if p.type in ("typed_parameter", "typed_default_parameter"):
                name = p.child_by_field_name("name") or (p.named_children[0] if p.named_children else None)
                out[self.t(name)] = self.t(p.child_by_field_name("type"))
        return out

    def visit(self, n, cls):
        if n.type == "assignment":
            left, right, ty = (n.child_by_field_name(x) for x in ("left", "right", "type"))
            target = self._target(left)
            if ty is not None and not (cls and self.scope == 0):
                self.declare(target, self.t(ty))
            if cls and self.scope == 0:
                return None                     # class attribute (kept in ClassFact.body), not a module variable
            if target and right is not None:
                self.bind(target, self.expr(right))
        elif n.type == "as_pattern" and n.parent is not None and n.parent.type == "with_item":
            alias = n.child_by_field_name("alias")
            if alias is not None and alias.named_children and alias.named_children[0].type == "identifier":
                self.bind(self.t(alias.named_children[0]), self.expr(n.named_children[0]))
        elif n.type == "class_definition":
            return self._class(n)
        elif n.type == "decorated_definition":
            d = n.child_by_field_name("definition")
            if d is not None:
                for dec in (c for c in n.children if c.type == "decorator" and c.named_children):
                    self.f.annotations.append(Annotation(
                        self.expr(dec.named_children[0]), "class" if d.type == "class_definition" else "function",
                        self.t(d.child_by_field_name("name")), d.start_point[0] + 1, d.end_point[0] + 1, cls))
        return None

    def _class(self, n) -> str:
        fact = ClassFact(self.t(n.child_by_field_name("name")), [], n.start_point[0] + 1, n.end_point[0] + 1)
        supers, body = n.child_by_field_name("superclasses"), n.child_by_field_name("body")
        for b in (supers.named_children if supers is not None else []):
            if b.type == "keyword_argument":
                fact.kwargs[self.t(b.child_by_field_name("name"))] = self.expr(b.child_by_field_name("value"))
            else:
                fact.bases.append(self.t(b))
        for st in (body.named_children if body is not None else []):
            a = st.named_children[0] if st.type == "expression_statement" and st.named_children else None
            if a is not None and a.type == "assignment":
                key = self.t(a.child_by_field_name("left"))
                if a.child_by_field_name("type") is not None:
                    fact.fields[key] = self.t(a.child_by_field_name("type"))
                if a.child_by_field_name("right") is not None:
                    fact.body[key] = self.expr(a.child_by_field_name("right"))
        self.f.classes.append(fact)
        return fact.name

    def _target(self, n) -> str:
        if n is None:
            return ""
        if n.type == "identifier":
            return self.t(n)
        if n.type in ("attribute", "subscript"):
            e = self.expr(n)
            return ".".join(e.parts) if e.kind == "name" and e.base is None else ""
        return ""

    def convert(self, n, d):
        ty = n.type
        if ty == "identifier":
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "attribute":
            return self.member(n, self.expr(n.child_by_field_name("object"), d + 1), self.t(n.child_by_field_name("attribute")))
        if ty == "subscript":
            key = self.expr(n.child_by_field_name("subscript"), d + 1)
            return self.member(n, self.expr(n.child_by_field_name("value"), d + 1), f"[{key.value if key.kind == 'str' else ''}]")
        if ty == "call":
            e = self.mk(n, "call", callee=self.expr(n.child_by_field_name("function"), d + 1))
            args = n.child_by_field_name("arguments")
            for a in (args.named_children if args is not None and args.type == "argument_list" else []):
                if a.type == "keyword_argument":
                    e.kwargs[self.t(a.child_by_field_name("name"))] = self.expr(a.child_by_field_name("value"), d + 1)
                elif a.type != "comment":
                    e.args.append(self.expr(a, d + 1))
            return e
        if ty == "string":
            txt, dyn = "", False
            for c in n.children:
                if c.type == "string_content":
                    txt += self.t(c)
                elif c.type == "interpolation":
                    txt, dyn = txt + "{}", True
            return self.mk(n, "tmpl" if dyn else "str", value=txt,
                           args=[self.expr(c.named_children[0], d + 1) for c in n.children if c.type == "interpolation" and c.named_children])
        if ty == "concatenated_string":
            parts = [self.expr(c, d + 1) for c in n.named_children]
            return self.mk(n, "tmpl" if any(p.kind == "tmpl" for p in parts) else "str", value="".join(p.value for p in parts))
        if ty == "binary_operator":
            op = self.t(n.child_by_field_name("operator"))
            left, right = (self.expr(n.child_by_field_name(x), d + 1) for x in ("left", "right"))
            if op == "+":
                return self.join(n, left, right)
            if op == "%" and left.kind in ("str", "tmpl"):
                return self.mk(n, "tmpl", value=re.sub(r"%(\(\w+\))?[sdrif]", "{}", left.value))
            return self.mk(n, "other")
        if ty in ("list", "tuple", "set"):
            return self.mk(n, "list", args=[self.expr(c, d + 1) for c in n.named_children if c.type != "comment"])
        if ty == "dictionary":
            out = self.mk(n, "dict")
            for p in n.named_children:
                if p.type == "pair":
                    k = self.expr(p.child_by_field_name("key"), d + 1)
                    out.pairs.append((k.value if k.kind == "str" else "", self.expr(p.child_by_field_name("value"), d + 1)))
            return out
        if ty in ("await", "parenthesized_expression", "as_pattern") and n.named_children:
            return self.expr(n.named_children[0], d + 1)
        if ty == "lambda":
            return self.mk(n, "func")
        kind = {"integer": "num", "float": "num", "true": "bool", "false": "bool", "none": "null"}.get(ty, "other")
        return self.mk(n, kind, value=self.t(n) if kind != "other" else "")


# ===========================================================================
# JavaScript / TypeScript
# ===========================================================================

class JsWalker(_Walker):
    grammar = "javascript"
    call_types = frozenset({"call_expression", "new_expression"})
    func_types = frozenset({"function_declaration", "function", "function_expression", "arrow_function", "method_definition",
                            "generator_function_declaration"})

    def func_name(self, n) -> str:
        name = self.t(n.child_by_field_name("name"))
        if not name and n.parent is not None and n.parent.type == "variable_declarator":
            name = self.t(n.parent.child_by_field_name("name"))
        return name

    def _type(self, n) -> str:
        return self.t(n.child_by_field_name("type")).lstrip(": ").strip()

    def param_types(self, n) -> dict[str, str]:
        params = n.child_by_field_name("parameters")
        return {self.t(p.child_by_field_name("pattern")): self._type(p)
                for p in (params.named_children if params is not None else []) if p.child_by_field_name("type") is not None}

    def visit(self, n, cls):
        ty = n.type
        if ty == "import_statement":
            self._import(n)
        elif ty == "variable_declarator":
            self._declarator(n)
        elif ty == "assignment_expression":
            left, v = self.expr(n.child_by_field_name("left")), self.expr(n.child_by_field_name("right"))
            if left.kind == "name" and left.base is None:
                if left.chain == "module.exports":
                    self.f.exports["default"] = v
                    self.f.exports.update(dict(v.pairs))
                elif left.parts[0] == "exports" or left.parts[:2] == ["module", "exports"]:
                    self.f.exports[left.parts[-1]] = v
                else:
                    self.bind(left.chain, v)
        elif ty == "export_statement":
            self._export(n)
        elif ty in ("class_declaration", "abstract_class_declaration"):
            return self._class(n)
        return None

    def _import(self, n) -> None:
        mod = unquote(self.t(n.child_by_field_name("source")))
        for clause in (c for c in n.children if c.type == "import_clause"):
            for c in clause.named_children:
                if c.type == "identifier":
                    self.f.imports[self.t(c)] = (mod, "default")
                elif c.type == "namespace_import" and c.named_children:
                    self.f.imports[self.t(c.named_children[-1])] = (mod, None)
                elif c.type == "named_imports":
                    for s in (s for s in c.named_children if s.type == "import_specifier"):
                        nm = self.t(s.child_by_field_name("name"))
                        self.f.imports[self.t(s.child_by_field_name("alias")) or nm] = (mod, nm)

    def _declarator(self, n) -> None:
        name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
        if n.child_by_field_name("type") is not None:
            self.declare(self.t(name), self._type(n))
        if name is None or value is None:
            return
        v = self.expr(value)
        req = v.args[0].value if v.kind == "call" and v.chain == "require" and v.args and v.args[0].kind == "str" else None
        if name.type == "identifier":
            if req is not None:
                self.f.imports[self.t(name)] = (req, "default")
            else:
                self.bind(self.t(name), v)
            if n.parent is not None and n.parent.parent is not None and n.parent.parent.type == "export_statement":
                self.f.exports[self.t(name)] = self.mk(name, "name", parts=[self.t(name)])
        elif name.type == "object_pattern":
            for c in name.named_children:
                if c.type == "shorthand_property_identifier_pattern":
                    prop = local = self.t(c)
                elif c.type == "pair_pattern":
                    prop, local = self.t(c.child_by_field_name("key")), self.t(c.child_by_field_name("value"))
                else:
                    continue
                if req is not None:
                    self.f.imports[local] = (req, prop)
                else:
                    self.bind(local, self.member(c, v, prop))

    def _export(self, n) -> None:
        if n.child_by_field_name("value") is not None:
            self.f.exports["default"] = self.expr(n.child_by_field_name("value"))
        decl = n.child_by_field_name("declaration")
        if decl is not None and decl.child_by_field_name("name") is not None:
            nm = self.mk(decl, "name", parts=[self.t(decl.child_by_field_name("name"))])
            self.f.exports[nm.parts[0]] = nm
            if any(c.type == "default" for c in n.children):
                self.f.exports["default"] = nm
        for spec in (s for c in n.children if c.type == "export_clause" for s in c.named_children):
            nm = self.t(spec.child_by_field_name("name"))
            self.f.exports[self.t(spec.child_by_field_name("alias")) or nm] = self.mk(spec, "name", parts=[nm])

    def _class(self, n) -> str:
        name = self.t(n.child_by_field_name("name"))
        fact = ClassFact(name, [], n.start_point[0] + 1, n.end_point[0] + 1)
        for h in (c for c in n.children if c.type == "class_heritage"):
            m = re.search(r"extends\s+([\w.$]+)", self.t(h))
            fact.bases = [m.group(1)] if m else []
        decs = [c for c in n.children if c.type == "decorator"]
        if n.parent is not None and n.parent.type == "export_statement":
            decs += [c for c in n.parent.children if c.type == "decorator"]
        for dec in decs:
            self._annotate(dec, "class", name, n, "")
        pending: list = []
        body = n.child_by_field_name("body")
        for m in (body.named_children if body is not None else []):
            if m.type == "decorator":
                pending.append(m)
                continue
            mname = self.t(m.child_by_field_name("name"))
            if m.type in ("public_field_definition", "field_definition"):
                if m.child_by_field_name("type") is not None:
                    fact.fields[mname] = self._type(m)
                if m.child_by_field_name("value") is not None:
                    fact.body[mname] = self.expr(m.child_by_field_name("value"))
            elif m.type == "method_definition":
                for dec in pending + [c for c in m.children if c.type == "decorator"]:
                    self._annotate(dec, "function", mname, m, name)
                params = m.child_by_field_name("parameters")
                for p in (params.named_children if mname == "constructor" and params is not None else []):
                    # constructor(private http: HttpService) declares this.http
                    if p.child_by_field_name("type") is not None and any(c.type in ("accessibility_modifier", "readonly") for c in p.children):
                        fact.fields[self.t(p.child_by_field_name("pattern"))] = self._type(p)
            pending = []
        self.f.classes.append(fact)
        return name

    def _annotate(self, dec, kind, name, target, cls) -> None:
        if dec.named_children:
            self.f.annotations.append(Annotation(self.expr(dec.named_children[0]), kind, name,
                                                 target.start_point[0] + 1, target.end_point[0] + 1, cls))

    def convert(self, n, d):
        ty = n.type
        if ty in ("identifier", "property_identifier", "shorthand_property_identifier", "this", "type_identifier"):
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "member_expression":
            return self.member(n, self.expr(n.child_by_field_name("object"), d + 1), self.t(n.child_by_field_name("property")))
        if ty == "subscript_expression":
            k = self.expr(n.child_by_field_name("index"), d + 1)
            return self.member(n, self.expr(n.child_by_field_name("object"), d + 1), f"[{k.value if k.kind == 'str' else ''}]")
        if ty in ("call_expression", "new_expression"):
            new = ty == "new_expression"
            e = self.mk(n, "call", flavour="new" if new else "",
                        callee=self.expr(n.child_by_field_name("constructor" if new else "function"), d + 1))
            args = n.child_by_field_name("arguments")
            if args is not None and args.type == "arguments":
                e.args = [self.expr(a, d + 1) for a in args.named_children if a.type != "comment"]
            elif args is not None:
                e.args = [self.expr(args, d + 1)]                         # tagged template: sql`...`
            return e
        if ty == "string":
            return self.mk(n, "str", value=unquote(self.t(n)))
        if ty == "template_string":
            subs = [c for c in n.children if c.type == "template_substitution"]
            txt, pos = "", n.start_byte + 1
            for c in subs:
                txt += self.src[pos:c.start_byte].decode("utf-8", errors="replace") + "{}"
                pos = c.end_byte
            txt += self.src[pos:n.end_byte - 1].decode("utf-8", errors="replace")
            return self.mk(n, "tmpl" if subs else "str", value=txt,
                           args=[self.expr(c.named_children[0], d + 1) for c in subs if c.named_children])
        if ty == "binary_expression":
            op = self.t(n.child_by_field_name("operator"))
            left, right = (self.expr(n.child_by_field_name(x), d + 1) for x in ("left", "right"))
            if op in ("||", "??"):                                       # process.env.X || "default"
                return self.mk(n, "other", args=[left, right], value="or")
            return self.join(n, left, right) if op == "+" else self.mk(n, "other")
        if ty == "array":
            return self.mk(n, "list", args=[self.expr(c, d + 1) for c in n.named_children if c.type != "comment"])
        if ty == "object":
            out = self.mk(n, "dict")
            for p in n.named_children:
                if p.type == "pair":
                    out.pairs.append((unquote(self.t(p.child_by_field_name("key"))), self.expr(p.child_by_field_name("value"), d + 1)))
                elif p.type == "shorthand_property_identifier":
                    out.pairs.append((self.t(p), self.expr(p, d + 1)))
            return out
        if ty in ("await_expression", "parenthesized_expression", "as_expression", "non_null_expression", "satisfies_expression") and n.named_children:
            return self.expr(n.named_children[0], d + 1)
        if ty in self.func_types:
            return self.mk(n, "func")
        kind = {"number": "num", "true": "bool", "false": "bool", "null": "null", "undefined": "null"}.get(ty, "other")
        return self.mk(n, kind, value=self.t(n) if kind != "other" else "")


class TsWalker(JsWalker):
    grammar = "typescript"


class TsxWalker(JsWalker):
    grammar = "tsx"


# ===========================================================================
# Java
# ===========================================================================

class JavaWalker(_Walker):
    grammar = "java"
    call_types = frozenset({"method_invocation", "object_creation_expression"})
    func_types = frozenset({"method_declaration", "constructor_declaration", "lambda_expression"})

    def param_types(self, n) -> dict[str, str]:
        ps = n.child_by_field_name("parameters")
        return {self.t(p.child_by_field_name("name")): self.t(p.child_by_field_name("type"))
                for p in (ps.named_children if ps is not None else []) if p.type == "formal_parameter"}

    def visit(self, n, cls):
        ty = n.type
        if ty == "import_declaration" and n.named_children:
            full = self.t(n.named_children[0])
            if self.t(n).rstrip("; ").endswith("*"):
                self.f.imports[f"*{full}"] = (full, "*")
            elif "." in full:
                mod, name = full.rsplit(".", 1)
                self.f.imports[name] = (mod, name)
        elif ty in ("class_declaration", "interface_declaration", "record_declaration"):
            return self._class(n)
        elif ty == "method_declaration":
            self._annotate(n, "function", self.t(n.child_by_field_name("name")), cls)
        elif ty == "local_variable_declaration":
            for dcl in (c for c in n.children if c.type == "variable_declarator"):
                key = self.t(dcl.child_by_field_name("name"))
                if self.t(n.child_by_field_name("type")) != "var":
                    self.declare(key, self.t(n.child_by_field_name("type")))
                if dcl.child_by_field_name("value") is not None:
                    self.bind(key, self.expr(dcl.child_by_field_name("value")))
        return None

    def _class(self, n) -> str:
        fact = ClassFact(self.t(n.child_by_field_name("name")), [], n.start_point[0] + 1, n.end_point[0] + 1)
        for c in n.children:
            if c.type in ("superclass", "extends_interfaces", "super_interfaces") and c.named_children:
                inner = c.named_children[0]
                fact.bases += [self.t(x) for x in (inner.named_children if inner.type == "type_list" else [inner])]
        body = n.child_by_field_name("body")
        for m in (body.named_children if body is not None else []):
            if m.type in ("field_declaration", "constant_declaration"):
                for dcl in (c for c in m.children if c.type == "variable_declarator"):
                    key = self.t(dcl.child_by_field_name("name"))
                    fact.fields[key] = self.t(m.child_by_field_name("type"))
                    if dcl.child_by_field_name("value") is not None:
                        fact.body[key] = self.expr(dcl.child_by_field_name("value"))
        self.f.classes.append(fact)
        self._annotate(n, "class", fact.name, "")
        return fact.name

    def _annotate(self, n, kind, name, cls) -> None:
        name_node = n.child_by_field_name("name")
        for mods in (c for c in n.children if c.type == "modifiers"):
            for a in (c for c in mods.children if c.type in ("annotation", "marker_annotation")):
                e = self.mk(a, "call", callee=self.mk(a, "name", parts=self.t(a.child_by_field_name("name")).split(".")))
                args = a.child_by_field_name("arguments")
                for x in (args.named_children if args is not None else []):
                    if x.type == "element_value_pair":
                        e.kwargs[self.t(x.child_by_field_name("key"))] = self.expr(x.child_by_field_name("value"))
                    else:
                        e.args.append(self.expr(x))
                self.f.annotations.append(Annotation(e, kind, name, name_node.start_point[0] + 1, n.end_point[0] + 1, cls))

    def convert(self, n, d):
        ty = n.type
        if ty in ("identifier", "this", "type_identifier"):
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "field_access":
            return self.member(n, self.expr(n.child_by_field_name("object"), d + 1), self.t(n.child_by_field_name("field")))
        if ty == "scoped_identifier":
            return self.mk(n, "name", parts=self.t(n).split("."))
        if ty in ("method_invocation", "object_creation_expression"):
            if ty == "method_invocation":
                obj, nm = n.child_by_field_name("object"), self.t(n.child_by_field_name("name"))
                callee = self.member(n, self.expr(obj, d + 1), nm) if obj is not None else self.mk(n, "name", parts=[nm])
            else:
                callee = self.mk(n, "name", parts=re.sub(r"<.*", "", self.t(n.child_by_field_name("type"))).split("."))
            args = n.child_by_field_name("arguments")
            return self.mk(n, "call", callee=callee, flavour="new" if ty == "object_creation_expression" else "",
                           args=[self.expr(a, d + 1) for a in (args.named_children if args is not None else []) if "comment" not in a.type])
        if ty == "string_literal":
            return self.mk(n, "str", value=unquote(self.t(n).replace('"""', '"')))
        if ty == "binary_expression":
            left, right = (self.expr(n.child_by_field_name(x), d + 1) for x in ("left", "right"))
            return self.join(n, left, right) if self.t(n.child_by_field_name("operator")) == "+" else self.mk(n, "other")
        if ty in ("element_value_array_initializer", "array_initializer"):
            return self.mk(n, "list", args=[self.expr(c, d + 1) for c in n.named_children])
        if ty in ("parenthesized_expression", "cast_expression") and n.named_children:
            return self.expr(n.named_children[-1], d + 1)
        if ty == "class_literal":
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "lambda_expression":
            return self.mk(n, "func")
        if "integer" in ty:
            return self.mk(n, "num", value=self.t(n))
        return self.mk(n, "null" if ty == "null_literal" else "other")


# ===========================================================================
# Go
# ===========================================================================

class GoWalker(_Walker):
    grammar = "go"
    call_types = frozenset({"call_expression", "composite_literal"})
    func_types = frozenset({"function_declaration", "method_declaration", "func_literal"})

    def _type(self, n) -> str:
        return self.t(n.child_by_field_name("type")).lstrip("*&")

    def param_types(self, n) -> dict[str, str]:
        out = {}
        for field in ("receiver", "parameters"):
            ps = n.child_by_field_name(field)
            for p in (ps.named_children if ps is not None else []):
                out.update({self.t(c): self._type(p) for c in p.named_children if c.type == "identifier"})
        return out

    def visit(self, n, cls):
        ty = n.type
        if ty == "import_spec":
            path = unquote(self.t(n.child_by_field_name("path")))
            last = path.split("/")[-1]
            if re.fullmatch(r"v\d+", last) and "/" in path:                 # .../echo/v4 -> package echo
                last = path.split("/")[-2]
            local = self.t(n.child_by_field_name("name")) or re.sub(r"^go-|\.v\d+$|-go$", "", last)
            self.f.imports[f"_{path}" if local in ("_", ".") else local] = (path, None)
        elif ty in ("short_var_declaration", "assignment_statement"):
            left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
            ls = left.named_children if left is not None else []
            rs = right.named_children if right is not None else []
            for i, tgt in enumerate(ls):
                e = self.expr(tgt)
                if rs and e.kind == "name" and e.base is None and e.chain != "_" and (len(rs) == len(ls) or i == 0):
                    self.bind(e.chain, self.expr(rs[i if len(rs) == len(ls) else 0]))      # db, err := f() binds db
        elif ty in ("var_spec", "const_spec"):
            vals = n.child_by_field_name("value")
            for i, c in enumerate(c for c in n.children if c.type == "identifier"):
                if n.child_by_field_name("type") is not None:
                    self.declare(self.t(c), self._type(n))
                if vals is not None and i < len(vals.named_children):
                    self.bind(self.t(c), self.expr(vals.named_children[i]))
        elif ty == "type_spec" and n.child_by_field_name("type") is not None and n.child_by_field_name("type").type == "struct_type":
            fact = ClassFact(self.t(n.child_by_field_name("name")), [], n.start_point[0] + 1, n.end_point[0] + 1)
            for lst in n.child_by_field_name("type").named_children:
                for fd in (c for c in lst.named_children if c.type == "field_declaration"):
                    names = [self.t(c) for c in fd.children if c.type == "field_identifier"]
                    fact.fields.update({x: self._type(fd) for x in names})
                    if not names:
                        fact.embeds.append(self._type(fd))
            self.f.classes.append(fact)
        return None

    def convert(self, n, d):
        ty = n.type
        if ty in ("identifier", "field_identifier", "package_identifier", "type_identifier"):
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "selector_expression":
            return self.member(n, self.expr(n.child_by_field_name("operand"), d + 1), self.t(n.child_by_field_name("field")))
        if ty == "call_expression":
            args = n.child_by_field_name("arguments")
            return self.mk(n, "call", callee=self.expr(n.child_by_field_name("function"), d + 1),
                           args=[self.expr(a, d + 1) for a in (args.named_children if args is not None else []) if a.type != "comment"])
        if ty == "composite_literal":
            e = self.mk(n, "call", callee=self.mk(n, "name", parts=self.t(n.child_by_field_name("type")).split(".")), flavour="composite")
            body = n.child_by_field_name("body")
            for k in (body.named_children if body is not None else []):
                if k.type == "keyed_element" and len(k.named_children) == 2:
                    e.kwargs[self.t(k.named_children[0])] = self.expr(k.named_children[1], d + 1)
                elif k.type == "literal_element":
                    e.args.append(self.expr(k, d + 1))
            return e
        if ty in ("interpreted_string_literal", "raw_string_literal"):
            return self.mk(n, "str", value=unquote(self.t(n)))
        if ty == "binary_expression":
            left, right = (self.expr(n.child_by_field_name(x), d + 1) for x in ("left", "right"))
            return self.join(n, left, right) if self.t(n.child_by_field_name("operator")) == "+" else self.mk(n, "other")
        if ty in ("literal_element", "unary_expression", "parenthesized_expression") and n.named_children:
            return self.expr(n.named_children[0], d + 1)
        if ty == "func_literal":
            return self.mk(n, "func")
        if ty == "int_literal":
            return self.mk(n, "num", value=self.t(n))
        return self.mk(n, "null" if ty == "nil" else "other")


# ===========================================================================
# Rust
# ===========================================================================

class RustWalker(_Walker):
    grammar = "rust"
    call_types = frozenset({"call_expression", "macro_invocation"})
    func_types = frozenset({"function_item", "closure_expression"})

    def param_types(self, n) -> dict[str, str]:
        ps = n.child_by_field_name("parameters")
        return {self.t(p.child_by_field_name("pattern")): re.sub(r"^&(mut )?", "", self.t(p.child_by_field_name("type")))
                for p in (ps.named_children if ps is not None else []) if p.type == "parameter"}

    def visit(self, n, cls):
        if n.type == "use_declaration":
            text = re.sub(r"\s+", " ", self.t(n))
            text = text[text.index("use ") + 4:].rstrip("; ")
            m = re.match(r"^(.*)::\{(.*)\}$", text)
            for item in ([f"{m.group(1)}::{x.strip()}" for x in m.group(2).split(",") if x.strip() and "{" not in x] if m else [text]):
                path, _, alias = item.partition(" as ")
                parts = path.split("::")
                self.f.imports[alias or parts[-1]] = (".".join(parts[:-1]) or parts[0], parts[-1] if len(parts) > 1 else None)
        elif n.type == "let_declaration" and n.child_by_field_name("value") is not None:
            self.bind(self.t(n.child_by_field_name("pattern")).replace("mut ", ""), self.expr(n.child_by_field_name("value")))
        return None

    def convert(self, n, d):
        ty = n.type
        if ty in ("identifier", "field_identifier", "type_identifier", "self", "crate"):
            return self.mk(n, "name", parts=[self.t(n)])
        if ty == "scoped_identifier":
            return self.mk(n, "name", parts=re.sub(r"::<.*?>", "", self.t(n)).split("::"))
        if ty == "field_expression":
            return self.member(n, self.expr(n.child_by_field_name("value"), d + 1), self.t(n.child_by_field_name("field")))
        if ty == "call_expression":
            args = n.child_by_field_name("arguments")
            return self.mk(n, "call", callee=self.expr(n.child_by_field_name("function"), d + 1),
                           args=[self.expr(a, d + 1) for a in (args.named_children if args is not None else [])])
        if ty == "generic_function" and n.named_children:
            return self.expr(n.named_children[0], d + 1)
        if ty == "macro_invocation":
            tree = next((c for c in n.children if c.type == "token_tree"), None)
            name = self.t(n.child_by_field_name("macro"))
            args = [self.expr(c, d + 1) for c in (tree.named_children if tree is not None else [])]
            if name == "format" and args and args[0].kind == "str":
                return self.mk(n, "tmpl", value=re.sub(r"\{[^}]*\}", "{}", args[0].value))
            return self.mk(n, "call", callee=self.mk(n, "name", parts=name.split("::")), args=args, flavour="macro")
        if ty in ("string_literal", "raw_string_literal"):
            return self.mk(n, "str", value=re.sub(r'^r?#*"|"#*$', "", self.t(n)))
        if ty in ("await_expression", "try_expression", "reference_expression", "parenthesized_expression") and n.named_children:
            return self.expr(n.named_children[-1], d + 1)
        return self.mk(n, "other")


# ===========================================================================
# Entry
# ===========================================================================

_WALKERS = {"Python": PythonWalker, "JavaScript": JsWalker, "TypeScript": TsWalker, "Java": JavaWalker, "Go": GoWalker, "Rust": RustWalker}
SUPPORTED_LANGUAGES = tuple(_WALKERS)


def collect_facts(path: str, language: str, source: str) -> Optional[FileFacts]:
    """Parse ``source`` once and return its facts, or None for an unsupported language."""
    cls = _WALKERS.get(language)
    if cls is None:
        return None
    if language == "TypeScript" and path.endswith(".tsx"):
        cls = TsxWalker
    return cls(path, language, source.encode("utf-8", errors="replace")).run()
