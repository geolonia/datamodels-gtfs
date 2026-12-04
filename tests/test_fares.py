"""FareAttribute and FareRule (Fares V1)."""

from __future__ import annotations

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
AGENCY = "agency_id,agency_name,agency_url,agency_timezone\n8000020131016,千代田区,https://example.jp,Asia/Tokyo\n"
TWO_AGENCIES = AGENCY + "A2,別会社,https://example.jp,Asia/Tokyo\n"
FARES = "fare_id,price,currency_type,payment_method,transfers,agency_id,transfer_duration,ic_price\n"
RULES = "fare_id,route_id,origin_id,destination_id,contains_id\n"
STOPS = "stop_id,stop_name,stop_lat,stop_lon,zone_id\nS1,一,35.0,139.0,Z1\nS2,二,35.0,139.0,Z2\n"
ROUTES = "route_id,route_type\n2,3\n"


def run(path, types=("FareAttribute", "FareRule"), normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, KEY, list(types), normalized, problems))
    return entities, problems


def found(problems):
    return [(p.code, p.file, p.line, p.column, p.level) for p in problems]


def test_catalog_examples(make_feed, schemas):
    path = make_feed({"agency.txt": AGENCY, "routes.txt": ROUTES,
                      "fare_attributes.txt": FARES + "F100,100,JPY,0,0,8000020131016,,-1\n",
                      "fare_rules.txt": RULES + "F100,2,,,\n"})
    entities, problems = run(path)
    assert entities == [
        {"id": f"urn:ngsi-ld:FareAttribute:{KEY}:F100", "type": "FareAttribute", "fareId": "F100", "price": 100,
         "currencyType": "JPY", "paymentMethod": 0, "transfers": 0,
         "agency": f"urn:ngsi-ld:Agency:{KEY}:8000020131016", "icPrice": -1},
        {"id": f"urn:ngsi-ld:FareRule:{KEY}:4799a3c8c58afdd0", "type": "FareRule",
         "fare": f"urn:ngsi-ld:FareAttribute:{KEY}:F100", "route": f"urn:ngsi-ld:Route:{KEY}:2"},
    ]
    assert len(problems) == 0
    assert all(errors(e, schemas) == [] for e in entities)
    norm = run(path, normalized=True)[0]
    assert norm[1]["fare"] == {"type": "Relationship", "object": f"urn:ngsi-ld:FareAttribute:{KEY}:F100"}
    assert all(errors(e, schemas) == [] for e in norm)


def test_toei_fares(schemas):
    for feed, key, fares, rules in (("toei-bus", "8000020130001-toeibus", 43, 3),
                                    ("toei-train", "8000020130001-toeitrain", 11, 30)):
        problems = Problems()
        with Feed(FIXTURES / feed) as f:
            entities = list(convert(f, key, ["FareAttribute", "FareRule"], False, problems))
        assert [e["type"] for e in entities] == ["FareAttribute"] * fares + ["FareRule"] * rules
        assert len(problems) == 0, feed
        assert all(errors(e, schemas) == [] for e in entities)
    # train: empty transfers means unlimited and is left out; zones as text
    assert "transfers" not in entities[0] and entities[fares]["originId"] == "600"


def test_fare_attribute_problems(make_feed):
    path = make_feed({"agency.txt": TWO_AGENCIES, "fare_attributes.txt": FARES +
                      "F1,210.00,JPY,1,,8000020131016,,\n"   # 2: a whole decimal: 210
                      "F2,210.5,jpy,2,3,,-1,-2\n"            # 3: everything wrong; agency missing with two
                      "F1,100,JPY,0,0,A2,,\n"                # 4: duplicate fare_id
                      ",,,,,A9,,\n"})                        # 5: required columns empty
    entities, problems = run(path, types=("FareAttribute",))
    assert [e["fareId"] for e in entities] == ["F1", "F2"]
    assert entities[0]["price"] == 210 and "transfers" not in entities[0]
    assert set(entities[1]) == {"id", "type", "fareId"}
    assert found(problems) == [
        ("not-integer", "fare_attributes.txt", 3, "price", "error"),
        ("not-format", "fare_attributes.txt", 3, "currency_type", "error"),
        ("not-allowed", "fare_attributes.txt", 3, "payment_method", "error"),
        ("not-allowed", "fare_attributes.txt", 3, "transfers", "error"),
        ("not-allowed", "fare_attributes.txt", 3, "transfer_duration", "error"),
        ("not-allowed", "fare_attributes.txt", 3, "ic_price", "error"),
        ("required-missing", "fare_attributes.txt", 3, "agency_id", "error"),
        ("duplicate-id", "fare_attributes.txt", 4, "fare_id", "error"),
        ("required-missing", "fare_attributes.txt", 5, "fare_id", "error"),
        ("required-missing", "fare_attributes.txt", 5, "price", "error"),
        ("required-missing", "fare_attributes.txt", 5, "currency_type", "error"),
        ("required-missing", "fare_attributes.txt", 5, "payment_method", "error"),
    ]


def test_fare_attributes_missing(make_feed):
    entities, problems = run(make_feed({"agency.txt": AGENCY}), types=("FareAttribute",))
    assert entities == []
    assert found(problems) == [("file-missing", "fare_attributes.txt", None, None, "warning")]


def test_fare_rule_problems(make_feed):
    path = make_feed({"stops.txt": STOPS, "routes.txt": ROUTES,
                      "fare_attributes.txt": FARES + "F1,100,JPY,0,,,,\n",
                      "fare_rules.txt": RULES +
                      "F1,,Z1,Z2,\n"          # 2: fine
                      "F9,2,,,Z9\n"           # 3: unknown fare and zone: still written
                      "F1,,Z1,Z2,\n"          # 4: duplicate
                      ",2,,,\n"               # 5: no fare
                      "F1,R9,,,\n"})          # 6: unknown route
    entities, problems = run(path, types=("FareRule",))
    assert [(e["fare"].rsplit(":", 1)[1], e.get("containsId")) for e in entities] == [
        ("F1", None), ("F9", "Z9"), ("F1", None)]
    assert entities[0]["originId"] == "Z1" and entities[0]["destinationId"] == "Z2"
    assert [(code, line, column) for code, _, line, column, _ in found(problems)] == [
        ("ref-missing", 3, "fare_id"),
        ("ref-missing", 3, "contains_id"),
        ("duplicate-id", 4, "fare_id, route_id, origin_id, destination_id, contains_id"),
        ("required-missing", 5, "fare_id"),
        ("ref-missing", 6, "route_id"),
    ]
    duplicate = next(p for p in problems if p.code == "duplicate-id")  # each language says "the hash" its way
    assert duplicate.en.startswith("the hash of fare_id, ") and "the hash" not in duplicate.ja
    assert duplicate.ja.startswith("fare_id, route_id, origin_id, destination_id, contains_id のハッシュ ")


# From the self-review

def test_price_read_exactly(make_feed):
    path = make_feed({"agency.txt": AGENCY, "fare_attributes.txt": FARES +
                      "F1,99999999999999999999,JPY,0,,,,\n"       # 2: kept exactly
                      "F2,210.0000000000000000001,JPY,0,,,,\n"    # 3: not whole
                      "F3,-5,JPY,0,,,,\n"                         # 4: negative
                      "F4,1e3,USD,0,,,,\n"})                      # 5: not a number; not yen
    entities, problems = run(path, types=("FareAttribute",))
    assert entities[0]["price"] == 99999999999999999999
    assert [e.get("price") for e in entities[1:]] == [None, None, None]
    assert entities[3]["currencyType"] == "USD"
    assert [(code, line, column, level) for code, _, line, column, level in found(problems)] == [
        ("not-integer", 3, "price", "error"),
        ("out-of-range", 4, "price", "error"),
        ("not-number", 5, "price", "error"),
        ("not-allowed", 5, "currency_type", "warning"),
    ]


def test_fare_rule_without_other_files(make_feed):
    path = make_feed({"fare_rules.txt": RULES + "F1,2,Z1,Z2,\n" "F1,2,Z2,Z1,\n"})
    entities, problems = run(path, types=("FareRule",))
    assert len(entities) == 2
    assert [(code, line, column) for code, _, line, column, _ in found(problems)] == [
        ("ref-missing", 2, "fare_id"),
        ("ref-missing", 2, "route_id"),
        ("ref-missing", 2, "origin_id"),
        ("ref-missing", 2, "destination_id"),
    ]


def test_fare_rule_to_a_duplicate_fare(make_feed):
    path = make_feed({"fare_attributes.txt": FARES + "F1,100,JPY,0,,,,\n" "F1,200,JPY,0,,,,\n",
                      "fare_rules.txt": RULES + "F1,,,,\n"})
    entities, problems = run(path)
    assert entities[-1]["fare"] == f"urn:ngsi-ld:FareAttribute:{KEY}:F1"
    assert [p.code for p in problems] == ["duplicate-id"]  # on fare_attributes.txt only
