"""Damage claims."""

import time

from parcel.settings import CLAIM_WINDOW_DAYS

DAY = 86_400


class ClaimError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def open_claim(shelf, claims, parcel_id, text, now=None):
    parcel = shelf.load(parcel_id)
    if not parcel.get("delivered_at"):
        raise ClaimError("not_delivered")
    age = ((now or time.time()) - parcel["delivered_at"]) / DAY
    if age > CLAIM_WINDOW_DAYS and parcel.get("tier") != "gold":
        raise ClaimError("window_closed")
    earlier = claims.load(parcel_id)
    if earlier:
        return earlier
    claim = {"text": text, "status": "open", "refund": parcel["declared_value"] if parcel["insured"] else 0}
    claims.save(parcel_id, claim)
    return claim
