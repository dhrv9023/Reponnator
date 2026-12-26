"""rag/followup.py — a follow-up question becomes a search of its own: from the reader's questions, never from earlier answers."""

from types import SimpleNamespace

import pytest

from rag.followup import CLARIFY, contextualize
from rag.query_processor import QueryProcessor
from tests.test_qa_citations import KEY, api  # noqa: F401  (fixture)
from tests.test_qa_conversation import post

KNOWN = {"User.follow", "follow", "get_lr", "Signer", "Serializer", "User.check_token", "check_token", "verify_token", "ping_by_slug", "translate"}


def ask(question, *turns):
    """turns: (question, answer) pairs, or questions alone"""
    pairs = [t if isinstance(t, tuple) else (t, "An answer.") for t in turns]
    return contextualize(question, [SimpleNamespace(question=q, answer=a) for q, a in pairs], KNOWN)


@pytest.mark.parametrize("question, before, searched", [
    ("Which route calls it?", "What does the User.follow method do?", "Which route calls User.follow?"),
    ("Which tests cover that function?", "What does translate do?", "Which tests cover translate?"),
    ("What are its parameters?", "What does get_lr do?", "What are get_lr's parameters?"),
    ("When does it return 409?", "What does ping_by_slug do?", "When does ping_by_slug return 409?"),
    ("What does it return?", "How does GET /search work?", "What does GET /search return?"),
    ("Why?", "What does get_lr do?", "Why? (get_lr)"),
])
def test_the_subject_of_the_earlier_question_is_written_out(question, before, searched):
    r = ask(question, before)
    assert r.question == searched and r.used_history and len(r.names) == 1


def test_a_shared_noun_brings_the_topic_along():
    r = ask("Where is the token validated?", ("How does API authentication work?", "It sends a token."))
    assert r.used_history and "API" in r.question and "authentication" in r.question and r.names == []


def test_the_subject_survives_a_third_and_fourth_turn():
    turns = ["What does get_lr do?", "Where is it called?", "What are its parameters?"]
    assert ask("When does it change?", *turns).question == "When does get_lr change?"
    topic = [("How does API authentication work?", "It sends a token."), ("Where is the token validated?", "In check_token.")]
    r = ask("How long is it valid?", *topic)
    assert r.question.startswith("How long is the token valid?") and "authentication" in r.question


@pytest.mark.parametrize("question", ["How does email sending work?", "What separator does Signer use by default?", "What does ping_by_slug do?", "How does GET /search work?"])
def test_a_new_subject_leaves_the_old_one_behind(question):
    r = ask(question, "What does get_lr do?", "Where is it called?")
    assert r.question == question and not r.used_history and "get_lr" not in r.names and not r.hints
    assert ask("What does it return?", "What does get_lr do?", question).question != "What does get_lr return?"


def test_an_exact_name_is_kept_as_typed():
    assert ask("What is `POSTS_PER_PAGE` set to?", "What does get_lr do?").names == ["POSTS_PER_PAGE"]


def test_an_earlier_answer_is_no_evidence():
    # the answer is wrong: verify_token is a real name, payments_token is invented, and neither was asked about
    wrong = ("How does API authentication work?", "The token is checked by `verify_token` and `payments_token` in billing.py.")
    r = ask("Where is the token validated?", wrong)
    assert r.names == [] and "verify_token" not in r.question        # never looked up exactly, never part of the question
    assert r.hints == ["verify_token"]                               # an extra search word, because the index has it
    assert "billing" not in r.question and "payments_token" not in str(r)


def test_two_possible_subjects_are_asked_about_and_the_reply_completes_the_question():
    r = ask("What does it return?", "Compare Signer and Serializer")
    assert r.clarify == f"{CLARIFY} “it”: `Signer` or `Serializer`?"
    assert ask("Signer", "Compare Signer and Serializer", ("What does it return?", r.clarify)).question == "What does Signer return?"
    assert ask("What does get_lr do?", "Compare Signer and Serializer", ("What does it return?", r.clarify)).question == "What does get_lr do?"


@pytest.mark.parametrize("question, before", [("How does it work?", []), ("Which class is that in?", ["What does this project do?"])])
def test_a_pronoun_without_anything_before_it_is_asked_about(question, before):
    assert ask(question, *before).clarify.startswith(CLARIFY)


@pytest.mark.parametrize("question", ["Which function ensures that tokens expire?", "Where is the function that verifies tokens?", "How are passwords stored?"])
def test_an_ordinary_first_question_is_not_touched(question):
    assert ask(question) == contextualize(question, []) and ask(question).question == question and ask(question).clarify is None


def test_old_context_does_not_outrank_a_new_question():
    qp = QueryProcessor.__new__(QueryProcessor)
    qp.llm_client, qp.known_names, qp._stopwords = SimpleNamespace(generate_short=lambda *a, **k: ""), frozenset(KNOWN), None
    turns = [SimpleNamespace(question="What does get_lr do?", answer="`get_lr` is called by `User.follow`.")]
    q = qp.process("What separator does Signer use?", SimpleNamespace(turns=turns))
    assert "get_lr" not in str(q) and "User.follow" not in str(q)


# --- through the endpoint, with real retrieval and a fake model

def test_the_follow_up_is_searched_again_and_the_model_is_told_what_it_means(api):  # noqa: F811
    client, llm = api
    first = post(client, "What does the Signer.unsign method do?")
    post(client, "Which exception does it raise?", first["session_id"])
    system, user = llm.calls[-1]
    assert "Which exception does Signer.unsign raise?" in user
    assert "raise ValueError" in system.split("RETRIEVED CODE CONTEXT")[1]


def test_an_ambiguous_follow_up_costs_no_model_call_and_shows_no_source(api):  # noqa: F811
    client, llm = api
    first = post(client, "What is the difference between Signer and Serializer?")
    calls = len(llm.calls)
    asked = post(client, "What does it return?", first["session_id"])
    assert asked["mode"] == "clarify" and asked["citations"] == [] and len(llm.calls) == calls
    post(client, "Serializer", first["session_id"])
    assert "What does Serializer return?" in llm.calls[-1][1]


def test_a_wrong_earlier_answer_is_not_shown_to_the_model(api, monkeypatch):  # noqa: F811
    client, llm = api
    with monkeypatch.context() as m:
        m.setattr(llm, "generate", lambda *a, **k: "Signer.sign encrypts the value with AES in signer.py.")
        first = post(client, "How does Signer.sign protect a value?")
    post(client, "Which algorithm does it use?", first["session_id"])
    assert "AES" not in "".join(llm.calls[-1]) and "sha256" in llm.calls[-1][0]


def test_a_conversation_belongs_to_one_repository(api):  # noqa: F811
    client, _ = api
    session = post(client, "What does the Signer class do?")["session_id"]
    from rag.conversation import ConversationManager, SessionNotFoundError
    import config
    with pytest.raises(SessionNotFoundError):
        ConversationManager("other", "repo", config.DATA_DIR).get_session(session)


# --- "the two", and short names inside a conversation about one class (observed on robfig/cron)

CRON = {"Cron", "Cron.Start", "Cron.Run", "Cron.Stop", "Start", "Run", "Stop", "Signer", "Signer.sign", "Signer.unsign", "sign", "unsign", "TimestampSigner", "TimestampSigner.sign",
        "Store.load", "Cache.load", "load"}
START, RUN = "What does Cron.Start do when it is already running?", "And Run?"


@pytest.mark.parametrize("question, before, names", [
    ("And Run?", [START], ["Cron.Run"]),
    ("And Cache.load?", ["What does Store.load do when the key is unknown?"], ["Cache.load"]),
    ("What is the difference between the two?", [START, RUN], ["Cron.Start", "Cron.Run"]),
    ("Do both of them block?", [START, RUN], ["Cron.Start", "Cron.Run"]),
    ("What does the second one return?", [START, RUN], ["Cron.Run"]),
    ("And unsign?", ["What does Signer.sign do?"], ["Signer.unsign"]),
    ("Compare the two.", ["What does Signer.sign do?", "And unsign?"], ["Signer.sign", "Signer.unsign"]),
    ("What do they return?", ["Compare Store.load and Cache.load"], ["Store.load", "Cache.load"]),
    ("Who calls that function?", [START], ["Cron.Start"]),
    ("What happens after that?", [START], ["Cron.Start"]),
    ("Why does it return this?", [START], ["Cron.Start"]),
    ("What does load do?", ["What does Signer.sign do?"], ["load"]),              # Signer has no load: nothing is guessed
])
def test_what_a_follow_up_points_to(question, before, names):
    r = contextualize(question, [SimpleNamespace(question=b, answer="x") for b in before], CRON)
    assert r.names == names and r.clarify is None and all(n in r.question for n in names)


def test_a_name_alone_asks_the_question_before_it_again():
    r = contextualize("And Cache.load?", [SimpleNamespace(question="What does Store.load do when the key is unknown?", answer="x")], CRON)
    assert "What does Cache.load do when the key is unknown?" in r.question and "Store.load" not in r.question


def test_one_of_two_is_still_asked_about():
    r = contextualize("What does it return?", [SimpleNamespace(question="Compare Store.load and Cache.load", answer="x")], CRON)
    assert r.clarify == f"{CLARIFY} “it”: `Store.load` or `Cache.load`?"


def test_a_name_with_several_owners_is_said_to_be_ambiguous(tmp_path):
    from rag.exact_source import ExactSource
    rows = [{"chunk_id": f + n, "file_path": f, "qualified_name": n, "chunk_type": "function"} for f, n in
            (("store.py", "Store.load"), ("cache.py", "Cache.load"), ("tests/test_cache.py", "load"), ("store.py", "Store.save"), ("tests/test_store.py", "save"))]
    source = ExactSource(tmp_path, rows)
    assert "2 different things: `Store.load` in store.py, `Cache.load` in cache.py" in source.same_name(["load"])
    assert source.same_name(["save"]) == source.same_name(["Store.load"]) == ""
