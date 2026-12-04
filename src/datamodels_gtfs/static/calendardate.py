"""calendar_dates.txt → CalendarDate (models/transit/CalendarDate in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import ordered
from .calendar import check_files
from .context import Context

TYPE = "CalendarDate"
FILE = "calendar_dates.txt"

KINDS = {"serviceId": "Property", "date": "Property", "exceptionType": "Property"}
# Properties with format date or date-time in the schema: typed in normalized form (catalog guide).
DATES = {"date": "Date"}


def convert(ctx: Context) -> Iterator[dict]:
    # Conditionally required; a feed with neither calendar file is reported once.
    if not ctx.feed.has(FILE):
        check_files(ctx)
        return
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "service_id", "date", "exception_type")
        service_id = row.get("service_id")
        date = ctx.date(row, "date")
        if service_id is None or date is None:
            continue  # the id is made from both; reported above
        # The id is urn:ngsi-ld:CalendarDate:<feedKey>:<service_id>:<date> (notes.yaml).
        if not ctx.unique(seen, (service_id, date), row, "service_id and date"):
            continue
        entity: dict = {"id": ctx.id(TYPE, service_id, date), "type": TYPE, "serviceId": service_id,
                        "date": date}
        exception = ctx.integer(row, "exception_type", allowed=(1, 2))
        if exception is not None:
            entity["exceptionType"] = exception
        yield ordered(entity, KINDS)
