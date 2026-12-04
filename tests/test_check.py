"""datamodels-gtfs check: GTFS-JP rules a schema cannot check, over saved snapshots."""

from __future__ import annotations

import json
import os

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.realtime.check import Snapshot, check, parse_time

from .conftest import FIXTURES
from .test_tripupdate import EXAMPLE_TIME, KEY, STATIC, example, feed, found, run

TOEI = "8000020130001-toeitrain"


def checked(data, static=None, fetched_at=EXAMPLE_TIME, source="tu.pb"):
    problems = Problems()
    snapshot = Snapshot(data, fetched_at, source)
    if static is None:
        return check([snapshot], KEY, None, problems), problems
    with Feed(static) as f:
        return check([snapshot], KEY, f, problems), problems


def test_parse_time():
    assert parse_time("2026-07-15T08:22:35+09:00") == EXAMPLE_TIME
    assert parse_time("2026-07-15T08:22:35") == EXAMPLE_TIME  # JST without an offset
    assert parse_time("2026-07-14T23:22:35Z") == EXAMPLE_TIME
    assert parse_time(str(EXAMPLE_TIME)) == EXAMPLE_TIME


def test_freshness(make_feed):
    data = feed(("e1", example), header_time=EXAMPLE_TIME)
    assert len(checked(data, fetched_at=EXAMPLE_TIME + 600)[1]) == 0  # unchanged for 10 minutes: allowed
    assert found(checked(data, fetched_at=EXAMPLE_TIME + 601)[1]) == [("stale", "header.timestamp", "error")]
    assert found(checked(data, fetched_at=EXAMPLE_TIME - 31)[1]) == [("out-of-range", "header.timestamp", "warning")]
    count, problems = checked(feed(("e1", example)))
    assert count == 1 and found(problems) == [("required-missing", "header.timestamp", "error")]


def test_rules(make_feed):
    def passed(tu):  # the catalog's example, with uncertainty left at 60 on the stop it has passed
        example(tu)
        tu.stop_time_update[0].arrival.uncertainty = 60
        tu.stop_time_update[0].departure.uncertainty = 30

    def inconsistent(tu):  # 08:19 + 110 s is 08:20:50, not the 08:21:50 sent
        example(tu)
        tu.vehicle.id = "other"
        tu.trip.start_date = "20260716"
        tu.timestamp = EXAMPLE_TIME + 86400
        for update in tu.stop_time_update:
            for event in (update.arrival, update.departure):
                event.time += 86400
        tu.stop_time_update[0].arrival.time += 60

    data = feed(("a", passed), ("b", inconsistent), header_time=EXAMPLE_TIME)
    _, problems = checked(data, make_feed(STATIC))
    assert found(problems) == [
        ("uncertain-passed", "entity a: trip_update.stop_time_update", "error"),
        ("inconsistent-delay", "entity b: trip_update.stop_time_update", "error"),
    ]
    assert "at 2 stop events" in problems.errors[0].en and "at 1 stop events" in problems.errors[1].en
    assert run(data, make_feed(STATIC))[1].errors == []  # realtime converts; only check applies the rules
    _, problems = checked(feed(("e1", example), header_time=EXAMPLE_TIME), make_feed(STATIC))
    assert len(problems) == 0  # the catalog's example keeps both rules


def test_without_static():
    def no_delay(tu):
        example(tu)
        tu.stop_time_update[1].arrival.ClearField("delay")

    _, problems = checked(feed(("e1", no_delay), header_time=EXAMPLE_TIME))
    assert [p.code for p in problems] == ["required-missing"]  # no timetable: nothing to compare with


def test_cli(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    pb = FIXTURES / "realtime" / "toei-train-trip-update.pb"
    static = str(FIXTURES / "realtime" / "toei-train-static")
    out = tmp_path / "problems.json"
    status = main(["check", str(pb), "--feed-key", TOEI, "--static", static, "--fetched-at",
                   "2026-12-02T07:39:20+09:00", "--problems-json", str(out)])
    assert status == 1
    codes = {p["code"] for p in json.loads(out.read_text("utf-8"))}
    assert "uncertain-passed" in codes and "stale" not in codes
    assert "3 entities" in capsys.readouterr().err

    copy = tmp_path / "copy.pb"
    copy.write_bytes(pb.read_bytes())
    assert main(["check", str(pb), str(copy), "--feed-key", TOEI, "--fetched-at", "0"]) == 2  # one snapshot only
    os.utime(copy, (0, 0))  # "fetched" in 1970: the feed seems to come from the future
    main(["check", str(copy), "--feed-key", TOEI])
    assert "a clock is wrong" in capsys.readouterr().err
    bad = tmp_path / "bad.pb"
    bad.write_bytes(b"not a feed")
    assert main(["check", str(bad), "--feed-key", TOEI]) == 2
    assert "bad.pb: not a GTFS Realtime feed" in capsys.readouterr().err


def test_cli_paths(tmp_path, capsys):
    """From the CodeRabbit review: problems name the path as given; an unreadable file exits 2."""
    from datamodels_gtfs.cli import main

    pb = FIXTURES / "realtime" / "toei-train-trip-update.pb"
    for day in ("day1", "day2"):
        (tmp_path / day).mkdir()
        (tmp_path / day / "feed.pb").write_bytes(pb.read_bytes())
        os.utime(tmp_path / day / "feed.pb", (0, 0))
    main(["check", str(tmp_path / "day1" / "feed.pb"), str(tmp_path / "day2" / "feed.pb"), "--feed-key", TOEI])
    err = capsys.readouterr().err
    assert str(tmp_path / "day1" / "feed.pb") in err and str(tmp_path / "day2" / "feed.pb") in err
    assert main(["check", str(pb), str(tmp_path / "missing.pb"), "--feed-key", TOEI]) == 2
    assert "missing.pb" in capsys.readouterr().err


# From the self-review

def test_only_sent_values_and_no_skipped_stops(make_feed):
    def invalid_time(tu):  # time out of range: left out, derived from delay; not a passed stop of the feed's
        example(tu)
        tu.stop_time_update[0].arrival.time = 2**60
        tu.stop_time_update[0].arrival.uncertainty = 60

    def skipped(tu):  # a SKIPPED stop is not passed
        example(tu)
        tu.vehicle.id = "other"
        tu.trip.start_date = "20260716"
        tu.timestamp = EXAMPLE_TIME + 86400
        for update in tu.stop_time_update:
            for event in (update.arrival, update.departure):
                event.time += 86400
        tu.stop_time_update[0].schedule_relationship = 1
        tu.stop_time_update[0].arrival.uncertainty = 60

    _, problems = checked(feed(("a", invalid_time), ("b", skipped), header_time=EXAMPLE_TIME), make_feed(STATIC))
    assert "uncertain-passed" not in {p.code for p in problems}


def test_fetched_at_errors(capsys):
    import pytest

    from datamodels_gtfs.cli import main

    for bad in ("-5", "1.5", "abc", "99999999999999999", ""):
        with pytest.raises(ValueError, match="--fetched-at"):
            parse_time(bad)
    pb = str(FIXTURES / "realtime" / "toei-train-trip-update.pb")
    assert main(["check", pb, "--feed-key", TOEI, "--fetched-at", "abc"]) == 2
    assert "--fetched-at: 'abc'" in capsys.readouterr().err
    assert main(["check", pb, pb, "--feed-key", TOEI, "--fetched-at", ""]) == 2  # given, though empty


# Alerts older than a week, trips that leave the feed too early

def alert_feed(*periods, header_time=EXAMPLE_TIME) -> bytes:
    from datamodels_gtfs.realtime.proto import feed_message_class

    message = feed_message_class()()
    message.header.gtfs_realtime_version = "2.0"
    message.header.incrementality = 0
    message.header.timestamp = header_time
    for i, (start, end) in enumerate(periods):
        entity = message.entity.add()
        entity.id = f"a{i}"
        alert = entity.alert
        alert.cause, alert.effect = 1, 1
        alert.informed_entity.add().route_id = "2"
        alert.header_text.translation.add(text="お知らせ", language="ja")
        alert.description_text.translation.add(text="お知らせ", language="ja")
        if start is not None or end is not None:
            period = alert.active_period.add()
            if start is not None:
                period.start = start
            if end is not None:
                period.end = end
    return message.SerializeToString()


def test_alert_old():
    week = 7 * 86400
    data = alert_feed((None, EXAMPLE_TIME - week - 1),  # ended over a week ago
                      (None, EXAMPLE_TIME - week),  # exactly a week: not older
                      (EXAMPLE_TIME - 30 * 86400, None),  # started a month ago, going on
                      (None, None),  # no period: always
                      (None, 0))  # an end of 0: taken as none
    _, problems = checked(data)
    assert [(p.code, p.column) for p in problems] == [("alert-old", "entity a0: alert.active_period")]


def moved(tu, days):
    """The catalog's example, ``days`` later (another run of the trip)."""
    example(tu)
    tu.trip.start_date = f"202607{15 + days}"
    tu.timestamp = EXAMPLE_TIME + days * 86400
    for update in tu.stop_time_update:
        for event in (update.arrival, update.departure):
            event.time += days * 86400


def snapshots(make_feed, *feeds, static=STATIC):
    problems = Problems()
    with Feed(make_feed(static)) as f:
        check([Snapshot(data, EXAMPLE_TIME + i, f"s{i}.pb") for i, data in enumerate(feeds)], KEY, f, problems)
    return [(p.code, p.file, p.column) for p in problems if p.code == "trip-dropped"]


def test_trip_dropped(make_feed):
    def last_stop_only(tu):  # stop 6 is the last: there at 08:23:05 by its own time
        example(tu)
        del tu.stop_time_update[0]

    def early_stop_only(tu):  # stop 5 only, left 115 s late: at the last stop (08:21) at 08:22:55, as the delay holds
        example(tu)
        del tu.stop_time_update[1]

    run = "urn:ngsi-ld:TripUpdate:" + KEY + ":weekday_0805_2:2026-07-15"
    by_own_time = feed(("a", last_stop_only), header_time=EXAMPLE_TIME)
    by_delay = feed(("a", early_stop_only), header_time=EXAMPLE_TIME)
    def other(tu):  # another trip: the feed is not empty
        example(tu)
        tu.trip.trip_id = "late"
        tu.trip.start_date = "20260714"

    at = {s: feed(("o", other), header_time=EXAMPLE_TIME + s) for s in (60, 79, 80)}  # 08:23:35, :54, :55
    assert snapshots(make_feed, by_own_time, at[60]) == [("trip-dropped", "s1.pb", run)]  # before 08:24:05
    assert snapshots(make_feed, by_delay, at[79]) == [("trip-dropped", "s1.pb", run)]  # before 08:23:55
    assert snapshots(make_feed, by_delay, at[80]) == []  # 1 minute after 08:22:55 is over
    alerts_only = alert_feed((None, None), header_time=EXAMPLE_TIME + 10)  # another feed: not compared
    assert snapshots(make_feed, by_own_time, alerts_only) == []
    assert snapshots(make_feed, by_own_time, alerts_only, by_own_time) == []  # still there in the next one
    assert snapshots(make_feed, by_own_time, feed(header_time=EXAMPLE_TIME + 10)) == []  # empty: any feed

    def unresolved(tu):  # still in the feed, though its id cannot be made (no start_date, no calendar day)
        last_stop_only(tu)
        tu.trip.ClearField("start_date")
        tu.timestamp = EXAMPLE_TIME + 4 * 86400  # a Sunday: the weekday service does not run
    assert snapshots(make_feed, by_own_time, feed(("a", unresolved), header_time=EXAMPLE_TIME + 60)) == []

    def canceled(tu):
        last_stop_only(tu)
        tu.trip.schedule_relationship = 3

    assert snapshots(make_feed, feed(("a", canceled), header_time=EXAMPLE_TIME), at[60]) == []
    problems = Problems()  # without the timetable, the last stop is not known
    check([Snapshot(by_own_time, EXAMPLE_TIME, "s0.pb"), Snapshot(at[60], EXAMPLE_TIME, "s1.pb")], KEY, None, problems)
    assert "trip-dropped" not in {p.code for p in problems}


def test_trip_dropped_coderabbit(make_feed):
    """From the CodeRabbit review of the trip-dropped rule."""
    from .test_tripupdate import stop

    def f1(start, stop_time):  # a run of F1 (frequencies.txt, every 10 minutes), on time at its first stop
        def fill(tu):
            tu.trip.trip_id, tu.trip.start_date, tu.trip.start_time = "F1", "20260715", start
            stop(tu, 1, {"delay": 0, "time": stop_time}, {"delay": 0, "time": stop_time})
        return fill

    at_0800, at_0810 = EXAMPLE_TIME - 1355, EXAMPLE_TIME - 755  # 08:22:35 - 22:35, - 12:35
    both = feed(("a", f1("08:00:00", at_0800)), ("b", f1("08:10:00", at_0810)), header_time=at_0800 + 120)
    later = feed(("b", f1("08:10:00", at_0810)), header_time=at_0800 + 180)  # 08:03: the 08:00 run is gone
    run_0800 = "urn:ngsi-ld:TripUpdate:" + KEY + ":F1:2026-07-15:08:00:00"
    # the 08:10 run of the same trip does not hide it: it arrives at 08:05
    assert snapshots(make_feed, both, later) == [("trip-dropped", "s1.pb", run_0800)]

    three_stops = dict(STATIC, **{"stop_times.txt": STATIC["stop_times.txt"]
                                  + "weekday_0805_2,08:25:00,08:25:00,12_2,7\n"})
    gone = feed(("o", lambda tu: (example(tu), setattr(tu.trip, "trip_id", "late"))), header_time=EXAMPLE_TIME + 60)
    run_0805 = "urn:ngsi-ld:TripUpdate:" + KEY + ":weekday_0805_2:2026-07-15"

    def skipped(tu):  # left stop 5 115 s late, skips stop 6: at stop 7 at 08:26:55
        example(tu)
        del tu.stop_time_update[1]
        stop(tu, 6, relationship=1)

    by_skipped = feed(("a", skipped), header_time=EXAMPLE_TIME)
    assert snapshots(make_feed, by_skipped, gone, static=three_stops) == [("trip-dropped", "s1.pb", run_0805)]

    def no_data(tu):  # no data from stop 6: the trip's delay does not hold after it
        skipped(tu)
        tu.stop_time_update[1].schedule_relationship = 2
        tu.delay = 600

    by_no_data = feed(("a", no_data), header_time=EXAMPLE_TIME)
    assert snapshots(make_feed, by_no_data, gone, static=three_stops) == []
