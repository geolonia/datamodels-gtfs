"""agency.txt → Agency (models/transit/Agency in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import language_property
from .context import Context

TYPE = "Agency"
FILE = "agency.txt"
TABLE = "agency"

# NGSI-LD type of each attribute (x-ngsi in the schema).
KINDS = {
    "agencyId": "Property",
    "label": "LanguageProperty",
    "url": "Property",
    "agencyTimezone": "Property",
    "agencyLang": "Property",
    "telephone": "Property",
    "agencyFareUrl": "Property",
    "email": "Property",
    "cemvSupport": "Property",
}

# Attribute ← (column, format checked at conversion; see Context.copy), for the columns copied as
# text (mapping/gtfs-jp-v4.yaml).
TEXT = {
    "url": ("agency_url", "uri"),
    "agencyTimezone": ("agency_timezone", "timezone"),
    "agencyLang": ("agency_lang", "language"),
    "telephone": ("agency_phone", "telephone"),
    "agencyFareUrl": ("agency_fare_url", "uri"),
    "email": ("agency_email", "email"),
}


# Columns GTFS-JP requires besides agency_id (required in the schema too); the entity is still
# written, so `validate` and the error together show what the feed must fix.
REQUIRED = ("agency_name", "agency_url", "agency_timezone", "agency_lang")


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):
        ctx.missing_file(FILE)
        return
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        agency_id = row.get("agency_id")
        if agency_id is None:
            # GTFS allows no agency_id when the feed has one agency; GTFS-JP and the catalog require it.
            ctx.problem(row, "agency_id", "agency-no-id",
                        "no agency_id: GTFS-JP requires it, and the entity id is made from it; "
                        "the row is skipped",
                        "agency_id がありません。GTFS-JP では必須で、エンティティの id もこれから作るため、"
                        "この行は使いません")
            continue
        if not ctx.unique(seen, agency_id, row, "agency_id"):
            continue
        ctx.require(row, *REQUIRED)
        entity: dict = {"id": ctx.id(TYPE, agency_id), "type": TYPE, "agencyId": agency_id}
        label = ctx.language_map(TABLE, "agency_name", row, record_id=agency_id)
        if label:
            entity["label"] = language_property(label)
        ctx.copy(entity, row, TEXT)
        cemv = ctx.integer(row, "cemv_support", allowed=(0, 1, 2))
        if cemv is not None:
            entity["cemvSupport"] = cemv
        yield entity
