"""TripUpdate from GTFS Realtime (#375)."""

from __future__ import annotations

import json

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.realtime import convert
from datamodels_gtfs.realtime.proto import feed_message_class
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
EXAMPLE_TIME = 1784071355  # 2026-07-15T08:22:35+09:00
MIDNIGHT = 1784041200  # 2026-07-15T00:00:00+09:00
TOEI = "8000020130001-toeitrain"
CALENDAR = ("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
            "平日,1,1,1,1,1,0,0,20260401,20270331\n")
STATIC = {
    "trips.txt": "route_id,service_id,trip_id\n2,平日,weekday_0805_2\n2,平日,F1\n2,平日,late\n",
    "routes.txt": "route_id,route_type\n2,3\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n12_1,千代田保健所,35.0,139.0\n12_2,神保町,35.0,139.0\n",
    "calendar.txt": CALENDAR,
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                      "weekday_0805_2,08:19:00,08:19:00,12_2,5\n"
                      "weekday_0805_2,08:21:00,08:21:00,12_1,6\n"
                      "F1,08:00:00,08:00:00,12_2,1\nF1,08:05:00,08:06:00,12_1,2\n"
                      "late,23:50:00,23:50:00,12_2,1\nlate,24:20:00,24:20:00,12_1,2\n",
    "frequencies.txt": "trip_id,start_time,end_time,headway_secs\nF1,08:00:00,10:00:00,600\n",
}


def feed(*updates, header_time=None) -> bytes:
    """A FeedMessage with one FeedEntity per (id, fill) of ``updates``; ``fill`` sets the trip_update."""
    message = feed_message_class()()
    message.header.gtfs_realtime_version = "2.0"
    message.header.incrementality = 0  # FULL_DATASET, as GTFS-JP requires
    if header_time is not None:
        message.header.timestamp = header_time
    for entity_id, fill in updates:
        entity = message.entity.add()
        entity.id = entity_id
        fill(entity.trip_update)
    return message.SerializeToString()


def stop(tu, sequence, arrival=None, departure=None, stop_id=None, relationship=None):
    """Add a stop_time_update; ``arrival`` and ``departure`` are {field: value} of a StopTimeEvent."""
    update = tu.stop_time_update.add()
    if sequence is not None:
        update.stop_sequence = sequence
    if stop_id:
        update.stop_id = stop_id
    for name, event in (("arrival", arrival), ("departure", departure)):
        if event is not None:
            getattr(update, name).SetInParent()
            for field, value in event.items():
                setattr(getattr(update, name), field, value)
    if relationship is not None:
        update.schedule_relationship = relationship
    return update


def example(tu):
    """The catalog's example (models/transit/TripUpdate/examples/example.json)."""
    tu.trip.trip_id = "weekday_0805_2"
    tu.trip.route_id = "2"
    tu.trip.start_date = "20260715"
    tu.trip.schedule_relationship = 0  # SCHEDULED
    tu.vehicle.id = "kazaguruma-03"
    tu.timestamp = EXAMPLE_TIME
    stop(tu, 5, {"delay": 110, "time": EXAMPLE_TIME - 105, "uncertainty": 0},
         {"delay": 115, "time": EXAMPLE_TIME - 100, "uncertainty": 0})
    stop(tu, 6, {"delay": 125, "time": EXAMPLE_TIME + 30, "uncertainty": 60},
         {"delay": 125, "time": EXAMPLE_TIME + 30, "uncertainty": 60}, stop_id="12_1")


def run(data, static=None, normalized=False, key=KEY):
    problems = Problems()
    if static is None:
        return list(convert(data, key, None, ["TripUpdate"], normalized, problems, "tu.pb")), problems
    with Feed(static) as f:
        return list(convert(data, key, f, ["TripUpdate"], normalized, problems, "tu.pb")), problems


def found(problems):
    return [(p.code, p.column, p.level) for p in problems]


def test_catalog_example(make_feed, schemas):
    entities, problems = run(feed(("e1", example)), make_feed(STATIC))
    # A copy of models/transit/TripUpdate/examples/example.json in geolonia/datamodels
    expected = json.loads((FIXTURES / "realtime" / "tripupdate-example.json").read_text("utf-8"))
    assert entities == [expected]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []


def test_normalized_observed_at(schemas):
    (entity,), _ = run(feed(("e1", example)), normalized=True)
    observed = "2026-07-15T08:22:35+09:00"
    assert entity["stopTimeUpdates"]["observedAt"] == observed
    assert entity["stopTimeUpdates"]["value"][0]["stopSequence"] == 5
    assert "observedAt" not in entity["trip"] and "observedAt" not in entity["timestamp"]
    assert errors(entity, schemas) == []


def test_toei_train_delay_derived(schemas):
    """The Toei feed gives time but no delay; with the static feed, delay is worked out (2026-12-03)."""
    data = (FIXTURES / "realtime" / "toei-train-trip-update.pb").read_bytes()
    entities, problems = run(data, key=TOEI)
    assert len(entities) == 3
    missing = [p for p in problems if p.column == "entity 100561H0: trip_update.stop_time_update"]
    assert [(p.code, p.level) for p in missing] == [("required-missing", "error")]
    assert "with --static" in missing[0].en

    entities, problems = run(data, FIXTURES / "realtime" / "toei-train-static", key=TOEI)
    first = entities[0]
    assert first["id"] == f"urn:ngsi-ld:TripUpdate:{TOEI}:100561H0:2026-12-02"
    # stop 1: scheduled 07:27:00 arrival and 07:27:00 departure, predicted 07:25:29 and 07:27:59
    assert first["stopTimeUpdates"][0]["arrival"] == {"delay": -91, "time": "2026-12-02T07:25:29+09:00",
                                                      "uncertainty": 30}
    assert errors(first, schemas) == []
    assert sorted(p for p in found(problems) if p[2] == "warning") == [
        ("derived", f"entity {e}: trip_update.stop_time_update", "warning") for e in ("100561H0", "310731T0",
                                                                                     "60030500")]
    errors_left = {p.column.split(":")[0]: p.en for p in problems if p.level == "error"}
    # 310731T0: stops 2 to 4 have no time in stop_times.txt (not timepoints), so no delay there
    assert "stop_times.txt has no scheduled time" in errors_left["entity 310731T0"]
    assert "arrival is required" in errors_left["entity 60030500"]  # the feed leaves some arrivals out


def test_service_day_from_the_calendar(make_feed):
    def no_date(tu):
        example(tu)
        tu.trip.ClearField("start_date")

    def after_midnight(tu):  # the 23:50 run of 14 July is still going at 00:10 on 15 July
        tu.trip.trip_id = "late"
        tu.timestamp = MIDNIGHT + 600
        stop(tu, 2, {"delay": 0, "time": MIDNIGHT + 1200, "uncertainty": 30},
             {"delay": 0, "time": MIDNIGHT + 1200, "uncertainty": 30})

    def frequency(tu):  # the 09:10 run of F1; delay worked out from start_time, not the timetable's 08:00
        tu.trip.trip_id = "F1"
        tu.trip.start_time = "09:10:00"
        tu.timestamp = MIDNIGHT + 9 * 3600 + 900
        stop(tu, 2, {"time": MIDNIGHT + 9 * 3600 + 960, "uncertainty": 30},
             {"time": MIDNIGHT + 9 * 3600 + 1020, "uncertainty": 30})

    entities, problems = run(feed(("a", no_date), ("b", after_midnight), ("c", frequency)), make_feed(STATIC))
    assert [e["id"].split(":", 4)[4] for e in entities] == [
        "weekday_0805_2:2026-07-15", "late:2026-07-14", "F1:2026-07-15:09:10:00"]
    assert "tripStartDate" not in entities[0]
    # F1 at 09:10 + 5 minutes = 09:15 arrival (09:16 departure); predicted 09:16 and 09:17
    assert entities[2]["stopTimeUpdates"][0]["arrival"]["delay"] == 60
    assert entities[2]["stopTimeUpdates"][0]["departure"]["delay"] == 60
    assert found(problems) == [("derived", "entity c: trip_update.stop_time_update", "warning")]

    no_service = STATIC | {"calendar.txt": CALENDAR.splitlines()[0] + "\n"}  # no day the trip runs on
    entities, problems = run(feed(("a", no_date)), make_feed(no_service))
    assert entities == []
    assert found(problems) == [("no-key", "entity a: trip_update.trip.start_date", "error")]


def test_time_from_delay(make_feed, schemas):
    def delay_only(tu):
        example(tu)
        for update in tu.stop_time_update:
            update.arrival.ClearField("time")
            update.departure.ClearField("time")

    (entity,), problems = run(feed(("a", delay_only)), make_feed(STATIC))
    assert entity["stopTimeUpdates"][1]["arrival"]["time"] == "2026-07-15T08:23:05+09:00"  # 08:21:00 + 125 s
    assert found(problems) == [("derived", "entity a: trip_update.stop_time_update", "warning")]
    assert "time at 4 stop events" in next(iter(problems)).en
    assert errors(entity, schemas) == []


def test_problems(make_feed):
    def duplicated(tu):
        example(tu)
        tu.trip.schedule_relationship = 6  # DUPLICATED (D14): skipped, its id would be the original's

    def no_trip(tu):
        tu.trip.route_id = "2"
        stop(tu, 1, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0})

    def new_trip(tu):
        tu.trip.trip_id = "N1"  # not in trips.txt, as a NEW trip is
        tu.trip.start_date = "20260715"
        tu.trip.schedule_relationship = 8  # NEW: route_id and every stop_id required
        tu.timestamp = EXAMPLE_TIME
        stop(tu, 1, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0, "scheduled_time": EXAMPLE_TIME},
             {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0})

    def messy(tu):
        tu.trip.trip_id = "weekday_0805_2"
        tu.trip.start_date = "20260716"
        stop(tu, 6, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 30, "scheduled_time": EXAMPLE_TIME},
             {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": -1})
        stop(tu, 5, None, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0}, stop_id="12_1")
        stop(tu, 6, None, None, relationship=1)  # SKIPPED: no events needed
        stop(tu, None, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0})
        stop(tu, 7, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0}, relationship=2)  # NO_DATA with arrival
        stop(tu, 9, None, None, relationship=3)  # UNSCHEDULED in a scheduled trip

    def canceled(tu):
        tu.trip.trip_id = "F1"
        tu.trip.start_date = "20260715"
        tu.trip.start_time = "08:10:00"
        tu.trip.schedule_relationship = 3  # CANCELED: no stops needed

    def again(tu):
        example(tu)

    entities, problems = run(feed(("a", duplicated), ("b", no_trip), ("c", new_trip), ("d", messy),
                                  ("e", canceled), ("f", example), ("g", again)), make_feed(STATIC))
    assert [e["id"].split(":", 4)[4] for e in entities] == [
        "N1:2026-07-15", "weekday_0805_2:2026-07-16", "F1:2026-07-15:08:10:00", "weekday_0805_2:2026-07-15"]
    new, messy_entity, cancel = entities[0], entities[1], entities[2]
    assert new["trip"] == f"urn:ngsi-ld:Trip:{KEY}:N1"  # not reported as missing from trips.txt
    assert new["stopTimeUpdates"][0]["arrival"]["scheduledTime"] == "2026-07-15T08:22:35+09:00"
    assert [u["stopSequence"] for u in messy_entity["stopTimeUpdates"]] == [5, 6, 7, 9]  # sorted, 6 once
    assert "scheduledTime" not in messy_entity["stopTimeUpdates"][1]["arrival"]
    assert "uncertainty" not in messy_entity["stopTimeUpdates"][1]["departure"]
    assert "arrival" not in messy_entity["stopTimeUpdates"][2]
    assert "stopScheduleRelationship" not in messy_entity["stopTimeUpdates"][3]
    assert "stopTimeUpdates" not in cancel
    assert found(problems) == [
        ("not-allowed", "entity a: trip_update.trip.schedule_relationship", "error"),
        ("required-missing", "entity b: trip_update.trip.trip_id", "error"),
        ("required-missing", "entity c: trip_update.trip.route_id", "error"),
        ("required-missing", "entity c: trip_update.stop_time_update[0].stop_id", "error"),
        ("not-allowed", "entity d: trip_update.stop_time_update[0].arrival.scheduled_time", "error"),
        ("out-of-range", "entity d: trip_update.stop_time_update[0].departure.uncertainty", "error"),
        ("ref-missing", "entity d: trip_update.stop_time_update[1].stop_id", "error"),
        ("required-missing", "entity d: trip_update.stop_time_update[1].arrival", "error"),
        ("required-missing", "entity d: trip_update.stop_time_update[3].stop_sequence", "error"),
        ("ref-missing", "entity d: trip_update.stop_time_update[4].stop_sequence", "error"),
        ("not-allowed", "entity d: trip_update.stop_time_update[4].arrival", "warning"),
        ("ref-missing", "entity d: trip_update.stop_time_update[5].stop_sequence", "error"),
        ("not-allowed", "entity d: trip_update.stop_time_update[5].schedule_relationship", "error"),
        ("required-missing", "entity d: trip_update.stop_time_update[5].arrival", "error"),
        ("required-missing", "entity d: trip_update.stop_time_update[5].departure", "error"),
        ("not-sorted", "entity d: trip_update.stop_time_update", "warning"),
        ("duplicate-id", "entity d: trip_update.stop_time_update", "error"),
        ("required-missing", "entity d: trip_update.timestamp", "error"),
        ("duplicate-id", "entity g", "error"),
    ]


def test_cli(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    pb = FIXTURES / "realtime" / "toei-train-trip-update.pb"
    out = tmp_path / "tu.jsonl"
    assert main(["realtime", str(pb), "--feed-key", TOEI, "--static", str(FIXTURES / "realtime" / "toei-train-static"),
                 "--type", "TripUpdate", "-o", str(out)]) == 1
    assert len(out.read_text("utf-8").splitlines()) == 3
    assert "3 entities" in capsys.readouterr().err


# From the self-review

def test_odd_timetables_and_times(make_feed):
    static = STATIC | {
        "trips.txt": STATIC["trips.txt"] + "2,平日,F2\n",
        "stop_times.txt": STATIC["stop_times.txt"].replace("F1,08:00:00,08:00:00,12_2,1",
                                                           "F1,07:58:00,08:00:00,12_2,1")
        + "F2,,,12_2,1\nF2,,,12_1,2\n",
        "frequencies.txt": STATIC["frequencies.txt"] + "F2,08:00:00,10:00:00,600\n",
    }

    def far_future(tu):  # no start_date and a time no date can hold: no-key, not a crash
        tu.trip.trip_id = "late"
        tu.timestamp = 2**40
        stop(tu, 2, {"delay": 0, "time": MIDNIGHT, "uncertainty": 0}, {"delay": 0, "time": MIDNIGHT, "uncertainty": 0})

    def blank_times(tu):  # a frequencies.txt trip whose stop_times.txt has no times
        tu.trip.trip_id = "F2"
        tu.trip.start_date = "20260715"
        tu.trip.start_time = "08:10:00"
        stop(tu, 1, {"time": MIDNIGHT + 8 * 3600 + 600, "uncertainty": 0},
             {"time": MIDNIGHT + 8 * 3600 + 600, "uncertainty": 0})

    def first_stop(tu):  # offsets count from the first stop's departure (08:00), not its arrival (07:58)
        tu.trip.trip_id = "F1"
        tu.trip.start_date = "20260715"
        tu.trip.start_time = "08:10:00"
        stop(tu, 1, {"time": MIDNIGHT + 8 * 3600 + 600, "uncertainty": 0},
             {"time": MIDNIGHT + 8 * 3600 + 600, "uncertainty": 0})

    def replacement(tu):  # stop 5 is another stop than in the timetable: nothing to work delay out from
        tu.trip.trip_id = "weekday_0805_2"
        tu.trip.start_date = "20260715"
        tu.trip.schedule_relationship = 5  # REPLACEMENT
        stop(tu, 5, {"delay": 60, "uncertainty": 0}, {"delay": 60, "uncertainty": 0}, stop_id="12_1")

    def canceled(tu):  # a CANCELED trip does not run: its stops are left out, with a warning
        tu.trip.trip_id = "weekday_0805_2"
        tu.trip.start_date = "20260716"
        tu.trip.schedule_relationship = 3
        stop(tu, 5)

    def no_run_near(tu):  # Sunday 00:10: the weekday run of Saturday doesn't exist, Monday's is 23 hours away
        tu.trip.trip_id = "late"
        tu.timestamp = MIDNIGHT + 4 * 86400 + 600  # 2026-07-19 (Sunday) 00:10
        stop(tu, 2, {"delay": 0, "time": MIDNIGHT, "uncertainty": 0}, {"delay": 0, "time": MIDNIGHT, "uncertainty": 0})

    entities, problems = run(feed(("a", far_future), ("b", blank_times), ("c", first_stop), ("d", replacement),
                                  ("e", canceled), ("f", no_run_near)), make_feed(static))
    by_trip = {e["id"].split(":", 4)[4]: e for e in entities}
    assert sorted(by_trip) == ["F1:2026-07-15:08:10:00", "F2:2026-07-15:08:10:00", "weekday_0805_2:2026-07-15",
                               "weekday_0805_2:2026-07-16"]
    first = by_trip["F1:2026-07-15:08:10:00"]["stopTimeUpdates"][0]
    assert (first["arrival"]["delay"], first["departure"]["delay"]) == (120, 0)
    assert "time" not in by_trip["weekday_0805_2:2026-07-15"]["stopTimeUpdates"][0]["arrival"]
    assert found(problems) == [
        ("no-key", "entity a: trip_update.trip.start_date", "error"),
        ("required-missing", "entity b: trip_update.stop_time_update", "error"),
        ("derived", "entity c: trip_update.stop_time_update", "warning"),
        ("required-missing", "entity d: trip_update.stop_time_update", "error"),
        ("not-allowed", "entity e: trip_update.stop_time_update", "warning"),
        ("no-key", "entity f: trip_update.trip.start_date", "error"),
    ]
    assert "stopTimeUpdates" not in by_trip["weekday_0805_2:2026-07-16"]


# From CodeRabbit

def test_coderabbit_findings(make_feed):
    static = STATIC | {
        "trips.txt": STATIC["trips.txt"] + "2,平日,F3\n2,休日,weekday_only_tomorrow\n2,平日,no_times\n",
        "calendar.txt": CALENDAR + "休日,0,0,0,0,0,1,1,20260401,20270331\n",
        "calendar_dates.txt": "service_id,date,exception_type\n平日,2026715,2\n",  # not a date: ignored
        "stop_times.txt": STATIC["stop_times.txt"] + "F3,,,12_2,1\nF3,08:05:00,08:05:00,12_1,2\n",
        "frequencies.txt": STATIC["frequencies.txt"] + "F3,08:00:00,10:00:00,600\n",
    }

    def replacement(tu):  # the timetable's stop 5 is 12_2 at 08:19, but a REPLACEMENT trip has its own times
        tu.trip.trip_id = "weekday_0805_2"
        tu.trip.start_date = "20260716"
        tu.trip.schedule_relationship = 5
        stop(tu, 5, {"time": MIDNIGHT + 86400 + 8 * 3600 + 26 * 60, "uncertainty": 0},
             {"time": MIDNIGHT + 86400 + 8 * 3600 + 26 * 60, "uncertainty": 0}, stop_id="12_2")

    def unknown_start(tu):  # F3's first stop has no time: the 08:05 of stop 2 is no base for the 09:10 run
        tu.trip.trip_id = "F3"
        tu.trip.start_date = "20260715"
        tu.trip.start_time = "09:10:00"
        stop(tu, 2, {"delay": 0, "uncertainty": 0}, {"delay": 0, "uncertainty": 0})

    def no_times(tu):  # no stop_times.txt rows: no service day without start_date (on 15 July, not 14)
        tu.trip.trip_id = "no_times"
        tu.timestamp = EXAMPLE_TIME
        stop(tu, 1, {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0},
             {"delay": 0, "time": EXAMPLE_TIME, "uncertainty": 0})

    def skipped_stop_first(tu):  # the stop without stop_sequence (left out) does not pick the service day
        tu.trip.trip_id = "weekday_0805_2"
        stop(tu, None, {"delay": 0, "time": MIDNIGHT - 86400 + 8 * 3600, "uncertainty": 0})
        stop(tu, 4, {"time": MIDNIGHT - 86400 + 8 * 3600}, relationship=2)  # NO_DATA: its time is left out
        stop(tu, 5, {"delay": 60, "time": MIDNIGHT + 8 * 3600 + 20 * 60, "uncertainty": 0},
             {"delay": 60, "time": MIDNIGHT + 8 * 3600 + 20 * 60, "uncertainty": 0})

    def new_trip(tu):  # time from scheduled_time + delay; a scheduled_time no date can hold; no delay or time
        tu.trip.trip_id = "N1"
        tu.trip.route_id = "2"
        tu.trip.start_date = "20260715"
        tu.trip.schedule_relationship = 8
        tu.timestamp = EXAMPLE_TIME
        stop(tu, 1, {"delay": 60, "uncertainty": 0, "scheduled_time": EXAMPLE_TIME},
             {"delay": 60, "uncertainty": 0, "scheduled_time": 2**62}, stop_id="12_2")
        stop(tu, 2, {"uncertainty": 0, "scheduled_time": EXAMPLE_TIME},
             {"uncertainty": 0, "scheduled_time": EXAMPLE_TIME}, stop_id="12_1")

    entities, problems = run(feed(("a", replacement), ("b", unknown_start), ("c", no_times),
                                  ("d", skipped_stop_first), ("e", new_trip)), make_feed(static))
    by_id = {e["id"].split(":", 4)[4]: e for e in entities}
    assert sorted(by_id) == ["F3:2026-07-15:09:10:00", "N1:2026-07-15", "weekday_0805_2:2026-07-15",
                             "weekday_0805_2:2026-07-16"]
    assert "delay" not in by_id["weekday_0805_2:2026-07-16"]["stopTimeUpdates"][0]["arrival"]
    assert "time" not in by_id["F3:2026-07-15:09:10:00"]["stopTimeUpdates"][0]["arrival"]
    new = by_id["N1:2026-07-15"]["stopTimeUpdates"]
    assert new[0]["arrival"]["time"] == "2026-07-15T08:23:35+09:00" and "time" not in new[0]["departure"]
    by_problem = {(p.code, p.column): p for p in problems}
    assert sorted(by_problem) == sorted([
        ("required-missing", "entity a: trip_update.stop_time_update"),
        ("required-missing", "entity b: trip_update.stop_time_update"),
        ("no-key", "entity c: trip_update.trip.start_date"),
        ("required-missing", "entity d: trip_update.stop_time_update[0].stop_sequence"),
        ("not-allowed", "entity d: trip_update.stop_time_update[1].arrival"),
        ("ref-missing", "entity d: trip_update.stop_time_update[1].stop_sequence"),
        ("out-of-range", "entity e: trip_update.stop_time_update[0].departure.scheduled_time"),
        ("derived", "entity e: trip_update.stop_time_update"),
        ("required-missing", "entity e: trip_update.stop_time_update"),
    ])
    assert "scheduled_time" in by_problem[("required-missing", "entity a: trip_update.stop_time_update")].en
    assert "(scheduled_time;" in by_problem[("derived", "entity e: trip_update.stop_time_update")].en
    neither = by_problem[("required-missing", "entity e: trip_update.stop_time_update")].en
    assert "neither delay nor time" in neither and "without scheduled_time" in neither


def test_start_time_without_frequencies(make_feed):
    """A start_time on a trip of a feed without frequencies.txt (optional) is no reason to report it missing."""
    static = {k: v for k, v in STATIC.items() if k != "frequencies.txt"}

    def started(tu):
        example(tu)
        tu.trip.start_time = "08:05:00"

    entities, problems = run(feed(("a", started)), make_feed(static))
    assert len(entities) == 1 and found(problems) == []
