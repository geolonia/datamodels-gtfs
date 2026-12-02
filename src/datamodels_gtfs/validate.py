"""Validating entities against the catalog's published JSON Schemas.

Needs the optional dependency ``jsonschema`` (``pip install datamodels-gtfs[validate]``).
Schemas are read from ``https://datamodels.jp/schema/transit/<Type>/v1.json``,
or from a folder with the same layout (``<dir>/transit/<Type>/v1.json``).
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

from .ngsi import unwrap

SCHEMA_URL = "https://datamodels.jp/schema/transit/{type}/v1.json"
ENV_DIR = "DATAMODELS_GTFS_SCHEMAS"


class SchemaStore:
    def __init__(self, directory: str | Path | None = None):
        directory = directory or os.environ.get(ENV_DIR)
        self.directory = Path(directory) if directory else None
        self._validators: dict[str, object] = {}

    def schema(self, entity_type: str) -> dict:
        if self.directory is not None:
            return json.loads((self.directory / "transit" / entity_type / "v1.json").read_text("utf-8"))
        url = SCHEMA_URL.format(type=entity_type)
        req = urllib.request.Request(url, headers={"User-Agent": "datamodels-gtfs"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https URL)
            return json.load(resp)

    def validator(self, entity_type: str):
        if entity_type not in self._validators:
            try:
                from jsonschema import Draft202012Validator, FormatChecker
            except ImportError as e:  # pragma: no cover
                raise RuntimeError(
                    "validation needs jsonschema: pip install 'datamodels-gtfs[validate]'"
                ) from e
            schema = self.schema(entity_type)
            self._validators[entity_type] = Draft202012Validator(schema, format_checker=FormatChecker())
        return self._validators[entity_type]


def key_values(entity: dict) -> dict:
    """The plain key-values form the schemas describe, from key-values or normalized input."""
    if "@context" not in entity and not any(
        isinstance(v, dict) and v.get("type") in ("Property", "Relationship", "LanguageProperty",
                                                  "GeoProperty", "JsonProperty", "VocabProperty")
        for v in entity.values()
    ):
        return unwrap(entity)
    out = {}
    for name, value in entity.items():
        if name == "@context":
            continue
        if isinstance(value, dict) and "type" in value and name not in ("id", "type"):
            for member in ("value", "object", "languageMap", "json", "vocab"):
                if member in value:
                    out[name] = value[member]
                    break
            else:
                out[name] = value
        else:
            out[name] = value
    return out


def errors(entity: dict, store: SchemaStore) -> list[str]:
    """Schema errors of one entity, as ``path: message`` lines; empty when it is valid."""
    plain = key_values(entity)
    validator = store.validator(plain.get("type", ""))
    found = []
    for err in sorted(validator.iter_errors(plain), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in err.absolute_path) or "(entity)"
        found.append(f"{path}: {err.message}")
    return found
