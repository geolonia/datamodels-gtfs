"""Validating entities against the catalog's published JSON Schemas.

Needs the optional dependencies of the ``validate`` extra
(``pip install 'datamodels-gtfs[validate]'``): jsonschema, with the format
checkers for ``uri`` and ``email``. Schemas are read from
``https://datamodels.jp/schema/transit/<Type>/v1.json``, or from a folder with
the same layout (``<dir>/transit/<Type>/v1.json``).
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from .ngsi import unwrap

SCHEMA_URL = "https://datamodels.jp/schema/transit/{type}/v1.json"
ENV_DIR = "DATAMODELS_GTFS_SCHEMAS"
TYPE_NAME = re.compile(r"^[A-Z][A-Za-z]*$")
NGSI_TYPES = ("Property", "Relationship", "LanguageProperty", "GeoProperty", "JsonProperty", "VocabProperty")


class ToolError(Exception):
    """The tool cannot validate at all (missing dependency, schema not reachable)."""


class SchemaStore:
    def __init__(self, directory: str | Path | None = None):
        directory = directory or os.environ.get(ENV_DIR)
        self.directory = Path(directory) if directory else None
        self._validators: dict[str, object] = {}

    def schema(self, entity_type: str) -> dict | None:
        """The schema of ``entity_type``, or ``None`` when the catalog has no such type."""
        if self.directory is not None:
            path = self.directory / "transit" / entity_type / "v1.json"
            if not path.is_file():
                return None
            try:
                return json.loads(path.read_text("utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as e:
                raise ToolError(f"cannot read {path}: {e}") from e
        url = SCHEMA_URL.format(type=entity_type)
        req = urllib.request.Request(url, headers={"User-Agent": "datamodels-gtfs"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https URL)
                return json.load(resp)
        except json.JSONDecodeError as e:
            raise ToolError(f"cannot read {url}: not JSON ({e})") from e
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise ToolError(f"cannot read {url}: {e}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise ToolError(f"cannot read {url}: {e}") from e

    def validator(self, entity_type: str):
        if entity_type not in self._validators:
            try:
                from jsonschema import Draft202012Validator
            except ImportError as e:
                raise ToolError("validation needs jsonschema: pip install 'datamodels-gtfs[validate]'") from e
            schema = self.schema(entity_type)
            self._validators[entity_type] = (
                None if schema is None
                else Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
            )
        return self._validators[entity_type]


def key_values(entity: dict) -> dict:
    """The plain key-values form the schemas describe, from key-values or normalized input.

    Each attribute is read on its own: a normalized attribute (``type`` of an
    NGSI-LD attribute type) gives its value, object or map, and a key-values
    wrapper (``languageMap``, ``json``, ``vocab``) its content. ``@context`` is
    kept, since the schemas check it too.
    """
    out = {}
    for name, value in entity.items():
        if name not in ("id", "type", "@context") and isinstance(value, dict):
            if value.get("type") in NGSI_TYPES:
                for member in ("value", "object", "languageMap", "json", "vocab"):
                    if member in value:
                        value = value[member]
                        break
            else:
                value = unwrap({name: value})[name]
        out[name] = value
    return out


def errors(entity: object, store: SchemaStore) -> list[str]:
    """Schema errors of one entity, as ``path: message`` lines; empty when it is valid."""
    if not isinstance(entity, dict):
        return ["(entity): not a JSON object"]
    entity_type = entity.get("type")
    if not isinstance(entity_type, str) or not TYPE_NAME.match(entity_type):
        return [f"type: {entity_type!r} is not a type name"]
    validator = store.validator(entity_type)
    if validator is None:
        return [f"type: the catalog's transit subject has no type {entity_type!r}"]
    plain = key_values(entity)
    found = []
    for err in sorted(validator.iter_errors(plain), key=lambda e: list(map(str, e.absolute_path))):
        path = "/".join(str(p) for p in err.absolute_path) or "(entity)"
        found.append(f"{path}: {err.message}")
    return found
