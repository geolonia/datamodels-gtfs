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

BASE_URL = "https://datamodels.jp/schema/"
SCHEMA_PATH = "transit/{type}/v1.json"
SCHEMA_URL = BASE_URL + SCHEMA_PATH
ENV_DIR = "DATAMODELS_GTFS_SCHEMAS"
TYPE_NAME = re.compile(r"^[A-Z][A-Za-z]*$")
REF_PATH = re.compile(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_.-]+)*\.json")  # checked with fullmatch
MAX_BYTES = 5_000_000  # far more than any schema of the catalog
NGSI_TYPES = ("Property", "Relationship", "LanguageProperty", "GeoProperty", "JsonProperty", "VocabProperty")


class ToolError(Exception):
    """The tool cannot validate at all (missing dependency, schema not reachable)."""


class _SameSiteRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to another address under BASE_URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(BASE_URL):
            raise urllib.error.HTTPError(newurl, code, f"redirect outside {BASE_URL} refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SameSiteRedirects)


class SchemaStore:
    """The catalog's schemas, from a folder with the layout of https://datamodels.jp/schema/ or from the site.

    Each document is read once. A schema's ``$ref`` to another document of the
    catalog (for example ``common/Geometry/v1.0.0.json``) is read the same
    way; a reference outside https://datamodels.jp/schema/ is refused.
    """

    def __init__(self, directory: str | Path | None = None):
        directory = directory or os.environ.get(ENV_DIR)
        self.directory = Path(directory) if directory else None
        self._validators: dict[str, object] = {}
        self._documents: dict[str, dict | None] = {}

    def document(self, path: str) -> dict | None:
        """The JSON document at ``path`` under the schema root, or ``None`` when there is none."""
        if path not in self._documents:
            self._documents[path] = self._read(path)
        return self._documents[path]

    def _read(self, path: str) -> dict | None:
        if self.directory is not None:
            file = self.directory / path
            if not file.is_file():
                return None
            try:
                return json.loads(file.read_text("utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as e:
                raise ToolError(f"cannot read {file}: {e}") from e
        url = BASE_URL + path
        req = urllib.request.Request(url, headers={"User-Agent": "datamodels-gtfs"})
        try:
            with _OPENER.open(req, timeout=30) as resp:  # noqa: S310 (https URL under BASE_URL)
                body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ToolError(f"cannot read {url}: larger than {MAX_BYTES} bytes")
            return json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ToolError(f"cannot read {url}: not JSON ({e})") from e
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise ToolError(f"cannot read {url}: {e}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise ToolError(f"cannot read {url}: {e}") from e

    def schema(self, entity_type: str) -> dict | None:
        """The schema of ``entity_type``, or ``None`` when the catalog has no such type."""
        return self.document(SCHEMA_PATH.format(type=entity_type))

    def _retrieve(self, uri: str):
        """Resolve a ``$ref`` to another catalog document (used by jsonschema's referencing)."""
        from referencing import Resource
        from referencing.exceptions import NoSuchResource

        path = uri[len(BASE_URL):] if uri.startswith(BASE_URL) else None
        if path is None or not REF_PATH.fullmatch(path) or ".." in path.split("/"):
            raise NoSuchResource(ref=uri)
        document = self.document(path)
        if document is None:
            raise NoSuchResource(ref=uri)
        return Resource.from_contents(document)

    def validator(self, entity_type: str):
        if entity_type not in self._validators:
            try:
                from jsonschema import Draft202012Validator
                from referencing import Registry
            except ImportError as e:
                raise ToolError("validation needs jsonschema: pip install 'datamodels-gtfs[validate]'") from e
            schema = self.schema(entity_type)
            self._validators[entity_type] = (
                None if schema is None
                else Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER,
                                          registry=Registry(retrieve=self._retrieve))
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
                    member = None
                if member == "value" and isinstance(value, dict) and value.get("@type") in ("Date", "DateTime") \
                        and "@value" in value:
                    value = value["@value"]  # a typed date or date-time; a JSON value is left as it is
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
    from referencing.exceptions import Unresolvable

    try:
        found_errors = sorted(validator.iter_errors(plain), key=lambda e: list(map(str, e.absolute_path)))
    except Unresolvable as e:
        cause = e.__cause__ or getattr(e, "__context__", None)
        detail = f" ({cause})" if cause else ""
        raise ToolError(f"cannot read a schema that the {entity_type} schema refers to: {e}{detail}") from e
    found = []
    for err in found_errors:
        path = "/".join(str(p) for p in err.absolute_path) or "(entity)"
        found.append(f"{path}: {err.message}")
    return found
