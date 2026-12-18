"""
parsing/symbol_resolver.py — evidence-based call resolution (Phase 1B).

Question answered: *which function definition does this call expression refer to?*

Inputs: the ``ParsedFile`` list (functions with ``call_sites``, classes with
``base_classes``, imports with ``aliases``).  Output: one :class:`Resolution` per call
site.  Nothing here guesses from a bare name that happens to exist somewhere — every
result carries the rule that produced it (``evidence``) and whether that rule is a
language-level fact (``established``) or a heuristic (``inferred``).

Resolution states
-----------------
``resolved``    exactly one target definition.
``ambiguous``   several candidate definitions and no evidence to choose; NONE is picked,
                the candidates are listed.
``unresolved``  no target.  ``reason`` says why (see :data:`parsing.resolution_metrics.REASONS`).
``builtin``     a Python builtin (``print``, ``len``, ``str.join`` ...); not an edge.

Python rules, in the order they are tried for ``f()`` (a bare name)
-------------------------------------------------------------------
1. a parameter of the calling function            -> unresolved ``dynamic_call``
2. a function nested in the caller / enclosing function (closure)  -> resolved, ``nested_function``
3. a module-level def or class in the SAME file   -> resolved, ``same_module``
4. a name bound by an ``import``/``from ... import`` -> follow it to the defining file
   (re-exports through ``__init__.py`` are followed); external -> ``external_import``
5. a ``from m import *`` of a local module that defines it -> resolved, ``star_import``
6. a Python builtin                               -> ``builtin``
7. NOTHING explains the name locally, and exactly one module-level definition of it exists
   in the repo -> resolved, **inferred**, ``unique_repo_wide_name``; several -> ``ambiguous``;
   none -> unresolved ``no_definition_in_repo``.

For ``a.b.c()`` (an attribute chain): ``self``/``cls``/``super()`` receivers resolve
against the enclosing class and its bases; ``Class.m`` resolves against that class;
``module.f`` / ``pkg.mod.Class.m`` follow the import; anything whose receiver is a
variable of unknown type (``self.store.save()``, ``client.orders.create()``) is
``receiver_type_unknown`` — it is never matched to a method by name alone.

Known limits (by design): no type inference, no tracking of local re-binding
(``f = other; f()``), no ``__getattr__``/``getattr``/decorator magic, ``self.m()`` is
resolved to the statically visible definition (a subclass may override it at run time).
"""

from __future__ import annotations

import dataclasses
import re
from typing import Iterable, Optional

from parsing import ParsedCallSite, ParsedClass, ParsedFile, ParsedFunction, ParsedImport
from parsing.symbols import Symbol, SymbolIndex, function_scope

# --- statuses / reasons -----------------------------------------------------
RESOLVED, AMBIGUOUS, UNRESOLVED, BUILTIN = "resolved", "ambiguous", "unresolved", "builtin"

PY_BUILTINS = frozenset({
    "print", "len", "range", "str", "int", "float", "bool", "list", "dict", "set", "tuple", "type",
    "isinstance", "issubclass", "hasattr", "getattr", "setattr", "delattr", "sorted", "reversed",
    "enumerate", "zip", "map", "filter", "any", "all", "sum", "min", "max", "abs", "round", "open",
    "input", "super", "property", "staticmethod", "classmethod", "repr", "hash", "id", "callable",
    "iter", "next", "vars", "dir", "help", "exec", "eval", "compile", "chr", "ord", "hex", "oct",
    "bin", "format", "object", "bytes", "bytearray", "frozenset", "memoryview", "slice", "divmod",
    "pow", "ascii", "globals", "locals", "Exception", "ValueError", "TypeError", "KeyError",
    "IndexError", "RuntimeError", "NotImplementedError", "StopIteration", "GeneratorExit",
    "SystemExit", "KeyboardInterrupt", "AttributeError", "OSError", "ImportError", "AssertionError",
})
JS_BUILTINS = frozenset({
    "console", "setTimeout", "setInterval", "clearTimeout", "clearInterval", "fetch", "Promise", "JSON",
    "Math", "Date", "Array", "Object", "String", "Number", "Boolean", "Error", "Symbol", "Map", "Set",
    "WeakMap", "WeakSet", "Proxy", "Reflect", "parseInt", "parseFloat", "isNaN", "isFinite",
    "encodeURIComponent", "decodeURIComponent",
})
ALL_BUILTINS = PY_BUILTINS | JS_BUILTINS


@dataclasses.dataclass
class Resolution:
    """Outcome of resolving one call site."""

    status: str
    target: Optional[Symbol] = None
    reason: str = ""
    basis: str = ""            # established | inferred   (resolved only)
    evidence: str = ""         # which rule fired
    candidates: list[str] = dataclasses.field(default_factory=list)


def _ok(sym: Symbol, evidence: str, basis: str = "established") -> Resolution:
    return Resolution(RESOLVED, target=sym, basis=basis, evidence=evidence)


def _no(reason: str, evidence: str = "") -> Resolution:
    return Resolution(UNRESOLVED, reason=reason, evidence=evidence)


# ===========================================================================
# Module index: dotted module name <-> repo file
# ===========================================================================

def package_dirs_of(manifest: dict) -> frozenset[str]:
    """Directories with an ``__init__.py`` in an ingested repository, whether or not the file was downloaded."""
    paths = (f.get("path", "") for key in ("files", "skipped_files") for f in manifest.get(key, []))
    return frozenset(p.rpartition("/")[0] for p in paths if p.rpartition("/")[2] == "__init__.py")


class ModuleIndex:
    """Maps Python dotted module names to repository files.

    Layouts like ``src/pkg/mod.py`` make ``pkg.mod`` a *suffix* of the path, so every
    dotted suffix of a file's path is indexed.  A lookup that matches exactly one file
    resolves; several files -> ambiguous (reported, not guessed); none -> not local.

    A suffix only counts when the directory in front of it could be an import root, i.e. is not
    itself a package: ``import requests`` in ``pkg/`` must mean the library, not ``pkg/requests.py``
    (found in Phase 2 on langchain_community, where this hid every ``requests`` call).

    Ingestion does not download empty files, and most ``__init__.py`` files are empty.  ``package_dirs``
    (:func:`package_dirs_of`) supplies the packages known from the Git tree; without it ``import redis`` was
    still captured by ``query_constructors/redis.py`` (found in Phase 3).
    """

    def __init__(self, python_files: list[str], package_dirs: Iterable[str] = ()):
        self.files = set(python_files)
        packages = {f.rpartition("/")[0] for f in self.files if f.rpartition("/")[2] == "__init__.py"} | set(package_dirs)
        self._full: dict[str, str] = {}
        self._suffix: dict[str, set[str]] = {}
        self._prefixes: set[str] = set()      # every dotted prefix of every path suffix ("a", "a.b", ...)
        for f in sorted(python_files):
            stem = f[:-4] if f.endswith(".pyi") else f[:-3]
            if f.endswith(".pyi") and stem + ".py" in self.files:
                continue                                  # prefer the implementation over its stub
            parts = stem.split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if not parts:
                continue
            self._full[".".join(parts)] = f
            for i in range(len(parts)):
                if i and "/".join(parts[:i]) in packages:
                    continue              # a directory inside a package is not an import root
                self._suffix.setdefault(".".join(parts[i:]), set()).add(f)
                for j in range(i + 1, len(parts) + 1):
                    self._prefixes.add(".".join(parts[i:j]))

    def lookup(self, dotted: str) -> list[str]:
        """Files that could be module ``dotted`` (exact path match wins over suffix matches)."""
        if dotted in self._full:
            return [self._full[dotted]]
        return sorted(self._suffix.get(dotted, ()))

    def is_namespace(self, dotted: str) -> bool:
        """True if ``dotted`` names a directory of the repo (a package, with or without ``__init__.py``)."""
        return dotted in self._prefixes

    def relative(self, importing_file: str, module: str) -> list[str]:
        """Resolve ``.x``, ``..pkg.y`` or ``.`` relative to ``importing_file``'s package."""
        dots = len(module) - len(module.lstrip("."))
        rest = module[dots:]
        base = importing_file.split("/")[:-1]
        if dots > 1:
            base = base[: len(base) - (dots - 1)] if len(base) >= dots - 1 else []
        target = "/".join(base + ([p for p in rest.split(".") if p] if rest else []))
        out = []
        for cand in ((target + ".py", target + ".pyi", target + "/__init__.py", target + "/__init__.pyi")
                     if target else ("__init__.py",)):
            if cand in self.files:
                out.append(cand)
                break
        return out

    @staticmethod
    def dotted_of(file_path: str) -> str:
        stem = re.sub(r"\.pyi?$", "", file_path).split("/")
        if stem[-1] == "__init__":
            stem = stem[:-1]
        return ".".join(stem)


# ===========================================================================
# Per-file import bindings
# ===========================================================================

@dataclasses.dataclass
class MemberBinding:
    """``from M import name [as local]`` — ``local`` refers to member ``name`` of module ``M``."""
    module: str                 # as written (may be relative: ".payment")
    member: str
    files: list[str]            # repo files M resolves to ([] = external, namespace package or unresolvable)
    external: bool              # M is neither a repo module/package nor relative
    origin: str = ""            # the importing file (needed to resolve relative namespace packages)


@dataclasses.dataclass
class ModuleBinding:
    """``import a.b [as ab]`` — ``local`` refers to module ``dotted``."""
    dotted: str
    files: list[str]
    external: bool


class FileBindings:
    """Everything a file's import statements make visible, built from ``ParsedImport``."""

    def __init__(self, pf: ParsedFile, modules: ModuleIndex):
        self.members: dict[str, MemberBinding] = {}
        self.modules: dict[str, ModuleBinding] = {}
        self.imported_dotted: set[str] = set()      # every dotted module path made reachable
        self.stars: list[list[str]] = []            # files of `from M import *` (local only)
        for imp in pf.imports:
            self._add(pf, imp, modules)

    def _add(self, pf: ParsedFile, imp: ParsedImport, modules: ModuleIndex) -> None:
        mod = imp.module
        is_rel = mod.startswith(".")
        if imp.imported_items:                                   # from M import a [as b], ...
            files = modules.relative(pf.file_path, mod) if is_rel else modules.lookup(mod)
            files = [f for f in files if f != pf.file_path] or files
            external = (not is_rel) and not files and not modules.is_namespace(mod)
            if imp.imported_items == ["*"]:
                if files and not external:
                    self.stars.append(files)
                return
            rev_alias = {v: k for k, v in imp.aliases.items()}
            for item in imp.imported_items:
                self.members[rev_alias.get(item, item)] = MemberBinding(mod, item, files, external, pf.file_path)
        else:                                                    # import a.b.c [as x]
            files = modules.lookup(mod) if not is_rel else modules.relative(pf.file_path, mod)
            external = not files and not modules.is_namespace(mod)
            if imp.aliases:                                       # import a.b as x  -> {x: "a.b"}
                for local, dotted in imp.aliases.items():
                    self.modules[local] = ModuleBinding(dotted, modules.lookup(dotted),
                                                        not modules.lookup(dotted) and not modules.is_namespace(dotted))
                    self.imported_dotted.add(dotted)
            else:                                                 # import a.b.c  binds `a`
                root = mod.split(".")[0]
                self.modules.setdefault(root, ModuleBinding(root, modules.lookup(root),
                                                            not modules.lookup(root) and not modules.is_namespace(root)))
                self.imported_dotted.add(mod)


# ===========================================================================
# The resolver
# ===========================================================================

class Resolver:
    """Resolves call sites against a :class:`SymbolIndex` and the files' imports."""

    MAX_REEXPORT_DEPTH = 6

    def __init__(self, parsed_files: list[ParsedFile], package_dirs: Iterable[str] = ()):
        self.files = {pf.file_path: pf for pf in parsed_files}
        self.index = SymbolIndex(parsed_files)
        py = [pf.file_path for pf in parsed_files if pf.language == "Python"]
        self.modules = ModuleIndex(py, package_dirs)
        self._bindings: dict[str, FileBindings] = {}
        self._instances: dict[tuple[str, str], Optional[tuple[str, str]]] = {}

    # ---------------------------------------------------------------- bindings
    def bindings(self, file_path: str) -> FileBindings:
        if file_path not in self._bindings:
            self._bindings[file_path] = FileBindings(self.files[file_path], self.modules)
        return self._bindings[file_path]

    # ---------------------------------------------------------------- members
    def lookup_member(self, files: list[str], name: str, depth: int = 0, seen: Optional[set] = None):
        """Find ``name`` defined in/exported by one of ``files``.

        Returns ``("function", Symbol)``, ``("class", (file, cls))``, ``("module", [files])``,
        ``("ambiguous", [ids])``, ``("unknown", None)`` (module found, member not a def we
        know) or ``None`` (no module).  Follows ``from .core import X`` re-exports.
        """
        if not files:
            return None
        seen = seen if seen is not None else set()
        hits = []
        for f in files:
            if (f, name) in seen:
                continue
            seen.add((f, name))
            if name in self.index.module_funcs.get(f, {}):
                hits.append(("function", self.index.module_funcs[f][name]))
            elif name in self.index.classes.get(f, {}):
                hits.append(("class", (f, name)))
            elif (instance := self.module_instance(f, name)) is not None:
                hits.append(("instance", instance))
            else:
                # ``from .job_manager import job_manager`` in a package rebinds the name: after it, the package attribute is
                # the imported object, not the submodule of the same name (Phase 5: this hid every job_manager call).
                exported = None
                if depth < self.MAX_REEXPORT_DEPTH and f in self.files and self.files[f].language == "Python":
                    b = self.bindings(f).members.get(name)           # re-export
                    if b is not None:
                        exported = self.lookup_member(b.files, b.member, depth + 1, seen)
                sub = self.modules.lookup(f"{ModuleIndex.dotted_of(f)}.{name}")
                if exported is not None and exported[0] != "unknown":
                    hits.append(exported)
                elif sub and self.files[f].file_path.endswith("__init__.py"):
                    hits.append(("module", sub))
                elif exported is not None:
                    hits.append(exported)
        if not hits:
            return ("unknown", None)
        if len(hits) > 1:
            ids = sorted({h[1].symbol_id if h[0] == "function" else str(h[1]) for h in hits})
            return ("ambiguous", ids)
        return hits[0]

    def module_instance(self, file_path: str, name: str) -> Optional[tuple[str, str]]:
        """Class of a module-level object such as ``job_manager = JobManager()`` (Phase 5).

        Only when every module-level binding of ``name`` in the file is the same constructor call, the class is found,
        and no function of the file binds the name (``global job_manager`` could replace it).  Assignments made from
        other modules (``services.job_manager = Other()``) are not visible, which is why results are ``inferred``.
        """
        key = (file_path, name)
        if key not in self._instances:
            pf = self.files.get(file_path)
            found = None
            binds = [b for b in (pf.module_bindings if pf else []) if b["target"] == name]
            if binds and all(b["ctor"] for b in binds) and len({b["ctor"] for b in binds}) == 1:
                rebound = any(b["target"] == name for fn in pf.functions for b in fn.bindings)
                found = None if rebound else self.resolve_class_ref(file_path, binds[0]["ctor"])
            self._instances[key] = found
        return self._instances[key]

    def resolve_member_binding(self, b: MemberBinding):
        """What ``from M import member`` binds: a function, class, submodule, or unknown."""
        if b.files:
            return self.lookup_member(b.files, b.member)
        if b.external:
            return None
        # M is a package directory without __init__.py (or `from . import x` in one):
        # the imported name can only be a submodule.
        if b.module.startswith("."):
            joined = b.module + b.member if not b.module.strip(".") else f"{b.module}.{b.member}"
            subs = self.modules.relative(b.origin, joined)
        else:
            subs = self.modules.lookup(f"{b.module}.{b.member}")
        return ("module", subs) if subs else None

    # ---------------------------------------------------------------- classes
    def resolve_class_ref(self, file_path: str, text: str, depth: int = 0) -> Optional[tuple[str, str]]:
        """``"Base"`` / ``"mod.Base"`` / ``"Generic[T]"`` as seen in ``file_path`` -> ``(file, class)``."""
        text = re.sub(r"\[.*\]$", "", text.strip())
        if not text or "=" in text or "(" in text:
            return None
        parts = text.split(".")
        if len(parts) == 1:
            if parts[0] in self.index.classes.get(file_path, {}):
                return (file_path, parts[0])
            b = self.bindings(file_path).members.get(parts[0])
            if b is not None:
                r = self.resolve_member_binding(b)
                if r and r[0] == "class":
                    return r[1]
            return None
        root = parts[0]
        mb = self.bindings(file_path).modules.get(root)
        files = self._module_files(file_path, parts[:-1]) if mb is not None or root in self.bindings(file_path).members else []
        if files:
            r = self.lookup_member(files, parts[-1])
            if r and r[0] == "class":
                return r[1]
        return None

    def _module_files(self, file_path: str, parts: list[str]) -> list[str]:
        """Files of the module named by ``parts`` (``["services", "payment"]``) as visible in ``file_path``."""
        fb = self.bindings(file_path)
        root = parts[0]
        if root in fb.members and len(parts) == 1:                       # from pkg import payment
            r = self.resolve_member_binding(fb.members[root])
            return r[1] if r and r[0] == "module" else []
        if root in fb.members:                                           # from pkg import payment; payment.sub...
            r = self.resolve_member_binding(fb.members[root])
            files = r[1] if r and r[0] == "module" else []
            return self._descend(files, parts[1:])
        mb = fb.modules.get(root)
        if mb is None:
            return []
        dotted = ".".join([mb.dotted] + parts[1:])
        if mb.dotted != root or len(parts) > 1:
            # `import a.b.c` makes a.b.c reachable; `import a` alone does not make a.b reachable
            if not (dotted in fb.imported_dotted or any(i == dotted or i.startswith(dotted + ".") for i in fb.imported_dotted)):
                return []
        return self.modules.lookup(dotted)

    def _descend(self, files: list[str], rest: list[str]) -> list[str]:
        for part in rest:
            nxt = []
            for f in files:
                nxt.extend(self.modules.lookup(f"{ModuleIndex.dotted_of(f)}.{part}"))
            files = nxt
        return files

    def find_method(self, file_path: str, cls: str, name: str, _seen: Optional[set] = None):
        """Method ``name`` in class ``cls`` or its resolvable bases (left-to-right, depth-first).

        Returns ``(Symbol|None, inherited: bool, complete: bool)``; ``complete`` is False
        when some base class could not be resolved, i.e. "not found" is not conclusive.
        """
        _seen = _seen if _seen is not None else set()
        if (file_path, cls) in _seen:
            return None, False, True
        _seen.add((file_path, cls))
        direct = self.index.methods.get((file_path, cls), {}).get(name)
        if direct is not None:
            return direct, False, True
        complete = True
        pc = self.index.classes.get(file_path, {}).get(cls)
        for base in (pc.base_classes if pc else []):
            if base in ("object", "ABC") or "=" in base:
                continue
            ref = self.resolve_class_ref(file_path, base)
            if ref is None:
                complete = False
                continue
            sym, _, comp = self.find_method(ref[0], ref[1], name, _seen)
            if sym is not None:
                return sym, True, True
            complete = complete and comp
        return None, False, complete

    def _constructor(self, cls_ref: tuple[str, str], evidence: str) -> Resolution:
        """``Foo()``: the class's (possibly inherited) ``__init__``; the class symbol itself if it has none."""
        sym, inherited, _ = self.find_method(cls_ref[0], cls_ref[1], "__init__")
        if sym is not None:
            return _ok(sym, evidence + ("+inherited_init" if inherited else ""))
        csym = self.index.class_symbols.get(cls_ref)
        if csym is not None:
            return _ok(csym, evidence + "+no_init")
        return _no("no_definition_in_repo", evidence)

    def _class_method(self, cls_ref: tuple[str, str], name: str, evidence: str) -> Resolution:
        sym, inherited, complete = self.find_method(cls_ref[0], cls_ref[1], name)
        if sym is not None:
            return _ok(sym, evidence + ("+inherited" if inherited else ""))
        return _no("method_not_found", evidence + ("" if complete else "+unresolved_base"))

    # ---------------------------------------------------------------- labelled type inference
    # Everything below produces ``basis="inferred"`` results.  The receiver's class is deduced from
    # a single, unambiguous piece of local evidence (a constructor call it was assigned from, a type
    # annotation on the parameter).  Anything with competing evidence stays ``receiver_type_unknown``.

    def _inferred_method(self, cls_ref: tuple[str, str], name: str, evidence: str) -> Resolution:
        sym, inherited, complete = self.find_method(cls_ref[0], cls_ref[1], name)
        if sym is None:
            return _no("method_not_found", evidence + ("" if complete else "+unresolved_base"))
        return _ok(sym, evidence + ("+inherited" if inherited else ""), basis="inferred")

    def _declared_param_type(self, pf: ParsedFile, fn: ParsedFunction, param: str) -> Optional[tuple[str, str]]:
        """Class named by a parameter's annotation (``store: Store``, ``Optional[Store]``, ``"Store"``)."""
        ann = next((p.type_annotation for p in fn.parameters if p.name == param and p.type_annotation), None)
        if not ann:
            return None
        text = ann.strip().strip("\"'")
        m = re.fullmatch(r"(?:typing\.)?Optional\[(.+)\]", text)
        if m:
            text = m.group(1).strip().strip("\"'")
        if "|" in text:
            members = [t.strip() for t in text.split("|") if t.strip() not in ("None", "")]
            if len(members) != 1:
                return None
            text = members[0]
        return self.resolve_class_ref(pf.file_path, text)

    def _local_variable_type(self, pf: ParsedFile, fn: ParsedFunction, var: str) -> Optional[tuple[str, str]]:
        """Class of ``var`` when EVERY binding of it in this function is the same constructor call."""
        binds = [b for b in fn.bindings if b["target"] == var]
        if not binds or any(not b["ctor"] for b in binds):
            return None
        ctors = {b["ctor"] for b in binds}
        return self.resolve_class_ref(pf.file_path, ctors.pop()) if len(ctors) == 1 else None

    def _instance_attribute_type(self, file_path: str, cls: str, attr: str, _seen: Optional[set] = None) -> Optional[tuple[str, str]]:
        """Class of ``self.<attr>`` when every ``self.<attr> = ...`` in the class (or, failing that, its
        bases) is the same constructor call."""
        _seen = _seen if _seen is not None else set()
        if (file_path, cls) in _seen:
            return None
        _seen.add((file_path, cls))
        target = f"self.{attr}"
        binds = [b for s in self.index.by_file.get(file_path, []) if s.scope == cls and s.canonical
                 for b in self.index.fn_by_symbol[s.symbol_id].bindings if b["target"] == target]
        if binds:
            ctors = {b["ctor"] for b in binds}
            if "" in ctors or len(ctors) != 1:
                return None
            return self.resolve_class_ref(file_path, ctors.pop())
        pc = self.index.classes.get(file_path, {}).get(cls)
        for base in (pc.base_classes if pc else []):
            ref = self.resolve_class_ref(file_path, base)
            if ref is not None:
                found = self._instance_attribute_type(ref[0], ref[1], attr, _seen)
                if found is not None:
                    return found
        return None

    # ---------------------------------------------------------------- main entry
    def resolve(self, pf: ParsedFile, fn: ParsedFunction, site: ParsedCallSite) -> Resolution:
        """Resolve one call site made inside ``fn`` (defined in ``pf``)."""
        if pf.language != "Python":
            return self._resolve_generic(pf, fn, site)
        if site.kind == "dynamic":
            return _no("dynamic_call", "callee_is_expression")
        if site.kind == "direct":
            return self._resolve_bare(pf, fn, site.name)
        return self._resolve_chain(pf, fn, site)

    # ---------------------------------------------------------------- bare names
    def _resolve_bare(self, pf: ParsedFile, fn: ParsedFunction, name: str) -> Resolution:
        fb = self.bindings(pf.file_path)
        if name in {p.name for p in fn.parameters}:
            return _no("dynamic_call", "parameter_call")
        # closures: functions nested in the caller, then in each enclosing *function* scope
        sym = self.index.symbol_for(fn)
        scope = sym.local_name
        while True:
            hit = self.index.nested.get((pf.file_path, scope), {}).get(name)
            if hit is not None:
                return _ok(hit, "nested_function")
            outer = scope.rsplit(".", 1)[0] if "." in scope else ""
            if not outer or outer not in self.index.function_scopes.get(pf.file_path, ()):
                break
            scope = outer
        if name in self.index.module_funcs.get(pf.file_path, {}):
            return _ok(self.index.module_funcs[pf.file_path][name], "same_module")
        if name in self.index.classes.get(pf.file_path, {}):
            return self._constructor((pf.file_path, name), "same_module_class")
        b = fb.members.get(name)
        if b is not None:
            return self._from_member(b, name)
        mb = fb.modules.get(name)
        if mb is not None:
            return _no("dynamic_call", "module_called") if not mb.external else _no("external_import", "module_called")
        star = self._star_lookup(fb, name)
        if star is not None:
            return star
        if name in PY_BUILTINS:
            return Resolution(BUILTIN)
        return self._repo_wide(name)

    def _from_member(self, b: MemberBinding, local: str) -> Resolution:
        if b.external:
            return _no("external_import", f"from_{b.module}")
        if not b.files:
            return _no("import_unresolved", f"from_{b.module}")
        r = self.resolve_member_binding(b)
        if r is None or r[0] == "unknown":
            return _no("import_unresolved" if r is None else "no_definition_in_repo", f"from_{b.module}")
        if r[0] == "function":
            return _ok(r[1], "import_member")
        if r[0] == "class":
            return self._constructor(r[1], "import_member_class")
        if r[0] == "ambiguous":
            return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="import_member", candidates=r[1])
        return _no("dynamic_call", "module_called")

    def _star_lookup(self, fb: FileBindings, name: str) -> Optional[Resolution]:
        found = []
        for files in fb.stars:
            r = self.lookup_member(files, name)
            if r and r[0] in ("function", "class"):
                found.append(r)
        if not found:
            return None
        if len(found) > 1:
            return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="star_import",
                              candidates=sorted({f[1].symbol_id if f[0] == "function" else str(f[1]) for f in found}))
        r = found[0]
        return _ok(r[1], "star_import") if r[0] == "function" else self._constructor(r[1], "star_import_class")

    def _repo_wide(self, name: str) -> Resolution:
        """Last resort for a bare name nothing in the file explains (see module docstring, rule 7)."""
        cands: list = list(self.index.global_funcs.get(name, []))
        classes = self.index.global_classes.get(name, [])
        if not cands and not classes:
            return _no("no_definition_in_repo")
        total = len(cands) + len(classes)
        if total > 1:
            ids = sorted([c.symbol_id for c in cands] + [f"{f}::{c}" for f, c in classes])
            return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="repo_wide_name", candidates=ids)
        if cands:
            return _ok(cands[0], "unique_repo_wide_name", basis="inferred")
        r = self._constructor(classes[0], "unique_repo_wide_class")
        if r.status == RESOLVED:
            r.basis = "inferred"
        return r

    # ---------------------------------------------------------------- chains
    def _resolve_chain(self, pf: ParsedFile, fn: ParsedFunction, site: ParsedCallSite) -> Resolution:
        recv, name = site.receiver, site.name
        if recv == "super()":
            cls = fn.parent_class
            if cls is None:
                return _no("receiver_type_unknown", "super_outside_class")
            pc = self.index.classes.get(pf.file_path, {}).get(cls)
            complete = True
            for base in (pc.base_classes if pc else []):
                if base in ("object", "ABC") or "=" in base:
                    continue
                ref = self.resolve_class_ref(pf.file_path, base)
                if ref is None:
                    complete = False
                    continue
                sym, _, comp = self.find_method(ref[0], ref[1], name)
                if sym is not None:
                    return _ok(sym, "super_method")
                complete = complete and comp
            return _no("method_not_found", "super_method" + ("" if complete else "+unresolved_base"))
        if not site.chain or recv == "<expr>":
            return _no("receiver_type_unknown", "computed_receiver")

        parts = site.chain.split(".")
        root = parts[0]
        fb = self.bindings(pf.file_path)
        params = [p.name for p in fn.parameters]
        is_method = self.index.symbol_for(fn).kind == "method" and "staticmethod" not in fn.decorators
        self_name = params[0] if is_method and params else None
        # a function nested in a method closes over that method's `self` / `cls`
        closes_over_self = (not is_method and fn.parent_class is not None
                            and root in ("self", "cls") and root not in params)

        if root == self_name or closes_over_self:
            if len(parts) == 2 and fn.parent_class:
                return self._class_method((pf.file_path, fn.parent_class), name,
                                          "self_method" if root == "self" else "cls_method")
            if len(parts) == 3 and fn.parent_class:
                ref = self._instance_attribute_type(pf.file_path, fn.parent_class, parts[1])
                if ref is not None:
                    return self._inferred_method(ref, name, "instance_attribute")
            return _no("receiver_type_unknown", "self_attribute")
        if root in params:
            typed = self._declared_param_type(pf, fn, root)
            if typed is not None and len(parts) == 2:
                return self._inferred_method(typed, name, "param_annotation")
            return _no("receiver_type_unknown", "parameter_receiver")
        local = self._local_variable_type(pf, fn, root) if len(parts) == 2 else None
        if local is not None:
            return self._inferred_method(local, name, "local_constructor")

        # Class.method / module.Class.method / module.func ...
        if root in self.index.classes.get(pf.file_path, {}) and root not in fb.members:
            if len(parts) == 2:
                return self._class_method((pf.file_path, root), name, "class_method")
            return _no("receiver_type_unknown", "class_attribute")
        if root in fb.members:
            b = fb.members[root]
            if b.external:
                return _no("external_import", f"from_{b.module}")
            r = self.resolve_member_binding(b)
            if r and r[0] == "class":
                if len(parts) == 2:
                    return self._class_method(r[1], name, "import_class_method")
                return _no("receiver_type_unknown", "class_attribute")
            if r and r[0] == "instance":
                if len(parts) == 2:
                    return self._inferred_method(r[1], name, "module_instance")
                return _no("receiver_type_unknown", "instance_attribute_chain")
            if r and r[0] == "module":
                return self._through_module(pf, parts, fb)
            if not b.files:
                return _no("import_unresolved", f"from_{b.module}")
            return _no("receiver_type_unknown", "imported_object")
        if root in fb.modules:
            mb = fb.modules[root]
            if mb.external:
                return _no("external_import", f"import_{mb.dotted}")
            return self._through_module(pf, parts, fb)
        if root in self.index.module_funcs.get(pf.file_path, {}):
            return _no("receiver_type_unknown", "module_function_as_receiver")
        own = self.module_instance(pf.file_path, root) if len(parts) == 2 else None
        if own is not None and not any(b["target"] == root for b in fn.bindings):
            return self._inferred_method(own, name, "module_instance")
        if root in PY_BUILTINS and root not in {s.name for s in self.index.by_file.get(pf.file_path, [])}:
            return Resolution(BUILTIN)
        return _no("receiver_type_unknown", "unbound_receiver")

    def _through_module(self, pf: ParsedFile, parts: list[str], fb: FileBindings) -> Resolution:
        """``mod.f()`` / ``pkg.mod.f()`` / ``mod.Class.m()``: find the longest reachable module prefix."""
        for k in range(len(parts) - 1, 0, -1):
            files = self._module_files(pf.file_path, parts[:k])
            if not files:
                continue
            rest = parts[k:]
            r = self.lookup_member(files, rest[0])
            if r is None or r[0] == "unknown":
                continue
            if len(rest) == 1:
                if r[0] == "function":
                    return _ok(r[1], "module_attribute")
                if r[0] == "class":
                    return self._constructor(r[1], "module_class")
                if r[0] == "ambiguous":
                    return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="module_attribute", candidates=r[1])
                continue
            if r[0] == "class" and len(rest) == 2:
                return self._class_method(r[1], rest[1], "module_class_method")
            if r[0] == "instance" and len(rest) == 2:
                return self._inferred_method(r[1], rest[1], "module_instance")
            return _no("receiver_type_unknown", "module_object_attribute")
        module_found = any(self._module_files(pf.file_path, parts[:k]) for k in range(1, len(parts)))
        return _no("no_definition_in_repo" if module_found else "import_unresolved", "module_member_missing")

    # ---------------------------------------------------------------- non-Python
    def _resolve_generic(self, pf: ParsedFile, fn: ParsedFunction, site: ParsedCallSite) -> Resolution:
        """Language-agnostic, name-based resolution for parsers that only provide bare names.

        Same-file definitions first, then a repo-wide name that is defined exactly once
        (``inferred``); several definitions -> ``ambiguous``.  There is no import
        awareness outside Python yet, which is why these edges are never ``established``
        across files.
        """
        name = site.name
        same = [s for s in self.index.by_file.get(pf.file_path, []) if s.name == name and s.canonical]
        if len(same) == 1:
            return _ok(same[0], "same_module")
        if len(same) > 1:
            return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="same_module", candidates=sorted(s.symbol_id for s in same))
        if name in JS_BUILTINS:
            return Resolution(BUILTIN)
        cands = [s for s in self.index.symbols.values() if s.name == name and s.canonical]
        if len(cands) == 1:
            return _ok(cands[0], "unique_repo_wide_name", basis="inferred")
        if len(cands) > 1:
            return Resolution(AMBIGUOUS, reason="ambiguous_name", evidence="repo_wide_name", candidates=sorted(s.symbol_id for s in cands))
        return _no("no_definition_in_repo")
