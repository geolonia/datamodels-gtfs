"""routes.txt → Route (models/transit/Route in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import language_property, ordered
from .context import Context

TYPE = "Route"
FILE = "routes.txt"
TABLE = "routes"

KINDS = {
    "routeId": "Property",
    "agency": "Relationship",
    "routeShortName": "LanguageProperty",
    "routeLongName": "LanguageProperty",
    "routeDesc": "LanguageProperty",
    "routeType": "Property",
    "url": "Property",
    "routeColor": "Property",
    "routeTextColor": "Property",
    "routeSortOrder": "Property",
    "continuousPickup": "Property",
    "continuousDropOff": "Property",
    "cemvSupport": "Property",
    "jpParentRouteId": "Property",
}

LANGUAGE = {"routeShortName": "route_short_name", "routeLongName": "route_long_name", "routeDesc": "route_desc"}
# Attribute ← (column, format checked at conversion; see Context.copy).
TEXT = {
    "url": ("route_url", "uri"),
    "routeColor": ("route_color", "colour"),
    "routeTextColor": ("route_text_color", "colour"),
    "jpParentRouteId": ("jp_parent_route_id", None),
}
INTEGERS = (
    ("routeType", "route_type", (0, 1, 2, 3, 4, 5, 6, 7, 11, 12)),
    ("continuousPickup", "continuous_pickup", (0, 1, 2, 3)),
    ("continuousDropOff", "continuous_drop_off", (0, 1, 2, 3)),
    ("cemvSupport", "cemv_support", (0, 1, 2)),
)


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):
        ctx.missing_file(FILE)
        return
    agencies = ctx.table_ids("agency.txt", "agency_id")
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        route_id = row.get("route_id")
        if route_id is None:
            ctx.problem(row, "route_id", "no-id", "no route_id; the row is skipped",
                        "route_id がないため、この行は使いません")
            continue
        if not ctx.unique(seen, route_id, row, "route_id"):
            continue
        entity: dict = {"id": ctx.id(TYPE, route_id), "type": TYPE, "routeId": route_id}

        agency = ctx.ref(row, "agency_id", "Agency", "agency.txt", "agency_id")
        if agency is None:
            if len(agencies) == 1:
                (only,) = agencies
                filled = ctx.default(row, "agency_id", only, "a feed with one agency may leave it empty",
                                     "事業者が 1 つのフィードでは空にできます")
                if filled is not None:
                    agency = ctx.id("Agency", filled)
            else:
                ctx.require(row, "agency_id")
        if agency is not None:
            entity["agency"] = agency

        for attr, column in LANGUAGE.items():
            value = ctx.language_map(TABLE, column, row, record_id=route_id)
            if value:
                entity[attr] = language_property(value)
        if "routeShortName" not in entity and "routeLongName" not in entity:
            ctx.problem(row, "route_long_name", "required-missing",
                        "route_short_name or route_long_name is required",
                        "route_short_name か route_long_name のどちらかが必須です")

        ctx.copy(entity, row, TEXT)
        # GTFS-JP: route_color and route_text_color come together; internationally both default to
        # white (route_color FFFFFF) and black (route_text_color 000000). A colour that is set but not
        # valid was reported by copy() and is not replaced by a default.
        for attr, column, other, value in (("routeTextColor", "route_text_color", "routeColor", "000000"),
                                           ("routeColor", "route_color", "routeTextColor", "FFFFFF")):
            if other in entity and row.get(column) is None:
                filled = ctx.default(row, column, value, f"{column} defaults to {value}",
                                     f"{column} の既定は {value}")
                if filled is not None:
                    entity[attr] = filled

        for attr, column, allowed in INTEGERS:
            value = ctx.integer(row, column, allowed=allowed)
            if value is not None:
                entity[attr] = value
        if "routeType" not in entity and row.get("route_type") is None:
            ctx.require(row, "route_type")
        sort_order = ctx.integer(row, "route_sort_order", minimum=0)
        if sort_order is not None:
            entity["routeSortOrder"] = sort_order
        yield ordered(entity, KINDS)
