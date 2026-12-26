"""The provider named in LLM_PROVIDER answers, or nobody does; and a cloud provider only after the user agreed to it."""

import json

import httpx
import pytest

import config
from rag import cache_layer, llm_client, model_router
from rag.llm_client import CLOUD_ATTEMPTS, LLMClient, LLMError
from rag.model_router import ModelRouter
from rag.provider import configured, consent_needed
from tests.test_qa_citations import KEY, api  # noqa: F401

GEMINI_ID = "gemini/gemini-3.5-flash-lite"
SECRET = "planted-test-value"


@pytest.fixture
def env(monkeypatch):
    for name in ("LLM_PROVIDER", "OLLAMA_MODEL", "GEMINI_MODEL", "GEMINI_API_KEY", "GROQ_API_KEY", "GROQ_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(llm_client.LLMClient, "_pause", staticmethod(lambda s: None))
    return monkeypatch


@pytest.fixture
def web(env):
    """Every request that would leave the computer, answered from a list."""
    class Web:
        sent, replies = [], []
    Web.sent, Web.replies = [], []

    def post_(url, headers, json, timeout):
        Web.sent.append((url, headers, json))
        reply = Web.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    env.setattr(httpx, "post", post_)
    return Web


def said(text="It signs.", finish="STOP", **used):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "secret thoughts", "thought": True}, {"text": text}]}, "finishReason": finish}],
                                     "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4, "totalTokenCount": 14, **used}})


def gemini(env):
    env.setenv("LLM_PROVIDER", "gemini")
    env.setenv("GEMINI_API_KEY", SECRET)
    return LLMClient()


# --- which provider

def test_without_any_setting_the_model_is_local(env):
    p = configured()
    assert (p.name, p.model, p.is_cloud) == ("ollama", "phi4-mini", False)
    env.setenv("LLM_PROVIDER", "")
    env.setenv("GEMINI_API_KEY", SECRET)              # a key alone selects nothing
    assert configured().name == "ollama" and consent_needed(None) is None


class Client:
    model = "m"

    def __init__(self, provider, fail=False):
        self.provider, self.fail, self.calls = provider, fail, 0

    def generate(self, system, user, max_tokens, temperature):
        self.calls += 1
        if self.fail:
            raise LLMError("down")
        return "answer"


@pytest.mark.parametrize("provider", ["ollama", "gemini", "groq"])
@pytest.mark.parametrize("task", ["final_answer", "query_expansion", "default"])
def test_every_task_goes_to_the_configured_provider_and_a_failure_goes_nowhere_else(web, env, provider, task):
    env.setenv("GROQ_API_KEY", SECRET)
    env.setenv("GEMINI_API_KEY", SECRET)
    ok, down = Client(provider), Client(provider, fail=True)
    assert ModelRouter(ok).generate(task, "system", "code") == "answer" and ok.calls == 1
    with pytest.raises(LLMError):
        ModelRouter(down).generate(task, "system", "code")
    assert down.calls == 1 and web.sent == []


def test_a_local_server_that_is_down_is_an_error_and_not_a_cloud_call(web, env):
    env.setenv("GEMINI_API_KEY", SECRET)
    env.setattr(llm_client, "OLLAMA_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(LLMError, match="Ollama is not running") as e:
        LLMClient()
    assert web.sent == [] and SECRET not in str(e.value)


def test_a_cloud_provider_without_a_key_is_a_configuration_error(web, env):
    env.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(LLMError, match="GEMINI_API_KEY is not set") as e:
        LLMClient()
    assert e.value.reason == "key_missing" and web.sent == []


def test_the_cost_limit_stops_cloud_calls_only(env):
    env.setattr(model_router, "BUDGET_USD", 0.01)
    for provider, refused in (("gemini", True), ("ollama", False)):
        r = ModelRouter(Client(provider))
        r.tracker.total_cost_usd = 0.02
        if refused:
            with pytest.raises(LLMError, match="cost limit"):
                r.generate("final_answer", "s", "u")
        else:
            assert r.generate("final_answer", "s", "u") == "answer"


# --- the Gemini request

def test_gemini_gets_both_prompts_apart_and_the_key_only_as_a_header(web, env):
    web.replies = [said(thoughtsTokenCount=3)]
    c = gemini(env)
    assert c.generate("the rules", "the question", 600, 0.0) == "It signs."
    (url, headers, body), = web.sent
    assert url.endswith("/models/gemini-3.5-flash-lite:generateContent") and SECRET not in url + json.dumps(body) and headers == {"x-goog-api-key": SECRET}
    assert body["systemInstruction"]["parts"][0]["text"] == "the rules" and body["contents"][0]["parts"][0]["text"] == "the question"
    assert body["generationConfig"] == {"temperature": 0.0, "maxOutputTokens": 600 + config.GEMINI_THINKING_HEADROOM_TOKENS, "stopSequences": ["</answer>"]}
    assert "tools" not in body                       # no web search, no grounding
    assert c.last_usage == {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 14} and c.last_call["attempts"] == 1


@pytest.mark.parametrize("reply, reason, requests", [
    (httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT", "message": "API key not valid. " + SECRET}}), "key_refused", 1),
    (httpx.Response(403, text=SECRET), "key_refused", 1),
    (httpx.Response(404, text="model"), "model_missing", 1),
    (httpx.Response(400, text="bad"), "model_unavailable", 1),
    (httpx.Response(429, text='{"quotaId": "GenerateRequestsPerDayPerProject"}'), "quota", 1),
    (httpx.Response(429, text='{"retryDelay": "7s"}'), "quota", CLOUD_ATTEMPTS),
    (httpx.Response(503, text="overloaded"), "busy", CLOUD_ATTEMPTS),
    (httpx.ReadTimeout("slow"), "timeout", CLOUD_ATTEMPTS),
    (httpx.ConnectError("no route"), "model_unavailable", CLOUD_ATTEMPTS),
    (httpx.Response(200, text="<html>"), "bad_answer", 1),
    (httpx.Response(200, json={}), "bad_answer", 1),
    (httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]}), "bad_answer", 1),
])
def test_a_failure_is_named_repeated_only_if_it_can_pass_and_never_shows_the_key(web, env, caplog, reply, reason, requests):
    web.replies = [reply] * CLOUD_ATTEMPTS
    with caplog.at_level("DEBUG"), pytest.raises(LLMError) as e:
        gemini(env).generate("s", "u", 10, 0.0)
    assert e.value.reason == reason and len(web.sent) == requests
    assert SECRET not in str(e.value) + caplog.text


def test_an_answer_after_a_repeat_says_how_many_requests_it_took(web, env):
    web.replies = [httpx.Response(503), said("half", "MAX_TOKENS")]
    c = gemini(env)
    assert "cut off" in c.generate("s", "u", 10, 0.0)
    assert c.last_call["attempts"] == 2 and c.last_call["failed"] == [503]


# --- consent, through the API

def test_nothing_is_asked_of_a_cloud_model_before_the_user_agrees(web, env, api):  # noqa: F811
    client, llm = api
    env.setenv("LLM_PROVIDER", "gemini")
    env.setenv("GEMINI_API_KEY", SECRET)
    before = len(llm.calls)
    question = {"repo_key": KEY, "question": "What does the Signer class do?"}
    for given in ({}, {"cloud_consent": "gemini/another-model"}):
        r = client.post("/api/qa", json={**question, **given})
        assert r.status_code == 428 and r.json()["cloud_model"] == GEMINI_ID and SECRET not in r.text
        assert all(w in r.json()["message"] for w in ("Google", "source code", "free tier", "confidential", "LLM_PROVIDER=ollama"))
    assert len(llm.calls) == before
    assert client.post("/api/qa", json={**question, "cloud_consent": GEMINI_ID}).status_code == 200


def test_a_report_needs_the_same_consent(env, tmp_path):
    from fastapi.testclient import TestClient
    from api.main import app
    from api.routers import story
    env.setenv("LLM_PROVIDER", "gemini")
    env.setenv("GEMINI_API_KEY", SECRET)
    (tmp_path / story.BLUEPRINT_PATH).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / story.BLUEPRINT_PATH).write_text("{}")
    env.setattr(story, "_folder", lambda key: tmp_path)
    env.setattr(story, "run_story_job", lambda *a: pytest.fail("the report was started"))
    assert TestClient(app).post("/api/story", json={"repo_key": KEY}).status_code == 428


def test_the_command_line_asks_too(env, monkeypatch, capsys):
    import main
    env.setenv("LLM_PROVIDER", "gemini")
    env.setenv("GEMINI_API_KEY", SECRET)
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    with pytest.raises(SystemExit):
        main._agree_to_cloud()
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    main._agree_to_cloud()
    out = capsys.readouterr()
    assert "Google" in out.out and SECRET not in out.out + out.err


def test_a_cached_text_belongs_to_the_model_that_wrote_it(tmp_path):
    c = cache_layer.CacheLayer("o__r", str(tmp_path))
    c.set_llm("s", "u", "local text", "ollama/phi4-mini")
    assert c.get_llm("s", "u", "ollama/phi4-mini") == "local text" and c.get_llm("s", "u", GEMINI_ID) is None


def test_no_library_reports_to_another_computer(monkeypatch, tmp_path):
    # observed: ChromaDB sent usage statistics to PostHog, and NLTK asked GitHub at every start
    import nltk
    from chunking.vector_store import _get_or_create_chroma_client
    from rag.query_processor import QueryProcessor
    assert _get_or_create_chroma_client(str(tmp_path / "db")).get_settings().anonymized_telemetry is False
    monkeypatch.setattr(nltk.data, "find", lambda place: place)
    monkeypatch.setattr(nltk, "download", lambda *a, **k: pytest.fail("NLTK data that is here was downloaded again"))
    QueryProcessor(None)


def test_every_command_reads_the_settings_file(env, monkeypatch):
    import sys
    import dotenv
    import main
    read = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda path, *a, **k: read.append(path.name))
    monkeypatch.setattr(main, "_cmd_list", lambda: read.append("list"))
    monkeypatch.setattr(sys, "argv", ["main.py", "list"])
    main.main()
    assert read == [".env", "list"]
