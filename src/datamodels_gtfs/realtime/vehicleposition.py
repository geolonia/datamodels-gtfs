"""FeedEntity.vehicle → VehiclePosition (models/transit/VehiclePosition in geolonia/datamodels; #375).

One entity per vehicle: urn:ngsi-ld:VehiclePosition:<feedKey>:<vehicle.id>. Without vehicle.id (optional
in GTFS-JP) the TripUpdate key <trip_id>:<service day>, followed by :<start time> for a trip in
frequencies.txt, is used (D3, D13). The service day is trip.start_date here; working it out from the
static feed when start_date is missing comes with TripUpdate (#1 step 8), so such a vehicle is reported
and skipped for now.
"""

from __future__ import annotations

import math
from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context, float32, iso_time

TYPE = "VehiclePosition"

KINDS = {
    "trip": "Relationship",
    "route": "Relationship",
    "tripStartDate": "Property",
    "tripStartTime": "Property",
    "scheduleRelationship": "Property",
    "vehicleId": "Property",
    "vehicleLabel": "Property",
    "licensePlate": "Property",
    "location": "GeoProperty",
    "bearing": "Property",
    "odometer": "Property",
    "speed": "Property",
    "currentStopSequence": "Property",
    "stop": "Relationship",
    "currentStatus": "Property",
    "timestamp": "Property",
    "congestionLevel": "Property",
    "occupancyStatus": "Property",
    "occupancyPercentage": "Property",
}

# What the vehicle measured at `timestamp`: in normalized form, timestamp is also their observedAt (D4).
OBSERVED = ("location", "bearing", "odometer", "speed", "currentStopSequence", "stop", "currentStatus",
            "congestionLevel", "occupancyStatus", "occupancyPercentage")

# Trip schedule relationships the catalog accepts; DUPLICATED is not accepted yet (D14).
SCHEDULE_RELATIONSHIPS = ("SCHEDULED", "ADDED", "UNSCHEDULED", "CANCELED", "REPLACEMENT", "DELETED", "NEW")


def enum_name(message, field: str) -> str:
    """The proto name of an enum field's value, as the proto3 JSON mapping writes it (D5)."""
    number = getattr(message, field)
    value = message.DESCRIPTOR.fields_by_name[field].enum_type.values_by_number.get(number)
    return value.name if value is not None else str(number)


def convert(ctx: Context, message) -> Iterator[dict]:
    seen: dict[str, str] = {}  # entity id → FeedEntity.id
    frequency_trips = ctx.static_ids("frequencies.txt", "trip_id", optional=True)
    if frequency_trips is None and ctx.static is not None:
        frequency_trips = set()  # a static feed without frequencies.txt: no trip runs by frequency
    for feed_entity in message.entity:
        if not feed_entity.HasField("vehicle"):
            continue
        where = f"entity {feed_entity.id}"
        entity = _entity(ctx, feed_entity.vehicle, where, frequency_trips)
        if entity is None:
            continue
        if entity["id"] in seen:
            ctx.problem(where, "duplicate-id", f"vehicle {entity['id']} is already in entity {seen[entity['id']]}; "
                        "this one is skipped", f"車両 {entity['id']} は entity {seen[entity['id']]} にもあるため、"
                        "こちらは使いません")
            continue
        seen[entity["id"]] = feed_entity.id
        yield entity


def _entity(ctx: Context, vp, where: str, frequency_trips: set[str] | None) -> dict | None:
    entity: dict = {"type": TYPE}
    trip_id = start_date = start_time = None
    if vp.HasField("trip"):
        trip = vp.trip
        if trip.trip_id:
            trip_id = trip.trip_id
            entity["trip"] = ctx.ref(f"{where}: vehicle.trip.trip_id", trip_id, "Trip", "trips.txt", "trip_id")
        else:  # unset or empty
            # GTFS-JP: a TripDescriptor has a trip_id; an extra trip without one leaves the trip out [JP].
            ctx.problem(f"{where}: vehicle.trip.trip_id", "required-missing",
                        "the trip has no trip_id; GTFS-JP requires it in a TripDescriptor (leave the trip out "
                        "for an extra trip whose trip_id is not known)",
                        "trip に trip_id がありません。GTFS-JP では TripDescriptor に trip_id が必須です"
                        "（trip_id の分からない臨時便では trip を省きます）", level="warning")
        if trip.route_id:
            entity["route"] = ctx.ref(f"{where}: vehicle.trip.route_id", trip.route_id, "Route", "routes.txt",
                                      "route_id")
        if trip.start_date:
            start_date = ctx.date(f"{where}: vehicle.trip.start_date", trip.start_date)
            if start_date is not None:
                entity["tripStartDate"] = start_date
        if trip.start_time:
            start_time = ctx.time(f"{where}: vehicle.trip.start_time", trip.start_time)
            if start_time is not None:
                entity["tripStartTime"] = start_time
        if trip.HasField("schedule_relationship"):
            relationship = enum_name(trip, "schedule_relationship")
            if relationship in SCHEDULE_RELATIONSHIPS:
                entity["scheduleRelationship"] = relationship
            else:
                ctx.problem(f"{where}: vehicle.trip.schedule_relationship", "not-allowed",
                            f"schedule_relationship {relationship} is not accepted yet (its own trip_id and times "
                            "are in the experimental TripProperties); it is left out",
                            f"schedule_relationship {relationship} はまだ受け付けません（増発便の trip_id と時刻は"
                            "実験的な TripProperties にあるため）。書きません")

    if vp.HasField("vehicle"):
        for attr, field in (("vehicleId", "id"), ("vehicleLabel", "label"), ("licensePlate", "license_plate")):
            if getattr(vp.vehicle, field):  # unset or empty: left out (the schema needs at least 1 character)
                entity[attr] = getattr(vp.vehicle, field)

    gtfs_id = _key(ctx, where, entity.get("vehicleId"), trip_id, start_date, start_time, frequency_trips,
                   start_time_sent=bool(vp.trip.start_time))
    if gtfs_id is None:
        return None
    entity["id"] = ctx.id(TYPE, *gtfs_id)

    if vp.HasField("position"):
        _position(ctx, entity, vp.position, where)
    else:
        ctx.problem(f"{where}: vehicle.position", "required-missing",
                    "the vehicle has no position; GTFS-JP requires it unless the position is unknown",
                    "車両に position がありません。位置が分からない場合を除き、GTFS-JP では必須です", level="warning")
    if vp.HasField("current_stop_sequence"):
        entity["currentStopSequence"] = vp.current_stop_sequence
    elif trip_id is not None:
        ctx.problem(f"{where}: vehicle.current_stop_sequence", "required-missing",
                    "current_stop_sequence is required when the trip is known (GTFS-JP)",
                    "便が分かるときは current_stop_sequence が必須です（GTFS-JP）")
    if vp.stop_id:
        entity["stop"] = ctx.ref(f"{where}: vehicle.stop_id", vp.stop_id, "Stop", "stops.txt", "stop_id")
    for attr, field in (("currentStatus", "current_status"), ("congestionLevel", "congestion_level"),
                        ("occupancyStatus", "occupancy_status")):
        if vp.HasField(field):
            entity[attr] = enum_name(vp, field)
    if vp.HasField("occupancy_percentage"):
        entity["occupancyPercentage"] = vp.occupancy_percentage
    if vp.HasField("timestamp"):
        timestamp = iso_time(vp.timestamp)
        if timestamp is None:
            ctx.problem(f"{where}: vehicle.timestamp", "out-of-range",
                        f"timestamp {vp.timestamp} is not a time that can be written; it is left out",
                        f"timestamp {vp.timestamp} は日時として書けない値です。書きません")
        else:
            entity["timestamp"] = timestamp
            if vp.timestamp == 0:
                ctx.problem(f"{where}: vehicle.timestamp", "out-of-range",
                            "timestamp is 0 (1970-01-01), which usually means it was not set",
                            "timestamp が 0（1970-01-01）です。設定されていないことが多い値です", level="warning")
    else:
        ctx.problem(f"{where}: vehicle.timestamp", "required-missing",
                    "timestamp is required: when the position was measured (GTFS-JP)",
                    "timestamp は必須です。位置を測った時刻です（GTFS-JP）")
    return ordered(entity, KINDS)


def _key(ctx: Context, where: str, vehicle_id: str | None, trip_id: str | None, start_date: str | None,
         start_time: str | None, frequency_trips: set[str] | None, start_time_sent: bool = False
         ) -> tuple[str, ...] | None:
    """The GTFS part of the id: vehicle.id, or the TripUpdate key (D3, D13).

    ``frequency_trips`` is None when it is not known (no static feed). A run with a start_time
    (``start_time_sent``, valid or not) cannot be keyed then, since a trip in frequencies.txt has the start
    time in its id and any other trip does not. A run without start_time is not a frequencies.txt run
    (GTFS-JP requires start_time for those).
    """
    if vehicle_id is not None:
        return (vehicle_id,)
    if trip_id is None or start_date is None:
        ctx.problem(f"{where}: vehicle.vehicle.id", "no-key",
                    "the vehicle has no vehicle.id, and no trip_id and start_date to make the id from; it is skipped "
                    "(the service day from the static feed comes later)",
                    "車両に vehicle.id が無く、id を作る trip_id と start_date もないため、使いません"
                    "（静的フィードから運行日を求める処理は今後対応します）")
        return None
    if frequency_trips is None and start_time_sent:
        # Whether the trip is in frequencies.txt decides whether the start time is part of the id (D13).
        ctx.problem(f"{where}: vehicle.vehicle.id", "no-key",
                    "the vehicle has no vehicle.id and a start_time; whether its trip is in frequencies.txt (so "
                    "the id has the start time) needs --static; it is skipped",
                    "車両に vehicle.id が無く start_time があります。便が frequencies.txt にあるか（id に始発時刻を"
                    "入れるか）を決めるには --static が必要なため、使いません")
        return None
    if trip_id in (frequency_trips or set()):
        if start_time is None:
            ctx.problem(f"{where}: vehicle.trip.start_time", "required-missing",
                        "start_time is required for a trip in frequencies.txt, and the id needs it; the vehicle is "
                        "skipped",
                        "frequencies.txt の便では start_time が必須で、id にも使うため、この車両は使いません")
            return None
        return (trip_id, start_date, *start_time.split(":"))  # …:<service day>:08:10:00, as the catalog
    return (trip_id, start_date)


def _position(ctx: Context, entity: dict, position, where: str) -> None:
    lat, lon = float32(position.latitude), float32(position.longitude)
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        entity["location"] = {"type": "Point", "coordinates": [lon, lat]}
    else:
        ctx.problem(f"{where}: vehicle.position", "out-of-range",
                    f"latitude {lat} / longitude {lon} is not a position on the earth; location is left out",
                    f"緯度 {lat}、経度 {lon} は地球上の位置ではありません。location は書きません")
    for attr, field, low, high, convert in (("bearing", "bearing", 0, 360, float32),
                                            ("odometer", "odometer", 0, float("inf"), float),
                                            ("speed", "speed", 0, float("inf"), float32)):
        if not position.HasField(field):
            continue
        value = convert(getattr(position, field))
        if math.isfinite(value) and low <= value <= high:
            entity[attr] = int(value) if value.is_integer() else value
        else:
            ctx.problem(f"{where}: vehicle.position.{field}", "out-of-range",
                        f"{field} {value} is not between {low:g} and {high:g}",
                        f"{field} {value} は {low:g} から {high:g} の範囲にありません")
