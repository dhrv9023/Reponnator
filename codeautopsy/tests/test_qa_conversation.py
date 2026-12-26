"""
tests/test_qa_conversation.py — follow-up questions, refusals and failures of POST /api/qa.

Regressions for: earlier turns never reached the model; the third question of a conversation crashed; an answer cached in one
conversation was returned for the same words in another; refusals carried unrelated sources.  The LLM is fake, the network closed.
"""

import json
from types import SimpleNamespace

import pytest

from api.routers import qa
from api.self_description import describe, is_about_the_project
from parsing.parse_orchestrator import parse_repository
from rag.context_compressor import ContextCompressor
from rag.faithfulness_guard import FaithfulnessGuard
from rag.llm_client import LLMError
from tests.blueprint_fixtures import SIMPLE, make_repo
from tests.test_qa_citations import KEY, api  # noqa: F401  (fixture)


def post(client, question, session_id=None, status=200):
    r = client.post("/api/qa", json={"repo_key": KEY, "question": question, "session_id": session_id})
    assert r.status_code == status, r.text
    return r.json()


def test_a_follow_up_sees_the_earlier_question_but_not_the_earlier_answer(api):  # noqa: F811
    client, llm = api
    first = post(client, "Which class signs values?")
    second = post(client, "And how does it check them?", first["session_id"])
    prompt = llm.calls[-1][0]
    assert second["session_id"] == first["session_id"]
    assert "EARLIER QUESTIONS" in prompt and "Which class signs values?" in prompt
    history = prompt.split("EARLIER QUESTIONS")[1].split("RETRIEVED CODE CONTEXT")[0]
    assert first["answer"].split("\n")[0] not in history           # an earlier answer can be wrong, so it is never shown as if it were known


def test_a_first_question_has_no_history(api):  # noqa: F811
    client, llm = api
    post(client, "Where is the serializer defined exactly?")
    assert "EARLIER QUESTIONS" not in llm.calls[-1][0]


def test_a_follow_up_is_not_answered_from_another_conversation(api):  # noqa: F811
    client, llm = api
    post(client, "How does that part work?")                          # cached as a first question
    other = post(client, "What does the Serializer class do?")
    calls = len(llm.calls)
    post(client, "How does that part work?", other["session_id"])
    assert len(llm.calls) > calls


def test_a_cached_answer_starts_its_own_conversation(api):  # noqa: F811
    client, llm = api
    a = post(client, "What signs the payload here?")
    b = post(client, "What signs the payload here?")
    assert a["session_id"] != b["session_id"]
    post(client, "Why is that so?", b["session_id"])
    assert "What signs the payload here?" in llm.calls[-1][0].split("EARLIER QUESTIONS")[1]


def test_long_conversations_do_not_crash(api):  # noqa: F811
    client, _ = api
    session = None
    for n in range(5):
        session = post(client, f"What does the Signer class do, part {n}?", session)["session_id"]
    turns = [SimpleNamespace(question=f"What does FooBar{i} do?", answer="x") for i in range(6)]
    assert "FooBar0" in ContextCompressor()._compress_history(SimpleNamespace(turns=turns))


def test_an_unknown_conversation_starts_a_new_one(api):  # noqa: F811
    client, _ = api
    body = post(client, "What does the Signer class do now?", "00000000")
    assert body["mode"] == "answer" and body["session_id"] != "00000000"


@pytest.mark.parametrize("bad", ["../../manifest", "..", "a/b", "x" * 60])
def test_a_session_id_cannot_name_another_file(api, bad):  # noqa: F811
    post(api[0], "What?", bad, status=422)


def test_a_refusal_has_no_citations(api, monkeypatch):  # noqa: F811
    client, llm = api
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "Insufficient context. Suggested queries: [What does the Signer class in signer.py do?]")
    body = post(client, "How are Stripe payments handled?")
    assert body["mode"] == "insufficient" and body["citations"] == []


def test_a_partial_answer_keeps_only_the_code_it_names(api, monkeypatch):  # noqa: F811
    client, llm = api
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "Signer in signer.py signs and verifies values. The provided context does not show key rotation.")
    body = post(client, "How are signing keys rotated?")
    assert body["mode"] == "insufficient"
    assert body["citations"] and all(c["named"] for c in body["citations"])


def test_named_marks_the_code_the_answer_mentions(api):  # noqa: F811
    body = post(api[0], "Which file holds the signing code?")
    assert any(c["named"] and c["filename"].endswith("signer.py") for c in body["citations"])


@pytest.mark.parametrize("message, reason", [
    ("Ollama did not answer within 180 s", "timeout"),
    ('Ollama returned 404: model "x" not found', "model_missing"),
    ("Ollama not running or not accessible", "model_unavailable"),
])
def test_without_a_model_the_reason_is_given_and_nothing_internal(api, monkeypatch, message, reason):  # noqa: F811
    client, llm = api

    def fail(*a, **kw):
        raise LLMError(message)
    monkeypatch.setattr(llm, "generate", fail)
    body = post(client, f"What does Signer.sign do when {reason}?")
    assert body["mode"] == "evidence_only" and body["reason"] == reason and body["citations"]
    assert message not in json.dumps(body)
    assert post(client, "And then?", body["session_id"])["mode"] == "evidence_only"      # its session id is still accepted


def test_the_reason_the_client_gives_is_used():
    assert qa._why(LLMError("Gemini refused the key (status 403)", "key_refused")) == "key_refused"


def test_an_answer_cut_off_at_the_limit_loses_its_opening_tag():
    assert FaithfulnessGuard._strip_xml("<answer>\nThe Signer signs").strip() == "The Signer signs"


def test_a_refusal_with_a_note_of_the_guard_is_still_a_refusal():
    # observed on microblog, "What is this project for?": it was shown as an answer, with five unrelated sources
    a = "Insufficient context. Suggested queries: What does app/tasks.py do?\n\n⚠️ Not written in the code that was found, so check before relying on it: `app/tasks.py`."
    assert qa.answer_mode(a) == "insufficient" and qa._declined(a)


def test_the_same_lines_are_cited_once(api):  # noqa: F811
    cites = post(api[0], "How do the signer and the serializer work together?")["citations"]
    places = [(c["filename"], c["line_start"], c["line_end"]) for c in cites]
    assert len(places) == len(set(places))


@pytest.mark.parametrize("question, whole", [
    ("What is this project for?", True), ("what does this repo do", True), ("What's the purpose of the application?", True), ("What does shop do?", True), ("Summarize this codebase.", True),
    ("What does this function do?", False), ("What does the app do when a user logs in?", False), ("What is the project structure?", False), ("What does Shop.save do?", False),
])
def test_only_questions_about_the_whole_project_are_quoted(question, whole):
    assert is_about_the_project(question, "shop") is whole


def test_the_project_describes_itself_with_its_lines(tmp_path):
    folder = make_repo(tmp_path, {**SIMPLE, "README.md": "# Shop\n\nShop takes orders over HTTP and charges customers for them.\n"})
    parse_repository(folder, force_reparse=True)
    text, (citation,) = describe(folder)
    assert "Shop takes orders over HTTP" in text
    assert (citation.filename, citation.line_start, citation.named) == ("README.md", 3, True) and citation.snippet.startswith("Shop takes orders")


def test_a_project_that_does_not_describe_itself_is_not_described(tmp_path):
    folder = make_repo(tmp_path, SIMPLE)
    parse_repository(folder, force_reparse=True)
    assert describe(folder) is None


def test_a_description_is_part_of_the_conversation(api, monkeypatch):  # noqa: F811
    client, llm = api
    monkeypatch.setattr(qa, "describe", lambda folder: ("Its README.md says: signs values.", []))
    calls = len(llm.calls)
    first = post(client, "What does this project do?")
    assert len(llm.calls) == calls and first["mode"] == "answer"
    again = post(client, "Which class is that in?", first["session_id"])      # nothing in particular was asked about before
    assert again["mode"] == "clarify" and again["session_id"] == first["session_id"] and len(llm.calls) == calls


@pytest.mark.parametrize("answer, mode", [
    ("This is not in the code.", "insufficient"), ("This is not shown in the code.", "insufficient"), ("That is not in the provided code.", "insufficient"),
    ("The provided code does not contain any information about a payment provider.", "insufficient"),
    ("The given code sets no limit when `timeout` is None, so it waits.", "answer"),
    ("This is not in the code of `Signer`: it is set in `Serializer`.", "answer"), ("The key is not in the code path.", "answer"),
])
def test_a_bare_statement_of_absence_is_not_an_answer(answer, mode):
    assert qa.answer_mode(answer) == mode
