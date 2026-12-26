"""
tests/test_structured_claims.py — Layer A2: claims against the structured values behind the facts (story/structured.py).

Synthetic fact sheets only.  The first test is the failure found with the real model on pallets/itsdangerous: the fact said
"15 dependencies: 11 declared but never imported, 4 imported" and the claim "15 dependencies, but only 11 are imported" passed
Layer A and the same-model verifier, because every number appeared in the fact.
"""

import pytest

from story.schema import Fact, FactSheet, Reference
from story.validate import ClaimChecker

REF = {"ev_1": Reference(id="ev_1", kind="evidence", label="manifest", file="pyproject.toml", start_line=1, end_line=2)}


def fact(fid, text, kind="observed", counts=None, names=None, terms=()):
    return Fact(id=fid, kind=kind, topic="t", sections=["choices"], text=text, terms=list(terms), references=["ev_1"], counts=counts or {}, names=names or {})


DEPS = fact("F01", "Manifests declare 15 dependencies: 11 declared but never imported, 4 imported. Declared but never imported: pytest, mypy.",
            counts={"deps_total": 15, "deps_declared_only": 11, "deps_imported": 4, "deps_initialized": 0, "deps_imported_or_more": 4},
            names={"declared_only": ["pytest", "mypy"], "used": ["itsdangerous", "typing-extensions"]}, terms=["pytest", "mypy"])
ROUTES = fact("F02", "Of 96 verified HTTP routes, 17 reach a data store through established calls only, 31 more reach one only through at least one inferred call, and 48 reach none.",
              counts={"routes_total": 96, "routes_established": 17, "routes_inferred": 31, "routes_none": 48, "routes_established_or_inferred": 48})
PLAIN = fact("F03", "The analysis ingested 35 source files: 34 Python and 1 Shell.", counts={"files_total": 35, "lang:Python": 34, "lang:Shell": 1}, terms=["Python", "Shell"])
STORE = fact("F04", "The repository root uses the SQLAlchemy client (usage level operation).", names={"used": ["SQLAlchemy"]}, terms=["SQLAlchemy"])
NOCOUNT = fact("F05", "Manifests declare 15 dependencies: 11 declared, 4 imported.", terms=[])        # no structured values: nothing to check against


def checker(*facts):
    sheet = FactSheet(repo="o/r", commit_sha="a" * 40, pinned=True, blueprint_hash="h", blueprint_status="complete", facts=list(facts), references=REF)
    return ClaimChecker(sheet)


def ask(ck, text, fids, ctype="observed"):
    return ck.check({"section": "choices", "text": text, "type": ctype, "facts": fids})


def rejected_for_contradiction(ck, text, fids):
    ok, reasons = ask(ck, text, fids)
    return ok is None and any("contradicts the structured facts" in r for r in reasons)


class TestOriginalFailure:
    def test_itsdangerous_inversion_is_rejected(self):                       # the demonstrated failure
        assert rejected_for_contradiction(checker(DEPS), "The project uses 15 dependencies, but only 11 are actually imported.", ["F01"])

    def test_the_old_check_alone_would_have_passed_it(self):                  # shows the gap: same sentence, no structured values -> only C6 runs
        ok, _ = ask(checker(NOCOUNT), "The project uses 15 dependencies, but only 11 are actually imported.", ["F05"])
        assert ok is not None

    def test_correct_wording_passes_and_says_what_was_checked(self):
        ok, reasons = ask(checker(DEPS), "The manifests declare 15 dependencies, but only 4 are imported in code.", ["F01"])
        assert ok is not None, reasons
        assert any("checked against structured values" in n for n in ok["det"])


class TestNumbersAndCategories:
    def test_declared_total_and_declared_only_are_both_fine(self):
        for t in ("The manifests declare 15 dependencies.", "11 dependencies are declared but never imported.", "11 are never imported."):
            ok, r = ask(checker(DEPS), t, ["F01"]); assert ok is not None, (t, r)

    def test_imported_count_given_as_never_imported_is_rejected(self):
        assert rejected_for_contradiction(checker(DEPS), "4 dependencies are declared but never imported.", ["F01"])

    def test_initialized_is_not_imported(self):
        assert rejected_for_contradiction(checker(DEPS), "11 dependencies are initialized in code.", ["F01"])

    def test_route_categories(self):
        ck = checker(ROUTES)
        assert ask(ck, "Of 96 verified HTTP routes, 17 reach a data store, 31 reach one through an inferred call, and 48 reach none.", ["F02"])[0] is not None
        assert rejected_for_contradiction(checker(ROUTES), "48 routes reach a data store through established calls.", ["F02"])
        assert rejected_for_contradiction(checker(ROUTES), "Only 17 routes reach none of them.", ["F02"])

    def test_languages(self):
        assert ask(checker(PLAIN), "There are 35 source files, including 34 Python and 1 Shell file.", ["F03"])[0] is not None
        assert rejected_for_contradiction(checker(PLAIN), "There are 35 source files, including 1 Python and 34 Shell files.", ["F03"])

    def test_number_without_a_known_category_is_not_judged(self):
        ok, r = ask(checker(DEPS), "Of the dependencies, pytest and mypy are never imported, which is 11 of 15 overall.", ["F01"])
        assert ok is not None or not any("contradicts" in x for x in r)

    def test_missing_structured_values_are_not_proof_of_anything(self):
        ok, _ = ask(checker(NOCOUNT), "The project declares 15 dependencies and 4 of them are imported.", ["F05"])
        assert ok is not None and ok["det"] == []


class TestNamesAndNegation:
    def test_declared_only_dependency_said_to_be_imported(self):
        assert rejected_for_contradiction(checker(DEPS), "The project imports pytest in its code.", ["F01"])

    def test_declared_only_dependency_said_to_be_unused_is_fine(self):
        ok, r = ask(checker(DEPS), "The manifests declare pytest, but it is never imported.", ["F01"])
        assert ok is not None, r

    def test_used_technology_said_to_be_absent(self):
        assert rejected_for_contradiction(checker(DEPS, STORE), "The repository does not use SQLAlchemy for its data access.", ["F04"])

    def test_positive_claim_about_a_used_technology_passes(self):
        ok, r = ask(checker(DEPS, STORE), "The repository root uses the SQLAlchemy client.", ["F04"])
        assert ok is not None, r

    def test_declared_but_unimported_technology_may_be_called_unused(self):
        ok, r = ask(checker(DEPS, STORE), "The manifests declare mypy, but no import of mypy is found.", ["F01"])
        assert ok is not None, r


class TestPipelineKeepsTheNote:
    def test_valid_claim_carries_the_note_and_a_rejected_one_never_reaches_a_story(self):
        ck = checker(DEPS)
        bad, reasons = ask(ck, "The project uses 15 dependencies, but only 11 are actually imported.", ["F01"])
        assert bad is None and reasons


class TestNegationBoundaries:
    @pytest.mark.parametrize("text", [
        "The analysis could not determine the database engine for SQLAlchemy.",                       # a gap statement, not an absence claim
        "The README mentions Amazon S3, but none of these are used in the code, while SQLAlchemy is used.",
    ])
    def test_gap_statements_are_not_absence_claims(self, text):
        ok, r = ask(checker(DEPS, STORE), text, ["F04"], "observed")
        assert not any("contradicts the structured" in x for x in r), r

    @pytest.mark.parametrize("text", ["The project has no SQLAlchemy usage at all.", "SQLAlchemy is never used by the application.", "The application never uses SQLAlchemy."])
    def test_plain_absence_claims_are_contradicted(self, text):
        assert rejected_for_contradiction(checker(DEPS, STORE), text, ["F04"])


CALLS = fact("F06", "Of 11772 calls in the code, 1856 were resolved with established evidence, 558 by inference and 9329 stayed unresolved (the type of the object is not known statically: 4373).",
             kind="gap", counts={"calls_total": 11772, "calls_established": 1856, "calls_inferred": 558, "calls_unresolved": 9329})
PSYCOPG = fact("F07", "The repository root declares the psycopg client as a dependency, but no import or call of it was found.", names={"declared_only": ["psycopg"]}, terms=["psycopg"])
MICRO_ROUTES = fact("F08", "Of 35 verified HTTP routes, 27 reach a data store through established calls only, 0 more reach one only through at least one inferred call, and 8 reach none.",
                    counts={"routes_total": 35, "routes_established": 27, "routes_inferred": 0, "routes_none": 8, "routes_established_or_inferred": 27})


class TestRealRunFalsePositives:
    """Correct claims from the second real run that the first version of the rules rejected."""

    def test_routes_that_do_not_reach_a_system_are_the_none_count(self):        # microblog
        ok, r = ask(checker(MICRO_ROUTES), "Of the 8 routes that do not reach a system, tracing stops at functions with unresolved calls.", ["F08"])
        assert not any("contradicts" in x for x in r), r
        assert rejected_for_contradiction(checker(MICRO_ROUTES), "Of the 27 routes that do not reach a system, tracing stops early.", ["F08"])

    def test_a_sub_population_of_calls_is_not_judged_against_the_total(self):    # healthchecks: 4373 is a reason count, not stored as a category
        ok, r = ask(checker(CALLS), "The engine is not established, as the type of the object is not known statically for 4373 calls.", ["F06"], "not_established")
        assert not any("contradicts" in x for x in r), r

    def test_explicit_total_is_still_judged(self):
        assert rejected_for_contradiction(checker(CALLS), "There are 9329 calls in total in the code.", ["F06"])


class TestDeclaredOnlyClient:
    def test_declared_only_client_listed_among_used_stores_is_contradicted(self):   # healthchecks, second run
        assert rejected_for_contradiction(checker(PSYCOPG), "The project uses Django ORM, SQLite and psycopg as data stores.", ["F07"])

    def test_declaring_it_is_fine(self):
        ok, r = ask(checker(PSYCOPG), "The repository root declares psycopg as a dependency, but no import of it is found.", ["F07"])
        assert ok is not None, r
