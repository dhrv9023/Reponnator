"""
tests/test_phase5_story.py — Phase 5: the evidence-backed story.

No real model is called: a scripted model answers (tests/story_fixtures.py).  Everything runs on synthetic repositories in
the isolated test data folder.  The acceptance cases of the phase are marked ``# ACCEPTANCE``.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import architecture as A                                                           # noqa: E402
from blueprint import BlueprintError                                               # noqa: E402
from parsing.parse_orchestrator import parse_repository                            # noqa: E402
from story import pipeline as P                                                    # noqa: E402
from story.facts import build_fact_sheet, readme_blocks                            # noqa: E402
from story.generate import system_prompt, user_prompt                              # noqa: E402
from story.llm import ModelCaller, ModelUnavailable, parse_json_object             # noqa: E402
from story.schema import PROMPT_VERSION, SECTION_IDS, Story                        # noqa: E402
from story.validate import ClaimChecker, check_links, check_sheet                   # noqa: E402
from tests.blueprint_fixtures import COMMIT, make_repo                             # noqa: E402
from tests.story_fixtures import COMPONENTS, LEDGER, STORY_FIXTURES, RestatingModel, ScriptedModel, all_supported, fact_id, verdicts_by_text  # noqa: E402


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """``built(name)`` -> folder of a parsed story fixture (shared, read-only); ``built(name, fresh=True)`` -> a private copy."""
    done: dict = {}

    def get(name: str, fresh: bool = False, files: dict | None = None, pinned: bool = True) -> Path:
        key = (name, pinned)
        if key not in done:
            src = files if files is not None else STORY_FIXTURES[name][0]
            folder = make_repo(tmp_path_factory.mktemp("s"), src, name=name.replace("_", "-"), pinned=pinned)
            assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
            done[key] = folder
        if not fresh:
            return done[key]
        copy = tmp_path_factory.mktemp("c") / done[key].name
        shutil.copytree(done[key], copy)
        return copy
    return get


def sheet_of(folder: Path):
    A.clear_cache()
    return build_fact_sheet(folder, A.load_index(folder))


def answer(*sections) -> str:
    """A generation answer from (section, [(text, type, [fact ids])...]) pairs."""
    return json.dumps({"sections": [{"id": s, "claims": [{"text": t, "type": ty, "facts": f} for t, ty, f in cl]} for s, cl in sections]})


def claims_of(story: Story) -> list:
    return [c for s in story.sections for c in s.claims]


# ===========================================================================
# Fact sheet
# ===========================================================================

class TestFacts:
    def test_deterministic(self, built):
        f = built("misleading_readme")
        a, b = sheet_of(f), sheet_of(f)
        assert a.digest == b.digest and [x.text for x in a.facts] == [x.text for x in b.facts]

    @pytest.mark.parametrize("name", list(STORY_FIXTURES))
    def test_labels(self, built, name):
        """Discrepancies, data stores, services and route reach agree with the hand-written labels."""
        labels = STORY_FIXTURES[name][1]
        sh = sheet_of(built(name))
        disc = {t for f in sh.facts if f.kind == "discrepancy" for t in f.terms if t in labels["discrepancies"] | {"PostgreSQL", "Redis", "Kubernetes", "MySQL", "MongoDB", "Kafka"}}
        assert disc == labels["discrepancies"]
        ix = A.load_index(built(name))
        engines = {e for d in ix.bp.data_stores if d.usage_level not in ("declared",) for e in d.databases}
        assert engines == labels["stores"]
        assert {s.host for s in ix.bp.external_services if s.scope == "external"} == labels["services"]
        cov = next((f for f in sh.facts if f.topic == "journey.coverage"), None)
        total, est, inf, none = labels["routes"]
        if total:
            assert re.search(rf"Of {total} verified HTTP routes?, {est} reach .* {inf} more reach .* and {none} reach none", cov.text), cov.text
        else:
            assert cov is None
        assert sum(1 for f in sh.facts if f.topic == "blueprint.api_links") == (1 if labels["api_links"] else 0)

    def test_every_reference_is_checkable(self, built):
        f = built("misleading_readme")
        sh = sheet_of(f)
        bp = A.load_index(f).bp
        for r in sh.references.values():
            if r.kind == "evidence":
                ev = bp.evidence[r.id]
                assert (ev.file, ev.start_line, ev.end_line) == (r.file, r.start_line, r.end_line)
            if r.kind == "doc":
                lines = (f / "files" / r.file).read_text(encoding="utf-8").splitlines()
                assert 1 <= r.start_line <= r.end_line <= len(lines) and r.quote_sha
        assert all(f_.references and all(i in sh.references for i in f_.references) for f_ in sh.facts)

    def test_readme_blocks_keep_line_numbers_and_skip_boilerplate(self):
        text = ["# Title", "", "[![b](x)](y)", "First line", "second line", "", "```bash", "pip install x", "```", "## License", "MIT text", "## Use", "Run it."]
        assert readme_blocks(text) == [("heading", 1, 1), ("prose", 4, 5), ("heading", 12, 12), ("prose", 13, 13)]

    def test_documented_text_is_redacted(self, built):
        f = built("redacted", files={**LEDGER, "README.md": "# Ledger\n\nConnect with postgres://admin:hunter2pass@db/ledger and token ghp_abcdefghijklmnopqrstuvwxyz0123456789.\n"})
        sh = sheet_of(f)
        dump = json.dumps([r.model_dump() for r in sh.references.values()]) + json.dumps([x.text for x in sh.facts])
        assert "hunter2pass" not in dump and "ghp_abcdefghijklmnopqrstuvwxyz0123456789" not in dump

    def test_pinned_references_open_the_exact_commit_and_lines(self, built):          # ACCEPTANCE: source navigation
        sh = sheet_of(built("misleading_readme"))
        ev = [r for r in sh.references.values() if r.kind in ("evidence", "doc") and r.start_line]
        assert ev
        for r in ev:
            lines = f"#L{r.start_line}" + (f"-L{r.end_line}" if r.end_line and r.end_line != r.start_line else "")
            assert r.source_url == f"https://github.com/acme/misleading-readme/blob/{COMMIT}/{r.file}{lines}"

    @pytest.mark.parametrize("name", list(STORY_FIXTURES))
    def test_view_links_open_a_visible_node(self, built, name):                          # ACCEPTANCE: story -> architecture view
        f = built(name)
        sh = sheet_of(f)
        ix = A.load_index(f)
        refs = [v for x in sh.facts for v in x.views if v.node]
        assert refs or name == "library"
        for v in refs:
            view = A.build_view(ix, v.view, expanded=v.expanded or None, entry=v.entry)
            assert v.node in {n.id for n in view.nodes}, (v, [n.id for n in view.nodes][:20])

    def test_unpinned_references_have_no_link(self, built):
        sh = sheet_of(built("misleading_readme", pinned=False))
        assert all(r.source_url is None for r in sh.references.values())
        assert any(f.topic == "weak.unpinned" for f in sh.facts)


# ===========================================================================
# Layer A
# ===========================================================================

class TestLayerA:
    @pytest.fixture
    def ck(self, built):
        sh = sheet_of(built("misleading_readme"))
        return sh, ClaimChecker(sh)

    def reasons(self, ck, text, type_, facts, section="choices"):
        return ck[1].check({"section": section, "text": text, "type": type_, "facts": facts})[1]

    def test_unknown_fact_id_is_rejected(self, ck):                                    # ACCEPTANCE
        assert any("unknown fact id F99" in r for r in self.reasons(ck, "The ledger keeps entries in a database.", "observed", ["F99"]))

    def test_fact_ids_in_the_sentence_are_removed(self, ck):
        cov = fact_id(ck[0], "journey.coverage")
        ok, _ = ck[1].check({"section": "journey", "text": f"Of 2 verified HTTP routes, 1 reaches a data store through established calls. [{cov}]", "type": "observed", "facts": [cov]})
        assert ok and ok["text"] == "Of 2 verified HTTP routes, 1 reaches a data store through established calls."

    def test_fact_kind_as_claim_type_is_mapped_then_checked(self, ck):
        sh, c = ck
        stops = fact_id(sh, "journey.stops")
        ok, _ = c.check({"section": "journey", "text": "For the route that reaches no system, tracing stops at 1 unresolved call.", "type": "gap", "facts": [stops]})
        assert ok["type"] == "not_established"
        assert any("cites no gap" in r for r in self.reasons(ck, "Flask is initialized in the repository root.", "gap", [fact_id(sh, "blueprint.framework")]))

    def test_no_fact_no_claim(self, ck):
        assert self.reasons(ck, "The ledger keeps entries in a database.", "observed", []) == ["cites no fact"]

    def test_documented_never_becomes_observed(self, ck):
        sh, _ = ck
        doc = fact_id(sh, "mission.readme", "PostgreSQL")
        assert any("documentation is not an observation" in r for r in self.reasons(ck, "Ledger stores entries in PostgreSQL and caches balances in Redis.", "observed", [doc]))
        assert self.reasons(ck, "The README says Ledger stores entries in PostgreSQL and caches balances in Redis.", "documented", [doc]) == []

    def test_documented_claim_must_attribute(self, ck):
        doc = fact_id(ck[0], "mission.readme", "PostgreSQL")
        assert any("does not say that the documentation states it" in r for r in self.reasons(ck, "Ledger stores entries in PostgreSQL.", "documented", [doc]))

    def test_misleading_readme_cannot_become_a_code_claim(self, ck):                   # ACCEPTANCE: contradiction
        sh, _ = ck
        sqlite = fact_id(sh, "characters.data_store")
        assert any("names PostgreSQL" in r for r in self.reasons(ck, "The code stores entries in PostgreSQL.", "observed", [sqlite]))
        disc = fact_id(sh, "choices.discrepancy", "PostgreSQL")
        assert self.reasons(ck, "The README names PostgreSQL, but no PostgreSQL client, dependency or configuration was found; the code uses SQLite.", "observed", [disc]) == []

    def test_intention_language_is_rejected_unless_documented(self, ck):              # ACCEPTANCE: inferred rationale
        sh, _ = ck
        flask = fact_id(sh, "blueprint.framework")
        assert any("intention" in r for r in self.reasons(ck, "The developers chose Flask to keep the API small.", "observed", [flask]))
        assert any("intention" in r for r in self.reasons(ck, "Flask was likely chosen because it is small.", "inferred", [flask]))
        assert any("not worded as an inference" in r for r in self.reasons(ck, "Flask keeps the API small.", "inferred", [flask]))
        assert self.reasons(ck, "Flask being initialized suggests the HTTP layer is a small Flask application.", "inferred", [flask]) == []

    def test_numbers_and_names_must_come_from_cited_facts(self, ck):
        sh, _ = ck
        cov = fact_id(sh, "journey.coverage")
        assert any("number 5" in r for r in self.reasons(ck, "Of 5 verified HTTP routes, 1 reaches a data store.", "observed", [cov], "journey"))
        assert any("names Redis" in r for r in self.reasons(ck, "Of 2 verified HTTP routes, 1 reaches Redis.", "observed", [cov], "journey"))
        assert self.reasons(ck, "Of 2 verified HTTP routes, 1 reaches a data store through established calls and 1 reaches none.", "observed", [cov], "journey") == []

    def test_marketing_and_story_language_is_rejected(self, ck):
        cov = fact_id(ck[0], "journey.coverage")
        assert any("story-telling" in r for r in self.reasons(ck, "Its robust design means 1 of 2 verified HTTP routes reaches a data store.", "observed", [cov], "journey"))

    def test_inferred_link_must_say_inferred(self, built):
        sh = sheet_of(built("monorepo"))
        link = fact_id(sh, "blueprint.api_links")
        ck = ClaimChecker(sh)
        assert any("inferred" in r for r in ck.check({"section": "blueprint", "text": "The frontend calls the backend's route for orders.", "type": "observed", "facts": [link]})[1])
        assert ck.check({"section": "blueprint", "text": "The frontend's request is matched to a backend route by method and path; the link is inferred.", "type": "observed", "facts": [link]})[1] == []

    def test_irrelevant_but_overlapping_claim_passes_layer_a(self, ck):
        """Layer A cannot judge relevance when words and numbers overlap: that is Layer B's job (see TestLayerB)."""
        cov = fact_id(ck[0], "journey.coverage")
        assert self.reasons(ck, "Of 2 verified HTTP routes, 1 sends email to customers through established calls.", "observed", [cov], "journey") == []

    def test_changed_readme_invalidates_its_reference(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        bp = A.load_index(f).bp
        readme = f / "files" / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8").replace("PostgreSQL", "MySQL"), encoding="utf-8")
        checked, problems = check_sheet(sh, bp, f)
        assert any("changed" in p for p in problems)
        assert not [r for r in checked.references.values() if r.kind == "doc" and r.start_line == 3]

    def test_sheet_from_another_blueprint_is_refused(self, built):
        sh = sheet_of(built("misleading_readme"))
        with pytest.raises(ValueError, match="fact sheet was built from blueprint"):
            check_sheet(sh.model_copy(update={"blueprint_hash": "0" * 64}), A.load_index(built("misleading_readme")).bp, built("misleading_readme"))


# ===========================================================================
# Pipeline with a scripted model
# ===========================================================================

class TestPipeline:
    def good_answer(self, sh) -> str:
        return answer(
            ("mission", [("The README says Ledger is a small bookkeeping API.", "documented", [fact_id(sh, "mission.readme", "bookkeeping")])]),
            ("blueprint", [("Flask is initialized in the repository root.", "observed", [fact_id(sh, "blueprint.framework")])]),
            ("journey", [("Of 2 verified HTTP routes, 1 reaches a data store through established calls and 1 reaches none.", "observed", [fact_id(sh, "journey.coverage")]),
                         ("For the route that reaches no system, tracing stops at 1 unresolved call whose object type is not known statically.", "not_established", [fact_id(sh, "journey.stops")])]),
            ("characters", [("The code uses the sqlite3 client with the SQLite engine.", "observed", [fact_id(sh, "characters.data_store")])]),
            ("choices", [("The README names PostgreSQL, but no PostgreSQL client, dependency or configuration was found; the code uses SQLite.", "observed", [fact_id(sh, "choices.discrepancy", "PostgreSQL")]),
                         ("The README names Redis, but no Redis client, dependency or configuration was found.", "observed", [fact_id(sh, "choices.discrepancy", "Redis")])]),
            ("weak_points", [("The README names Kubernetes, but no Kubernetes configuration was found in the analysed files.", "not_established", [fact_id(sh, "choices.discrepancy", "Kubernetes")]),
                             ("Static analysis only: nothing was executed.", "not_established", [fact_id(sh, "weak.static")])]),
            ("verdict", [("The blueprint is complete and shows 1 data store client.", "observed", [fact_id(sh, "verdict.totals")])]),
        )

    def test_complete_story(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        model = ScriptedModel(self.good_answer(sh), all_supported)
        story = P.generate_story(f, client=model)
        assert story.status == "complete", story.status_detail
        assert [s.id for s in story.sections] == SECTION_IDS and all(s.claims for s in story.sections)
        assert all(c.origin == "model" and c.check.layer_b == "supported" for c in claims_of(story))
        for c in claims_of(story):                                     # every claim resolves to references the story carries
            assert c.evidence_ids and all(i in story.references for i in c.evidence_ids)
        assert story.generation.mode == "model" and story.generation.verification == "ran" and story.generation.prompt_version == PROMPT_VERSION
        assert story.commit_sha == COMMIT and story.blueprint_hash == A.load_index(f).bp.content_hash
        assert story.generation.prompt_tokens and len(story.generation.calls) == 2
        assert (f / "story" / "evidence_story.json").exists() and len(list((f / "story" / "history").glob("*.json"))) == 1

    def test_model_sees_facts_not_evidence(self, built):
        f = built("misleading_readme", fresh=True)
        model = ScriptedModel(self.good_answer(sheet_of(f)), all_supported)
        P.generate_story(f, client=model)
        sent = model.prompts[0][1]
        assert "F01" in sent and not re.search(r"\b(ev|be|doc)_[0-9a-f]{16}\b", sent)
        assert "intended" in model.prompts[0][0] and "origin story" in model.prompts[0][0]

    def test_misleading_readme_story_reports_both_sides(self, built):                  # ACCEPTANCE: contradiction detected
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        bad = answer(("characters", [("The code stores entries in PostgreSQL and caches balances in Redis.", "observed", [fact_id(sh, "characters.data_store")]),
                                     ("Ledger stores entries in PostgreSQL.", "observed", [fact_id(sh, "mission.readme", "PostgreSQL")])]))
        story = P.generate_story(f, client=ScriptedModel(bad, all_supported))
        texts = [c.text for c in claims_of(story)]
        assert not any(re.search(r"(stores|caches) .*(PostgreSQL|Redis)", t) and "README" not in t and "names" not in t for t in texts)
        assert {r.text for r in story.rejected} >= {"The code stores entries in PostgreSQL and caches balances in Redis.", "Ledger stores entries in PostgreSQL."}
        disc = [c for c in claims_of(story) if any(story.facts[[x.id for x in story.facts].index(fid)].kind == "discrepancy" for fid in c.fact_ids)]
        assert {t for c in disc for t in ("PostgreSQL", "Redis", "Kubernetes") if t in c.text} == {"PostgreSQL", "Redis", "Kubernetes"}
        assert story.status == "partial"                                 # the discrepancies were added from facts

    def test_unresolved_flow_is_admitted(self, built):                                 # ACCEPTANCE: unresolved request flow
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        story = P.generate_story(f, client=ScriptedModel(answer(("journey", [("Flask is initialized in the repository root.", "observed", [fact_id(sh, "blueprint.framework")])])), all_supported))
        journey = next(s for s in story.sections if s.id == "journey")
        cited = {fid for c in journey.claims for fid in c.fact_ids}
        assert {fact_id(sh, "journey.coverage"), fact_id(sh, "journey.stops")} <= cited
        assert any("tracing stops" in c.text and c.claim_type == "not_established" for c in journey.claims)

    def test_weak_points_are_never_empty(self, built):
        f = built("library", fresh=True)
        sh = sheet_of(f)
        story = P.generate_story(f, client=ScriptedModel(answer(("mission", [("The README says mathx is a small library of math helpers for Python.", "documented", [fact_id(sh, "mission.readme")])])), all_supported))
        weak = next(s for s in story.sections if s.id == "weak_points")
        assert len(weak.claims) >= 2 and all(c.claim_type in ("not_established", "observed") for c in weak.claims)

    def test_inferred_claim_is_labelled_and_weak(self, built):                          # ACCEPTANCE: inferred rationale labelled
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        flask = fact_id(sh, "blueprint.framework")
        story = P.generate_story(f, client=ScriptedModel(answer(("choices", [("Flask being initialized suggests the HTTP layer is a small Flask application.", "inferred", [flask])])), all_supported))
        c = next(c for c in claims_of(story) if c.fact_ids == [flask] and c.origin == "model")
        assert c.claim_type == "inferred" and c.strength == "limited" and any("inference" in x for x in c.limitations)

    def test_provider_failure_gives_no_fake_story(self, built):                       # ACCEPTANCE: provider failure
        f = built("misleading_readme", fresh=True)
        story = P.generate_story(f, client=ScriptedModel(ConnectionError("503 high demand")))
        assert story.status == "facts_only" and story.generation.mode == "facts_only" and "ConnectionError" in story.generation.error
        assert all(c.origin == "fact" for c in claims_of(story)) and "nothing on it was written by a model" in story.status_detail
        assert all(s.note for s in story.sections)

    def test_missing_provider_gives_facts_only(self, built):
        f = built("misleading_readme", fresh=True)
        def no_key():
            raise RuntimeError("GEMINI_API_KEY is not set")
        story = P.generate_story(f, client_factory=no_key)
        assert story.status == "facts_only" and "model unavailable" in story.generation.error

    def test_timeout_is_bounded(self, built):
        f = built("misleading_readme", fresh=True)
        import time
        t0 = time.monotonic()
        story = P.generate_story(f, client=ScriptedModel("{}", delay=3.0), timeout_s=0.5)
        assert time.monotonic() - t0 < 3.0 and story.status == "facts_only" and "did not answer within" in story.generation.error
        assert story.generation.calls[0]["outcome"] == "timeout"

    def test_invalid_json_is_retried_once(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        model = ScriptedModel("Here is the story: once upon a time", self.good_answer(sh), all_supported)
        story = P.generate_story(f, client=model)
        assert [c["outcome"] for c in story.generation.calls] == ["invalid_json", "ok", "ok"]
        assert "could not be used" in model.prompts[1][1] and story.status == "complete"

    def test_invalid_json_twice_gives_facts_only(self, built):
        f = built("misleading_readme", fresh=True)
        story = P.generate_story(f, client=ScriptedModel("nope", '{"sections": "nope"}'))
        assert story.status == "facts_only" and "no valid JSON" in story.generation.error

    def test_verifier_failure_marks_the_story_unverified(self, built):
        f = built("misleading_readme", fresh=True)
        story = P.generate_story(f, client=ScriptedModel(self.good_answer(sheet_of(f)), TimeoutError("verifier down")))
        assert story.status == "unverified" and story.generation.verification == "failed"
        assert all(c.check.layer_b == "not_run" for c in claims_of(story) if c.origin == "model")
        assert any("did not run" in n for c in claims_of(story) for n in c.check.notes)

    def test_cache_reuses_the_same_generation(self, built):
        f = built("misleading_readme", fresh=True)
        first = P.generate_story(f, client=ScriptedModel(self.good_answer(sheet_of(f)), all_supported))
        again = P.generate_story(f, client=ScriptedModel())                    # would fail if it were called
        assert again.generation.started_at == first.generation.started_at and again.status == "complete"
        forced = P.generate_story(f, force=True, client=ScriptedModel(ConnectionError("down")))
        assert forced.status == "facts_only"


class TestLayerB:
    def test_irrelevant_evidence_is_removed(self, built):                             # ACCEPTANCE: correct id, irrelevant evidence
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        cov = fact_id(sh, "journey.coverage")
        gen = answer(("journey", [("Of 2 verified HTTP routes, 1 sends email to customers through established calls.", "observed", [cov]),
                                  ("Of 2 verified HTTP routes, 1 reaches a data store through established calls and 1 reaches none.", "observed", [cov])]))
        model = ScriptedModel(gen, verdicts_by_text({"email": "unsupported"}))
        story = P.generate_story(f, client=model)
        assert [r.text for r in story.rejected if r.layer == "B"] == ["Of 2 verified HTTP routes, 1 sends email to customers through established calls."]
        assert not any("email" in c.text for c in claims_of(story))
        assert "Of 2 verified HTTP routes" in model.prompts[1][1] and sh.facts[int(cov[1:]) - 1].text in model.prompts[1][1]   # the verifier saw the cited fact

    def test_uncertain_becomes_a_labelled_inference(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        gen = answer(("characters", [("The code uses the sqlite3 client with the SQLite engine.", "observed", [fact_id(sh, "characters.data_store")])]))
        story = P.generate_story(f, client=ScriptedModel(gen, verdicts_by_text({"sqlite3": "uncertain"})))
        c = next(c for c in claims_of(story) if c.origin == "model")
        assert c.text.startswith("Possibly: ") and c.claim_type == "inferred" and c.check.layer_b == "uncertain" and c.strength == "limited"

    def test_partly_supported_is_removed(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        gen = answer(("characters", [("The code uses the sqlite3 client with the SQLite engine.", "observed", [fact_id(sh, "characters.data_store")])]))
        story = P.generate_story(f, client=ScriptedModel(gen, verdicts_by_text({"sqlite3": "partially_supported"})))
        assert not any(c.origin == "model" for c in claims_of(story))
        assert story.rejected[0].layer == "B" and story.rejected[0].reasons[0].startswith("partially supported")

    def test_missing_verdict_is_uncertain(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        gen = answer(("characters", [("The code uses the sqlite3 client with the SQLite engine.", "observed", [fact_id(sh, "characters.data_store")])]))
        story = P.generate_story(f, client=ScriptedModel(gen, '{"verdicts": [{"id": "c9", "verdict": "supported"}]}', '{"verdicts": [{"id": "c1", "verdict": "bogus"}]}'))
        c = next(c for c in claims_of(story) if c.origin == "model")
        assert c.check.layer_b == "uncertain"


# ===========================================================================
# Staleness, history and the API
# ===========================================================================

class TestCurrency:
    def test_old_blueprint_story_is_not_current(self, built):                         # ACCEPTANCE: old blueprint
        f = built("misleading_readme", fresh=True)
        P.generate_story(f, client=ScriptedModel(ConnectionError("down")))
        assert P.load_envelope(f).is_current
        app = f / "files" / "ledger" / "app.py"
        app.write_text(app.read_text(encoding="utf-8") + "\n\n@app.get(\"/health\")\ndef health():\n    return 'ok'\n", encoding="utf-8")
        parse_repository(f, force_reparse=True)
        A.clear_cache()
        env = P.load_envelope(f)
        assert env.available and not env.is_current and any("analysed again" in r for r in env.stale_reasons)
        assert env.story.blueprint_hash != env.current_blueprint_hash

    def test_generator_version_change_is_reported(self, built, monkeypatch):
        f = built("misleading_readme", fresh=True)
        P.generate_story(f, client=ScriptedModel(ConnectionError("down")))
        monkeypatch.setattr(P, "PROMPT_VERSION", "9.9")
        env = P.load_envelope(f)
        assert not env.is_current and any("prompt version" in r for r in env.stale_reasons)

    def test_legacy_narrative_is_never_shown(self, built):
        f = built("misleading_readme", fresh=True)
        (f / "story").mkdir(exist_ok=True)
        (f / "story" / "story_output.json").write_text(json.dumps({"origin_story": "In 2019 a lone developer...", "founding_metaphor": "a lighthouse"}), encoding="utf-8")
        env = P.load_envelope(f)
        assert env.legacy and not env.available and env.story is None
        assert "lighthouse" not in env.model_dump_json()

    def test_history_is_kept_and_bounded(self, built, monkeypatch):
        f = built("misleading_readme", fresh=True)
        monkeypatch.setattr(P, "HISTORY_KEEP", 2)
        stamps = iter(["2026-01-01T00:00:01Z", "2026-01-01T00:00:02Z", "2026-01-01T00:00:03Z"])
        monkeypatch.setattr(P, "_now", lambda: next(stamps))
        for _ in range(3):
            P.generate_story(f, force=True, client=ScriptedModel(ConnectionError("down")))
        env = P.load_envelope(f)
        assert len(env.history) == 2 and env.history[0]["generated_at"] == "2026-01-01T00:00:03Z"


class TestApi:
    @pytest.fixture
    def client(self, built, monkeypatch):
        from fastapi.testclient import TestClient
        import config
        from api.main import app
        from api.routers import story as router
        f = built("misleading_readme", fresh=True)
        dest = config.DATA_DIR / f.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(f, dest)
        state = {"answers": []}
        real = router.generate_story
        monkeypatch.setattr(router, "generate_story", lambda folder, force, client, factory, progress: real(folder, force, ScriptedModel(*state["answers"]), None, progress))
        with TestClient(app) as c:
            yield c, f.name, state

    def test_get_before_generation(self, client):
        c, key, _ = client
        r = c.get(f"/api/story/{key}")
        assert r.status_code == 200 and r.json()["available"] is False

    def test_unknown_or_hostile_key(self, client):
        c, _, _ = client
        assert c.get("/api/story/nobody__nothing").status_code == 404
        assert c.get("/api/story/..%2F..%2Fetc").status_code == 404

    def test_provider_failure_job_fails_but_page_is_saved(self, client):              # ACCEPTANCE: no fake success
        c, key, state = client
        state["answers"] = [ConnectionError("down")]
        job = c.post("/api/story", json={"repo_key": key, "force": True}).json()["job_id"]
        j = c.get(f"/api/jobs/{job}").json()
        assert j["status"] == "failed" and "facts-only page was saved" in (j.get("error") or j.get("error_message") or "")
        env = c.get(f"/api/story/{key}").json()
        assert env["available"] and env["story"]["status"] == "facts_only"

    def test_successful_job(self, client):
        c, key, state = client
        sh = sheet_of(Path(__import__("config").DATA_DIR) / key)
        state["answers"] = [TestPipeline().good_answer(sh), all_supported]
        job = c.post("/api/story", json={"repo_key": key, "force": True}).json()["job_id"]
        assert c.get(f"/api/jobs/{job}").json()["status"] == "complete"
        env = c.get(f"/api/story/{key}").json()
        assert env["is_current"] and env["story"]["status"] == "complete"
        assert "origin_story" not in json.dumps(env) and "founding_metaphor" not in json.dumps(env)


def test_prompt_and_json_helpers():
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1} and parse_json_object('text {"a": [1]} text') == {"a": [1]}
    with pytest.raises(ValueError):
        parse_json_object("no json here")
    assert all(sid in system_prompt() for sid in SECTION_IDS)


def test_model_caller_records_provider_errors_without_retrying():
    m = ScriptedModel(ConnectionError("x"), "{}")
    caller = ModelCaller(m)
    with pytest.raises(ModelUnavailable, match="provider error"):
        caller.json_call("generate", "s", "u", lambda o: None)
    assert len(m.prompts) == 1 and caller.calls[0]["outcome"] == "provider_error"


# ===========================================================================
# References, links, fixtures, versions
# ===========================================================================

class TestReferences:
    def test_evidence_id_that_the_blueprint_does_not_have_is_dropped(self, built):
        f = built("misleading_readme")
        sh = sheet_of(f)
        rid, ref = next((k, v) for k, v in sh.references.items() if v.kind == "evidence")
        bogus = "ev_" + "0" * 16
        fact = sh.facts[0].model_copy(update={"references": [bogus]})
        forged = sh.model_copy(update={"references": {**sh.references, bogus: ref.model_copy(update={"id": bogus})}, "facts": [fact]})
        checked, problems = check_sheet(forged, A.load_index(f).bp, f)
        assert not checked.facts and bogus not in checked.references and any("not in the blueprint" in p for p in problems)

    def test_unknown_component_node_and_edge_are_removed(self, built):
        f = built("monorepo")
        sh = sheet_of(f)
        fact = next(x for x in sh.facts if x.topic == "blueprint.api_links")
        good = fact.views[0]
        bad = [good.model_copy(update={"edge": "edge_missing"}), good.model_copy(update={"edge": None, "node": "cmp:nowhere"})]
        forged = fact.model_copy(update={"entities": [*fact.entities, "cmp:nowhere"], "views": [good, *bad]})
        checked, problems = check_links(sh.model_copy(update={"facts": [forged]}), A.load_index(f))
        assert checked.facts[0].views == [good] and checked.facts[0].entities == fact.entities and len(problems) == 2

    def test_request_fact_links_to_the_relationship_itself(self, built):
        f = built("monorepo")
        fact = next(x for x in sheet_of(f).facts if x.topic == "blueprint.api_links")
        ref = fact.views[0]
        view = A.build_view(A.load_index(f), "components", ref.expanded or None)
        edge = next(e for e in view.edges if e.id == ref.edge)
        assert "calls_api" in edge.types and edge.evidence_ids

    @pytest.mark.parametrize("name", list(STORY_FIXTURES))
    def test_expected_components_are_in_the_blueprint(self, built, name):
        assert COMPONENTS[name] <= {c.path for c in A.load_index(built(name)).bp.components}


class TestGenerationInputs:
    def test_missing_blueprint_writes_nothing(self, built):
        f = built("misleading_readme", fresh=True)
        next(f.rglob("*blueprint*.json")).unlink()
        A.clear_cache()
        with pytest.raises((FileNotFoundError, BlueprintError)):
            P.generate_story(f, client=RestatingModel())
        assert not (f / "story").exists()

    def test_blueprint_of_another_version_is_refused(self, built):
        f = built("misleading_readme", fresh=True)
        path = next(f.rglob("*blueprint*.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        data["schema_version"] = 0
        path.write_text(json.dumps(data), encoding="utf-8")
        A.clear_cache()
        with pytest.raises(BlueprintError):
            P.generate_story(f, client=RestatingModel())
        assert not (f / "story").exists()

    def test_partial_generation_is_filled_from_facts_and_says_so(self, built):
        f = built("misleading_readme", fresh=True)
        sh = sheet_of(f)
        only = answer(("mission", [("The README says Ledger is a small bookkeeping API.", "documented", [fact_id(sh, "mission.readme", "bookkeeping")])]))
        story = P.generate_story(f, client=ScriptedModel(only, all_supported))
        assert story.status == "partial" and all(s.claims for s in story.sections)
        assert story.counts["model_claims"] == 1 and story.counts["fact_claims"] > 0

    def test_stand_in_output_is_marked_as_a_fixture(self, built):
        story = P.generate_story(built("misleading_readme", fresh=True), client=RestatingModel())
        assert story.generation.fixture and story.generation.provider == "fixture"

    def test_other_story_schema_is_reported_not_shown(self, built):
        f = built("misleading_readme", fresh=True)
        P.generate_story(f, client=RestatingModel())
        path = f / "story" / "evidence_story.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["schema_version"] = 1
        path.write_text(json.dumps(data), encoding="utf-8")
        env = P.load_envelope(f)
        assert not env.available and env.story is None and any("story schema 1" in r for r in env.stale_reasons)


@pytest.mark.parametrize("name", list(STORY_FIXTURES))
def test_no_section_is_ever_empty(built, name):
    """A library has no request flow; the journey section must say that, not disappear."""
    for model in (RestatingModel(), ScriptedModel(ConnectionError("down"))):
        story = P.generate_story(built(name, fresh=True), client=model)
        assert [s.id for s in story.sections if not s.claims] == []
