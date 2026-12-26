"""A model that writes the sections as an object instead of a list still gets every claim checked."""

import pytest

from story.generate import _shape


CLAIM = {"text": "The README says so.", "type": "documented", "facts": ["F01"]}


def normalised(sections):
    obj = {"sections": sections}
    _shape(obj)
    return obj["sections"]


def test_the_requested_list_is_unchanged():
    assert normalised([{"id": "mission", "claims": [CLAIM]}]) == [{"id": "mission", "claims": [CLAIM]}]


@pytest.mark.parametrize("keyed", [{"mission": [CLAIM]}, {"mission": {"claims": [CLAIM]}}])
def test_keyed_layouts_become_the_list(keyed):
    assert normalised(keyed) == [{"id": "mission", "claims": [CLAIM]}]


@pytest.mark.parametrize("bad", [{}, [], "text", {"mission": "not claims"}, {"mission": {"text": "no claims key"}}, None])
def test_anything_else_is_still_rejected(bad):
    with pytest.raises(ValueError):
        normalised(bad)
