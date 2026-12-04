"""What every converter of one feed shares: the feed, its key, translations and problems."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

from ..feed import Feed, Row
from ..ids import check_feed_key, entity_id
from ..lang import normalize as normalize_lang
from ..problems import Problem, Problems
from ..translations import Translations

# Checked with fullmatch. At most 20 digits: enough for any GTFS number (leading zeros included),
# and int() refuses very long texts.
INTEGER = re.compile(r"-?[0-9]{1,20}")
DECIMAL = re.compile(r"-?[0-9]{1,20}(\.[0-9]{1,20})?")
DATE = re.compile(r"[0-9]{8}")
TIME = re.compile(r"([0-9]{1,2}):([0-5][0-9]):([0-5][0-9])")

# Text formats the schemas check (format or pattern), checked at conversion so the problem has the
# feed's file, line and column: name → (pattern for fullmatch, what it is in English, in Japanese).
FORMATS = {
    # RFC 3986: a scheme, then unreserved and reserved characters and %-escapes only (no spaces, no
    # non-ASCII letters, no | or the like), as the uri format check of validate requires.
    "uri": (re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:(?:[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=]|%[0-9A-Fa-f]{2})+"),
            "a URL", "URL"),
    "email": (re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+"), "an email address", "メールアドレス"),
    "colour": (re.compile(r"[0-9A-Fa-f]{6}"), "a colour of six hexadecimal digits", "16 進 6 桁の色"),
    "timezone": (re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)*"), "a time zone such as Asia/Tokyo",
                 "Asia/Tokyo のようなタイムゾーン"),
    "telephone": (re.compile(r"0[0-9]{1,4}-[0-9]{1,4}-[0-9]{3,4}"),
                  "a telephone number such as 03-1234-5678 (GTFS-JP)", "03-1234-5678 のような電話番号（GTFS-JP）"),
}


# Fields whose LanguageProperty must have "ja" in the catalog's schemas (label.required = ["ja"]).
JA_REQUIRED = {
    ("agency", "agency_name"), ("attributions", "organization_name"), ("feed_info", "feed_publisher_name"),
    ("routes", "route_short_name"), ("routes", "route_long_name"), ("stops", "stop_name"),
    ("stop_times", "stop_headsign"), ("trips", "trip_headsign"), ("trips", "trip_short_name"),
    ("trips", "jp_trip_desc"),
}


@dataclass
class Context:
    feed: Feed
    feed_key: str
    problems: Problems = field(default_factory=Problems)
    translations: Translations | None = None
    language: str = "ja"
    strict: bool = False
    converted_tables: set[str] = field(default_factory=set)
    _ids: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    _once: set[str] = field(default_factory=set)
    selected: set[str] = field(default_factory=set)  # the types converted in this run
    _location_types: dict[str, int | None] | None = None
    _location_texts: dict[str, str] = field(default_factory=dict)  # stop_id → a location_type that is not a number

    @classmethod
    def open(cls, feed: Feed, feed_key: str, problems: Problems | None = None, strict: bool = False) -> Context:
        ctx = cls(feed, check_feed_key(feed_key), problems if problems is not None else Problems())
        ctx.strict = strict
        ctx.translations = Translations.load(feed, ctx.problems)
        ctx.language = ctx._feed_language()
        return ctx

    def _feed_language(self) -> str:
        """The language of the feed's texts: feed_lang, else the first agency_lang, else ja.

        A tag the schemas would refuse is skipped like a missing one.
        """
        for row in self.feed.rows("feed_info.txt"):
            lang = normalize_lang(row.get("feed_lang", ""))
            if lang and lang != "mul":
                return lang
            break
        for row in self.feed.rows("agency.txt"):
            lang = normalize_lang(row.get("agency_lang", ""))
            if lang:
                return lang
            break
        return "ja"

    def id(self, entity_type: str, *gtfs_ids: str) -> str:
        return entity_id(entity_type, self.feed_key, *gtfs_ids)

    def language_map(self, table: str, field_name: str, row: Row, record_id: str | None = None,
                     record_sub_id: str | tuple[str, ...] | None = None) -> dict[str, str]:
        assert self.translations is not None
        result = self.translations.language_map(table, field_name, row.get(field_name), self.language,
                                                record_id, record_sub_id, self.problems, row)
        if result and "ja" not in result and (table, field_name) in JA_REQUIRED:
            self.problem(row, field_name, "required-missing",
                         f"{field_name} has no Japanese (ja) text: it is in {self.language} and translations.txt "
                         "has no ja translation, but the schema requires ja",
                         f"{field_name} に日本語（ja）がありません。{self.language} で書かれ、translations.txt にも ja "
                         "の翻訳がありませんが、スキーマでは ja が必須です")
        return result

    def problem(self, row: Row, column: str | None, code: str, en: str, ja: str, level: str = "error") -> None:
        self.problems.add(Problem(code, en, ja, file=row.file, line=row.line, column=column, level=level))

    def require(self, row: Row, *columns: str) -> None:
        """Report each of ``columns`` that is empty or missing (required by GTFS-JP and the schema)."""
        for column in columns:
            if row.get(column) is None:
                self.problem(row, column, "required-missing", f"{column} is required but empty or missing",
                             f"{column} は必須ですが、空か、ありません")

    def unique(self, seen: dict, key, row: Row, column: str, hashed: bool = False) -> bool:
        """False, with a problem, when ``key`` was already on an earlier row (whose line is in ``seen``).

        ``key`` is a value, or a tuple of values for a key of several columns (``column`` then names them,
        separated by ", "). ``hashed``: ``key`` is the hash of those columns.
        """
        if key in seen:
            shown = " / ".join(map(repr, key)) if isinstance(key, tuple) else repr(key)
            label, label_ja = (f"the hash of {column}", f"{column} のハッシュ") if hashed else (column, column)
            self.problem(row, column, "duplicate-id",
                         f"{label} {shown} is already on line {seen[key]}; the row is skipped",
                         f"{label_ja} {shown} は {seen[key]} 行目にもあるため、この行は使いません")
            return False
        seen[key] = row.line
        return True

    def default(self, row: Row, column: str, value, why_en: str, why_ja: str):
        """``value`` for an empty ``column`` that GTFS-JP requires but the international reference defaults.

        Lenient (the default): the value is filled in, with a warning. With
        ``strict``: nothing is filled and the empty column is an error, as GTFS-JP
        requires it (maintainer decision on #1, 2026-12-03).
        """
        if self.strict:
            self.problem(row, column, "required-missing",
                         f"{column} is required by GTFS-JP but empty or missing ({why_en})",
                         f"{column} は GTFS-JP では必須ですが、空か、ありません（{why_ja}）")
            return None
        self.problem(row, column, "default-filled",
                     f"{column} is empty; {value!r} is used, as the international GTFS reference says "
                     f"({why_en}); GTFS-JP requires the value",
                     f"{column} が空のため、国際仕様のとおり {value!r} を使います（{why_ja}）。"
                     "GTFS-JP では必須です", level="warning")
        return value

    def once(self, key: str) -> bool:
        """True the first time ``key`` is asked for: for problems about a whole file, said once."""
        if key in self._once:
            return False
        self._once.add(key)
        return True

    def missing_file(self, name: str) -> None:
        self.problems.add(Problem("file-missing", f"{name} is required but not in the feed",
                                  f"{name} は必須ですが、フィードにありません", file=name))

    def integer(self, row: Row, column: str, allowed: tuple[int, ...] | None = None,
                minimum: int | None = None) -> int | None:
        """An integer cell; a text that is not one, or not one of ``allowed``, is a problem."""
        text = row.get(column)
        if text is None:
            return None
        if not INTEGER.fullmatch(text):
            self.problem(row, column, "not-integer", f"{text!r} is not a whole number",
                         f"{text!r} は整数ではありません")
            return None
        value = int(text)
        if allowed is not None and value not in allowed:
            listed = ", ".join(str(a) for a in allowed)
            self.problem(row, column, "not-allowed", f"{value} is not one of {listed}",
                         f"{value} は {listed} のどれでもありません")
            return None
        if minimum is not None and value < minimum:
            self.problem(row, column, "not-allowed", f"{value} is less than {minimum}",
                         f"{value} は {minimum} より小さい値です")
            return None
        return value

    def number(self, row: Row, column: str, low: float, high: float) -> float | None:
        """A decimal number cell between ``low`` and ``high``; anything else is a problem."""
        text = row.get(column)
        if text is None:
            return None
        if not DECIMAL.fullmatch(text):
            self.problem(row, column, "not-number", f"{text!r} is not a decimal number",
                         f"{text!r} は数値ではありません")
            return None
        value = float(text)
        if not low <= value <= high:
            self.problem(row, column, "out-of-range", f"{text} is not between {low:g} and {high:g}",
                         f"{text} は {low:g} から {high:g} の範囲にありません")
            return None
        return value

    def date(self, row: Row, column: str) -> str | None:
        """A GTFS date (YYYYMMDD) as YYYY-MM-DD; a text that is not a real day is a problem
        (datamodels-toolkit#175)."""
        text = row.get(column)
        if text is None:
            return None
        try:
            if not DATE.fullmatch(text):
                raise ValueError
            return datetime.date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
        except ValueError:
            self.problem(row, column, "not-date", f"{text!r} is not a date in the form YYYYMMDD",
                         f"{text!r} は YYYYMMDD の形の日付ではありません")
            return None

    def time(self, row: Row, column: str) -> str | None:
        """A GTFS time (H:MM:SS or HH:MM:SS, past 24:00:00 for trips after midnight) as HH:MM:SS.

        The text stays a time of the service day, not a clock time (mapping/gtfs-jp-v4.yaml).
        """
        text = row.get(column)
        if text is None:
            return None
        match = TIME.fullmatch(text)
        if not match:
            self.problem(row, column, "not-time",
                         f"{text!r} is not a time in the form HH:MM:SS (hours 0 to 99, as the schemas allow)",
                         f"{text!r} は HH:MM:SS の形の時刻ではありません（時は 0〜99、スキーマのとおり）")
            return None
        hours, minutes, seconds = match.groups()
        return f"{int(hours):02d}:{minutes}:{seconds}"

    @staticmethod
    def seconds(time: str) -> int:
        """Seconds since the start of the service day of an HH:MM:SS from ``time()``."""
        hours, minutes, seconds = (int(part) for part in time.split(":"))
        return hours * 3600 + minutes * 60 + seconds

    def text(self, row: Row, column: str, kind: str) -> str | None:
        """A text cell in one of the ``FORMATS``; a text not in that form is a problem and left out."""
        text = row.get(column)
        if text is None:
            return None
        pattern, what_en, what_ja = FORMATS[kind]
        if not pattern.fullmatch(text):
            self.problem(row, column, "bad-format", f"{text!r} is not {what_en}",
                         f"{text!r} は{what_ja}ではありません")
            return None
        return text

    def language_tag(self, row: Row, column: str) -> str | None:
        """A language tag (BCP 47) in its usual case; anything else is a problem and left out."""
        text = row.get(column)
        if text is None:
            return None
        tag = normalize_lang(text)
        if tag is None:
            self.problem(row, column, "bad-format", f"{text!r} is not a language tag such as ja or en",
                         f"{text!r} は ja や en のような言語タグではありません")
        return tag

    def copy(self, entity: dict, row: Row, columns: dict[str, tuple[str, str | None]]) -> None:
        """Copy text cells into ``entity``: attribute → (column, format), where the format is a key of
        ``FORMATS``, ``"language"`` for a language tag, or ``None`` for any text."""
        for attr, (column, kind) in columns.items():
            if kind is None:
                value = row.get(column)
            elif kind == "language":
                value = self.language_tag(row, column)
            else:
                value = self.text(row, column, kind)
            if value is not None:
                entity[attr] = value

    def table_ids(self, file: str, column: str) -> set[str]:
        """Every value of ``column`` in ``file`` (read once), to check references against."""
        key = (file, column)
        if key not in self._ids:
            self._ids[key] = {row[column] for row in self.feed.rows(file) if column in row}
        return self._ids[key]

    def location_types(self) -> dict[str, int | None]:
        """stop_id → location_type of stops.txt (read once): empty is 0; a value that is not a whole number
        is None (the Stop converter reports it). The first row of a repeated stop_id counts, as for Stop.
        """
        if self._location_types is None:
            types: dict[str, int | None] = {}
            for row in self.feed.rows("stops.txt"):
                stop_id = row.get("stop_id")
                if stop_id is None or stop_id in types:
                    continue
                text = row.get("location_type")
                types[stop_id] = 0 if text is None else int(text) if INTEGER.fullmatch(text) else None
                if types[stop_id] is None:
                    self._location_texts[stop_id] = text
            self._location_types = types
        return self._location_types

    def location_type(self, row: Row, column: str) -> int | None:
        """The location_type of the stop that ``column`` names; None when unknown or not a whole number.

        A value that is not a whole number is reported by the Stop converter; when Stop is not converted
        in this run, it is reported here instead, once per stop.
        """
        stop_id = row.get(column)
        if stop_id is None:
            return None
        value = self.location_types().get(stop_id)
        text = self._location_texts.get(stop_id)
        if text is not None and "Stop" not in self.selected and self.once(f"location-type:{stop_id}"):
            self.problem(row, column, "not-integer",
                         f"stop {stop_id!r} has location_type {text!r}, which is not a whole number (said once "
                         "for the stop)",
                         f"停留所 {stop_id!r} の location_type {text!r} は整数ではありません"
                         "（停留所ごとに 1 回だけ報告）")
        return value

    def ref(self, row: Row, column: str, entity_type: str, file: str, id_column: str) -> str | None:
        """The id of the entity that ``column`` refers to (datamodels-toolkit#176).

        A value with no row in ``file`` is reported; the Relationship is still
        written, so the reference can be seen and fixed.
        """
        value = row.get(column)
        if value is None:
            return None
        if not self.feed.has(file):
            # One problem for the file, not one per row (a large feed would repeat it thousands of times).
            if self.once(f"ref-file:{file}:{row.file}:{column}"):
                self.problem(row, column, "ref-missing",
                             f"{column} refers to {file}, which is not in the feed (said once for {row.file})",
                             f"{column} は {file} を参照しますが、フィードにありません（{row.file} で 1 回だけ報告）")
        elif value not in self.table_ids(file, id_column):
            self.problem(row, column, "ref-missing",
                         f"{column} {value!r} is not a {id_column} in {file}",
                         f"{column} {value!r} は {file} の {id_column} にありません")
        return self.id(entity_type, value)

    def finish(self) -> None:
        """Report what can only be known after every table is converted."""
        if self.translations is not None:
            self.translations.report_unused(self.converted_tables, self.problems)
