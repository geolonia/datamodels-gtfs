"""trips.txt → Trip (models/transit/Trip in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import language_property, ordered
from .calendar import check_files
from .context import Context

TYPE = "Trip"
FILE = "trips.txt"
TABLE = "trips"

KINDS = {
    "tripId": "Property",
    "route": "Relationship",
    "serviceId": "Property",
    "tripHeadsign": "LanguageProperty",
    "tripShortName": "LanguageProperty",
    "directionId": "Property",
    "blockId": "Property",
    "shape": "Relationship",
    "wheelchairAccessible": "Property",
    "bikesAllowed": "Property",
    "carsAllowed": "Property",
    "jpTripDesc": "LanguageProperty",
    "jpTripDescSymbol": "Property",
    "jpPatternId": "Property",
}

LANGUAGE = {"tripHeadsign": "trip_headsign", "tripShortName": "trip_short_name", "jpTripDesc": "jp_trip_desc"}
TEXT = {"blockId": ("block_id", None), "jpTripDescSymbol": ("jp_trip_desc_symbol", None),
        "jpPatternId": ("jp_pattern_id", None)}
# Empty is 0 (no information) in GTFS-JP; an empty cell is left out, as for Agency.cemvSupport.
INTEGERS = (
    ("directionId", "direction_id", (0, 1)),
    ("wheelchairAccessible", "wheelchair_accessible", (0, 1, 2)),
    ("bikesAllowed", "bikes_allowed", (0, 1, 2)),
    ("carsAllowed", "cars_allowed", (0, 1, 2)),
)
# continuous_pickup / continuous_drop_off values with continuous stopping (1 or empty is none).
CONTINUOUS = ("0", "2", "3")


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):
        ctx.missing_file(FILE)
        return
    has_calendar = check_files(ctx)  # once for the feed, not for each trip
    services = ctx.table_ids("calendar.txt", "service_id") | ctx.table_ids("calendar_dates.txt", "service_id")
    continuous_routes = _continuous_routes(ctx)
    continuous_trips = _continuous_trips(ctx)
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        trip_id = row.get("trip_id")
        if trip_id is None:
            ctx.problem(row, "trip_id", "no-id", "no trip_id; the row is skipped",
                        "trip_id がないため、この行は使いません")
            continue
        if not ctx.unique(seen, trip_id, row, "trip_id"):
            continue
        ctx.require(row, "route_id", "service_id")
        entity: dict = {"id": ctx.id(TYPE, trip_id), "type": TYPE, "tripId": trip_id}
        route = ctx.ref(row, "route_id", "Route", "routes.txt", "route_id")
        if route is not None:
            entity["route"] = route
        service_id = row.get("service_id")
        if service_id is not None:
            entity["serviceId"] = service_id
            if has_calendar and service_id not in services:
                ctx.problem(row, "service_id", "ref-missing",
                            f"service_id {service_id!r} is in neither calendar.txt nor calendar_dates.txt",
                            f"service_id {service_id!r} は calendar.txt にも calendar_dates.txt にもありません")
        for attr, column in LANGUAGE.items():
            value = ctx.language_map(TABLE, column, row, record_id=trip_id)
            if value:
                entity[attr] = language_property(value)
        ctx.copy(entity, row, TEXT)
        for attr, column, allowed in INTEGERS:
            value = ctx.integer(row, column, allowed=allowed)
            if value is not None:
                entity[attr] = value
        shape = ctx.ref(row, "shape_id", "Shape", "shapes.txt", "shape_id")
        if shape is not None:
            entity["shape"] = shape
        elif row.get("route_id") in continuous_routes or trip_id in continuous_trips:
            ctx.problem(row, "shape_id", "required-missing",
                        "shape_id is required: the trip allows boarding or alighting anywhere "
                        "(continuous_pickup or continuous_drop_off in routes.txt or stop_times.txt)",
                        "フリー乗降（routes.txt か stop_times.txt の continuous_pickup か continuous_drop_off）"
                        "のある便のため、shape_id が必須です")
        yield ordered(entity, KINDS)


def _continuous_routes(ctx: Context) -> set[str]:
    """The route_ids whose routes.txt row allows continuous stopping."""
    return {row["route_id"] for row in ctx.feed.rows("routes.txt") if "route_id" in row
            and (row.get("continuous_pickup") in CONTINUOUS or row.get("continuous_drop_off") in CONTINUOUS)}


def _continuous_trips(ctx: Context) -> set[str]:
    """The trip_ids with continuous stopping on some stop_times.txt row.

    stop_times.txt is often the largest file, so it is read only when its header has the columns.
    Its own problems are reported when StopTime is converted.
    """
    columns = {"continuous_pickup", "continuous_drop_off"}
    if not columns & set(ctx.feed.header("stop_times.txt")):
        return set()
    return {row["trip_id"] for row in ctx.feed.rows("stop_times.txt") if "trip_id" in row
            and (row.get("continuous_pickup") in CONTINUOUS or row.get("continuous_drop_off") in CONTINUOUS)}
