"""
tests/test_phase1b_resolution.py — Phase 1B: symbol ids, call sites, cross-file resolution,
class/receiver resolution, schema versioning.

Method: the synthetic repository ``SHOP`` is written by hand together with the exact set of
call relationships it contains.  It goes through the production pipeline (real Tree-sitter
parse, ``parse_repository``).  We then measure

* **precision** = resolved edges that are in the expected set / all resolved edges
* **recall**    = expected edges that were resolved / all expected edges

and also assert, call by call, that traps (duplicate names, parameters called like a function,
unknown receivers) are NOT linked.  A higher resolution rate is never the goal by itself.
"""

from __future__ import annotations

import json

import pytest

from graph.call_graph_schema import SUPPORTED_SCHEMA_VERSION, UnsupportedSchemaVersion, normalize_call_graph
from parsing import PARSER_SCHEMA_VERSION
from parsing.parse_orchestrator import parse_repository
from parsing.symbols import make_symbol_id, split_symbol_id
from tests.repo_fixtures import dedent, edge_for, parse, precision_recall, resolved_pairs

PAY = "shop/services/payment.py"
HLP = "shop/utils/helpers.py"
ORD = "shop/orders.py"
API = "shop/api.py"

SHOP = {
    "shop/__init__.py": "",
    "shop/services/__init__.py": "from .payment import process_payment\n",
    PAY: """
        def validate_card():
            pass

        def process_payment():
            validate_card()

        def helper_fmt():
            pass

        class Store:
            def save(self):
                pass

        class PaymentService:
            def __init__(self):
                self.store = Store()

            def charge(self):
                self.validate()
                self.store.save()
                helper_fmt()

            def validate(self):
                pass

        class RetryPayment(PaymentService):
            def charge(self):
                super().charge()
                self.validate()
    """,
    "shop/utils/__init__.py": "",
    HLP: """
        def transform():
            pass

        def process_payment():
            pass

        def callback():
            pass
    """,
    ORD: """
        from shop.services.payment import process_payment
        from shop.services.payment import PaymentService as PS
        import shop.utils.helpers as helpers
        import shop.services.payment

        def create_order():
            process_payment()
            helpers.transform()
            helpers.process_payment()
            shop.services.payment.process_payment()
            svc = PS()
            PS.validate(svc)
            svc.charge()
            print("done")

        def outer():
            def inner():
                pass
            inner()
    """,
    API: """
        from .orders import create_order
        from . import orders
        from .services import process_payment as pay

        def handler():
            create_order()
            orders.create_order()
            pay()
            undefined_thing()

        def run(callback):
            callback()

        def dyn(table):
            table["k"]()
    """,
    "shop/traps.py": """
        from shop.services.payment import PaymentService, Store

        class Holder:
            def __init__(self, flag):
                self.thing = PaymentService()
                if flag:
                    self.thing = Store()
            def go(self):
                self.thing.validate()

        def reassigned(flag):
            x = PaymentService()
            if flag:
                x = Store()
            x.validate()

        def rebound_to_unknown():
            y = PaymentService()
            y = make_something()
            y.validate()

        def annotated(p: PaymentService, q, r: "Store"):
            p.validate()
            q.validate()
            r.save()

        def loop_var():
            for svc in [PaymentService()]:
                svc.validate()
    """,
    "shop/jobs.py": """
        def run_job():
            process_payment()
    """,
    "shop/pair.py": """
        class A:
            def go(self):
                pass
            def run(self):
                self.go()

        class B:
            def go(self):
                pass
            def run(self):
                self.go()

        class K:
            @classmethod
            def make(cls):
                return cls.build()
            @classmethod
            def build(cls):
                pass
    """,
}

S = make_symbol_id
# --- ground truth: every call relationship that exists AND is statically resolvable ----------------
EXPECTED = {
    (S(PAY, "", "process_payment"), S(PAY, "", "validate_card")),                      # same module
    (S(PAY, "PaymentService", "charge"), S(PAY, "PaymentService", "validate")),          # self.method()
    (S(PAY, "PaymentService", "charge"), S(PAY, "", "helper_fmt")),                      # same module
    (S(PAY, "RetryPayment", "charge"), S(PAY, "PaymentService", "charge")),              # super().charge()
    (S(PAY, "RetryPayment", "charge"), S(PAY, "PaymentService", "validate")),            # inherited self.validate()
    (S(ORD, "", "create_order"), S(PAY, "", "process_payment")),                         # `from ... import` (NOT helpers' copy)
    (S(ORD, "", "create_order"), S(HLP, "", "transform")),                               # import alias: helpers.transform
    (S(ORD, "", "create_order"), S(HLP, "", "process_payment")),                         # import alias, same bare name, other module
    (S(ORD, "", "create_order"), S(PAY, "PaymentService", "__init__")),                  # constructor via aliased class import
    (S(ORD, "", "create_order"), S(PAY, "PaymentService", "validate")),                  # PS.validate(...) -> Class.method
    (S(ORD, "", "outer"), S(ORD, "outer", "inner")),                                     # nested function (closure)
    (S(API, "", "handler"), S(ORD, "", "create_order")),                                 # relative import
    (S(API, "", "handler"), S(ORD, "", "create_order")),                                 # orders.create_order via `from . import orders`
    (S(API, "", "handler"), S(PAY, "", "process_payment")),                              # alias through __init__ re-export
    (S("shop/pair.py", "A", "run"), S("shop/pair.py", "A", "go")),                       # same method name in two classes:
    (S("shop/pair.py", "B", "run"), S("shop/pair.py", "B", "go")),                       #   never cross-linked
    (S("shop/pair.py", "K", "make"), S("shop/pair.py", "K", "build")),                   # cls.method()
    # --- inferred tier (basis="inferred"): one unambiguous constructor / annotation as evidence ---
    (S(PAY, "PaymentService", "charge"), S(PAY, "Store", "save")),                       # self.store = Store(); self.store.save()
    (S(ORD, "", "create_order"), S(PAY, "PaymentService", "charge")),                    # svc = PS(); svc.charge()
    (S(PAY, "PaymentService", "__init__"), S(PAY, "", "Store")),                         # Store() with no __init__ -> the class itself
    (S("shop/traps.py", "", "annotated"), S(PAY, "PaymentService", "validate")),         # p: PaymentService
    (S("shop/traps.py", "", "annotated"), S(PAY, "Store", "save")),                      # r: "Store"
    # constructor calls inside the trap file (established: `from ... import` + class definition)
    (S("shop/traps.py", "Holder", "__init__"), S(PAY, "PaymentService", "__init__")),
    (S("shop/traps.py", "Holder", "__init__"), S(PAY, "", "Store")),
    (S("shop/traps.py", "", "reassigned"), S(PAY, "PaymentService", "__init__")),
    (S("shop/traps.py", "", "reassigned"), S(PAY, "", "Store")),
    (S("shop/traps.py", "", "rebound_to_unknown"), S(PAY, "PaymentService", "__init__")),
    (S("shop/traps.py", "", "loop_var"), S(PAY, "PaymentService", "__init__")),
}
INFERRED_EVIDENCE = ("instance_attribute", "local_constructor", "param_annotation", "unique_repo_wide_name")
# `shop.services.payment.process_payment()` is the same (caller, callee) pair as the `from` import above,
# so it adds no new pair; its own edge is checked separately in test_module_attribute_chain.


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    return parse(tmp_path_factory.mktemp("shop"), SHOP)


# ===========================================================================
# Precision / recall
# ===========================================================================

def test_precision_and_recall_on_labelled_repo(shop):
    found = resolved_pairs(shop["call_graph"])
    precision, recall = precision_recall(found, EXPECTED)
    missing, wrong = EXPECTED - found, found - EXPECTED
    assert not wrong, f"fabricated edges (precision {precision:.2f}): {sorted(wrong)}"
    assert not missing, f"missed edges (recall {recall:.2f}): {sorted(missing)}"
    assert precision == 1.0 and recall == 1.0


def test_inferred_edges_are_labelled_and_everything_else_is_established(shop):
    """The inference tier is explicit: only the evidence kinds listed in INFERRED_EVIDENCE may be 'inferred'."""
    edges = [e for e in shop["call_graph"]["edges"] if e["status"] == "resolved"]
    inferred = [e for e in edges if e["basis"] == "inferred"]
    assert inferred and all(e["evidence"].startswith(INFERRED_EVIDENCE) for e in inferred)
    assert all(not e["evidence"].startswith(INFERRED_EVIDENCE) for e in edges if e["basis"] == "established")
    est = resolved_pairs(shop["call_graph"], include_inferred=False)
    assert est <= EXPECTED and len(est) < len(EXPECTED)


def test_new_resolver_beats_legacy_without_losing_precision(shop):
    """Same parsed data, old algorithm vs new: the legacy builder links wrongly and misses edges."""
    import dataclasses
    from parsing import DependencyMap, ParsedFile, ParsedFunction, ParsedImport, ParsedCallSite
    from parsing.legacy_call_graph import build_call_graph_v1

    def mk(cls, d):
        names = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})

    pfs = []
    for d in shop["parsed"].values():
        d = dict(d)
        d["functions"] = [mk(ParsedFunction, {**f, "parameters": [], "call_sites": []}) for f in d["functions"]]
        d["classes"], d["imports"], d["module_call_sites"] = [], [mk(ParsedImport, i) for i in d["imports"]], []
        pfs.append(mk(ParsedFile, d))
    legacy = build_call_graph_v1(pfs, DependencyMap("", "", [], [], [], {}, {}))
    # project qualified-name edges to the same space as EXPECTED (symbols -> qualified names)
    q = lambda sid: sid.split("::")[1]   # noqa: E731
    expected_q = {(q(a), q(b)) for a, b in EXPECTED}
    legacy_found = {(e.caller_qualified, e.callee_resolved) for e in legacy.edges if e.is_resolved}
    new_found = {(q(a), q(b)) for a, b in resolved_pairs(shop["call_graph"])}
    p_old, r_old = precision_recall(legacy_found, expected_q)
    p_new, r_new = precision_recall(new_found, expected_q)
    assert (p_new, r_new) == (1.0, 1.0)
    assert r_new > r_old, "legacy recall should be lower on this fixture"
    assert p_new >= p_old


# ===========================================================================
# Traps: things that must NOT be linked
# ===========================================================================

def test_duplicate_function_names_are_not_merged(shop):
    cg = shop["call_graph"]
    ids = {s["symbol_id"] for s in cg["symbols"]}
    assert S(PAY, "", "process_payment") in ids and S(HLP, "", "process_payment") in ids
    e = edge_for(cg, S(ORD, "", "create_order"), "process_payment")
    assert e["callee_symbol"] == S(PAY, "", "process_payment") and e["evidence"] == "import_member"
    e2 = edge_for(cg, S(ORD, "", "create_order"), "helpers.process_payment")
    assert e2["callee_symbol"] == S(HLP, "", "process_payment")


def test_ambiguous_bare_name_without_import_is_not_guessed(shop):
    e = edge_for(shop["call_graph"], S("shop/jobs.py", "", "run_job"), "process_payment")
    assert e["status"] == "ambiguous" and e["callee_symbol"] is None and e["is_resolved"] is False
    assert sorted(e["candidates"]) == sorted([S(PAY, "", "process_payment"), S(HLP, "", "process_payment")])
    assert e["reason"] == "ambiguous_name"


def test_parameter_called_like_a_function_is_not_linked(shop):
    """`def run(callback): callback()` must not resolve to the unrelated `helpers.callback`."""
    e = edge_for(shop["call_graph"], S(API, "", "run"), "callback")
    assert e["status"] == "unresolved" and e["reason"] == "dynamic_call" and e["callee_symbol"] is None


def test_receiver_and_chain_are_preserved_on_inferred_edges(shop):
    e = edge_for(shop["call_graph"], S(PAY, "PaymentService", "charge"), "self.store.save")
    assert e["receiver"] == "self.store" and e["callee_name"] == "save"
    assert (e["status"], e["basis"], e["evidence"]) == ("resolved", "inferred", "instance_attribute")


@pytest.mark.parametrize("caller,chain", [
    (S("shop/traps.py", "Holder", "go"), "self.thing.validate"),     # self.thing = PaymentService() AND = Store(): conflicting evidence
    (S("shop/traps.py", "", "reassigned"), "x.validate"),            # x bound to two different classes
    (S("shop/traps.py", "", "rebound_to_unknown"), "y.validate"),    # y rebound to an unknown call
    (S("shop/traps.py", "", "annotated"), "q.validate"),             # parameter without annotation
    (S("shop/traps.py", "", "loop_var"), "svc.validate"),            # loop variable
])
def test_inference_does_not_fire_on_conflicting_or_missing_evidence(shop, caller, chain):
    e = edge_for(shop["call_graph"], caller, chain)
    assert (e["status"], e["reason"], e["callee_symbol"]) == ("unresolved", "receiver_type_unknown", None), chain


def test_dynamic_callee_expression_is_unresolved(shop):
    e = [x for x in shop["call_graph"]["edges"] if x["caller_symbol"] == S(API, "", "dyn")]
    assert len(e) == 1 and e[0]["reason"] == "dynamic_call" and e[0]["status"] == "unresolved"


def test_undefined_name_is_unresolved_with_reason(shop):
    e = edge_for(shop["call_graph"], S(API, "", "handler"), "undefined_thing")
    assert (e["status"], e["reason"]) == ("unresolved", "no_definition_in_repo")


def test_builtins_are_skipped_not_edges(shop):
    cg = shop["call_graph"]
    assert not [e for e in cg["edges"] if e["callee_chain"] == "print"]
    assert cg["builtin_calls_skipped"] >= 1


def test_same_method_name_in_two_classes_resolves_per_class(shop):
    cg = shop["call_graph"]
    assert edge_for(cg, S("shop/pair.py", "A", "run"), "self.go")["callee_symbol"] == S("shop/pair.py", "A", "go")
    assert edge_for(cg, S("shop/pair.py", "B", "run"), "self.go")["callee_symbol"] == S("shop/pair.py", "B", "go")


# ===========================================================================
# Individual mechanisms
# ===========================================================================

def test_module_attribute_chain(shop):
    e = edge_for(shop["call_graph"], S(ORD, "", "create_order"), "shop.services.payment.process_payment")
    assert e["callee_symbol"] == S(PAY, "", "process_payment") and e["evidence"] == "module_attribute"
    assert e["basis"] == "established"


def test_constructor_resolves_to_init(shop):
    e = edge_for(shop["call_graph"], S(ORD, "", "create_order"), "PS")
    assert e["callee_symbol"] == S(PAY, "PaymentService", "__init__") and e["evidence"].startswith("import_member_class")


def test_class_without_init_resolves_to_the_class_itself(shop):
    """`Store()` has no __init__: the call instantiates the class, so the class symbol is the target."""
    e = edge_for(shop["call_graph"], S(PAY, "PaymentService", "__init__"), "Store")
    assert e["status"] == "resolved" and e["callee_symbol"] == S(PAY, "", "Store")
    assert e["evidence"].endswith("+no_init") and e["basis"] == "established"
    cls = next(x for x in shop["call_graph"]["symbols"] if x["symbol_id"] == S(PAY, "", "Store"))
    assert cls["kind"] == "class"


def test_inherited_method_and_super(shop):
    cg = shop["call_graph"]
    assert edge_for(cg, S(PAY, "RetryPayment", "charge"), "self.validate")["evidence"] == "self_method+inherited"
    sup =[e for e in cg["edges"] if e["caller_symbol"] == S(PAY, "RetryPayment", "charge") and e["receiver"] == "super()"]
    assert len(sup) == 1 and sup[0]["callee_symbol"] == S(PAY, "PaymentService", "charge")


def test_reexport_through_package_init(shop):
    e = edge_for(shop["call_graph"], S(API, "", "handler"), "pay")
    assert e["callee_symbol"] == S(PAY, "", "process_payment")


def test_relative_imports(shop):
    cg = shop["call_graph"]
    assert edge_for(cg, S(API, "", "handler"), "create_order")["callee_symbol"] == S(ORD, "", "create_order")
    assert edge_for(cg, S(API, "", "handler"), "orders.create_order")["callee_symbol"] == S(ORD, "", "create_order")


def test_call_line_is_the_real_call_site_not_the_function_start(shop):
    cg = shop["call_graph"]
    e = edge_for(cg, S(PAY, "PaymentService", "charge"), "helper_fmt")
    fn = next(s for s in cg["symbols"] if s["symbol_id"] == S(PAY, "PaymentService", "charge"))
    assert e["line_exact"] is True and e["call_line"] > fn["start_line"]
    src = (shop["repo"] / "files" / PAY).read_text(encoding="utf-8").splitlines()
    assert "helper_fmt()" in src[e["call_line"] - 1]
    assert e["context"] == "helper_fmt()"


def test_repeated_identical_calls_group_into_one_edge(tmp_path):
    out = parse(tmp_path, {"m.py": """
        def f():
            pass
        def g():
            f()
            f()
            f()
    """})
    e = edge_for(out["call_graph"], S("m.py", "", "g"), "f")
    assert e["sites"] == 3


def test_nested_function_calls_belong_to_the_nested_function(tmp_path):
    out = parse(tmp_path, {"m.py": """
        def helper():
            pass
        def outer():
            def inner():
                helper()
            return inner
    """})
    cg = out["call_graph"]
    assert (S("m.py", "outer", "inner"), S("m.py", "", "helper")) in resolved_pairs(cg)
    assert (S("m.py", "", "outer"), S("m.py", "", "helper")) not in resolved_pairs(cg)


# ===========================================================================
# Inferred fallback is labelled, and is the ONLY place a bare name is matched repo-wide
# ===========================================================================

def test_unique_repo_wide_name_is_resolved_but_marked_inferred(tmp_path):
    """The Phase 0 strict-xfail scenario: no import, exactly one definition in the repo."""
    out = parse(tmp_path, {"a.py": "def run():\n    helper()\n", "b.py": "def helper():\n    pass\n"})
    e = edge_for(out["call_graph"], S("a.py", "", "run"), "helper")
    assert e["status"] == "resolved" and e["basis"] == "inferred" and e["evidence"] == "unique_repo_wide_name"


def test_import_makes_the_same_edge_established(tmp_path):
    out = parse(tmp_path, {"a.py": "from b import helper\ndef run():\n    helper()\n", "b.py": "def helper():\n    pass\n"})
    e = edge_for(out["call_graph"], S("a.py", "", "run"), "helper")
    assert e["basis"] == "established" and e["evidence"] == "import_member"


def test_methods_are_never_matched_by_bare_name_from_other_files(tmp_path):
    out = parse(tmp_path, {"a.py": "def run():\n    save()\n", "b.py": "class S:\n    def save(self):\n        pass\n"})
    e = edge_for(out["call_graph"], S("a.py", "", "run"), "save")
    assert e["status"] == "unresolved" and e["callee_symbol"] is None


def test_unknown_receiver_is_not_matched_to_a_unique_method_name(tmp_path):
    """Legacy behaviour: obj.save() -> the only `save` in the repo.  Wrong whenever obj is a list/dict/file/..."""
    out = parse(tmp_path, {"a.py": "def run(obj):\n    obj.save()\n", "b.py": "class S:\n    def save(self):\n        pass\n"})
    e = edge_for(out["call_graph"], S("a.py", "", "run"), "obj.save")
    assert e["status"] == "unresolved" and e["reason"] == "receiver_type_unknown"


def test_star_import_resolves_from_the_named_module(tmp_path):
    out = parse(tmp_path, {"a.py": "from b import *\ndef run():\n    helper()\n", "b.py": "def helper():\n    pass\n",
                           "c.py": "def helper():\n    pass\n"})
    e = edge_for(out["call_graph"], S("a.py", "", "run"), "helper")
    assert e["callee_symbol"] == S("b.py", "", "helper") and e["evidence"] == "star_import"


def test_external_imports_are_classified_not_resolved(tmp_path):
    out = parse(tmp_path, {"a.py": """
        import os
        import requests
        from json import loads
        def run():
            os.path.join("a")
            requests.get("u")
            loads("{}")
    """})
    cg = out["call_graph"]
    for chain in ("os.path.join", "requests.get", "loads"):
        e = edge_for(cg, S("a.py", "", "run"), chain)
        assert (e["status"], e["reason"]) == ("unresolved", "external_import"), chain


def test_src_layout_absolute_imports_resolve(tmp_path):
    out = parse(tmp_path, {
        "src/pkg/__init__.py": "",
        "src/pkg/core.py": "def work():\n    pass\n",
        "src/pkg/cli.py": "from pkg.core import work\ndef main():\n    work()\n",
    })
    assert (S("src/pkg/cli.py", "", "main"), S("src/pkg/core.py", "", "work")) in resolved_pairs(out["call_graph"])


def test_import_cycles_and_reexport_loops_do_not_hang(tmp_path):
    out = parse(tmp_path, {
        "a.py": "from b import thing\ndef f():\n    thing()\n",
        "b.py": "from a import thing\n",
    })
    e = edge_for(out["call_graph"], S("a.py", "", "f"), "thing")
    assert e["status"] == "unresolved"


# ===========================================================================
# Symbols
# ===========================================================================

def test_symbol_id_format_and_roundtrip():
    sid = make_symbol_id("app/services/payment.py", "PaymentService", "charge")
    assert sid == "app/services/payment.py::PaymentService.charge"
    assert split_symbol_id(sid) == ("app/services/payment.py", "PaymentService.charge")
    assert make_symbol_id("a.py", "", "f") == "a.py::f"


def test_symbol_ids_are_deterministic_across_runs(tmp_path_factory):
    a = parse(tmp_path_factory.mktemp("r1"), SHOP)["call_graph"]
    b = parse(tmp_path_factory.mktemp("r2"), SHOP)["call_graph"]
    assert [s["symbol_id"] for s in a["symbols"]] == [s["symbol_id"] for s in b["symbols"]]
    assert a["edges"] == b["edges"] and a["nodes"] == b["nodes"]


def test_symbol_ids_are_unique_and_human_readable(shop):
    ids = [s["symbol_id"] for s in shop["call_graph"]["symbols"]]
    assert len(ids) == len(set(ids))
    assert all("::" in i and not any(c in i for c in " \t") for i in ids)


def test_overload_stubs_get_suffixed_ids_and_canonical_keeps_the_plain_id(tmp_path):
    out = parse(tmp_path, {"t.py": """
        from typing import overload
        class T:
            @overload
            def unsign(self, a):
                ...
            @overload
            def unsign(self, a, b):
                ...
            def unsign(self, a, b=None):
                pass
            def caller(self):
                self.unsign(1)
    """})
    ids = sorted(s["symbol_id"] for s in out["call_graph"]["symbols"] if s["name"] == "unsign")
    assert "t.py::T.unsign" in ids and sum(i.startswith("t.py::T.unsign#L") for i in ids) == 2
    canonical = next(s for s in out["call_graph"]["symbols"] if s["symbol_id"] == "t.py::T.unsign")
    assert canonical["start_line"] == 9       # the real implementation, not a stub
    e = edge_for(out["call_graph"], "t.py::T.caller", "self.unsign")
    assert e["callee_symbol"] == "t.py::T.unsign"


def test_legacy_fields_are_still_written_for_old_consumers(shop):
    cg = shop["call_graph"]
    assert cg["schema_version"] == 2 and PARSER_SCHEMA_VERSION == 4        # the call graph layout did not change in parser schemas 3 and 4
    e = edge_for(cg, S(PAY, "PaymentService", "charge"), "self.validate")
    assert e["caller_qualified"] == "PaymentService.charge" and e["callee_resolved"] == "PaymentService.validate"
    assert e["is_resolved"] is True and e["caller_file"] == PAY and e["callee_name"] == "validate"
    assert "PaymentService.validate" in cg["adjacency"]["PaymentService.charge"]


def test_parsed_functions_keep_scope_and_call_sites(shop):
    pf = next(d for d in shop["parsed"].values() if d["file_path"] == ORD)
    outer_inner = next(f for f in pf["functions"] if f["name"] == "inner")
    assert outer_inner["scope"] == "outer"
    create = next(f for f in pf["functions"] if f["name"] == "create_order")
    assert {"process_payment", "helpers.transform", "PS.validate"} <= {c["chain"] for c in create["call_sites"]}
    assert create["calls"]            # legacy bare-name list still present


# ===========================================================================
# Reader compatibility and schema versioning
# ===========================================================================

def test_phase0_reader_handles_schema2_in_both_identity_modes(shop):
    cg = shop["call_graph"]
    q = normalize_call_graph(cg)                       # default: qualified names (old consumers)
    s = normalize_call_graph(cg, identity="symbol")
    assert q.schema_version == s.schema_version == 2
    assert ("PaymentService.charge", "PaymentService.validate") in {(a, b) for a, b, _ in q.edges}
    assert (S(PAY, "PaymentService", "charge"), S(PAY, "PaymentService", "validate")) in {(a, b) for a, b, _ in s.edges}
    # qualified space merges the two `process_payment` functions; symbol space keeps both
    assert "process_payment" in q.nodes and S(HLP, "", "process_payment") in s.nodes and S(PAY, "", "process_payment") in s.nodes
    assert s.ambiguous_edges == q.ambiguous_edges >= 1


def test_graph_loaders_work_on_schema2(shop, tmp_path):
    from graph import KnowledgeGraph
    from graph.code_knowledge_graph import CodeKnowledgeGraph
    d = tmp_path / "o__r" / "parsed"
    d.mkdir(parents=True)
    (d / "call_graph.json").write_text(json.dumps(shop["call_graph"]), encoding="utf-8")
    for cls in (KnowledgeGraph, CodeKnowledgeGraph):
        kg = cls("o__r", data_dir=str(tmp_path))
        assert kg.edge_count > 0 and kg.get_callees("PaymentService.charge")


def test_unknown_future_schema_is_rejected_not_half_read():
    with pytest.raises(UnsupportedSchemaVersion):
        normalize_call_graph({"schema_version": SUPPORTED_SCHEMA_VERSION + 1, "nodes": [], "edges": []})
    with pytest.raises(UnsupportedSchemaVersion):
        normalize_call_graph({"schema_version": "two", "nodes": []})


def test_symbol_identity_refuses_a_version1_file():
    with pytest.raises(ValueError, match="schema_version"):
        normalize_call_graph({"nodes": ["a"], "edges": []}, identity="symbol")


def test_cached_parse_from_older_schema_is_not_silently_reused(tmp_path):
    out = parse(tmp_path, {"m.py": "def f():\n    pass\n"})
    mpath = out["repo"] / "parsed" / "parse_manifest.json"
    stamp = json.loads(mpath.read_text(encoding="utf-8"))
    stamp["errors"] = ["STALE-MARKER"]
    mpath.write_text(json.dumps(stamp), encoding="utf-8")

    reused = parse_repository(out["repo"])                      # same schema -> cache is reused
    assert reused.errors == ["STALE-MARKER"]

    stamp["schema_version"] = 1                                  # older schema -> must re-parse
    mpath.write_text(json.dumps(stamp), encoding="utf-8")
    fresh = parse_repository(out["repo"])
    assert fresh.errors == [] and fresh.schema_version == PARSER_SCHEMA_VERSION

    stamp.pop("schema_version")                                  # unversioned (pre-1B) manifest -> re-parse
    stamp["errors"] = ["STALE-MARKER"]
    mpath.write_text(json.dumps(stamp), encoding="utf-8")
    assert parse_repository(out["repo"]).errors == []


def test_manifest_records_schema_version_and_phase1a_metrics_still_hold(shop):
    m = shop["manifest"]
    assert m.schema_version == PARSER_SCHEMA_VERSION
    rm = m.resolution_metrics
    assert rm["consistent"] is True and rm["problems"] == []
    assert rm["resolved"] == rm["status_counts"]["resolved"] > 0
    assert rm["status_counts"]["ambiguous"] >= 1
    assert rm["total_calls_extracted"] == rm["builtin_calls_skipped"] + rm["call_edges_considered"]
    assert rm["resolved_by_basis"]["inferred"] >= 0 and sum(rm["resolved_by_basis"].values()) == rm["resolved"]
    assert "shop/services" in rm["by_module"]
    assert rm["unresolved_by_reason"]["unique_definition_not_linked"] == 0     # the Phase 1A defect fingerprint is gone


# ===========================================================================
# Downstream consumers (not modified in 1B) still work on schema-2 output
# ===========================================================================

def test_existing_consumers_read_schema2_artifacts(shop):
    from chunking.chunk_orchestrator import _load_call_graph
    from diagram.mermaid_generator import MermaidGenerator
    from story.context_builder import StoryContextBuilder

    cg = _load_call_graph(shop["repo"] / "parsed" / "call_graph.json")
    assert cg.adjacency["PaymentService.charge"] and cg.edges

    code, meta = MermaidGenerator(shop["repo"]).generate()
    assert code.startswith("flowchart") and "payment" in code

    ctx = StoryContextBuilder(shop["repo"]).build()
    assert ctx.top_modules and ctx.entry_points is not None


def test_chunk_loader_rejects_unknown_future_schema(tmp_path):
    from chunking.chunk_orchestrator import _load_call_graph
    p = tmp_path / "call_graph.json"
    p.write_text(json.dumps({"schema_version": 99, "nodes": [], "edges": []}), encoding="utf-8")
    with pytest.raises(UnsupportedSchemaVersion):
        _load_call_graph(p)


def test_chunker_loads_and_chunks_schema2_parsed_files(shop):
    """The chunker (unchanged) reads parsed/files/*.json; the new fields must not break it. Read-only."""
    from chunking.chunk_orchestrator import _load_parsed_files_concurrent
    from chunking.smart_chunker import SmartChunker

    pfs = _load_parsed_files_concurrent(shop["repo"] / "parsed" / "files")
    assert {pf.file_path for pf in pfs} >= {PAY, ORD, API}
    chunker = SmartChunker()
    pay = next(pf for pf in pfs if pf.file_path == PAY)
    chunks = chunker.create_chunks_from_file(pay, "t", "r")
    assert any(c.qualified_name == "PaymentService.charge" for c in chunks)
