"""
rag/response_formatter.py — Response Formatting and Citation

Formats LLM responses with:
- Citation extraction from answer + context
- Confidence assessment
- Structured RAGResponse output
"""

import logging
import math
import re
from collections import Counter
from typing import Optional
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rag import (
    ProcessedQuery,
    RetrievedContext,
    RetrievedChunk,
    Citation,
    RAGResponse,
    QueryType
)
from rag.exact_source import _TEST_FILE
from rag.llm_client import LLMClient
from rag.faithfulness_guard import ABSTENTION_ANSWER

logger = logging.getLogger(__name__)

MAX_SOURCES = 5         # measured on 85 answers: in this order five sources hold the deciding code in 81, ten in 82
_COMMON = frozenset("""the and that this with from when for not are does use used uses code function method class file value values default
    returns return raises error key which where what into its has have been will only yes shown specific""".split())


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[a-z_][a-z0-9_]{2,}|\d+", text.lower())) - _COMMON


class ResponseFormatter:
    """
    Formats LLM responses with citations and confidence assessment.
    
    Usage:
        formatter = ResponseFormatter()
        response = formatter.format(question, raw_answer, context, ...)
    """
    
    def format(
        self,
        question: str,
        raw_answer: str,
        context: RetrievedContext,
        query: ProcessedQuery,
        session_id: str,
        turn_number: int,
        model_used: str,
        response_time: float,
        llm_client: Optional[LLMClient] = None
    ) -> RAGResponse:
        """
        Format a complete RAG response.
        
        Args:
            question: Original question
            raw_answer: LLM-generated answer
            context: Retrieved context
            query: Processed query
            session_id: Conversation session ID
            turn_number: Turn number in conversation
            model_used: Model name
            response_time: Response time in seconds
            llm_client: Optional LLM client for confidence assessment
        
        Returns:
            RAGResponse with citations and confidence
        """
        # STEP 1: Extract citations
        citations = [] if raw_answer == ABSTENTION_ANSWER else self._extract_citations(raw_answer, context)
        
        # STEP 2: Assess confidence
        confidence, confidence_reason = self._assess_confidence(
            raw_answer,
            len(context.primary_chunks),
            len(citations)
        )
        
        # STEP 3: Format final answer with citation block
        formatted_answer = self._format_answer_with_citations(raw_answer, citations)
        
        response = RAGResponse(
            question=question,
            answer=formatted_answer,
            citations=citations,
            confidence=confidence,
            confidence_reason=confidence_reason,
            query_type=query.query_type,
            chunks_retrieved=len(context.primary_chunks),
            chunks_used_in_context=context.total_chunks,
            model_used=model_used,
            response_time_seconds=response_time,
            session_id=session_id,
            turn_number=turn_number
        )
        
        logger.info(
            f"Response formatted: confidence={confidence}, "
            f"citations={len(citations)}, tokens={context.total_tokens}"
        )
        
        return response
    
    def format_no_context(
        self,
        question: str,
        session_id: str,
        turn_number: int
    ) -> RAGResponse:
        """
        Format response when no relevant chunks found.
        
        Args:
            question: Original question
            session_id: Session ID
            turn_number: Turn number
        
        Returns:
            RAGResponse with low confidence
        """
        # Generate suggestions based on question
        suggestions = self._generate_suggestions(question)
        
        answer = (
            "I couldn't find relevant code for this question. "
            "The codebase may not contain what you're looking for, "
            "or try rephrasing.\n\n"
            f"Related things you could ask:\n"
            f"• {suggestions[0]}\n"
            f"• {suggestions[1]}"
        )
        
        response = RAGResponse(
            question=question,
            answer=answer,
            citations=[],
            confidence="low",
            confidence_reason="No relevant code found",
            query_type=QueryType.GENERAL,
            chunks_retrieved=0,
            chunks_used_in_context=0,
            model_used="none",
            response_time_seconds=0.0,
            session_id=session_id,
            turn_number=turn_number
        )
        
        return response
    
    def _extract_citations(
        self,
        answer: str,
        context: RetrievedContext
    ) -> list[Citation]:
        """
        Extract citations from answer based on context chunks.
        
        A chunk is cited if:
        - Its function/class name appears in answer
        - Its file path appears in answer
        - Key terms from its content appear in answer
        """
        citations = []
        seen_chunks = set()

        # Get all chunks (primary + expanded)
        all_chunks = context.primary_chunks + context.expanded_chunks
        
        for chunk in all_chunks:
            # Skip if already cited
            if chunk.chunk_id in seen_chunks:
                continue
            
            # Check if chunk is referenced in answer
            if self._is_chunk_referenced(answer, chunk):
                citation = self._create_citation(chunk, answer)
                citations.append(citation)
                seen_chunks.add(chunk.chunk_id)

        question = getattr(getattr(context, "query", None), "cleaned", "") or ""
        if not citations:                                             # "No, it does not." names nothing: the code the question names is what it is about
            citations = [self._create_citation(c, answer) for c in {c.chunk_id: c for c in all_chunks}.values() if self._is_named(question, c)]

        # Two orders are combined, since either alone puts the deciding code too low. One: chunks that the answer names (symbol
        # or file) first, then by the place in the search. Two: the chunks that share the most telling words with answer and question.
        by_id = {c.chunk_id: c for c in all_chunks}
        citations.sort(key=lambda c: (self._is_named(answer, by_id[c.chunk_id]), by_id[c.chunk_id].combined_score), reverse=True)
        citations = citations[:10]
        asked = _terms(answer + " " + question)
        shared = {c.chunk_id: _terms(by_id[c.chunk_id].content) & asked for c in citations}
        spread = Counter(word for words in shared.values() for word in words)

        def weight(citation: Citation) -> float:
            score = sum(math.log(1 + len(citations) / spread[w]) for w in sorted(shared[citation.chunk_id]))
            return score - (1.5 if _TEST_FILE.search(citation.file_path or "") and "test" not in question.lower() else 0.0)

        by_words = {c.chunk_id: place for place, c in enumerate(sorted(citations, key=weight, reverse=True))}
        places = {c.chunk_id: 1 / (5 + place) + 1 / (5 + by_words[c.chunk_id]) for place, c in enumerate(citations)}
        citations.sort(key=lambda c: places[c.chunk_id], reverse=True)
        return citations[:MAX_SOURCES]
    
    def _is_named(self, answer: str, chunk: RetrievedChunk) -> bool:
        """True when the answer names the chunk's symbol (qualified, or the bare name after the last dot) or its file."""
        answer_lower = answer.lower()
        qualified = chunk.metadata.get('qualified_name', '') or ''
        bare = qualified.rsplit('.', 1)[-1]
        for name, floor in ((qualified, 3), (bare, 5)):          # a bare name must be distinctive: "get" would match everything
            if name and len(name) > floor and re.search(r'\b' + re.escape(name.lower()) + r'\b', answer_lower):
                return True
        filename = Path(chunk.metadata.get('file_path', '') or '').name
        return bool(filename) and filename.lower() in answer_lower

    def _is_chunk_referenced(self, answer: str, chunk: RetrievedChunk) -> bool:
        """Check if chunk is referenced in answer."""
        answer_lower = answer.lower()

        if self._is_named(answer, chunk):
            return True

        # Check function name
        function_name = chunk.metadata.get('qualified_name', '')
        if function_name and len(function_name) > 3:
            # Match as whole word
            pattern = r'\b' + re.escape(function_name.lower()) + r'\b'
            if re.search(pattern, answer_lower):
                return True
        
        # Check class name
        class_name = chunk.metadata.get('class_name', '')
        if class_name and len(class_name) > 3:
            pattern = r'\b' + re.escape(class_name.lower()) + r'\b'
            if re.search(pattern, answer_lower):
                return True
        
        # Check file path (just filename)
        file_path = chunk.metadata.get('file_path', '')
        if file_path:
            filename = Path(file_path).name
            if filename.lower() in answer_lower:
                return True
        
        # Check key terms from content (extract identifiers)
        content = chunk.content
        identifiers = {i.lower() for i in re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]{3,}\b', content)}   # distinct: one repeated word is not two matches
        # Check if multiple identifiers appear
        matches = sum(1 for ident in identifiers if ident in answer_lower)
        if matches >= 2:
            return True
        
        return False
    
    def _create_citation(self, chunk: RetrievedChunk, answer: str) -> Citation:
        """Create a Citation object from a chunk."""
        file_path = chunk.metadata.get('file_path', 'unknown')
        function_name = chunk.metadata.get('qualified_name')
        class_name = chunk.metadata.get('class_name')
        start_line = chunk.metadata.get('start_line', 0)
        end_line = chunk.metadata.get('end_line', 0)
        chunk_id = chunk.chunk_id
        
        # Determine relevance note
        chunk_type = chunk.metadata.get('chunk_type', '')
        if chunk_type == 'FUNCTION':
            relevance = f"Function implementation"
        elif chunk_type == 'METHOD':
            relevance = f"Method implementation"
        elif chunk_type == 'CLASS_SUMMARY':
            relevance = f"Class definition"
        elif chunk_type == 'FILE_SUMMARY':
            relevance = f"Module overview"
        else:
            relevance = f"Code reference"
        
        return Citation(
            file_path=file_path,
            function_name=function_name,
            class_name=class_name,
            start_line=start_line,
            end_line=end_line,
            chunk_id=chunk_id,
            relevance=relevance
        )
    
    def _get_chunk_score(self, chunk_id: str, chunks: list[RetrievedChunk]) -> float:
        """Get combined score for a chunk."""
        for chunk in chunks:
            if chunk.chunk_id == chunk_id:
                return chunk.combined_score
        return 0.0
    
    def _assess_confidence(
        self,
        answer: str,
        chunks_found: int,
        num_citations: int
    ) -> tuple[str, str]:
        """
        Conservative confidence from the answer and its citations.

        Retrieval scores are deliberately not read: RRF sums, cross-encoder logits and ordering keys are
        all uncalibrated, so no threshold on them means anything. For the same reason "high" is never
        returned. "medium" says only that the answer does not express doubt and cites retrieved code; it
        does not say the retrieved code is relevant or that the answer is correct. Answer faithfulness is
        a separate check (rag/faithfulness_guard.py).

        Returns:
            Tuple of (confidence_level, reason)
        """
        if chunks_found == 0:
            return "low", "No relevant code found"

        answer_lower = answer.lower()
        uncertainty_phrases = [
            "i don't know", "not sure", "unclear", "cannot determine",
            "don't have enough", "insufficient context"
        ]
        if any(phrase in answer_lower for phrase in uncertainty_phrases):
            return "low", "Answer expresses uncertainty"
        if num_citations == 0:
            return "low", "No specific code citations found"
        if any(word in answer_lower for word in ["might", "probably", "possibly", "perhaps", "maybe"]):
            return "low", "Answer contains hedging language"
        return "medium", "Answer cites retrieved code; retrieval relevance is not calibrated"
    
    def _format_answer_with_citations(
        self,
        answer: str,
        citations: list[Citation]
    ) -> str:
        """
        Format answer with citation block appended.
        
        Does NOT modify the LLM's answer text.
        """
        if not citations:
            return answer
        
        # Build citation block
        citation_lines = ["\n\n---\n📍 Sources:"]
        
        for citation in citations:
            # Format: • file.py:10-20 — function_name
            # No range rather than a made-up "0-0" when the chunk has none
            line_range = f":{citation.start_line}-{citation.end_line}" if citation.start_line >= 1 else ""
            
            if citation.function_name:
                name = citation.function_name
            elif citation.class_name:
                name = citation.class_name
            else:
                name = "(file summary)"
            
            citation_lines.append(
                f"• {citation.file_path}{line_range} — {name}"
            )
        
        return answer + "\n".join(citation_lines)
    
    def _generate_suggestions(self, question: str) -> list[str]:
        """Generate alternative question suggestions."""
        # Simple heuristic-based suggestions
        suggestions = [
            "What files are in this repository?",
            "What are the main classes or functions?"
        ]
        
        # Try to extract entities from question
        entities = re.findall(r'\b[A-Z][a-zA-Z0-9]*\b', question)
        if entities:
            suggestions[0] = f"Where is {entities[0]} defined?"
        
        return suggestions


# Test function
def test_response_formatter():
    """Test the response formatter."""
    print("Testing Response Formatter...")
    print("=" * 60)
    
    try:
        from rag import ProcessedQuery, RetrievedChunk, RetrievedContext, QueryType
        
        # Create mock data
        mock_chunk = RetrievedChunk(
            chunk_id="chunk1",
            content="def authenticate(user, password):\n    return verify_password(user, password)",
            metadata={
                'file_path': 'auth/middleware.py',
                'start_line': 10,
                'end_line': 20,
                'qualified_name': 'authenticate',
                'chunk_type': 'FUNCTION'
            },
            semantic_score=0.9,
            keyword_score=0.7,
            combined_score=0.85,
            retrieval_source="semantic",
            rank=1
        )
        
        mock_query = ProcessedQuery(
            original="How does authentication work?",
            cleaned="how does authentication work?",
            query_type=QueryType.HOW_DOES,
            expanded_queries=[],
            hyde_document=None,
            extracted_entities=[],
            keywords=["authentication"],
            is_multi_hop=False,
            is_graph_query=False
        )
        
        mock_context = RetrievedContext(
            query=mock_query,
            primary_chunks=[mock_chunk],
            expanded_chunks=[],
            total_chunks=1,
            total_tokens=150,
            context_text="Mock context",
            source_files=["auth/middleware.py"]
        )
        
        # Test formatting
        formatter = ResponseFormatter()
        
        raw_answer = (
            "Authentication is handled by the authenticate function in "
            "auth/middleware.py. It verifies user credentials by calling "
            "verify_password."
        )
        
        response = formatter.format(
            question="How does authentication work?",
            raw_answer=raw_answer,
            context=mock_context,
            query=mock_query,
            session_id="test123",
            turn_number=1,
            model_used="gemini",
            response_time=1.5
        )
        
        print("✓ Response formatter initialized")
        print()
        print(f"Confidence: {response.confidence}")
        print(f"Reason: {response.confidence_reason}")
        print(f"Citations: {len(response.citations)}")
        print()
        print("Answer preview:")
        print("-" * 60)
        print(response.answer[:300])
        print("...")
        print()
        
        print("✓ Response formatting test passed!")
        return True
    
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    test_response_formatter()
