"""translations.txt folded into language maps (LanguageProperty values).

GTFS-JP v4.0 (spec PDF pp. 75–77) and the GTFS Schedule Reference: a
translation names a table and a field, and finds its record either by
``record_id`` (plus ``record_sub_id`` for stop_times, the stop_sequence) or by
``field_value`` (every record whose field has that text). When both kinds
match the same record, the ``record_id`` one wins. feed_info has one row and
uses neither.
"""

from __future__ import annotations

from dataclasses import dataclass

from .feed import Feed
from .lang import normalize as normalize_lang
from .problems import Problem, Problems

FILE = "translations.txt"


@dataclass
class _Entry:
    text: str
    line: int
    used: bool = False


class Translations:
    def __init__(self) -> None:
        # (table, field, record_id, record_sub_id) -> {language: entry}
        self._by_record: dict[tuple, dict[str, _Entry]] = {}
        # (table, field, field_value) -> {language: entry}
        self._by_value: dict[tuple, dict[str, _Entry]] = {}
        # (table, field) pairs a converter looked up, to tell "no such record" from "field not converted"
        self._fields: set[tuple[str, str]] = set()

    @classmethod
    def load(cls, feed: Feed, problems: Problems) -> Translations:
        t = cls()
        for row in feed.rows(FILE, problems):
            t._add(row, problems)
        return t

    def _add(self, row, problems: Problems) -> None:
        def problem(code, en, ja, column=None, level="error"):
            problems.add(Problem(code, en, ja, file=FILE, line=row.line, column=column, level=level))

        missing = [c for c in ("table_name", "field_name", "language", "translation") if not row.get(c)]
        if missing:
            problem("translation-missing-value", f"no {', '.join(missing)}; the row is skipped",
                    f"{', '.join(missing)} が無いため、この行は使いません", column=missing[0])
            return
        table, field, text = row["table_name"], row["field_name"], row["translation"]
        record_id, sub_id, value = row.get("record_id"), row.get("record_sub_id"), row.get("field_value")
        lang = normalize_lang(row["language"])
        if lang is None:
            problem("translation-bad-language",
                    f"{row['language']!r} is not a language tag (such as ja-Hrkt or en); the row is skipped",
                    f"{row['language']!r} は言語タグ（ja-Hrkt、en など）ではないため、この行は使いません",
                    column="language")
            return
        if sub_id and table not in ("stop_times", "feed_info"):
            problem("translation-sub-id-not-allowed",
                    f"record_sub_id is only for stop_times; it is ignored for {table}",
                    f"record_sub_id は stop_times だけのものです。{table} では無視します",
                    column="record_sub_id", level="warning")

        if table == "feed_info":
            if record_id or sub_id or value:
                problem("translation-feed-info-key",
                        "a feed_info translation must not have record_id, record_sub_id or field_value",
                        "feed_info の翻訳には record_id、record_sub_id、field_value を書きません",
                        level="warning")
            key, index = (table, field, None, None), self._by_record
        elif record_id and value:
            problem("translation-both-keys", "record_id and field_value are both set; the row is skipped",
                    "record_id と field_value の両方があるため、この行は使いません", column="field_value")
            return
        elif record_id:
            if table == "stop_times" and not sub_id:
                problem("translation-no-sub-id",
                        "a stop_times translation by record_id needs record_sub_id (the stop_sequence); "
                        "the row is skipped",
                        "record_id による stop_times の翻訳には record_sub_id（stop_sequence）が要るため、"
                        "この行は使いません", column="record_sub_id")
                return
            key, index = (table, field, record_id, sub_id if table == "stop_times" else None), self._by_record
        elif value:
            key, index = (table, field, value), self._by_value
        else:
            problem("translation-no-key", "neither record_id nor field_value is set; the row is skipped",
                    "record_id も field_value も無いため、この行は使いません", column="record_id")
            return

        langs = index.setdefault(key, {})
        if lang in langs:
            problem("translation-duplicate",
                    f"a second translation into {lang} for the same record (first on line {langs[lang].line}); "
                    "the first is used",
                    f"同じレコードの {lang} への翻訳が 2 つ目です（1 つ目は {langs[lang].line} 行目）。"
                    "1 つ目を使います", column="language")
            return
        langs[lang] = _Entry(text, row.line)

    def language_map(self, table: str, field: str, text: str | None, lang: str,
                     record_id: str | None = None, record_sub_id: str | tuple[str, ...] | None = None,
                     problems: Problems | None = None, row=None) -> dict[str, str]:
        """The value of one field in every language: ``text`` in ``lang``, plus its translations.

        ``record_sub_id`` may be several candidates, the first preferred (a stop_sequence as written, then
        without leading zeros); a translation by record_id of any of them wins over one by field_value.

        A translation into ``lang`` itself that differs from ``text`` is
        reported and ignored, since the field's own value is the original.
        """
        self._fields.add((table, field))
        result: dict[str, str] = {}
        if text:
            result[lang] = text
        by_value = self._by_value.get((table, field, text), {}) if text is not None else {}
        by_record: dict[str, _Entry] = {}
        if table == "feed_info":
            by_record = self._by_record.get((table, field, None, None), {})
        elif record_id:
            sids = record_sub_id if isinstance(record_sub_id, tuple) else (record_sub_id,)
            if table != "stop_times":
                sids = (None,)
            for sid in reversed(sids):  # the first candidate wins
                by_record = {**by_record, **self._by_record.get((table, field, record_id, sid), {})}
        for entry in (*by_value.values(), *by_record.values()):
            entry.used = True
        found = {**by_value, **by_record}  # record_id wins
        for other, entry in found.items():
            if other == lang and text:
                if entry.text != text and problems is not None:
                    problems.add(Problem(
                        "translation-differs",
                        f"{table}.{field} is {text!r} but its translation into {lang} (translations.txt "
                        f"line {entry.line}) is {entry.text!r}; the field's value is used",
                        f"{table}.{field} は {text!r} ですが、{lang} への翻訳（translations.txt "
                        f"{entry.line} 行目）は {entry.text!r} です。項目の値を使います",
                        file=getattr(row, "file", None), line=getattr(row, "line", None), column=field,
                        level="warning",
                    ))
                continue
            result[other] = entry.text
        return result

    def report_unused(self, tables: set[str], problems: Problems) -> None:
        """Report translations of ``tables`` that matched no record."""
        for index in (self._by_record, self._by_value):
            for key, langs in index.items():
                if key[0] not in tables:
                    continue
                converted = (key[0], key[1]) in self._fields
                for lang, entry in langs.items():
                    if entry.used:
                        continue
                    if converted:
                        problems.add(Problem(
                            "translation-unmatched",
                            f"the translation of {key[0]}.{key[1]} into {lang} matches no record",
                            f"{key[0]}.{key[1]} の {lang} への翻訳に当てはまるレコードがありません",
                            file=FILE, line=entry.line, level="warning",
                        ))
                    else:
                        problems.add(Problem(
                            "translation-field-not-converted",
                            f"{key[0]}.{key[1]} has no attribute in the catalog's model, so its translation "
                            f"into {lang} is not used",
                            f"{key[0]}.{key[1]} はカタログのモデルに属性が無いため、{lang} への翻訳は使いません",
                            file=FILE, line=entry.line, level="warning",
                        ))
