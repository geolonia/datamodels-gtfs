"""fare_rules.txt → FareRule (models/transit/FareRule in geolonia/datamodels).

fare_rules.txt has no id column. The id is urn:ngsi-ld:FareRule:<feedKey>:<hash>, where the hash is the
first 16 hex digits of the SHA-256 of fare_id, route_id, origin_id, destination_id and contains_id as in
the file (empty ones as empty strings), joined with U+001F, as UTF-8 (notes.yaml).
"""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context
from .transfer import key_hash

TYPE = "FareRule"
FILE = "fare_rules.txt"

KINDS = {
    "fare": "Relationship",
    "route": "Relationship",
    "originId": "Property",
    "destinationId": "Property",
    "containsId": "Property",
}

# The primary key, in the order the id's hash joins it.
KEY = ("fare_id", "route_id", "origin_id", "destination_id", "contains_id")
ZONES = (("originId", "origin_id"), ("destinationId", "destination_id"), ("containsId", "contains_id"))


def convert(ctx: Context) -> Iterator[dict]:
    if not ctx.feed.has(FILE):  # needed only when the fares differ by route or zone
        return
    zones = ctx.table_ids("stops.txt", "zone_id") if ctx.feed.has("stops.txt") else None
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "fare_id")
        if row.get("fare_id") is None:
            continue  # the fare is the point of the row; reported above
        # Duplicates are found by the id itself (see Transfer).
        digest = key_hash(tuple(row.get(column) or "" for column in KEY))
        if not ctx.unique(seen, digest, row, "the hash of " + ", ".join(KEY)):
            continue
        entity: dict = {"id": ctx.id(TYPE, digest), "type": TYPE,
                        "fare": ctx.ref(row, "fare_id", "FareAttribute", "fare_attributes.txt", "fare_id")}
        route = ctx.ref(row, "route_id", "Route", "routes.txt", "route_id")
        if route is not None:
            entity["route"] = route
        for attr, column in ZONES:
            zone = row.get(column)
            if zone is None:
                continue
            entity[attr] = zone
            if zones is None:
                if ctx.once(f"zones:{column}"):
                    ctx.problem(row, column, "ref-missing",
                                f"{column} refers to the zone_id values of stops.txt, which is not in the feed "
                                "(said once)", f"{column} は stops.txt の zone_id を参照しますが、"
                                "stops.txt がフィードにありません（1 回だけ報告）")
            elif zone not in zones:
                ctx.problem(row, column, "ref-missing", f"{column} {zone!r} is not a zone_id in stops.txt",
                            f"{column} {zone!r} は stops.txt の zone_id にありません")
        yield ordered(entity, KINDS)
