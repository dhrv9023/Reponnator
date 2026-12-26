"""
tests/test_qa_integrity.py — what a Q&A citation does and does not show (Evidence Integrity milestone).

A citation means: the file exists, the lines exist, the link is pinned (tests/test_qa_citations.py).  It does not mean the cited code
supports the answer.  These tests pin down the cases seen with the real model: declines, "not in the provided context" answers,
and citations for code the answer names.  No model is called.
"""

import pytest

from api.routers.qa import answer_mode
from rag import RetrievedChunk
from rag.response_formatter import ResponseFormatter


def chunk(cid, path, qualified=None, score=0.1, content="x = 1"):
    c = RetrievedChunk.__new__(RetrievedChunk)
    c.chunk_id, c.combined_score, c.content = cid, score, content
    c.metadata = {"file_path": path, "qualified_name": qualified or "", "class_name": (qualified or "").split(".")[0] if qualified and "." in qualified else ""}
    return c


@pytest.mark.parametrize("answer", [
    "Insufficient context. Suggested queries: [What does microblog.py do?]",                              # purpose question missed by retrieval
    "I don't have enough verified context to answer this confidently. Try asking a more specific question.",   # the abstention text
])
def test_declines_are_insufficient_even_with_search_matches(answer):
    assert answer_mode(answer) == "insufficient"


def test_absence_from_the_context_is_not_absence_from_the_repository():
    # observed on healthchecks: the ping route exists, retrieval did not find it, the answer said there was no endpoint
    a = "There is no direct API endpoint mentioned in the provided context that triggers this function."
    assert answer_mode(a) == "insufficient"


@pytest.mark.parametrize("answer", [
    "The secret key is set in config.py as SECRET_KEY, read from the environment.",
    "404 errors are handled by not_found_error; it renders errors/404.html.",
    "There is no database in this library; signatures are computed from the key.",   # an absence claim about the repository stays an answer; the faithfulness guard and the reader judge it
])
def test_ordinary_answers_stay_answers(answer):
    assert answer_mode(answer) == "answer"


def test_the_sources_footer_does_not_change_the_mode():
    assert answer_mode("The key is in config.py.\n\n---\n📍 Sources:\n• config.py:9-19 — Config\nThe provided context shows nothing else.") == "answer"


class TestCitationSelection:
    fm = ResponseFormatter()

    def test_named_code_is_cited_even_when_only_the_bare_method_name_is_written(self):
        # observed on healthchecks: the answer quoted get_status of Check; the chunk is "Check.get_status"
        c = chunk("a", "hc/api/models.py", "Check.get_status")
        assert self.fm._is_chunk_referenced("A check is down when the `get_status` method returns 'down'.", c)

    def test_a_short_common_name_is_not_enough(self):
        c = chunk("b", "x/y.py", "Thing.get")
        assert not self.fm._is_named("We get the value from the settings.", c)

    def test_unrelated_chunk_is_not_cited(self):
        c = chunk("c", "docs/conf.py", None, content="project = 'x'")
        assert not self.fm._is_chunk_referenced("The key is read from the environment.", c)

    def test_named_citations_come_before_incidental_ones_when_the_list_is_cut(self):
        class Ctx:
            primary_chunks = [chunk(f"i{n}", f"t/test_{n}.py", None, score=9.0 - n, content="secret key environment value signer") for n in range(12)] + [chunk("n", "config.py", "Config", score=0.01)]
            expanded_chunks: list = []
        cites = self.fm._extract_citations("The secret key is configured in config.py via the environment value.", Ctx())
        assert len(cites) <= 10 and cites[0].file_path == "config.py"


def test_the_faithfulness_guard_note_is_not_a_decline():
    # real answer (healthchecks, "How does the system decide that a check is down?"): partial answer plus the guard's note
    a = ('If the check\'s status is "down", it is immediately considered down (test_get_status_obeys_down_status).\n\n'
         "⚠️ 3 of 4 statements could not be confirmed automatically. They can still be right.")
    assert answer_mode(a) == "answer"


def test_llm_cache_does_not_reuse_an_answer_for_a_different_context(tmp_path, monkeypatch):
    # the key used to be the first 500 characters of each prompt: same question, different retrieved code -> old answer
    from rag import cache_layer
    c = cache_layer.CacheLayer.__new__(cache_layer.CacheLayer)
    c._l1, c._l2 = cache_layer._L1Cache(), cache_layer._L2Cache(str(tmp_path))
    c._stats = {"llm_hits_l1": 0, "llm_hits_l2": 0, "llm_misses": 0}
    system = "S" * 600
    c.set_llm(system + "context A", "Q", "answer about A")
    assert c.get_llm(system + "context B", "Q") is None
    assert c.get_llm(system + "context A", "Q") == "answer about A"


class TestFaithfulnessScoring:
    """Regression: only the first 2000 characters of the context were read, and "neutral" was taken for "entailment"."""

    class Model:
        def predict(self, pairs, apply_softmax=True):
            # [contradiction, entailment, neutral]: a chunk entails a claim when it holds the claim's last word
            return [[0.0, 0.9, 0.1] if claim.rstrip(".").split()[-1] in chunk else [0.05, 0.05, 0.9] for chunk, claim in pairs]

    def verify(self, monkeypatch, answer, context):
        from rag import faithfulness_guard as g
        monkeypatch.setattr(g, "_load_nli_model", lambda: self.Model())
        monkeypatch.setattr(g, "_nli_available", True)
        return g.FaithfulnessGuard().verify(answer, context)

    def test_a_statement_about_a_later_chunk_is_supported(self, monkeypatch):
        context = "\n---\n".join(["first " + "x " * 2000, "second " + "y " * 2000, "def create(): starts the application"])
        report = self.verify(monkeypatch, "The function create starts the application.", context)
        assert report.supported_fraction == 1.0 and not report.was_rewritten

    def test_a_neutral_score_is_not_support(self, monkeypatch):
        report = self.verify(monkeypatch, "Payments are handled by Stripe.", "def create(): pass")
        assert report.supported_fraction == 0.0 and "enough verified context" in report.final_answer
