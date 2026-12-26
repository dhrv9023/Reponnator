"""
parsing/languages/typescript_parser.py — TypeScript/TSX Parser

Extends JavaScriptParser. Adds TypeScript-specific patterns:
interfaces, type aliases, enums, abstract classes, access modifiers,
and generic type parameters.
"""

from __future__ import annotations

import re

from parsing import ParsedClass, ParsedFunction
from parsing.languages.javascript_parser import JavaScriptParser
from utils.logger import get_logger

logger = get_logger(__name__)


class TypeScriptParser(JavaScriptParser):
    """TypeScript/TSX language parser — extends JavaScript parser."""

    language_name  = "typescript"
    language_label = "TypeScript"
    _CLASS_QUERY = "[(class_declaration) (abstract_class_declaration) (class)] @class"
    _FIELD_QUERY = "(public_field_definition) @field"

    def extract_classes(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedClass]:
        """Extends JS class extraction with interfaces, enums, abstract classes."""
        classes = super().extract_classes(tree, source_bytes, file_path)

        # Interfaces
        for node, cap in self._safe_query(
            "(interface_declaration name: (type_identifier) @name) @iface",
            tree.root_node,
        ):
            if cap == "iface":
                name_n = node.child_by_field_name("name")
                if not name_n:
                    continue
                name = self.get_node_text(name_n, source_bytes)

                # Heritage (extends for interfaces)
                bases: list[str] = []
                for heritage in node.children:
                    for ch in heritage.named_children if heritage.type in ("extends_clause", "extends_type_clause") else ():
                        bases.append(self.get_node_text(ch, source_bytes))

                classes.append(ParsedClass(
                    name=name, qualified_name=name, file_path=file_path,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    base_classes=bases,
                    is_interface=True,
                    is_abstract=False,
                ))

        # Enums
        for node, cap in self._safe_query(
            "(enum_declaration name: (identifier) @name) @enum",
            tree.root_node,
        ):
            if cap == "enum":
                name_n = node.child_by_field_name("name")
                if not name_n:
                    continue
                name = self.get_node_text(name_n, source_bytes)
                classes.append(ParsedClass(
                    name=name, qualified_name=name, file_path=file_path,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    decorators=["enum"],
                ))

        return classes

    def extract_functions(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedFunction]:
        """Extends JS function extraction with TS access modifiers."""
        fns = super().extract_functions(tree, source_bytes, file_path)

        # Patch is_private based on TypeScript access modifiers
        src = source_bytes.decode("utf-8", errors="replace")
        lines = src.splitlines()
        for fn in fns:
            idx = fn.start_line - 1
            if 0 <= idx < len(lines):
                line = lines[idx]
                if re.match(r"\s*(?:static\s+|readonly\s+)*private\s", line):          # not a constructor's "private x" parameter
                    fn.is_private = True
                elif "public " in line or "protected " in line:
                    # keep as-is (public = not private, protected = not private)
                    pass

        return fns

    def detect_entry_point(self, tree, source_bytes: bytes, file_path: str) -> bool:
        fname = file_path.split("/")[-1].lower()
        src = source_bytes.decode("utf-8", errors="replace")
        return (
            fname in ("index.ts", "index.tsx", "server.ts", "app.ts", "main.ts")
            or "process.argv" in src
        )


class TSXParser(TypeScriptParser):
    """TSX (TypeScript + JSX) parser."""

    language_name  = "tsx"
    language_label = "TypeScript"
