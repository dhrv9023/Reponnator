"""The Ollama path: what is asked of the server, and how its failures and cut-off answers are reported."""

import httpx
import ollama
import pytest

from rag.faithfulness_guard import FaithfulnessGuard
from rag.llm_client import LLMClient, LLMError


class Server:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.options = reply, error, []
        self._client = httpx.Client(timeout=7)

    def chat(self, model, messages, options):
        self.options.append(options)
        if self.error:
            raise self.error
        return self.reply


def client(server):
    c = LLMClient.__new__(LLMClient)
    c.provider, c.model, c.num_ctx, c.client, c.last_usage = "ollama", "m", 8192, server, None
    return c


def test_the_context_window_is_requested_and_tokens_are_reported():
    server = Server({"message": {"content": " hi "}, "prompt_eval_count": 12, "eval_count": 3, "done_reason": "stop"})
    c = client(server)
    assert c.generate("s", "u", 50, 0.0) == "hi"
    assert server.options[0]["num_ctx"] == 8192 and c.last_usage["total_tokens"] == 15


def test_writing_stops_where_the_answer_ends():
    # observed: 43 of 50 seconds went into a list of sources after the answer, which is never read
    server = Server({"message": {"content": "<answer>The view follows a user."}, "done_reason": "stop"})
    text = client(server).generate("s", "u", 50, 0.0)
    assert server.options[0]["stop"] == ["</answer>"] and FaithfulnessGuard._strip_xml(text) == "The view follows a user."


def test_a_cut_off_answer_says_so():
    c = client(Server({"message": {"content": "half an ans"}, "done_reason": "length"}))
    assert "cut off" in c.generate("s", "u", 5, 0.0)


@pytest.mark.parametrize("error", [ollama.ResponseError("model not found", 404), httpx.ReadTimeout("slow")])
def test_a_missing_model_or_a_timeout_is_not_retried(error):
    server = Server(error=error)
    with pytest.raises(LLMError):
        client(server).generate("s", "u", 5, 0.0)
    assert len(server.options) == 1


def test_an_empty_answer_is_an_error(monkeypatch):
    monkeypatch.setattr("rag.llm_client.time.sleep", lambda s: None)
    with pytest.raises(LLMError, match="empty"):
        client(Server({"message": {"content": "  "}})).generate("s", "u", 5, 0.0)
