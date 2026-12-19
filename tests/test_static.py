"""FeedInfo, Stop and Route, and the lenient and --strict handling of international defaults."""

from __future__ import annotations

import json

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
AGENCY = (
    "agency_id,agency_name,agency_url,agency_timezone,agency_lang\n"
    "A1,千代田区,https://www.city.chiyoda.lg.jp/,Asia/Tokyo,ja\n"
)
FEED_INFO = (
    "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date,feed_version\n"
    "千代田区,https://www.city.chiyoda.lg.jp/,ja,20260401,20270331,2026.04\n"
)
STOP_HEADER = "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,zone_id,stop_access\n"
ROUTE_HEADER = "route_id,agency_id,route_short_name,route_long_name,route_type,route_color,route_text_color\n"
TRANSLATIONS = "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"


def run(path, types=None, feed_key=KEY, normalized=False, strict=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, types, normalized, problems, strict=strict))
    return entities, problems


def found(problems):
    return [(p.code, p.file, p.line, p.column, p.level) for p in problems]


def by_id(entities):
    return {e["id"].rsplit(":", 1)[1]: e for e in entities}


# FeedInfo

def test_feed_info(make_feed, schemas):
    path = make_feed({
        "feed_info.txt": FEED_INFO,
        "translations.txt": TRANSLATIONS + "feed_info,feed_publisher_name,en,Chiyoda City,,,\n",
    })
    (kv,), problems = run(path, ["FeedInfo"])
    assert kv == {
        "id": f"urn:ngsi-ld:FeedInfo:{KEY}",
        "type": "FeedInfo",
        "feedKey": KEY,
        "feedPublisherName": {"languageMap": {"ja": "千代田区", "en": "Chiyoda City"}},
        "feedPublisherUrl": "https://www.city.chiyoda.lg.jp/",
        "feedLang": "ja",
        "feedStartDate": "2026-04-01",
        "feedEndDate": "2027-03-31",
        "feedVersion": "2026.04",
    }
    assert len(problems) == 0
    assert errors(kv, schemas) == []
    (norm,), _ = run(path, ["FeedInfo"], normalized=True)
    assert norm["feedStartDate"] == {"type": "Property", "value": {"@type": "Date", "@value": "2026-04-01"}}
    assert errors(norm, schemas) == []


def test_feed_info_problems(make_feed):
    path = make_feed({"feed_info.txt": (
        "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date,feed_version\n"
        "千代田区,https://example.jp/,ja,20260230,2027-03-31,\n"
        "二行目,https://example.jp/,ja,20260401,20270331,1\n"
    )})
    (kv,), problems = run(path, ["FeedInfo"])
    assert "feedStartDate" not in kv and "feedEndDate" not in kv
    assert found(problems) == [
        ("feed-info-rows", "feed_info.txt", 3, None, "error"),
        ("required-missing", "feed_info.txt", 2, "feed_version", "error"),
        ("not-date", "feed_info.txt", 2, "feed_start_date", "error"),
        ("not-date", "feed_info.txt", 2, "feed_end_date", "error"),
    ]


def test_feed_info_missing(make_feed):
    entities, problems = run(make_feed({"agency.txt": AGENCY}), ["FeedInfo"])
    assert entities == []
    assert found(problems) == [("file-missing", "feed_info.txt", None, None, "error")]


# Stop

def test_toei_bus_stops(schemas):
    entities, problems = run(FIXTURES / "toei-bus", ["Stop"], feed_key="8000020130001-toeibus")
    stops = by_id(entities)
    assert len(stops) == 71
    platform = stops["0001-01"]
    assert platform == {
        "id": "urn:ngsi-ld:Stop:8000020130001-toeibus:0001-01",
        "type": "Stop",
        "stopId": "0001-01",
        "label": {"languageMap": {"ja": "愛育クリニック前", "ja-Hrkt": "あいいくくりにっくまえ",
                                  "en": "Aiiku Clinic"}},
        "location": {"type": "Point", "coordinates": [139.726017, 35.653697]},
        "zoneId": "0001-01",
        "url": platform["url"],
        "locationType": 0,
        "parentStation": "urn:ngsi-ld:Stop:8000020130001-toeibus:0001",
        "stopAccess": 1,
    }
    assert errors(platform, schemas) == []
    assert stops["2604-e1"]["locationType"] == 2
    # Toei gives the reading on platforms only: the stations and entrances are reported,
    # and the schema refuses them for the same reason.
    missing = [p.line for p in problems if p.code == "reading-missing"]
    assert len(missing) == len(problems) == 35
    assert all(stops[s]["locationType"] in (1, 2) for s in stops if "ja-Hrkt" not in stops[s]["label"]["languageMap"])
    assert errors(stops["0001"], schemas) == ["label: 'ja-Hrkt' is a required property"]


def test_stop_rules(make_feed):
    path = make_feed({"stops.txt": STOP_HEADER
                      + "S,駅,35.0,139.0,1,P,,\n"          # 2: station with a parent, which is not a row
                      + "E,入口,35.0,139.0,2,,,\n"          # 3: entrance without a parent
                      + "N,,,,3,S,,\n"                      # 4: generic node: name and place optional
                      + "B,乗り場,35.0,,0,,Z,1\n"           # 5: no longitude; stop_access without a parent
                      + "C,乗り場,91,139.0,x,,,\n"          # 6: latitude out of range, location_type not an integer
                      + "D,駅2,35.0,139.0,1,,Z,\n"          # 7: zone_id on a station
                      + "S,重複,35.0,139.0,0,,,\n"          # 8: duplicate id
                      + ",無名,35.0,139.0,0,,,\n"})         # 9: no id
    entities, problems = run(path, ["Stop"])
    assert [e["stopId"] for e in entities] == ["S", "E", "N", "B", "C", "D"]
    assert [(p.code, p.line, p.column) for p in problems if p.code != "reading-missing"] == [
        ("ref-missing", 2, "parent_station"),
        ("not-allowed", 2, "parent_station"),
        ("required-missing", 3, "parent_station"),
        ("required-missing", 5, "stop_lon"),
        ("not-allowed", 5, "stop_access"),
        ("not-integer", 6, "location_type"),
        ("out-of-range", 6, "stop_lat"),
        ("not-allowed", 7, "zone_id"),
        ("duplicate-id", 8, "stop_id"),
        ("no-id", 9, "stop_id"),
    ]
    stops = by_id(entities)
    assert stops["S"]["parentStation"] == f"urn:ngsi-ld:Stop:{KEY}:P"  # still written, so it can be fixed
    assert "location" not in stops["B"]
    assert "locationType" not in stops["C"] and "location" not in stops["C"]


# Route

def test_toei_train_routes(schemas):
    entities, problems = run(FIXTURES / "toei-train", ["Route"], feed_key="8000020130001-toeitrain")
    routes = by_id(entities)
    assert routes["1"] == {
        "id": "urn:ngsi-ld:Route:8000020130001-toeitrain:1",
        "type": "Route",
        "routeId": "1",
        "agency": "urn:ngsi-ld:Agency:8000020130001-toeitrain:toei",
        "routeLongName": {"languageMap": {"ja": "浅草線", "en": "Asakusa Line"}},
        "routeType": 1,
        "routeColor": "FF535F",
        "routeTextColor": "000000",
    }
    assert all(errors(r, schemas) == [] for r in entities)
    assert found(problems) == [("default-filled", "routes.txt", n, "route_text_color", "warning")
                               for n in (2, 3, 4, 5)]


def test_toei_bus_routes(schemas):
    entities, problems = run(FIXTURES / "toei-bus", ["Route"], feed_key="8000020130001-toeibus")
    assert len(entities) == 3 and len(problems) == 0
    assert entities[0]["routeShortName"] == {"languageMap": {"ja": "波０１（ＮＭ０１）"}}
    assert entities[0]["routeTextColor"] == "350800"
    assert all(errors(r, schemas) == [] for r in entities)


def test_route_problems(make_feed):
    path = make_feed({
        "agency.txt": AGENCY.replace("ja\n", "ja\n") + "A2,二社目,https://example.jp/,Asia/Tokyo,ja\n",
        "routes.txt": ROUTE_HEADER
        + "R1,A9,1,,3,,\n"           # 2: unknown agency
        + "R2,,2,,3,,\n"             # 3: no agency, two agencies in the feed
        + "R3,A1,,,3,,\n"            # 4: no name
        + "R4,A1,4,,9,,\n"           # 5: route_type not allowed
        + "R5,A1,5,,,,\n",           # 6: no route_type
    })
    entities, problems = run(path, ["Route"])
    assert [e["routeId"] for e in entities] == ["R1", "R2", "R3", "R4", "R5"]
    assert [(p.code, p.line, p.column) for p in problems] == [
        ("ref-missing", 2, "agency_id"),
        ("required-missing", 3, "agency_id"),
        ("required-missing", 4, "route_long_name"),
        ("not-allowed", 5, "route_type"),
        ("required-missing", 6, "route_type"),
    ]
    assert entities[0]["agency"] == f"urn:ngsi-ld:Agency:{KEY}:A9"


# International defaults: lenient (the default) and --strict

DEFAULTS = {
    "agency.txt": AGENCY,
    "stops.txt": STOP_HEADER + "S1,乗り場,35.0,139.0,,,,\n",
    "routes.txt": ROUTE_HEADER + "R1,,1,,3,FF0000,\n" + "R2,A1,2,,3,,FFFFFF\n",
    "translations.txt": TRANSLATIONS + "stops,stop_name,ja-Hrkt,のりば,S1,,\n",
}


def test_lenient_fills_defaults(make_feed, schemas):
    entities, problems = run(make_feed(DEFAULTS), ["Stop", "Route"])
    stops_and_routes = by_id(entities)
    assert stops_and_routes["S1"]["locationType"] == 0
    assert stops_and_routes["R1"]["agency"] == f"urn:ngsi-ld:Agency:{KEY}:A1"
    assert stops_and_routes["R1"]["routeTextColor"] == "000000"
    assert stops_and_routes["R2"]["routeColor"] == "FFFFFF"
    assert all(errors(e, schemas) == [] for e in entities)
    # The empty location_type cell is valid GTFS-JP ("0 or empty"), so it is not reported (#25).
    assert found(problems) == [
        ("default-filled", "routes.txt", 2, "agency_id", "warning"),
        ("default-filled", "routes.txt", 2, "route_text_color", "warning"),
        ("default-filled", "routes.txt", 3, "route_color", "warning"),
    ]
    assert problems.items[0].ja.startswith("agency_id が空のため")
    assert problems.errors == []


def test_strict_reports_defaults(make_feed):
    entities, problems = run(make_feed(DEFAULTS), ["Stop", "Route"], strict=True)
    stops_and_routes = by_id(entities)
    assert stops_and_routes["S1"]["locationType"] == 0  # an empty cell is valid, even with --strict (#25)
    assert "agency" not in stops_and_routes["R1"]
    assert "routeTextColor" not in stops_and_routes["R1"]
    assert "routeColor" not in stops_and_routes["R2"]
    assert found(problems) == [
        ("required-missing", "routes.txt", 2, "agency_id", "error"),
        ("required-missing", "routes.txt", 2, "route_text_color", "error"),
        ("required-missing", "routes.txt", 3, "route_color", "error"),
    ]


def test_missing_location_type_column_is_still_reported(make_feed):
    # Only the column is required by GTFS-JP; without it every stop would be a platform (#25).
    files = {
        "agency.txt": AGENCY,
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,乗り場,35.0,139.0\n",
        "translations.txt": TRANSLATIONS + "stops,stop_name,ja-Hrkt,のりば,S1,,\n",
    }
    entities, problems = run(make_feed(files), ["Stop"])
    assert by_id(entities)["S1"]["locationType"] == 0
    assert found(problems) == [("default-filled", "stops.txt", 2, "location_type", "warning")]
    entities, problems = run(make_feed(files), ["Stop"], strict=True)
    assert "locationType" not in by_id(entities)["S1"]
    assert found(problems) == [("required-missing", "stops.txt", 2, "location_type", "error")]


def test_cli_strict_exit_1(make_feed, tmp_path, capsys):
    from datamodels_gtfs.cli import main

    path = make_feed(DEFAULTS)
    out = tmp_path / "out.jsonl"
    args = ["--lang", "en", "static", str(path), "--feed-key", KEY, "--type", "Stop", "--type", "Route", "-o", str(out)]
    assert main(args) == 0
    assert "3 warnings" in capsys.readouterr().err
    assert main([*args, "--strict"]) == 1
    assert "error required-missing: routes.txt:2 agency_id:" in capsys.readouterr().err
    assert len(out.read_text("utf-8").splitlines()) == 3  # entities are still written


def test_all_types_in_order(schemas):
    entities, problems = run(FIXTURES / "toei-bus", feed_key="8000020130001-toeibus")
    types = [e["type"] for e in entities]
    assert types == (["FeedInfo", "Agency"] + ["Stop"] * 71 + ["Route"] * 3 + ["Shape"] * 3 + ["Calendar"] * 60
                     + ["CalendarDate"] * 324 + ["Trip"] * 6 + ["StopTime"] * 64
                     + ["FareAttribute"] * 43 + ["FareRule"] * 3 + ["Attribution"] * 2)
    assert json.dumps(entities[0], ensure_ascii=False).startswith('{"id": "urn:ngsi-ld:FeedInfo:')
    assert {p.code for p in problems} == {"reading-missing"}


# Values checked at conversion, so the problem has the feed's line (self-review of #3)

def test_long_integer_is_a_problem_not_a_crash(make_feed):
    nines = "9" * 5000
    path = make_feed({
        "agency.txt": AGENCY,
        "stops.txt": STOP_HEADER + f"S1,乗り場,35.0,139.0,{nines},,,\n",
        "routes.txt": ROUTE_HEADER + f"R1,A1,1,,{nines},,\n",
    })
    entities, problems = run(path, ["Stop", "Route"])
    assert len(entities) == 2
    assert [(p.code, p.file, p.column) for p in problems if p.code != "reading-missing"] == [
        ("not-integer", "stops.txt", "location_type"),
        ("not-integer", "routes.txt", "route_type"),
    ]


def test_integer_limits(make_feed):
    path = make_feed({
        "agency.txt": AGENCY,
        "routes.txt": "route_id,agency_id,route_short_name,route_type,route_sort_order\n"
        "R1,A1,1,3,2147483647\n" + "R2,A1,2,0000000003,00000000000000000001\n",
    })
    (r1, r2), problems = run(path, ["Route"])
    assert r1["routeSortOrder"] == 2147483647
    assert r2["routeType"] == 3 and r2["routeSortOrder"] == 1
    assert len(problems) == 0


def test_url_percent_encoding(make_feed):
    path = make_feed({"agency.txt": AGENCY.replace("https://www.city.chiyoda.lg.jp/", "https://example.jp/%E5%8C%BA%20a")
                      + "A2,二社目,https://example.jp/%ZZ,Asia/Tokyo,ja\n"
                      + "A3,三社目,https://example.jp/a|b,Asia/Tokyo,ja\n"
                      + "A4,四社目,https://example.jp/区,Asia/Tokyo,ja\n"
                      + "A5,五社目,https://example.jp/a?b=1&c=(2)#x,Asia/Tokyo,ja\n"})
    a1, a2, a3, a4, a5 = run(path, ["Agency"])[0]
    problems = run(path, ["Agency"])[1]
    assert a1["url"] == "https://example.jp/%E5%8C%BA%20a"
    assert a5["url"] == "https://example.jp/a?b=1&c=(2)#x"
    assert not any("url" in a for a in (a2, a3, a4))
    assert [(p.code, p.line, p.column) for p in problems] == [("bad-format", n, "agency_url") for n in (3, 4, 5)]


def test_bad_colours_are_reported_and_not_paired(make_feed):
    path = make_feed({
        "agency.txt": AGENCY,
        "routes.txt": ROUTE_HEADER + "R1,A1,1,,3,ZZZZZZ,FFFFFF\n" + "R2,A1,2,,3,#FFF,\n",
    })
    entities, problems = run(path, ["Route"])
    r1, r2 = entities
    assert "routeColor" not in r1 and r1["routeTextColor"] == "FFFFFF"
    assert "routeColor" not in r2 and "routeTextColor" not in r2
    assert [(p.code, p.line, p.column) for p in problems] == [
        ("bad-format", 2, "route_color"),
        ("bad-format", 3, "route_color"),
    ]


def test_feed_info_formats(make_feed, schemas):
    path = make_feed({"feed_info.txt": (
        "feed_publisher_name,feed_publisher_url,feed_lang,default_lang,feed_start_date,feed_end_date,"
        "feed_version,feed_contact_email\n"
        "千代田区,www.example.jp,ja_JP,EN,２０２６０４０１,20270331,1,info@\n"
    )})
    (kv,), problems = run(path, ["FeedInfo"])
    assert kv["defaultLang"] == "en"  # language tags are case-insensitive
    assert not {"feedPublisherUrl", "feedLang", "feedStartDate", "feedContactEmail"} & kv.keys()
    assert [(p.code, p.column) for p in problems] == [
        ("bad-format", "feed_publisher_url"),
        ("bad-format", "feed_lang"),
        ("bad-format", "feed_contact_email"),
        ("not-date", "feed_start_date"),  # full-width digits are not GTFS dates
    ]


def test_stop_location_and_parent_reported_once(make_feed):
    path = make_feed({"stops.txt": STOP_HEADER + "S1,乗り場,,139.7,0,,,\n" + "S2,駅,35.0,139.0,0,S2,,\n",
                      "translations.txt": TRANSLATIONS + "stops,stop_name,ja-Hrkt,のりば,S1,,\n"
                      + "stops,stop_name,ja-Hrkt,えき,S2,,\n"})
    entities, problems = run(path, ["Stop"])
    assert "parentStation" not in entities[1]
    assert [(p.code, p.line, p.column) for p in problems] == [
        ("required-missing", 2, "stop_lat"),
        ("not-allowed", 3, "parent_station"),
    ]
