"""
Exact facts: the model gets the real route and decorators (rag/exact_source.py), and the guard compares what the answer says with
the code literally (rag/exact_facts.py).

Observed on a real repository: the index kept ``@bp.route`` without its path, the model answered ``/main/follow/<username>`` for
``/follow/<username>`` with a valid citation, and nothing noticed.  Synthetic code, fake scores, no model.
"""

import pytest

from parsing.parse_orchestrator import parse_repository
from rag import RetrievedChunk
from rag import faithfulness_guard as g
from rag.exact_facts import Code, check, misquoted
from rag.exact_source import ExactSource
from tests.blueprint_fixtures import git_blob_sha, make_repo

FILES = {
    "requirements.txt": "flask==3.0\n",
    "app/__init__.py": """
        from flask import Flask
        from app.main import bp as main_bp
        from app.api import bp as api_bp

        app = Flask(__name__)
        app.register_blueprint(main_bp)
        app.register_blueprint(api_bp, url_prefix='/api')
        """,
    "app/main.py": """
        from flask import Blueprint

        bp = Blueprint('main', __name__)


        @bp.route('/follow/<username>', methods=['POST'])
        @login_required
        def follow(username):
            token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"
            return username
        """,
    "app/api.py": """
        from flask import Blueprint

        bp = Blueprint('api', __name__)


        @bp.route('/users/<int:id>', methods=['GET'])
        def get_user(id):
            return id
        """,
    "config.py": """
        class Config:
            POSTS_PER_PAGE = 25
        """,
}


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    repo = make_repo(tmp_path_factory.mktemp("exact"), FILES)
    parse_repository(repo, force_reparse=True)

    def row(cid, path, name, kind="function", **extra):
        text = (repo / "files" / path).read_text(encoding="utf-8")
        lines = text.split("\n")
        start = next(i for i, l in enumerate(lines, 1) if l.lstrip().startswith(("def " + name, "class " + name)))
        return {"chunk_id": cid, "chunk_type": kind, "qualified_name": name, "file_path": path, "start_line": start, "end_line": len(lines) - 1,
                "content": f"Function: {name}\n@bp.route\ndef {name}(...)", "sha": git_blob_sha(text.encode()), **extra}
    rows = [row("follow", "app/main.py", "follow"), row("user", "app/api.py", "get_user"), row("config", "config.py", "Config", "class", defined_symbols=["Config", "Config.POSTS_PER_PAGE"])]
    return ExactSource(repo, rows), {r["chunk_id"]: r for r in rows}


def chunk(row, **extra):
    return RetrievedChunk(chunk_id=row["chunk_id"], content=row["content"], metadata={**row, **extra}, semantic_score=0, keyword_score=0, combined_score=0, retrieval_source="semantic", rank=1)


# --- what the model is given

def test_the_route_and_its_method_reach_the_model(source):
    exact, rows = source
    got = exact.restore([chunk(rows["follow"])])[0]
    assert "@bp.route('/follow/<username>', methods=['POST'])" in got.content and "@login_required" in got.content
    assert "Registered route: POST /follow/<username> (app/main.py:" in got.content


def test_a_prefix_from_another_file_is_part_of_the_registered_route(source):
    exact, rows = source
    assert "Registered route: GET /api/users/<int:id> (" in exact.restore([chunk(rows["user"])])[0].content


def test_the_citation_covers_the_decorators(source):
    exact, rows = source
    got = exact.restore([chunk(rows["follow"])])[0]
    assert got.metadata["start_line"] == rows["follow"]["start_line"] - 2 and got.metadata["end_line"] == rows["follow"]["end_line"]


def test_credentials_stay_masked(source):
    exact, rows = source
    assert "ghp_" not in exact.restore([chunk(rows["follow"])])[0].content


def test_parts_of_one_function_become_one_chunk_and_order_is_kept(source):
    exact, rows = source
    got = exact.restore([chunk(rows["config"]), chunk(rows["follow"]), chunk(rows["follow"]), chunk(rows["user"])])
    assert [c.chunk_id for c in got] == ["config", "follow", "user"] and got[0].content == rows["config"]["content"]


def test_a_file_that_is_not_the_indexed_one_is_not_read(source):
    exact, rows = source
    stale = {**rows["follow"], "sha": "0" * 40}
    changed = ExactSource(exact._folder, [stale])
    assert changed.restore([chunk(stale)])[0].content == stale["content"]


def test_a_path_outside_the_repository_is_not_read(source):
    exact, rows = source
    outside = {**rows["follow"], "file_path": "../manifest.json", "sha": None}
    assert ExactSource(exact._folder, [outside]).restore([chunk(outside)])[0].content == outside["content"]


def test_a_class_named_in_the_question_comes_with_its_code(source):
    """"What does the EmailBackend class do?" was answered with the class below it: the model saw only the names of its methods."""
    exact, rows = source
    row = {"chunk_id": "cls", "chunk_type": "class_summary", "file_path": "config.py", "qualified_name": "Config", "start_line": 1, "end_line": 2,
           "content": "Class: Config", "sha": exact._hashes["config.py"]}
    source = ExactSource(exact._folder, [row])
    named = source.restore([chunk(row)], question="What does the Config class hold?")[0]
    assert named.content == "Class: Config\n\nclass Config:\n    POSTS_PER_PAGE = 25"
    assert (named.metadata["start_line"], named.metadata["end_line"]) == (1, 2)
    assert source.restore([chunk(row)], question="What does Configuration do?")[0].content == "Class: Config"      # not named
    assert ExactSource(exact._folder, [{**row, "sha": "0" * 40}]).restore([chunk(row)], question="Config")[0].content == "Class: Config"      # not the indexed file


def test_a_long_class_is_cut_at_a_line_end_and_says_so(source, monkeypatch):
    exact, _ = source
    monkeypatch.setattr("rag.exact_source.CLASS_CHARS", 20)
    row = {"chunk_id": "cls", "chunk_type": "class_summary", "file_path": "config.py", "qualified_name": "Config", "start_line": 1, "end_line": 2,
           "content": "Class: Config", "sha": exact._hashes["config.py"]}
    text = ExactSource(exact._folder, [row]).restore([chunk(row)], question="Config")[0].content
    assert text.endswith("class Config:\n    ...  (the class continues)")


def test_the_definition_of_a_named_setting_is_added_once(source):
    exact, rows = source
    assert [c.chunk_id for c in exact.definitions("What is POSTS_PER_PAGE set to?", [chunk(rows["follow"])])] == ["config"]
    assert exact.definitions("What is POSTS_PER_PAGE set to?", [chunk(rows["config"])]) == []
    assert exact.definitions("What is UNKNOWN_SETTING?", []) == []


# --- what the guard makes of the answer

CONTEXT = """[main.py::follow]
Registered route: POST /follow/<username> (app/main.py:6)

@bp.route('/follow/<username>', methods=['POST'])
@login_required
def follow(username):
    user = db.session.scalar(sa.select(User).where(User.username == username))
    current_user.follow(user)
---
def get_token(self, expires_in=3600):
    self.token_expiration = now + timedelta(seconds=expires_in)
"""


class Scores:
    """Entailment by claim text; anything else is neutral."""
    def __init__(self, **by_word):
        self.by_word = by_word

    def predict(self, pairs, apply_softmax=True):
        return [[0.0, next((s for w, s in self.by_word.items() if w in claim), 0.05), 0.0] for _, claim in pairs]


def verify(monkeypatch, answer, question="", context=CONTEXT, **scores):
    monkeypatch.setattr(g, "_load_nli_model", lambda: Scores(**scores))
    monkeypatch.setattr(g, "_nli_available", True)
    return g.FaithfulnessGuard().verify(answer, context, question=question)


def test_the_right_route_is_kept_without_a_note(monkeypatch):
    answer = "The route `/follow/<username>` calls the follow method."
    r = verify(monkeypatch, answer, route=0.9)
    assert r.final_answer == answer and r.claim_results[0].verdict == "SUPPORTED"


@pytest.mark.parametrize("wrong", ["/main/follow/<username>", "/users/follow/<username>"])
def test_a_wrong_route_near_the_right_one_is_named_even_when_the_model_scores_it_as_supported(monkeypatch, wrong):
    r = verify(monkeypatch, f"The route `{wrong}` calls the follow method.", route=0.99)
    assert r.claim_results[0].verdict == "NOT_FOUND" and r.nearby_routes == {wrong: "/follow/<username>"}
    assert f"`{wrong}` is not written in the code that was found. The closest route there is `/follow/<username>`." in r.final_answer
    assert r.final_answer.startswith(f"The route `{wrong}`")                  # said, not silently changed


@pytest.mark.parametrize("same", ["/follow/{name}", "/follow/<username>/", "/follow/:username"])
def test_another_spelling_of_the_same_route_is_the_same_route(same):
    assert check(f"It is served at {same}.", Code(CONTEXT)).missing == []


def test_real_names_are_found_and_invented_names_are_reported(monkeypatch):
    r = verify(monkeypatch, "The `follow` view calls `current_user.follow(user)` after `check_permissions` ran.", view=0.9)
    assert r.missing_names == ["check_permissions"] and "check_permissions" in r.final_answer
    assert "wrong" not in r.final_answer and "does not exist" not in r.final_answer       # only what was searched is known


def test_the_short_form_of_a_class_name_is_found():
    code = Code("return HttpResponseNotFound('not found')\ndef user_check_token(): ...")
    assert check("It returns `NotFound`, not `BadRequest`, and calls `check_token`.", code).missing == ["BadRequest", "check_token"]


def test_a_name_from_the_question_is_no_claim_of_the_answer():
    assert check("The code found has no `rotate_keys` function.", Code(CONTEXT), "Where is rotate_keys?").missing == []


@pytest.mark.parametrize("text, missing", [("The token expires after 3600 seconds.", []), ("The token expires after 7200 seconds.", ["7200"]), ("It keeps 32 characters.", ["32"]), ("It expires after 60 minutes.", []), ("It expires after 45 minutes.", ["45"]), ("See lines 120-140 of main.py for the 3 steps.", [])])
def test_exact_numbers(text, missing):
    assert check(text, Code(CONTEXT)).numbers == missing


def test_a_paraphrase_the_model_scores_low_is_kept(monkeypatch):
    answer = "Following requires a login. `follow` looks the person up by username. It then records the relation."
    r = verify(monkeypatch, answer)
    assert r.final_answer.startswith(answer) and r.supported_fraction == 0.0
    assert "could not be confirmed automatically" in r.final_answer
    assert {c.verdict for c in r.claim_results} == {"UNCONFIRMED"}


def test_an_answer_about_something_that_is_not_in_the_code_becomes_a_refusal(monkeypatch):
    r = verify(monkeypatch, "Payments are charged through Stripe with a webhook for refunds.", "How are Stripe payments handled?")
    assert r.final_answer == g.ABSTENTION_ANSWER


def test_a_short_answer_that_introduces_its_quote_is_kept(monkeypatch):
    # the names in "It is set in the `x` field:" count, and so does a quote that differs only in ' and "
    answer = "The default separator is `b'.'`. It is set in the `default_separator` field:\n```python\ndefault_separator: bytes = b'.'\n```"
    r = verify(monkeypatch, answer, "Which separator does Signer use?", context='class Signer:\n    default_separator: bytes = b"."\n')
    assert answer in r.final_answer and not r.misquoted_lines


def test_an_answer_with_an_invented_source_is_refused(monkeypatch):
    # observed on itsdangerous: search missed the definition, and the model invented a field and "quoted" it
    answer = "The default separator is `b'.'`. It is set in the `default_separator` field:\n```python\ndefault_separator: bytes = b'.'\n```"
    r = verify(monkeypatch, answer, "Which separator does Signer use?", context="class Signer:\n    def sign(self, value): return value + self.sep\n")
    assert r.final_answer == g.ABSTENTION_ANSWER and r.misquoted_lines


def test_partly_supported_answers_keep_every_sentence(monkeypatch):
    answer = "The token is stored on the user. Otherwise a new one is made. Its lifetime is configurable by the caller."
    r = verify(monkeypatch, answer, stored=0.9)
    assert answer in r.final_answer and "2 of 3 statements" in r.final_answer


def test_code_that_is_shown_but_not_in_the_source_is_reported():
    real = "```python\n@bp.route('/follow/<username>', methods=['POST'])\ndef follow(username):  # the view\n    ...\n```"
    changed = "```python\n@bp.route('/follow/<username>', methods=['GET', 'POST'])\ndef follow(username):\n```"
    assert misquoted(real, Code(CONTEXT)) == [] and misquoted(changed, Code(CONTEXT)) == ["@bp.route('/follow/<username>', methods=['GET', 'POST'])"]


def test_code_and_headings_are_not_scored_as_sentences():
    claims = g.FaithfulnessGuard._split_into_claims("The relevant code is:\n```python\ndef follow(username): return None\n```\n1. The view follows the user by name.")
    assert claims == ["The view follows the user by name."]


def test_several_chunks_can_support_one_answer(monkeypatch):
    r = verify(monkeypatch, "`follow` is called by the POST route. `get_token` sets an expiry of 3600 seconds.", called=0.9, expiry=0.9)
    assert r.supported_fraction == 1.0 and not r.was_rewritten


# --- HTTP status numbers written as names (three right answers were replaced by a refusal: gorilla/handlers)

GO = "func (h recoveryHandler) ServeHTTP(w http.ResponseWriter) {\n\tif err := recover(); err != nil {\n\t\tw.WriteHeader(http.StatusInternalServerError)\n\t}\n}"


@pytest.mark.parametrize("code, number", [
    ("w.WriteHeader(http.StatusInternalServerError)", "500"), ("return HTTPStatus.NOT_FOUND", "404"), ("HttpResponseNotFound()", "404"), ("sc = HttpServletResponse.SC_FORBIDDEN", "403"),
    ("status.HTTP_422_UNPROCESSABLE_ENTITY", "422"), ("w.WriteHeader(http.StatusOK)", "200"),
])
def test_a_status_number_is_known_by_its_name(code, number):
    assert Code(code).has_number(number)


@pytest.mark.parametrize("code, number", [
    ("w.WriteHeader(http.StatusInternalServerError)", "404"), ("w.WriteHeader(http.StatusOK)", "204"), ("raise NotFoundInCache()", "404"), ("http.StatusOKAY", "200"), ("gone = accepted", "410"),
])
def test_another_status_number_is_still_not_found(code, number):
    assert not Code(code).has_number(number)


def _guarded(monkeypatch, answer, code, question):
    from rag import faithfulness_guard as g
    model = type("Silent", (), {"predict": lambda self, pairs, apply_softmax: [[0.9, 0.0, 0.1]] * len(pairs)})()     # confirms nothing, as for these answers
    monkeypatch.setattr(g, "_load_nli_model", lambda: model)
    monkeypatch.setattr(g, "_nli_available", True)
    return g.FaithfulnessGuard().verify(answer, code, question=question).final_answer


def test_a_right_status_answer_is_shown_and_a_wrong_one_is_not(monkeypatch):
    from rag.faithfulness_guard import ABSTENTION_ANSWER
    q = "What does the client get when a handler panics?"
    right = _guarded(monkeypatch, "The client receives an HTTP 500 Internal Server Error response.", GO, q)
    assert right.startswith("The client receives an HTTP 500") and "Not written" not in right
    assert _guarded(monkeypatch, "The client receives an HTTP 404 response.", GO, q) == ABSTENTION_ANSWER


@pytest.mark.parametrize("answer, noted", [
    ("The code does not show any integration with a payment provider.", True), ("Raises when the code does not contain any digits.", False),
    ("This is not in the code.", True), ("The route `/x` does not exist.", True), ("The handler is not registered anywhere.", True),
    ("ShelfStore.load raises UnknownParcel if the parcel does not exist.", False), ("The handler does not limit requests.", False), ("It returns None when the key is not in the cache.", False),
])
def test_a_claim_of_absence_says_what_it_rests_on(monkeypatch, answer, noted):
    from rag.faithfulness_guard import ABSENCE_NOTE
    assert (ABSENCE_NOTE in _guarded(monkeypatch, answer, GO, "Is the handler there?")) is noted
