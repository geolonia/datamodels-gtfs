"""Calendar, CalendarDate, Trip and Frequency."""

from __future__ import annotations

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
ROUTES = "route_id,agency_id,route_short_name,route_type,continuous_pickup\nR1,A1,1,3,\nR2,A1,2,3,0\n"
CALENDAR_HEADER = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
WEEKDAY = "平日,1,1,1,1,1,0,0,20260401,20270331\n"
TRIP_HEADER = "route_id,service_id,trip_id,trip_headsign,direction_id,shape_id,wheelchair_accessible\n"
FREQ_HEADER = "trip_id,start_time,end_time,headway_secs,exact_times\n"


def run(path, types, feed_key=KEY, normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, types, normalized, problems))
    return entities, problems


def found(problems):
    return [(p.code, p.file, p.line, p.column) for p in problems]


# Calendar and CalendarDate

def test_calendar(make_feed, schemas):
    path = make_feed({"calendar.txt": CALENDAR_HEADER + WEEKDAY})
    (kv,), problems = run(path, ["Calendar"])
    assert kv == {
        "id": f"urn:ngsi-ld:Calendar:{KEY}:%E5%B9%B3%E6%97%A5",
        "type": "Calendar", "serviceId": "平日",
        "monday": True, "tuesday": True, "wednesday": True, "thursday": True, "friday": True,
        "saturday": False, "sunday": False,
        "startDate": "2026-04-01", "endDate": "2027-03-31",
    }
    assert len(problems) == 0
    assert errors(kv, schemas) == []
    (norm,), _ = run(path, ["Calendar"], normalized=True)
    assert norm["monday"] == {"type": "Property", "value": True}
    assert norm["startDate"] == {"type": "Property", "value": {"@type": "Date", "@value": "2026-04-01"}}
    assert errors(norm, schemas) == []


def test_calendar_problems(make_feed):
    path = make_feed({"calendar.txt": CALENDAR_HEADER
                      + "A,1,1,1,1,1,0,2,20260401,20250331\n"     # 2: sunday not 0/1, end before start
                      + "B,1,1,1,1,1,0,,20260401,20270331\n"      # 3: sunday empty
                      + "A,1,1,1,1,1,0,0,20260401,20270331\n"     # 4: duplicate
                      + ",1,1,1,1,1,0,0,20260401,20270331\n"})    # 5: no id
    entities, problems = run(path, ["Calendar"])
    assert [e["serviceId"] for e in entities] == ["A", "B"]
    assert "sunday" not in entities[0]
    assert found(problems) == [
        ("not-allowed", "calendar.txt", 2, "sunday"),
        ("out-of-range", "calendar.txt", 2, "end_date"),
        ("required-missing", "calendar.txt", 3, "sunday"),
        ("duplicate-id", "calendar.txt", 4, "service_id"),
        ("no-id", "calendar.txt", 5, "service_id"),
    ]


def test_calendar_dates(make_feed, schemas):
    path = make_feed({"calendar_dates.txt": "service_id,date,exception_type\n"
                      "平日,20260720,2\n"
                      "土休日,20260720,1\n"
                      "平日,20260720,1\n"      # 4: same service and date
                      "平日,20260721,3\n"      # 5: not 1 or 2
                      "平日,,1\n"})            # 6: no date
    entities, problems = run(path, ["Calendar", "CalendarDate"])  # calendar.txt may be absent
    assert entities[0] == {
        "id": f"urn:ngsi-ld:CalendarDate:{KEY}:%E5%B9%B3%E6%97%A5:2026-07-20",
        "type": "CalendarDate", "serviceId": "平日", "date": "2026-07-20", "exceptionType": 2,
    }
    assert errors(entities[0], schemas) == []
    assert len(entities) == 3
    assert "exceptionType" not in entities[2]
    assert found(problems) == [
        ("duplicate-id", "calendar_dates.txt", 4, "service_id and date"),
        ("not-allowed", "calendar_dates.txt", 5, "exception_type"),
        ("required-missing", "calendar_dates.txt", 6, "date"),
    ]


def test_neither_calendar_file(make_feed):
    entities, problems = run(make_feed({"agency.txt": AGENCY}), ["Calendar", "CalendarDate"])
    assert entities == []
    assert [p.code for p in problems] == ["file-missing"]


def test_toei_calendars(schemas):
    entities, problems = run(FIXTURES / "toei-train", ["Calendar", "CalendarDate"], "8000020130001-toeitrain")
    assert [e["type"] for e in entities] == ["Calendar"] * 4 + ["CalendarDate"] * 15
    assert entities[4]["id"] == "urn:ngsi-ld:CalendarDate:8000020130001-toeitrain:0:2026-11-23"
    assert len(problems) == 0
    assert all(errors(e, schemas) == [] for e in entities)


# Trip

def test_toei_trips(schemas):
    entities, problems = run(FIXTURES / "toei-train", ["Trip"], "8000020130001-toeitrain")
    assert entities[0] == {
        "id": "urn:ngsi-ld:Trip:8000020130001-toeitrain:100403T0",
        "type": "Trip", "tripId": "100403T0",
        "route": "urn:ngsi-ld:Route:8000020130001-toeitrain:1",
        "serviceId": "0",
        "tripHeadsign": {"languageMap": {"ja": "成田空港", "en": "Narita Airport"}},
        "directionId": 0,
    }
    assert len(entities) == 12 and len(problems) == 0
    assert all(errors(e, schemas) == [] for e in entities)

    entities, problems = run(FIXTURES / "toei-bus", ["Trip"], "8000020130001-toeibus")
    assert entities[0]["shape"] == "urn:ngsi-ld:Shape:8000020130001-toeibus:04601-1"
    assert entities[0]["wheelchairAccessible"] == 1 and entities[0]["bikesAllowed"] == 0
    assert len(problems) == 0  # jp_office_id (GTFS-JP v3) is not converted
    assert all(errors(e, schemas) == [] for e in entities)


def test_trip_problems(make_feed):
    path = make_feed({
        "agency.txt": AGENCY,
        "routes.txt": ROUTES,
        "calendar.txt": CALENDAR_HEADER + WEEKDAY,
        "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nS1,35.0,139.0,1\n",
        "trips.txt": TRIP_HEADER
        + "R1,平日,T1,水道橋駅,1,S1,1\n"      # 2: fine
        + "R9,休日,T2,水道橋駅,2,S9,3\n"      # 3: unknown route, service and shape; bad direction, access
        + "R2,平日,T3,水道橋駅,0,,\n"         # 4: continuous route without a shape
        + "R1,平日,T1,水道橋駅,1,,\n"         # 5: duplicate
        + ",平日,T4,,,,\n",                  # 6: no route
    })
    entities, problems = run(path, ["Trip"])
    assert [e["tripId"] for e in entities] == ["T1", "T2", "T3", "T4"]
    assert entities[1]["route"] == f"urn:ngsi-ld:Route:{KEY}:R9"  # still written, so it can be fixed
    assert "directionId" not in entities[1]
    assert found(problems) == [
        ("ref-missing", "trips.txt", 3, "route_id"),
        ("ref-missing", "trips.txt", 3, "service_id"),
        ("not-allowed", "trips.txt", 3, "direction_id"),
        ("not-allowed", "trips.txt", 3, "wheelchair_accessible"),
        ("ref-missing", "trips.txt", 3, "shape_id"),
        ("required-missing", "trips.txt", 4, "shape_id"),
        ("duplicate-id", "trips.txt", 5, "trip_id"),
        ("required-missing", "trips.txt", 6, "route_id"),
    ]


def test_trip_headsign_record_translations(make_feed, schemas):
    path = make_feed({
        "agency.txt": AGENCY, "routes.txt": ROUTES, "calendar.txt": CALENDAR_HEADER + WEEKDAY,
        "trips.txt": TRIP_HEADER + "R1,平日,T1,水道橋駅,1,,\n",
        "translations.txt": "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
        "trips,trip_headsign,ja-Hrkt,すいどうばしえき,T1,,\n"
        "trips,trip_headsign,en,Suidobashi Sta.,T1,,\n",
    })
    (kv,), problems = run(path, ["Trip"])
    assert kv["tripHeadsign"] == {"languageMap": {"ja": "水道橋駅", "ja-Hrkt": "すいどうばしえき",
                                                  "en": "Suidobashi Sta."}}
    assert len(problems) == 0
    (norm,), _ = run(path, ["Trip"], normalized=True)
    assert norm["route"] == {"type": "Relationship", "object": f"urn:ngsi-ld:Route:{KEY}:R1"}
    assert errors(norm, schemas) == []


# Frequency

def test_frequency(make_feed, schemas):
    path = make_feed({
        "trips.txt": TRIP_HEADER + "R1,平日,T1,水道橋駅,1,,\n",
        "frequencies.txt": FREQ_HEADER + "T1,6:00:00,10:00:01,600,1\n" + "T1,24:30:00,25:30:00,1800,\n",
    })
    entities, problems = run(path, ["Frequency"])
    assert entities == [
        {"id": f"urn:ngsi-ld:Frequency:{KEY}:T1:060000", "type": "Frequency",
         "trip": f"urn:ngsi-ld:Trip:{KEY}:T1", "startTime": "06:00:00", "endTime": "10:00:01",
         "headwaySecs": 600, "exactTimes": 1},
        {"id": f"urn:ngsi-ld:Frequency:{KEY}:T1:243000", "type": "Frequency",
         "trip": f"urn:ngsi-ld:Trip:{KEY}:T1", "startTime": "24:30:00", "endTime": "25:30:00",
         "headwaySecs": 1800},
    ]
    assert len(problems) == 0
    assert all(errors(e, schemas) == [] for e in entities)


def test_frequency_problems(make_feed):
    path = make_feed({
        "trips.txt": TRIP_HEADER + "R1,平日,T1,水道橋駅,1,,\n",
        "frequencies.txt": FREQ_HEADER
        + "T9,06:00:00,07:00:00,600,\n"     # 2: unknown trip
        + "T1,08:00:00,07:00:00,0,2\n"      # 3: end before start, headway 0, exact_times 2
        + "T1,8:00:00,09:00:00,600,\n"      # 4: same trip and start as line 3
        + "T1,08:60:00,09:00:00,600,\n"     # 5: not a time
        + "T1,10:00:00,,600,\n",            # 6: no end_time
    })
    entities, problems = run(path, ["Frequency"])
    assert len(entities) == 3
    assert found(problems) == [
        ("ref-missing", "frequencies.txt", 2, "trip_id"),
        ("out-of-range", "frequencies.txt", 3, "end_time"),
        ("not-allowed", "frequencies.txt", 3, "headway_secs"),
        ("not-allowed", "frequencies.txt", 3, "exact_times"),
        ("duplicate-id", "frequencies.txt", 4, "trip_id and start_time"),
        ("not-time", "frequencies.txt", 5, "start_time"),
        ("required-missing", "frequencies.txt", 6, "end_time"),
    ]


# From the self-review

def test_frequency_windows(make_feed):
    path = make_feed({
        "trips.txt": TRIP_HEADER + "R1,平日,T1,水道橋駅,1,,\n" + "R1,平日,T2,水道橋駅,1,,\n",
        "frequencies.txt": FREQ_HEADER
        + "T1,08:00:00,10:00:00,600,\n"     # 2
        + "T1,09:00:00,11:00:00,600,\n"     # 3: overlaps line 2
        + "T1,11:00:00,12:00:00,600,\n"     # 4: starts where line 3 ends: no overlap
        + "T2,08:00:00,20:00:00,3600,1\n"   # 5: a trip would leave at end_time
        + "T2,20:00:01,20:00:01,3600,1\n"   # 6: end equals start
        + "T2,24:00:00,24:59:59,3600,1\n"   # 7: after midnight, fine
        + "T2,100:00:00,101:00:00,60,\n",   # 8: hours past 99
    })
    entities, problems = run(path, ["Frequency"])
    assert len(entities) == 6
    assert [(p.code, p.line, p.column, p.level) for p in problems] == [
        ("out-of-range", 3, "start_time", "error"),
        ("frequency-end-on-departure", 5, "end_time", "warning"),
        ("out-of-range", 6, "end_time", "error"),
        ("not-time", 8, "start_time", "error"),
    ]
    assert "hours 0 to 99" in problems.items[-1].en


def test_missing_files_are_reported_once(make_feed):
    trips = TRIP_HEADER + "".join(f"R1,平日,T{i},水道橋駅,1,S1,\n" for i in range(50))
    path = make_feed({"agency.txt": AGENCY, "routes.txt": ROUTES, "trips.txt": trips})
    entities, problems = run(path, ["Calendar", "Trip"])
    assert len(entities) == 50
    assert all(e["shape"] == f"urn:ngsi-ld:Shape:{KEY}:S1" for e in entities)  # still written
    assert [(p.code, p.file, p.column) for p in problems] == [
        ("file-missing", "calendar.txt", None),
        ("ref-missing", "trips.txt", "shape_id"),
    ]
    assert "shapes.txt" in problems.items[1].en


def test_service_in_calendar_dates_only(make_feed):
    path = make_feed({
        "agency.txt": AGENCY, "routes.txt": ROUTES,
        "calendar_dates.txt": "service_id,date,exception_type\n臨時,20260815,1\n",
        "trips.txt": TRIP_HEADER + "R1,臨時,T1,水道橋駅,1,,\n" + "R1,平日,T2,水道橋駅,1,,\n",
    })
    _, problems = run(path, ["Trip"])
    assert [(p.code, p.line, p.column) for p in problems] == [("ref-missing", 3, "service_id")]


def test_continuous_stopping_needs_a_shape(make_feed):
    path = make_feed({
        "agency.txt": AGENCY, "calendar.txt": CALENDAR_HEADER + WEEKDAY,
        "routes.txt": "route_id,agency_id,route_short_name,route_type,continuous_pickup,continuous_drop_off\n"
        "D,A1,1,3,,3\nN,A1,2,3,1,1\nE,A1,3,3,,\n",
        "trips.txt": TRIP_HEADER + "D,平日,T1,,,,\n" + "N,平日,T2,,,,\n" + "E,平日,T3,,,,\n",
    })
    _, problems = run(path, ["Trip"])
    assert [(p.code, p.line, p.column) for p in problems] == [("required-missing", 2, "shape_id")]


def test_every_trip_field(make_feed, schemas):
    path = make_feed({
        "agency.txt": AGENCY, "routes.txt": ROUTES, "calendar.txt": CALENDAR_HEADER + WEEKDAY,
        "trips.txt": "route_id,service_id,trip_id,trip_headsign,trip_short_name,direction_id,block_id,"
        "wheelchair_accessible,bikes_allowed,cars_allowed,jp_trip_desc,jp_trip_desc_symbol,jp_pattern_id\n"
        "R1,平日,T1,箱根湯本,はこね１号,1,B7,1,2,0,土曜運休,▲,P3\n",
    })
    (kv,), problems = run(path, ["Trip"])
    assert kv == {
        "id": f"urn:ngsi-ld:Trip:{KEY}:T1", "type": "Trip", "tripId": "T1",
        "route": f"urn:ngsi-ld:Route:{KEY}:R1", "serviceId": "平日",
        "tripHeadsign": {"languageMap": {"ja": "箱根湯本"}},
        "tripShortName": {"languageMap": {"ja": "はこね１号"}},
        "directionId": 1, "blockId": "B7",
        "wheelchairAccessible": 1, "bikesAllowed": 2, "carsAllowed": 0,
        "jpTripDesc": {"languageMap": {"ja": "土曜運休"}}, "jpTripDescSymbol": "▲", "jpPatternId": "P3",
    }
    assert len(problems) == 0
    assert errors(kv, schemas) == []


# From CodeRabbit on #4

def test_reversed_dates_leave_out_the_end(make_feed):
    path = make_feed({"calendar.txt": CALENDAR_HEADER + "A,1,1,1,1,1,0,0,20260401,20250331\n"
                      + "B,0,0,0,0,0,1,0,20260815,20260815\n"})   # one day is fine
    (a, b), problems = run(path, ["Calendar"])
    assert a["startDate"] == "2026-04-01" and "endDate" not in a
    assert b["startDate"] == b["endDate"] == "2026-08-15"
    assert [(p.code, p.line, p.column) for p in problems] == [("out-of-range", 2, "end_date")]


def test_neither_calendar_file_with_calendar_dates_only_selected(make_feed):
    path = make_feed({"agency.txt": AGENCY})
    _, problems = run(path, ["CalendarDate"])
    assert [p.code for p in problems] == ["file-missing"]
    _, problems = run(path, ["CalendarDate", "Trip"])
    assert [p.code for p in problems] == ["file-missing", "file-missing"]  # the second is trips.txt
    assert problems.items[1].file == "trips.txt"


def test_continuous_stopping_in_stop_times_needs_a_shape(make_feed):
    path = make_feed({
        "agency.txt": AGENCY, "calendar.txt": CALENDAR_HEADER + WEEKDAY,
        "routes.txt": "route_id,agency_id,route_short_name,route_type,continuous_pickup\nR1,A1,1,3,1\n",
        "trips.txt": TRIP_HEADER + "R1,平日,T1,,,,\n" + "R1,平日,T2,,,,\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,continuous_pickup\n"
        "T1,08:00:00,08:00:00,S1,1,\n"
        "T1,08:10:00,08:10:00,S2,2,0\n"       # continuous stopping on part of T1
        "T2,09:00:00,09:00:00,S1,1,1\n",
    })
    _, problems = run(path, ["Trip"])
    assert [(p.code, p.line, p.column) for p in problems] == [("required-missing", 2, "shape_id")]
    assert "stop_times.txt" in problems.items[0].en


def test_feed_header(make_feed):
    from datamodels_gtfs.feed import Feed

    path = make_feed({"stop_times.txt": " trip_id ,stop_id\nT1,S1\n"}, bom=True)
    with Feed(path) as feed:
        assert feed.header("stop_times.txt") == ["trip_id", "stop_id"]
        assert feed.header("nope.txt") == []
