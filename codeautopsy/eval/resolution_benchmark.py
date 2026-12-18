"""
eval/resolution_benchmark.py — compare the Phase 0/1A call resolver with the Phase 1B one.

Reproducible and read-only with respect to ``data/repos``: the repository's ``manifest.json`` and
``files/`` are COPIED to a temp folder, parsed there with the production pipeline
(``parse_repository``), and the SAME parsed files are fed to

* the legacy builder   (``parsing.legacy_call_graph.build_call_graph_v1``, kept verbatim), and
* the new resolver     (``parsing.call_graph_builder.build_call_graph``).

Counting rules differ slightly (legacy: one call = one distinct bare name per function;
Phase 1B: one call = one distinct call expression per function, so ``self.a.add`` and
``b.add`` are two calls), so percentages are not strictly like-for-like.  The unit-free
numbers are the distinct resolved ``caller -> callee`` pairs and the kept / lost / gained
comparison, which is why those are reported too.

A higher resolution rate is NOT the success criterion.  ``lost`` pairs (resolved by the legacy
builder, not by the new one) must be inspected: they are either wrong legacy links (good to lose)
or a regression.  ``--samples N`` prints evidence lines for exactly that manual check.

Usage (from ``codeautopsy/``)::

    python -m eval.resolution_benchmark pallets__itsdangerous dhrv9023__reponnator --samples 12
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from parsing import DependencyMap, ParsedCallSite, ParsedClass, ParsedFile, ParsedFunction, ParsedImport  # noqa: E402
from parsing.call_graph_builder import build_call_graph  # noqa: E402
from parsing.legacy_call_graph import build_call_graph_v1  # noqa: E402
from parsing.parse_orchestrator import parse_repository  # noqa: E402
from parsing.resolution_metrics import compute_resolution_metrics  # noqa: E402


def _mk(cls, d: dict):
    names = {f.name for f in dataclasses.fields(cls)}
    return cls(**{k: v for k, v in d.items() if k in names})


def load_parsed_files(parsed_dir: Path) -> list[ParsedFile]:
    """Rebuild ``ParsedFile`` objects from ``parsed/files/*.json`` (sorted for determinism)."""
    out = []
    for p in sorted((parsed_dir / "files").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        fns = []
        for f in d.get("functions", []):
            f = dict(f)
            f["parameters"] = [_mk(__import__("parsing").ParsedParameter, x) for x in f.get("parameters", [])]
            f["call_sites"] = [_mk(ParsedCallSite, x) for x in f.get("call_sites", [])]
            fns.append(_mk(ParsedFunction, f))
        d["functions"] = fns
        d["classes"] = [_mk(ParsedClass, c) for c in d.get("classes", [])]
        d["imports"] = [_mk(ParsedImport, i) for i in d.get("imports", [])]
        d["module_call_sites"] = [_mk(ParsedCallSite, x) for x in d.get("module_call_sites", [])]
        out.append(_mk(ParsedFile, d))
    return out


def benchmark_repo(repo_key: str, samples: int = 0, seed: int = 7) -> dict:
    src = Path(config.DATA_DIR) / repo_key
    if not (src / "manifest.json").exists():
        raise FileNotFoundError(f"{src} has no manifest.json (ingest it first)")
    with tempfile.TemporaryDirectory(prefix="bench_") as tmp:
        work = Path(tmp) / repo_key
        work.mkdir()
        shutil.copy2(src / "manifest.json", work / "manifest.json")
        shutil.copytree(src / "files", work / "files")
        manifest = parse_repository(work, force_reparse=True)
        pfs = load_parsed_files(work / "parsed")
        empty = DependencyMap(repo_owner="", repo_name="", edges=[], external_dependencies=[], local_files=[],
                              adjacency={}, reverse_adjacency={})
        legacy = build_call_graph_v1(pfs, empty)
        new = build_call_graph(pfs, empty)
        m_old = compute_resolution_metrics(pfs, legacy)
        m_new = compute_resolution_metrics(pfs, new)

    q = lambda e: (e.caller_qualified, e.callee_resolved)       # noqa: E731
    old_pairs = {q(e) for e in legacy.edges if e.is_resolved}
    new_pairs = {q(e) for e in new.edges if e.is_resolved}
    lost, gained, kept = old_pairs - new_pairs, new_pairs - old_pairs, old_pairs & new_pairs

    report = {
        "repo": repo_key,
        "files_parsed": manifest.total_files_parsed,
        "legacy_v1": _pick(m_old),
        "phase_1b": _pick(m_new) | {"resolved_by_basis": m_new["resolved_by_basis"],
                                     "resolved_by_evidence": m_new["resolved_by_evidence"],
                                     "status_counts": m_new["status_counts"]},
        "pairs": {"legacy": len(old_pairs), "phase_1b": len(new_pairs), "kept": len(kept),
                  "lost_vs_legacy": len(lost), "gained_vs_legacy": len(gained)},
    }
    report["entry_points"] = {"high": len(manifest.entry_points)}
    if samples:
        rnd = random.Random(seed)
        by_pair = {}
        for e in new.edges:
            if e.is_resolved:
                by_pair.setdefault(q(e), e)
        legacy_by_pair = {q(e): e for e in legacy.edges if e.is_resolved}
        report["samples"] = {
            "lost": [_row_old(legacy_by_pair[p]) for p in rnd.sample(sorted(lost), min(samples, len(lost)))],
            "gained": [_row_new(by_pair[p]) for p in rnd.sample(sorted(gained), min(samples, len(gained)))],
            "inferred": [_row_new(e) for e in rnd.sample([e for e in new.edges if e.is_resolved and e.basis == "inferred"],
                                                          min(samples, sum(1 for e in new.edges if e.is_resolved and e.basis == "inferred")))],
        }
    return report


def _pick(m: dict) -> dict:
    return {k: m[k] for k in ("total_calls_extracted", "builtin_calls_skipped", "call_edges_considered", "resolved",
                              "unresolved", "resolution_rate", "unresolved_by_reason", "distinct_resolved_pairs", "consistent")}


def _row_old(e) -> dict:
    return {"caller": f"{e.caller_file}::{e.caller_qualified}", "call": e.callee_name, "legacy_target": e.callee_resolved}


def _row_new(e) -> dict:
    return {"caller": e.caller_symbol, "call": e.callee_chain or e.callee_name, "line": e.call_line, "target": e.callee_symbol,
            "evidence": e.evidence, "basis": e.basis, "context": e.context}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repos", nargs="+", help="repo keys under data/repos, e.g. pallets__itsdangerous")
    ap.add_argument("--samples", type=int, default=0, help="print N random lost/gained/inferred edges per repo")
    ap.add_argument("--output", help="write the JSON report here")
    args = ap.parse_args()
    reports = [benchmark_repo(r, args.samples) for r in args.repos]
    text = json.dumps(reports, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
