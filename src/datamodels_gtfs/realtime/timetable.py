"""What the realtime converters read from the timetable of the static feed: service days and scheduled times.

GTFS times count from "noon minus 12 hours" of the service day, which is midnight in Japan (no daylight
saving time), so a scheduled time is the service day's midnight in JST plus the seconds of stop_times.txt.
Rows the static check would report (a bad date, an unknown day flag) are skipped here without a report:
``datamodels-gtfs static`` reports them.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

from ..feed import Feed
from .context import JST

TIME = re.compile(r"\s*([0-9]{1,2}):([0-5][0-9]):([0-5][0-9])\s*")
DATE = re.compile(r"[0-9]{8}")
# A run further than this from the update's time is not the run the update is about.
MAX_DISTANCE = 12 * 3600
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def seconds(text: str | None) -> int | None:
    """Seconds from the start of the service day of a GTFS time H:MM:SS; None if it is not one."""
    match = TIME.fullmatch(text or "")
    if match is None:
        return None
    hours, minutes, secs = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + secs


def gtfs_date(text: str | None) -> datetime.date | None:
    """A GTFS date YYYYMMDD; None for anything else (strptime alone would take 2026123 as 2026-12-03)."""
    if not DATE.fullmatch(text or ""):
        return None
    try:
        return datetime.datetime.strptime(text or "", "%Y%m%d").date()
    except ValueError:
        return None


def midnight(day: datetime.date) -> int:
    """POSIX seconds of the start of a service day: its midnight in JST."""
    return int(datetime.datetime.combine(day, datetime.time(), JST).timestamp())


@dataclass(frozen=True)
class Stop:
    """One row of stop_times.txt: the scheduled arrival and departure in seconds of the service day."""

    stop_id: str | None
    arrival: int | None
    departure: int | None


@dataclass
class Timetable:
    static: Feed | None
    _service: dict[str, str] | None = None  # trip_id → service_id
    _weekly: dict[str, tuple[tuple[bool, ...], datetime.date, datetime.date]] | None = None
    _exceptions: dict[tuple[str, datetime.date], bool] | None = None  # (service_id, date) → runs
    _stops: dict[str, dict[int, Stop]] = field(default_factory=dict)
    _loaded: set[str] = field(default_factory=set)

    def has(self, file: str) -> bool:
        return self.static is not None and self.static.has(file)

    def service_id(self, trip_id: str) -> str | None:
        if self._service is None:
            self._service = {}
            if self.has("trips.txt"):
                for row in self.static.rows("trips.txt"):
                    if row.get("trip_id") and row.get("service_id"):
                        self._service.setdefault(row["trip_id"], row["service_id"])
        return self._service.get(trip_id)

    def knows_service_days(self) -> bool:
        return self.has("calendar.txt") or self.has("calendar_dates.txt")

    def runs(self, service_id: str, day: datetime.date) -> bool:
        """True when the service runs on ``day`` by calendar.txt and calendar_dates.txt."""
        if self._weekly is None:
            self._read_calendar()
        exception = self._exceptions.get((service_id, day))
        if exception is not None:
            return exception
        weekly = self._weekly.get(service_id)
        return weekly is not None and weekly[1] <= day <= weekly[2] and weekly[0][day.weekday()]

    def _read_calendar(self) -> None:
        self._weekly, self._exceptions = {}, {}
        if self.has("calendar.txt"):
            for row in self.static.rows("calendar.txt"):
                start, end = gtfs_date(row.get("start_date")), gtfs_date(row.get("end_date"))
                if row.get("service_id") and start and end:
                    flags = tuple(row.get(day) == "1" for day in DAYS)
                    self._weekly.setdefault(row["service_id"], (flags, start, end))
        if self.has("calendar_dates.txt"):
            for row in self.static.rows("calendar_dates.txt"):
                day = gtfs_date(row.get("date"))
                if row.get("service_id") and day and row.get("exception_type") in ("1", "2"):
                    self._exceptions.setdefault((row["service_id"], day), row["exception_type"] == "1")

    def load(self, trip_ids: set[str]) -> None:
        """Read the stop_times.txt rows of ``trip_ids`` in one pass (the file can be large)."""
        wanted = trip_ids - self._loaded
        self._loaded |= wanted
        if not wanted or not self.has("stop_times.txt"):
            return
        for row in self.static.rows("stop_times.txt"):
            trip_id = row.get("trip_id")
            if trip_id not in wanted:
                continue
            try:
                sequence = int(row.get("stop_sequence") or "")
            except ValueError:
                continue
            arrival, departure = seconds(row.get("arrival_time")), seconds(row.get("departure_time"))
            self._stops.setdefault(trip_id, {}).setdefault(
                sequence, Stop(row.get("stop_id"), arrival if arrival is not None else departure,
                               departure if departure is not None else arrival))

    def stops(self, trip_id: str) -> dict[int, Stop] | None:
        """stop_sequence → Stop of a trip loaded with ``load``; None when stop_times.txt does not have it."""
        self.load({trip_id})
        return self._stops.get(trip_id)

    def span(self, trip_id: str) -> tuple[int, int] | None:
        """The first and last scheduled time of the trip, in seconds of the service day."""
        times = [t for stop in (self.stops(trip_id) or {}).values() for t in (stop.arrival, stop.departure)
                 if t is not None]
        return (min(times), max(times)) if times else None

    def first_departure(self, trip_id: str) -> int | None:
        """The scheduled departure from the trip's first stop (lowest stop_sequence): frequencies.txt runs
        start there, and offsets count from it."""
        stops = self.stops(trip_id)
        if not stops:
            return None
        return stops[min(stops)].departure

    def service_day(self, trip_id: str, when: int, start_time: int | None = None) -> datetime.date | None:
        """The service day of the run of ``trip_id`` going on at POSIX time ``when``, or None.

        The candidates are the day of ``when`` in JST and the days before and after (a run after midnight
        belongs to the day before; one starting just before midnight, to the next). Of the days the trip's
        service runs on, the one whose run is nearest ``when`` wins; ``start_time`` (seconds) is the start of
        a run of a trip in frequencies.txt. None when no run on those days is within 12 hours of ``when``, or
        when stop_times.txt has no times for the trip.
        """
        service_id = self.service_id(trip_id)
        if service_id is None or not self.knows_service_days():
            return None
        try:
            today = datetime.datetime.fromtimestamp(when, JST).date()
        except (OverflowError, OSError, ValueError):
            return None
        days = [today + datetime.timedelta(days=d) for d in (0, -1, 1)]
        days = [day for day in days if self.runs(service_id, day)]
        if not days:
            return None
        span = self.span(trip_id)
        if span is None:
            return None  # no scheduled times: nothing to measure the 12 hours by
        first, last = span
        if start_time is not None:
            origin = self.first_departure(trip_id)
            origin = first if origin is None else origin
            first, last = start_time + first - origin, start_time + last - origin

        def distance(day: datetime.date) -> int:
            begin, end = midnight(day) + first, midnight(day) + last
            return max(begin - when, 0, when - end)

        best = min(days, key=distance)  # ties: today first, as listed
        return best if distance(best) <= MAX_DISTANCE else None
