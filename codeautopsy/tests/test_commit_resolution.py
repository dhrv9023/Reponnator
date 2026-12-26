"""A throttled commit lookup must still pin the snapshot when the branch endpoint answers."""

from types import SimpleNamespace

import pytest
from github import GithubException

from ingestion.github_client import GitHubClient


class Repo:
    full_name = "acme/shop"

    def __init__(self, status):
        self.status = status

    def get_commit(self, ref):
        raise GithubException(self.status, {"message": "no"}, None)

    def get_branch(self, ref):
        return SimpleNamespace(commit=SimpleNamespace(sha="c" * 40, commit=SimpleNamespace(tree=SimpleNamespace(sha="d" * 40))))


def client(monkeypatch):
    monkeypatch.setattr(GitHubClient, "__init__", lambda self: None)
    monkeypatch.setattr(GitHubClient, "_with_retry", lambda self, fn, context="": fn())
    monkeypatch.setattr(GitHubClient, "_wait_if_needed", lambda self: None)
    return GitHubClient()


def test_a_throttled_lookup_falls_back_to_the_branch(monkeypatch):
    assert client(monkeypatch).resolve_commit(Repo(429), "main") == ("c" * 40, "d" * 40)


def test_other_failures_are_not_replaced(monkeypatch):
    with pytest.raises(GithubException):
        client(monkeypatch).resolve_commit(Repo(500), "main")
