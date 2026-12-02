"""Problems found while reading or converting a feed, with messages in English and Japanese."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Problem:
    """One problem, located by file, line and column where it has one.

    ``code`` is stable (for scripts and CI); ``en`` and ``ja`` are the messages.
    ``level`` is ``error`` (the value is left out or the row skipped) or
    ``warning`` (the output is still complete).
    """

    code: str
    en: str
    ja: str
    file: str | None = None
    line: int | None = None
    column: str | None = None
    level: str = "error"

    def where(self) -> str:
        parts = [p for p in (self.file, str(self.line) if self.line else None) if p]
        loc = ":".join(parts)
        if self.column:
            loc = f"{loc} {self.column}" if loc else self.column
        return loc

    def message(self, lang: str = "en") -> str:
        return self.ja if lang == "ja" else self.en

    def format(self, lang: str = "en") -> str:
        loc = self.where()
        return f"{self.level} {self.code}: {loc + ': ' if loc else ''}{self.message(lang)}"

    def as_dict(self) -> dict:
        d = {"level": self.level, "code": self.code, "en": self.en, "ja": self.ja}
        for k in ("file", "line", "column"):
            v = getattr(self, k)
            if v is not None:
                d[k] = v
        return d


@dataclass
class Problems:
    """A list of problems that a conversion appends to."""

    items: list[Problem] = field(default_factory=list)

    def add(self, problem: Problem) -> None:
        self.items.append(problem)

    def __iter__(self):
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    @property
    def errors(self) -> list[Problem]:
        return [p for p in self.items if p.level == "error"]
