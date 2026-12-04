"""feed_info.txt → FeedInfo (models/transit/FeedInfo in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ids import feed_id
from ..ngsi import language_property, ordered
from .context import Context

TYPE = "FeedInfo"
FILE = "feed_info.txt"
TABLE = "feed_info"

KINDS = {
    "feedKey": "Property",
    "feedPublisherName": "LanguageProperty",
    "feedPublisherUrl": "Property",
    "feedLang": "Property",
    "defaultLang": "Property",
    "feedStartDate": "Property",
    "feedEndDate": "Property",
    "feedVersion": "Property",
    "feedContactEmail": "Property",
    "feedContactUrl": "Property",
}
# Properties with format date or date-time in the schema: typed in normalized form (catalog guide).
DATES = {"feedStartDate": "Date", "feedEndDate": "Date"}

# Attribute ← (column, format checked at conversion; see Context.copy).
TEXT = {
    "feedPublisherUrl": ("feed_publisher_url", "uri"),
    "feedLang": ("feed_lang", "language"),
    "defaultLang": ("default_lang", "language"),
    "feedVersion": ("feed_version", None),
    "feedContactEmail": ("feed_contact_email", "email"),
    "feedContactUrl": ("feed_contact_url", "uri"),
}

# GTFS-JP requires these (the international reference only recommends the dates and the version).
REQUIRED = ("feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date",
            "feed_version")


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    first = None
    for row in ctx.feed.rows(FILE, ctx.problems):
        if first is not None:
            ctx.problem(row, None, "feed-info-rows",
                        f"feed_info.txt has one row; this one is skipped (the first is on line {first.line})",
                        f"feed_info.txt の行は 1 つです。この行は使いません（1 つ目は {first.line} 行目）")
            continue
        first = row
    if first is None:
        ctx.missing_file(FILE)  # required by GTFS-JP
        return
    row = first
    ctx.require(row, *REQUIRED)
    # The id is urn:ngsi-ld:FeedInfo:<feedKey>, with no GTFS id (geolonia/datamodels#358).
    entity: dict = {"id": feed_id(ctx.feed_key), "type": TYPE, "feedKey": ctx.feed_key}
    name = ctx.language_map(TABLE, "feed_publisher_name", row)
    if name:
        entity["feedPublisherName"] = language_property(name)
    ctx.copy(entity, row, TEXT)
    for attr, column in (("feedStartDate", "feed_start_date"), ("feedEndDate", "feed_end_date")):
        value = ctx.date(row, column)
        if value is not None:
            entity[attr] = value
    yield ordered(entity, KINDS)

