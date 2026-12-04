"""Key-values and normalized NGSI-LD entities (as the catalog's examples)."""

from __future__ import annotations

CONTEXT = [
    "https://datamodels.jp/context/transit/v1.jsonld",
    "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.8.jsonld",
]

# Members that a key-values attribute keeps around its value (catalog guide, "normalized").
WRAPPED = {"LanguageProperty": "languageMap", "JsonProperty": "json", "VocabProperty": "vocab"}


def language_property(language_map: dict[str, str]) -> dict:
    """A LanguageProperty in key-values form: ``{"languageMap": {...}}``."""
    return {"languageMap": language_map}


def ordered(entity: dict, kinds: dict[str, str]) -> dict:
    """The attributes in the schema's order, so the output reads like the catalog's examples."""
    return {k: entity[k] for k in ("id", "type", *kinds) if k in entity}


def typed(value: str, value_type: str) -> dict:
    """A JSON-LD typed value, ``{"@type": "Date", "@value": "2026-04-01"}``."""
    return {"@type": value_type, "@value": value}


def normalize(entity: dict, kinds: dict[str, str], dates: dict[str, str] | None = None) -> dict:
    """The normalized form of a key-values entity; ``kinds`` gives each attribute's NGSI-LD type.

    ``dates`` names the Properties whose schema format is ``date`` or ``date-time``: their values are
    written typed, ``{"@type": "Date" or "DateTime", "@value": …}``, as the catalog's guide says.
    """
    dates = dates or {}
    out: dict = {"@context": CONTEXT, "id": entity["id"], "type": entity["type"]}
    for name, value in entity.items():
        if name in ("id", "type", "@context"):
            continue
        kind = kinds[name]
        if kind in WRAPPED:
            member = WRAPPED[kind]
            out[name] = {"type": kind, member: value[member]}
        elif kind == "Relationship":
            out[name] = {"type": "Relationship", "object": value}
        elif name in dates:
            out[name] = {"type": kind, "value": typed(value, dates[name])}
        else:
            out[name] = {"type": kind, "value": value}
    return out


def unwrap(entity: dict) -> dict:
    """Key-values with the wrapping members removed, which is what the JSON Schemas describe."""
    out = {}
    for name, value in entity.items():
        if isinstance(value, dict) and len(value) == 1:
            (member, inner), = value.items()
            if member in WRAPPED.values():
                out[name] = inner
                continue
        out[name] = value
    return out
