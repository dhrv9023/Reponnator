"""
tests/test_qa_citations.py — POST /api/qa returns citations that exist: retrieved chunks, real lines, real source.

Regression for: the router read ``response.chunks_used``, which RAGResponse does not have, so it always returned none.
Real parse, chunk, embed and retrieval over the fixture repository; the LLM is fake and the network is closed.
"""

import json

import pytest
from fastapi.testclient import TestClient

import config
from api.citations import SNIPPET_LINES, build_citations
from parsing.extractors.redaction import redact_text
from api.main import app
from api.routers import qa
from rag import Citation, cache_layer, faithfulness_guard, hybrid_retriever, rag_pipeline
from rag.query_processor import QueryProcessor
from rag.response_formatter import ResponseFormatter
from tests import rag_fixtures

KEY = f"{rag_fixtures.OWNER}__{rag_fixtures.NAME}"
COMMIT = "a" * 40


@pytest.fixture(scope="module")
def api():
    rag_fixtures.build_indexed_repo()
    llm = rag_fixtures.FakeLLM()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(hybrid_retriever, "_load_cross_encoder", lambda: None)
        mp.setattr(hybrid_retriever, "_cross_encoder_available", False)
        mp.setattr(faithfulness_guard, "_load_nli_model", lambda: None)
        mp.setattr(faithfulness_guard, "_nli_available", False)
        mp.setattr(QueryProcessor, "_setup_nltk", lambda self: None)
        mp.setattr(rag_pipeline, "LLMClient", lambda: llm)
        qa._get_pipeline.cache_clear()
        cache_layer._registry.clear()
        qa._get_pipeline(KEY).embedder.embed_query("warm up")
        rag_fixtures.forbid_network(mp)
        with TestClient(app) as client:
            yield client, llm
        qa._get_pipeline.cache_clear()


def ask(client, question):
    r = client.post("/api/qa", json={"repo_key": KEY, "question": question})
    assert r.status_code == 200, r.text
    return r.json()


def assert_matches_disk(citation):
    repo = config.DATA_DIR / KEY
    chunks = {c["chunk_id"]: c for c in map(json.loads, (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines())}
    chunk = chunks[citation["chunk_id"]]                              # the citation is a real chunk
    assert citation["filename"] == chunk["file_path"]
    assert (citation["line_start"], citation["line_end"]) == (chunk["start_line"], chunk["end_line"])
    lines = (repo / "files" / citation["filename"]).read_text(encoding="utf-8").split("\n")
    cited = lines[citation["line_start"] - 1:citation["line_end"]][:SNIPPET_LINES]
    assert citation["snippet"] == redact_text("\n".join(line.rstrip() for line in cited))     # exactly those lines, secrets masked


def test_answer_has_several_accurate_citations(api):
    client, _ = api
    body = ask(client, "How does the Signer class work?")
    assert len(body["citations"]) >= 2
    for citation in body["citations"]:
        assert_matches_disk(citation)
        assert citation["commit_sha"] is None and citation["source_url"] is None      # the fixture is not pinned
    assert any(c["filename"].endswith("signer.py") for c in body["citations"])


def test_cached_answer_keeps_its_citations(api):
    client, llm = api
    first = ask(client, "Where is the signature verified?")
    calls = len(llm.calls)
    again = ask(client, "Where is the signature verified?")
    assert len(llm.calls) == calls and again["citations"] == first["citations"] and first["citations"]


def test_pinned_repository_gives_a_commit_link(api):
    client, _ = api
    manifest_path = config.DATA_DIR / KEY / "manifest.json"
    original = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(original)
    manifest["snapshot"] = {"status": "pinned", "commit_sha": COMMIT, "owner": "fixture", "name": "signing"}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    try:
        c = ask(client, "What does the Signer class do?")["citations"][0]
    finally:
        manifest_path.write_text(original, encoding="utf-8")
    assert c["commit_sha"] == COMMIT
    assert c["source_url"] == f"https://github.com/fixture/signing/blob/{COMMIT}/{c['filename']}#L{c['line_start']}-L{c['line_end']}"


def test_low_confidence_answer_without_support_has_no_citations(api, monkeypatch):
    client, llm = api
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "I am not sure.")
    monkeypatch.setattr(ResponseFormatter, "_is_chunk_referenced", lambda self, answer, chunk: False)
    body = ask(client, "Tell me about billing")
    assert body["confidence"] == "low" and body["citations"] == []


def test_abstention_is_not_given_sources(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(faithfulness_guard.FaithfulnessGuard, "verify",
                        lambda self, answer, context_text, skip_nli=False, question="", known=(): faithfulness_guard.FaithfulnessReport(raw_answer=answer, final_answer=faithfulness_guard.ABSTENTION_ANSWER))
    body = ask(client, "Explain the serializer")
    assert body["citations"] == [] and "Sources" not in body["answer"]


def _citation(chunk_id="c1", path="a.py", start=1, end=2):
    return Citation(file_path=path, function_name=None, class_name=None, start_line=start, end_line=end, chunk_id=chunk_id, relevance="x")


def test_missing_or_stale_metadata_invents_nothing(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "a.py").write_text("one\ntwo\nthree", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside files/", encoding="utf-8")
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"path": "a.py", "sha": "new"}]}), encoding="utf-8")
    chunks = {"c1": {}, "old": {"sha": "old"}}
    build = lambda c: build_citations([c], chunks, tmp_path)                                       # noqa: E731

    assert build(_citation(chunk_id="not-retrieved")) == []
    assert build(_citation(path="unknown")) == []
    for start, end in ((0, 0), (3, 1), (2, 99)):                       # no range, reversed, past the end
        (c,) = build(_citation(start=start, end=end))
        assert (c.line_start, c.line_end, c.snippet) == (None, None, None), (start, end)
    (c,) = build(_citation(chunk_id="old"))                            # the file changed after chunking
    assert (c.line_start, c.snippet, c.source_url) == (None, None, None)
    (c,) = build(_citation(path="../secret.txt"))
    assert c.snippet is None
    (c,) = build(_citation())
    assert (c.line_start, c.line_end, c.snippet) == (1, 2, "one\ntwo")
    assert build_citations([], chunks, tmp_path) == []


def test_text_block_omits_missing_line_numbers():
    text = ResponseFormatter()._format_answer_with_citations("A.", [_citation(start=0, end=0)])
    assert "a.py — " in text and "0-0" not in text


def test_declined_answer_is_marked_insufficient(api, monkeypatch):
    client, llm = api
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "Insufficient context. Suggested queries: [x]")
    body = ask(client, "What is the purpose of this repository?")
    assert body["mode"] == "insufficient"


def test_named_chunk_outranks_incidental_match():
    from rag import RetrievedChunk
    fm = ResponseFormatter()
    named = RetrievedChunk.__new__(RetrievedChunk)
    other = RetrievedChunk.__new__(RetrievedChunk)
    for c, cid, meta, score in ((named, "n", {"qualified_name": "Check.get_status", "file_path": "hc/api/models.py"}, 0.1),
                                (other, "o", {"file_path": "tests/t.py"}, 9.0)):
        c.chunk_id, c.metadata, c.combined_score, c.content = cid, meta, score, "x"
    assert fm._is_named("get_status decides it", named) and not fm._is_named("get_status decides it", other)


def test_a_short_answer_still_gets_the_code_the_question_names(api, monkeypatch):
    # observed: "Does sweep_claims remove a claim that is still open?" - "No, it does not." was right and came without any source
    client, llm = api
    monkeypatch.setattr(llm, "generate", lambda *a, **k: "No, it does not.")
    body = client.post("/api/qa", json={"repo_key": KEY, "question": "Does verify_signature change the value?"}).json()
    assert any(c["filename"].endswith("signer.py") for c in body["citations"]) and not any(c["named"] for c in body["citations"])
