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
