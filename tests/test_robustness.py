"""Feed reading errors, row checks, language tags and the CLI's error paths (self-review of #2)."""

from __future__ import annotations

import json
import zipfile

import pytest

from datamodels_gtfs.cli import main
from datamodels_gtfs.feed import Feed, FeedError
from datamodels_gtfs.lang import normalize
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import SCHEMAS
from .test_agency import AGENCY_HEADER, KAZAGURUMA

TR_HEADER = "table_name,field_name,language,translation,record_id,record_sub_id,field_value\n"


def run(path):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, "k", ["Agency"], False, problems))
    return entities, problems


def test_duplicate_agency_id(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA + KAZAGURUMA})
    entities, problems = run(path)
    assert len(entities) == 1
    assert [(p.code, p.line) for p in problems] == [("duplicate-id", 3)]
    assert "line 2" in problems.items[0].en


def test_short_row_and_required_fields(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + "A1,バス\n"})
    (entity,), problems = run(path)
    assert entity["label"] == {"languageMap": {"ja": "バス"}}
    assert [(p.code, p.column) for p in problems] == [
        ("csv-missing-cells", None),
        ("required-missing", "agency_url"),
        ("required-missing", "agency_timezone"),
        ("required-missing", "agency_lang"),
    ]
    assert len(problems.errors) == 3


def test_multiline_record_reports_its_first_line(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + '"A\n1",X,https://example.jp/,Asia/Tokyo,ja,,,\nA2,Y\n'})
    entities, problems = run(path)
    assert entities[0]["agencyId"] == "A\n1"
    assert [(p.code, p.line) for p in problems][0] == ("csv-missing-cells", 4)


@pytest.mark.parametrize("content, words", [
    (b"agency_id,agency_name\nA1,\xff\xfe\n", "not UTF-8"),
    (b"agency_id,agency_name\nA1,a\x00b\n", "NUL"),
])
def test_unreadable_file(tmp_path, content, words):
    folder = tmp_path / "feed"
    folder.mkdir()
    (folder / "agency.txt").write_bytes(content)
    with pytest.raises(FeedError) as info:
        run(folder)
    assert info.value.problem.file == "agency.txt"
    assert info.value.problem.line == 2
    assert words in info.value.problem.en


def test_cli_unreadable_file_keeps_problems_and_no_output(tmp_path, capsys):
    folder = tmp_path / "feed"
    folder.mkdir()
    (folder / "agency.txt").write_bytes(b"agency_id,agency_name\nA1,\xff\n")
    out, pj = tmp_path / "out.jsonl", tmp_path / "p.json"
    assert main(["--lang", "en", "static", str(folder), "--feed-key", "k", "-o", str(out),
                 "--problems-json", str(pj)]) == 2
    assert not out.exists()
    assert [p["code"] for p in json.loads(pj.read_text("utf-8"))] == ["feed-unreadable"]
    assert list(tmp_path.glob(".datamodels-gtfs-*")) == []
    assert "agency.txt:2" in capsys.readouterr().err


def test_cli_bad_key_leaves_output_alone(make_feed, tmp_path):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    out = tmp_path / "out.jsonl"
    out.write_text("keep\n")
    assert main(["static", str(path), "--feed-key", "bad:key", "-o", str(out)]) == 2
    assert out.read_text() == "keep\n"


def test_zip_prefers_top_level(tmp_path):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("old/agency.txt", AGENCY_HEADER + "OLD,X,https://example.jp/,Asia/Tokyo,ja,,,\n")
        z.writestr("agency.txt", AGENCY_HEADER + KAZAGURUMA)
    (entity,), _ = run(path)
    assert entity["agencyId"] == "8000020131016"


def test_language_tags(make_feed):
    assert normalize("JA-hrkt") == "ja-Hrkt"
    assert normalize("en-us") == "en-US"
    assert normalize("ja_Hrkt") is None
    path = make_feed({
        "agency.txt": AGENCY_HEADER + KAZAGURUMA,
        "translations.txt": TR_HEADER
        + "agency,agency_name,ja_Hrkt,ちよだく,8000020131016,,\n"
        + "agency,agency_name,EN,Chiyoda City,8000020131016,,\n"
        + "agency,agency_name,en,Chiyoda,8000020131016,,\n"
        + "agency,agency_name,fr,Chiyoda,8000020131016,3,\n"
        + "agency,agency_url,en,https://example.jp/en/,8000020131016,,\n",
    })
    (entity,), problems = run(path)
    assert entity["label"]["languageMap"] == {"ja": "千代田区", "en": "Chiyoda City", "fr": "Chiyoda"}
    assert [p.code for p in problems] == [
        "translation-bad-language", "translation-duplicate", "translation-sub-id-not-allowed",
        "translation-field-not-converted",
    ]


def test_feed_language_is_normalized(make_feed):
    path = make_feed({
        "agency.txt": AGENCY_HEADER + KAZAGURUMA,
        "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang\nX,https://example.jp/,JA\n",
    })
    (entity,), _ = run(path)
    assert entity["label"] == {"languageMap": {"ja": "千代田区"}}


def test_validate_checks_uri_format(make_feed, schemas):
    path = make_feed({"agency.txt": AGENCY_HEADER + "A1,X,not a uri,Asia/Tokyo,ja,,,\n"})
    (entity,), problems = run(path)
    # reported at conversion with the feed's line, and left out
    assert [(p.code, p.line, p.column) for p in problems] == [("bad-format", 2, "agency_url")]
    assert "url" not in entity
    # the schema checks the format too
    assert any(e.startswith("url:") for e in errors({**entity, "url": "not a uri"}, schemas))


@pytest.mark.parametrize("line, words", [
    ("not json", "not JSON"),
    ("[1, 2]", "not a JSON object"),
    ('{"id": "x", "type": "../../etc/x"}', "not a type name"),
    ('{"id": "x", "type": "Nope"}', "no type 'Nope'"),
])
def test_cli_validate_bad_lines(tmp_path, capsys, line, words):
    f = tmp_path / "in.jsonl"
    f.write_text(line + "\n")
    assert main(["--lang", "en", "validate", str(f), "--schemas", str(SCHEMAS)]) == 1
    assert words in capsys.readouterr().err


# CodeRabbit on #2


def test_unclosed_quote_is_an_error(tmp_path):
    folder = tmp_path / "feed"
    folder.mkdir()
    (folder / "agency.txt").write_text(
        AGENCY_HEADER + 'A1,X,https://example.jp/,Asia/Tokyo,ja,"123,,\n' + KAZAGURUMA, encoding="utf-8")
    with pytest.raises(FeedError, match="broken CSV"):
        run(folder)


def test_nul_in_header(tmp_path):
    folder = tmp_path / "feed"
    folder.mkdir()
    (folder / "agency.txt").write_bytes(b"agency_id,agency_phone\x00\nA1,03-1234-5678\n")
    with pytest.raises(FeedError) as info:
        run(folder)
    assert info.value.problem.line == 1


def test_encrypted_zip_member(tmp_path):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("agency.txt", AGENCY_HEADER + KAZAGURUMA)
    data = bytearray(path.read_bytes())
    # set the "encrypted" flag in the local header and the central directory entry
    for sig in (b"PK\x03\x04", b"PK\x01\x02"):
        i = data.find(sig)
        off = i + (6 if sig == b"PK\x03\x04" else 8)
        data[off] |= 0x1
    path.write_bytes(bytes(data))
    with pytest.raises(FeedError, match="encrypted"):
        run(path)


def test_feed_key_with_trailing_newline(make_feed):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    with pytest.raises(ValueError, match="feed key"):
        with Feed(path) as feed:
            list(convert(feed, "k\n", ["Agency"]))


def test_cli_stdout_gets_nothing_when_a_file_is_unreadable(tmp_path, capsys):
    folder = tmp_path / "feed"
    folder.mkdir()
    # the first agency converts before the bad line is read
    (folder / "agency.txt").write_bytes(
        (AGENCY_HEADER + KAZAGURUMA).encode() + b"A2,a\x00b,https://example.jp/,Asia/Tokyo,ja,,,\n")
    assert main(["--lang", "en", "static", str(folder), "--feed-key", "k"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "feed-unreadable" in captured.err


def test_cli_validate_unreadable_input(tmp_path, capsys):
    f = tmp_path / "in.jsonl"
    f.write_bytes(b'{"id": "x"}\n\xff\xfe\n')
    assert main(["--lang", "en", "validate", str(f), "--schemas", str(SCHEMAS)]) == 2
    assert "cannot read the input" in capsys.readouterr().err


def test_validate_key_values_with_context_and_bad_context(schemas):
    entity = {
        "id": "urn:ngsi-ld:Agency:k:A1", "type": "Agency", "agencyId": "A1",
        "label": {"languageMap": {"ja": "東京都交通局"}}, "url": "https://example.jp/",
        "agencyTimezone": "Asia/Tokyo", "agencyLang": "ja",
        "@context": "https://datamodels.jp/context/transit/v1.jsonld",
    }
    assert errors(entity, schemas) == []
    from datamodels_gtfs.ngsi import normalize
    from datamodels_gtfs.static.agency import KINDS

    norm = normalize({k: v for k, v in entity.items() if k != "@context"}, KINDS)
    assert errors(norm, schemas) == []
    norm["@context"] = 123
    assert any(e.startswith("@context:") for e in errors(norm, schemas))


def test_cli_output_folder_missing(make_feed, tmp_path, capsys):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    out = tmp_path / "missing" / "out.jsonl"
    assert main(["--lang", "en", "static", str(path), "--feed-key", "k", "-o", str(out)]) == 2
    assert "cannot write the output" in capsys.readouterr().err
    assert not out.parent.exists()


def test_cli_problems_json_folder_missing(make_feed, tmp_path, capsys):
    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    out, pj = tmp_path / "out.jsonl", tmp_path / "missing" / "p.json"
    assert main(["--lang", "en", "static", str(path), "--feed-key", "k", "-o", str(out),
                 "--problems-json", str(pj)]) == 2
    assert "cannot write the problems file" in capsys.readouterr().err
    assert out.exists()  # the entities were complete and are kept


def test_cli_validate_broken_schema_file(tmp_path, capsys):
    (tmp_path / "transit" / "Agency").mkdir(parents=True)
    (tmp_path / "transit" / "Agency" / "v1.json").write_text("{not json")
    f = tmp_path / "in.jsonl"
    f.write_text('{"id": "x", "type": "Agency"}\n')
    assert main(["--lang", "en", "validate", str(f), "--schemas", str(tmp_path)]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_cli_output_not_a_regular_file(make_feed, tmp_path):
    """-o /dev/null or /dev/stdout: no temporary file can be made next to it, so it is copied into."""
    import errno
    import os

    path = make_feed({"agency.txt": AGENCY_HEADER + KAZAGURUMA})
    status = main(["static", str(path), "--feed-key", "k", "-o", str(tmp_path / "out.jsonl")])  # 1: problems
    assert status != 2 and main(["static", str(path), "--feed-key", "k", "-o", os.devnull]) == status
    assert main(["realtime", str(tmp_path / "missing.pb"), "--feed-key", "k", "-o", os.devnull]) == 2
    if hasattr(os, "mkfifo"):  # a FIFO, read while it is written
        import threading

        fifo = tmp_path / "fifo"
        os.mkfifo(fifo)
        lines = []

        def read():
            with open(fifo, encoding="utf-8") as f:
                lines.extend(f)

        reader = threading.Thread(target=read, daemon=True)  # daemon: a failed run must not hang pytest
        reader.start()
        try:
            assert main(["static", str(path), "--feed-key", "k", "-o", str(fifo)]) == status
        finally:
            if reader.is_alive():  # the run did not open the FIFO: release the reader
                try:
                    os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
                except OSError as error:  # ENXIO: the reader closed the FIFO in the meantime
                    if error.errno != errno.ENXIO:
                        raise
            reader.join(5)
        assert not reader.is_alive()
        assert [json.loads(line)["type"] for line in lines] == ["Agency"]
