"""
parsing/languages/python_parser.py — Python-specific Tree-sitter Parser

Handles .py, .pyi, .pyw files. Extracts functions (including nested,
async, lambda), classes (including dataclasses, abstract, inner),
imports (absolute, relative, star, conditional), call relationships,
global variables, and entry point detection.

Phase 1B additions (what the call-graph resolver and entry-point finder consume):

* ``ParsedFunction.scope``      enclosing class/function chain ("" | "Cls" | "Cls.method").
* ``ParsedFunction.call_sites`` one ``ParsedCallSite`` per call expression in the function's OWN
  body (nested defs excluded): name, full attribute chain, receiver, real line/column, source line.
  The legacy ``calls`` list (unique bare names, nested included) is unchanged for old consumers.
* ``ParsedFunction.bindings``   names the body (re)binds, with the constructor when the value is
  ``Name(...)`` — evidence for the labelled receiver-type inference.
* ``ParsedFile.module_call_sites`` / ``main_block_line``: import-time calls (``app = FastAPI()``)
  and an AST-verified ``if __name__ == "__main__":`` (the old substring test also fired inside
  docstrings and comments).

Limits: decorators are stored WITHOUT their arguments ("router.get"); call chains are only
recorded when made of plain identifiers (``a().b()`` has receiver ``<expr>``).
"""

from __future__ import annotations

import re
from typing import Optional

from tree_sitter import Node

from config import MAX_FUNCTION_BODY_CHARS
from parsing import (
    ParsedCallSite,
    ParsedClass,
    ParsedFunction,
    ParsedImport,
    ParsedParameter,
)
from parsing.base_parser import BaseParser
from utils.logger import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Tree-sitter query strings (validated against tree-sitter-languages 1.10.2)
# ---------------------------------------------------------------------------

_FUNC_QUERY = """
(function_definition
  name: (identifier) @func.name) @func.def
"""

_CLASS_QUERY = """
(class_definition
  name: (identifier) @class.name) @class.def
"""

_IMPORT_QUERY = """
[
  (import_statement) @import.simple
  (import_from_statement) @import.from
]
"""

_CALL_QUERY = """
[
  (call function: (identifier) @call.direct)
  (call function: (attribute attribute: (identifier) @call.method))
]
"""

_GLOBAL_QUERY = """
(module
  (expression_statement
    (assignment left: (identifier) @global.name)) @global.stmt)
"""

_DECORATOR_QUERY = """
(decorator) @decorator
"""


class PythonParser(BaseParser):
    """
    Python language parser using tree-sitter.

    Handles all standard Python patterns including nested functions,
    class methods, decorators, async functions, type annotations,
    instance variables from __init__, and conditional imports.
    """

    language_name  = "python"
    language_label = "Python"

    # -----------------------------------------------------------------------
    # Abstract method implementations
    # -----------------------------------------------------------------------

    def extract_functions(
        self, tree, source_bytes: bytes, file_path: str
    ) -> list[ParsedFunction]:
        """Extract all function definitions including nested and methods."""
        captures = self._safe_query(_FUNC_QUERY, tree.root_node)
        func_nodes: dict[int, Node] = {}
        func_names: dict[int, str] = {}

        for node, cap in captures:
            if cap == "func.name":
                func_names[node.parent.id] = self.get_node_text(node, source_bytes)
            elif cap == "func.def":
                func_nodes[node.id] = node

        functions: list[ParsedFunction] = []
        for node_id, func_node in func_nodes.items():
            name = func_names.get(node_id, "unknown")
            try:
                fn = self._build_function(func_node, name, source_bytes, file_path)
                functions.append(fn)
            except Exception as exc:
                logger.debug("Error building function %r in %r: %s", name, file_path, exc)

        # Also extract lambdas
        functions.extend(self._extract_lambdas(tree, source_bytes, file_path))
        return functions

    def extract_classes(
        self, tree, source_bytes: bytes, file_path: str
    ) -> list[ParsedClass]:
        """Extract all class definitions."""
        captures = self._safe_query(_CLASS_QUERY, tree.root_node)
        class_nodes: dict[int, Node] = {}
        class_names: dict[int, str] = {}

        for node, cap in captures:
            if cap == "class.name":
                class_names[node.parent.id] = self.get_node_text(node, source_bytes)
            elif cap == "class.def":
                class_nodes[node.id] = node

        classes: list[ParsedClass] = []
        for node_id, cls_node in class_nodes.items():
            name = class_names.get(node_id, "unknown")
            try:
                cls = self._build_class(cls_node, name, source_bytes, file_path)
                classes.append(cls)
            except Exception as exc:
                logger.debug("Error building class %r in %r: %s", name, file_path, exc)

        return classes

    def extract_imports(
        self, tree, source_bytes: bytes, file_path: str
    ) -> list[ParsedImport]:
        """Extract all import statements (simple, from, relative, conditional)."""
        captures = self._safe_query(_IMPORT_QUERY, tree.root_node)
        imports: list[ParsedImport] = []

        for node, cap in captures:
            try:
                parsed = self._parse_import_node(node, cap, source_bytes, file_path)
                if parsed:
                    imports.extend(parsed)
            except Exception as exc:
                logger.debug("Error parsing import in %r: %s", file_path, exc)

        return imports

    def extract_global_variables(
        self, tree, source_bytes: bytes, file_path: str
    ) -> list[str]:
        """Extract module-level variable and constant names."""
        captures = self._safe_query(_GLOBAL_QUERY, tree.root_node)
        names: list[str] = []
        seen: set[str] = set()

        for node, cap in captures:
            if cap == "global.name":
                name = self.get_node_text(node, source_bytes)
                if name and name not in seen:
                    seen.add(name)
                    names.append(name)

        return names

    def detect_entry_point(
        self, tree, source_bytes: bytes, file_path: str
    ) -> bool:
        """Return True if the file contains a main block or is a known entry file."""
        src = source_bytes.decode("utf-8", errors="replace")
        has_main_block = "__name__" in src and "__main__" in src
        fname = file_path.split("/")[-1].lower()
        is_entry_file = fname in (
            "main.py", "app.py", "server.py", "run.py", "cli.py",
            "manage.py", "wsgi.py", "asgi.py", "__main__.py",
        )
        return has_main_block or is_entry_file

    # -----------------------------------------------------------------------
    # Python-specific helpers
    # -----------------------------------------------------------------------

    def _build_function(
        self,
        func_node: Node,
        name: str,
        source_bytes: bytes,
        file_path: str,
    ) -> ParsedFunction:
        """Build a ParsedFunction from a function_definition AST node."""
        start_line = func_node.start_point[0] + 1
        end_line   = func_node.end_point[0] + 1

        # Parent class (if inside class body)
        parent_class = self._find_parent_class(func_node, source_bytes)
        qualified    = f"{parent_class}.{name}" if parent_class else name
        is_method    = parent_class is not None
        is_constructor = name == "__init__" and is_method

        # Async
        is_async = any(c.type == "async" for c in func_node.children)

        # Private: single _ prefix (not dunder)
        is_private = name.startswith("_") and not (
            name.startswith("__") and name.endswith("__") and len(name) > 4
        )

        # Decorators
        decorators = self._get_decorators(func_node, source_bytes)
        is_static  = "staticmethod" in decorators or "classmethod" in decorators

        # Parameters
        params = self._extract_params(func_node, source_bytes)

        # Return type
        return_type = self._get_return_type(func_node, source_bytes)

        # Docstring
        docstring = self.get_docstring(func_node, source_bytes)

        # Body
        full_body    = self.get_node_text(func_node, source_bytes)
        body_preview = full_body[:200]
        if len(full_body) > MAX_FUNCTION_BODY_CHARS:
            full_body = "[TRUNCATED — see source file]"

        # Calls: `calls` keeps the legacy "unique bare names" meaning for old consumers;
        # `call_sites` is the Phase 1B record (chains, receivers, real lines).
        calls = self._extract_calls_in_node(func_node, source_bytes)
        call_sites = self._extract_call_sites(func_node, source_bytes)
        bindings = self._extract_bindings(func_node, source_bytes)
        scope = ".".join(self._scope_chain(func_node, source_bytes))

        # Complexity
        complexity = self.calculate_complexity(func_node, source_bytes)

        return ParsedFunction(
            name=name,
            qualified_name=qualified,
            file_path=file_path,
            start_line=start_line,
            end_line=end_line,
            parameters=params,
            return_type=return_type,
            docstring=docstring,
            body_preview=body_preview,
            full_body=full_body,
            parent_class=parent_class,
            is_method=is_method,
            is_constructor=is_constructor,
            is_private=is_private,
            is_static=is_static,
            is_async=is_async,
            decorators=decorators,
            calls=calls,
            complexity_score=complexity,
            scope=scope,
            call_sites=call_sites,
            has_call_sites=True,
            bindings=bindings,
        )

    def _build_class(
        self,
        cls_node: Node,
        name: str,
        source_bytes: bytes,
        file_path: str,
    ) -> ParsedClass:
        """Build a ParsedClass from a class_definition AST node."""
        start_line = cls_node.start_point[0] + 1
        end_line   = cls_node.end_point[0] + 1

        # Base classes
        base_classes = self._get_base_classes(cls_node, source_bytes)

        # Docstring
        docstring = self.get_docstring(cls_node, source_bytes)

        # Decorators
        decorators = self._get_decorators(cls_node, source_bytes)

        # is_abstract: has @abstractmethod anywhere in body, or ABC in bases
        src_text = self.get_node_text(cls_node, source_bytes)
        is_abstract = (
            "@abstractmethod" in src_text
            or "ABC" in base_classes
            or "ABCMeta" in decorators
        )

        # Collect methods from body
        methods, class_vars, instance_vars = self._collect_class_members(
            cls_node, name, source_bytes
        )

        return ParsedClass(
            name=name,
            qualified_name=name,
            file_path=file_path,
            start_line=start_line,
            end_line=end_line,
            docstring=docstring,
            base_classes=base_classes,
            implemented_interfaces=[],
            methods=methods,
            class_variables=class_vars,
            instance_variables=instance_vars,
            is_abstract=is_abstract,
            is_interface=False,
            decorators=decorators,
        )

    def _parse_import_node(
        self,
        node: Node,
        cap: str,
        source_bytes: bytes,
        file_path: str,
    ) -> list[ParsedImport]:
        """Parse an import_statement or import_from_statement node."""
        line = node.start_point[0] + 1
        is_conditional = self._is_in_conditional_block(node)
        results: list[ParsedImport] = []

        if cap == "import.simple":
            # import os, import pathlib.Path
            for child in node.named_children:
                if child.type in ("dotted_name", "aliased_import"):
                    if child.type == "aliased_import":
                        module_node = child.child_by_field_name("name")
                        alias_node  = child.child_by_field_name("alias")
                        module = self.get_node_text(module_node, source_bytes) if module_node else ""
                        alias  = self.get_node_text(alias_node,  source_bytes) if alias_node  else ""
                        aliases = {alias: module} if alias else {}
                    else:
                        module  = self.get_node_text(child, source_bytes)
                        aliases = {}

                    is_stdlib, is_third, is_local = self.resolve_import_type(module, "Python")
                    results.append(ParsedImport(
                        file_path=file_path,
                        line_number=line,
                        import_type="absolute",
                        module=module,
                        imported_items=[],
                        aliases=aliases,
                        is_stdlib=is_stdlib,
                        is_third_party=is_third,
                        is_local=is_local,
                        is_conditional=is_conditional,
                    ))

        elif cap == "import.from":
            # from os import path, from .utils import helper
            module_node = node.child_by_field_name("module_name")
            if module_node is None:
                # relative import: from . import something
                module = "."
            else:
                module = self.get_node_text(module_node, source_bytes)

            # relative import detection
            is_relative = module.startswith(".") or any(
                c.type == "relative_import" for c in node.children
            )
            # Check for relative_import node
            for c in node.children:
                if c.type == "relative_import":
                    module = self.get_node_text(c, source_bytes)
                    is_relative = True
                    break

            # Collect imported names
            imported_items: list[str] = []
            aliases: dict[str, str] = {}
            for child in node.named_children:
                if child.type == "dotted_name" and child != module_node:
                    imported_items.append(self.get_node_text(child, source_bytes))
                elif child.type == "aliased_import":
                    name_n  = child.child_by_field_name("name")
                    alias_n = child.child_by_field_name("alias")
                    item    = self.get_node_text(name_n,  source_bytes) if name_n  else ""
                    alias   = self.get_node_text(alias_n, source_bytes) if alias_n else ""
                    if item:
                        imported_items.append(item)
                    if alias and item:
                        aliases[alias] = item
                elif child.type == "wildcard_import":
                    imported_items = ["*"]

            import_type = "relative" if is_relative else "absolute"
            is_stdlib, is_third, is_local = self.resolve_import_type(module, "Python")
            if is_relative:
                is_local   = True
                is_stdlib  = False
                is_third   = False

            results.append(ParsedImport(
                file_path=file_path,
                line_number=line,
                import_type=import_type,
                module=module,
                imported_items=imported_items,
                aliases=aliases,
                is_stdlib=is_stdlib,
                is_third_party=is_third,
                is_local=is_local,
                is_conditional=is_conditional,
            ))

        return results

    def _extract_params(self, func_node: Node, source_bytes: bytes) -> list[ParsedParameter]:
        """Extract function parameters with types and defaults."""
        params: list[ParsedParameter] = []
        params_node = func_node.child_by_field_name("parameters")
        if params_node is None:
            return params

        for child in params_node.named_children:
            try:
                params.extend(self._parse_param(child, source_bytes))
            except Exception:
                pass
        return params

    def _parse_param(self, node: Node, source_bytes: bytes) -> list[ParsedParameter]:
        """Parse a single parameter node into ParsedParameter(s)."""
        t = node.type
        name_text = self.get_node_text(node, source_bytes)

        if t == "identifier":
            return [ParsedParameter(name=name_text)]

        if t == "typed_parameter":
            name_n = node.child_by_field_name("name") or node.named_children[0]
            type_n = node.child_by_field_name("type")
            name   = self.get_node_text(name_n, source_bytes) if name_n else name_text
            ann    = self.get_node_text(type_n,  source_bytes) if type_n  else None
            return [ParsedParameter(name=name, type_annotation=ann)]

        if t == "default_parameter":
            name_n    = node.child_by_field_name("name")
            default_n = node.child_by_field_name("value")
            name      = self.get_node_text(name_n,    source_bytes) if name_n    else name_text
            default   = self.get_node_text(default_n, source_bytes) if default_n else None
            return [ParsedParameter(name=name, default_value=default)]

        if t == "typed_default_parameter":
            name_n    = node.child_by_field_name("name")
            type_n    = node.child_by_field_name("type")
            default_n = node.child_by_field_name("value")
            name      = self.get_node_text(name_n,    source_bytes) if name_n    else name_text
            ann       = self.get_node_text(type_n,    source_bytes) if type_n    else None
            default   = self.get_node_text(default_n, source_bytes) if default_n else None
            return [ParsedParameter(name=name, type_annotation=ann, default_value=default)]

        if t in ("list_splat_pattern", "dictionary_splat_pattern"):
            inner = node.named_children[0] if node.named_children else node
            name  = self.get_node_text(inner, source_bytes)
            return [ParsedParameter(name=name, is_variadic=True)]

        return []

    def _get_return_type(self, func_node: Node, source_bytes: bytes) -> Optional[str]:
        """Extract the return type annotation if present."""
        rt = func_node.child_by_field_name("return_type")
        return self.get_node_text(rt, source_bytes).lstrip("->").strip() if rt else None

    def _get_decorators(self, node: Node, source_bytes: bytes) -> list[str]:
        """Collect decorator names applied to a function or class node."""
        decorators: list[str] = []
        # Walk previous siblings
        parent = node.parent
        if parent is None:
            return decorators
        found = False
        for child in parent.children:
            if child.id == node.id:
                found = True
                break
            if child.type == "decorator":
                # Get everything after the '@'
                text = self.get_node_text(child, source_bytes).lstrip("@").strip()
                # Take only the first line (decorator args omitted)
                text = text.splitlines()[0].split("(")[0].strip()
                decorators.append(text)
        return decorators if found else []

    def _get_base_classes(self, cls_node: Node, source_bytes: bytes) -> list[str]:
        """Extract parent class names from a class definition."""
        bases: list[str] = []
        args = cls_node.child_by_field_name("superclasses")
        if args is None:
            return bases
        for child in args.named_children:
            if child.type not in ("comment",):
                text = self.get_node_text(child, source_bytes).strip()
                if text:
                    bases.append(text)
        return bases

    def _find_parent_class(self, func_node: Node, source_bytes: bytes) -> Optional[str]:
        """Walk up the AST to find if this function is inside a class body."""
        node = func_node.parent
        while node is not None:
            if node.type == "class_definition":
                name_node = node.child_by_field_name("name")
                if name_node:
                    return self.get_node_text(name_node, source_bytes)
            if node.type == "module":
                break
            node = node.parent
        return None

    def _collect_class_members(
        self, cls_node: Node, class_name: str, source_bytes: bytes
    ) -> tuple[list[str], list[str], list[str]]:
        """
        Return (method_qnames, class_vars, instance_vars) for a class node.
        """
        methods: list[str] = []
        class_vars: list[str] = []
        instance_vars: list[str] = []

        body = cls_node.child_by_field_name("body")
        if body is None:
            return methods, class_vars, instance_vars

        for child in body.named_children:
            if child.type == "function_definition":
                name_n = child.child_by_field_name("name")
                if name_n:
                    mname = self.get_node_text(name_n, source_bytes)
                    methods.append(f"{class_name}.{mname}")
                    # Instance vars from __init__
                    if mname == "__init__":
                        instance_vars.extend(
                            self._collect_self_assignments(child, source_bytes)
                        )
            elif child.type in ("expression_statement", "assignment"):
                # Class-level variable
                target = child.child_by_field_name("left") or (
                    child.named_children[0] if child.named_children else None
                )
                if target and target.type == "identifier":
                    class_vars.append(self.get_node_text(target, source_bytes))

        return methods, class_vars, instance_vars

    def _collect_self_assignments(self, init_node: Node, source_bytes: bytes) -> list[str]:
        """Find self.x = … assignments inside __init__."""
        names: list[str] = []
        body = init_node.child_by_field_name("body")
        if body is None:
            return names

        for stmt in body.children:
            if stmt.type in ("expression_statement",):
                for child in stmt.named_children:
                    if child.type == "assignment":
                        left = child.child_by_field_name("left")
                        if left and left.type == "attribute":
                            obj = left.child_by_field_name("object")
                            attr = left.child_by_field_name("attribute")
                            if obj and self.get_node_text(obj, source_bytes) == "self":
                                if attr:
                                    names.append(self.get_node_text(attr, source_bytes))
        return names

    def _extract_calls_in_node(self, func_node: Node, source_bytes: bytes) -> list[str]:
        """Extract all function/method call names within a function body."""
        captures = self._safe_query(_CALL_QUERY, func_node)
        calls: list[str] = []
        seen: set[str] = set()
        for node, cap in captures:
            name = self.get_node_text(node, source_bytes)
            if name and name not in seen:
                seen.add(name)
                calls.append(name)
        return calls

    # -----------------------------------------------------------------------
    # Phase 1B: scopes and call sites
    # -----------------------------------------------------------------------

    def _scope_chain(self, node: Node, source_bytes: bytes) -> list[str]:
        """Names of the classes/functions enclosing ``node``, outermost first.

        ``def m`` in ``class A`` -> ``["A"]``; ``def inner`` inside that method ->
        ``["A", "m"]``.  Together with the function's own name this is its position in
        the file's scope tree, which is what makes a symbol id unique even when a
        nested function shares a name with a module-level one.
        """
        chain: list[str] = []
        cur = node.parent
        while cur is not None:
            if cur.type in ("class_definition", "function_definition"):
                name_node = cur.child_by_field_name("name")
                if name_node is not None:
                    chain.append(self.get_node_text(name_node, source_bytes))
            cur = cur.parent
        chain.reverse()
        return chain

    @staticmethod
    def _name_chain(node: Optional[Node], source_bytes: bytes) -> Optional[list[str]]:
        """``a.b.c`` -> ``["a", "b", "c"]`` when it is only identifiers and dots, else None."""
        parts: list[str] = []
        cur = node
        while cur is not None:
            if cur.type == "identifier":
                parts.append(source_bytes[cur.start_byte:cur.end_byte].decode("utf-8", errors="replace"))
                parts.reverse()
                return parts
            if cur.type == "attribute":
                attr = cur.child_by_field_name("attribute")
                if attr is None:
                    return None
                parts.append(source_bytes[attr.start_byte:attr.end_byte].decode("utf-8", errors="replace"))
                cur = cur.child_by_field_name("object")
                continue
            return None
        return None

    def _call_site_from(
        self, call: Node, source_bytes: bytes, lines: list[str], in_main_block: bool = False
    ) -> ParsedCallSite:
        """Describe one ``call`` AST node (name, chain, receiver, line, context)."""
        fn = call.child_by_field_name("function")
        line_no = call.start_point[0] + 1
        context = lines[line_no - 1].strip()[:160] if 0 < line_no <= len(lines) else ""
        name = chain = receiver = ""
        kind = "dynamic"
        if fn is not None and fn.type == "identifier":
            name = chain = self.get_node_text(fn, source_bytes)
            kind = "direct"
        elif fn is not None and fn.type == "attribute":
            kind = "attribute"
            attr = fn.child_by_field_name("attribute")
            obj = fn.child_by_field_name("object")
            name = self.get_node_text(attr, source_bytes) if attr is not None else ""
            parts = self._name_chain(obj, source_bytes)
            if parts is not None:
                receiver = ".".join(parts)
                chain = f"{receiver}.{name}"
            elif (obj is not None and obj.type == "call"
                  and self._call_target_text(obj, source_bytes) == "super"):
                receiver = "super()"
            else:
                receiver = "<expr>"
        else:
            receiver = "<expr>"
        assigned = ""
        parent = call.parent
        if parent is not None and parent.type == "assignment" and parent.child_by_field_name("right") == call:
            left = parent.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                assigned = self.get_node_text(left, source_bytes)
        return ParsedCallSite(
            name=name, line=line_no, chain=chain, receiver=receiver, kind=kind,
            column=call.start_point[1], context=context, assigned_to=assigned,
            in_main_block=in_main_block,
        )

    def _call_target_text(self, call: Node, source_bytes: bytes) -> str:
        fn = call.child_by_field_name("function")
        return self.get_node_text(fn, source_bytes) if fn is not None and fn.type == "identifier" else ""

    def _extract_call_sites(self, func_node: Node, source_bytes: bytes) -> list[ParsedCallSite]:
        """Calls made by this function's own body, in source order.

        Calls inside a nested ``def`` / ``class`` are NOT included: they are made by that
        nested function (which is extracted separately).  The legacy ``calls`` list does
        include them; the difference is deliberate — attributing them to the outer
        function would create call edges that never happen.
        """
        lines = source_bytes.decode("utf-8", errors="replace").splitlines()
        sites: list[ParsedCallSite] = []
        body = func_node.child_by_field_name("body")
        stack = [body] if body is not None else []
        # Depth-first, left-to-right so `sites` is in source order.
        while stack:
            node = stack.pop()
            if node.type in ("function_definition", "class_definition"):
                continue
            if node.type == "call":
                sites.append(self._call_site_from(node, source_bytes, lines))
            stack.extend(reversed(node.children))
        return sites

    def extract_module_bindings(self, tree, source_bytes: bytes, file_path: str) -> list[dict]:
        """Names bound at module level, outside functions and class bodies (same shape as function bindings)."""
        return self._bindings_below(tree.root_node, source_bytes)

    def _extract_bindings(self, func_node: Node, source_bytes: bytes) -> list[dict]:
        """Names bound in this function's own body (nested defs excluded); see ``ParsedFunction.bindings``."""
        body = func_node.child_by_field_name("body")
        return self._bindings_below(body, source_bytes) if body is not None else []

    def _bindings_below(self, start: Node, source_bytes: bytes) -> list[dict]:
        out: list[dict] = []
        stack = [start]

        def add(target: Optional[Node], ctor: str, line: int) -> None:
            if target is None:
                return
            if target.type == "identifier":
                out.append({"target": self.get_node_text(target, source_bytes), "ctor": ctor, "line": line})
            elif target.type == "attribute":
                parts = self._name_chain(target, source_bytes)
                if parts and parts[0] in ("self", "cls"):
                    out.append({"target": ".".join(parts), "ctor": ctor, "line": line})
            elif target.type in ("pattern_list", "tuple_pattern", "list_pattern", "tuple", "list"):
                for child in target.named_children:
                    add(child, "", line)

        while stack:
            node = stack.pop()
            if node.type in ("function_definition", "class_definition"):
                continue
            line = node.start_point[0] + 1
            if node.type == "assignment":
                right = node.child_by_field_name("right")
                if right is not None and right.type == "none":
                    pass                                   # `x = None` says nothing about x's eventual type
                elif right is not None and right.type == "call":
                    fn = right.child_by_field_name("function")
                    parts = self._name_chain(fn, source_bytes) if fn is not None else None
                    add(node.child_by_field_name("left"), ".".join(parts) if parts else "", line)
                else:
                    add(node.child_by_field_name("left"), "", line)
            elif node.type == "augmented_assignment":
                add(node.child_by_field_name("left"), "", line)
            elif node.type in ("for_statement", "for_in_clause"):
                add(node.child_by_field_name("left"), "", line)
            elif node.type in ("as_pattern", "as_pattern_target"):
                for child in node.named_children:
                    if child.type == "as_pattern_target" or child.type == "identifier":
                        add(child.named_children[0] if child.type == "as_pattern_target" and child.named_children else child, "", line)
            elif node.type == "named_expression":
                add(node.child_by_field_name("name"), "", line)
            elif node.type == "except_clause":
                for child in node.named_children:
                    if child.type == "identifier":
                        add(child, "", line)
            stack.extend(reversed(node.children))
        return out

    def extract_module_call_sites(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedCallSite]:
        """Calls executed when the module is imported/run (outside any ``def``)."""
        lines = source_bytes.decode("utf-8", errors="replace").splitlines()
        sites: list[ParsedCallSite] = []
        stack: list[tuple[Node, bool]] = [(tree.root_node, False)]
        while stack:
            node, in_main = stack.pop()
            if node.type == "function_definition":
                # Decorators are siblings (decorated_definition), so skipping the def skips only its body.
                continue
            if node.type == "if_statement" and self._is_main_guard(node, source_bytes):
                in_main = True
            if node.type == "call":
                sites.append(self._call_site_from(node, source_bytes, lines, in_main_block=in_main))
            stack.extend((c, in_main) for c in reversed(node.children))
        return sites

    def _is_main_guard(self, if_node: Node, source_bytes: bytes) -> bool:
        """True for ``if __name__ == "__main__":`` (either operand order, any quote style)."""
        cond = if_node.child_by_field_name("condition")
        if cond is None or cond.type != "comparison_operator":
            return False
        text = self.get_node_text(cond, source_bytes)
        compact = text.replace(" ", "")
        return compact in ('__name__=="__main__"', "__name__=='__main__'",
                           '"__main__"==__name__', "'__main__'==__name__")

    def find_main_block_line(self, tree, source_bytes: bytes) -> int:
        """Line of the first top-level ``if __name__ == "__main__":`` (0 when absent).

        Replaces the older substring test (``"__name__" in src and "__main__" in src``),
        which also fired on comments, docstrings and unrelated code.
        """
        for child in tree.root_node.children:
            if child.type == "if_statement" and self._is_main_guard(child, source_bytes):
                return child.start_point[0] + 1
        return 0

    def _extract_lambdas(
        self, tree, source_bytes: bytes, file_path: str
    ) -> list[ParsedFunction]:
        """Extract lambda functions with auto-generated names."""
        q_str = "(lambda) @lambda"
        captures = self._safe_query(q_str, tree.root_node)
        lambdas: list[ParsedFunction] = []
        for node, _ in captures:
            line = node.start_point[0] + 1
            name = f"lambda_line_{line}"
            body = self.get_node_text(node, source_bytes)
            lambdas.append(ParsedFunction(
                name=name,
                qualified_name=name,
                file_path=file_path,
                start_line=line,
                end_line=node.end_point[0] + 1,
                body_preview=body[:200],
                full_body=body,
                is_private=False,
            ))
        return lambdas

    def _is_in_conditional_block(self, node: Node) -> bool:
        """Return True if an import node is inside an if or try block."""
        parent = node.parent
        while parent is not None:
            if parent.type in ("if_statement", "try_statement"):
                return True
            if parent.type == "module":
                break
            parent = parent.parent
        return False
