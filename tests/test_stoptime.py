"""StopTime, and the rules that span the rows of a trip."""

from __future__ import annotations

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
    "ST,駅,35.0,139.0,1,\n"
    "P1,乗り場1,35.0,139.0,0,ST\n"
    "P2,乗り場2,35.0,139.0,,\n"
    "P3,乗り場3,35.0,139.0,0,\n"
)
TRIPS = "route_id,service_id,trip_id\nR1,平日,T1\nR1,平日,T2\n"
HEADER = ("trip_id,arrival_time,departure_time,stop_id,stop_sequence,stop_headsign,pickup_type,drop_off_type,"
          "shape_dist_traveled,timepoint\n")


def run(path, feed_key=KEY, normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, ["StopTime"], normalized, problems))
    return entities, problems


def found(problems):
    return [(p.code, p.line, p.column) for p in problems]


def feed(make_feed, rows, **files):
    return make_feed({"stops.txt": STOPS, "trips.txt": TRIPS, "stop_times.txt": HEADER + rows, **files})


def test_stop_times(make_feed, schemas):
    path = feed(make_feed, "T1,8:05:00,08:05:30,P1,1,水道橋駅,0,1,0,1\n"
                           "T1,25:10:00,25:10:00,P2,10,,,,1250.5,\n", **{
                               "translations.txt": "table_name,field_name,language,translation,record_id,"
                               "record_sub_id,field_value\n"
                               "stop_times,stop_headsign,en,Suidobashi Sta.,T1,1,\n"})
    first, last = (e for e in run(path)[0])
    assert first == {
        "id": f"urn:ngsi-ld:StopTime:{KEY}:T1:1", "type": "StopTime",
        "trip": f"urn:ngsi-ld:Trip:{KEY}:T1",
        "arrivalTime": "08:05:00", "departureTime": "08:05:30",
        "stop": f"urn:ngsi-ld:Stop:{KEY}:P1", "stopSequence": 1,
        "stopHeadsign": {"languageMap": {"ja": "水道橋駅", "en": "Suidobashi Sta."}},
        "pickupType": 0, "dropOffType": 1, "shapeDistTraveled": 0, "timepoint": 1,
    }
    assert last["arrivalTime"] == "25:10:00" and last["shapeDistTraveled"] == 1250.5
    assert "timepoint" not in last  # empty means exact times: left out
    _, problems = run(path)
    assert len(problems) == 0
    assert errors(first, schemas) == [] and errors(last, schemas) == []
    norm = run(path, normalized=True)[0][0]
    assert norm["stop"] == {"type": "Relationship", "object": f"urn:ngsi-ld:Stop:{KEY}:P1"}
    assert errors(norm, schemas) == []


def test_toei_stop_times(schemas):
    entities, problems = run(FIXTURES / "toei-train", "8000020130001-toeitrain")
    assert len(entities) == 226 and len(problems) == 0
    assert entities[0]["id"] == "urn:ngsi-ld:StopTime:8000020130001-toeitrain:100403T0:1"
    assert all(errors(e, schemas) == [] for e in entities)
    entities, problems = run(FIXTURES / "toei-bus", "8000020130001-toeibus")
    assert len(entities) == 64 and len(problems) == 0
    # field_value translations of stop_headsign
    assert entities[0]["stopHeadsign"]["languageMap"]["ja-Hrkt"]
    assert all(errors(e, schemas) == [] for e in entities)


def test_row_problems(make_feed):
    path = feed(make_feed,
                "T1,08:00:00,08:00:00,P1,1,,,,,\n"
                "T1,08:10:00,08:09:00,P3,2,,,,,\n"       # 3: departure before arrival
                "T1,,,ST,3,,,,,1\n"                      # 4: a station; timepoint 1 without times
                "T1,08:20:00,08:20:00,P9,4,,5,,,\n"      # 5: unknown stop; pickup_type 5
                "T1,08:25:00,08:25:00,P3,4,,,,,\n"       # 6: duplicate stop_sequence
                "T1,08:30:00,08:30:00,P3,x,,,,,\n"       # 7: stop_sequence not a number
                "T1,08:40:00,08:40:00,P2,8,,,,-1,\n")    # 8: negative distance
    entities, problems = run(path)
    assert [e["stopSequence"] for e in entities] == [1, 2, 3, 4, 8]
    assert entities[3]["stop"] == f"urn:ngsi-ld:Stop:{KEY}:P9"  # still written, so it can be fixed
    assert found(problems) == [
        ("out-of-range", 3, "departure_time"),
        ("not-allowed", 4, "stop_id"),
        ("required-missing", 4, "arrival_time"),
        ("required-missing", 4, "departure_time"),
        ("ref-missing", 5, "stop_id"),
        ("not-allowed", 5, "pickup_type"),
        ("duplicate-id", 6, "stop_sequence"),
        ("not-integer", 7, "stop_sequence"),
        ("out-of-range", 8, "shape_dist_traveled"),
    ]


def test_trip_rules(make_feed):
    path = feed(make_feed,
                "T1,,08:00:00,P1,1,,,,0,\n"             # 2: first stop without arrival
                "T1,08:10:00,08:10:00,P2,2,,,,100,\n"
                "T1,08:05:00,08:06:00,P3,3,,,,100,\n"   # 4: time goes back; distance does not increase
                "T1,,,P1,4,,,,,\n"                      # 5: last stop without times
                "T2,09:00:00,09:00:00,P1,5,,,,,\n"      # 6: one stop: first and last
                "T2,09:10:00,09:10:00,P2,7,,,,,\n"
                "T2,,,P3,6,,,,,\n")                     # 8: between the two in stop_sequence: fine
    _, problems = run(path)
    assert found(problems) == [
        ("out-of-range", 4, "arrival_time"),
        ("out-of-range", 4, "shape_dist_traveled"),
        ("required-missing", 2, "arrival_time"),
        ("required-missing", 5, "arrival_time"),
        ("required-missing", 5, "departure_time"),
    ]


def test_rows_of_a_trip_not_together(make_feed):
    path = feed(make_feed,
                "T1,08:00:00,08:00:00,P1,1,,,,,\n"
                "T2,09:00:00,09:00:00,P1,1,,,,,\n"
                "T1,08:10:00,08:10:00,P2,2,,,,,\n"      # 4: T1 again
                "T2,08:00:00,08:00:00,P2,2,,,,,\n"      # 5: goes back, but not within one run: missed
                "T1,,,P3,3,,,,,\n")                     # 6: last stop of T1 without times: still found
    entities, problems = run(path)
    assert len(entities) == 5
    assert [(p.code, p.line, p.level) for p in problems] == [
        ("stop-times-not-grouped", 4, "warning"),
        ("required-missing", 6, "error"),
        ("required-missing", 6, "error"),
    ]


def test_missing_stop_times(make_feed):
    entities, problems = run(make_feed({"trips.txt": TRIPS}))
    assert entities == []
    assert [(p.code, p.file) for p in problems] == [("file-missing", "stop_times.txt")]


# From the self-review

def test_ends_not_reported_twice(make_feed):
    path = feed(make_feed,
                "T1,xx,08:00:00,P1,1,,,,,\n"           # 2: invalid arrival at the first stop: not-time only
                "T1,08:10:00,08:10:00,P2,2,,,,,\n"
                "T1,,,P3,3,,,,,1\n"                     # 4: last stop, timepoint 1: reported once each
                "T2,,,P1,1,,,,,\n")                     # 5: one-row trip without times
    _, problems = run(path)
    assert found(problems) == [
        ("not-time", 2, "arrival_time"),
        ("required-missing", 4, "arrival_time"),
        ("required-missing", 4, "departure_time"),
        ("required-missing", 5, "arrival_time"),
        ("required-missing", 5, "departure_time"),
    ]


def test_skipped_row_hides_the_ends(make_feed):
    path = feed(make_feed,
                "T1,08:00:00,08:00:00,P1,x,,,,,\n"      # 2: skipped: the real first stop is unknown
                "T1,,,P2,2,,,,,\n"                      # 3: not reported as the first stop
                "T1,08:10:00,08:10:00,P3,3,,,,,\n")
    _, problems = run(path)
    assert found(problems) == [("not-integer", 2, "stop_sequence")]


def test_duplicate_across_split_runs(make_feed):
    path = feed(make_feed,
                "T1,08:00:00,08:00:00,P1,1,,,,,\n"
                "T2,09:00:00,09:00:00,P1,1,,,,,\n"
                "T1,08:10:00,08:10:00,P2,01,,,,,\n"     # 4: stop_sequence 1 again, in another run
                "T1,08:20:00,08:20:00,P3,2,,,,,\n")
    entities, problems = run(path)
    assert [e["id"] for e in entities].count(f"urn:ngsi-ld:StopTime:{KEY}:T1:1") == 2
    assert found(problems) == [
        ("stop-times-not-grouped", 4, "trip_id"),
        ("duplicate-id", 4, "stop_sequence"),
    ]


def test_unsorted_sequence_within_a_run(make_feed):
    path = feed(make_feed,
                "T1,08:20:00,08:20:00,P3,3,,,,300,\n"
                "T1,08:00:00,08:00:00,P1,1,,,,0,\n"
                "T1,08:25:00,08:25:00,P2,2,,,,350,\n")  # 4: later than stop 3 and farther
    _, problems = run(path)
    assert found(problems) == [
        ("out-of-range", 2, "arrival_time"),
        ("out-of-range", 2, "shape_dist_traveled"),
    ]


def test_headsign_translation_by_normalised_sequence(make_feed):
    path = feed(make_feed, "T1,08:00:00,08:00:00,P1,01,水道橋駅,,,,\n" "T1,08:10:00,08:10:00,P2,2,,,,,\n", **{
        "translations.txt": "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
        "stop_times,stop_headsign,en,Suidobashi Sta.,T1,1,\n"})
    first = run(path)[0][0]
    assert first["stopHeadsign"] == {"languageMap": {"ja": "水道橋駅", "en": "Suidobashi Sta."}}
    assert len(run(path)[1]) == 0


# From the CodeRabbit review

def test_duplicate_keeps_the_ends(make_feed):
    path = feed(make_feed,
                "T1,,,P1,1,,,,,0\n"                     # 2: first stop without times: still reported
                "T1,08:10:00,08:10:00,P2,2,,,,,\n"
                "T1,08:20:00,08:20:00,P3,2,,,,,\n")     # 4: duplicate: skipped, the ends stay known
    _, problems = run(path)
    assert found(problems) == [
        ("duplicate-id", 4, "stop_sequence"),
        ("required-missing", 2, "arrival_time"),
        ("required-missing", 2, "departure_time"),
    ]


def test_headsign_translation_by_record_wins_over_field_value(make_feed):
    path = feed(make_feed, "T1,08:00:00,08:00:00,P1,01,水道橋駅,,,,\n" "T1,08:10:00,08:10:00,P2,2,,,,,\n", **{
        "translations.txt": "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
        "stop_times,stop_headsign,en,Specific,T1,1,\n"
        "stop_times,stop_headsign,en,Generic,,,水道橋駅\n"})
    first = run(path)[0][0]
    assert first["stopHeadsign"] == {"languageMap": {"ja": "水道橋駅", "en": "Specific"}}


def test_location_type_with_leading_zero(make_feed):
    stops = STOPS + "P4,乗り場4,35.0,139.0,00,\n" "P5,乗り場5,35.0,139.0,x,\n"
    path = make_feed({"stops.txt": stops, "trips.txt": TRIPS, "stop_times.txt": HEADER +
                      "T1,08:00:00,08:00:00,P4,1,,,,,\n" "T1,08:10:00,08:10:00,P5,2,,,,,\n"})
    # 00 is a platform; x is reported once here, since Stop is not converted in this run
    assert found(run(path)[1]) == [("not-integer", 3, "stop_id")]
