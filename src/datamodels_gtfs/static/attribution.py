"""attributions.txt → Attribution (models/transit/Attribution in geolonia/datamodels).

The id is urn:ngsi-ld:Attribution:<feedKey>:<attribution_id>. A row without attribution_id uses the first
16 hex digits of the SHA-256 of agency_id, route_id, trip_id, organization_name, is_producer, is_operator,
is_authority, attribution_url, attribution_email and attribution_phone as in the file (empty ones as empty
strings), joined with U+001F, as UTF-8 (notes.yaml).
"""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import language_property, ordered
from .context import Context
from .transfer import key_hash

TYPE = "Attribution"
FILE = "attributions.txt"
TABLE = "attributions"

KINDS = {
    "attributionId": "Property",
    "agency": "Relationship",
    "route": "Relationship",
    "trip": "Relationship",
    "label": "LanguageProperty",
    "isProducer": "Property",
    "isOperator": "Property",
    "isAuthority": "Property",
    "url": "Property",
    "email": "Property",
    "telephone": "Property",
}

# The columns the id's hash joins, in this order, for a row without attribution_id.
HASHED = ("agency_id", "route_id", "trip_id", "organization_name", "is_producer", "is_operator", "is_authority",
          "attribution_url", "attribution_email", "attribution_phone")

# At most one of these: an organisation is attributed for one agency, route or trip, or the whole feed.
SCOPES = (
    ("agency", "agency_id", "Agency", "agency.txt"),
    ("route", "route_id", "Route", "routes.txt"),
    ("trip", "trip_id", "Trip", "trips.txt"),
)
ROLES = (("isProducer", "is_producer"), ("isOperator", "is_operator"), ("isAuthority", "is_authority"))
TEXT = {"url": ("attribution_url", "uri"), "email": ("attribution_email", "email"),
        "telephone": ("attribution_phone", "telephone")}


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):  # optional
        return
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "organization_name")
        attribution_id = row.get("attribution_id")
        gtfs_id = attribution_id or key_hash(tuple(row.get(column) or "" for column in HASHED))
        if not ctx.unique(seen, gtfs_id, row, "attribution_id" if attribution_id else ", ".join(HASHED),
                          hashed=attribution_id is None):
            continue
        entity: dict = {"id": ctx.id(TYPE, gtfs_id), "type": TYPE}
        if attribution_id is not None:
            entity["attributionId"] = attribution_id

        scope = None
        for attr, column, entity_type, file in SCOPES:
            if row.get(column) is None:
                continue
            if scope is not None:
                ctx.problem(row, column, "not-allowed",
                            f"{column} is given together with {scope}; an organisation is attributed for one "
                            f"agency, route or trip, so {column} is left out",
                            f"{column} が {scope} と一緒に指定されています。事業者、路線、便のどれか 1 つに"
                            f"しか指定できないため、{column} は書きません")
                continue
            scope = column
            entity[attr] = ctx.ref(row, column, entity_type, file, column)

        # Translations by record_id need the attribution_id; without it, by field_value only.
        label = ctx.language_map(TABLE, "organization_name", row, record_id=attribution_id)
        if label:
            entity["label"] = language_property(label)

        roles = {}
        for attr, column in ROLES:
            value = ctx.integer(row, column, allowed=(0, 1))
            if value is not None:
                roles[attr] = entity[attr] = value == 1
        if not any(roles.values()) and _roles_readable(row, roles):
            ctx.problem(row, "is_producer", "role-missing",
                        "none of is_producer, is_operator and is_authority is 1; GTFS-JP requires at least one",
                        "is_producer、is_operator、is_authority のどれも 1 ではありません。"
                        "GTFS-JP では少なくとも 1 つが必要です")
        ctx.copy(entity, row, TEXT)
        yield ordered(entity, KINDS)


def _roles_readable(row, roles: dict[str, bool]) -> bool:
    """True when each role cell is empty or was read: an invalid cell was already reported."""
    return all(row.get(column) is None or attr in roles for attr, column in ROLES)
