"""
eval/candidate_trace.py — where each labelled reference is lost between the index and the final ranking.

    python -m eval.candidate_trace --dataset DEV.json --workdir DIR --out trace.json

Development questions only: it refuses a dataset that holds any other split, because a trace shows which held-out
evidence retrieval misses. The ``default`` configuration is traced with the application's own retriever methods
and no LLM (no query expansion, no HyDE).

Stages per reference: indexed → BM25 top K / semantic top K / name lookup → candidate union → fused rank →
final rank. ``semantic_exact_rank`` is a brute-force search over the stored vectors, so an approximate-search
(HNSW) miss is told apart from a chunk that simply ranks too low.
"""

import argparse
import json
import sys
from pathlib import Path

from eval import retrieval_benchmark as bench

NO_EXACT_CHUNK = "A_no_exact_chunk"
OUTSIDE_LIMITS = "B_outside_every_backend_limit"
NO_SHARED_TOKEN = "B_outside_semantic_limit_and_no_shared_bm25_token"
ANN_MISS = "F_approximate_search_missed_it"
LOST_IN_UNION = "C_lost_in_union"
RANKED_LOW = "D_fusion_ranked_below_5"
FOUND = "found_top5"


def best(ranks) -> int | None:
    found = [r for r in ranks if r is not None]
    return min(found) if found else None


def rank_in(ids: list, wanted: set) -> int | None:
    return next((i for i, cid in enumerate(ids, 1) if cid in wanted), None)


def stage(row: dict, limits: dict) -> str:
    """The first stage at which a reference disappears."""
    if not row["chunk_ids"]:
        return NO_EXACT_CHUNK
    if not (row["semantic_returned_rank"] or row["bm25_returned_rank"] or row["name_lookup"]):
        exact = row["semantic_exact_rank"]
        if exact is not None and exact <= limits["semantic"]:
            return ANN_MISS
        return NO_SHARED_TOKEN if row["bm25_rank"] is None else OUTSIDE_LIMITS
    if not row["in_union"]:
        return LOST_IN_UNION
    return FOUND if row["final_rank"] and row["final_rank"] <= 5 else RANKED_LOW


def trace(dataset: dict) -> dict:
    import logging

    import numpy as np

    import config
    from chunking.embedder import Embedder
    from chunking.vector_store import VectorStore
    from rag import hybrid_retriever as hr
    from rag.query_processor import QueryProcessor

    logging.disable(logging.WARNING)
    if config.RERANK_ENABLED or config.MMR_LAMBDA < 1:
        raise SystemExit("this traces the default configuration: unset RERANK_ENABLED and MMR_LAMBDA")
    repo = bench.repo_folder(dataset)
    chunks = [json.loads(line) for line in (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    by_id = {c["chunk_id"]: c for c in chunks}
    questions = [q for q in dataset["questions"] if q.get("refs")]
    found = bench.evidence(questions, chunks)

    owner, name = dataset["repository"]["owner"], dataset["repository"]["name"]
    retriever = hr.HybridRetriever(VectorStore(), Embedder(), owner, name, preload_cross_encoder=False)
    processor = QueryProcessor(bench.NoLLM())
    stored = retriever.collection.get(include=["embeddings"])
    vector_ids, vectors = stored["ids"], np.array(stored["embeddings"], dtype=np.float32)
    keyword_ids = {c["chunk_id"] for c in retriever.chunks_data}
    limits = {"semantic": config.TOP_K_SEMANTIC, "bm25": config.TOP_K_KEYWORD}

    rows, per_question = [], {}
    for q in questions:
        query = processor.process(q["question"])
        returned = retriever._semantic_search(query.cleaned, limits["semantic"], "semantic")
        order = np.argsort(-(vectors @ np.array(retriever.embedder.embed_query(query.cleaned), dtype=np.float32)), kind="stable")
        exact_order = [vector_ids[i] for i in order]
        keyword_all = retriever._keyword_search_stemmed(query.keywords, len(chunks))    # every chunk sharing a token
        keyword = [c.chunk_id for c in keyword_all]
        scores = {c.chunk_id: c.keyword_score for c in keyword_all}
        named = [c.chunk_id for c in retriever._entity_lookup(query.extracted_entities)]
        semantic = [c.chunk_id for c in returned]
        union = list(dict.fromkeys(semantic + keyword[: limits["bm25"]] + named))
        ranked = retriever.retrieve(query, n_results=len(chunks))
        fused = [c.chunk_id for c in sorted(ranked, key=lambda c: c.fusion_rank)]
        final = [c.chunk_id for c in ranked]

        def describe(cid):
            row = by_id[cid]
            return {"chunk_id": cid, "type": row["chunk_type"], "symbol": row["qualified_name"], "file": row["file_path"]}

        per_question[q["id"]] = {"question": q["question"], "query_type": query.query_type.value, "keywords": query.keywords,
                                 "tokens": retriever._tokenize(" ".join(query.keywords)), "entities": query.extracted_entities,
                                 "union_size": len(union), "top": [describe(c) for c in final[:10]]}
        for number, (ref, match) in enumerate(zip(q["refs"], found[q["id"]]), 1):
            ids = match[bench.EXACT]
            best_semantic = best(rank_in(exact_order, {i}) for i in ids)
            row = {
                "question": q["id"], "ref": number, "grade": ref["grade"], "file": ref["file"], "symbol": ref.get("symbol"),
                "chunk_ids": sorted(ids), "chunk_types": sorted({by_id[i]["chunk_type"] for i in ids}),
                "in_manifest": bool(ids), "in_bm25_index": bool(ids & keyword_ids), "in_vector_index": bool(ids & set(vector_ids)),
                "bm25_rank": rank_in(keyword, ids), "bm25_returned_rank": rank_in(keyword[: limits["bm25"]], ids),
                "bm25_score_relative": next((round(float(scores[i]), 3) for i in keyword if i in ids), None),
                "semantic_exact_rank": best_semantic, "semantic_returned_rank": rank_in(semantic, ids),
                "semantic_similarity": next((round(c.semantic_score, 3) for c in returned if c.chunk_id in ids), None),
                "name_lookup": bool(ids & set(named)), "in_union": bool(ids & set(union)),
                "fused_rank": rank_in(fused, ids), "final_rank": rank_in(final, ids),
            }
            row["lost_at"] = stage(row, limits)
            rows.append(row)

    n = len(rows)
    totals = {
        "references": n,
        "exact_chunk": sum(r["in_manifest"] for r in rows),
        "bm25_reachable": sum(r["bm25_returned_rank"] is not None for r in rows),
        "semantic_reachable": sum(r["semantic_returned_rank"] is not None for r in rows),
        "name_lookup_reachable": sum(r["name_lookup"] for r in rows),
        "candidate_union": sum(r["in_union"] for r in rows),
        "final_top5": sum(bool(r["final_rank"] and r["final_rank"] <= 5) for r in rows),
        "final_top10": sum(bool(r["final_rank"] and r["final_rank"] <= 10) for r in rows),
        "lost_at": {k: sum(r["lost_at"] == k for r in rows) for k in sorted({r["lost_at"] for r in rows})},
    }
    return {"dataset": dataset["version"], "chunks": len(chunks), "limits": limits,
            "rejoin_doubled_stems": config.BM25_REJOIN_DOUBLED_STEMS, "totals": totals,
            "references": rows, "questions": per_question}


def markdown(report: dict) -> str:
    t = report["totals"]
    lines = [f"# Candidate trace: {report['dataset']}, {report['chunks']} chunks, development questions", "",
             "| Reached by | references |", "|---|---|"]
    lines += [f"| {k.replace('_', ' ')} | {v} of {t['references']} |" for k, v in t.items() if k not in ("references", "lost_at")]
    lines += ["", "| First stage lost | references |", "|---|---|"] + [f"| {k} | {v} |" for k, v in t["lost_at"].items()]
    lines += ["", "`-` means not returned or not ranked. BM25 score is relative to that query's best hit. All rows are in the manifest,",
              "BM25 index and vector index unless the chunk column is `-`.", "",
              "| Ref | Exact chunk | Type | BM25 rank (score) | Semantic rank: exact / returned | Name | Union | Fused | Final | Lost at |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    dash = lambda v: "-" if v is None else v
    for r in report["references"]:
        lines.append(
            f"| {r['question']} #{r['ref']} | {', '.join(i[:8] for i in r['chunk_ids']) or '-'} | {', '.join(r['chunk_types']) or '-'} "
            f"| {dash(r['bm25_rank'])} ({dash(r['bm25_score_relative'])}) | {dash(r['semantic_exact_rank'])} / {dash(r['semantic_returned_rank'])} "
            f"| {'yes' if r['name_lookup'] else 'no'} | {'yes' if r['in_union'] else 'no'} | {dash(r['fused_rank'])} | {dash(r['final_rank'])} | {r['lost_at']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    bench.isolate(args.workdir)
    dataset = bench.load_dataset(args.dataset)
    if other := sorted(q["id"] for q in dataset["questions"] if q.get("split") != "dev"):
        raise SystemExit(f"development questions only; this dataset also holds {', '.join(other)}")
    if args.out.exists():
        sys.exit(f"{args.out} exists; results are never overwritten")
    report = trace(dataset)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    args.out.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report["totals"], indent=1))


if __name__ == "__main__":
    main()
