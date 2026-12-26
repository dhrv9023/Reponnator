"""
tests/test_phase3_blueprint.py — Phase 3: pinned snapshots and RepoBlueprint.

(``test_phase3.py`` is an older file about chunking and embeddings; it has nothing to do with this phase.)
Everything runs on synthetic repositories below ``tmp_path``.  No network: GitHub is a fake with real commit semantics.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import blueprint                                                                    # noqa: E402
from blueprint import BlueprintError, BlueprintSourceError, BlueprintVersionError, RepoBlueprint, build, build_and_save, load_blueprint, validate  # noqa: E402
from blueprint.components import find_boundaries, normalize_context, owner_of        # noqa: E402
from blueprint.registry import EvidenceRegistry, rule_table                          # noqa: E402
from ingestion import file_fetcher, storage                                          # noqa: E402
from ingestion.github_client import GitHubClient, GitHubClientError, RefNotFoundError  # noqa: E402
from ingestion.snapshot import Snapshot, git_blob_sha, snapshot_of_manifest          # noqa: E402
from parsing import parse_orchestrator                                               # noqa: E402
from parsing.parse_orchestrator import parse_repository                              # noqa: E402
from tests.blueprint_fixtures import COMMIT, GOLDEN, MONOREPO, SECRETS, SIMPLE, make_repo, normalize  # noqa: E402

BP = "parsed/repo_blueprint.json"


def analyse(root: Path, files: dict[str, str], **kw) -> tuple[Path, dict]:
    repo = make_repo(root, files, **kw)
    m = parse_repository(repo, force_reparse=True)
    assert m.blueprint_summary["status"] != "failed", m.blueprint_summary
    return repo, json.loads((repo / BP).read_text(encoding="utf-8"))


def rels(bp: dict, type_: str) -> set[tuple]:
    return {(r["source"]["id"], (r["target"] or {}).get("id")) for r in bp["relationships"] if r["type"] == type_}


# ===========================================================================
# 3A — snapshots
# ===========================================================================

class FakeGitHub:
    """A server with commits and a branch that can move between any two requests."""

    def __init__(self, commits: dict[str, dict[str, bytes]], branch: str, move_to: str | None = None):
        self.commits, self.refs, self.move_to = commits, {"main": branch}, move_to
        self.full_name, self.name, self.default_branch = "acme/shop", "shop", "main"
        self.requested: list[str] = []
        self.resolve_error: Exception | None = None

    def _files(self, ref: str) -> dict[str, bytes]:
        self.requested.append(ref)
        for sha, files in self.commits.items():
            if ref in (sha, "tree-" + sha):
                return files
        return self.commits[self.refs[ref]]

    def get_commit(self, ref):
        from github import GithubException
        if self.resolve_error:
            raise self.resolve_error
        sha = ref if ref in self.commits else self.refs.get(ref)
        if sha is None:
            raise GithubException(422, {"message": f"No commit found for SHA: {ref}"}, {})
        if self.move_to:
            self.refs["main"] = self.move_to                    # somebody pushes right after we looked
        return SimpleNamespace(sha=sha, commit=SimpleNamespace(tree=SimpleNamespace(sha="tree-" + sha)))

    def get_git_tree(self, ref, recursive=False):
        files = self._files(ref)
        return SimpleNamespace(truncated=False, tree=[SimpleNamespace(path=p, type="blob", size=len(b), sha=git_blob_sha(b), url="") for p, b in files.items()])

    def get_contents(self, path, ref):
        from github import UnknownObjectException
        data = self._files(ref).get(path)
        if data is None:
            raise UnknownObjectException(404, {}, {})
        return SimpleNamespace(encoding="none", content=None, decoded_content=data, size=len(data))


@pytest.fixture
def client(monkeypatch):
    c = GitHubClient.__new__(GitHubClient)
    c._token, c._rate_limiter = None, None
    monkeypatch.setattr("ingestion.github_client.RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(c, "get_repo_metadata", lambda repo: {"default_branch": "main"}, raising=False)
    return c


def connect(client, monkeypatch, server):
    monkeypatch.setattr(client, "get_repo", lambda o, n: server, raising=False)
    monkeypatch.setattr(client, "_fetch_raw", lambda name, path, ref: server._files(ref).get(path), raising=False)


OLD, NEW = "a" * 40, "b" * 40
TWO_COMMITS = {OLD: {"app.py": b"VERSION = 1\n", "lib.py": b"def f():\n    return 1\n"}, NEW: {"app.py": b"VERSION = 2\n", "lib.py": b"def f():\n    return 2\n"}}


class TestSnapshot:
    def test_branch_moving_during_ingestion_does_not_mix_versions(self, client, monkeypatch):
        server = FakeGitHub(TWO_COMMITS, OLD, move_to=NEW)
        connect(client, monkeypatch, server)
        r = file_fetcher.fetch_repository(client, "acme", "shop")
        assert {f.path: f.content for f in r.files} == {p: b.decode() for p, b in TWO_COMMITS[OLD].items()}
        assert (r.snapshot.status, r.snapshot.commit_sha, r.snapshot.tree_sha) == ("pinned", OLD, "tree-" + OLD)
        assert set(server.requested) == {OLD, "tree-" + OLD}              # the branch name is never used for content

    def test_unresolvable_commit_is_reported_not_invented(self, client, monkeypatch):
        from github import GithubException
        server = FakeGitHub(TWO_COMMITS, OLD)
        server.resolve_error = GithubException(500, {}, {})
        connect(client, monkeypatch, server)
        r = file_fetcher.fetch_repository(client, "acme", "shop")
        assert len(r.files) == 2
        assert (r.snapshot.status, r.snapshot.commit_sha) == ("unpinned", None)
        assert r.snapshot.reason and any("not pinned" in w for w in r.warnings)

    def test_missing_branch_fails(self, client, monkeypatch):
        connect(client, monkeypatch, FakeGitHub(TWO_COMMITS, OLD))
        with pytest.raises(RefNotFoundError):
            file_fetcher.fetch_repository(client, "acme", "shop", branch="nope")

    def test_wrong_bytes_are_rejected(self, client, monkeypatch):
        """Raw download and API both return something other than the listed blob: the file is skipped, not stored."""
        server = FakeGitHub(TWO_COMMITS, OLD)
        connect(client, monkeypatch, server)
        monkeypatch.setattr(client, "_fetch_raw", lambda *a: b"<html>proxy error</html>", raising=False)
        monkeypatch.setattr(server, "get_contents", lambda path, ref: SimpleNamespace(encoding="none", content=None, decoded_content=b"tampered", size=8))
        r = file_fetcher.fetch_repository(client, "acme", "shop")
        assert r.files == [] and len(r.errors) == 2 and "does not match blob" in r.errors[0]

    def test_wrong_raw_bytes_fall_back_to_the_api(self, client, monkeypatch):
        connect(client, monkeypatch, FakeGitHub(TWO_COMMITS, OLD))
        monkeypatch.setattr(client, "_fetch_raw", lambda *a: b"stale cdn copy", raising=False)
        r = file_fetcher.fetch_repository(client, "acme", "shop")
        assert [f.content for f in r.files] == ["VERSION = 1\n", "def f():\n    return 1\n"] and r.snapshot.files_verified == 2

    def test_hash_is_computed_before_line_endings_are_normalised(self, client, monkeypatch):
        connect(client, monkeypatch, FakeGitHub({OLD: {"win.py": b"\xef\xbb\xbfx = 1\r\n"}}, OLD))
        assert [f.content for f in file_fetcher.fetch_repository(client, "acme", "shop").files] == ["x = 1\n"]

    def test_size_limit_keeps_the_same_files_whatever_finishes_first(self, client, monkeypatch):
        import time
        files = {f"f{i}.py": b"x = 1  #" + b"y" * 92 + b"\n" for i in range(6)}
        server = FakeGitHub({OLD: files}, OLD)
        connect(client, monkeypatch, server)
        monkeypatch.setattr(file_fetcher, "MAX_TOTAL_SIZE_BYTES", 350)
        kept = []
        for slow in ("f0.py", "f5.py"):
            monkeypatch.setattr(client, "_fetch_raw", lambda n, p, r, slow=slow: (time.sleep(0.05 if p == slow else 0), files[p])[1], raising=False)
            kept.append([f.path for f in file_fetcher.fetch_repository(client, "acme", "shop").files])
        assert kept == [["f0.py", "f1.py", "f2.py"]] * 2

    def test_files_beyond_the_size_limit_are_not_downloaded(self, client, monkeypatch):
        """The limit was applied after every file was in memory, so a huge repository was downloaded in full first."""
        files = {f"f{i}.py": b"x = 1  #" + b"y" * 92 + b"\n" for i in range(6)}
        connect(client, monkeypatch, FakeGitHub({OLD: files}, OLD))
        monkeypatch.setattr(file_fetcher, "MAX_TOTAL_SIZE_BYTES", 350)
        downloaded = []
        monkeypatch.setattr(client, "_fetch_raw", lambda n, p, r: (downloaded.append(p), files[p])[1], raising=False)
        r = file_fetcher.fetch_repository(client, "acme", "shop")
        assert sorted(downloaded) == [f.path for f in r.files] == ["f0.py", "f1.py", "f2.py"]
        assert [s.path for s in r.skipped_files if s.reason == "total size limit reached"] == ["f3.py", "f4.py", "f5.py"]
        assert any("3 of 6 files were not downloaded" in w for w in r.warnings)

    def test_manifest_round_trip(self, client, monkeypatch, tmp_path):
        connect(client, monkeypatch, FakeGitHub(TWO_COMMITS, OLD))
        repo = storage.save_fetch_result(file_fetcher.fetch_repository(client, "acme", "shop"), tmp_path)
        assert snapshot_of_manifest(storage.load_manifest(repo)).commit_sha == OLD
        assert storage.list_fetched_repos(tmp_path)[0]["commit_sha"] == OLD
        parse_repository(repo, force_reparse=True)
        evidence = json.loads((repo / "parsed/repository_evidence.json").read_text(encoding="utf-8"))
        bp = load_blueprint(repo)
        assert evidence["repository"]["commit_sha"] == bp.snapshot.commit_sha == OLD and bp.reproducible

    def test_legacy_manifest_is_never_given_a_commit(self):
        s = snapshot_of_manifest({"repo": {"owner": "a", "name": "b", "branch": "c" * 40}, "fetch_timestamp": "2025-01-01T00:00:00Z"})
        assert (s.status, s.commit_sha) == ("legacy_unpinned", None) and "re-ingest" in s.reason

    @pytest.mark.parametrize("kw", [{"status": "pinned"}, {"status": "pinned", "commit_sha": "main"}, {"status": "unpinned", "commit_sha": "a" * 40}])
    def test_contradictory_snapshots_do_not_validate(self, kw):
        with pytest.raises(ValueError):
            Snapshot(url="u", owner="o", name="n", **kw)

    def test_blob_sha_matches_git(self):
        assert git_blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"      # `echo hello | git hash-object --stdin`


# ===========================================================================
# Golden blueprints
# ===========================================================================

class TestGolden:
    @pytest.mark.parametrize("name", GOLDEN)
    def test_matches_hand_written_expectation(self, name, tmp_path):
        files, expected = GOLDEN[name]
        _, bp = analyse(tmp_path, files)
        got = normalize(bp)
        for key, want in expected.items():
            assert got[key] == want, key

    def test_ids_are_the_documented_ones(self, tmp_path):
        repo, bp = analyse(tmp_path, SIMPLE)
        evidence = json.loads((repo / "parsed/repository_evidence.json").read_text(encoding="utf-8"))
        symbols = {s["symbol_id"] for s in json.loads((repo / "parsed/call_graph.json").read_text(encoding="utf-8"))["symbols"]}
        assert {s["id"] for s in bp["symbols"]} == symbols
        assert {i for i in bp["evidence"] if i.startswith("ev_")} == {f["id"] for fs in evidence["findings"].values() for f in fs}
        assert all(bp["evidence"][i]["artifact"] != "parsed/repository_evidence.json" for i in bp["evidence"] if i.startswith("be_"))

    @pytest.mark.parametrize("name", GOLDEN)
    def test_evidence_points_at_the_right_text(self, name, tmp_path):
        """Independent of the builder: open the cited line and look for what the relationship claims."""
        repo, bp = analyse(tmp_path, GOLDEN[name][0])
        checked = 0
        for r in bp["relationships"]:
            if r["type"] not in ("imports", "calls", "inherits"):
                continue
            for i in r["evidence_ids"]:
                e = bp["evidence"][i]
                line = (repo / "files" / e["file"]).read_text(encoding="utf-8").split("\n")[e["start_line"] - 1]
                target = (r["target"] or r["candidates"][0])["id"]
                if r["type"] == "imports":
                    assert "import" in line, (line, r)
                elif e["file"].endswith(".py"):                  # other parsers only know the start line of the function
                    assert target.split("::")[1].split(".")[-1].replace("__init__", "") in line, (line, r)
                checked += 1
        assert checked or name == "async"

    def test_imports_and_bases_agree_with_the_python_ast(self, tmp_path):
        """A second implementation (standard library only) finds the same local imports and base classes."""
        repo, bp = analyse(tmp_path, GOLDEN["library"][0])
        want = set()
        for p in sorted((repo / "files").rglob("*.py")):
            rel = p.relative_to(repo / "files").as_posix()
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                if isinstance(n, ast.ImportFrom):
                    mod = ("mathx." if n.level else "") + (n.module or "")
                    for c in (f"src/{mod.replace('.', '/')}.py", f"src/{mod.replace('.', '/')}/__init__.py"):
                        if (repo / "files" / c).exists():
                            want.add((rel, c))
        assert rels(bp, "imports") == want


# ===========================================================================
# Provenance and validation
# ===========================================================================

class TestValidator:
    @pytest.fixture(scope="class")
    def good(self, tmp_path_factory):
        repo, _ = analyse(tmp_path_factory.mktemp("v"), GOLDEN["async"][0])
        return repo, build(repo)

    @pytest.mark.parametrize("name", GOLDEN)
    def test_golden_blueprints_are_valid(self, name, tmp_path):
        repo, bp = analyse(tmp_path, GOLDEN[name][0])
        assert validate(RepoBlueprint.model_validate(bp), repo) == []
        for r in bp["relationships"]:
            assert r["evidence_ids"] and set(r["evidence_ids"]) <= set(bp["evidence"])

    def _break(self, good, change) -> list[str]:
        repo, bp = good
        bp = copy.deepcopy(bp)
        change(bp)
        return validate(bp, repo)

    @pytest.mark.parametrize("change,message", [
        (lambda b: b.relationships[0].evidence_ids.append("ev_0000000000000000"), "unknown evidence"),
        (lambda b: b.evidence.pop(next(i for i in b.evidence if i.startswith("ev_"))), "unknown evidence"),
        (lambda b: b.evidence.update({"ev_0000000000000000": next(e for i, e in b.evidence.items() if i.startswith("ev_")).model_copy(update={"id": "ev_0000000000000000"})}), "no such finding"),
        (lambda b: setattr(next(e for e in b.evidence.values() if e.end_line), "end_line", 99999), "beyond the end"),
        (lambda b: setattr(next(iter(b.evidence.values())), "file", "ghost.py"), "not part of the snapshot"),
        (lambda b: setattr(b.symbols[0], "id", "web/api.py::ghost"), "not a Phase 1B symbol"),
        (lambda b: setattr(b.symbols[0], "end_line", 99999), "impossible line range"),
        (lambda b: setattr(next(r for r in b.relationships if r.type == "calls").target, "id", "web/api.py::ghost"), "unknown symbol"),
        (lambda b: setattr(next(r for r in b.relationships if r.type == "writes_to").target, "kind", "symbol"), "cannot be at this end"),
        (lambda b: setattr(next(r for r in b.relationships if r.type == "writes_to"), "rule", "because"), "unknown rule"),
        (lambda b: b.components[1].__setattr__("parent_id", b.components[1].id), "cyclic"),
        (lambda b: setattr(b.components[1], "parent_id", "cmp:ghost"), "unknown parent"),
        (lambda b: b.components.append(b.components[1]), "duplicate id"),
        (lambda b: b.components[0].file_paths.append("../../etc/passwd"), "not part of the snapshot"),
        (lambda b: setattr(b.data_stores[0].usage, "operation", []), "without evidence"),
        (lambda b: setattr(next(c for c in b.channels if c.name is None), "link", "inferred"), "cannot link"),
        (lambda b: setattr(b.entry_points[0], "handler_symbol", None), "disagree"),
        (lambda b: setattr(b.snapshot, "commit_sha", "f" * 40), "snapshot differs"),
        (lambda b: b.relationships.pop(), "counts by"),
        (lambda b: next(s for s in b.symbols if s.library_calls or s.unresolved_calls).__dict__.update(library_calls=0, unresolved_calls=[]), "unresolved calls are missing"),
        (lambda b: b.inventory.files.pop(), "file inventory differs"),
        (lambda b: setattr(b.completeness, "reasons", ["x"]), "complete despite"),
    ])
    def test_every_kind_of_damage_is_found(self, good, change, message):
        issues = self._break(good, change)
        assert any(message in i for i in issues), issues

    def test_untouched_copy_is_valid(self, good):
        assert self._break(good, lambda b: None) == []

    @pytest.mark.parametrize("path,value", [
        (("relationships", 0, "evidence_ids"), []), (("relationships", 0, "confidence"), 1.5), (("relationships", 0, "resolution"), "certain"), (("relationships", 0, "type"), "talks_to"),
        (("relationships", 0, "target"), None), (("relationships", 0, "resolution"), "ambiguous"), (("components", 0, "type"), "microservice"), (("surprise",), 1), (("schema_version",), 1),
    ])
    def test_schema_rejects(self, good, path, value):
        data = good[1].model_dump(mode="json")
        node = data
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        with pytest.raises(ValueError):
            RepoBlueprint.model_validate(data)

    def test_ids_cannot_pretend_to_be_phase_2_findings(self, good):
        data = good[1].model_dump(mode="json")
        key, ref = next((k, v) for k, v in data["evidence"].items() if k.startswith("be_"))
        data["evidence"][key] = {**ref, "artifact": "parsed/repository_evidence.json"}
        with pytest.raises(ValueError, match="belong to"):
            RepoBlueprint.model_validate(data)

    def test_describe_evidence_joins_version_and_commit(self, good):
        bp = good[1]
        ev = next(i for i in bp.evidence if i.startswith("ev_"))
        be = next(i for i in bp.evidence if i.startswith("be_"))
        assert bp.describe_evidence(ev)["commit_sha"] == COMMIT and bp.describe_evidence(ev)["schema_version"] == 1
        assert bp.describe_evidence(be)["producer"] != bp.describe_evidence(ev)["producer"]

    def test_every_cited_rule_has_a_meaning(self, good):
        assert all(v["meaning"] for v in good[1].confidence_rules.values()) and {r.rule for r in good[1].relationships} <= set(rule_table())


# ===========================================================================
# Determinism
# ===========================================================================

class TestDeterminism:
    def test_repeated_builds_differ_only_in_generation(self, tmp_path):
        repo, first = analyse(tmp_path, MONOREPO)
        second = build_and_save(repo).model_dump(mode="json")
        assert first.pop("generation") != second.pop("generation") and first == second

    def test_independent_of_record_order_and_ingestion_time(self, tmp_path):
        _, a = analyse(tmp_path / "a", GOLDEN["async"][0])
        files = dict(reversed(list(GOLDEN["async"][0].items())))
        repo = make_repo(tmp_path / "b", files)
        m = json.loads((repo / "manifest.json").read_text(encoding="utf-8"))
        m["fetch_timestamp"] = m["snapshot"]["ingested_at"] = "2030-01-01T00:00:00Z"
        m["snapshot"]["requested_ref"] = "release"
        (repo / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        assert parse_repository(repo, force_reparse=True).blueprint_summary["content_hash"] == a["content_hash"]

    def test_independent_of_hash_seed(self, tmp_path):
        """Python randomises set order per process; two processes must still agree."""
        repo = make_repo(tmp_path, MONOREPO)
        code = ("import sys, warnings, logging; warnings.simplefilter('ignore'); logging.disable(50); from pathlib import Path; "
                "from parsing.parse_orchestrator import parse_repository; print(parse_repository(Path(sys.argv[1]), True).blueprint_summary['content_hash'])")
        root = Path(__file__).parent.parent
        out = {subprocess.run([sys.executable, "-c", code, str(repo)], cwd=root, env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, check=True).stdout.split()[-1] for seed in ("1", "2", "77")}
        assert len(out) == 1

    def test_content_change_changes_the_hash_but_not_unrelated_ids(self, tmp_path):
        _, a = analyse(tmp_path / "a", SIMPLE)
        changed = {**SIMPLE, "app/services.py": "\n# a comment that moves every line\n" + SIMPLE["app/services.py"].lstrip("\n").replace("        ", "", 1).replace("\n        ", "\n")}
        _, b = analyse(tmp_path / "b", changed)
        assert a["content_hash"] != b["content_hash"]
        assert {r["id"] for r in a["relationships"]} == {r["id"] for r in b["relationships"]}
        assert {e["id"] for e in a["entry_points"]} == {e["id"] for e in b["entry_points"]}

    def test_no_random_or_time_based_ids(self):
        for f in (Path(__file__).parent.parent / "blueprint").glob("*.py"):
            text = f.read_text(encoding="utf-8")
            assert "uuid" not in text.lower().replace("no uuids", "") and "import random" not in text, f.name

    def test_builder_uses_no_network_or_llm(self):
        banned = {"requests", "httpx", "google", "groq", "openai", "anthropic", "rag", "story", "diagram", "agent", "subprocess", "socket"}
        for f in (Path(__file__).parent.parent / "blueprint").glob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
                assert not {m.split(".")[0] for m in mods} & banned, f.name


# ===========================================================================
# Missing, outdated and damaged inputs
# ===========================================================================

class TestSources:
    @pytest.mark.parametrize("name", ["repository_evidence.json", "entry_points.json", "dependency_map.json"])
    def test_missing_optional_artifact_makes_it_partial(self, name, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        (repo / "parsed" / name).unlink()
        bp = build_and_save(repo)
        assert bp.completeness.status == "partial" and bp.completeness.missing_artifacts == [f"parsed/{name}"]
        assert any(name in r and "missing" in r for r in bp.completeness.reasons)

    def test_without_evidence_nothing_is_claimed_about_external_systems(self, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        (repo / "parsed/repository_evidence.json").unlink()
        bp = build_and_save(repo)
        assert not (bp.data_stores or bp.external_services or bp.inventory.dependencies or [e for e in bp.entry_points if e.route])
        assert next(s for s in bp.completeness.stages if s.name == "evidence extraction").status == "missing"

    @pytest.mark.parametrize("name", ["parse_manifest.json", "call_graph.json"])
    def test_missing_required_artifact_is_an_error(self, name, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        (repo / "parsed" / name).unlink()
        with pytest.raises(BlueprintSourceError, match=name):
            build(repo)

    @pytest.mark.parametrize("name,change", [("call_graph.json", {"schema_version": 1}), ("parse_manifest.json", {"schema_version": 99})])
    def test_other_schema_version_is_an_error(self, name, change, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        p = repo / "parsed" / name
        p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), **change}), encoding="utf-8")
        with pytest.raises(BlueprintSourceError, match="schema version"):
            build(repo)

    def test_evidence_of_other_content_is_not_used(self, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        m = json.loads((repo / "manifest.json").read_text(encoding="utf-8"))
        m["snapshot"]["commit_sha"] = "d" * 40                        # same files, but the evidence cites another commit
        (repo / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        bp = build_and_save(repo)
        assert bp.completeness.status == "partial" and "other repository content" in bp.completeness.reasons[0] and not bp.data_stores

    def test_failed_extractor_is_visible(self, tmp_path, monkeypatch):
        from parsing.extractors.databases import DatabaseExtractor
        monkeypatch.setattr(DatabaseExtractor, "extract", lambda self: 1 / 0)
        _, bp = analyse(tmp_path, SIMPLE)
        assert bp["completeness"]["status"] == "partial" and any("databases failed" in r for r in bp["completeness"]["reasons"])

    def test_unreadable_source_file_is_visible(self, tmp_path):
        repo = make_repo(tmp_path, SIMPLE)
        (repo / "files/app/services.py").unlink()
        parse_repository(repo, force_reparse=True)
        bp = load_blueprint(repo)
        assert bp.completeness.status == "partial" and [u.subject for u in bp.unknowns if u.kind == "file"] == ["app/services.py"]

    def test_legacy_repository_is_built_but_not_reproducible(self, tmp_path):
        _, bp = analyse(tmp_path, SIMPLE, pinned=False)
        assert bp["snapshot"]["status"] == "legacy_unpinned" and bp["snapshot"]["commit_sha"] is None and bp["reproducible"] is False
        assert any("cannot be tied to a commit" in w for w in bp["completeness"]["warnings"])

    def test_empty_repository(self, tmp_path):
        _, bp = analyse(tmp_path, {})
        assert [c["type"] for c in bp["components"]] == ["unknown"] and bp["relationships"] == []

    def test_files_with_identical_content_are_both_kept(self, tmp_path):
        """The parser stores records by blob SHA, so twins overwrite each other on disk."""
        src = "class Base:\n    pass\n\nclass Child(Base):\n    pass\n"
        _, bp = analyse(tmp_path, {"a/mod.py": src, "b/mod.py": src})
        assert {f["path"]: f["parse_status"] for f in bp["inventory"]["files"]} == {"a/mod.py": "parsed", "b/mod.py": "parsed"}
        assert rels(bp, "inherits") == {("a/mod.py::Child", "a/mod.py::Base"), ("b/mod.py::Child", "b/mod.py::Base")}


# ===========================================================================
# Storage and pipeline
# ===========================================================================

class TestStore:
    def test_interrupted_write_keeps_the_old_file(self, tmp_path, monkeypatch):
        repo, _ = analyse(tmp_path, SIMPLE)
        before = (repo / BP).read_bytes()
        monkeypatch.setattr("blueprint.store.os.replace", lambda a, b: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(OSError):
            build_and_save(repo)
        assert (repo / BP).read_bytes() == before and not list((repo / "parsed").glob(".*tmp"))

    def test_invalid_blueprint_is_never_written(self, tmp_path, monkeypatch):
        repo, _ = analyse(tmp_path, SIMPLE)
        (repo / BP).unlink()
        monkeypatch.setattr(EvidenceRegistry, "path", lambda self, p: "be_0000000000000000")
        with pytest.raises(BlueprintError, match="validation"):
            build_and_save(repo)
        assert not (repo / BP).exists()

    def test_load_rejects_other_versions_damage_and_stale_files(self, tmp_path):
        repo, data = analyse(tmp_path, SIMPLE)
        assert load_blueprint(repo).content_hash == data["content_hash"]
        for change, message in (({"schema_version": 1}, "schema 1"), ({"reproducible": False}, "does not match its hash")):
            (repo / BP).write_text(json.dumps({**data, **change}), encoding="utf-8")
            with pytest.raises(BlueprintVersionError, match=message):
                load_blueprint(repo)
        (repo / BP).write_text(json.dumps(data)[:500], encoding="utf-8")
        with pytest.raises(BlueprintVersionError, match="cannot be read"):
            load_blueprint(repo)
        (repo / BP).write_text(json.dumps(data), encoding="utf-8")
        (repo / "parsed/entry_points.json").write_text("[]", encoding="utf-8")
        with pytest.raises(BlueprintVersionError, match="entry_points.json"):
            load_blueprint(repo)


class TestPipeline:
    def test_cached_parse_rebuilds_only_the_blueprint(self, tmp_path, monkeypatch):
        repo, data = analyse(tmp_path, SIMPLE)
        (repo / BP).unlink()
        monkeypatch.setattr(parse_orchestrator, "get_parser_for_language", lambda *a: pytest.fail("files must not be parsed again"))
        assert parse_repository(repo).blueprint_summary["content_hash"] == data["content_hash"] and (repo / BP).exists()

    def test_current_blueprint_is_left_alone(self, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        before = (repo / BP).stat().st_mtime_ns
        parse_repository(repo)
        assert (repo / BP).stat().st_mtime_ns == before

    def test_failure_is_recorded_and_parse_output_survives(self, tmp_path, monkeypatch):
        def boom(_):
            raise BlueprintError("it broke")
        repo = make_repo(tmp_path, SIMPLE)
        monkeypatch.setattr(parse_orchestrator, "build_and_save", boom)
        m = parse_repository(repo, force_reparse=True)
        stored = json.loads((repo / "parsed/parse_manifest.json").read_text(encoding="utf-8"))
        assert m.blueprint_summary == stored["blueprint_summary"] == {"status": "failed", "error": "it broke"}
        assert (repo / "parsed/call_graph.json").exists() and (repo / "parsed/repository_evidence.json").exists() and not (repo / BP).exists()
        monkeypatch.undo()
        assert parse_repository(repo).blueprint_summary["status"] == "complete"      # the next run repairs it

    @pytest.mark.parametrize("summary,expected", [({"status": "failed", "error": "it broke"}, "failed"), ({"status": "complete"}, "complete"), ({"status": "partial", "reasons": ["x is missing"]}, "complete")])
    def test_job_status(self, summary, expected, monkeypatch, tmp_path):
        from api.routers import parse as router
        log = []

        class Jobs:
            async def start_job(self, j): ...
            async def update_progress(self, j, pct, step): log.append(("step", step))
            async def mark_complete(self, j): log.append(("complete", None))
            async def mark_failed(self, j, msg): log.append(("failed", msg))

        monkeypatch.setattr(router, "job_manager", Jobs())
        monkeypatch.setattr(router, "DATA_DIR", tmp_path)
        monkeypatch.setattr(router.parse_orchestrator, "parse_repository", lambda **kw: SimpleNamespace(blueprint_summary=summary))
        asyncio.run(router.run_parse_job("j", "acme__shop", False))
        assert log[-1][0] == expected and ("it broke" in log[-1][1] if expected == "failed" else True)
        if summary["status"] == "partial":
            assert any(s and "partial blueprint: x is missing" in s for k, s in log if k == "step")


# ===========================================================================
# Components
# ===========================================================================

class TestComponents:
    def boundaries(self, paths: list[str], contexts=None) -> dict[str, str]:
        src = {p: {"py": "Python", "go": "Go", "java": "Java", "ts": "TypeScript", "sh": "Shell"}[p.rsplit(".", 1)[-1]] for p in paths if p.rsplit(".", 1)[-1] in ("py", "go", "java", "ts", "sh") and "test" not in p and "example" not in p}
        return {d: b.type or b.rule for d, b in find_boundaries(src, paths, contexts or {}, EvidenceRegistry()).items()}

    def test_directories_are_not_services(self):
        assert self.boundaries(["auth/a.py", "billing/b.py"]) == {".": "repository_root", "auth": "module_group", "billing": "module_group"}

    def test_containers_are_skipped_and_depth_is_limited(self):
        assert self.boundaries(["src/main/java/com/acme/App.java", "src/main/java/com/acme/web/C.java", "src/main/java/com/acme/web/dto/D.java"]) == {
            ".": "repository_root", "src/main/java/com/acme": "package", "src/main/java/com/acme/web": "package"}

    def test_manifest_below_tests_examples_or_without_code_is_no_project(self):
        assert set(self.boundaries(["app.py", "tests/fixture/package.json", "tests/fixture/x.py", "examples/demo/pyproject.toml", "assets/package.json"])) == {"."}

    def test_undownloaded_requirements_file_still_marks_a_project(self):
        assert self.boundaries(["backend/requirements.txt", "backend/app.py", "web/x.ts"])["backend"] == "requirements_file"

    def test_tool_directories_are_not_components(self):
        assert set(self.boundaries([".devcontainer/setup.sh", ".github/scripts/x.py", "pkg/a.py"])) == {".", "pkg"}

    def test_compose_context(self):
        assert normalize_context("deploy/docker-compose.yml", "../api") == "api" and normalize_context("docker-compose.yml", ".") == "."
        assert [normalize_context("docker-compose.yml", c) for c in ("../other", "https://github.com/x/y.git", "${DIR}")] == [None] * 3

    def test_deepest_component_owns_a_file(self):
        assert owner_of("a/b/c.py", [".", "a", "a/b"]) == "a/b" and owner_of("ab/c.py", [".", "a"]) == "."


# ===========================================================================
# Defects found on real repositories while building this phase
# ===========================================================================

class TestRealWorldRegressions:
    def test_server_code_inside_a_string_is_not_a_server(self, tmp_path):
        _, bp = analyse(tmp_path, {"web/package.json": "{}", "web/src/lesson.ts": "export const text = 'http.createServer((req) => {}).listen(3000)';\n// app.listen(80)\nexport const t2 = `x.listen(1)`;\n"})
        assert bp["entry_points"] == []

    def test_real_server_next_to_a_string_is_found_with_its_source_line(self, tmp_path):
        repo, bp = analyse(tmp_path, {"srv.js": "const msg = 'listen(';\nconst app = make();\napp.listen(3000, () => console.log('up'));\n"})
        assert [(e["type"], e["line"]) for e in bp["entry_points"]] == [("application_init", 3)]
        assert "'up'" in json.loads((repo / "parsed/entry_points.json").read_text(encoding="utf-8"))[0]["evidence"][0]["detail"]

    def test_equal_names_in_two_languages_are_not_a_call(self, tmp_path):
        repo, bp = analyse(tmp_path, {"web/a.ts": "export function load() {\n  console.warn('x');\n  return refresh();\n}\n", "srv/b.py": "class Ctx:\n    def warn(self, m):\n        return m\n\ndef refresh():\n    return 1\n"})
        graph = json.loads((repo / "parsed/call_graph.json").read_text(encoding="utf-8"))
        assert any(e["is_resolved"] and e["callee_symbol"].startswith("srv/") for e in graph["edges"])      # Phase 1B still does this
        assert rels(bp, "calls") == set() and bp["completeness"]["calls"]["name_only_rejected"] == 2

    def test_import_matched_by_file_name_only_is_not_used(self, tmp_path):
        repo, bp = analyse(tmp_path, {"web/src/a.ts": "import { x } from '../../shared/util';\nexport const y = x;\n", "other/deep/util.ts": "export const x = 1;\n"})
        assert json.loads((repo / "parsed/dependency_map.json").read_text(encoding="utf-8"))["edges"][0]["to_file"] == "other/deep/util.ts"
        assert rels(bp, "imports") == set() and bp["completeness"]["imports"]["rejected_name_guesses"] == 1

    def test_empty_init_files_still_mark_packages(self, tmp_path):
        """Empty files are not downloaded; ``import redis`` must not become ``lib/stores/redis.py`` because of that."""
        _, bp = analyse(tmp_path, {
            "lib/__init__.py": "", "lib/stores/__init__.py": "", "lib/stores/redis.py": "class Redis:\n    pass\n",
            "lib/cache.py": "import redis\nfrom lib.stores.redis import Redis as Local\n\nclient = redis.Redis()\n\ndef get(k):\n    return client.get(k)\n"})
        assert [(d["client"], d["operations"]) for d in bp["data_stores"]] == [("redis-py", {"read": 1})]
        assert rels(bp, "imports") == {("lib/cache.py", "lib/stores/redis.py")}            # from the second import only
        assert len(next(r for r in bp["relationships"] if r["type"] == "imports")["evidence_ids"]) == 1

    def test_parse_output_from_before_phase_3_is_redone(self, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        p = repo / "parsed/parse_manifest.json"
        old = json.loads(p.read_text(encoding="utf-8"))
        del old["blueprint_summary"]
        p.write_text(json.dumps({**old, "total_files_parsed": -1}), encoding="utf-8")
        assert parse_repository(repo).total_files_parsed == 4

    def test_unresolved_calls_are_listed_where_they_happen(self, tmp_path):
        """Schema 2: a reader must be able to say where a path stops and why."""
        _, bp = analyse(tmp_path, {"a.py": "import json\n\ndef run(repo):\n    json.dumps(1)\n    repo.save()\n    missing()\n"})
        s = next(s for s in bp["symbols"] if s["name"] == "run")
        assert [(c["name"], c["line"]) for c in s["unresolved_calls"]] == [("repo.save", 5), ("missing", 6)] and s["library_calls"] == 1
        assert s["unresolved_calls"][1]["reason"] == "no_definition_in_repo" and rels(bp, "calls") == set()

    def test_import_cases(self, tmp_path):
        _, bp = analyse(tmp_path, {
            "go.mod": "module example.com/shop\n\ngo 1.22\n", "cmd/main.go": 'package main\n\nimport "example.com/shop/internal/store"\n\nfunc main() { store.Open() }\n', "internal/store/store.go": "package store\n\nfunc Open() {}\n",
            "ts/a.ts": "import { b } from './lib/b.js';\nimport { i } from './lib';\nexport const z = b + i;\n", "ts/lib/b.ts": "export const b = 1;\n", "ts/lib/index.ts": "export const i = 1;\n",
            "py/pkg/__init__.py": "X = 1\n", "py/pkg/one.py": "from . import two\nfrom .two import f\nfrom pkg import X\nimport json\n", "py/pkg/two.py": "def f():\n    return 1\n",
        })
        assert rels(bp, "imports") == {("ts/a.ts", "ts/lib/b.ts"), ("ts/a.ts", "ts/lib/index.ts"), ("py/pkg/one.py", "py/pkg/two.py"), ("py/pkg/one.py", "py/pkg/__init__.py")}
        assert ("cmp:cmd", "cmp:internal/store") in rels(bp, "depends_on")
        assert ("cmd/main.go::main", "internal/store/store.go::Open") in rels(bp, "calls")

    def test_host_with_a_lost_first_label_is_unknown(self, tmp_path):
        _, bp = analyse(tmp_path, {"c.py": "import requests\n\ndef go(m):\n    return requests.get('https://.api.example.com/x')\n"})
        assert [s["scope"] for s in bp["external_services"]] == ["unknown"]

    def test_run_time_engine_is_counted(self, tmp_path):
        _, bp = analyse(tmp_path, {"d.py": "import os\nfrom sqlalchemy import create_engine\n\na = create_engine('sqlite:///x.db')\nb = create_engine(os.environ['URL'])\n"})
        assert [(d["databases"], d["unidentified_connections"]) for d in bp["data_stores"]] == [(["SQLite"], 1)]


# ===========================================================================
# Security
# ===========================================================================

class TestSecurity:
    def test_no_planted_secret_reaches_the_blueprint(self, tmp_path):
        files = {**GOLDEN["async"][0], ".env": f"API_KEY={SECRETS[3]}\n",
                 "web/__init__.py": f'"""Client. Example token {SECRETS[3]}"""\n',
                 "web/call.py": f"import requests\n\ndef go():\n    return requests.get('https://user:pw_pg_4432@api.example.com/x?token={SECRETS[3]}')\n",
                 "web/server.js": "connect('mongodb://root:pw_pg_4432@db/x').then(() => app.listen(80));\n"}
        repo, bp = analyse(tmp_path, files)
        text = (repo / BP).read_text(encoding="utf-8")
        assert next(c for c in bp["components"] if c["id"] == "cmp:web")["responsibility"].startswith("Client.")
        assert [s["base_urls"] for s in bp["external_services"]] == [["https://api.example.com"]]
        for secret in SECRETS:
            assert secret not in text

    def test_source_text_is_not_copied(self, tmp_path):
        repo, _ = analyse(tmp_path, SIMPLE)
        text = (repo / BP).read_text(encoding="utf-8")
        assert "INSERT INTO" not in text and "def save" not in text and str(tmp_path) not in text and tmp_path.as_posix() not in text

    def test_paths_outside_the_repository_are_not_read(self, tmp_path):
        (tmp_path / "outside").mkdir()
        (tmp_path / "outside/Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
        _, bp = analyse(tmp_path, {"docker-compose.yml": "services:\n  x:\n    build: ../../outside\n", "a.py": "x = 1\n"})
        assert [c["id"] for c in bp["components"]] == ["cmp:."] and rels(bp, "built_from") == set()


def test_public_interface():
    for name in blueprint.__all__:
        assert hasattr(blueprint, name)
    assert issubclass(RefNotFoundError, GitHubClientError)
