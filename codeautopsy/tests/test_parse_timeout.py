"""The parse timeout works where the server parses: in a worker thread, on every platform."""

import threading

import parsing.base_parser as base
from parsing.languages.python_parser import PythonParser


def _in_thread(fn):
    out = []
    t = threading.Thread(target=lambda: out.append(fn()))
    t.start()
    t.join(30)
    return out[0]


def test_a_file_is_parsed_in_a_worker_thread():
    # with a SIGALRM timeout this failed for every file on Linux and macOS
    parsed = _in_thread(lambda: PythonParser().parse_file("a.py", "def f():\n    return 1\n"))
    assert parsed.parse_success and [f.name for f in parsed.functions] == ["f"]


def test_a_slow_file_is_abandoned_and_the_next_one_still_parses(monkeypatch):
    parser = PythonParser()
    monkeypatch.setattr(base, "MAX_FILE_PARSE_TIMEOUT_SECONDS", 0.02)
    slow = _in_thread(lambda: parser.parse_file("slow.py", "x = (1 + 2) * foo(bar, [3, 4])\n" * 100_000))
    assert not slow.parse_success and "Parse timeout" in slow.parse_errors[0]
    monkeypatch.setattr(base, "MAX_FILE_PARSE_TIMEOUT_SECONDS", 30)
    assert [f.name for f in parser.parse_file("b.py", "def g():\n    pass\n").functions] == ["g"]
