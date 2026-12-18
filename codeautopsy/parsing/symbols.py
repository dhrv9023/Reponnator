"""
parsing/symbols.py — stable symbol identity and the repository symbol index (Phase 1B).

Symbol id format (the data contract)
------------------------------------
``<file_path>::<local_name>`` where ``file_path`` is the repo-relative POSIX path from
the manifest and ``local_name`` is the function's position in its file's scope tree::

    app/services/payment.py::process_payment            module-level function
    app/services/payment.py::PaymentService.charge      method
    app/services/payment.py::PaymentService.charge.fmt  function nested in that method

Properties the rest of the system relies on:

* deterministic — a pure function of (file, scope, name); no UUIDs, no counters, no
  dependence on iteration order, so re-indexing the same commit gives the same ids;
* unique per definition site — two files may both define ``process_payment`` and they
  get different ids (the old name-keyed index merged them);
* when ONE scope defines the same name more than once (``typing.overload`` stubs,
  ``try: def f ... except: def f``) the id is shared by all of them, so the canonical
  one (the last definition that is not an ``@overload``) keeps the plain id and the
  others get ``#L<start_line>`` appended.  Resolution only ever targets canonical ids.

``qualified_name`` (``Class.method``, no file) is kept on every record for the older
consumers (chunk metadata, RAG, golden references); it is NOT unique across files.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from typing import Iterable, Optional

from parsing import ParsedClass, ParsedFile, ParsedFunction


def make_symbol_id(file_path: str, scope: str, name: str) -> str:
    """Build ``<file>::<scope>.<name>`` (or ``<file>::<name>`` at module level)."""
    return f"{file_path}::{scope + '.' if scope else ''}{name}"


def split_symbol_id(symbol_id: str) -> tuple[str, str]:
    """Inverse of :func:`make_symbol_id` -> ``(file_path, local_name)`` (``#L..`` suffix kept)."""
    file_path, _, local = symbol_id.partition("::")
    return file_path, local


def function_scope(fn: ParsedFunction) -> str:
    """Scope of ``fn``: the parser's scope chain, or the class name for parsers without one."""
    return fn.scope if fn.scope else (fn.parent_class or "")


@dataclasses.dataclass
class Symbol:
    """One function/method definition site."""

    symbol_id:      str
    file_path:      str
    name:           str
    scope:          str                 # "" | "Class" | "Class.method" | "outer" ...
    qualified_name: str                 # legacy, not unique across files
    kind:           str                 # "function" | "method" | "class"
    start_line:     int
    end_line:       int
    language:       str
    canonical:      bool = True         # False for shadowed redefinitions / overload stubs

    @property
    def local_name(self) -> str:
        return f"{self.scope}.{self.name}" if self.scope else self.name

    def to_dict(self) -> dict:
        return {
            "symbol_id": self.symbol_id, "qualified_name": self.qualified_name, "file_path": self.file_path,
            "name": self.name, "scope": self.scope, "kind": self.kind,
            "start_line": self.start_line, "end_line": self.end_line,
        }


def _is_overload(fn: ParsedFunction) -> bool:
    return any(d.rstrip("() ").split(".")[-1].lstrip("@") == "overload" for d in fn.decorators)


class SymbolIndex:
    """Lookup tables over every function and class in the repository.

    Built once from the parsed files.  All lookups return *canonical* symbols only.

    Attributes:
        symbols:    symbol_id -> Symbol (including non-canonical ones).
        by_file:    file -> [Symbol] in definition order.
        module_funcs[file][name]:       module-level function in that file.
        methods[(file, class)][name]:   method directly defined in that class body.
        nested[(file, scope)][name]:    function defined directly inside function ``scope``.
        classes[file][name]:            ParsedClass.
        function_scopes[file]:          local names of functions (tells function scope from class scope).
        global_funcs[name]:             canonical module-level functions with that name, repo-wide.
        global_classes[name]:           (file, class) pairs with that name, repo-wide.
    """

    def __init__(self, parsed_files: Iterable[ParsedFile]):
        self.symbols: dict[str, Symbol] = {}
        self.by_file: dict[str, list[Symbol]] = defaultdict(list)
        self.module_funcs: dict[str, dict[str, Symbol]] = defaultdict(dict)
        self.methods: dict[tuple[str, str], dict[str, Symbol]] = defaultdict(dict)
        self.nested: dict[tuple[str, str], dict[str, Symbol]] = defaultdict(dict)
        self.classes: dict[str, dict[str, ParsedClass]] = defaultdict(dict)
        self.function_scopes: dict[str, set[str]] = defaultdict(set)
        self.global_funcs: dict[str, list[Symbol]] = defaultdict(list)
        self.global_classes: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.class_symbols: dict[tuple[str, str], Symbol] = {}   # (file, class) -> class Symbol
        self.fn_by_symbol: dict[str, ParsedFunction] = {}
        self.caller_symbol: dict[int, Symbol] = {}   # id(ParsedFunction) -> its Symbol

        for pf in parsed_files:
            for cls in pf.classes:
                self.classes[pf.file_path][cls.name] = cls
                self.global_classes[cls.name].append((pf.file_path, cls.name))
                # A class is a symbol too: calling it (``Foo()``) targets its ``__init__`` when there is one and
                # the class itself otherwise.  Id = ``<file>::<ClassName>``; a later same-named class in the same
                # file (nested / redefined) replaces the earlier one, which keeps ``#L<line>`` ids.
                sid = make_symbol_id(pf.file_path, "", cls.name)
                prev = self.class_symbols.get((pf.file_path, cls.name))
                if prev is not None:
                    self.symbols[f"{sid}#L{prev.start_line}"] = dataclasses.replace(
                        prev, symbol_id=f"{sid}#L{prev.start_line}", canonical=False)
                csym = Symbol(symbol_id=sid, file_path=pf.file_path, name=cls.name, scope="", qualified_name=cls.qualified_name,
                              kind="class", start_line=cls.start_line, end_line=cls.end_line, language=pf.language)
                self.class_symbols[(pf.file_path, cls.name)] = csym
                self.symbols[sid] = csym
            self._index_file(pf)

    # ------------------------------------------------------------------
    def _index_file(self, pf: ParsedFile) -> None:
        groups: dict[str, list[ParsedFunction]] = defaultdict(list)
        for fn in pf.functions:
            groups[make_symbol_id(pf.file_path, function_scope(fn), fn.name)].append(fn)

        class_names = set(self.classes.get(pf.file_path, {}))
        for sid, fns in groups.items():
            # Canonical definition = last one that is not an @overload stub (it is the one
            # that exists at run time); if all are stubs, the last.
            real = [f for f in fns if not _is_overload(f)] or fns
            canonical_fn = real[-1]
            for fn in fns:
                is_canon = fn is canonical_fn
                symbol_id = sid if is_canon else f"{sid}#L{fn.start_line}"
                scope = function_scope(fn)
                sym = Symbol(
                    symbol_id=symbol_id, file_path=pf.file_path, name=fn.name, scope=scope,
                    qualified_name=fn.qualified_name,
                    kind="method" if scope in class_names else "function",
                    start_line=fn.start_line, end_line=fn.end_line, language=pf.language, canonical=is_canon,
                )
                self.symbols[symbol_id] = sym
                self.by_file[pf.file_path].append(sym)
                self.fn_by_symbol[symbol_id] = fn
                self.caller_symbol[id(fn)] = sym
                if not is_canon:
                    continue
                if scope == "":
                    self.module_funcs[pf.file_path][fn.name] = sym
                    self.global_funcs[fn.name].append(sym)
                elif scope in class_names:
                    self.methods[(pf.file_path, scope)][fn.name] = sym
                else:
                    self.nested[(pf.file_path, scope)][fn.name] = sym
        for sym in self.by_file.get(pf.file_path, []):
            if sym.canonical:
                self.function_scopes[pf.file_path].add(sym.local_name)

    # ------------------------------------------------------------------
    def symbol_for(self, fn: ParsedFunction) -> Symbol:
        """The Symbol of a ParsedFunction object that was indexed."""
        return self.caller_symbol[id(fn)]

    def all_symbols(self) -> list[Symbol]:
        """Every symbol, sorted by (file, start_line, id) so output order is deterministic."""
        return sorted(self.symbols.values(), key=lambda s: (s.file_path, s.start_line, s.symbol_id))
