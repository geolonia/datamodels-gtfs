"""Transfer: transfers.txt, with an id made from its primary key."""

from __future__ import annotations

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.static.transfer import key_hash
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
    "12_1,千代田保健所,35.0,139.0,,\n"
    "ST,駅,35.0,139.0,1,\n"
    "P1,乗り場1,35.0,139.0,0,ST\n"
    "E1,入口,35.0,139.0,2,ST\n"
)
ROUTES = "route_id,route_type\nR1,3\nR2,3\n"
TRIPS = "route_id,service_id,trip_id\nR1,平日,T1\nR2,平日,T2\n"
HEADER = "from_stop_id,to_stop_id,from_route_id,to_route_id,from_trip_id,to_trip_id,transfer_type,min_transfer_time\n"


def run(path, feed_key=KEY, normalized=False, strict=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, ["Transfer"], normalized, problems, strict))
    return entities, problems


def found(problems):
    return [(p.code, p.line, p.column, p.level) for p in problems]


def feed(make_feed, rows):
    return make_feed({"stops.txt": STOPS, "routes.txt": ROUTES, "trips.txt": TRIPS, "transfers.txt": HEADER + rows})


def test_catalog_example(make_feed, schemas):
    path = feed(make_feed, "12_1,12_1,,,,,2,60\n")
    entities, problems = run(path)
    assert entities == [{
        "id": f"urn:ngsi-ld:Transfer:{KEY}:372aa62352c43277", "type": "Transfer",
        "fromStop": f"urn:ngsi-ld:Stop:{KEY}:12_1", "toStop": f"urn:ngsi-ld:Stop:{KEY}:12_1",
        "transferType": 2, "minTransferTime": 60,
    }]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []
    norm = run(path, normalized=True)[0][0]
    assert norm["fromStop"] == {"type": "Relationship", "object": f"urn:ngsi-ld:Stop:{KEY}:12_1"}
    assert errors(norm, schemas) == []


def test_key_hash():
    # Empty values count as empty strings, in the order of notes.yaml.
    assert key_hash(("12_1", "12_1", "", "", "", "")) == "372aa62352c43277"
    assert key_hash(("", "", "T1", "T2", "", "")) != key_hash(("", "", "", "", "T1", "T2"))


def test_trips_and_routes(make_feed, schemas):
    entities, problems = run(feed(make_feed,
                                  "P1,P1,R1,R2,T1,T2,4,\n"
                                  ",,R1,R2,,,0,\n"))
    assert len(problems) == 0
    first, second = entities
    assert (first["fromTrip"], first["toRoute"]) == (f"urn:ngsi-ld:Trip:{KEY}:T1", f"urn:ngsi-ld:Route:{KEY}:R2")
    assert set(second) == {"id", "type", "fromRoute", "toRoute", "transferType"}
    assert first["id"] != second["id"]
    assert all(errors(e, schemas) == [] for e in entities)


def test_row_problems(make_feed):
    path = feed(make_feed,
                "12_1,P9,,,,,0,\n"          # 2: unknown stop: still written
                "12_1,,,,,,1,\n"            # 3: transfer_type 1 without to_stop_id
                "12_1,P1,,,,,2,\n"          # 4: transfer_type 2 without min_transfer_time
                ",,,,T1,,5,\n"              # 5: transfer_type 5 without to_trip_id
                "P1,12_1,,,,,7,-1\n"        # 6: transfer_type 7; negative time
                "12_1,P9,,,,,3,\n"          # 7: duplicate of line 2's key
                "ST,P1,,,T1,T2,4,\n"        # 8: a station with transfer_type 4
                "E1,P1,,,,,0,\n"            # 9: an entrance
                "12_1,P1,R2,,T1,,0,\n")     # 10: trip T1 is on R1, not R2
    entities, problems = run(path)
    assert len(entities) == 8
    assert entities[0]["toStop"] == f"urn:ngsi-ld:Stop:{KEY}:P9"
    assert "transferType" not in entities[4] and "minTransferTime" not in entities[4]
    assert found(problems) == [
        ("ref-missing", 2, "to_stop_id", "error"),
        ("required-missing", 3, "to_stop_id", "error"),
        ("required-missing", 4, "min_transfer_time", "error"),
        ("required-missing", 5, "to_trip_id", "error"),
        ("not-allowed", 6, "transfer_type", "error"),
        ("not-allowed", 6, "min_transfer_time", "error"),
        ("duplicate-id", 7, "the hash of " + ", ".join(("from_stop_id", "to_stop_id", "from_trip_id",
                                                        "to_trip_id", "from_route_id", "to_route_id")), "error"),
        ("not-allowed", 8, "from_stop_id", "error"),
        ("not-allowed", 9, "from_stop_id", "error"),
        ("not-allowed", 10, "from_route_id", "error"),
    ]


def test_empty_transfer_type(make_feed, schemas):
    path = feed(make_feed, "12_1,P1,,,,,,\n")
    entities, problems = run(path)
    assert entities[0]["transferType"] == 0
    assert found(problems) == [("default-filled", 2, "transfer_type", "warning")]
    assert errors(entities[0], schemas) == []
    entities, problems = run(path, strict=True)
    assert "transferType" not in entities[0]
    assert found(problems) == [("required-missing", 2, "transfer_type", "error")]


def test_no_transfers():
    entities, problems = run(FIXTURES / "toei-bus", "8000020130001-toeibus")
    assert entities == [] and len(problems) == 0  # transfers.txt is optional


# From the self-review

def test_location_types_as_numbers(make_feed):
    stops = ("stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
             "S1,駅,35.0,139.0,01,\n"        # a station written with a leading zero
             "P1,乗り場,35.0,139.0,00,S1\n"
             "X1,変,35.0,139.0,x,\n"          # invalid: reported with the stop, not here
             "S1,重複,35.0,139.0,2,\n")       # a repeated stop_id: the first row counts
    path = make_feed({"stops.txt": stops, "routes.txt": ROUTES, "trips.txt": TRIPS, "transfers.txt": HEADER +
                      "S1,P1,,,,,1,\n"         # 2: fine
                      "X1,P1,,,,,0,\n"         # 3: x is reported once, as Stop is not converted
                      "S1,P1,,,T1,T2,4,\n"     # 4: a station with transfer_type 4
                      "P1,X1,,,,,0,\n"})       # 5: X1 again: not reported again
    _, problems = run(path)
    assert found(problems) == [("not-integer", 3, "from_stop_id", "error"),
                               ("not-allowed", 4, "from_stop_id", "error")]
    problems = Problems()
    with Feed(path) as f:
        list(convert(f, KEY, ["Stop", "Transfer"], False, problems))
    # With Stop converted too, the stop's own row reports it; nothing more from transfers.txt
    assert [(p.code, p.file) for p in problems if p.code == "not-integer"] == [("not-integer", "stops.txt")]


def test_duplicate_by_id(make_feed):
    # Two different keys that join to the same text: the second is a duplicate, not a second entity.
    path = make_feed({"transfers.txt": HEADER
                      + "A\x1fB,C,,,,,0,\n" "A,B\x1fC,,,,,0,\n"})
    entities, problems = run(path)
    assert len(entities) == 1
    assert [(p.code, p.line) for p in problems if p.code == "duplicate-id"] == [("duplicate-id", 3)]


def test_invalid_transfer_type_skips_the_rules(make_feed):
    _, problems = run(feed(make_feed, "12_1,,,,,,abc,\n" ",,,,,,7,\n"))
    assert found(problems) == [
        ("not-integer", 2, "transfer_type", "error"),
        ("not-allowed", 3, "transfer_type", "error"),
    ]


def test_trips_missing_and_to_side_route(make_feed):
    _, problems = run(feed(make_feed, ",,,,,,4,\n" "12_1,P1,,R1,,T2,0,\n"))
    assert found(problems) == [
        ("required-missing", 2, "from_trip_id", "error"),
        ("required-missing", 2, "to_trip_id", "error"),
        ("not-allowed", 3, "to_route_id", "error"),
    ]


def test_without_stops_and_trips(make_feed):
    entities, problems = run(make_feed({"transfers.txt": HEADER + "12_1,P1,R1,,T1,,4,\n"}))
    assert len(entities) == 1
    assert found(problems) == [  # each missing file once per column; the checks that need them are skipped
        ("ref-missing", 2, "from_stop_id", "error"),
        ("ref-missing", 2, "to_stop_id", "error"),
        ("ref-missing", 2, "from_route_id", "error"),
        ("ref-missing", 2, "from_trip_id", "error"),
        ("required-missing", 2, "to_trip_id", "error"),
    ]
