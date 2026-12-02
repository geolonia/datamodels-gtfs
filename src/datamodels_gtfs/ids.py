"""Entity ids: ``urn:ngsi-ld:<Type>:<feedKey>:<gtfs id>`` (geolonia/datamodels#358)."""

from __future__ import annotations

import re
from urllib.parse import quote

# FeedInfo.feedKey in the catalog's schema.
FEED_KEY = re.compile(r"^[A-Za-z0-9._~-]+$")


def check_feed_key(feed_key: str) -> str:
    if not FEED_KEY.fullmatch(feed_key or ""):
        raise ValueError(
            f"feed key {feed_key!r} must be ASCII letters, digits and . _ ~ - "
            "(such as 8000020130001-toeibus: corporate number, a hyphen and a feed name)"
        )
    return feed_key


def encode(value: str) -> str:
    """URL-encode one part of an id as JavaScript's encodeURIComponent does (as datamodels-toolkit)."""
    return quote(value, safe="-_.!~*'()")


def entity_id(entity_type: str, feed_key: str, *gtfs_ids: str) -> str:
    """The id of an entity of a feed; several GTFS ids are joined with ``:``."""
    return ":".join(["urn:ngsi-ld", entity_type, feed_key, *(encode(i) for i in gtfs_ids)])


def feed_id(feed_key: str) -> str:
    """The id of the feed's FeedInfo: ``urn:ngsi-ld:FeedInfo:<feedKey>``."""
    return f"urn:ngsi-ld:FeedInfo:{feed_key}"
