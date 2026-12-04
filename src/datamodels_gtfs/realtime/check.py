"""``datamodels-gtfs check``: the GTFS-JP Part 2 rules a JSON Schema cannot check, over saved snapshots.

Each snapshot is converted as by ``datamodels-gtfs realtime`` (so its problems are reported too, such as
ids missing from the static feed), with the rules that need the feed time or the timetable turned on:

- ``uncertain-passed``: uncertainty above 0 at a stop event whose time is before the feed time;
- ``inconsistent-delay``: time is not the scheduled time + delay where an event gives both;
- ``stale`` and ``header.timestamp``: the header's timestamp is renewed at least every 10 minutes, even
  when nothing changes (p.124-125), measured against when the snapshot was fetched. The rule that the
  content is refreshed every 30 seconds cannot be seen in one snapshot: an unchanged feed keeps its
  timestamp.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable
from dataclasses import dataclass

from ..feed import Feed
from ..problems import Problem, Problems
from . import FeedUnreadable, convert
from .context import JST, iso_time
from .proto import parse

# GTFS-JP: FeedHeader.timestamp is renewed within 10 minutes even when nothing changes (p.124-125).
FRESH_SECONDS = 600
# A feed made this long after it was fetched means a clock is wrong.
CLOCK_SECONDS = 30


@dataclass(frozen=True)
class Snapshot:
    """One fetch of a feed: its bytes, when it was fetched (POSIX seconds) and its file name."""

    data: bytes
    fetched_at: int
    source: str


def parse_time(text: str) -> int:
    """POSIX seconds of ``text``: an ISO 8601 date-time (JST when it has no offset) or POSIX seconds."""
    text = text.strip()
    try:
        if text.isdigit():
            posix = int(text)
        else:
            when = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))  # 3.10 does not read Z
            if when.tzinfo is None:
                when = when.replace(tzinfo=JST)
            posix = int(when.timestamp())
    except (ValueError, OverflowError, OSError):
        posix = None
    if posix is None or iso_time(posix) is None:
        raise ValueError(f"--fetched-at: {text!r} is not an ISO 8601 date-time or POSIX seconds")
    return posix


def check(snapshots: Iterable[Snapshot], feed_key: str, static: Feed | None = None,
          problems: Problems | None = None) -> int:
    """Check each snapshot; problems are appended to ``problems``. Returns the number of entities read.

    Raises FeedUnreadable for bytes that are not a feed, as ``convert`` does.
    """
    problems = problems if problems is not None else Problems()
    count = 0
    for snapshot in snapshots:
        try:
            count += sum(1 for _ in convert(snapshot.data, feed_key, static, problems=problems,
                                            source=snapshot.source, rules=True))
        except FeedUnreadable as e:
            raise FeedUnreadable(f"{snapshot.source}: {e}") from e
        _freshness(snapshot, problems)
    return count


def _freshness(snapshot: Snapshot, problems: Problems) -> None:
    header = parse(snapshot.data).header
    if not header.HasField("timestamp"):
        problems.add(Problem("required-missing", "header.timestamp is required: when the feed was made",
                             "header.timestamp は必須です。フィードを作った時刻です",
                             file=snapshot.source, column="header.timestamp"))
        return
    made = iso_time(header.timestamp) or str(header.timestamp)
    fetched = iso_time(snapshot.fetched_at) or str(snapshot.fetched_at)
    age = snapshot.fetched_at - header.timestamp
    if age > FRESH_SECONDS:
        problems.add(Problem("stale", f"the feed was made at {made}, {age} s before it was fetched at {fetched}; "
                             "GTFS-JP renews header.timestamp at least every 10 minutes, even without changes",
                             f"フィードは {made} に作られ、取得した {fetched} の {age} 秒前です。GTFS-JP では、"
                             "変化が無くても header.timestamp を 10 分以内に更新します",
                             file=snapshot.source, column="header.timestamp"))
    elif age < -CLOCK_SECONDS:
        problems.add(Problem("out-of-range", f"the feed was made at {made}, {-age} s after it was fetched at "
                             f"{fetched}; a clock is wrong", f"フィードは {made} に作られ、取得した {fetched} "
                             f"の {-age} 秒後です。どちらかの時計がずれています",
                             file=snapshot.source, column="header.timestamp", level="warning"))
