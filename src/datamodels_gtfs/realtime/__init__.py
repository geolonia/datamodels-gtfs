"""GTFS Realtime feed → datamodels.jp transit entities (TripUpdate, VehiclePosition, ServiceAlert; #375)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from ..feed import Feed
from ..ngsi import normalize
from ..problems import Problem, Problems
from . import servicealert, tripupdate, vehicleposition
from .context import Context
from .proto import ProtobufMissing, parse

# Converters in the order their entities are written.
CONVERTERS = {m.TYPE: m for m in (tripupdate, vehicleposition, servicealert)}
TYPES = tuple(CONVERTERS)


class FeedUnreadable(ValueError):
    """The bytes are not a GTFS Realtime FeedMessage."""


def convert(data: bytes, feed_key: str, static: Feed | None = None, types: Iterable[str] | None = None,
            normalized: bool = False, problems: Problems | None = None, source: str | None = None,
            rules: bool = False) -> Iterator[dict]:
    """Yield the entities of one GTFS Realtime feed; problems are appended to ``problems``.

    ``static`` is the GTFS-JP feed the realtime feed belongs to: references are checked against it, and
    it says which trips are in frequencies.txt (D13). Without it, nothing is checked against the timetable.
    ``rules`` adds the GTFS-JP rules of ``datamodels-gtfs check`` that need the feed time or the timetable.
    """
    try:
        from google.protobuf.message import DecodeError
    except ImportError as e:  # pragma: no cover - protobuf is a dependency
        raise ProtobufMissing("GTFS Realtime needs protobuf: pip install protobuf") from e

    selected = list(types or ()) or list(TYPES)  # no types (None or empty): all
    unknown = [t for t in selected if t not in CONVERTERS]
    if unknown:
        raise ValueError(f"unknown type(s): {', '.join(unknown)}; known: {', '.join(TYPES)}")
    try:
        message = parse(data)
    except (DecodeError, UnicodeDecodeError) as e:  # bad UTF-8 is a UnicodeDecodeError in pure-Python protobuf
        raise FeedUnreadable(f"not a GTFS Realtime feed: {e}") from e
    if not message.HasField("header") or not message.header.HasField("gtfs_realtime_version"):
        # Parsing does not check proto2 required fields: an empty file reads as a message without a header.
        raise FeedUnreadable("not a GTFS Realtime feed: it has no header with gtfs_realtime_version")
    ctx = Context.open(feed_key, static, source, problems, rules)
    _check_header(ctx, message)
    for name in TYPES:
        if name not in selected:
            continue
        module = CONVERTERS[name]
        for entity in module.convert(ctx, message):
            yield _normalized(entity, module) if normalized else entity


def _normalized(entity: dict, module) -> dict:
    """The normalized form; ``timestamp`` is also the observedAt of the measured values (D4)."""
    out = normalize(entity, module.KINDS, getattr(module, "DATES", None))
    observed = entity.get("timestamp")
    if observed is not None:
        for name in getattr(module, "OBSERVED", ()):
            if name in out:
                out[name]["observedAt"] = observed
    return out


def _check_header(ctx: Context, message) -> None:
    """GTFS-JP requires version 2.0 and a full dataset [JP]; the entities are converted either way."""
    header = message.header
    if header.gtfs_realtime_version != "2.0":
        ctx.problems.add(Problem("not-allowed", f"gtfs_realtime_version is {header.gtfs_realtime_version!r}; "
                                 "GTFS-JP requires \"2.0\"", f"gtfs_realtime_version が "
                                 f"{header.gtfs_realtime_version!r} です。GTFS-JP では \"2.0\" です",
                                 file=ctx.source, column="header.gtfs_realtime_version", level="warning"))
    if not header.HasField("incrementality"):
        ctx.problems.add(Problem("required-missing", "incrementality is not given; GTFS-JP requires it, as "
                                 "FULL_DATASET (the entities are read as a full dataset)", "incrementality が"
                                 "ありません。GTFS-JP では必須で FULL_DATASET です（全件のデータセットとして読みます）",
                                 file=ctx.source, column="header.incrementality", level="warning"))
    elif header.incrementality != 0:
        ctx.problems.add(Problem("not-allowed", "incrementality is not FULL_DATASET; GTFS-JP requires a full "
                                 "dataset, and the entities are read as one", "incrementality が FULL_DATASET で"
                                 "はありません。GTFS-JP では全件のデータセットで、そのように読みます",
                                 file=ctx.source, column="header.incrementality", level="warning"))
