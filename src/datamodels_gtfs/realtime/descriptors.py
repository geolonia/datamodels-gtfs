"""TripDescriptor and VehicleDescriptor, shared by TripUpdate and VehiclePosition, and the run key (D3, D13)."""

from __future__ import annotations

from dataclasses import dataclass

from .context import Context
from .timetable import seconds

# Trip schedule relationships the catalog accepts; DUPLICATED is not accepted yet (D14).
SCHEDULE_RELATIONSHIPS = ("SCHEDULED", "ADDED", "UNSCHEDULED", "CANCELED", "REPLACEMENT", "DELETED", "NEW")
# Trips that are not in trips.txt, so their trip_id is not checked against it.
NOT_IN_TIMETABLE = ("ADDED", "NEW")


def enum_name(message, field: str) -> str:
    """The proto name of an enum field's value, as the proto3 JSON mapping writes it (D5)."""
    number = getattr(message, field)
    value = message.DESCRIPTOR.fields_by_name[field].enum_type.values_by_number.get(number)
    return value.name if value is not None else str(number)


def deleted(ctx: Context, feed_entity, where: str) -> bool:
    """True for a FeedEntity marked is_deleted: it is skipped. Only incremental feeds delete, and GTFS-JP
    feeds are full datasets [JP], so it is reported."""
    if not feed_entity.is_deleted:
        return False
    ctx.problem(f"{where}: is_deleted", "not-allowed", "the entity is marked is_deleted (only incremental feeds "
                "delete; GTFS-JP feeds are full datasets); it is skipped", "is_deleted が付いています（削除は差分"
                "フィードだけのもので、GTFS-JP は全件のデータセットです）。使いません", level="warning")
    return True


@dataclass
class Run:
    """What a TripDescriptor says about the run: values as written, None when unset, empty or invalid."""

    trip_id: str | None = None
    start_date: str | None = None  # YYYY-MM-DD
    start_time: str | None = None  # HH:MM:SS
    relationship: str | None = None  # the proto name, also one that is not accepted
    start_time_sent: bool = False  # the feed gave a start_time, valid or not


def read_trip(ctx: Context, entity: dict, trip, where: str) -> Run:
    """Write trip, route, tripStartDate, tripStartTime and scheduleRelationship of ``trip`` into ``entity``.

    ``where`` is the path of the TripDescriptor, such as ``entity 7: vehicle.trip``. A missing trip_id is
    for the caller to report: it is required in a TripUpdate and optional in a VehiclePosition.
    """
    run = Run()
    if trip.HasField("schedule_relationship"):
        run.relationship = enum_name(trip, "schedule_relationship")
        if run.relationship in SCHEDULE_RELATIONSHIPS:
            entity["scheduleRelationship"] = run.relationship
        else:
            ctx.problem(f"{where}.schedule_relationship", "not-allowed",
                        f"schedule_relationship {run.relationship} is not accepted yet (its own trip_id and times "
                        "are in the experimental TripProperties); it is left out",
                        f"schedule_relationship {run.relationship} はまだ受け付けません（増発便の trip_id と時刻は"
                        "実験的な TripProperties にあるため）。書きません")
    if trip.trip_id:  # unset and empty alike
        run.trip_id = trip.trip_id
        if run.relationship in NOT_IN_TIMETABLE:
            entity["trip"] = ctx.id("Trip", run.trip_id)
        else:
            entity["trip"] = ctx.ref(f"{where}.trip_id", run.trip_id, "Trip", "trips.txt", "trip_id")
    if trip.route_id:
        entity["route"] = ctx.ref(f"{where}.route_id", trip.route_id, "Route", "routes.txt", "route_id")
    if trip.start_date:
        run.start_date = ctx.date(f"{where}.start_date", trip.start_date)
        if run.start_date is not None:
            entity["tripStartDate"] = run.start_date
    if trip.start_time:
        run.start_time_sent = True
        run.start_time = ctx.time(f"{where}.start_time", trip.start_time)
        if run.start_time is not None:
            entity["tripStartTime"] = run.start_time
    return run


def read_vehicle(entity: dict, vehicle) -> None:
    """vehicleId, vehicleLabel and licensePlate; empty ones are left out (the schema needs 1 character)."""
    for attr, field in (("vehicleId", "id"), ("vehicleLabel", "label"), ("licensePlate", "license_plate")):
        if getattr(vehicle, field):
            entity[attr] = getattr(vehicle, field)


def run_key(ctx: Context, run: Run, where: str, when: int | None) -> tuple[str, ...] | None:
    """<trip_id>:<service day>, followed by the start time parts for a trip in frequencies.txt (D3, D13).

    The service day is trip.start_date, or else the one the static timetable gives for POSIX time ``when``.
    Problems are reported at ``where``, the path of the TripDescriptor; None means no key. A run with a
    start_time needs the static feed; one without is not a frequencies.txt run (those require start_time).
    """
    if run.trip_id is None:
        return None
    if ctx.static is None and run.start_time_sent:  # an invalid start_time is a start_time too
        # Only a trip in frequencies.txt has the start time in its id (D13), and only the static feed says
        # which trips those are: keyed either way, two runs could share an id or one run get two.
        ctx.problem(f"{where}.start_time", "no-key",
                    "with a start_time, whether the trip is in frequencies.txt (so the id has the start time) "
                    "needs --static; it is skipped",
                    "start_time があるとき、便が frequencies.txt にあるか（id に始発時刻を入れるか）を決めるには "
                    "--static が必要なため、使いません")
        return None
    frequency = run.trip_id in (ctx.static_ids("frequencies.txt", "trip_id", optional=True) or set())
    if frequency and run.start_time is None:
        ctx.problem(f"{where}.start_time", "required-missing",
                    "start_time is required for a trip in frequencies.txt, and the id needs it; it is skipped",
                    "frequencies.txt の便では start_time が必須で、id にも使うため、使いません")
        return None
    day = run.start_date
    if day is None and when is not None:
        service_day = ctx.timetable.service_day(run.trip_id, when, seconds(run.start_time) if frequency else None)
        day = service_day.isoformat() if service_day else None
    if day is None:
        ctx.problem(f"{where}.start_date", "no-key",
                    "the service day is needed for the id: there is no start_date, and the static feed's calendar "
                    "does not give one for this trip at this time (or --static is not given); it is skipped",
                    "id に運行日が必要ですが、start_date が無く、静的フィードのカレンダーからもこの時刻のこの便の"
                    "運行日が決まらない（または --static が無い）ため、使いません")
        return None
    if frequency:
        return (run.trip_id, day, *run.start_time.split(":"))  # …:<service day>:08:10:00, as the catalog
    return (run.trip_id, day)
