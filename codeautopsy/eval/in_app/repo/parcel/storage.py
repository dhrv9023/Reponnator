"""Parcels and claims, kept in SQLite."""

import json
import time


class UnknownParcel(KeyError):
    pass


class ShelfStore:
    def __init__(self, db):
        self.db = db

    def load(self, parcel_id):
        row = self.db.execute("SELECT body FROM parcels WHERE id = ?", (parcel_id,)).fetchone()
        if row is None:
            raise UnknownParcel(parcel_id)
        return json.loads(row[0])

    def save(self, parcel_id, parcel):
        self.db.execute("REPLACE INTO parcels VALUES (?, ?)", (parcel_id, json.dumps(parcel)))


class ClaimStore:
    def __init__(self, db):
        self.db = db

    def load(self, parcel_id):
        row = self.db.execute("SELECT body FROM claims WHERE parcel_id = ?", (parcel_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, parcel_id, claim):
        self.db.execute("REPLACE INTO claims VALUES (?, ?, ?)", (parcel_id, json.dumps(claim), time.time()))

    def remove(self, parcel_id):
        self.db.execute("DELETE FROM claims WHERE parcel_id = ?", (parcel_id,))

    def everything(self):
        return [(key, json.loads(body), stored) for key, body, stored in self.db.execute("SELECT * FROM claims")]


class Outbox:
    """Parcels the courier has not taken yet."""

    def __init__(self, db):
        self.db = db

    def put(self, parcel_id, tries=0):
        self.db.execute("REPLACE INTO outbox VALUES (?, ?)", (parcel_id, tries))

    def waiting(self):
        return self.db.execute("SELECT parcel_id, tries FROM outbox").fetchall()

    def drop(self, parcel_id):
        self.db.execute("DELETE FROM outbox WHERE parcel_id = ?", (parcel_id,))
