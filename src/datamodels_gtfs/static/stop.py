"""stops.txt → Stop (models/transit/Stop in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import language_property, ordered
from .context import Context

TYPE = "Stop"
FILE = "stops.txt"
TABLE = "stops"

KINDS = {
    "stopId": "Property",
    "stopCode": "Property",
    "label": "LanguageProperty",
    "ttsStopName": "Property",
    "stopDesc": "LanguageProperty",
    "location": "GeoProperty",
    "zoneId": "Property",
    "url": "Property",
    "locationType": "Property",
    "parentStation": "Relationship",
    "stopTimezone": "Property",
    "wheelchairBoarding": "Property",
    "platformCode": "Property",
    "stopAccess": "Property",
}

# Attribute ← (column, format checked at conversion; see Context.copy).
TEXT = {
    "stopCode": ("stop_code", None),
    "ttsStopName": ("tts_stop_name", None),
    "zoneId": ("zone_id", None),
    "url": ("stop_url", "uri"),
    "stopTimezone": ("stop_timezone", "timezone"),
    "platformCode": ("platform_code", None),
}


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):
        ctx.missing_file(FILE)
        return
    seen: dict[str, int] = {}
    # GTFS-JP v4 writes the values of location_type as "0 or empty: a platform or pole", so an
    # empty cell is a valid 0, with or without --strict; only a missing column is a problem (#25).
    has_location_type = "location_type" in ctx.feed.header(FILE)
    for row in ctx.feed.rows(FILE, ctx.problems):
        stop_id = row.get("stop_id")
        if stop_id is None:
            ctx.problem(row, "stop_id", "no-id", "no stop_id; the row is skipped",
                        "stop_id がないため、この行は使いません")
            continue
        if not ctx.unique(seen, stop_id, row, "stop_id"):
            continue
        entity: dict = {"id": ctx.id(TYPE, stop_id), "type": TYPE, "stopId": stop_id}

        location_type = ctx.integer(row, "location_type", allowed=(0, 1, 2, 3, 4))
        if location_type is None and row.get("location_type") is None:
            if has_location_type:
                location_type = 0
            else:
                location_type = ctx.default(row, "location_type", 0,
                                            "a missing location_type column means every stop is a platform",
                                            "location_type の列が無いと、すべての停留所が乗り場になります")
        if location_type is not None:
            entity["locationType"] = location_type

        label = ctx.language_map(TABLE, "stop_name", row, record_id=stop_id)
        if label:
            entity["label"] = language_property(label)
            if "ja-Hrkt" not in label:
                ctx.problem(row, "stop_name", "reading-missing",
                            "translations.txt has no kana reading (ja-Hrkt) of stop_name, which GTFS-JP requires",
                            "translations.txt に stop_name の読み（ja-Hrkt）がありません。GTFS-JP では必須です")
        desc = ctx.language_map(TABLE, "stop_desc", row, record_id=stop_id)
        if desc:
            entity["stopDesc"] = language_property(desc)
        ctx.copy(entity, row, TEXT)

        location = _location(ctx, row)
        if location is not None:
            entity["location"] = location
        parent = ctx.ref(row, "parent_station", TYPE, FILE, "stop_id")
        if parent is not None and row.get("parent_station") == stop_id:
            ctx.problem(row, "parent_station", "not-allowed", "a stop cannot be its own parent_station",
                        "parent_station に自分自身は書けません")
            parent = None
        if parent is not None:
            entity["parentStation"] = parent
        for attr, column, allowed in (("wheelchairBoarding", "wheelchair_boarding", (0, 1, 2)),
                                      ("stopAccess", "stop_access", (0, 1))):
            value = ctx.integer(row, column, allowed=allowed)
            if value is not None:
                entity[attr] = value

        _check_location_type(ctx, row, entity)
        yield ordered(entity, KINDS)


def _location(ctx: Context, row) -> dict | None:
    """A GeoJSON Point from stop_lon and stop_lat; one without the other is a problem."""
    lat = ctx.number(row, "stop_lat", -90, 90)
    lon = ctx.number(row, "stop_lon", -180, 180)
    if lat is None or lon is None:
        for column in ("stop_lat", "stop_lon"):
            other = "stop_lon" if column == "stop_lat" else "stop_lat"
            if row.get(column) is None and row.get(other) is not None:
                ctx.problem(row, column, "required-missing", f"{other} is set but {column} is empty",
                            f"{other} がありますが、{column} が空です")
        return None
    return {"type": "Point", "coordinates": [lon, lat]}


def _check_location_type(ctx: Context, row, entity: dict) -> None:
    """The rules of the schema that depend on locationType, reported at conversion with the row's line."""
    kind = entity.get("locationType")
    if kind in (0, 1, 2):
        # A location with only one of the coordinates was reported by _location.
        for attr, column, columns in (("label", "stop_name", ("stop_name",)),
                                      ("location", "stop_lat", ("stop_lat", "stop_lon"))):
            if attr not in entity and all(row.get(c) is None for c in columns):
                ctx.problem(row, column, "required-missing",
                            f"{column} is required for location_type {kind}",
                            f"location_type {kind} では {column} が必須です")
    if kind in (2, 3, 4) and "parentStation" not in entity:
        ctx.problem(row, "parent_station", "required-missing",
                    f"parent_station is required for location_type {kind}",
                    f"location_type {kind} では parent_station が必須です")
    if kind == 1 and "parentStation" in entity:
        ctx.problem(row, "parent_station", "not-allowed", "a station (location_type 1) has no parent_station",
                    "駅（location_type 1）には parent_station を書きません")
    if kind in (1, 2, 3, 4):
        for attr, column in (("zoneId", "zone_id"), ("stopAccess", "stop_access")):
            if attr in entity:
                ctx.problem(row, column, "not-allowed", f"{column} is only for location_type 0",
                            f"{column} は location_type 0 だけに書きます")
    if "stopAccess" in entity and "parentStation" not in entity:
        ctx.problem(row, "stop_access", "not-allowed", "stop_access needs a parent_station",
                    "stop_access には parent_station が要ります")
