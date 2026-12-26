"""HTTP routes."""

import uuid

from flask import Blueprint, current_app, jsonify, request

from parcel.claims import ClaimError, open_claim
from parcel.courier import BookingError
from parcel.pricing import TooHeavy, quote
from parcel.storage import UnknownParcel

bp = Blueprint("parcels", __name__)


def read_parcel(body):
    parcel = {
        "weight_g": int(body["weight_g"]),
        "declared_value": float(body.get("declared_value", 0)),
        "tier": body.get("tier", "basic"),
        "insured": body.get("insured", True),
        "express": body.get("express"),
    }
    if parcel["declared_value"] < 0:
        raise ValueError("declared_value")
    return parcel


@bp.post("/parcels")
def create_parcel():
    try:
        parcel = read_parcel(request.get_json())
        parcel.update(quote(**parcel))
    except TooHeavy:
        return jsonify(error="too_heavy"), 413
    except (KeyError, ValueError) as exc:
        return jsonify(error=f"bad field {exc}"), 422
    parcel_id = uuid.uuid4().hex
    app = current_app.extensions["parcel"]
    try:
        parcel["reference"] = app.courier.book(parcel)
        status = 201
    except BookingError:
        app.outbox.put(parcel_id)
        status = 202
    app.shelf.save(parcel_id, parcel)
    return jsonify(id=parcel_id, price=parcel["price"]), status


@bp.post("/parcels/<parcel_id>/claim")
def create_claim(parcel_id):
    app = current_app.extensions["parcel"]
    try:
        claim = open_claim(app.shelf, app.claims, parcel_id, request.get_json()["text"])
    except UnknownParcel:
        return jsonify(error="unknown_parcel"), 404
    except ClaimError as exc:
        return jsonify(error=exc.reason), 410 if exc.reason == "window_closed" else 409
    return jsonify(claim), 200
