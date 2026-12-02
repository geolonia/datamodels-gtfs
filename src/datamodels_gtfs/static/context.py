"""What every converter of one feed shares: the feed, its key, translations and problems."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..feed import Feed, Row
from ..ids import check_feed_key, entity_id
from ..problems import Problem, Problems
from ..translations import Translations


@dataclass
class Context:
    feed: Feed
    feed_key: str
    problems: Problems = field(default_factory=Problems)
    translations: Translations | None = None
    language: str = "ja"
    converted_tables: set[str] = field(default_factory=set)

    @classmethod
    def open(cls, feed: Feed, feed_key: str, problems: Problems | None = None) -> Context:
        ctx = cls(feed, check_feed_key(feed_key), problems if problems is not None else Problems())
        ctx.translations = Translations.load(feed, ctx.problems)
        ctx.language = ctx._feed_language()
        return ctx

    def _feed_language(self) -> str:
        """The language of the feed's texts: feed_lang, else the first agency_lang, else ja."""
        for row in self.feed.rows("feed_info.txt"):
            lang = row.get("feed_lang")
            if lang and lang.lower() != "mul":
                return lang
            break
        for row in self.feed.rows("agency.txt"):
            if row.get("agency_lang"):
                return row["agency_lang"]
            break
        return "ja"

    def id(self, entity_type: str, *gtfs_ids: str) -> str:
        return entity_id(entity_type, self.feed_key, *gtfs_ids)

    def language_map(self, table: str, field_name: str, row: Row, record_id: str | None = None,
                     record_sub_id: str | None = None) -> dict[str, str]:
        assert self.translations is not None
        return self.translations.language_map(table, field_name, row.get(field_name), self.language,
                                              record_id, record_sub_id, self.problems, row)

    def problem(self, row: Row, column: str | None, code: str, en: str, ja: str, level: str = "error") -> None:
        self.problems.add(Problem(code, en, ja, file=row.file, line=row.line, column=column, level=level))

    def missing_file(self, name: str) -> None:
        self.problems.add(Problem("file-missing", f"{name} is required but not in the feed",
                                  f"{name} は必須ですが、フィードにありません", file=name))

    def integer(self, row: Row, column: str, allowed: tuple[int, ...] | None = None) -> int | None:
        """An integer cell; a text that is not one, or not one of ``allowed``, is a problem."""
        text = row.get(column)
        if text is None:
            return None
        try:
            value = int(text)
        except ValueError:
            self.problem(row, column, "not-integer", f"{text!r} is not a whole number",
                         f"{text!r} は整数ではありません")
            return None
        if allowed is not None and value not in allowed:
            listed = ", ".join(str(a) for a in allowed)
            self.problem(row, column, "not-allowed", f"{value} is not one of {listed}",
                         f"{value} は {listed} のどれでもありません")
            return None
        return value

    def finish(self) -> None:
        """Report what can only be known after every table is converted."""
        if self.translations is not None:
            self.translations.report_unused(self.converted_tables, self.problems)
