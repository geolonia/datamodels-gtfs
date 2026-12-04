"""Typed dates in normalized form: {"@type": "Date" or "DateTime", "@value": …} (catalog guide, "normalized")."""

from __future__ import annotations

import json

import pytest

from datamodels_gtfs.ngsi import normalize
from datamodels_gtfs.realtime import CONVERTERS as REALTIME
from datamodels_gtfs.static import CONVERTERS as STATIC
from datamodels_gtfs.validate import key_values

from .conftest import HERE

SCHEMAS = HERE / "schemas" / "transit"
MODULES = {**STATIC, **REALTIME}
FORMATS = {"date": "Date", "date-time": "DateTime"}


def _formats(schema) -> set[str]:
    if not isinstance(schema, dict):
        return set()
    found = {schema["format"]} if "format" in schema else set()
    for key in ("anyOf", "oneOf", "allOf"):
        for part in schema.get(key, []):
            found |= _formats(part)
    return found & FORMATS.keys()


@pytest.mark.parametrize("name", sorted(MODULES))
def test_dates_follow_the_schema(name):
    """Every top-level Property with format date or date-time, and only those, is typed."""
    schema = json.loads((SCHEMAS / name / "v1.json").read_text("utf-8"))
    properties = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        properties.update(part.get("properties", {}))
    expected = {}
    for attr, prop in properties.items():
        if prop.get("x-ngsi", {}).get("type", "Property") == "Property":  # not a geometry, which is a $ref
            assert "$ref" not in prop, f"{name}.{attr}: a $ref would hide a date format from this test"
        formats = _formats(prop)
        if formats:
            assert len(formats) == 1, f"{name}.{attr}: date or date-time, typed by its value"
            expected[attr] = FORMATS[formats.pop()]
    assert getattr(MODULES[name], "DATES", {}) == expected


def test_typed_values_read_back():
    entity = {"id": "urn:ngsi-ld:CalendarDate:k:a", "type": "CalendarDate", "serviceId": "a", "date": "2026-07-20"}
    norm = normalize(entity, {"serviceId": "Property", "date": "Property"}, {"date": "Date"})
    assert norm["date"] == {"type": "Property", "value": {"@type": "Date", "@value": "2026-07-20"}}
    assert key_values(norm)["date"] == "2026-07-20"
    json_value = {"type": "JsonProperty", "json": {"@type": "Date", "@value": "1"}}
    assert key_values({"id": "x", "type": "T", "data": json_value})["data"] == json_value["json"]
