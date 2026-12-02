"""frequencies.txt → Frequency (models/transit/Frequency in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context

TYPE = "Frequency"
FILE = "frequencies.txt"

KINDS = {"trip": "Relationship", "startTime": "Property", "endTime": "Property", "headwaySecs": "Property",
         "exactTimes": "Property"}


def convert(ctx: Context) -> Iterator[dict]:
    if not ctx.feed.has(FILE):  # optional
        return
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "trip_id", "start_time", "end_time", "headway_secs")
        trip_id = row.get("trip_id")
        start = ctx.time(row, "start_time")
        if trip_id is None or start is None:
            continue  # the id is made from both; reported above
        if not ctx.unique(seen, f"{trip_id} {start}", row, "trip_id and start_time"):
            continue
        # The id is urn:ngsi-ld:Frequency:<feedKey>:<trip_id>:<start_time without colons> (notes.yaml).
        entity: dict = {"id": ctx.id(TYPE, trip_id, start.replace(":", "")), "type": TYPE,
                        "trip": ctx.ref(row, "trip_id", "Trip", "trips.txt", "trip_id"), "startTime": start}
        end = ctx.time(row, "end_time")
        if end is not None:
            entity["endTime"] = end
            if end <= start:  # same width, so text order is time order
                ctx.problem(row, "end_time", "out-of-range", f"end_time {end} is not after start_time {start}",
                            f"end_time {end} が start_time {start} より後ではありません")
        headway = ctx.integer(row, "headway_secs", minimum=1)
        if headway is not None:
            entity["headwaySecs"] = headway
        exact = ctx.integer(row, "exact_times", allowed=(0, 1))
        if exact is not None:
            entity["exactTimes"] = exact
        yield ordered(entity, KINDS)
