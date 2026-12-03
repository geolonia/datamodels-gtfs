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
    seen: dict[tuple[str, str], int] = {}
    windows: dict[str, list[tuple[int, int, int]]] = {}  # trip_id → (start, end, line) of each window
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "trip_id", "start_time", "end_time", "headway_secs")
        trip_id = row.get("trip_id")
        start = ctx.time(row, "start_time")
        if trip_id is None or start is None:
            continue  # the id is made from both; reported above
        if not ctx.unique(seen, (trip_id, start), row, "trip_id and start_time"):
            continue
        # The id is urn:ngsi-ld:Frequency:<feedKey>:<trip_id>:<start_time without colons> (notes.yaml).
        entity: dict = {"id": ctx.id(TYPE, trip_id, start.replace(":", "")), "type": TYPE,
                        "trip": ctx.ref(row, "trip_id", "Trip", "trips.txt", "trip_id"), "startTime": start}
        end = ctx.time(row, "end_time")
        start_s = ctx.seconds(start)
        end_s = None
        if end is not None:
            entity["endTime"] = end
            end_s = ctx.seconds(end)
            if end_s <= start_s:
                ctx.problem(row, "end_time", "out-of-range", f"end_time {end} is not after start_time {start}",
                            f"end_time {end} が start_time {start} より後ではありません")
                end_s = None
        headway = ctx.integer(row, "headway_secs", minimum=1)
        if headway is not None:
            entity["headwaySecs"] = headway
        exact = ctx.integer(row, "exact_times", allowed=(0, 1))
        if exact is not None:
            entity["exactTimes"] = exact
        if end_s is not None:
            _check_window(ctx, row, windows.setdefault(trip_id, []), start_s, end_s, headway, exact)
        yield ordered(entity, KINDS)


def _check_window(ctx: Context, row, earlier: list[tuple[int, int, int]], start: int, end: int,
                  headway: int | None, exact: int | None) -> None:
    """GTFS: the windows of one trip do not overlap. GTFS-JP: with exact_times 1, no trip leaves at end_time,
    so end_time is not start_time plus a whole number of headways (8:00 to 20:00 hourly ends 20:00:01–20:59:59)."""
    for other_start, other_end, line in earlier:
        if start < other_end and other_start < end:
            ctx.problem(row, "start_time", "out-of-range",
                        f"this window overlaps the window of the same trip on line {line}",
                        f"同じ便の {line} 行目の時間帯と重なっています")
            break
    earlier.append((start, end, row.line))
    if exact == 1 and headway is not None and (end - start) % headway == 0:
        ctx.problem(row, "end_time", "frequency-end-on-departure",
                    "with exact_times 1 no trip leaves at end_time, so the trip that would leave then does not run; "
                    "end_time should be after the last departure and before the next one",
                    "exact_times が 1 のとき end_time には便が出ないため、その時刻の便は走りません。"
                    "end_time は最後の出発より後、次の出発より前にします", level="warning")
