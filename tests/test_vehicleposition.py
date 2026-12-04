"""VehiclePosition from GTFS Realtime (#375)."""

from __future__ import annotations

import json

import pytest

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.realtime import FeedUnreadable, convert
from datamodels_gtfs.realtime.proto import feed_message_class
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
EXAMPLE_TIME = 1784071355  # 2026-07-15T08:22:35+09:00
STATIC = {
    "trips.txt": "route_id,service_id,trip_id\n2,平日,weekday_0805_2\n2,平日,F1\n",
    "routes.txt": "route_id,route_type\n2,3\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n12_1,千代田保健所,35.0,139.0\n",
    "frequencies.txt": "trip_id,start_time,end_time,headway_secs\nF1,08:00:00,10:00:00,600\n",
}


def feed(*vehicles, version="2.0", incrementality=0) -> bytes:
    """A FeedMessage with one FeedEntity per (id, {field: value}) of ``vehicles``."""
    message = feed_message_class()()
    message.header.gtfs_realtime_version = version
    if incrementality is not None:
        message.header.incrementality = incrementality
    for entity_id, fill in vehicles:
        entity = message.entity.add()
        entity.id = entity_id
        fill(entity.vehicle)
    return message.SerializeToString()


def example(vp):
    """The catalog's example (models/transit/VehiclePosition/examples/example.json)."""
    vp.trip.trip_id = "weekday_0805_2"
    vp.trip.route_id = "2"
    vp.trip.start_date = "20260715"
    vp.trip.schedule_relationship = 0  # SCHEDULED
    vp.vehicle.id = "kazaguruma-03"
    vp.vehicle.label = "3"
    vp.position.latitude = 35.69655
    vp.position.longitude = 139.75302
    vp.position.bearing = 225
    vp.position.speed = 4.2
    vp.current_stop_sequence = 6
    vp.stop_id = "12_1"
    vp.current_status = 0  # INCOMING_AT
    vp.timestamp = EXAMPLE_TIME
    vp.occupancy_status = 1  # MANY_SEATS_AVAILABLE


def run(data, static=None, normalized=False):
    problems = Problems()
    if static is None:
        return list(convert(data, KEY, None, normalized=normalized, problems=problems, source="vp.pb")), problems
    with Feed(static) as f:
        return list(convert(data, KEY, f, normalized=normalized, problems=problems, source="vp.pb")), problems


def found(problems):
    return [(p.code, p.column, p.level) for p in problems]


def test_catalog_example(make_feed, schemas):
    entities, problems = run(feed(("e1", example)), make_feed(STATIC))
    # A copy of models/transit/VehiclePosition/examples/example.json in geolonia/datamodels
    expected = json.loads((FIXTURES / "realtime" / "vehicleposition-example.json").read_text("utf-8"))
    assert entities == [expected]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []


def test_normalized_observed_at(schemas):
    (entity,), _ = run(feed(("e1", example)), normalized=True)
    observed = "2026-07-15T08:22:35+09:00"
    assert entity["timestamp"] == {"type": "Property", "value": {"@type": "DateTime", "@value": observed}}
    assert entity["tripStartDate"] == {"type": "Property", "value": {"@type": "Date", "@value": "2026-07-15"}}
    assert entity["location"]["observedAt"] == observed and entity["speed"]["observedAt"] == observed
    assert "observedAt" not in entity["trip"] and "observedAt" not in entity["vehicleId"]
    assert entity["trip"] == {"type": "Relationship", "object": f"urn:ngsi-ld:Trip:{KEY}:weekday_0805_2"}
    assert errors(entity, schemas) == []


def test_toei_train_snapshot(schemas):
    problems = Problems()
    data = (FIXTURES / "realtime" / "toei-train-vehicle.pb").read_bytes()
    entities = list(convert(data, "8000020130001-toeitrain", problems=problems))
    assert len(entities) == 139 and len(problems) == 0
    assert entities[0]["id"] == "urn:ngsi-ld:VehiclePosition:8000020130001-toeitrain:100561H0"
    assert entities[0]["location"] == {"type": "Point", "coordinates": [139.7758, 35.6818]}  # no float32 noise
    assert all(errors(e, schemas) == [] for e in entities)


def test_key_without_vehicle_id(make_feed):
    def by_trip(vp):
        vp.trip.trip_id = "weekday_0805_2"
        vp.trip.start_date = "20260715"
        vp.position.latitude, vp.position.longitude = 35.0, 139.0
        vp.current_stop_sequence = 1
        vp.timestamp = EXAMPLE_TIME

    def frequency(vp):
        by_trip(vp)
        vp.trip.trip_id = "F1"
        vp.trip.start_time = "8:10:00"

    def frequency_without_time(vp):
        by_trip(vp)
        vp.trip.trip_id = "F1"

    def no_date(vp):
        by_trip(vp)
        vp.trip.ClearField("start_date")

    entities, problems = run(feed(("a", by_trip), ("b", frequency), ("c", frequency_without_time), ("d", no_date)),
                             make_feed(STATIC))
    assert [e["id"] for e in entities] == [
        f"urn:ngsi-ld:VehiclePosition:{KEY}:weekday_0805_2:2026-07-15",
        f"urn:ngsi-ld:VehiclePosition:{KEY}:F1:2026-07-15:08:10:00",  # as the TripUpdate id (D13)
    ]
    assert entities[1]["tripStartTime"] == "08:10:00"
    assert found(problems) == [
        ("required-missing", "entity c: vehicle.trip.start_time", "error"),
        ("no-key", "entity d: vehicle.trip.start_date", "error"),  # no calendar to give the service day
    ]
    calendar = {"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,"
                                "end_date\n平日,1,1,1,1,1,0,0,20260401,20270331\n",
                "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                                  "weekday_0805_2,08:19:00,08:19:00,12_2,5\n"}
    (entity,), problems = run(feed(("d", no_date)), make_feed(STATIC | calendar))
    assert entity["id"] == f"urn:ngsi-ld:VehiclePosition:{KEY}:weekday_0805_2:2026-07-15"  # from the calendar
    assert "tripStartDate" not in entity and len(problems) == 0


def test_problems(make_feed):
    def duplicated(vp):
        example(vp)
        vp.trip.schedule_relationship = 6  # DUPLICATED: not accepted yet (D14)

    def off_the_earth(vp):
        example(vp)
        vp.vehicle.id = "v2"
        vp.position.latitude = 95
        vp.position.bearing = 400
        vp.ClearField("timestamp")
        vp.ClearField("current_stop_sequence")

    def unknown(vp):
        example(vp)
        vp.vehicle.id = "v3"
        vp.trip.trip_id = "T9"
        vp.stop_id = "S9"
        vp.trip.start_date = "20261340"

    def extra_trip(vp):
        vp.vehicle.id = "v4"
        vp.trip.route_id = "2"
        vp.timestamp = EXAMPLE_TIME

    entities, problems = run(feed(("a", duplicated), ("b", off_the_earth), ("c", unknown), ("d", extra_trip),
                                  ("e", example)), make_feed(STATIC))
    assert [e["id"].rsplit(":", 1)[1] for e in entities] == ["kazaguruma-03", "v2", "v3", "v4"]
    assert "scheduleRelationship" not in entities[0]
    assert "location" not in entities[1] and "bearing" not in entities[1] and "speed" in entities[1]
    assert entities[2]["trip"] == f"urn:ngsi-ld:Trip:{KEY}:T9"  # still written
    assert "trip" not in entities[3] and entities[3]["route"] == f"urn:ngsi-ld:Route:{KEY}:2"
    assert found(problems) == [
        ("not-allowed", "entity a: vehicle.trip.schedule_relationship", "error"),
        ("out-of-range", "entity b: vehicle.position", "error"),
        ("out-of-range", "entity b: vehicle.position.bearing", "error"),
        ("required-missing", "entity b: vehicle.current_stop_sequence", "error"),
        ("required-missing", "entity b: vehicle.timestamp", "error"),
        ("ref-missing", "entity c: vehicle.trip.trip_id", "error"),
        ("not-date", "entity c: vehicle.trip.start_date", "error"),
        ("ref-missing", "entity c: vehicle.stop_id", "error"),
        ("required-missing", "entity d: vehicle.trip.trip_id", "warning"),  # an extra trip keeps its route
        ("required-missing", "entity d: vehicle.position", "warning"),
        ("duplicate-id", "entity e", "error"),
    ]


def test_header():
    _, problems = run(feed(("a", example), version="1.0", incrementality=1))
    assert found(problems) == [("not-allowed", "header.gtfs_realtime_version", "warning"),
                               ("not-allowed", "header.incrementality", "warning")]


def test_not_a_feed():
    with pytest.raises(FeedUnreadable):
        run(b"\xff\xff not protobuf")
    with pytest.raises(FeedUnreadable):  # an empty file parses as a message without the required header
        run(b"")
    _, problems = run(feed(("a", example), incrementality=None))
    assert found(problems) == [("required-missing", "header.incrementality", "warning")]


def test_cli(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    pb = FIXTURES / "realtime" / "toei-train-vehicle.pb"
    out = tmp_path / "vp.jsonl"
    assert main(["realtime", str(pb), "--feed-key", "8000020130001-toeitrain", "--normalized", "-o", str(out)]) == 0
    assert len(out.read_text("utf-8").splitlines()) == 139
    assert "139 entities, 0 errors, 0 warnings" in capsys.readouterr().err
    bad = tmp_path / "bad.pb"
    bad.write_bytes(b"\xff\xff")
    assert main(["realtime", str(bad), "--feed-key", "k", "-o", str(tmp_path / "x.jsonl")]) == 2
    assert not (tmp_path / "x.jsonl").exists()


# From the self-review

def test_values_that_cannot_be_written(make_feed):
    def infinite(vp):
        example(vp)
        vp.position.speed = float("inf")
        vp.position.odometer = float("nan")

    def far_future(vp):
        example(vp)
        vp.vehicle.id = "v2"
        vp.timestamp = 2**63

    def zero_time(vp):
        example(vp)
        vp.vehicle.id = "v3"
        vp.timestamp = 0

    def empty_ids(vp):
        example(vp)
        vp.ClearField("vehicle")
        vp.trip.trip_id = ""
        vp.trip.route_id = ""
        vp.stop_id = ""

    entities, problems = run(feed(("a", infinite), ("b", far_future), ("c", zero_time), ("d", empty_ids)),
                             make_feed(STATIC))
    for line in entities:
        json.loads(json.dumps(line, allow_nan=False))  # every value is valid JSON
    assert "speed" not in entities[0] and "odometer" not in entities[0]
    assert "timestamp" not in entities[1]
    assert entities[2]["timestamp"] == "1970-01-01T09:00:00+09:00"
    assert len(entities) == 3  # empty trip_id: no key; empty route_id and stop_id are unset
    assert found(problems) == [
        ("out-of-range", "entity a: vehicle.position.odometer", "error"),
        ("out-of-range", "entity a: vehicle.position.speed", "error"),
        ("out-of-range", "entity b: vehicle.timestamp", "error"),
        ("out-of-range", "entity c: vehicle.timestamp", "warning"),
        ("required-missing", "entity d: vehicle.trip.trip_id", "warning"),
        ("no-key", "entity d: vehicle.vehicle.id", "error"),
    ]


# From CodeRabbit on #10

def test_start_time_without_static_feed(make_feed):
    def run_at(start):
        def fill(vp):
            vp.trip.trip_id = "F1"
            vp.trip.start_date = "20260715"
            if start:
                vp.trip.start_time = start
            vp.position.latitude, vp.position.longitude = 35.0, 139.0
            vp.current_stop_sequence = 1
            vp.timestamp = EXAMPLE_TIME
        return fill

    # Without --static, two runs of F1 would get one id: they are skipped, not merged.
    entities, problems = run(feed(("a", run_at("08:10:00")), ("b", run_at("08:20:00")), ("c", run_at(None)),
                                  ("d", run_at("08:10"))))  # an invalid start_time is still a start_time
    assert [e["id"] for e in entities] == [f"urn:ngsi-ld:VehiclePosition:{KEY}:F1:2026-07-15"]
    assert found(problems) == [("no-key", "entity a: vehicle.trip.start_time", "error"),
                               ("no-key", "entity b: vehicle.trip.start_time", "error"),
                               ("not-time", "entity d: vehicle.trip.start_time", "error"),
                               ("no-key", "entity d: vehicle.trip.start_time", "error")]
    entities, _ = run(feed(("a", run_at("08:10:00")), ("b", run_at("08:20:00"))), make_feed(STATIC))
    assert [e["id"].rsplit(":", 3)[1] for e in entities] == ["08", "08"] and len({e["id"] for e in entities}) == 2


def test_static_feed_without_the_file(make_feed):
    entities, problems = run(feed(("a", example)), make_feed({"routes.txt": STATIC["routes.txt"]}))
    assert entities[0]["trip"].endswith(":weekday_0805_2")  # still written
    assert sorted(p.en.split(";")[0] for p in problems if p.code == "missing-file") == [
        "the static feed has no stops.txt", "the static feed has no trips.txt"]  # frequencies.txt is optional


def test_types():
    data = feed(("a", example))
    assert len(run_types(data, [])) == len(run_types(data, iter(()))) == len(run_types(data, None)) == 1


def run_types(data, types):
    return list(convert(data, KEY, None, types, problems=Problems()))


def test_service_day_of_a_time_out_of_range(make_feed):
    def far_future(vp):
        vp.trip.trip_id = "weekday_0805_2"
        vp.position.latitude, vp.position.longitude = 35.0, 139.0
        vp.current_stop_sequence = 1
        vp.timestamp = 2**40

    calendar = {"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,"
                                "end_date\n平日,1,1,1,1,1,0,0,20260401,20270331\n"}
    entities, problems = run(feed(("a", far_future)), make_feed(STATIC | calendar))
    assert entities == [] and ("no-key", "entity a: vehicle.trip.start_date", "error") in found(problems)
