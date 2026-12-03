"""transfers.txt → Transfer (models/transit/Transfer in geolonia/datamodels).

transfers.txt has no id column. The id is urn:ngsi-ld:Transfer:<feedKey>:<hash>, where the hash is the
first 16 hex digits of the SHA-256 of from_stop_id, to_stop_id, from_trip_id, to_trip_id, from_route_id
and to_route_id as in the file (empty ones as empty strings), joined with U+001F, as UTF-8 (notes.yaml).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context

TYPE = "Transfer"
FILE = "transfers.txt"

KINDS = {
    "fromStop": "Relationship",
    "toStop": "Relationship",
    "fromRoute": "Relationship",
    "toRoute": "Relationship",
    "fromTrip": "Relationship",
    "toTrip": "Relationship",
    "transferType": "Property",
    "minTransferTime": "Property",
}

# The primary key, in the order the id's hash joins it.
KEY = ("from_stop_id", "to_stop_id", "from_trip_id", "to_trip_id", "from_route_id", "to_route_id")

REFS = (
    ("fromStop", "from_stop_id", "Stop", "stops.txt", "stop_id"),
    ("toStop", "to_stop_id", "Stop", "stops.txt", "stop_id"),
    ("fromRoute", "from_route_id", "Route", "routes.txt", "route_id"),
    ("toRoute", "to_route_id", "Route", "routes.txt", "route_id"),
    ("fromTrip", "from_trip_id", "Trip", "trips.txt", "trip_id"),
    ("toTrip", "to_trip_id", "Trip", "trips.txt", "trip_id"),
)


def key_hash(values: tuple[str, ...]) -> str:
    return hashlib.sha256("\x1f".join(values).encode("utf-8")).hexdigest()[:16]


def convert(ctx: Context) -> Iterator[dict]:
    if not ctx.feed.has(FILE):  # optional (recommended by GTFS-JP)
        return
    trip_routes: dict[str, str | None] = {}
    for trip in ctx.feed.rows("trips.txt"):
        if "trip_id" in trip:
            trip_routes.setdefault(trip["trip_id"], trip.get("route_id"))  # the first row, as for Trip
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        # Duplicates are found by the id itself: two different keys that join to the same text (a value
        # that contains U+001F) would otherwise give two entities with one id.
        digest = key_hash(tuple(row.get(column) or "" for column in KEY))
        if not ctx.unique(seen, digest, row, "the hash of " + ", ".join(KEY)):
            continue
        entity: dict = {"id": ctx.id(TYPE, digest), "type": TYPE}
        for attr, column, entity_type, file, id_column in REFS:
            target = ctx.ref(row, column, entity_type, file, id_column)
            if target is not None:
                entity[attr] = target

        kind = ctx.integer(row, "transfer_type", allowed=(0, 1, 2, 3, 4, 5))
        if kind is None and row.get("transfer_type") is None:
            kind = ctx.default(row, "transfer_type", 0, "empty is a recommended transfer point",
                               "空は推奨の乗継地点")
        if kind is not None:
            entity["transferType"] = kind
        seconds = ctx.integer(row, "min_transfer_time", minimum=0)
        if seconds is not None:
            entity["minTransferTime"] = seconds

        if kind in (1, 2, 3):
            _require_with(ctx, row, kind, "from_stop_id", "to_stop_id")
        if kind in (4, 5):
            _require_with(ctx, row, kind, "from_trip_id", "to_trip_id")
        if kind == 2:
            _require_with(ctx, row, kind, "min_transfer_time")
        _check_stops(ctx, row, kind)
        _check_trip_routes(ctx, row, trip_routes)
        yield ordered(entity, KINDS)


def _require_with(ctx: Context, row, kind: int, *columns: str) -> None:
    for column in columns:
        if row.get(column) is None:
            ctx.problem(row, column, "required-missing", f"{column} is required with transfer_type {kind}",
                        f"transfer_type {kind} では {column} が必須です")


def _check_stops(ctx: Context, row, kind: int | None) -> None:
    """A stop is a platform or a station (a station means all its platforms); 4 and 5 need a platform.

    Only the other valid location types (2 to 4) are reported here; a value that is not a whole number
    is reported once per stop (ctx.location_type).
    """
    for column in ("from_stop_id", "to_stop_id"):
        stop_id = row.get(column)
        location_type = ctx.location_type(row, column)
        if location_type is None:
            continue  # empty, reported as ref-missing, or not a whole number (reported once)
        if location_type in (2, 3, 4):
            ctx.problem(row, column, "not-allowed",
                        f"stop {stop_id!r} has location_type {location_type}; a transfer is between platforms "
                        "(0) or stations (1)",
                        f"停留所 {stop_id!r} の location_type は {location_type} です。"
                        "乗継は乗り場（0）か駅（1）の間です")
        elif location_type == 1 and kind in (4, 5):
            ctx.problem(row, column, "not-allowed",
                        f"stop {stop_id!r} is a station (location_type 1); transfer_type {kind} needs a platform",
                        f"停留所 {stop_id!r} は駅（location_type 1）です。transfer_type {kind} では乗り場を指定します")


def _check_trip_routes(ctx: Context, row, trip_routes: dict[str, str | None]) -> None:
    """A trip and a route on the same side of a transfer: the trip belongs to that route."""
    for side in ("from", "to"):
        trip_id, route_id = row.get(f"{side}_trip_id"), row.get(f"{side}_route_id")
        if trip_id is None or route_id is None or trip_id not in trip_routes:
            continue
        actual = trip_routes[trip_id]
        if actual is not None and actual != route_id:
            ctx.problem(row, f"{side}_route_id", "not-allowed",
                        f"trip {trip_id!r} belongs to route {actual!r}, not {route_id!r}",
                        f"便 {trip_id!r} は路線 {route_id!r} ではなく {actual!r} に属します")
