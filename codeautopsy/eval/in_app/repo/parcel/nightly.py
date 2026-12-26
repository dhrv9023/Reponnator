"""Jobs that run once a night."""

import time

from parcel.courier import BookingError
from parcel.settings import CLAIM_KEEP_DAYS, OUTBOX_MAX_TRIES


def sweep_claims(claims, now=None):
    """Remove old claims."""
    limit = (now or time.time()) - CLAIM_KEEP_DAYS * 86_400
    removed = 0
    for parcel_id, claim, stored in claims.everything():
        if claim["status"] != "closed" or stored > limit:
            continue
        claims.remove(parcel_id)
        removed += 1
    return removed


def flush_outbox(outbox, shelf, courier):
    """Offer the courier again what was not booked during the day."""
    for parcel_id, tries in outbox.waiting():
        parcel = shelf.load(parcel_id)
        try:
            parcel["reference"] = courier.book(parcel, attempts=1)
        except BookingError:
            if tries + 1 >= OUTBOX_MAX_TRIES:
                parcel["status"] = "stuck"
                shelf.save(parcel_id, parcel)
                outbox.drop(parcel_id)
            else:
                outbox.put(parcel_id, tries + 1)
            continue
        shelf.save(parcel_id, parcel)
        outbox.drop(parcel_id)
