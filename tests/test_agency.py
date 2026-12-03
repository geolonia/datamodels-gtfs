from __future__ import annotations

import json

import pytest

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

AGENCY_HEADER = (
    "agency_id,agency_name,agency_url,agency_timezone,agency_lang,agency_phone,agency_fare_url,cemv_support\n"
)
KAZAGURUMA = (
    "8000020131016,千代田区,https://www.city.chiyoda.lg.jp/,Asia/Tokyo,ja,03-5211-4209,"
    "https://www.city.chiyoda.lg.jp/fare.html,1\n"
)


def run(path, feed_key="8000020131016-kazaguruma", normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, ["Agency"], normalized, problems))
    return entities, problems


def codes(problems):
    return [p.code for p in problems]


def test_toei_train_field_value_translations(schemas):
    entities, problems = run(FIXTURES / "toei-train", "8000020130001-toeitrain")
    assert entities == [{
        "id": "urn:ngsi-ld:Agency:8000020130001-toeitrain:toei",
        "type": "Agency",
        "agencyId": "toei",
        "label": {"languageMap": {"ja": "東京都交通局", "en": "Tokyo Metropolitan Bureau of Transportation"}},
        "url": "https://www.kotsu.metro.tokyo.jp/",
        "agencyTimezone": "Asia/Tokyo",
        "agencyLang": "ja",
    }]
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []


def test_toei_bus_no_translation_and_other_tables_ignored(schemas):
    entities, problems = run(FIXTURES / "toei-bus", "8000020130001-toeibus")
    assert [e["id"] for e in entities] == ["urn:ngsi-ld:Agency:8000020130001-toeibus:8000020130001"]
    assert entities[0]["label"] == {"languageMap": {"ja": "都営バス"}}
    # translations of stops are not reported while stops are not converted
    assert len(problems) == 0
    assert errors(entities[0], schemas) == []


def test_record_id_translations_and_normalized(make_feed, schemas):
    path = make_feed({
        "agency.txt": AGENCY_HEADER + KAZAGURUMA,
        "translations.txt": (
            "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
            "agency,agency_name,ja-Hrkt,ちよだく,8000020131016,,\n"
            "agency,agency_name,en,Chiyoda City,8000020131016,,\n"
        ),
    })
    (kv,), problems = run(path)
    assert len(problems) == 0
    assert kv["label"] == {"languageMap": {"ja": "千代田区", "ja-Hrkt": "ちよだく", "en": "Chiyoda City"}}
    assert kv["telephone"] == "03-5211-4209"
    assert kv["cemvSupport"] == 1
    assert errors(kv, schemas) == []

    (norm,), _ = run(path, normalized=True)
    assert norm["@context"][0] == "https://datamodels.jp/context/transit/v1.jsonld"
    assert norm["label"] == {"type": "LanguageProperty", "languageMap": kv["label"]["languageMap"]}
    assert norm["agencyId"] == {"type": "Property", "value": "8000020131016"}
    assert norm["cemvSupport"] == {"type": "Property", "value": 1}
    assert errors(norm, schemas) == []


def test_record_id_wins_over_field_value(make_feed):
    path = make_feed({
        "agency.txt": AGENCY_HEADER + KAZAGURUMA,
        "translations.txt": (
            "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
            "agency,agency_name,en,Chiyoda,,,千代田区\n"
            "agency,agency_name,en,Chiyoda City,8000020131016,,\n"
        ),
    })
    (kv,), problems = run(path)
    assert kv["label"]["languageMap"]["en"] == "Chiyoda City"
    assert len(problems) == 0


def test_translation_problems(make_feed):
    path = make_feed({
        "agency.txt": AGENCY_HEADER + KAZAGURUMA,
        "translations.txt": (
            "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"
            "agency,agency_name,en,Chiyoda City,8000020131016,,\n"
            "agency,agency_name,en,Chiyoda Ward,8000020131016,,\n"      # duplicate
            "agency,agency_name,ja,ちよだ,8000020131016,,\n"            # differs from the field
            "agency,agency_name,en,Nowhere,9999,,\n"                    # matches no agency
            "agency,agency_name,en,Both,8000020131016,,千代田区\n"      # both keys
            "agency,agency_name,en,Neither,,,\n"                        # no key
            "agency,agency_name,,No language,8000020131016,,\n"         # missing language
        ),
    })
    (kv,), problems = run(path)
    assert kv["label"]["languageMap"] == {"ja": "千代田区", "en": "Chiyoda City"}
    assert codes(problems) == [
        "translation-duplicate", "translation-both-keys", "translation-no-key",
        "translation-missing-value", "translation-differs", "translation-unmatched",
    ]
    lines = {p.code: p.line for p in problems}
    assert lines["translation-duplicate"] == 3
    assert lines["translation-unmatched"] == 5
    assert lines["translation-differs"] == 2  # line of the agency row


def test_agency_row_problems(make_feed):
    path = make_feed({
        "agency.txt": AGENCY_HEADER
        + ",名無し,https://example.jp/,Asia/Tokyo,ja,,,\n"
        + "A1,事業者,https://example.jp/,Asia/Tokyo,ja,,,3\n"
        + "A2,事業者2,https://example.jp/,Asia/Tokyo,ja,,,x\n",
    })
    entities, problems = run(path)
    assert [e["agencyId"] for e in entities] == ["A1", "A2"]
    assert all("cemvSupport" not in e for e in entities)
    assert [(p.code, p.line, p.column) for p in problems] == [
        ("agency-no-id", 2, "agency_id"),
        ("not-allowed", 3, "cemv_support"),
        ("not-integer", 4, "cemv_support"),
    ]
    assert problems.items[0].ja.startswith("agency_id がありません")


def test_ids_are_url_encoded(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + "都営 バス/1,都営バス,https://example.jp/,Asia/Tokyo,ja,,,\n"})
    (kv,), _ = run(path)
    assert kv["id"] == "urn:ngsi-ld:Agency:8000020131016-kazaguruma:%E9%83%BD%E5%96%B6%20%E3%83%90%E3%82%B9%2F1"
    assert kv["agencyId"] == "都営 バス/1"


def test_zip_with_folder_and_bom(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA}, zip_dir="gtfs", bom=True)
    (kv,), problems = run(path)
    assert kv["agencyId"] == "8000020131016"
    assert len(problems) == 0


def test_missing_agency_file(make_feed):
    path = make_feed({"stops.txt": "stop_id\n"})
    entities, problems = run(path)
    assert entities == []
    assert codes(problems) == ["file-missing"]


def test_bad_feed_key(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    with pytest.raises(ValueError, match="feed key"):
        run(path, feed_key="都営:bus")


def test_schema_catches_bad_values(make_feed, schemas):
    path = make_feed({"agency.txt": AGENCY_HEADER + "A1,X,https://example.jp/,Asia/Tokyo,ja,0120 000 000,,\n"})
    (kv,), problems = run(path)
    assert [(p.code, p.column) for p in problems] == [("bad-format", "agency_phone")]
    assert any(e.startswith("telephone:") for e in errors({**kv, "telephone": "0120 000 000"}, schemas))


def test_cli_static_and_validate(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    out = tmp_path / "out.jsonl"
    problems_json = tmp_path / "problems.json"
    code = main(["--lang", "ja", "static", str(FIXTURES / "toei-train"), "--feed-key", "8000020130001-toeitrain",
                 "--normalized", "-o", str(out), "--problems-json", str(problems_json)])
    # Toei gives no kana reading (ja-Hrkt) of its station names, which GTFS-JP and the schema require
    assert code == 1
    assert "455 件のエンティティ、エラー 149 件、警告 4 件" in capsys.readouterr().err
    entities = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
    assert [e["type"] for e in entities[:2]] == ["FeedInfo", "Agency"]
    assert {e["type"] for e in entities} == {"FeedInfo", "Agency", "Stop", "Route", "Calendar", "CalendarDate",
                                           "Trip", "StopTime", "FareAttribute", "FareRule"}
    reported = json.loads(problems_json.read_text("utf-8"))
    assert {p["code"] for p in reported} == {"reading-missing", "default-filled"}
    assert [p["line"] for p in reported if p["code"] == "default-filled"] == [2, 3, 4, 5]

    # the schema finds the same 149 stops, and nothing else
    code = main(["--lang", "en", "validate", str(out), "--schemas", str(FIXTURES.parent / "schemas")])
    assert code == 1
    err = capsys.readouterr().err
    assert "149 of 455 entities" in err
    assert err.count("label: 'ja-Hrkt' is a required property") == 149


def test_cli_errors_exit_1(make_feed, capsys):
    from datamodels_gtfs.cli import main

    path = make_feed({"agency.txt": AGENCY_HEADER + ",X,https://example.jp/,Asia/Tokyo,ja,,,\n"})
    assert main(["--lang", "en", "static", str(path), "--feed-key", "k"]) == 1
    err = capsys.readouterr().err
    assert "error agency-no-id: agency.txt:2 agency_id:" in err


def test_cli_missing_feed(tmp_path, capsys):
    from datamodels_gtfs.cli import main

    assert main(["static", str(tmp_path / "nope.zip"), "--feed-key", "k"]) == 2
