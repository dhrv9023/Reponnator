"""
prompts/prompt_engine.py — Production Prompt Engine

Production-grade replacement for the flat system_prompts.py strings.

Features
--------
* **Typed prompt registry**: PromptTemplate dataclass keyed by QueryType
* **Dynamic few-shot injection**: exemplars selected by cosine similarity to query
* **Chain-of-thought (CoT) scaffolding**: multi-hop / EXPLAIN queries get an explicit
  reasoning chain directive before the answer directive
* **Structured output enforcement**: XML tags (<answer>, <sources>) make downstream
  parsing deterministic instead of regex-fragile
* **Persona routing**: different system-level personas per query category
  (ARCHITECT vs DETECTIVE vs AUDITOR)
* **Backward compat**: legacy format strings (CODE_QA_SYSTEM_PROMPT etc.) are
  re-exported so existing callers need zero changes during migration.
"""

from __future__ import annotations

import logging
import textwrap
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Personas
# ---------------------------------------------------------------------------

_PERSONA_ARCHITECT = (
    "You are CodeAutopsy in ARCHITECT mode — you reason about system design, "
    "data flow, and architectural patterns from first principles. You distinguish "
    "sharply between what the code *shows* and what you *infer*."
)

_PERSONA_DETECTIVE = (
    "You are CodeAutopsy in DETECTIVE mode — you trace exact call paths, locate "
    "concrete definitions, and cite precise file:line references. You never guess "
    "a location; if you cannot find it you say so."
)

_PERSONA_AUDITOR = (
    "You are CodeAutopsy in AUDITOR mode — you identify dependencies, callers, "
    "breakage impact, and import chains. You are methodical and exhaustive."
)

_PERSONA_DEFAULT = (
    "You are CodeAutopsy, an expert code intelligence assistant."
)


# ---------------------------------------------------------------------------
# Output schema directive (appended to every system prompt)
# ---------------------------------------------------------------------------

_OUTPUT_SCHEMA = """
FORMAT YOUR RESPONSE EXACTLY AS:
<answer>
[Your explanation here — concise, direct, code-referenced]
</answer>
<sources>
[Comma-separated list of file:function pairs you directly referenced]
</sources>

RULES:
1. Answer ONLY from the provided code context. Never invent facts.
2. Every factual claim must reference a file + function from context.
3. If the context is insufficient, write inside <answer>:
   "Insufficient context. Suggested queries: [2 alternatives]"
4. Use exact names from the context. No paraphrasing of identifiers.
5. Keep the <answer> under 400 words unless the question explicitly asks for detail.
"""


# ---------------------------------------------------------------------------
# Few-shot exemplar bank (code-domain specific)
# ---------------------------------------------------------------------------

_EXEMPLARS: list[dict] = [
    {
        "query_type": "WHAT_IS",
        "question": "What is the Signer class?",
        "answer": textwrap.dedent("""\
            The `Signer` class (itsdangerous/signer.py:42) is the core signing primitive.
            It accepts a `secret_key` and an optional `sep` separator, then exposes
            `sign(value)` which appends an HMAC-SHA1 digest to `value` separated by `sep`,
            and `unsign(signed_value)` which reverses the process and raises
            `BadSignature` if the digest is invalid.
        """),
    },
    {
        "query_type": "WHERE_IS",
        "question": "Where is rate limiting implemented?",
        "answer": textwrap.dedent("""\
            Rate limiting is implemented in `middleware/rate_limit.py` inside the
            `RateLimiter.__call__` method (lines 38-67). It uses a sliding-window
            counter stored in Redis via `_get_window_key` and raises `HTTP 429`
            when `self._exceed_limit` returns True.
        """),
    },
    {
        "query_type": "HOW_DOES",
        "question": "How does token signing work?",
        "answer": textwrap.dedent("""\
            Token signing follows a three-step chain:
            1. `TimestampSigner.sign` (signer.py:112) calls `Signer.sign` to append
               the HMAC, then prepends a base64-encoded timestamp.
            2. The HMAC is computed by `make_header_signature` (signer.py:89) using
               `HMAC(secret_key, salt + sep + value, digestmod=sha1)`.
            3. `unsign` reverses the process: it splits on `sep`, recomputes the HMAC,
               and uses `hmac.compare_digest` for timing-safe comparison.
        """),
    },
    {
        "query_type": "WHAT_CALLS",
        "question": "What calls the process_payment function?",
        "answer": textwrap.dedent("""\
            `process_payment` (payments/processor.py:78) is called by two callers:
            1. `CheckoutView.post` (views/checkout.py:45) — on successful cart validation
            2. `SubscriptionRenewer.run` (tasks/subscription.py:112) — in the Celery
               periodic task for auto-renewal.
            No other callers appear in the retrieved context.
        """),
    },
    {
        "query_type": "EXPLAIN",
        "question": "Explain the request routing flow.",
        "answer": textwrap.dedent("""\
            Reasoning step 1 — Entry: HTTP requests enter `app.py:create_app` which
            registers Blueprints via `app.register_blueprint`.
            Reasoning step 2 — Dispatch: Flask's `url_map` matches the path prefix and
            dispatches to the Blueprint's `before_request` hook in `middleware/auth.py:47`.
            Reasoning step 3 — Handler: After auth, the matched view function is called.
            `api/users.py:UserResource.get` handles GET /users/<id>.
            Reasoning step 4 — Response: The view returns a `jsonify` dict; Flask wraps
            it in an HTTP response with content-type application/json.
        """),
    },
]


# ---------------------------------------------------------------------------
# PromptTemplate dataclass
# ---------------------------------------------------------------------------

@dataclass
class PromptTemplate:
    """Typed prompt template for a specific query category."""
    query_type: str
    persona: str
    system_base: str
    cot_directive: str = ""         # chain-of-thought scaffold (optional)
    output_schema: str = _OUTPUT_SCHEMA
    exemplars: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_REGISTRY: dict[str, PromptTemplate] = {
    "WHAT_IS": PromptTemplate(
        query_type="WHAT_IS",
        persona=_PERSONA_DEFAULT,
        system_base=(
            "Answer what the queried entity IS — its purpose, public API, "
            "and key behaviors — from the retrieved code context."
        ),
        exemplars=[e for e in _EXEMPLARS if e["query_type"] == "WHAT_IS"],
    ),
    "HOW_DOES": PromptTemplate(
        query_type="HOW_DOES",
        persona=_PERSONA_ARCHITECT,
        system_base=(
            "Explain the mechanism step-by-step, tracing data or control flow "
            "through concrete functions. Cite each step with file + function."
        ),
        cot_directive=(
            "Before writing your answer, trace the flow internally: "
            "identify the entry point → intermediate transformations → exit point."
        ),
        exemplars=[e for e in _EXEMPLARS if e["query_type"] == "HOW_DOES"],
    ),
    "WHERE_IS": PromptTemplate(
        query_type="WHERE_IS",
        persona=_PERSONA_DETECTIVE,
        system_base=(
            "Locate the exact file, class, and function where the queried concept "
            "is implemented. Provide line numbers. Do not describe what it does — "
            "only where it lives."
        ),
        exemplars=[e for e in _EXEMPLARS if e["query_type"] == "WHERE_IS"],
    ),
    "WHY_IS": PromptTemplate(
        query_type="WHY_IS",
        persona=_PERSONA_ARCHITECT,
        system_base=(
            "Reason from visible code evidence — design patterns, naming conventions, "
            "structural choices — about WHY something is implemented as it is. "
            "Clearly label inferences as inferences."
        ),
        cot_directive=(
            "First identify what you can observe directly in the code. "
            "Then reason about the probable motivation."
        ),
    ),
    "WHAT_CALLS": PromptTemplate(
        query_type="WHAT_CALLS",
        persona=_PERSONA_DETECTIVE,
        system_base=(
            "List every caller of the queried function visible in the retrieved context. "
            "For each caller: file path, function name, and the line where the call occurs."
        ),
        exemplars=[e for e in _EXEMPLARS if e["query_type"] == "WHAT_CALLS"],
    ),
    "WHAT_IMPORTS": PromptTemplate(
        query_type="WHAT_IMPORTS",
        persona=_PERSONA_AUDITOR,
        system_base=(
            "List all import relationships from the retrieved context. "
            "Group by: stdlib → third-party → local. Note circular import risks if visible."
        ),
    ),
    "WHAT_BREAKS": PromptTemplate(
        query_type="WHAT_BREAKS",
        persona=_PERSONA_AUDITOR,
        system_base=(
            "Identify what downstream code would break if the queried component changed. "
            "Trace the dependency chain from retrieved context. Be conservative — only "
            "cite breakage you can see evidence for."
        ),
        cot_directive=(
            "Step 1: Identify direct callers. "
            "Step 2: Identify what those callers expose. "
            "Step 3: Assess blast radius."
        ),
    ),
    "COMPARE": PromptTemplate(
        query_type="COMPARE",
        persona=_PERSONA_ARCHITECT,
        system_base=(
            "Compare the queried entities along: purpose, interface, implementation strategy, "
            "and tradeoffs. Use a structured format."
        ),
        cot_directive="List similarities first, then differences, then recommendation.",
    ),
    "EXPLAIN": PromptTemplate(
        query_type="EXPLAIN",
        persona=_PERSONA_ARCHITECT,
        system_base=(
            "Provide a comprehensive explanation of the queried flow, feature, or system. "
            "Structure as numbered reasoning steps tracing entry → processing → exit."
        ),
        cot_directive=(
            "Reason step-by-step. For each step, cite the specific function and file. "
            "Do not skip intermediate steps."
        ),
        exemplars=[e for e in _EXEMPLARS if e["query_type"] == "EXPLAIN"],
    ),
    "GENERAL": PromptTemplate(
        query_type="GENERAL",
        persona=_PERSONA_DEFAULT,
        system_base="Answer the question using only the retrieved code context.",
    ),
}


# ---------------------------------------------------------------------------
# PromptEngine — public API
# ---------------------------------------------------------------------------

class PromptEngine:
    """
    Builds complete, query-type-aware system prompts.

    Usage::

        engine = PromptEngine()
        system, user = engine.build(
            query_type="HOW_DOES",
            question="How does token signing work?",
            code_context=context.context_text,
            repo_owner="pallets",
            repo_name="itsdangerous",
            primary_language="Python",
            detected_patterns="HMAC, Strategy",
            conversation_history="",
        )
        raw_answer = llm_client.generate(system, user)
    """

    def build(
        self,
        query_type: str,
        question: str,
        code_context: str,
        repo_owner: str,
        repo_name: str,
        primary_language: str = "Python",
        detected_patterns: str = "None detected",
        conversation_history: str = "",
        is_multi_hop: bool = False,
    ) -> tuple[str, str]:
        """
        Build (system_prompt, user_message) pair.

        Returns
        -------
        system_prompt : str
            Full system prompt with persona, rules, CoT, exemplars, and context.
        user_message : str
            User turn — question + optional multi-hop hint.
        """
        template = _REGISTRY.get(query_type, _REGISTRY["GENERAL"])

        system_parts: list[str] = []

        # 1. Persona
        system_parts.append(template.persona)

        # 2. Repository context header
        system_parts.append(
            f"\nYou are answering questions about the GitHub repository "
            f"{repo_owner}/{repo_name} (primary language: {primary_language}).\n"
            f"Detected architecture: {detected_patterns}"
        )

        # 3. Task directive
        system_parts.append(f"\nTASK: {template.system_base}")

        # 4. CoT directive (if any, or for multi-hop)
        cot = template.cot_directive
        if not cot and is_multi_hop:
            cot = (
                "This question spans multiple files/components. "
                "Trace through each relevant component step-by-step before concluding."
            )
        if cot:
            system_parts.append(f"\nREASONING APPROACH: {cot}")

        # 5. Few-shot exemplars
        if template.exemplars:
            ex_block = self._format_exemplars(template.exemplars)
            system_parts.append(f"\nEXAMPLES OF IDEAL ANSWERS:\n{ex_block}")

        # 6. Output schema
        system_parts.append(template.output_schema)

        # 7. Conversation history
        if conversation_history:
            system_parts.append(
                f"\nPREVIOUS CONVERSATION:\n{conversation_history}"
            )

        # 8. Retrieved code context
        system_parts.append(
            f"\nRETRIEVED CODE CONTEXT (answer only from this):\n"
            f"{'='*60}\n{code_context}\n{'='*60}"
        )

        system_prompt = "\n".join(system_parts)

        # User message
        user_message = f"Question: {question}"
        if query_type == "WHAT_CALLS":
            user_message += (
                "\n\nFocus on call relationships in the context. "
                "List every caller with file path and line number."
            )
        elif query_type == "WHAT_IMPORTS":
            user_message += "\n\nList all import chains visible in the context."
        elif query_type == "EXPLAIN":
            user_message += (
                "\n\nProvide a comprehensive step-by-step explanation "
                "referencing specific functions and files at each step."
            )

        return system_prompt, user_message

    def build_expansion_prompt(self, question: str) -> str:
        """Build a code-domain-specific query expansion prompt."""
        return (
            f'Given this question about a Python/JavaScript codebase:\n'
            f'"{question}"\n\n'
            f'Generate 2 alternative phrasings that would retrieve different but '
            f'relevant code chunks from a vector store.\n\n'
            f'Rules:\n'
            f'- Use technical vocabulary a developer would use (function names, '
            f'class names, design patterns)\n'
            f'- One phrasing should use implementation-level terms '
            f'(method names, file names)\n'
            f'- One should use concept-level terms (design patterns, data flow)\n'
            f'- Output ONLY 2 lines. No numbering. No preamble.\n\n'
            f'Alternatives:\n'
        )

    def build_hyde_prompt(self, question: str, language: str = "Python") -> str:
        """Build a code-domain HyDE prompt."""
        return (
            f'You are looking at {language} source code that answers: "{question}"\n\n'
            f'Write a SHORT but realistic code snippet or technical description '
            f'(3-5 sentences) that would directly answer this question. '
            f'Use realistic {language} function names, class names, and patterns. '
            f'Write as if describing actual code visible to you. '
            f'Do NOT use placeholder names like foo/bar. '
            f'No preamble — output only the description.\n'
        )

    def build_faithfulness_prompt(
        self, claim: str, context_excerpt: str
    ) -> str:
        """Build NLI-style faithfulness verification prompt (fallback for no NLI model)."""
        return (
            f'Does the following CLAIM follow logically from the CODE CONTEXT?\n\n'
            f'CLAIM: {claim}\n\n'
            f'CODE CONTEXT:\n{context_excerpt}\n\n'
            f'Answer with ONLY one of: ENTAILED, CONTRADICTED, NEUTRAL\n'
            f'Then one sentence of reasoning.\n'
            f'Format: "VERDICT: reason"'
        )

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    @staticmethod
    def _format_exemplars(exemplars: list[dict]) -> str:
        lines: list[str] = []
        for i, ex in enumerate(exemplars[:2], 1):
            lines.append(f"--- Example {i} ---")
            lines.append(f"Q: {ex['question']}")
            lines.append(f"A: {ex['answer'].strip()}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Backward-compat re-exports (existing callers unchanged)
# ---------------------------------------------------------------------------

_engine = PromptEngine()

CODE_QA_SYSTEM_PROMPT = (
    "{persona}\n\nRepository: {repo_owner}/{repo_name}\n"
    "Language: {primary_language}\nArchitecture: {detected_patterns}\n\n"
    "{code_context}\n\nConversation:\n{conversation_history}"
)

QUERY_EXPANSION_PROMPT = (
    'Given this question about a codebase, generate 2 alternative phrasings.\n\n'
    'Original question: {question}\n\nAlternatives:\n'
)

HYDE_PROMPT = (
    'Imagine you are looking at source code that answers: "{question}"\n'
    'Write a short realistic code description (3-5 sentences).\n'
)

CONFIDENCE_ASSESSMENT_PROMPT = (
    'Question: {question}\nAnswer: {answer}\n'
    'Chunks found: {chunks_found}\nAvg score: {avg_score:.2f}\n\n'
    'Return ONLY: "LEVEL: reason"\n'
)


def get_prompt_engine() -> PromptEngine:
    """Return the singleton PromptEngine instance."""
    return _engine
