"""GTFS-JP static feed → datamodels.jp transit entities."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from ..feed import Feed
from ..ngsi import normalize
from ..problems import Problems
from . import agency
from .context import Context

# Converters in the order their entities are written. More types follow (#1).
CONVERTERS = {agency.TYPE: agency}

TYPES = tuple(CONVERTERS)


def convert(feed: Feed, feed_key: str, types: Iterable[str] | None = None, normalized: bool = False,
            problems: Problems | None = None) -> Iterator[dict]:
    """Yield the entities of ``feed``, key-values or normalized; problems are appended to ``problems``."""
    selected = list(types) if types else list(TYPES)
    unknown = [t for t in selected if t not in CONVERTERS]
    if unknown:
        raise ValueError(f"unknown type(s): {', '.join(unknown)}; known: {', '.join(TYPES)}")
    ctx = Context.open(feed, feed_key, problems)
    for name in TYPES:
        if name not in selected:
            continue
        module = CONVERTERS[name]
        for entity in module.convert(ctx):
            yield normalize(entity, module.KINDS) if normalized else entity
    ctx.finish()
