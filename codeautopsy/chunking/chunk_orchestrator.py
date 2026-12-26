"""
chunking/chunk_orchestrator.py — Phase 3 Main Orchestration (Scalable Edition)

Scaling improvements over the original:
  B-1  tiktoken singleton (chunker/splitter now import from chunking.tokens)
  B-2  Concurrent file loading   — ThreadPoolExecutor(PHASE3_IO_WORKERS)
  B-3  Concurrent chunk creation — ThreadPoolExecutor(PHASE3_CHUNK_WORKERS)
  B-4  Differential / incremental chunking via ChunkRegistry (SHA diff)
  B-5  Persistent embedding cache via EmbeddingCache (sha256 → vector)
  B-6  Structured pipeline telemetry written to pipeline_metrics.json

Public API: chunk_and_embed_repository(repo_folder, force_rechunk) — unchanged.
"""

from __future__ import annotations

import dataclasses
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import config
from chunking import (
    ChunkManifest,
    ChunkType,
    CodeChunk,
    save_chunk_manifest,
    save_chunks_jsonl,
)
from chunking.chunk_registry import ChunkRegistry
from chunking.chunker import Chunker
from chunking.embedder import Embedder
from chunking.embedding_cache import EmbeddingCache
from chunking.metadata_enricher import MetadataEnricher
from chunking.pipeline_metrics import PipelineMetrics
from chunking.splitter import Splitter
from chunking.vector_store import VectorStore
from parsing import (
    CallGraph,
    DependencyMap,
    ParsedFile,
    ParseManifest,
    load_json,
)
from utils.logger import get_logger

logger = get_logger(__name__)

CHUNKS_DIR_NAME     = "chunks"
CHUNKS_JSONL        = "chunks.jsonl"
CHUNK_INDEX_JSON    = "chunk_index.json"
CHUNK_MANIFEST_JSON = "chunk_manifest.json"


# ===========================================================================
# Public API
# ===========================================================================

def chunk_and_embed_repository(
    repo_folder: Path,
    force_rechunk: bool = False,
) -> ChunkManifest:
    """
    Run the full Phase 3 pipeline: chunk → split → enrich → embed → store.

    Scalability behaviour
    ---------------------
    * On the first run (or --force):   all files are chunked and embedded.
    * On subsequent incremental runs:  only files whose SHA changed are
      re-processed; unchanged files reuse their existing ChromaDB chunks.
    * The embedding cache (EmbeddingCache) further short-circuits inference
      for any chunk whose content hash already has a stored vector.

    Args:
        repo_folder:   Path to the Phase 1/2 repo folder.
        force_rechunk: If True, clears registry + collection and rebuilds.

    Returns:
        ChunkManifest summarising the run.

    Raises:
        FileNotFoundError: If Phase 2 output is missing.
        RuntimeError:      On fatal embedding or ChromaDB errors.
    """
    metrics = PipelineMetrics()

    with metrics.stage("total"):
        manifest = _run_pipeline(repo_folder, force_rechunk, metrics)

    metrics.finalise()
    metrics.log_summary()

    chunks_dir = repo_folder / CHUNKS_DIR_NAME
    metrics.save(chunks_dir / config.PHASE3_METRICS_FILENAME)

    return manifest


# ===========================================================================
# Internal pipeline
# ===========================================================================

def _run_pipeline(
    repo_folder: Path,
    force_rechunk: bool,
    metrics: PipelineMetrics,
) -> ChunkManifest:

    # -----------------------------------------------------------------------
    # 1. Verify Phase 2 is complete
    # -----------------------------------------------------------------------
    parse_manifest_path = (
        repo_folder / config.PARSED_DIR_NAME / config.PARSE_MANIFEST_FILENAME
    )
    if not parse_manifest_path.exists():
        raise FileNotFoundError(
            f"Phase 2 output not found at {parse_manifest_path}.\n"
            f"Run:  python main.py parse <url>  first."
        )

    parse_meta = load_json(parse_manifest_path)
    owner      = parse_meta.get("repo_owner", "unknown")
    repo_name  = parse_meta.get("repo_name",  "unknown")

    # -----------------------------------------------------------------------
    # 2. Initialise components
    # -----------------------------------------------------------------------
    chunks_dir   = repo_folder / CHUNKS_DIR_NAME
    chunks_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = chunks_dir / CHUNK_MANIFEST_JSON
    vector_store  = VectorStore(config.CHROMA_DB_PATH)
    registry      = ChunkRegistry(chunks_dir / config.PHASE3_REGISTRY_FILENAME)

    # Embedding cache (shared across all repos, keyed by sha256(content+model))
    emb_cache: Optional[EmbeddingCache] = None
    if config.EMBEDDING_CACHE_ENABLED:
        emb_cache = EmbeddingCache(
            db_path    = Path(config.EMBEDDING_CACHE_PATH),
            model_name = config.EMBEDDING_MODEL_NAME,
            max_entries= config.EMBEDDING_CACHE_MAX_ENTRIES,
        )

    # -----------------------------------------------------------------------
    # 3. All-or-nothing cache check (unchanged from original)
    # -----------------------------------------------------------------------
    if (
        not force_rechunk
        and manifest_path.exists()
        and vector_store.collection_exists(owner, repo_name)
        and not config.PHASE3_INCREMENTAL
    ):
        logger.info(
            "Repository %s/%s already chunked. Use --force to redo.", owner, repo_name
        )
        from chunking import load_chunk_manifest
        return load_chunk_manifest(manifest_path)

    # -----------------------------------------------------------------------
    # 4. Load all Phase 2 data — B-2: concurrent I/O
    # -----------------------------------------------------------------------
    logger.info("Loading Phase 2 parsed data for %s/%s …", owner, repo_name)
    parsed_dir = repo_folder / config.PARSED_DIR_NAME

    with metrics.stage("io_load"):
        parsed_files = _load_parsed_files_concurrent(
            parsed_dir / "files", workers=config.PHASE3_IO_WORKERS
        )
        dependency_map = _load_dependency_map(parsed_dir / "dependency_map.json")
        call_graph     = _load_call_graph(parsed_dir / "call_graph.json")
        entry_points   = _load_json_safe(parsed_dir / "entry_points.json", default=[])
        patterns       = _load_json_safe(parsed_dir / "patterns.json", default=[])

    if not parsed_files:
        raise ValueError("This repository has no source files in a supported language, so there is nothing to index.")

    logger.info("Loaded %d parsed files", len(parsed_files))
    metrics.total_files = len(parsed_files)

    # -----------------------------------------------------------------------
    # 5. Differential chunking — B-4: SHA registry diff
    # -----------------------------------------------------------------------
    if force_rechunk:
        registry.clear()
        vector_store.delete_collection(owner, repo_name)
        files_to_process = parsed_files
        old_chunk_ids: list[str] = []
        metrics.files_new = len(parsed_files)
    elif config.PHASE3_INCREMENTAL and manifest_path.exists():
        diff = registry.compute_diff(parsed_files)
        files_to_process = diff.files_to_process
        old_chunk_ids    = diff.old_chunk_ids
        metrics.files_new       = len(diff.new_files)
        metrics.files_changed   = len(diff.changed_files)
        metrics.files_unchanged = len(diff.unchanged_paths)
        metrics.files_deleted   = len(diff.deleted_paths)
        logger.info(
            "Incremental run: %d to process, %d unchanged, %d deleted",
            len(files_to_process), len(diff.unchanged_paths), len(diff.deleted_paths),
        )
        if files_to_process or diff.deleted_paths:
            # chunks.jsonl, chunk_index.json and the manifest describe the whole repository and are written in one
            # piece, so a partial run would drop every unchanged file from them.  The embedding cache keeps this cheap.
            registry.clear()
            vector_store.delete_collection(owner, repo_name)
            files_to_process, old_chunk_ids = parsed_files, []
    else:
        # No chunk manifest, e.g. the repository was fetched again: vectors left in the collection are of old code.
        registry.clear()
        if vector_store.collection_exists(owner, repo_name):
            vector_store.delete_collection(owner, repo_name)
        files_to_process = parsed_files
        old_chunk_ids    = []
        metrics.files_new = len(parsed_files)

    # Delete stale chunks from ChromaDB (changed/deleted files)
    if old_chunk_ids:
        _delete_chunks_from_chroma(vector_store, owner, repo_name, old_chunk_ids)
        metrics.old_chunks_deleted = len(old_chunk_ids)

    # If nothing changed, load and return the existing manifest
    if not files_to_process:
        logger.info("No files changed — returning cached manifest")
        from chunking import load_chunk_manifest
        return load_chunk_manifest(manifest_path)

    # -----------------------------------------------------------------------
    # 6. Chunker + Splitter + Filter — B-3: concurrent chunk creation
    # -----------------------------------------------------------------------
    chunker  = Chunker()
    splitter = Splitter()
    enricher = MetadataEnricher()
    embedder = Embedder(config.EMBEDDING_MODEL_NAME)

    errors: list[str] = []

    with metrics.stage("chunking"):
        all_chunks = _create_chunks_concurrent(
            files_to_process, chunker, owner, repo_name,
            workers=config.PHASE3_CHUNK_WORKERS, errors=errors,
            files_dir=repo_folder / "files",
        )

    logger.info("Created %d initial chunks from %d files", len(all_chunks), len(files_to_process))

    with metrics.stage("splitting"):
        all_chunks = splitter.split_large_chunks(all_chunks)

    # Filter too-small chunks
    before = len(all_chunks)
    all_chunks = [c for c in all_chunks if c.token_count >= config.MIN_CHUNK_TOKENS]
    if before - len(all_chunks):
        logger.info("Removed %d sub-minimum chunks", before - len(all_chunks))

    # -----------------------------------------------------------------------
    # 7. Enrich metadata
    # -----------------------------------------------------------------------
    with metrics.stage("enrichment"):
        all_chunks = enricher.enrich_chunks(
            all_chunks, dependency_map, call_graph, entry_points, patterns
        )

    # -----------------------------------------------------------------------
    # 8. Build and save chunk index
    # -----------------------------------------------------------------------
    chunk_index = enricher.build_qualified_name_index(all_chunks)
    index_path  = chunks_dir / CHUNK_INDEX_JSON
    index_path.write_text(
        json.dumps(chunk_index, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # -----------------------------------------------------------------------
    # 9. Save chunks.jsonl
    # -----------------------------------------------------------------------
    jsonl_path = chunks_dir / CHUNKS_JSONL
    save_chunks_jsonl(all_chunks, jsonl_path)
    logger.info("Saved %d chunks → %s", len(all_chunks), jsonl_path)

    # -----------------------------------------------------------------------
    # 10. Embed — B-5: cache-aware embedding
    # -----------------------------------------------------------------------
    logger.info("Starting embedding with %s …", config.EMBEDDING_MODEL_NAME)

    with metrics.stage("embedding"):
        all_chunks = embedder.embed_chunks(
            all_chunks, show_progress=True, cache=emb_cache
        )

    # Populate telemetry from cache stats
    if emb_cache is not None:
        stats = emb_cache.get_stats()
        metrics.cache_hits   = stats["hits"]
        metrics.cache_misses = stats["misses"]
    metrics.chunks_embedded = sum(1 for c in all_chunks if c.embedding)

    # -----------------------------------------------------------------------
    # 11. Store in ChromaDB — with exponential-backoff retry
    # -----------------------------------------------------------------------
    collection = vector_store.get_or_create_collection(owner, repo_name)

    with metrics.stage("vector_store"):
        _add_chunks_with_retry(
            vector_store, collection, all_chunks,
            retries=config.PHASE3_CHROMA_WRITE_RETRIES,
            delay=config.PHASE3_CHROMA_RETRY_DELAY,
        )

    logger.info("Stored %d chunks in ChromaDB", len(all_chunks))

    # -----------------------------------------------------------------------
    # 12. Update chunk registry (B-4: persist new SHA→chunk_id mapping)
    # -----------------------------------------------------------------------
    file_sha_chunk_map: dict[str, tuple[str, list[str]]] = {}
    # Group chunk_ids by file_path
    from collections import defaultdict
    chunk_ids_by_file: dict[str, list[str]] = defaultdict(list)
    for chunk in all_chunks:
        chunk_ids_by_file[chunk.file_path].append(chunk.chunk_id)

    for pf in files_to_process:
        file_sha_chunk_map[pf.file_path] = (
            pf.sha, chunk_ids_by_file.get(pf.file_path, [])
        )

    deleted_paths = getattr(diff, "deleted_paths", []) if "diff" in dir() else []
    registry.commit_with_sha(file_sha_chunk_map, deleted_paths=deleted_paths)

    # -----------------------------------------------------------------------
    # 13. Build and save ChunkManifest
    # -----------------------------------------------------------------------
    functions_split = sum(1 for c in all_chunks if c.is_subchunk)
    total_tokens    = sum(c.token_count for c in all_chunks)
    avg_tokens      = total_tokens // max(len(all_chunks), 1)
    max_tokens      = max((c.token_count for c in all_chunks), default=0)

    n_classes   = sum(len(pf.classes)    for pf in files_to_process)
    n_funcs_raw = sum(len(pf.functions)  for pf in files_to_process)

    metrics.total_chunks = len(all_chunks)
    metrics.errors.extend(errors)

    manifest = ChunkManifest(
        codeautopsy_version              = config.CODEAUTOPSY_VERSION,
        chunk_timestamp                  = datetime.now(timezone.utc).isoformat(),
        repo_owner                       = owner,
        repo_name                        = repo_name,
        embedding_model                  = config.EMBEDDING_MODEL_NAME,
        embedding_dimensions             = config.EMBEDDING_DIMENSIONS,
        total_chunks                     = len(all_chunks),
        chunks_by_type                   = _count_by_type(all_chunks),
        total_tokens                     = total_tokens,
        average_tokens_per_chunk         = avg_tokens,
        largest_chunk_tokens             = max_tokens,
        total_files_processed            = len(files_to_process),
        total_functions_chunked          = n_funcs_raw,
        total_classes_chunked            = n_classes,
        functions_split_into_subchunks   = functions_split,
        chroma_collection_name           = collection.name,
        chunk_duration_seconds           = round(metrics.stage_durations.get("chunking", 0), 2),
        embed_duration_seconds           = round(metrics.stage_durations.get("embedding", 0), 2),
        total_duration_seconds           = round(metrics.stage_durations.get("total", 0), 2),
        errors                           = errors,
    )

    save_chunk_manifest(manifest, manifest_path)
    return manifest


# ===========================================================================
# Concurrent helpers — B-2 and B-3
# ===========================================================================

def _load_parsed_files_concurrent(
    files_dir: Path,
    workers: int = 8,
) -> list[ParsedFile]:
    """
    Load all ParsedFile JSON files concurrently.

    B-2 fix: replaces the serial ``for json_path in glob()`` loop with
    a ThreadPoolExecutor. I/O is the bottleneck; threads release the GIL
    during file reads so N threads ≈ N× throughput up to disk bandwidth.

    Complexity: O(N / min(workers, N)) wall time instead of O(N).
    """
    if not files_dir.exists():
        logger.warning("Parsed files directory not found: %s", files_dir)
        return []

    paths = sorted(files_dir.glob("*.json"))
    if not paths:
        return []

    results: list[ParsedFile] = []
    errors: list[str] = []

    effective_workers = min(workers, len(paths))

    with ThreadPoolExecutor(max_workers=effective_workers) as pool:
        future_to_path = {
            pool.submit(_load_one_parsed_file, p): p for p in paths
        }
        for future in as_completed(future_to_path):
            path = future_to_path[future]
            try:
                pf = future.result()
                if pf is not None:
                    results.append(pf)
            except Exception as exc:  # noqa: BLE001
                msg = f"Failed to load {path}: {exc}"
                logger.error(msg)
                errors.append(msg)

    # Restore deterministic order (as_completed is non-deterministic)
    results.sort(key=lambda pf: pf.file_path)
    return results


def _load_one_parsed_file(json_path: Path) -> Optional[ParsedFile]:
    """Load a single ParsedFile from disk (called in a thread pool)."""
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return _dict_to_parsed_file(data)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to load parsed file %s: %s", json_path, exc)
        return None


def _create_chunks_concurrent(
    parsed_files: list[ParsedFile],
    chunker: Chunker,
    owner: str,
    repo_name: str,
    workers: int = 4,
    errors: Optional[list[str]] = None,
    files_dir: Optional[Path] = None,
) -> list[CodeChunk]:
    """
    Create CodeChunks for all parsed files concurrently.

    B-3 fix: Chunker.create_chunks_from_file is stateless — safe to call
    from multiple threads simultaneously.  ThreadPoolExecutor provides
    I/O concurrency and overlaps CPU-bound token counting with GIL releases
    from numpy/tiktoken C extensions.

    Complexity: O(F / min(workers, N)) wall time, F = total functions.
    """
    if errors is None:
        errors = []

    all_chunks: list[CodeChunk] = []
    effective_workers = min(workers, len(parsed_files))

    def _chunk_one(pf: ParsedFile) -> list[CodeChunk]:
        source = None
        if files_dir is not None and str(pf.language).lower() == "python":
            path = files_dir / pf.file_path
            if path.is_file():
                source = path.read_text(encoding="utf-8", errors="replace")
        return chunker.create_chunks_from_file(pf, owner, repo_name, source=source)

    with ThreadPoolExecutor(max_workers=effective_workers) as pool:
        future_to_pf = {pool.submit(_chunk_one, pf): pf for pf in parsed_files}
        done = 0
        total = len(parsed_files)
        for future in as_completed(future_to_pf):
            pf = future_to_pf[future]
            done += 1
            if done % 50 == 0 or done == total:
                logger.info("Chunking: %d/%d files", done, total)
            try:
                chunks = future.result()
                all_chunks.extend(chunks)
            except Exception as exc:  # noqa: BLE001
                msg = f"Chunking failed for {pf.file_path}: {exc}"
                logger.error(msg)
                errors.append(msg)

    all_chunks.sort(key=lambda c: c.file_path)   # not completion order; stable, so each file keeps its own order
    return all_chunks


# ===========================================================================
# Retry-aware ChromaDB write — B-4 retry logic
# ===========================================================================

def _add_chunks_with_retry(
    vector_store: VectorStore,
    collection,
    chunks: list[CodeChunk],
    retries: int = 3,
    delay: float = 1.0,
) -> None:
    """
    Write chunks to ChromaDB with exponential-backoff retry.

    Transient ChromaDB failures (HNSW index rebuild, file lock contention)
    are retried up to *retries* times.  Delay doubles on each attempt.
    """
    import time as _time
    attempt = 0
    current_delay = delay
    while True:
        try:
            vector_store.add_chunks(collection, chunks)
            return
        except RuntimeError as exc:
            # ENOSPC (disk full) — not retryable
            if "Disk full" in str(exc):
                raise
            attempt += 1
            if attempt > retries:
                raise
            logger.warning(
                "ChromaDB write failed (attempt %d/%d): %s — retrying in %.1fs",
                attempt, retries, exc, current_delay,
            )
            _time.sleep(current_delay)
            current_delay *= 2   # exponential backoff


def _delete_chunks_from_chroma(
    vector_store: VectorStore,
    owner: str,
    repo_name: str,
    chunk_ids: list[str],
    batch_size: int = 500,
) -> None:
    """
    Delete stale chunk_ids from ChromaDB in batches.
    Called for changed or deleted files before re-inserting new chunks.
    """
    try:
        collection = vector_store.get_or_create_collection(owner, repo_name)
        for start in range(0, len(chunk_ids), batch_size):
            batch = chunk_ids[start : start + batch_size]
            collection.delete(ids=batch)
        logger.info("Deleted %d stale chunks from ChromaDB", len(chunk_ids))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not delete stale chunks: %s", exc)


# ===========================================================================
# Private loaders (unchanged from original; kept here for locality)
# ===========================================================================

def _dict_to_parsed_file(d: dict) -> ParsedFile:
    """Reconstruct a ParsedFile from a plain dict."""
    from parsing import ParsedFile, ParsedFunction, ParsedClass, ParsedImport, ParsedParameter

    def _param(p: dict):
        return ParsedParameter(
            name=p.get("name", ""),
            type_annotation=p.get("type_annotation"),
            default_value=p.get("default_value"),
            is_variadic=p.get("is_variadic", False),
        )

    def _func(f: dict):
        return ParsedFunction(
            name=f.get("name", ""),
            qualified_name=f.get("qualified_name", ""),
            file_path=f.get("file_path", ""),
            start_line=f.get("start_line", 0),
            end_line=f.get("end_line", 0),
            parameters=[_param(p) for p in f.get("parameters", [])],
            return_type=f.get("return_type"),
            docstring=f.get("docstring"),
            body_preview=f.get("body_preview", ""),
            full_body=f.get("full_body", ""),
            parent_class=f.get("parent_class"),
            is_method=f.get("is_method", False),
            is_constructor=f.get("is_constructor", False),
            is_private=f.get("is_private", False),
            is_static=f.get("is_static", False),
            is_async=f.get("is_async", False),
            decorators=f.get("decorators", []),
            calls=f.get("calls", []),
            complexity_score=f.get("complexity_score", 0),
        )

    def _cls(c: dict):
        return ParsedClass(
            name=c.get("name", ""),
            qualified_name=c.get("qualified_name", ""),
            file_path=c.get("file_path", ""),
            start_line=c.get("start_line", 0),
            end_line=c.get("end_line", 0),
            docstring=c.get("docstring"),
            base_classes=c.get("base_classes", []),
            implemented_interfaces=c.get("implemented_interfaces", []),
            methods=c.get("methods", []),
            class_variables=c.get("class_variables", []),
            instance_variables=c.get("instance_variables", []),
            is_abstract=c.get("is_abstract", False),
            is_interface=c.get("is_interface", False),
            decorators=c.get("decorators", []),
        )

    def _imp(i: dict):
        return ParsedImport(
            file_path=i.get("file_path", ""),
            line_number=i.get("line_number", 0),
            import_type=i.get("import_type", "absolute"),
            module=i.get("module", ""),
            imported_items=i.get("imported_items", []),
            aliases=i.get("aliases", {}),
            is_stdlib=i.get("is_stdlib", False),
            is_third_party=i.get("is_third_party", False),
            is_local=i.get("is_local", False),
            is_conditional=i.get("is_conditional", False),
        )

    return ParsedFile(
        file_path=d.get("file_path", ""),
        language=d.get("language", ""),
        sha=d.get("sha", ""),
        size_bytes=d.get("size_bytes", 0),
        total_lines=d.get("total_lines", 0),
        functions=[_func(f) for f in d.get("functions", [])],
        classes=[_cls(c) for c in d.get("classes", [])],
        imports=[_imp(i) for i in d.get("imports", [])],
        global_variables=d.get("global_variables", []),
        module_docstring=d.get("module_docstring"),
        is_entry_point=d.get("is_entry_point", False),
        has_main_block=d.get("has_main_block", False),
        has_exports=d.get("has_exports", False),
        parse_errors=d.get("parse_errors", []),
        parse_success=d.get("parse_success", True),
    )


def _load_dependency_map(path: Path) -> DependencyMap:
    if not path.exists():
        logger.warning("dependency_map.json not found — using empty map")
        return DependencyMap(repo_owner="", repo_name="")
    d = json.loads(path.read_text(encoding="utf-8"))
    from parsing import DependencyEdge

    def _edge(e: dict):
        return DependencyEdge(
            from_file=e.get("from_file", ""),
            to_file=e.get("to_file"),
            to_module=e.get("to_module", ""),
            dependency_type=e.get("dependency_type", ""),
            imported_items=e.get("imported_items", []),
            line_number=e.get("line_number", 0),
        )

    return DependencyMap(
        repo_owner=d.get("repo_owner", ""),
        repo_name=d.get("repo_name", ""),
        edges=[_edge(e) for e in d.get("edges", [])],
        external_dependencies=d.get("external_dependencies", []),
        local_files=d.get("local_files", []),
        adjacency=d.get("adjacency", {}),
        reverse_adjacency=d.get("reverse_adjacency", {}),
    )


def _load_call_graph(path: Path) -> CallGraph:
    if not path.exists():
        logger.warning("call_graph.json not found — using empty graph")
        return CallGraph(repo_owner="", repo_name="")
    d = json.loads(path.read_text(encoding="utf-8"))
    from graph.call_graph_schema import SUPPORTED_SCHEMA_VERSION, UnsupportedSchemaVersion
    version = d.get("schema_version", 1)
    if not isinstance(version, int) or version > SUPPORTED_SCHEMA_VERSION:
        # This loader reads only the qualified-name compatibility view (nodes/adjacency/edges
        # fields that exist in schema 1 and 2).  A newer layout may change their meaning.
        raise UnsupportedSchemaVersion(f"{path}: schema_version={version!r}")
    from parsing import CallEdge

    def _edge(e: dict):
        return CallEdge(
            caller_file=e.get("caller_file", ""),
            caller_function=e.get("caller_function", ""),
            caller_qualified=e.get("caller_qualified", ""),
            callee_name=e.get("callee_name", ""),
            callee_resolved=e.get("callee_resolved"),
            call_line=e.get("call_line", 0),
            is_resolved=e.get("is_resolved", False),
        )

    return CallGraph(
        repo_owner=d.get("repo_owner", ""),
        repo_name=d.get("repo_name", ""),
        edges=[_edge(e) for e in d.get("edges", [])],
        nodes=d.get("nodes", []),
        adjacency=d.get("adjacency", {}),
        reverse_adjacency=d.get("reverse_adjacency", {}),
    )


def _load_json_safe(path: Path, default):
    if not path.exists():
        logger.warning("%s not found — using default", path)
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to load %s: %s", path, exc)
        return default


def _count_by_type(chunks: list[CodeChunk]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for c in chunks:
        key = c.chunk_type.value if hasattr(c.chunk_type, "value") else str(c.chunk_type)
        counts[key] = counts.get(key, 0) + 1
    return counts
