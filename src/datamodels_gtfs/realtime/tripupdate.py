"""FeedEntity.trip_update → TripUpdate (models/transit/TripUpdate in geolonia/datamodels; #375).

One entity per run of a trip: urn:ngsi-ld:TripUpdate:<feedKey>:<trip_id>:<service day>, followed by
:<start time> for a trip in frequencies.txt (D3, D13). The service day is trip.start_date, or else the one
the static timetable gives for the update's timestamp.

GTFS-JP requires both delay and time in a StopTimeEvent (D9). When a feed gives only one of them, the other
is worked out from the scheduled time (time = scheduled time + delay, as the catalog defines it), with one
warning per trip so the feed still learns what to fix (decided 2026-12-03). The scheduled time is the one in
stop_times.txt, or scheduled_time for NEW and REPLACEMENT trips, which do not follow stop_times.txt.
"""

from __future__ import annotations

import datetime
from collections import Counter
from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context, iso_time
from .descriptors import deleted, enum_name, read_trip, read_vehicle, run_key
from .timetable import midnight, seconds

TYPE = "TripUpdate"

KINDS = {
    "trip": "Relationship",
    "route": "Relationship",
    "tripStartDate": "Property",
    "tripStartTime": "Property",
    "scheduleRelationship": "Property",
    "vehicleId": "Property",
    "vehicleLabel": "Property",
    "licensePlate": "Property",
    "timestamp": "Property",
    "delay": "Property",
    "stopTimeUpdates": "Property",
}
# Properties with format date or date-time in the schema: typed in normalized form (catalog guide).
DATES = {"tripStartDate": "Date", "timestamp": "DateTime"}

# The progress at `timestamp`: in normalized form, timestamp is also their observedAt (D4, D11).
OBSERVED = ("delay", "stopTimeUpdates")

# Runs whose stops are not in stop_times.txt as given: their stops name a stop_id, and their
# StopTimeEvents may give scheduled_time.
OWN_STOPS = ("NEW", "REPLACEMENT")
NO_STOPS = ("CANCELED", "DELETED")
EVENT_FIELDS = ("delay", "time", "uncertainty")


def convert(ctx: Context, message) -> Iterator[dict]:
    updates = [e for e in message.entity if e.HasField("trip_update")]
    ctx.timetable.load({e.trip_update.trip.trip_id for e in updates if e.trip_update.trip.trip_id})
    when = message.header.timestamp if message.header.HasField("timestamp") else None
    seen: dict[str, str] = {}  # entity id → FeedEntity.id
    for feed_entity in updates:
        where = f"entity {feed_entity.id}"
        if deleted(ctx, feed_entity, where):
            continue
        entity = _entity(ctx, feed_entity.trip_update, where, when)
        if entity is None:
            continue
        if entity["id"] in seen:
            ctx.problem(where, "duplicate-id", f"run {entity['id']} is already in entity {seen[entity['id']]}; "
                        "this one is skipped", f"便 {entity['id']} は entity {seen[entity['id']]} にもあるため、"
                        "こちらは使いません")
            continue
        seen[entity["id"]] = feed_entity.id
        yield entity


def _entity(ctx: Context, tu, where: str, header_time: int | None) -> dict | None:
    entity: dict = {"type": TYPE}
    run = read_trip(ctx, entity, tu.trip, f"{where}: trip_update.trip")
    if run.trip_id is None:
        ctx.problem(f"{where}: trip_update.trip.trip_id", "required-missing",
                    "the trip has no trip_id, which GTFS-JP requires and the id needs; it is skipped",
                    "trip に trip_id がありません。GTFS-JP で必須で id にも使うため、使いません")
        return None
    if run.relationship is not None and "scheduleRelationship" not in entity:
        return None  # DUPLICATED (D14): its id would be the id of the run it copies; already reported
    timestamp = tu.timestamp if tu.HasField("timestamp") else None
    when = timestamp or header_time or _first_time(tu)
    gtfs_id = run_key(ctx, run, f"{where}: trip_update.trip", when)
    if gtfs_id is None:
        return None
    entity["id"] = ctx.id(TYPE, *gtfs_id)
    if tu.HasField("vehicle"):
        read_vehicle(entity, tu.vehicle)
    if timestamp is not None:
        text = iso_time(timestamp)
        if text is None:
            ctx.problem(f"{where}: trip_update.timestamp", "out-of-range",
                        f"timestamp {timestamp} is not a time that can be written; it is left out",
                        f"timestamp {timestamp} は日時として書けない値です。書きません")
        else:
            entity["timestamp"] = text
    if tu.HasField("delay"):
        entity["delay"] = tu.delay
    if run.relationship == "NEW" and "route" not in entity:
        ctx.problem(f"{where}: trip_update.trip.route_id", "required-missing",
                    "route_id is required for a NEW trip", "NEW の便では route_id が必須です")

    if run.relationship in NO_STOPS:
        updates = []
        if tu.stop_time_update:
            ctx.problem(f"{where}: trip_update.stop_time_update", "not-allowed",
                        f"a {run.relationship} trip does not run, so it has no stop_time_update; they are left out",
                        f"{run.relationship} の便は運行しないため、stop_time_update はありません。書きません",
                        level="warning")
    else:
        updates = _stop_time_updates(ctx, tu, where, run, gtfs_id[1], timestamp or header_time)
    if updates:
        entity["stopTimeUpdates"] = updates
    elif run.relationship not in NO_STOPS:
        ctx.problem(f"{where}: trip_update.stop_time_update", "required-missing",
                    "the trip has no stop_time_update; GTFS-JP requires at least the current stop",
                    "stop_time_update がありません。GTFS-JP では少なくとも現在の停留所が必須です")
    if "timestamp" not in entity and any(u.get(e, {}).get("uncertainty", 0) > 0
                                         for u in updates for e in ("arrival", "departure")):
        ctx.problem(f"{where}: trip_update.timestamp", "required-missing",
                    "timestamp is required when the update predicts (an uncertainty is above 0) (GTFS-JP)",
                    "予測をしているとき（uncertainty が 0 より大きいとき）は timestamp が必須です（GTFS-JP）")
    return ordered(entity, KINDS)


def _first_time(tu) -> int | None:
    """The first time of the update's stops: the moment to find the service day by, without a timestamp.

    Only times that are written count: a stop without stop_sequence, a NO_DATA stop, or a time no date can
    hold is skipped.
    """
    for update in tu.stop_time_update:
        if not update.HasField("stop_sequence") or (update.HasField("schedule_relationship")
                                                     and enum_name(update, "schedule_relationship") == "NO_DATA"):
            continue
        for name in ("arrival", "departure"):
            event = getattr(update, name)
            if update.HasField(name) and event.HasField("time") and iso_time(event.time) is not None:
                return event.time
    return None


def _stop_time_updates(ctx: Context, tu, where: str, run, service_day: str, now: int | None) -> list[dict]:
    # NEW and REPLACEMENT trips have their own schedule (scheduled_time), not stop_times.txt's; ADDED
    # trips are not in it either.
    own_stops = run.relationship in OWN_STOPS
    stops = None if own_stops or run.relationship == "ADDED" else ctx.timetable.stops(run.trip_id)
    timed = stops is not None  # whether stop_times.txt gives this run's scheduled times
    shift = 0  # for a trip in frequencies.txt: from the timetable's first departure to this run's start
    frequency_trips = ctx.static_ids("frequencies.txt", "trip_id", optional=True) or set()
    if stops and run.start_time and run.trip_id in frequency_trips:
        origin = ctx.timetable.first_departure(run.trip_id)
        if origin is None:
            timed = False  # the run's start is not known in the timetable: its times are a template only
        else:
            shift = seconds(run.start_time) - origin
    base = midnight(datetime.date.fromisoformat(service_day))
    missing: Counter[str] = Counter()  # field → events without it
    derived: Counter[str] = Counter()  # field → events where it was worked out
    why: set[str] = set()  # "unscheduled": one of delay and time, no scheduled time; "neither": both missing
    rules: Counter[str] = Counter()  # check's rules (ctx.rules): "passed", "inconsistent" → stop events
    out: list[dict] = []
    for index, update in enumerate(tu.stop_time_update):
        here = f"{where}: trip_update.stop_time_update[{index}]"
        if not update.HasField("stop_sequence"):
            ctx.problem(f"{here}.stop_sequence", "required-missing",
                        "stop_sequence is required (GTFS-JP), so a trip that passes a stop twice stays clear; "
                        "this stop is left out",
                        "stop_sequence は必須です（GTFS-JP。同じ停留所を 2 回通る便でも分かるように）。"
                        "この停留所は書きません")
            continue
        item: dict = {"stopSequence": update.stop_sequence}
        scheduled = None
        if stops is not None:
            scheduled = stops.get(update.stop_sequence)
            if scheduled is None and not own_stops:
                ctx.problem(f"{here}.stop_sequence", "ref-missing",
                            f"stop_sequence {update.stop_sequence} is not in stop_times.txt for trip {run.trip_id}",
                            f"stop_sequence {update.stop_sequence} は便 {run.trip_id} の stop_times.txt にありません")
        if update.stop_id:
            item["stop"] = ctx.ref(f"{here}.stop_id", update.stop_id, "Stop", "stops.txt", "stop_id")
            if scheduled is not None and scheduled.stop_id and scheduled.stop_id != update.stop_id \
                    and not own_stops:
                ctx.problem(f"{here}.stop_id", "ref-missing",
                            f"stop_id {update.stop_id!r} is not the stop of stop_sequence {update.stop_sequence} "
                            f"({scheduled.stop_id!r} in stop_times.txt)",
                            f"stop_id {update.stop_id!r} は stop_sequence {update.stop_sequence} の停留所"
                            f"（stop_times.txt では {scheduled.stop_id!r}）ではありません")
        elif own_stops:
            ctx.problem(f"{here}.stop_id", "required-missing",
                        f"stop_id is required for a {run.relationship} trip",
                        f"{run.relationship} の便では stop_id が必須です")
        relationship = enum_name(update, "schedule_relationship") if update.HasField("schedule_relationship") \
            else "SCHEDULED"
        if update.HasField("schedule_relationship"):
            if (relationship == "UNSCHEDULED") != (run.relationship == "UNSCHEDULED"):
                ctx.problem(f"{here}.schedule_relationship", "not-allowed",
                            "UNSCHEDULED is for every stop of an UNSCHEDULED trip and only there; it is left out",
                            "UNSCHEDULED は UNSCHEDULED の便のすべての停留所に使い、ほかには使いません。書きません")
            else:
                item["stopScheduleRelationship"] = relationship
        elif run.relationship == "UNSCHEDULED":
            ctx.problem(f"{here}.schedule_relationship", "required-missing",
                        "every stop of an UNSCHEDULED trip is UNSCHEDULED",
                        "UNSCHEDULED の便では、すべての停留所が UNSCHEDULED です")
        for name in ("arrival", "departure"):
            present = update.HasField(name)
            if relationship == "NO_DATA":
                if present:
                    ctx.problem(f"{here}.{name}", "not-allowed",
                                f"a NO_DATA stop has no {name}; it is left out",
                                f"NO_DATA の停留所には {name} を置きません。書きません", level="warning")
                continue
            if not present:
                if relationship != "SKIPPED" and run.relationship not in NO_STOPS:
                    ctx.problem(f"{here}.{name}", "required-missing",
                                f"{name} is required except for SKIPPED and NO_DATA stops (GTFS-JP)",
                                f"SKIPPED と NO_DATA の停留所を除き、{name} は必須です（GTFS-JP）")
                continue
            planned = getattr(scheduled, name) if scheduled is not None and timed else None
            event = _event(ctx, f"{here}.{name}", getattr(update, name),
                           None if planned is None else base + planned + shift, own_stops, missing, derived, why,
                           now, None if relationship == "SKIPPED" else rules)
            if event:
                item[name] = event
        out.append(item)

    if derived:
        fields = " and ".join(f"{field} at {count} stop events" for field, count in sorted(derived.items()))
        fields_ja = "、".join(f"{count} か所の {field}" for field, count in sorted(derived.items()))
        source = "scheduled_time" if own_stops else "stop_times.txt"
        ctx.problem(f"{where}: trip_update.stop_time_update", "derived",
                    f"the feed leaves out {fields}, which GTFS-JP requires; worked out from the scheduled times "
                    f"({source}; time = scheduled time + delay)",
                    f"GTFS-JP で必須の {fields_ja} がフィードにありません。予定時刻（{source}）から求めました"
                    "（time = 予定時刻 + delay）", level="warning")
    if missing:
        fields = " and ".join(f"{field} at {count} stop events" for field, count in sorted(missing.items()))
        fields_ja = "、".join(f"{count} か所の {field}" for field, count in sorted(missing.items()))
        reasons = []
        if "unscheduled" in why:
            if own_stops:
                reasons.append(("without scheduled_time, delay and time cannot be worked out from each other",
                                "scheduled_time が無いと、delay と time を片方から求められません"))
            elif ctx.static is None:
                reasons.append(("with --static, delay and time are worked out from each other",
                                "--static があれば、delay と time は片方から求めます"))
            else:
                reasons.append(("stop_times.txt has no scheduled time for this run there to work it out from",
                                "stop_times.txt にこの運行のそこの時刻が無く、求められません"))
        if "neither" in why:
            reasons.append(("a stop event with neither delay nor time has nothing to work them out from",
                            "delay も time も無い停車イベントは、求める元がありません"))
        why_en = f" ({'; '.join(en for en, _ in reasons)})" if reasons else ""
        why_ja = f"（{'。'.join(ja for _, ja in reasons)}）" if reasons else ""
        ctx.problem(f"{where}: trip_update.stop_time_update", "required-missing",
                    f"the feed leaves out {fields}, which GTFS-JP requires{why_en}",
                    f"GTFS-JP で必須の {fields_ja} がフィードにありません{why_ja}")

    if rules["passed"]:
        ctx.problem(f"{where}: trip_update.stop_time_update", "uncertain-passed",
                    f"uncertainty is above 0 at {rules['passed']} stop events whose time is before the feed time; "
                    "GTFS-JP sets it to 0 once the stop is passed",
                    f"時刻がフィードの時刻より前の {rules['passed']} か所の停車イベントで uncertainty が 0 より大きい"
                    "値です。GTFS-JP では、通過した停留所の uncertainty は 0 です")
    if rules["inconsistent"]:
        ctx.problem(f"{where}: trip_update.stop_time_update", "inconsistent-delay",
                    f"time is not the scheduled time + delay at {rules['inconsistent']} stop events that give both; "
                    "GTFS-JP defines time as the scheduled time + delay",
                    f"両方のある {rules['inconsistent']} か所の停車イベントで、time が予定時刻 + delay と違います。"
                    "GTFS-JP では time = 予定時刻 + delay です")

    ordered_out = sorted(out, key=lambda item: item["stopSequence"])
    if ordered_out != out:
        ctx.problem(f"{where}: trip_update.stop_time_update", "not-sorted",
                    "stop_time_update is not sorted by stop_sequence; it is written sorted",
                    "stop_time_update が stop_sequence の順ではありません。並べ替えて書きます", level="warning")
    unique: list[dict] = []
    for item in ordered_out:
        if unique and unique[-1]["stopSequence"] == item["stopSequence"]:
            ctx.problem(f"{where}: trip_update.stop_time_update", "duplicate-id",
                        f"stop_sequence {item['stopSequence']} is given twice; the second is left out",
                        f"stop_sequence {item['stopSequence']} が 2 回あります。2 つ目は書きません")
            continue
        unique.append(item)
    return unique


def _event(ctx: Context, where: str, event, scheduled: int | None, own_stops: bool,
           missing: Counter, derived: Counter, why: set[str], now: int | None = None,
           rules: Counter | None = None) -> dict:
    """A StopTimeEvent: delay and time (one worked out from the other with ``scheduled``), uncertainty."""
    out: dict = {}
    reported = set()  # fields left out with a problem of their own
    if event.HasField("scheduled_time"):
        if own_stops:
            text = iso_time(event.scheduled_time)
            if text is None:
                ctx.problem(f"{where}.scheduled_time", "out-of-range",
                            f"scheduled_time {event.scheduled_time} is not a time that can be written; it is left out",
                            f"scheduled_time {event.scheduled_time} は日時として書けない値です。書きません")
            else:
                out["scheduledTime"] = text
                scheduled = event.scheduled_time
        else:
            ctx.problem(f"{where}.scheduled_time", "not-allowed",
                        "scheduled_time is only for NEW and REPLACEMENT trips; it is left out",
                        "scheduled_time は NEW と REPLACEMENT の便だけに使います。書きません")
    delay = event.delay if event.HasField("delay") else None
    time = event.time if event.HasField("time") else None
    if time is not None and iso_time(time) is None:
        ctx.problem(f"{where}.time", "out-of-range", f"time {time} is not a time that can be written; it is left out",
                    f"time {time} は日時として書けない値です。書きません")
        time = None
        reported.add("time")
    sent = time  # the feed's own time, when valid: check's rules look at what the feed says, not at derived values
    if ctx.rules and rules is not None:
        if delay is not None and time is not None and scheduled is not None and time != scheduled + delay:
            rules["inconsistent"] += 1  # both sent: the feed contradicts itself or the timetable
    if scheduled is not None:
        if delay is None and time is not None:
            delay = time - scheduled
            derived["delay"] += 1
        elif time is None and delay is not None and iso_time(scheduled + delay) is not None:
            time = scheduled + delay
            derived["time"] += 1
    if delay is None and time is None:
        if "time" not in reported:
            why.add("neither")
    elif delay is None or time is None:
        why.add("unscheduled")
    if delay is not None:
        out["delay"] = delay
    if time is not None:
        out["time"] = iso_time(time)
    if ctx.rules and rules is not None and now is not None and sent is not None and sent < now \
            and event.HasField("uncertainty") and event.uncertainty > 0:
        rules["passed"] += 1
    if event.HasField("uncertainty"):
        if event.uncertainty >= 0:
            out["uncertainty"] = event.uncertainty
        else:
            ctx.problem(f"{where}.uncertainty", "out-of-range",
                        f"uncertainty {event.uncertainty} is negative; it is left out",
                        f"uncertainty {event.uncertainty} が負の値です。書きません")
            reported.add("uncertainty")
    for field in EVENT_FIELDS:
        if field not in out and field not in reported:
            missing[field] += 1
    return {k: out[k] for k in ("delay", "time", "uncertainty", "scheduledTime") if k in out}
