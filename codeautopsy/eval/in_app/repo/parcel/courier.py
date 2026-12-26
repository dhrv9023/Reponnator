"""The courier's booking service."""

import requests

from parcel.settings import BOOKING_ATTEMPTS


class BookingError(Exception):
    """The courier did not take the order."""


class CourierClient:
    def __init__(self, base_url, session=None):
        self.base_url = base_url
        self.session = session or requests.Session()

    def book(self, parcel, attempts=BOOKING_ATTEMPTS):
        last = None
        for _ in range(attempts):
            try:
                answer = self.session.post(f"{self.base_url}/orders", json=parcel, timeout=5)
            except requests.ConnectionError as exc:
                last = exc
                continue
            if answer.status_code == 409:
                return answer.json()["existing_reference"]
            if answer.status_code >= 400:
                raise BookingError(f"refused with {answer.status_code}")
            return answer.json()["reference"]
        raise BookingError("courier not reachable") from last

    def cancel(self, reference):
        answer = self.session.delete(f"{self.base_url}/orders/{reference}", timeout=5)
        if answer.status_code == 409:
            return False
        answer.raise_for_status()
        return True
