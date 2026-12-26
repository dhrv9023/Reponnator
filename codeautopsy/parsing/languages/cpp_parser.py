"""
parsing/languages/cpp_parser.py — C and C++ Parser

Handles .c, .h, .cpp, .cc, .cxx, .hpp, .hxx files.
Uses the 'cpp' grammar for C++ files and 'c' grammar for pure C files.
Extracts function definitions, class/struct declarations, includes,
preprocessor macros, and entry point detection.
"""

from __future__ import annotations

import re

from parsing import ParsedClass, ParsedFunction, ParsedImport, ParsedParameter
from parsing.base_parser import BaseParser
from config import MAX_FUNCTION_BODY_CHARS
from utils.logger import get_logger

logger = get_logger(__name__)

# C++ grammar handles both C and C++ files in tree-sitter-languages
_CPP_EXTENSIONS = frozenset({".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".h++"})
_C_EXTENSIONS   = frozenset({".c", ".h"})

# Known third-party C/C++ library prefix indicators
_KNOWN_THIRD_PARTY_PREFIXES = ("boost/", "gtest/", "eigen/", "opencv/", "qt")


# A ".h" file can be C or C++.  These do not occur in C, outside comments and strings.
_ONLY_CPP = re.compile(r"^\s*(?:class\s+\w+[^;{]*\{|namespace\b[^;{]*\{|template\s*<|using\s+\w|(?:public|private|protected)\s*:)", re.M)
_NOT_CODE = re.compile(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\\n])*\"", re.S)


def _plain(name: str) -> str:
    """A name without its template arguments: "Stack<T>::push" is "Stack::push"."""
    while (shorter := re.sub(r"<[^<>]*>", "", name)) != name:
        name = shorter
    return re.sub(r"\s+", "", name)


class CppParser(BaseParser):
    """C and C++ language parser."""

    language_label = "C++"  # Used for C++ files; overridden for C below

    def __init__(self, file_extension: str = ".cpp") -> None:
        super().__init__()
        ext = file_extension.lower()
        if ext in _C_EXTENSIONS:
            self.language_name  = "c"
            self.language_label = "C"
        else:
            self.language_name  = "cpp"
            self.language_label = "C++"

        self._as_cpp = CppParser(".hpp") if ext == ".h" else None

    def parse_file(self, file_path: str, source_code: str):
        if self._as_cpp and _ONLY_CPP.search(_NOT_CODE.sub(" ", source_code)):
            return self._as_cpp.parse_file(file_path, source_code)
        return super().parse_file(file_path, source_code)

    def extract_functions(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedFunction]:
        fns: list[ParsedFunction] = []

        for node, cap in self._safe_query(
            "(function_definition) @func", tree.root_node
        ):
            if cap != "func":
                continue
            try:
                parent_class, name = self._qualified_name(node, source_bytes)
                if not name:
                    continue
                src = self.get_node_text(node, source_bytes)
                qualified = f"{parent_class}.{name}" if parent_class else name
                is_private = self._check_access_private(node, source_bytes)

                fns.append(ParsedFunction(
                    name=name, qualified_name=qualified, file_path=file_path,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    body_preview=src[:200],
                    full_body=src if len(src) <= MAX_FUNCTION_BODY_CHARS else "[TRUNCATED]",
                    parent_class=parent_class, is_method=parent_class is not None,
                    is_constructor=name == parent_class if parent_class else False,
                    is_private=is_private,
                    complexity_score=self.calculate_complexity(node, source_bytes),
                ))
            except Exception as exc:
                logger.debug("Error building C/C++ function in %r: %s", file_path, exc)

        return fns

    def extract_classes(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedClass]:
        classes: list[ParsedClass] = []

        kinds = ("struct_specifier",) if self.language_name == "c" else ("class_specifier", "struct_specifier")      # C has no classes to ask for
        for node, _ in (found for kind in kinds for found in self._safe_query(f"({kind}) @type", tree.root_node)):
            name = self._class_name(node, source_bytes)
            body = node.child_by_field_name("body")
            if not name or body is None:                 # "struct stat s;" uses a type, it does not define one
                continue
            bases = [_plain(self.get_node_text(base, source_bytes))
                     for clause in node.children if clause.type == "base_class_clause"
                     for base in clause.named_children if base.type in ("type_identifier", "qualified_identifier", "template_type")]
            methods = [f"{name}.{self._qualified_name(m, source_bytes)[1]}" for m in self._members(body) if m.type == "function_definition"]
            classes.append(ParsedClass(
                name=name, qualified_name=name, file_path=file_path,
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                base_classes=bases, methods=[m for m in methods if not m.endswith(".")],
                is_abstract=bool(re.search(r"\)[\w\s]*=\s*0\s*;", self.get_node_text(node, source_bytes))),
            ))

        return classes

    def extract_imports(self, tree, source_bytes: bytes, file_path: str) -> list[ParsedImport]:
        imports: list[ParsedImport] = []
        for node, cap in self._safe_query("(preproc_include) @include", tree.root_node):
            if cap != "include":
                continue
            src = self.get_node_text(node, source_bytes)
            # #include <stdio.h> or #include "myfile.h"
            if "<" in src:
                module = src.split("<")[1].split(">")[0].strip()
                is_local = False
                is_stdlib = not any(module.startswith(p) for p in _KNOWN_THIRD_PARTY_PREFIXES)
                is_third  = not is_stdlib
            elif '"' in src:
                module    = src.split('"')[1]
                is_local  = True
                is_stdlib = False
                is_third  = False
            else:
                continue

            imports.append(ParsedImport(
                file_path=file_path, line_number=node.start_point[0] + 1,
                import_type="relative" if is_local else "absolute",
                module=module, is_stdlib=is_stdlib, is_third_party=is_third, is_local=is_local,
            ))

        return imports

    def extract_global_variables(self, tree, source_bytes: bytes, file_path: str) -> list[str]:
        names: list[str] = []
        for node, cap in self._safe_query("(preproc_def name: (identifier) @name) @def", tree.root_node):
            if cap == "name":
                names.append(self.get_node_text(node, source_bytes))
        return names

    def detect_entry_point(self, tree, source_bytes: bytes, file_path: str) -> bool:
        src = source_bytes.decode("utf-8", errors="replace")
        return "int main(" in src

    # A declarator wraps the name in what the function returns: "T* top() const" is pointer > function > name.
    _WRAPPERS = ("function_declarator", "pointer_declarator", "reference_declarator", "parenthesized_declarator", "attributed_declarator")

    def _qualified_name(self, node, source_bytes: bytes) -> tuple[str | None, str]:
        """(class, name) of a function_definition; the class is the one written before "::", or the one around it."""
        at = node.child_by_field_name("declarator")
        while at is not None and at.type in self._WRAPPERS:
            at = at.child_by_field_name("declarator") or next((c for c in at.named_children if c.type.endswith(("declarator", "identifier", "_name", "operator_cast"))), None)
        if at is None:
            return None, ""
        if at.type == "operator_cast":
            to = at.child_by_field_name("type")
            name = f"operator {self.get_node_text(to, source_bytes)}" if to else ""
        elif at.type in ("identifier", "field_identifier", "qualified_identifier", "destructor_name", "operator_name", "template_function", "template_method"):
            name = _plain(self.get_node_text(at, source_bytes)) if at.type != "operator_name" else self.get_node_text(at, source_bytes)
        else:
            return None, ""
        if "::" in name:
            scope, name = name.rsplit("::", 1)
            return scope.rsplit("::", 1)[-1] or None, name
        return self._enclosing_class(node, source_bytes), name

    def _class_name(self, node, source_bytes: bytes) -> str:
        name = node.child_by_field_name("name")
        return _plain(self.get_node_text(name, source_bytes)).rsplit("::", 1)[-1] if name else ""

    def _enclosing_class(self, node, source_bytes: bytes) -> str | None:
        n = node.parent
        while n:
            if n.type in ("class_specifier", "struct_specifier"):
                return self._class_name(n, source_bytes) or None
            n = n.parent
        return None

    @staticmethod
    def _members(body):
        """The members of a class body, looking through "template <...>"."""
        for child in body.named_children:
            yield from ([c for c in child.named_children] if child.type == "template_declaration" else [child])

    def _check_access_private(self, node, source_bytes: bytes) -> bool:
        """Private by the last "private:" or "public:" above it in the class, or by default in a class."""
        while node.parent and node.parent.type == "template_declaration":
            node = node.parent
        body = node.parent
        if body is None or body.type != "field_declaration_list":
            return False
        at = node.prev_sibling
        while at:
            if at.type == "access_specifier":
                return self.get_node_text(at, source_bytes).strip().startswith("private")
            at = at.prev_sibling
        return body.parent is not None and body.parent.type == "class_specifier"
