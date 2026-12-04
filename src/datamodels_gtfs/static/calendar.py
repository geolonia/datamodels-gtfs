"""calendar.txt → Calendar (models/transit/Calendar in geolonia/datamodels)."""

from __future__ import annotations

from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context

TYPE = "Calendar"
FILE = "calendar.txt"

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
KINDS = {"serviceId": "Property", **{day: "Property" for day in DAYS}, "startDate": "Property",
         "endDate": "Property"}
# Properties with format date or date-time in the schema: typed in normalized form (catalog guide).
DATES = {"startDate": "Date", "endDate": "Date"}


def convert(ctx: Context) -> Iterator[dict]:
    # calendar.txt is conditionally required: a feed may give every service day in calendar_dates.txt.
    if not ctx.feed.has(FILE):
        check_files(ctx)
        return
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        service_id = row.get("service_id")
        if service_id is None:
            ctx.problem(row, "service_id", "no-id", "no service_id; the row is skipped",
                        "service_id がないため、この行は使いません")
            continue
        if not ctx.unique(seen, service_id, row, "service_id"):
            continue
        entity: dict = {"id": ctx.id(TYPE, service_id), "type": TYPE, "serviceId": service_id}
        ctx.require(row, *DAYS, "start_date", "end_date")
        for day in DAYS:
            value = ctx.integer(row, day, allowed=(0, 1))
            if value is not None:
                entity[day] = value == 1
        start = ctx.date(row, "start_date")
        end = ctx.date(row, "end_date")
        if start is not None and end is not None and end < start:
            # Reported and left out, as other invalid values are; one day (start == end) is fine.
            ctx.problem(row, "end_date", "out-of-range", f"end_date {end} is before start_date {start}",
                        f"end_date {end} が start_date {start} より前です")
            end = None
        if start is not None:
            entity["startDate"] = start
        if end is not None:
            entity["endDate"] = end
        yield ordered(entity, KINDS)


def check_files(ctx: Context) -> bool:
    """True when the feed has calendar.txt or calendar_dates.txt; otherwise one problem for the feed,
    whichever of Calendar, CalendarDate and Trip is converted first."""
    if ctx.feed.has(FILE) or ctx.feed.has("calendar_dates.txt"):
        return True
    if ctx.once("no-calendar"):
        ctx.problems.add(_neither())
    return False


def _neither():
    from ..problems import Problem

    return Problem("file-missing", "the feed has neither calendar.txt nor calendar_dates.txt; one is required",
                   "calendar.txt と calendar_dates.txt のどちらもありません。どちらかが必須です",
                   file="calendar.txt")
