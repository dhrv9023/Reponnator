"""What a parcel costs."""

from parcel.settings import EXPRESS_FEE, INSURANCE_FREE_UP_TO, INSURANCE_RATE, MAX_WEIGHT_G


class TooHeavy(ValueError):
    pass


def base_price(weight_g):
    if weight_g > MAX_WEIGHT_G:
        raise TooHeavy(f"{weight_g} g")
    if weight_g <= 1_000:
        return 4.20
    return 4.20 + 0.9 * ((weight_g - 1) // 1_000)


def quote(weight_g, declared_value=0, tier="basic", express=None, insured=True):
    price = base_price(weight_g)
    if express is None:
        express = tier == "gold"
        surcharge = 0
    else:
        surcharge = EXPRESS_FEE if express else 0
    price += surcharge
    if insured and declared_value > INSURANCE_FREE_UP_TO:
        price += declared_value * INSURANCE_RATE
    return {"price": round(price, 2), "express": express}
