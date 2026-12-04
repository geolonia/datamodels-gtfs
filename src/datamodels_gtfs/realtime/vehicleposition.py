"""FeedEntity.vehicle → VehiclePosition (models/transit/VehiclePosition in geolonia/datamodels; #375).

One entity per vehicle: urn:ngsi-ld:VehiclePosition:<feedKey>:<vehicle.id>. Without vehicle.id (optional
in GTFS-JP) the TripUpdate key <trip_id>:<service day>, followed by :<start time> for a trip in
frequencies.txt, is used (D3, D13); the service day is trip.start_date, or else the one the static
timetable gives for the vehicle's timestamp.
"""

from __future__ import annotations

import math
from collections.abc import Iterator

from ..ngsi import ordered
from .context import Context, float32, iso_time
from .descriptors import deleted, enum_name, read_trip, read_vehicle, run_key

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
# Properties with format date or date-time in the schema: typed in normalized form (catalog guide).
DATES = {"tripStartDate": "Date", "timestamp": "DateTime"}

# What the vehicle measured at `timestamp`: in normalized form, timestamp is also their observedAt (D4).
OBSERVED = ("location", "bearing", "odometer", "speed", "currentStopSequence", "stop", "currentStatus",
            "congestionLevel", "occupancyStatus", "occupancyPercentage")

def convert(ctx: Context, message) -> Iterator[dict]:
    # Vehicles without vehicle.id may need the timetable for their service day: read it in one pass.
    ctx.timetable.load({e.vehicle.trip.trip_id for e in message.entity if e.HasField("vehicle")
                        and not e.vehicle.vehicle.id and e.vehicle.trip.trip_id and not e.vehicle.trip.start_date})
    seen: dict[str, str] = {}  # entity id → FeedEntity.id
    for feed_entity in message.entity:
        if not feed_entity.HasField("vehicle"):
            continue
        where = f"entity {feed_entity.id}"
        if deleted(ctx, feed_entity, where):
            continue
        entity = _entity(ctx, feed_entity.vehicle, where)
        if entity is None:
            continue
        if entity["id"] in seen:
            ctx.problem(where, "duplicate-id", f"vehicle {entity['id']} is already in entity {seen[entity['id']]}; "
                        "this one is skipped", f"車両 {entity['id']} は entity {seen[entity['id']]} にもあるため、"
                        "こちらは使いません")
            continue
        seen[entity["id"]] = feed_entity.id
        yield entity


def _entity(ctx: Context, vp, where: str) -> dict | None:
    entity: dict = {"type": TYPE}
    run = None
    if vp.HasField("trip"):
        run = read_trip(ctx, entity, vp.trip, f"{where}: vehicle.trip")
        if run.trip_id is None:
            # GTFS-JP: a TripDescriptor has a trip_id; an extra trip without one leaves the trip out [JP].
            ctx.problem(f"{where}: vehicle.trip.trip_id", "required-missing",
                        "the trip has no trip_id; GTFS-JP requires it in a TripDescriptor (leave the trip out "
                        "for an extra trip whose trip_id is not known)",
                        "trip に trip_id がありません。GTFS-JP では TripDescriptor に trip_id が必須です"
                        "（trip_id の分からない臨時便では trip を省きます）", level="warning")
    if vp.HasField("vehicle"):
        read_vehicle(entity, vp.vehicle)
    trip_id = run.trip_id if run else None

    if "vehicleId" in entity:
        gtfs_id = (entity["vehicleId"],)
    elif trip_id is None:
        ctx.problem(f"{where}: vehicle.vehicle.id", "no-key",
                    "the vehicle has neither a vehicle.id nor a trip_id to make the id from; it is skipped",
                    "車両に id を作る vehicle.id も trip_id も無いため、使いません")
        return None
    else:
        gtfs_id = run_key(ctx, run, f"{where}: vehicle.trip", vp.timestamp if vp.HasField("timestamp") else None)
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
