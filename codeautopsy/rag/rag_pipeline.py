"""
rag/rag_pipeline.py — Full RAG Pipeline Orchestration (v2)

Orchestrates the complete production RAG flow:
1. Cache check (CacheLayer — skip full pipeline on hit)
2. Query processing (QueryProcessor)
3. Hybrid retrieval (HybridRetriever — RRF + cross-encoder)
4. Graph expansion (KnowledgeGraph BFS)
5. Context compression (ContextCompressor — dedup + line filter)
6. Prompt engineering (PromptEngine — typed prompts + few-shot)
7. LLM generation (ModelRouter — task-based model selection)
8. Faithfulness guard (FaithfulnessGuard — NLI + citation check)
9. Response formatting + caching

This is the ONLY module that Phase 8 (FastAPI) should import.
"""

import json
import logging
import time
from pathlib import Path
from typing import Optional
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import DATA_DIR

from rag import RAGResponse
from rag.llm_client import LLMClient
from rag.query_processor import QueryProcessor
from rag.context_builder import ContextBuilder
from rag.response_formatter import ResponseFormatter
from rag.conversation import ConversationManager

from chunking.vector_store import VectorStore
from chunking.embedder import Embedder

# ── New production components (degrade gracefully if unavailable) ──────────
try:
    from rag.hybrid_retriever import HybridRetriever as _RetrieverClass
except ImportError:
    from rag.retriever import Retriever as _RetrieverClass  # type: ignore

try:
    from rag.faithfulness_guard import FaithfulnessGuard, build_faithfulness_guard
    _GUARD_AVAILABLE = True
except ImportError:
    _GUARD_AVAILABLE = False

try:
    from rag.context_compressor import ContextCompressor
    _COMPRESSOR_AVAILABLE = True
except ImportError:
    _COMPRESSOR_AVAILABLE = False

try:
    from rag.model_router import ModelRouter
    _ROUTER_AVAILABLE = True
except ImportError:
    _ROUTER_AVAILABLE = False

try:
    from rag.cache_layer import get_cache, CacheLayer
    _CACHE_AVAILABLE = True
except ImportError:
    _CACHE_AVAILABLE = False

try:
    from prompts.prompt_engine import PromptEngine
    _PROMPT_ENGINE_AVAILABLE = True
except ImportError:
    _PROMPT_ENGINE_AVAILABLE = False
    from prompts.system_prompts import CODE_QA_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class RAGPipeline:
    """
    Complete RAG pipeline for code Q&A.
    
    This is the main public API for Phase 4.
    
    Usage:
        pipeline = RAGPipeline("owner", "repo")
        response = pipeline.ask("How does authentication work?")
    """
    
    def __init__(self, repo_owner: str, repo_name: str):
        """
        Initialize production RAG pipeline for a repository.

        Args:
            repo_owner: Repository owner
            repo_name: Repository name

        Raises:
            FileNotFoundError: If Phase 1-3 outputs not found
        """
        self.repo_owner = repo_owner
        self.repo_name  = repo_name
        self.repo_folder = Path(DATA_DIR) / f"{repo_owner}__{repo_name}"
        self._repo_key = f"{repo_owner}__{repo_name}"

        logger.info("Initializing RAG pipeline for %s/%s", repo_owner, repo_name)

        self._verify_prerequisites()
        self._load_metadata()

        # ── Core components (always present) ──────────────────────────
        self.vector_store = VectorStore()
        self.embedder     = Embedder()
        self.llm_client   = LLMClient()
        self.query_processor = QueryProcessor(self.llm_client)

        # ── Retriever (HybridRetriever if available, else Retriever) ──
        self.retriever = _RetrieverClass(
            self.vector_store,
            self.embedder,
            repo_owner,
            repo_name,
        )
        logger.info("Retriever class: %s", type(self.retriever).__name__)

        self.context_builder = ContextBuilder()
        self.formatter       = ResponseFormatter()
        self.conversation_manager = ConversationManager(
            repo_owner, repo_name, Path(DATA_DIR)
        )

        # ── Production add-ons ─────────────────────────────────────────
        # Context compressor
        self.compressor: Optional["ContextCompressor"] = (
            ContextCompressor() if _COMPRESSOR_AVAILABLE else None
        )

        # Faithfulness guard (needs chunk_index from retriever)
        self.faithfulness_guard: Optional["FaithfulnessGuard"] = None
        if _GUARD_AVAILABLE:
            chunk_index = getattr(self.retriever, 'chunk_index', {})
            self.faithfulness_guard = build_faithfulness_guard(chunk_index)
            logger.info("FaithfulnessGuard active")

        # Model router
        self.model_router: Optional["ModelRouter"] = (
            ModelRouter(self.llm_client) if _ROUTER_AVAILABLE else None
        )
        if self.model_router:
            logger.info("ModelRouter active")

        # Cache layer
        self.cache: Optional["CacheLayer"] = (
            get_cache(self._repo_key) if _CACHE_AVAILABLE else None
        )
        if self.cache:
            logger.info("CacheLayer active (L1+L2)")

        # Prompt engine
        self.prompt_engine: Optional["PromptEngine"] = (
            PromptEngine() if _PROMPT_ENGINE_AVAILABLE else None
        )
        if self.prompt_engine:
            logger.info("PromptEngine active")

        logger.info("RAG pipeline ready for %s/%s", repo_owner, repo_name)
    
    def _verify_prerequisites(self):
        """Verify Phase 1-3 outputs exist."""
        # Check Phase 1 output
        manifest_file = self.repo_folder / "manifest.json"
        if not manifest_file.exists():
            raise FileNotFoundError(
                f"Phase 1 output not found: {manifest_file}\n"
                f"Run: python main.py ingest {self.repo_owner}/{self.repo_name}"
            )
        
        # Check Phase 2 output
        parse_manifest = self.repo_folder / "parsed" / "parse_manifest.json"
        if not parse_manifest.exists():
            raise FileNotFoundError(
                f"Phase 2 output not found: {parse_manifest}\n"
                f"Run: python main.py parse {self.repo_owner}/{self.repo_name}"
            )
        
        # Check Phase 3 output
        chunk_manifest = self.repo_folder / "chunks" / "chunk_manifest.json"
        if not chunk_manifest.exists():
            raise FileNotFoundError(
                f"Phase 3 output not found: {chunk_manifest}\n"
                f"Run: python main.py embed {self.repo_owner}/{self.repo_name}"
            )
        
        logger.debug("Prerequisites verified: Phase 1-3 outputs found")
    
    def _load_metadata(self):
        """Load repository metadata from Phase 1-3."""
        # Load Phase 1 manifest
        with open(self.repo_folder / "manifest.json", 'r') as f:
            self.repo_metadata = json.load(f)
        
        # Load Phase 3 chunk manifest
        with open(self.repo_folder / "chunks" / "chunk_manifest.json", 'r') as f:
            self.chunk_manifest = json.load(f)
        
        # Load Phase 2 patterns (if available)
        patterns_file = self.repo_folder / "parsed" / "patterns.json"
        if patterns_file.exists():
            with open(patterns_file, 'r') as f:
                self.patterns = json.load(f)
        else:
            self.patterns = {}
        
        logger.debug("Metadata loaded from Phase 1-3")
    
    def ask(
        self,
        question: str,
        session_id: Optional[str] = None,
        skip_cache: bool = False,
        skip_faithfulness: bool = False,
    ) -> RAGResponse:
        """
        Ask a question about the codebase.

        Args:
            question      : User's question
            session_id    : Optional session ID for multi-turn conversation
            skip_cache    : Force full pipeline even on cache hit
            skip_faithfulness: Skip NLI faithfulness check (latency-sensitive paths)

        Returns:
            RAGResponse with answer and citations
        """
        logger.info("Processing question: %s...", question[:100])
        t_start = time.time()

        # ── 0. Cache check ────────────────────────────────────────────
        if self.cache and not skip_cache:
            cached = self.cache.get_query(question)
            if cached:
                logger.info("Cache HIT — returning cached response")
                return RAGResponse(**cached)

        # ── 1. Session ────────────────────────────────────────────────
        if not session_id:
            session_id = self.conversation_manager.create_session()
        session = self.conversation_manager.get_session(session_id)

        # ── 2. Query processing ───────────────────────────────────────
        processed_query = self.query_processor.process(question, session)
        logger.debug("Query type: %s", processed_query.query_type.value)

        # ── 3. Retrieval (HybridRetriever: RRF + cross-encoder) ───────
        primary_chunks = self.retriever.retrieve(processed_query)

        if not primary_chunks:
            logger.warning("No relevant chunks found")
            return self.formatter.format_no_context(
                question, session_id, session.total_questions + 1
            )

        # ── 4. Graph expansion ────────────────────────────────────────
        expanded_chunks = []
        if processed_query.is_graph_query or processed_query.is_multi_hop:
            expanded_chunks = self.retriever.retrieve_by_graph(
                primary_chunks, processed_query
            )

        # ── 5. Context building ───────────────────────────────────────
        context = self.context_builder.build(
            processed_query, primary_chunks, expanded_chunks, session
        )

        # ── 5b. Context compression (new) ─────────────────────────────
        context_text = context.context_text
        if self.compressor:
            compressed_chunks, history_text = self.compressor.compress(
                chunks=primary_chunks + expanded_chunks,
                query_text=processed_query.cleaned,
                conversation=session,
                token_budget=5000,
            )
            # Rebuild context_text from compressed chunks
            from rag.context_builder import ContextBuilder as _CB
            _cb = _CB()
            compressed_context_text = _cb._format_context(compressed_chunks)
            if compressed_context_text:
                context_text = compressed_context_text

        # ── 6. Prompt engineering (PromptEngine) ──────────────────────
        primary_language = self.repo_metadata.get('repo', {}).get(
            'primary_language', 'Python'
        )
        detected_patterns = self._format_patterns()
        conversation_history = getattr(context, '_history_text', '')

        if self.prompt_engine:
            system_prompt, user_message = self.prompt_engine.build(
                query_type=processed_query.query_type.value,
                question=question,
                code_context=context_text,
                repo_owner=self.repo_owner,
                repo_name=self.repo_name,
                primary_language=primary_language,
                detected_patterns=detected_patterns,
                conversation_history=conversation_history,
                is_multi_hop=processed_query.is_multi_hop,
            )
        else:
            # Fallback to original prompt building
            system_prompt = self._build_system_prompt(context)
            user_message   = self._build_user_message(question, processed_query)

        # ── 7. LLM generation (ModelRouter or direct) ─────────────────
        # Check LLM cache first
        raw_answer = None
        if self.cache:
            raw_answer = self.cache.get_llm(system_prompt, user_message)
            if raw_answer:
                logger.debug("LLM cache HIT")

        if raw_answer is None:
            if self.model_router:
                raw_answer = self.model_router.generate(
                    task="final_answer",
                    system_prompt=system_prompt,
                    user_message=user_message,
                )
            else:
                raw_answer = self.llm_client.generate(system_prompt, user_message)

            # Cache the LLM response (deterministic temperature path)
            if self.cache and raw_answer:
                self.cache.set_llm(system_prompt, user_message, raw_answer)

        response_time = time.time() - t_start

        # ── 8. Faithfulness guard (FaithfulnessGuard) ─────────────────
        if self.faithfulness_guard and raw_answer and not skip_faithfulness:
            guard_report = self.faithfulness_guard.verify(
                answer=raw_answer,
                context_text=context_text,
                skip_nli=False,
            )
            if guard_report.was_rewritten:
                logger.warning(
                    "FaithfulnessGuard rewrote answer: %s", guard_report.warning
                )
            raw_answer = guard_report.final_answer

        # ── 9. Format response ────────────────────────────────────────
        model_info = self.llm_client.get_model_info()
        if self.model_router:
            # Report the actually-used model from router
            last_trace = self.model_router.tracker.calls_by_task
            model_name = f"router/{model_info['model_name']}"
        else:
            model_name = f"{model_info['provider']}/{model_info['model_name']}"

        response = self.formatter.format(
            question=question,
            raw_answer=raw_answer,
            context=context,
            query=processed_query,
            session_id=session_id,
            turn_number=session.total_questions + 1,
            model_used=model_name,
            response_time=response_time,
            llm_client=self.llm_client,
        )

        # ── 10. Save to conversation + cache ──────────────────────────
        self.conversation_manager.add_turn(
            session_id, response, [c.chunk_id for c in primary_chunks]
        )

        if self.cache:
            try:
                import dataclasses
                self.cache.set_query(question, dataclasses.asdict(response))
            except Exception:
                pass  # non-critical

        logger.info(
            "Response generated: confidence=%s time=%.2fs",
            response.confidence, response_time,
        )
        return response
    
    def _build_system_prompt(self, context) -> str:
        """Build system prompt with context."""
        # Get conversation history
        conversation_history = ""
        if context.query and hasattr(context.query, 'original'):
            # History is already in context_text from context_builder
            conversation_history = "(See previous conversation above)"
        
        # Format detected patterns
        detected_patterns = self._format_patterns()
        
        # Get primary language
        primary_language = self.repo_metadata.get('repo', {}).get(
            'primary_language',
            'Unknown'
        )
        
        # Fill template
        system_prompt = CODE_QA_SYSTEM_PROMPT.format(
            repo_owner=self.repo_owner,
            repo_name=self.repo_name,
            conversation_history=conversation_history,
            code_context=context.context_text,
            primary_language=primary_language,
            detected_patterns=detected_patterns
        )
        
        return system_prompt
    
    def _build_user_message(self, question: str, query) -> str:
        """Build user message with query-specific hints."""
        user_message = f"Question: {question}"
        
        # Add hints based on query type
        if query.query_type.value == "what_calls":
            user_message += (
                "\n\nFocus on call relationships shown in the context. "
                "List the functions that call the target function."
            )
        elif query.query_type.value == "what_imports":
            user_message += (
                "\n\nFocus on import statements and dependencies shown in the context."
            )
        elif query.query_type.value == "explain":
            user_message += (
                "\n\nProvide a comprehensive explanation of the flow, "
                "referencing specific functions and files."
            )
        
        return user_message
    
    def _format_patterns(self) -> str:
        """Format detected architectural patterns."""
        if not self.patterns or 'detected_patterns' not in self.patterns:
            return "None detected"
        
        detected = self.patterns['detected_patterns']
        if not detected:
            return "None detected"
        
        # Format as comma-separated list
        pattern_names = [p['pattern'] for p in detected]
        return ", ".join(pattern_names)
    
    def new_session(self) -> str:
        """
        Create a new conversation session.
        
        Returns:
            Session ID
        """
        return self.conversation_manager.create_session()
    
    def list_sessions(self) -> list[dict]:
        """
        List all conversation sessions for this repository.
        
        Returns:
            List of session summaries
        """
        return self.conversation_manager.list_sessions()
    
    def get_collection_stats(self) -> dict:
        """
        Get ChromaDB collection statistics.
        
        Returns:
            Dict with collection stats
        """
        collection = self.vector_store.get_or_create_collection(
            self.repo_owner,
            self.repo_name
        )
        return self.vector_store.get_collection_stats(collection)

    def cost_and_perf_report(self) -> dict:
        """
        Return a combined telemetry report covering:
        - LLM cost breakdown from ModelRouter
        - Cache hit rates from CacheLayer
        - Faithfulness guard status
        - Retriever type in use
        """
        report: dict = {
            "retriever": type(self.retriever).__name__,
            "components": {
                "hybrid_retriever": type(self.retriever).__name__ == "HybridRetriever",
                "context_compressor": self.compressor is not None,
                "faithfulness_guard": self.faithfulness_guard is not None,
                "model_router": self.model_router is not None,
                "cache_layer": self.cache is not None,
                "prompt_engine": self.prompt_engine is not None,
            },
        }
        if self.model_router:
            report["cost"] = self.model_router.tracker.summary()
        if self.cache:
            report["cache"] = self.cache.stats()
        return report


# Test function
def test_rag_pipeline():
    """Test the RAG pipeline end-to-end."""
    print("Testing RAG Pipeline...")
    print("=" * 60)
    
    try:
        print("Note: This test requires a repository to be fully processed (Phase 1-3).")
        print("Run first: python main.py run https://github.com/pallets/itsdangerous")
        print()
        
        # Initialize pipeline
        pipeline = RAGPipeline("pallets", "itsdangerous")
        print("✓ RAG pipeline initialized")
        print()
        
        # Get collection stats
        stats = pipeline.get_collection_stats()
        print(f"Collection stats: {stats['count']} chunks")
        print()
        
        # Ask a question
        question = "What does the Signer class do?"
        print(f"Question: {question}")
        print("-" * 60)
        
        response = pipeline.ask(question)
        
        print(f"\nConfidence: {response.confidence}")
        print(f"Citations: {len(response.citations)}")
        print(f"Response time: {response.response_time_seconds:.2f}s")
        print()
        print("Answer:")
        print(response.answer[:500])
        if len(response.answer) > 500:
            print("...")
        print()
        
        print("✓ RAG pipeline test passed!")
        return True
    
    except FileNotFoundError as e:
        print(f"✗ {e}")
        return False
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    test_rag_pipeline()
