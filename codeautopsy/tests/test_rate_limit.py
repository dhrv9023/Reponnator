"""A used-up GitHub quota ends the job with a reason instead of sleeping for up to an hour."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from github import RateLimitExceededException

import utils.rate_limiter as rl
from ingestion.github_client import GitHubClient, RateLimitError


def _client(monkeypatch, remaining, seconds, limit=60):
    slept = []
    monkeypatch.setattr("time.sleep", slept.append)
    core = SimpleNamespace(limit=limit, remaining=remaining, reset=datetime.now(timezone.utc) + timedelta(seconds=seconds))
    client = GitHubClient.__new__(GitHubClient)
    client._rate_limiter = rl.RateLimiter(SimpleNamespace(get_rate_limit=lambda: SimpleNamespace(core=core)))
    return client, slept


def test_a_long_wait_is_refused_with_the_time_and_the_remedy(monkeypatch):
    client, slept = _client(monkeypatch, remaining=6, seconds=480)
    with pytest.raises(RateLimitError, match=r"about 9 minutes, or add a GITHUB_TOKEN"):
        client._wait_if_needed()
    assert not slept


def test_the_same_when_github_refuses_a_call(monkeypatch):
    client, slept = _client(monkeypatch, remaining=0, seconds=3000, limit=5000)

    def refused():
        raise RateLimitExceededException(403, {"message": "API rate limit exceeded"}, {})

    with pytest.raises(RateLimitError, match="Try again in about") as error:
        client._with_retry(refused, context="x")
    assert "GITHUB_TOKEN" not in str(error.value) and not slept


def test_a_short_wait_is_still_waited_for(monkeypatch):
    client, slept = _client(monkeypatch, remaining=6, seconds=20)
    client._wait_if_needed()
    assert 15 <= sum(slept) <= 25
