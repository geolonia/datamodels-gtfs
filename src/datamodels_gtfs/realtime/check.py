"""``datamodels-gtfs check``: the GTFS-JP Part 2 rules a JSON Schema cannot check, over saved snapshots.

Each snapshot is converted as by ``datamodels-gtfs realtime`` (so its problems are reported too, such as
ids missing from the static feed), with the rules that need the feed time or the timetable turned on:

- ``uncertain-passed``: uncertainty above 0 at a stop event whose time is before the feed time;
- ``inconsistent-delay``: time is not the scheduled time + delay where an event gives both;
- ``alert-old``: an alert whose every active period ended more than a week before the feed time
  (p.124-125; decided 2026-12-04: an alert still going on, or without an end, is never old);
- ``trip-dropped``: over consecutive snapshots with trip updates, a trip leaves the feed before 1 minute
  after its arrival at the last stop (p.128);
- ``stale`` and ``header.timestamp``: the header's timestamp is renewed at least every 10 minutes, even
  when nothing changes (p.124-125), measured against when the snapshot was fetched. The rule that the
  content is refreshed every 30 seconds cannot be seen in one snapshot: an unchanged feed keeps its
  timestamp.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import pairwise
from urllib.parse import unquote

from ..feed import Feed
from ..problems import Problem, Problems
from . import FeedUnreadable, convert
from .context import JST, iso_time
from .proto import parse
from .timetable import Timetable, midnight, seconds

# GTFS-JP: FeedHeader.timestamp is renewed within 10 minutes even when nothing changes (p.124-125).
FRESH_SECONDS = 600
# A feed made this long after it was fetched means a clock is wrong.
CLOCK_SECONDS = 30
# GTFS-JP: alerts older than a week are not served (p.124-125).
ALERT_SECONDS = 7 * 86400
# GTFS-JP: a TripUpdate stays in the feed until 1 minute after the arrival at the last stop (p.128).
KEEP_SECONDS = 60
NOT_RUNNING = ("CANCELED", "DELETED")


@dataclass(frozen=True)
class Snapshot:
    """One fetch of a feed: its bytes, when it was fetched (POSIX seconds) and its file name."""

    data: bytes
    fetched_at: int
    source: str


def parse_time(text: str) -> int:
    """POSIX seconds of ``text``: an ISO 8601 date-time (JST when it has no offset) or POSIX seconds."""
    text = text.strip()
    try:
        if text.isdigit():
            posix = int(text)
        else:
            when = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))  # 3.10 does not read Z
            if when.tzinfo is None:
                when = when.replace(tzinfo=JST)
            posix = int(when.timestamp())
    except (ValueError, OverflowError, OSError):
        posix = None
    if posix is None or iso_time(posix) is None:
        raise ValueError(f"--fetched-at: {text!r} is not an ISO 8601 date-time or POSIX seconds")
    return posix


def check(snapshots: Iterable[Snapshot], feed_key: str, static: Feed | None = None,
          problems: Problems | None = None) -> int:
    """Check each snapshot; problems are appended to ``problems``. Returns the number of entities read.

    Raises FeedUnreadable for bytes that are not a feed, as ``convert`` does.
    """
    problems = problems if problems is not None else Problems()
    count = 0
    runs: list[_Runs] = []  # the trip updates of each snapshot that has any
    for snapshot in snapshots:
        try:
            entities = list(convert(snapshot.data, feed_key, static, problems=problems, source=snapshot.source,
                                    rules=True))
        except FeedUnreadable as e:
            raise FeedUnreadable(f"{snapshot.source}: {e}") from e
        count += len(entities)
        message = parse(snapshot.data)
        _freshness(snapshot, message.header, problems)
        now = message.header.timestamp if message.header.HasField("timestamp") else snapshot.fetched_at
        _alerts(snapshot, message, now, problems)
        updates = {e["id"]: e for e in entities if e["type"] == "TripUpdate"}
        # Only snapshots with trip updates are compared: an empty one may be of any feed (an alert feed
        # without alerts), and one with only vehicles or alerts is another feed.
        trips = [_Trip.of(e.trip_update.trip) for e in message.entity
                 if e.HasField("trip_update") and not e.is_deleted]
        if trips or any(e.HasField("trip_update") for e in message.entity):
            runs.append(_Runs(snapshot.source, now, updates, trips))
    _dropped(sorted(runs, key=lambda r: r.time), feed_key, static, problems)
    return count


@dataclass
class _Runs:
    source: str
    time: int  # the feed time: header.timestamp, or the fetch time without one
    updates: dict[str, dict] = field(default_factory=dict)  # TripUpdate id → key-values entity
    trips: list[_Trip] = field(default_factory=list)  # every trip in the feed, converted or not


@dataclass(frozen=True)
class _Trip:
    """What a TripDescriptor or a TripUpdate id says of its run; None where it says nothing (or nothing valid)."""

    trip_id: str
    day: str | None = None  # YYYY-MM-DD
    start: int | None = None  # start time, in seconds from the start of the service day

    @classmethod
    def of(cls, trip) -> _Trip:
        day = trip.start_date
        day = f"{day[:4]}-{day[4:6]}-{day[6:]}" if len(day) == 8 and day.isdigit() else None
        return cls(trip.trip_id, day, seconds(trip.start_time))

    @classmethod
    def key(cls, run_id: str, prefix: str) -> _Trip:
        parts = run_id[len(prefix):].split(":")  # trip_id, service day[, HH, MM, SS]
        start = seconds(":".join(parts[2:])) if len(parts) == 5 else None
        return cls(unquote(parts[0]), parts[1] if len(parts) > 1 else None, start)

    def may_be(self, run: _Trip) -> bool:
        """Whether this descriptor may stand for ``run``: the same trip, and no day or start time that differ."""
        return (self.trip_id == run.trip_id
                and (self.day is None or run.day is None or self.day == run.day)
                and (self.start is None or run.start is None or self.start == run.start))


def _alerts(snapshot: Snapshot, message, now: int, problems: Problems) -> None:
    for feed_entity in message.entity:
        if not feed_entity.HasField("alert") or feed_entity.is_deleted:
            continue
        periods = feed_entity.alert.active_period
        if not periods or not all(p.HasField("end") and p.end for p in periods):
            continue  # going on, or without an end (0 is taken as none): never old
        end = max(p.end for p in periods)
        if now - end > ALERT_SECONDS:
            ended = iso_time(end) or str(end)
            problems.add(Problem("alert-old", f"the alert ended at {ended}, more than a week before the feed time; "
                                 "GTFS-JP does not serve alerts older than a week",
                                 f"お知らせは {ended} に終わり、フィードの時刻の 1 週間より前です。GTFS-JP では "
                                 "1 週間より古いお知らせは出しません",
                                 file=snapshot.source, column=f"entity {feed_entity.id}: alert.active_period"))


def _dropped(runs: list[_Runs], feed_key: str, static: Feed | None, problems: Problems) -> None:
    """Trips that leave the feed before 1 minute after their arrival at the last stop."""
    if len(runs) < 2:
        return
    ends = _Ends(feed_key, static)
    if ends.timetable is not None:  # stop_times.txt in one pass for every trip that may be compared
        ends.timetable.load({ends.trip_id(e) for r in runs for e in r.updates.values() if "trip" in e})
    for before, after in pairwise(runs):
        for run_id, entity in before.updates.items():
            if run_id in after.updates or entity.get("scheduleRelationship") in NOT_RUNNING:
                continue
            if ends.still_there(run_id, after):
                continue  # still in the feed, though not converted there (an id it cannot resolve)
            end = ends.arrival(run_id, entity)
            if end is None or after.time >= end + KEEP_SECONDS:
                continue
            gone, arrives = iso_time(after.time) or str(after.time), iso_time(end) or str(end)
            problems.add(Problem("trip-dropped", f"the trip is not in the feed at {gone}, though it arrives at its "
                                 f"last stop at {arrives} (in {before.source}); GTFS-JP keeps it until 1 minute after "
                                 "that", f"便が {gone} のフィードにありません。終点に着くのは {arrives} です"
                                 f"（{before.source} による）。GTFS-JP では、その 1 分後までフィードに残します",
                                 file=after.source, column=run_id))


class _Ends:
    """When a run arrives at its last stop: the update's own time there, or the timetable's plus the delay."""

    def __init__(self, feed_key: str, static: Feed | None):
        self.prefix = f"urn:ngsi-ld:TripUpdate:{feed_key}:"
        self.timetable = Timetable(static) if static is not None else None
        self._frequencies: set[str] | None = None

    def still_there(self, run_id: str, after: _Runs) -> bool:
        """Whether a trip in ``after`` that was not converted may be this run: one that may be no other."""
        run = _Trip.key(run_id, self.prefix)
        others = [_Trip.key(i, self.prefix) for i in after.updates]
        return any(trip.may_be(run) and not any(trip.may_be(other) for other in others) for trip in after.trips)

    @staticmethod
    def trip_id(entity: dict) -> str:
        return unquote(entity["trip"].rsplit(":", 1)[1])

    def arrival(self, run_id: str, entity: dict) -> int | None:
        updates = entity.get("stopTimeUpdates") or []
        if not updates or self.timetable is None or "trip" not in entity:
            return None  # without the timetable, the last stop is not known
        trip_id = self.trip_id(entity)
        stops = self.timetable.stops(trip_id)
        if not stops or entity.get("scheduleRelationship") in ("NEW", "REPLACEMENT", "ADDED"):
            return None  # its own stops: the timetable does not say where it ends
        last = updates[-1]
        if last["stopSequence"] == max(stops):
            return _posix((last.get("arrival") or last.get("departure") or {}).get("time"))
        scheduled = stops[max(stops)].arrival
        delay = _delay(entity, updates)
        if scheduled is None or delay is None:
            return None
        parts = run_id[len(self.prefix):].split(":")  # trip_id, service day[, HH, MM, SS]
        try:
            day = datetime.date.fromisoformat(parts[1])
        except (IndexError, ValueError):
            return None
        shift = 0
        if len(parts) == 5:  # a run of a trip in frequencies.txt: offset from the timetable's first departure
            origin = self.timetable.first_departure(trip_id)
            if origin is None:
                return None
            shift = seconds(":".join(parts[2:])) - origin
        return midnight(day) + scheduled + shift + delay  # GTFS-RT: a delay holds on to the following stops


def _delay(entity: dict, updates: list[dict]) -> int | None:
    """The delay that holds after the last update (GTFS Realtime): the trip's, then each stop's in turn.

    A stop without times (SKIPPED) keeps the delay before it; a NO_DATA stop leaves it unknown.
    """
    delay = entity.get("delay")
    for update in updates:
        if update.get("stopScheduleRelationship") == "NO_DATA":
            delay = None
            continue
        event = update.get("departure") or update.get("arrival") or {}
        if "delay" in event:
            delay = event["delay"]
    return delay


def _posix(text: str | None) -> int | None:
    return int(datetime.datetime.fromisoformat(text).timestamp()) if text else None


def _freshness(snapshot: Snapshot, header, problems: Problems) -> None:
    if not header.HasField("timestamp"):
        problems.add(Problem("required-missing", "header.timestamp is required: when the feed was made",
                             "header.timestamp は必須です。フィードを作った時刻です",
                             file=snapshot.source, column="header.timestamp"))
        return
    made = iso_time(header.timestamp) or str(header.timestamp)
    fetched = iso_time(snapshot.fetched_at) or str(snapshot.fetched_at)
    age = snapshot.fetched_at - header.timestamp
    if age > FRESH_SECONDS:
        problems.add(Problem("stale", f"the feed was made at {made}, {age} s before it was fetched at {fetched}; "
                             "GTFS-JP renews header.timestamp at least every 10 minutes, even without changes",
                             f"フィードは {made} に作られ、取得した {fetched} の {age} 秒前です。GTFS-JP では、"
                             "変化が無くても header.timestamp を 10 分以内に更新します",
                             file=snapshot.source, column="header.timestamp"))
    elif age < -CLOCK_SECONDS:
        problems.add(Problem("out-of-range", f"the feed was made at {made}, {-age} s after it was fetched at "
                             f"{fetched}; a clock is wrong", f"フィードは {made} に作られ、取得した {fetched} "
                             f"の {-age} 秒後です。どちらかの時計がずれています",
                             file=snapshot.source, column="header.timestamp", level="warning"))
