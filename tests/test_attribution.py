"""Attribution: organisations credited for the feed."""

from __future__ import annotations

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.static.attribution import HASHED
from datamodels_gtfs.static.transfer import key_hash
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
HEADER = ("attribution_id,agency_id,route_id,trip_id,organization_name,is_producer,is_operator,is_authority,"
          "attribution_url,attribution_email,attribution_phone\n")
AGENCY = "agency_id,agency_name,agency_url,agency_timezone\nA1,千代田区,https://example.jp,Asia/Tokyo\n"
ROUTES = "route_id,route_type\nR1,3\n"


def run(path, feed_key=KEY, normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, ["Attribution"], normalized, problems))
    return entities, problems


def found(problems):
    return [(p.code, p.line, p.column, p.level) for p in problems]


def test_catalog_example(make_feed, schemas):
    path = make_feed({"attributions.txt": HEADER + "operator-1,,,,日立自動車交通,0,1,0,,,03-3222-9977\n",
                      "translations.txt": "table_name,field_name,language,translation,record_id,record_sub_id,"
                      "field_value\n"
                      "attributions,organization_name,ja-Hrkt,ひたちじどうしゃこうつう,operator-1,,\n"
                      "attributions,organization_name,en,Hitachi Automobile Transportation,operator-1,,\n"})
    entities, problems = run(path)
    assert entities == [{
        "id": f"urn:ngsi-ld:Attribution:{KEY}:operator-1", "type": "Attribution", "attributionId": "operator-1",
        "label": {"languageMap": {"ja": "日立自動車交通", "ja-Hrkt": "ひたちじどうしゃこうつう",
                                  "en": "Hitachi Automobile Transportation"}},
        "isProducer": False, "isOperator": True, "isAuthority": False, "telephone": "03-3222-9977",
    }]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []
    norm = run(path, normalized=True)[0][0]
    assert norm["isOperator"] == {"type": "Property", "value": True}
    assert errors(norm, schemas) == []


def test_toei_attributions(schemas):
    entities, problems = run(FIXTURES / "toei-bus", "8000020130001-toeibus")
    assert len(problems) == 0
    # no attribution_id: the id is the hash of the row
    digest = key_hash(("", "", "", "東京都交通局", "0", "1", "1", "https://www.kotsu.metro.tokyo.jp/", "", ""))
    assert entities[0]["id"] == f"urn:ngsi-ld:Attribution:8000020130001-toeibus:{digest}"
    assert "attributionId" not in entities[0]
    assert [(e["isProducer"], e["isOperator"], e["isAuthority"]) for e in entities] == [
        (False, True, True), (True, False, False)]
    assert all(errors(e, schemas) == [] for e in entities)


def test_row_problems(make_feed, schemas):
    path = make_feed({"agency.txt": AGENCY, "routes.txt": ROUTES, "attributions.txt": HEADER +
                      "a1,A1,R1,,会社,1,,,,,\n"            # 2: agency and route: route left out
                      "a2,,,,会社,0,0,,,,\n"                # 3: no role is 1
                      "a3,,,,会社,2,,,ftp//x,x,123\n"       # 4: role 2 (reported, not role-missing); bad texts
                      "a1,,,,会社,1,,,,,\n"                 # 5: duplicate attribution_id
                      "a5,,R9,,,1,,,,,\n"})                 # 6: no name; unknown route
    entities, problems = run(path)
    assert [e["attributionId"] for e in entities] == ["a1", "a2", "a3", "a5"]
    assert "route" not in entities[0] and entities[0]["agency"] == f"urn:ngsi-ld:Agency:{KEY}:A1"
    assert errors(entities[0], schemas) == []
    assert found(problems) == [
        ("not-allowed", 2, "route_id", "error"),
        ("role-missing", 3, "is_producer", "error"),
        ("not-allowed", 4, "is_producer", "error"),
        ("bad-format", 4, "attribution_url", "error"),
        ("bad-format", 4, "attribution_email", "error"),
        ("bad-format", 4, "attribution_phone", "error"),
        ("duplicate-id", 5, "attribution_id", "error"),
        ("required-missing", 6, "organization_name", "error"),
        ("ref-missing", 6, "route_id", "error"),
    ]


def test_rows_of_one_organisation_without_id(make_feed):
    # The same organisation with two roles on two rows: two ids, since every column is hashed.
    entities, problems = run(make_feed({"attributions.txt": HEADER + ",,,,会社,1,,,,,\n" ",,,,会社,,1,,,,\n"
                                        ",,,,会社,1,,,,,\n"}))
    assert len(entities) == 2 and entities[0]["id"] != entities[1]["id"]
    assert found(problems) == [("duplicate-id", 4, ", ".join(HASHED), "error")]


# From the self-review

def test_three_scopes_and_translation_by_value(make_feed):
    path = make_feed({"agency.txt": AGENCY, "routes.txt": ROUTES,
                      "trips.txt": "route_id,service_id,trip_id\nR1,平日,T1\n",
                      "attributions.txt": HEADER + ",A1,R1,T1,会社,01,,,,,\n",
                      "translations.txt": "table_name,field_name,language,translation,record_id,record_sub_id,"
                      "field_value\nattributions,organization_name,en,Company,,,会社\n"})
    entities, problems = run(path)
    assert set(entities[0]) == {"id", "type", "agency", "label", "isProducer"}
    assert entities[0]["label"] == {"languageMap": {"ja": "会社", "en": "Company"}}
    assert entities[0]["isProducer"] is True
    assert found(problems) == [("not-allowed", 2, "route_id", "error"), ("not-allowed", 2, "trip_id", "error")]


def test_no_japanese_label(make_feed):
    """An English feed without a ja translation: the schema requires label.ja, so it is reported (CodeRabbit)."""
    feed_info = ("feed_publisher_name,feed_publisher_url,feed_lang\n千代田区,https://example.jp/,en\n")
    path = make_feed({"feed_info.txt": feed_info, "attributions.txt": HEADER + "op,,,,Company,1,0,0,,,\n"})
    (entity,), problems = run(path)
    assert entity["label"] == {"languageMap": {"en": "Company"}}  # the original keeps its language tag
    assert found(problems) == [("required-missing", 2, "organization_name", "error")]

    translated = ("table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
                  "attributions,organization_name,ja,会社,op,,\n")
    path = make_feed({"feed_info.txt": feed_info, "attributions.txt": HEADER + "op,,,,Company,1,0,0,,,\n",
                      "translations.txt": translated})
    (entity,), problems = run(path)
    assert entity["label"] == {"languageMap": {"en": "Company", "ja": "会社"}} and len(problems) == 0
