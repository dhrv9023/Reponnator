"""
parsing/__init__.py — Shared Dataclasses and JSON Serialization

All Phase 2 data structures are defined here so every module imports
from a single location.  The ``to_json`` / ``from_json`` utilities
handle serialization of these types to and from disk.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


# ===========================================================================
# Schema versioning
# ===========================================================================

#: Version of the *parser output* (parsed/files/*.json, call_graph.json, entry_points.json,
#: parse_manifest.json).  Bump it whenever a change would make an old artifact misleading
#: if read with the new code.  History:
#:   1 (implicit, no field) — Phases 0/1A: name-only call resolution, bare callee names.
#:   2 — Phase 1B: file-qualified symbol ids, call sites with chains and real lines,
#:       resolved/ambiguous/unresolved edges with reasons, evidence-based entry points.
#:   3 — Phase 5: ``ParsedFile.module_bindings`` (names bound at module level), used to type module-level
#:       instances such as ``job_manager = JobManager()``.
#: ``parse_repository`` re-parses instead of loading a cached manifest whose version differs.
PARSER_SCHEMA_VERSION: int = 4


# ===========================================================================
# Core data structures
# ===========================================================================

@dataclasses.dataclass
class ParsedCallSite:
    """One call expression found in source (Phase 1B).

    ``name`` is the last identifier (the legacy "bare" callee name).  ``chain`` is the
    full dotted expression when it is made only of identifiers (``self.store.save``,
    ``services.payment.process_payment``); for anything else (``get().x()``,
    ``items[0]()``) the receiver is not a plain name chain and ``chain`` is ``""``.

    ``receiver`` is everything before the final ``.name`` (``"self.store"``); it is
    ``"super()"`` for ``super().m()`` and ``"<expr>"`` for other computed receivers.
    ``kind``: ``"direct"`` (``f()``), ``"attribute"`` (``a.b()``), ``"dynamic"``
    (callee is itself an expression, e.g. ``f()()`` or ``table[k]()``).
    """

    name:        str
    line:        int                    # 1-based line of the call expression itself
    chain:       str          = ""
    receiver:    str          = ""
    kind:        str          = "direct"
    column:      int          = 0
    context:     str          = ""      # the source line, stripped and truncated
    assigned_to: str          = ""      # ``x`` in ``x = Call(...)`` (module-level facts)
    in_main_block: bool       = False   # inside ``if __name__ == "__main__":``
    line_exact:  bool         = True    # False for languages whose parser only knows the function start



@dataclasses.dataclass
class ParsedParameter:
    """One parameter of a function / method."""

    name: str
    type_annotation: Optional[str] = None   # None if untyped
    default_value:   Optional[str] = None   # None if no default
    is_variadic:     bool          = False  # *args / **kwargs / ...rest


@dataclasses.dataclass
class ParsedFunction:
    """A fully-extracted function or method from a source file."""

    name:           str
    qualified_name: str             # e.g. "UserService.get_user"
    file_path:      str
    start_line:     int
    end_line:       int
    parameters:     list[ParsedParameter] = dataclasses.field(default_factory=list)
    return_type:    Optional[str]  = None
    docstring:      Optional[str]  = None
    body_preview:   str            = ""     # first 200 chars of body
    full_body:      str            = ""     # complete source (may be "[TRUNCATED]")
    parent_class:   Optional[str]  = None   # None if module-level function
    is_method:      bool           = False
    is_constructor: bool           = False  # __init__, constructor, New()
    is_private:     bool           = False  # _ prefix, private keyword
    is_static:      bool           = False
    is_async:       bool           = False
    decorators:     list[str]      = dataclasses.field(default_factory=list)
    calls:          list[str]      = dataclasses.field(default_factory=list)   # legacy: unique bare callee names
    complexity_score: int          = 0
    # --- Phase 1B ---------------------------------------------------------
    #: Enclosing scope chain, outermost first, dot-joined: "" for module level,
    #: "Signer" for a method, "Signer.sign" for a function nested inside that method.
    #: ``qualified_name`` keeps its older (lossier) meaning for existing consumers.
    scope:          str            = ""
    #: Calls made by THIS function's own body (calls inside nested defs belong to the
    #: nested function).  Empty for parsers that only supply ``calls``.
    call_sites:     list[ParsedCallSite] = dataclasses.field(default_factory=list)
    #: True when the parser filled ``call_sites`` (so an empty list means "makes no calls", not "unknown").
    has_call_sites: bool           = False
    #: Every name this function body (re)binds: ``{"target": "x" | "self.store", "ctor": "Store" | "", "line": n}``.
    #: ``ctor`` is the called name chain when the right-hand side is ``Name(...)`` /
    #: ``mod.Name(...)`` and "" for anything else (loop variables, ``with ... as``, other
    #: expressions).  ``= None`` is not recorded.  Used ONLY for the labelled, inferred
    #: receiver typing in symbol_resolver (``x = Store(); x.save()``).
    bindings:       list[dict]     = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class ParsedClass:
    """A fully-extracted class, struct, interface, or enum."""

    name:                   str
    qualified_name:         str
    file_path:              str
    start_line:             int
    end_line:               int
    docstring:              Optional[str]  = None
    base_classes:           list[str]      = dataclasses.field(default_factory=list)
    implemented_interfaces: list[str]      = dataclasses.field(default_factory=list)
    methods:                list[str]      = dataclasses.field(default_factory=list)  # qualified names
    class_variables:        list[str]      = dataclasses.field(default_factory=list)
    instance_variables:     list[str]      = dataclasses.field(default_factory=list)
    is_abstract:            bool           = False
    is_interface:           bool           = False
    decorators:             list[str]      = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class ParsedImport:
    """One import statement from a source file."""

    file_path:      str
    line_number:    int
    import_type:    str            # "absolute", "relative", "dynamic", "star"
    module:         str            # "os.path", "pandas", "../utils"
    imported_items: list[str]      = dataclasses.field(default_factory=list)
    aliases:        dict[str, str] = dataclasses.field(default_factory=dict)
    is_stdlib:      bool           = False
    is_third_party: bool           = False
    is_local:       bool           = False
    is_conditional: bool           = False  # inside if/try block


@dataclasses.dataclass
class ParsedFile:
    """Complete parse result for one source file."""

    file_path:        str
    language:         str
    sha:              str
    size_bytes:       int
    total_lines:      int
    functions:        list[ParsedFunction] = dataclasses.field(default_factory=list)
    classes:          list[ParsedClass]    = dataclasses.field(default_factory=list)
    imports:          list[ParsedImport]   = dataclasses.field(default_factory=list)
    global_variables: list[str]            = dataclasses.field(default_factory=list)
    module_docstring: Optional[str]        = None
    is_entry_point:   bool                 = False
    has_main_block:   bool                 = False
    has_exports:      bool                 = False
    parse_errors:     list[str]            = dataclasses.field(default_factory=list)
    parse_success:    bool                 = True
    #: Phase 1B: calls executed at import time (module / class body), e.g. ``app = FastAPI()``
    #: or ``main()`` under ``if __name__ == "__main__"``.  Used for entry-point evidence.
    module_call_sites: list[ParsedCallSite] = dataclasses.field(default_factory=list)
    #: Phase 1B: line of an AST-verified ``if __name__ == "__main__":`` (0 = none).
    main_block_line:  int                  = 0
    #: Phase 5: names bound at module level (``{"target", "ctor", "line"}``, same shape as ``ParsedFunction.bindings``;
    #: class bodies excluded).  Empty for languages other than Python and for records written before schema 3.
    module_bindings:  list[dict]           = dataclasses.field(default_factory=list)
    #: Schema of the parser that produced this record (0 = written before versioning, i.e. pre-1B).
    parser_schema:    int                  = 0


@dataclasses.dataclass
class DependencyEdge:
    """One directed dependency from one file to another (or an external package)."""

    from_file:       str
    to_file:         Optional[str]   # None if external dependency
    to_module:       str             # original import string
    dependency_type: str             # "local", "stdlib", "third_party"
    imported_items:  list[str]       = dataclasses.field(default_factory=list)
    line_number:     int             = 0


@dataclasses.dataclass
class CallEdge:
    """One call relationship from one function to a (possibly unknown) target.

    The first seven fields are the Phase 0/1A contract and are unchanged in meaning
    except ``call_line`` (now the real call-site line, see ``line_exact``).

    ``status``: ``"resolved"`` (exactly one target), ``"ambiguous"`` (several candidate
    targets, none chosen — see ``candidates``) or ``"unresolved"`` (no target; see ``reason``).
    ``basis`` (resolved only): ``"established"`` = a language-level fact (same-module
    definition, explicit import, ``self.m()`` inside the defining class, ``Class.m``);
    ``"inferred"`` = a heuristic (the only repo-wide definition of a name nothing else
    explains).  ``evidence`` names the rule that fired.
    """

    caller_file:      str
    caller_function:  str
    caller_qualified: str
    callee_name:      str             # last identifier as it appears in code
    callee_resolved:  Optional[str]   # resolved qualified name if possible
    call_line:        int
    is_resolved:      bool            = False
    # --- Phase 1B ---------------------------------------------------------
    caller_symbol:    str             = ""     # "<file>::<scope>.<name>"
    callee_symbol:    Optional[str]   = None   # same format; None unless status == "resolved"
    callee_chain:     str             = ""     # "self.store.save" ("" if not a plain name chain)
    receiver:         str             = ""
    status:           str             = ""     # resolved | ambiguous | unresolved ("" = pre-1B edge)
    reason:           str             = ""     # why not resolved (see resolution_metrics.REASONS)
    basis:            str             = ""     # established | inferred (resolved only)
    evidence:         str             = ""     # e.g. "import_member", "self_method", "same_module"
    candidates:       list[str]       = dataclasses.field(default_factory=list)   # ambiguous only
    sites:            int             = 1      # call expressions grouped into this edge
    line_exact:       bool            = True
    context:          str             = ""


@dataclasses.dataclass
class DependencyMap:
    """Complete cross-file import dependency graph for a repository."""

    repo_owner:           str
    repo_name:            str
    edges:                list[DependencyEdge]       = dataclasses.field(default_factory=list)
    external_dependencies: list[str]                 = dataclasses.field(default_factory=list)
    local_files:          list[str]                  = dataclasses.field(default_factory=list)
    adjacency:            dict[str, list[str]]       = dataclasses.field(default_factory=dict)
    reverse_adjacency:    dict[str, list[str]]       = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class CallGraph:
    """Complete function-level call graph for a repository."""

    repo_owner:        str
    repo_name:         str
    edges:             list[CallEdge]           = dataclasses.field(default_factory=list)
    nodes:             list[str]                = dataclasses.field(default_factory=list)
    adjacency:         dict[str, list[str]]     = dataclasses.field(default_factory=dict)
    reverse_adjacency: dict[str, list[str]]     = dataclasses.field(default_factory=dict)
    # --- Phase 1B ---------------------------------------------------------
    #: Version of this file's layout (absent in older files == 1).  ``nodes`` /
    #: ``adjacency`` / ``reverse_adjacency`` above stay in *qualified-name* space for
    #: existing consumers (names that collide across files are merged there — a
    #: documented lossy compatibility view).  The collision-free view is ``symbols`` +
    #: ``symbol_adjacency`` + the ``caller_symbol`` / ``callee_symbol`` edge fields.
    schema_version:    int                      = 2
    symbols:           list[dict]               = dataclasses.field(default_factory=list)
    symbol_adjacency:  dict[str, list[str]]     = dataclasses.field(default_factory=dict)
    #: Distinct call expressions seen (one per caller + chain) and how many were Python builtins
    #: (skipped, not edges).  -1 = not recorded (graph written by the legacy builder).
    calls_extracted:   int                      = -1
    builtin_calls_skipped: int                  = -1


@dataclasses.dataclass
class ParseManifest:
    """Summary of a complete Phase 2 parse run."""

    codeautopsy_version:     str
    parse_timestamp:         str
    repo_owner:              str
    repo_name:               str
    total_files_parsed:      int
    total_files_failed:      int
    total_functions_extracted: int
    total_classes_extracted: int
    total_imports_extracted: int
    total_call_edges:        int
    total_dependency_edges:  int
    parse_duration_seconds:  float
    detected_patterns:       list[str]  = dataclasses.field(default_factory=list)
    entry_points:            list[str]  = dataclasses.field(default_factory=list)
    errors:                  list[str]  = dataclasses.field(default_factory=list)
    # Phase 1A: call-resolution measurements (see parsing/resolution_metrics.py).
    # Empty for parse runs made before Phase 1A; consumers must treat {} as "not measured".
    resolution_metrics:      dict       = dataclasses.field(default_factory=dict)
    #: Phase 1B: parser output schema version this manifest (and its sibling artifacts) were
    #: written with.  0 = manifest predates versioning (treated as incompatible).
    schema_version:          int        = 0
    #: Phase 2: counts from repository_evidence.json ({} = evidence extraction did not run or failed).
    evidence_summary:        dict       = dataclasses.field(default_factory=dict)
    #: Phase 3: outcome of building repo_blueprint.json.  ``status`` is complete | partial | failed
    #: ("failed" comes with ``error``); {} = written before Phase 3.
    blueprint_summary:       dict       = dataclasses.field(default_factory=dict)


# ===========================================================================
# JSON serialization helpers
# ===========================================================================

class _DataclassEncoder(json.JSONEncoder):
    """Custom encoder that handles dataclasses, datetime, Path, and sets."""

    def default(self, obj: Any) -> Any:
        if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            return dataclasses.asdict(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, Path):
            return str(obj)
        if isinstance(obj, (set, frozenset)):
            return sorted(obj)
        return super().default(obj)


def to_json(obj: Any, indent: int = 2) -> str:
    """
    Serialize any dataclass (or plain dict/list) to a JSON string.

    Handles nested dataclasses, datetime objects, Path objects, and sets.

    Args:
        obj:    The object to serialize. May be a dataclass, dict, or list.
        indent: JSON indentation level (default 2 for human-readability).

    Returns:
        Pretty-printed JSON string.
    """
    return json.dumps(obj, cls=_DataclassEncoder, indent=indent, ensure_ascii=False)


def save_json(obj: Any, path: Path) -> None:
    """
    Serialize *obj* and write it to *path*, creating parent dirs as needed.

    Args:
        obj:  Object to serialize.
        path: Destination file path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_json(obj), encoding="utf-8")


def load_json(path: Path) -> Any:
    """
    Load and return the parsed JSON content at *path*.

    Args:
        path: Source file path.

    Returns:
        Parsed Python object (dict, list, etc.).

    Raises:
        FileNotFoundError: If path does not exist.
        json.JSONDecodeError: If content is malformed.
    """
    return json.loads(path.read_text(encoding="utf-8"))


__all__ = [
    # Dataclasses
    "ParsedParameter",
    "ParsedFunction",
    "ParsedClass",
    "ParsedImport",
    "ParsedFile",
    "DependencyEdge",
    "CallEdge",
    "DependencyMap",
    "CallGraph",
    "ParseManifest",
    # Serialization
    "to_json",
    "save_json",
    "load_json",
]
