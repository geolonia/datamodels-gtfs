"""stop_times.txt → StopTime (models/transit/StopTime in geolonia/datamodels).

stop_times.txt is usually the largest file of a feed, so rows are converted one by one. The rules
that span the rows of a trip are checked with little memory (maintainer decision on #1, 2026-12-03:
check them here):

- times at the first and last stop: only the lowest and highest stop_sequence of each trip are kept;
- times and shape_dist_traveled along the trip: checked within each run of rows of one trip, which is
  the whole trip when the file is grouped by trip, as feeds usually are. A trip whose rows are split
  is checked within each run, which never reports a false problem but may miss one; one warning
  says so. Duplicate stop_sequence values are found the same way, so memory does not grow with
  the number of rows.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ..ngsi import language_property, ordered
from ..problems import Problem
from .context import Context

TYPE = "StopTime"
FILE = "stop_times.txt"
TABLE = "stop_times"

KINDS = {
    "trip": "Relationship",
    "arrivalTime": "Property",
    "departureTime": "Property",
    "stop": "Relationship",
    "stopSequence": "Property",
    "stopHeadsign": "LanguageProperty",
    "pickupType": "Property",
    "dropOffType": "Property",
    "continuousPickup": "Property",
    "continuousDropOff": "Property",
    "shapeDistTraveled": "Property",
    "timepoint": "Property",
}

# Empty pickup/drop-off types are 0 and empty continuous values mean the route's value: left out.
INTEGERS = (
    ("pickupType", "pickup_type", (0, 1, 2, 3)),
    ("dropOffType", "drop_off_type", (0, 1, 2, 3)),
    ("continuousPickup", "continuous_pickup", (0, 1, 2, 3)),
    ("continuousDropOff", "continuous_drop_off", (0, 1, 2, 3)),
    ("timepoint", "timepoint", (0, 1)),
)


@dataclass
class _Stop:
    """What the trip-wide checks need of one row."""

    sequence: int
    line: int
    arrival: int | None
    departure: int | None
    distance: float | None


def convert(ctx: Context) -> Iterator[dict]:
    ctx.converted_tables.add(TABLE)
    if not ctx.feed.has(FILE):
        ctx.missing_file(FILE)
        return
    location_types = {row["stop_id"]: row.get("location_type") for row in ctx.feed.rows("stops.txt")
                      if "stop_id" in row}
    lines: dict[int, int] = {}  # stop_sequence → line, within the current run
    ends: dict[str, tuple[_Stop, _Stop]] = {}  # trip_id → (lowest, highest stop_sequence)
    run_trip: str | None = None
    run: list[_Stop] = []
    finished: set[str] = set()
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "trip_id", "stop_id", "stop_sequence")
        trip_id = row.get("trip_id")
        sequence = ctx.integer(row, "stop_sequence", minimum=0)
        if trip_id is None or sequence is None:
            continue  # the id is made from both; reported above
        if trip_id != run_trip:
            _check_run(ctx, run_trip, run)
            if run_trip is not None:
                finished.add(run_trip)
            if trip_id in finished and ctx.once("stop-times-not-grouped"):
                ctx.problem(row, "trip_id", "stop-times-not-grouped",
                            f"the rows of trip {trip_id!r} are not together, so times, distances and "
                            "duplicate stop_sequence values are only checked within each run of rows (said once)",
                            f"便 {trip_id!r} の行がまとまっていないため、便に沿った時刻と距離、stop_sequence の重複は、"
                            "続いた行の中だけで確かめます（1 回だけ報告）", level="warning")
            run_trip, run, lines = trip_id, [], {}
        if sequence in lines:
            ctx.problem(row, "stop_sequence", "duplicate-id",
                        f"trip_id {trip_id!r} / stop_sequence {sequence} is already on line {lines[sequence]}; "
                        "the row is skipped",
                        f"trip_id {trip_id!r} / stop_sequence {sequence} は {lines[sequence]} 行目にもあるため、"
                        "この行は使いません")
            continue
        lines[sequence] = row.line

        # The id is urn:ngsi-ld:StopTime:<feedKey>:<trip_id>:<stop_sequence> (notes.yaml).
        entity: dict = {"id": ctx.id(TYPE, trip_id, str(sequence)), "type": TYPE,
                        "trip": ctx.ref(row, "trip_id", "Trip", "trips.txt", "trip_id")}
        arrival = ctx.time(row, "arrival_time")
        departure = ctx.time(row, "departure_time")
        if arrival is not None:
            entity["arrivalTime"] = arrival
        if departure is not None:
            entity["departureTime"] = departure
        if arrival is not None and departure is not None and ctx.seconds(departure) < ctx.seconds(arrival):
            ctx.problem(row, "departure_time", "out-of-range",
                        f"departure_time {departure} is before arrival_time {arrival}",
                        f"departure_time {departure} が arrival_time {arrival} より前です")
        stop = ctx.ref(row, "stop_id", "Stop", "stops.txt", "stop_id")
        if stop is not None:
            entity["stop"] = stop
            kind = location_types.get(row["stop_id"], "0")
            if kind not in (None, "0"):
                ctx.problem(row, "stop_id", "not-allowed",
                            f"stop {row['stop_id']!r} has location_type {kind}; a stop time is at a platform or "
                            "pole (location_type 0)",
                            f"停留所 {row['stop_id']!r} の location_type は {kind} です。"
                            "停車時刻は乗り場・標柱（location_type 0）に書きます")
        entity["stopSequence"] = sequence
        headsign = ctx.language_map(TABLE, "stop_headsign", row, record_id=trip_id,
                                    record_sub_id=row.get("stop_sequence"))
        if headsign:
            entity["stopHeadsign"] = language_property(headsign)
        for attr, column, allowed in INTEGERS:
            value = ctx.integer(row, column, allowed=allowed)
            if value is not None:
                entity[attr] = value
        distance = ctx.number(row, "shape_dist_traveled", 0, float("inf"))
        if distance is not None:
            entity["shapeDistTraveled"] = int(distance) if distance.is_integer() else distance
        if entity.get("timepoint") == 1:
            for column, value in (("arrival_time", arrival), ("departure_time", departure)):
                if value is None and row.get(column) is None:
                    ctx.problem(row, column, "required-missing", f"{column} is required with timepoint 1",
                                f"timepoint 1 では {column} が必須です")

        here = _Stop(sequence, row.line, ctx.seconds(arrival) if arrival else None,
                     ctx.seconds(departure) if departure else None, distance)
        run.append(here)
        low, high = ends.get(trip_id, (here, here))
        ends[trip_id] = (here if sequence < low.sequence else low, here if sequence > high.sequence else high)
        yield ordered(entity, KINDS)
    _check_run(ctx, run_trip, run)
    _check_ends(ctx, ends)


def _check_run(ctx: Context, trip_id: str | None, run: list[_Stop]) -> None:
    """Times do not go back and distances increase along the trip (in stop_sequence order)."""
    if trip_id is None:
        return
    previous_time: tuple[int, int] | None = None  # (seconds, line)
    previous_distance: tuple[float, int] | None = None
    for stop in sorted(run, key=lambda s: s.sequence):
        # Each time is compared with the earlier stops only; a departure before its own arrival is a row
        # problem, reported with the row.
        for column, value in (("arrival_time", stop.arrival), ("departure_time", stop.departure)):
            if value is None:
                continue
            if previous_time is not None and value < previous_time[0]:
                ctx.problems.add(Problem(
                    "out-of-range", f"{column} is earlier than the time of the previous stop on line "
                    f"{previous_time[1]}; times do not go back along a trip",
                    f"{column} が {previous_time[1]} 行目の前の停留所の時刻より前です。便に沿って時刻は戻りません",
                    file=FILE, line=stop.line, column=column))
                break  # once per row
        times = [t for t in (stop.arrival, stop.departure) if t is not None]
        if times:
            previous_time = (max(times), stop.line)
        if stop.distance is not None:
            if previous_distance is not None and stop.distance <= previous_distance[0]:
                ctx.problems.add(Problem(
                    "out-of-range", f"shape_dist_traveled is not more than at the previous stop on line "
                    f"{previous_distance[1]}; it increases along a trip",
                    f"shape_dist_traveled が {previous_distance[1]} 行目の前の停留所より大きくありません。"
                    "便に沿って増えます", file=FILE, line=stop.line, column="shape_dist_traveled"))
            previous_distance = (stop.distance, stop.line)


def _check_ends(ctx: Context, ends: dict[str, tuple[_Stop, _Stop]]) -> None:
    """GTFS-JP: the first and the last stop of a trip have an arrival and a departure time."""
    for low, high in ends.values():
        for stop, which_en, which_ja in ((low, "first", "始発"), (high, "last", "終着")):
            for column, value in (("arrival_time", stop.arrival), ("departure_time", stop.departure)):
                if value is None:
                    ctx.problems.add(Problem(
                        "required-missing", f"{column} is required at the {which_en} stop of a trip",
                        f"便の{which_ja}の停留所では {column} が必須です",
                        file=FILE, line=stop.line, column=column))
            if low is high:
                break
