"""ServiceAlert from GTFS Realtime (#375)."""

from __future__ import annotations

import json

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.realtime import convert
from datamodels_gtfs.realtime.proto import feed_message_class
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
TOEI = "8000020130001-toeitrain"
START = 1784073600  # 2026-07-15T09:00:00+09:00
END = 1784275200  # 2026-07-17T17:00:00+09:00
STATIC = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\nA1,千代田区,https://example.jp,Asia/Tokyo\n",
    "routes.txt": "route_id,route_type\n2,3\n",
    "trips.txt": "route_id,service_id,trip_id\n2,平日,weekday_0805_2\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n12_1,千代田保健所,35.0,139.0\n",
}


def feed(*alerts) -> bytes:
    message = feed_message_class()()
    message.header.gtfs_realtime_version = "2.0"
    message.header.incrementality = 0  # FULL_DATASET, as GTFS-JP requires
    for entity_id, fill in alerts:
        entity = message.entity.add()
        entity.id = entity_id
        fill(entity.alert)
    return message.SerializeToString()


def text(translated, **texts):
    for lang, value in texts.items():
        t = translated.translation.add()
        t.text = value
        if lang != "none":
            t.language = lang.replace("_", "-")


def example(alert):
    """The catalog's example (models/transit/ServiceAlert/examples/example.json)."""
    period = alert.active_period.add()
    period.start, period.end = START, END
    selector = alert.informed_entity.add()
    selector.route_id, selector.stop_id = "2", "12_1"
    alert.cause = 10  # CONSTRUCTION
    alert.effect = 9  # STOP_MOVED
    text(alert.header_text, ja="千代田保健所停留所の移設", en="Chiyoda Hokenjo stop moved")
    text(alert.description_text,
         ja="道路工事のため、7 月 15 日から 17 日まで、富士見・神保町ルートの千代田保健所停留所を"
            "約 30 m 先に移します。",
         en="Because of road works, the Chiyoda Hokenjo stop of the Fujimi-Jimbocho Route moves about 30 m along "
            "the road from 15 to 17 July.")


def run(data, static=None, normalized=False, key=KEY):
    problems = Problems()
    if static is None:
        return list(convert(data, key, None, ["ServiceAlert"], normalized, problems, "alert.pb")), problems
    with Feed(static) as f:
        return list(convert(data, key, f, ["ServiceAlert"], normalized, problems, "alert.pb")), problems


def found(problems):
    return [(p.code, p.column, p.level) for p in problems]


def test_catalog_example(make_feed, schemas):
    entities, problems = run(feed(("alert-20260715-01", example)), make_feed(STATIC))
    # A copy of models/transit/ServiceAlert/examples/example.json in geolonia/datamodels
    expected = json.loads((FIXTURES / "realtime" / "servicealert-example.json").read_text("utf-8"))
    assert entities == [expected]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []
    (norm,), _ = run(feed(("alert-20260715-01", example)), normalized=True)
    assert norm["headerText"] == {"type": "LanguageProperty", "languageMap": expected["headerText"]["languageMap"]}
    assert norm["informedEntities"]["value"] == expected["informedEntities"]
    assert errors(norm, schemas) == []


def test_toei_train_alert(schemas):
    """The Asakusa Line alert of 2 December 2026, 08:40, with its direction (D15)."""
    data = (FIXTURES / "realtime" / "toei-train-alert.pb").read_bytes()
    (entity,), problems = run(data, FIXTURES / "realtime" / "toei-train-static", key=TOEI)
    assert entity["id"] == f"urn:ngsi-ld:ServiceAlert:{TOEI}:0001"
    assert entity["informedEntities"] == [{"route": f"urn:ngsi-ld:Route:{TOEI}:1", "directionId": 0}]
    assert entity["activePeriods"] == [{"start": "2026-12-02T08:32:00+09:00"}]
    assert (entity["cause"], entity["effect"]) == ("OTHER_CAUSE", "MODIFIED_SERVICE")
    assert entity["headerText"] == {"languageMap": {"ja": "ダイヤ乱れ"}}
    assert len(problems) == 0
    assert errors(entity, schemas) == []


def test_problems(make_feed, schemas):
    def bare(alert):  # nothing GTFS-JP requires
        alert.active_period.add()

    def odd(alert):
        example(alert)
        period = alert.active_period.add()
        period.start, period.end = END, START  # ends before it starts
        alert.active_period.add().start = 2**62
        alert.informed_entity.add()  # selects nothing
        selector = alert.informed_entity.add()
        selector.direction_id = 1  # without a route
        selector.route_type = 9
        selector.trip.trip_id = "T9"
        selector.trip.start_date = "20260715"
        by_route = alert.informed_entity.add()
        by_route.trip.route_id = "2"  # a TripDescriptor without trip_id selects by route and direction
        by_route.trip.direction_id = 0
        alert.url.translation.add().text = "not a url"
        text(alert.tts_header_text, none="停留所の移設", ja="停留所の移設", xx_="bad")

    def again(alert):
        example(alert)

    entities, problems = run(feed(("a", bare), ("b", odd), ("b", again)), make_feed(STATIC))
    assert len(entities) == 2
    assert entities[0] == {"id": f"urn:ngsi-ld:ServiceAlert:{KEY}:a", "type": "ServiceAlert"}
    odd_entity = entities[1]
    assert odd_entity["activePeriods"][1] == {"start": "2026-07-17T17:00:00+09:00", "end": "2026-07-15T09:00:00+09:00"}
    assert len(odd_entity["activePeriods"]) == 2
    assert odd_entity["informedEntities"][1:] == [
        {"trip": f"urn:ngsi-ld:Trip:{KEY}:T9", "tripStartDate": "2026-07-15"},
        {"route": f"urn:ngsi-ld:Route:{KEY}:2", "directionId": 0},
    ]
    assert "alertUrl" not in odd_entity
    assert odd_entity["ttsHeaderText"] == {"languageMap": {"@none": "停留所の移設", "ja": "停留所の移設"}}
    assert found(problems) == [
        ("unbounded", "entity a: alert.active_period[0]", "warning"),
        ("required-missing", "entity a: alert.informed_entity", "error"),
        ("required-missing", "entity a: alert.cause", "error"),
        ("required-missing", "entity a: alert.effect", "error"),
        ("required-missing", "entity a: alert.header_text", "error"),
        ("required-missing", "entity a: alert.description_text", "error"),
        ("out-of-range", "entity b: alert.active_period[1]", "error"),
        ("out-of-range", "entity b: alert.active_period[2].start", "error"),
        ("required-missing", "entity b: alert.active_period[2]", "warning"),
        ("required-missing", "entity b: alert.informed_entity[1]", "error"),
        ("ref-missing", "entity b: alert.informed_entity[2].trip.trip_id", "error"),
        ("not-allowed", "entity b: alert.informed_entity[2].route_type", "error"),
        ("required-missing", "entity b: alert.informed_entity[2].direction_id", "warning"),  # with a trip
        ("bad-format", "entity b: alert.url.translation[0].text", "error"),
        ("bad-format", "entity b: alert.tts_header_text.translation[2].language", "error"),
        ("required-missing", "entity b: alert.tts_header_text", "warning"),
        ("duplicate-id", "entity b", "error"),
    ]
    assert errors(entities[0], schemas)  # what GTFS-JP requires is missing: the schema fails too


def test_cli(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    pb = FIXTURES / "realtime" / "toei-train-alert.pb"
    out = tmp_path / "alerts.jsonl"
    assert main(["realtime", str(pb), "--feed-key", TOEI, "--type", "ServiceAlert", "-o", str(out)]) == 0
    assert len(out.read_text("utf-8").splitlines()) == 1
    assert "1 entities, 0 errors, 0 warnings" in capsys.readouterr().err


# From the self-review

def test_selectors_and_deleted_entities(make_feed):
    def odd(alert):
        example(alert)
        day = alert.informed_entity.add()
        day.route_id = "2"
        day.trip.start_date = "20260715"  # without trip_id: cannot be written
        trip = alert.informed_entity.add()
        trip.trip.trip_id = "weekday_0805_2"
        trip.direction_id = 0  # the trip implies the route: a warning, not an error
        text(alert.tts_description_text, ja="   ")  # only spaces: no text

    message = feed_message_class()()
    message.ParseFromString(feed(("a", odd), ("b", example)))
    message.entity[1].is_deleted = True
    entities, problems = run(message.SerializeToString(), make_feed(STATIC))
    assert len(entities) == 1
    assert entities[0]["informedEntities"][1:] == [{"route": f"urn:ngsi-ld:Route:{KEY}:2"},
                                                   {"trip": f"urn:ngsi-ld:Trip:{KEY}:weekday_0805_2"}]
    assert "ttsDescriptionText" not in entities[0]
    assert found(problems) == [
        ("not-allowed", "entity a: alert.informed_entity[1].trip", "warning"),
        ("required-missing", "entity a: alert.informed_entity[2].direction_id", "warning"),
        ("not-allowed", "entity b: is_deleted", "warning"),
    ]


# From CodeRabbit

def test_unbounded_period(make_feed):
    """A period without start and end is all the time: no other period narrows the alert."""
    def always(alert):
        example(alert)
        alert.active_period.add()

    (entity,), problems = run(feed(("a", always)), make_feed(STATIC))
    assert "activePeriods" not in entity
    assert found(problems) == [("unbounded", "entity a: alert.active_period[1]", "warning")]
