"""
Stopping a question: the client goes away, and the work ends (rag/cancellation.py).

The model server here is a small local one that notices when its connection closes, as Ollama does.  What Ollama itself then does was
checked separately with the real one; see project-records/evaluation/QA_RELIABILITY_EVALUATION.md.
"""

import asyncio
import json
import select
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ollama
import pytest

from api.models import QARequest
from api.routers import qa
from rag import cancellation, llm_client
from rag.cancellation import Cancelled, CancelToken
from rag.llm_client import LLMClient, LLMError
from tests.test_qa_citations import KEY, api  # noqa: F401  (fixture)


@contextmanager
def model_server(seconds):
    """Answers a chat after ``seconds``; records each request as "answered" or "dropped"."""
    seen, started = [], threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            started.set()
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if select.select([self.connection], [], [], 0.02)[0]:       # readable without a new request: the client closed it
                    seen.append("dropped")
                    self.close_connection = True
                    return
            body = json.dumps({"message": {"role": "assistant", "content": "The Signer signs."}, "done_reason": "stop"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            seen.append("answered")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen, started
    finally:
        server.shutdown()
        server.server_close()


def make_client(monkeypatch, url, timeout=20):
    monkeypatch.setattr(llm_client, "OLLAMA_BASE_URL", url)
    c = LLMClient.__new__(LLMClient)
    c.provider, c.model, c.num_ctx, c.client, c.last_usage = "ollama", "m", 8192, ollama.Client(host=url, timeout=float(timeout)), None
    return c


def in_thread(token, work):
    """(result or exception, seconds) of ``work`` run under ``token``, as the endpoint runs it."""
    async def main():
        before = cancellation.current.set(token)
        try:
            return await asyncio.to_thread(work)
        finally:
            cancellation.current.reset(before)
    start = time.monotonic()
    try:
        out = asyncio.run(main())
    except BaseException as exc:                      # Cancelled is not an Exception
        out = exc
    return out, time.monotonic() - start


def wait_for(condition, seconds=3):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_stopping_while_the_model_writes_closes_its_connection(monkeypatch):
    with model_server(15) as (url, seen, started):
        token, client = CancelToken(), make_client(monkeypatch, url)
        threading.Thread(target=lambda: (started.wait(10), token.cancel()), daemon=True).start()
        out, seconds = in_thread(token, lambda: client.generate("s", "u", 5, 0.0))
        assert isinstance(out, Cancelled) and seconds < 10
        assert wait_for(lambda: seen == ["dropped"])                        # and it is not sent a second time


def test_a_question_that_is_not_stopped_is_answered(monkeypatch):
    with model_server(0.05) as (url, seen, _):
        client = make_client(monkeypatch, url)
        assert in_thread(CancelToken(), lambda: client.generate("s", "u", 5, 0.0))[0] == "The Signer signs."
        assert client.generate("s", "u", 5, 0.0) == "The Signer signs."     # without a token, as scripts call it
        assert wait_for(lambda: seen == ["answered", "answered"])


def test_stopping_before_the_model_is_asked_sends_nothing(monkeypatch):
    with model_server(0) as (url, seen, started):
        token, client = CancelToken(), make_client(monkeypatch, url)
        token.cancel()
        assert isinstance(in_thread(token, lambda: client.generate("s", "u", 5, 0.0))[0], Cancelled)
        assert not started.is_set() and seen == []


def test_a_slow_model_is_a_timeout_and_not_a_stop(monkeypatch):
    with model_server(15) as (url, _, _started):
        out, _ = in_thread(CancelToken(), lambda: make_client(monkeypatch, url, timeout=0.3).generate("s", "u", 5, 0.0))
        assert isinstance(out, LLMError) and "did not answer within" in str(out)


def test_a_stop_is_no_failure_to_retry_or_to_fall_back_from():
    assert not issubclass(Cancelled, Exception)


def test_a_late_registration_is_called_at_once_and_a_finished_one_never():
    token, calls = CancelToken(), []
    with token.on_cancel(lambda: calls.append("early")):
        pass
    token.cancel()
    with token.on_cancel(lambda: calls.append("late")):
        pass
    assert calls == ["late"]


# --- the endpoint: a disconnect while the pipeline works

class Client:
    """The receiving side of a request whose client leaves when ``leave`` is set."""
    def __init__(self):
        self.leave = asyncio.Event()

    async def receive(self):
        await self.leave.wait()
        return {"type": "http.disconnect"}


def ask_and_leave(question, session_id, when):
    async def main():
        client = Client()
        task = asyncio.create_task(qa.ask_question(QARequest(repo_key=KEY, question=question, session_id=session_id), client))
        while not when.is_set():
            await asyncio.sleep(0.01)
        client.leave.set()
        return await asyncio.wait_for(task, 10)
    return asyncio.run(main())


def test_a_disconnect_ends_the_pipeline_and_leaves_no_turn(api, monkeypatch):  # noqa: F811
    client, llm = api
    session = client.post("/api/qa", json={"repo_key": KEY, "question": "What does the Signer class do?"}).json()["session_id"]
    writing, ended = threading.Event(), []

    def slow(*args, **kwargs):
        writing.set()
        while not cancellation.current.get().cancelled:
            time.sleep(0.01)
        ended.append(True)
        cancellation.check()
    with monkeypatch.context() as m:
        m.setattr(llm, "generate", slow)
        m.setattr(llm, "generate_short", lambda *a, **k: "")
        response = ask_and_leave("What does Signer.unsign return on success?", session, writing)
    assert response.status_code == 499 and ended == [True]
    turns = lambda: [t.question for t in qa._get_pipeline(KEY, stamp()).conversation_manager.get_session(session).turns]      # noqa: E731
    assert turns() == ["What does the Signer class do?"]
    r = client.post("/api/qa", json={"repo_key": KEY, "question": "What does Serializer.loads do?", "session_id": session})
    assert r.json()["mode"] == "answer" and turns()[1:] == ["What does Serializer.loads do?"]


def test_a_disconnect_during_retrieval_means_the_model_is_never_asked(api, monkeypatch):  # noqa: F811
    client, llm = api
    pipeline = qa._get_pipeline(KEY, stamp())
    real, searching = pipeline.retriever.retrieve, threading.Event()

    def retrieve(*args, **kwargs):
        searching.set()
        while not cancellation.current.get().cancelled:
            time.sleep(0.01)
        return real(*args, **kwargs)
    monkeypatch.setattr(pipeline.retriever, "retrieve", retrieve)
    monkeypatch.setattr(llm, "generate_short", lambda *a, **k: "")
    calls = len(llm.calls)
    assert ask_and_leave("Where is Signer.sign defined, exactly?", None, searching).status_code == 499
    assert len(llm.calls) == calls


def stamp():
    import config
    return (config.DATA_DIR / KEY / "chunks" / "chunk_manifest.json").stat().st_mtime_ns


@pytest.fixture(autouse=True)
def _no_token_leaks():
    yield
    assert cancellation.current.get() is None
