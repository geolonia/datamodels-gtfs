"""Reading a GTFS feed from a zip file or a folder."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

from .problems import Problem, Problems


class Row(dict):
    """One CSV row: column name to text, with the line number in the file.

    Empty values are left out, so ``row.get(column)`` is ``None`` for both a
    missing column and an empty cell, which GTFS treats the same.
    """

    def __init__(self, values: dict[str, str], file: str, line: int):
        super().__init__(values)
        self.file = file
        self.line = line


class Feed:
    """A GTFS feed: a zip file, or a folder with the ``.txt`` files.

    Files inside one sub-folder of the zip (as some publishers make them) are
    found as well.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._zip: zipfile.ZipFile | None = None
        self._names: dict[str, str] = {}
        if self.path.is_dir():
            for p in self.path.iterdir():
                if p.is_file() and p.suffix == ".txt":
                    self._names[p.name] = str(p)
        elif zipfile.is_zipfile(self.path):
            self._zip = zipfile.ZipFile(self.path)
            for info in self._zip.infolist():
                if info.is_dir():
                    continue
                name = info.filename.rsplit("/", 1)[-1]
                depth = info.filename.count("/")
                if name.endswith(".txt") and depth <= 1 and name not in self._names:
                    self._names[name] = info.filename
        else:
            raise FileNotFoundError(f"not a GTFS zip file or folder: {self.path}")

    def __enter__(self) -> Feed:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._zip is not None:
            self._zip.close()
            self._zip = None

    def has(self, name: str) -> bool:
        return name in self._names

    def rows(self, name: str, problems: Problems | None = None) -> Iterator[Row]:
        """Yield the rows of ``name`` (such as ``agency.txt``); nothing if the file is absent.

        Reads UTF-8 with or without a byte order mark. Spaces around values are
        removed. A row with more cells than the header is reported.
        """
        if name not in self._names:
            return
        raw = self._open(name)
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            reader = csv.reader(text)
            try:
                header = [h.strip() for h in next(reader)]
            except StopIteration:
                return
            for values in reader:
                line = reader.line_num
                if not any(v.strip() for v in values):
                    continue
                if len(values) > len(header) and problems is not None:
                    problems.add(Problem(
                        "csv-extra-cells",
                        f"the row has {len(values)} cells but the header has {len(header)}",
                        f"行のセルが {len(values)} 個あり、見出しの {len(header)} 個より多い",
                        file=name, line=line, level="warning",
                    ))
                cells = {}
                for col, v in zip(header, values, strict=False):
                    v = v.strip()
                    if v != "":
                        cells[col] = v
                yield Row(cells, name, line)

    def _open(self, name: str):
        if self._zip is not None:
            return self._zip.open(self._names[name])
        return open(self._names[name], "rb")
