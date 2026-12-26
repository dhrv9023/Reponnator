import pytest

from parcel.pricing import TooHeavy, quote


def test_express_costs_extra():
    assert quote(500, express=True)["price"] == 10.70


def test_gold_is_express_for_free():
    assert quote(500, tier="gold") == {"price": 4.20, "express": True}


def test_too_heavy():
    with pytest.raises(TooHeavy):
        quote(20_001)
