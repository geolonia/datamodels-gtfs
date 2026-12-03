"""How validate reads the catalog schemas that a schema refers to with $ref."""

from __future__ import annotations

import json
import shutil
import urllib.error

import pytest
from referencing.exceptions import NoSuchResource

from datamodels_gtfs.validate import BASE_URL, SchemaStore, ToolError, _SameSiteRedirects, errors

from .conftest import FIXTURES

SCHEMAS = FIXTURES.parent / "schemas"

STOP = {"id": "urn:ngsi-ld:Stop:k:S1", "type": "Stop", "stopId": "S1", "locationType": 0,
        "label": {"languageMap": {"ja": "乗り場", "ja-Hrkt": "のりば"}},
        "location": {"type": "Point", "coordinates": [139.0, 35.0]}}


def test_ref_read_from_the_same_folder(schemas):
    assert errors(STOP, schemas) == []
    assert errors({**STOP, "location": {"type": "Point", "coordinates": "x"}}, schemas)
    assert "common/Geometry/v1.0.0.json" in schemas._documents  # read once, then cached


@pytest.mark.parametrize("uri", [
    "https://example.com/schema/common/Geometry/v1.0.0.json",
    BASE_URL + "../secret.json",
    BASE_URL + "common/../transit/Stop/v1.json",
    BASE_URL + "common/Geometry/v1.0.0.json?x=1",
    BASE_URL + "common/Geometry/v1.0.0.json\n",
    BASE_URL + "common/Geometry/v1.0.0.json#/x",
])
def test_refs_outside_the_catalog_are_refused_before_reading(uri):
    store = SchemaStore(SCHEMAS)

    def never(path):
        raise AssertionError(f"{path!r} passed the guard")

    store.document = never
    with pytest.raises(NoSuchResource):
        store._retrieve(uri)


def test_missing_catalog_document(schemas):
    with pytest.raises(NoSuchResource):
        schemas._retrieve(BASE_URL + "common/Nope/v1.json")


def test_missing_ref_is_a_tool_error(tmp_path):
    root = tmp_path / "schemas"
    (root / "transit" / "Stop").mkdir(parents=True)
    src = json.loads((SCHEMAS / "transit" / "Stop" / "v1.json").read_text("utf-8"))
    (root / "transit" / "Stop" / "v1.json").write_text(json.dumps(src), "utf-8")
    with pytest.raises(ToolError, match="refers to"):
        errors(STOP, SchemaStore(root))
    shutil.copytree(SCHEMAS / "common", root / "common")
    assert errors(STOP, SchemaStore(root)) == []


def test_redirects_leave_the_site_refused():
    handler = _SameSiteRedirects()
    with pytest.raises(urllib.error.HTTPError, match="refused"):
        handler.redirect_request(None, None, 302, "Found", {}, "https://example.com/x.json")
