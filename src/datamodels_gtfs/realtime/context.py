"""What the realtime converters of one feed share: the feed key, the static feed and problems."""

from __future__ import annotations

import datetime
import re
import struct
from dataclasses import dataclass, field

from ..feed import Feed
from ..ids import check_feed_key, entity_id
from ..problems import Problem, Problems

# GTFS-JP and the catalog write times in Japan Standard Time (#375 D4).
JST = datetime.timezone(datetime.timedelta(hours=9))
DATE = re.compile(r"[0-9]{8}")
TIME = re.compile(r"[0-9]{1,2}:[0-5][0-9]:[0-5][0-9]")


def iso_time(posix: int) -> str | None:
    """POSIX seconds as an ISO 8601 date-time with +09:00; None for a value no date-time can hold."""
    try:
        return datetime.datetime.fromtimestamp(posix, JST).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def float32(value: float) -> float:
    """The shortest decimal that is the same float32: 35.658806, not 35.65880584716797.

    Positions, bearings and speeds are float32 in the proto; read as double they gain noise digits.
    """
    packed = struct.pack("<f", value)
    for digits in range(6, 10):
        text = f"{value:.{digits}g}"
        if struct.pack("<f", float(text)) == packed:
            return float(text)
    return value  # pragma: no cover - 9 significant digits always round-trip


@dataclass
class Context:
    feed_key: str
    static: Feed | None = None
    source: str | None = None  # the feed's file name, for problems
    problems: Problems = field(default_factory=Problems)
    rules: bool = False  # also the GTFS-JP rules of ``check`` that a schema cannot check
    _ids: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    _missing: set[str] = field(default_factory=set)  # static files reported missing
    _timetable: object = None

    @classmethod
    def open(cls, feed_key: str, static: Feed | None = None, source: str | None = None,
             problems: Problems | None = None, rules: bool = False) -> Context:
        return cls(check_feed_key(feed_key), static, source, problems if problems is not None else Problems(),
                   rules)

    @property
    def timetable(self):
        """The static feed's timetable (service days, scheduled times), read when first needed."""
        if self._timetable is None:
            from .timetable import Timetable

            self._timetable = Timetable(self.static)
        return self._timetable

    def id(self, entity_type: str, *gtfs_ids: str) -> str:
        return entity_id(entity_type, self.feed_key, *gtfs_ids)

    def problem(self, where: str, code: str, en: str, ja: str, level: str = "error") -> None:
        """A problem at ``where``: the feed entity and the field, such as ``entity N515: vehicle.position``."""
        self.problems.add(Problem(code, en, ja, file=self.source, column=where, level=level))

    def static_ids(self, file: str, column: str, optional: bool = False) -> set[str] | None:
        """Every value of ``column`` in ``file`` of the static feed, or None without a static feed or file."""
        if self.static is None:
            return None
        if not self.static.has(file):
            if not optional and file not in self._missing:
                self._missing.add(file)
                self.problems.add(Problem("missing-file", f"the static feed has no {file}; references to it are not "
                                          "checked", f"静的フィードに {file} がありません。これへの参照は確かめません",
                                          file=self.source, level="warning"))
            return None
        key = (file, column)
        if key not in self._ids:
            self._ids[key] = {row[column] for row in self.static.rows(file) if column in row}
        return self._ids[key]

    def ref(self, where: str, value: str, entity_type: str, file: str, column: str) -> str:
        """The id of the static entity ``value`` names; one the static feed lacks is reported (when given)."""
        ids = self.static_ids(file, column)
        if ids is not None and value not in ids:
            self.problem(where, "ref-missing", f"{value!r} is not a {column} in {file} of the static feed",
                         f"{value!r} は静的フィードの {file} の {column} にありません")
        return self.id(entity_type, value)

    def date(self, where: str, text: str) -> str | None:
        """A GTFS date YYYYMMDD as YYYY-MM-DD; anything else is reported and left out."""
        if DATE.fullmatch(text):
            try:
                return datetime.date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
            except ValueError:
                pass
        self.problem(where, "not-date", f"{text!r} is not a date YYYYMMDD",
                     f"{text!r} は YYYYMMDD の日付ではありません")
        return None

    def time(self, where: str, text: str) -> str | None:
        """A GTFS time H:MM:SS as HH:MM:SS (24:00:00 and later allowed); anything else is reported."""
        if TIME.fullmatch(text):
            return text.zfill(8)
        self.problem(where, "not-time", f"{text!r} is not a time HH:MM:SS",
                     f"{text!r} は HH:MM:SS の時刻ではありません")
        return None
