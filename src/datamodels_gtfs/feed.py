"""Reading a GTFS feed from a zip file or a folder."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

from .problems import Problem, Problems


class FeedError(Exception):
    """A file of the feed cannot be read at all (not UTF-8, broken CSV or zip)."""

    def __init__(self, file: str, line: int | None, en: str, ja: str):
        self.problem = Problem("feed-unreadable", en, ja, file=file, line=line)
        super().__init__(self.problem.format("en"))


class Row(dict):
    """One CSV row: column name to text, with the line number where the record starts.

    Spaces around values are removed and empty values are left out, so
    ``row.get(column)`` is ``None`` for a missing column, a missing cell and an
    empty cell alike, which GTFS treats the same.
    """

    def __init__(self, values: dict[str, str], file: str, line: int):
        super().__init__(values)
        self.file = file
        self.line = line


class Feed:
    """A GTFS feed: a zip file, or a folder with the ``.txt`` files.

    In a zip, files at the top level win; otherwise files inside one
    sub-folder (as some publishers make them) are used.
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
            depths: dict[str, int] = {}
            for info in self._zip.infolist():
                if info.is_dir():
                    continue
                name = info.filename.rsplit("/", 1)[-1]
                depth = info.filename.count("/")
                if name.endswith(".txt") and depth <= 1 and depth < depths.get(name, 2):
                    self._names[name] = info.filename
                    depths[name] = depth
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

        Reads UTF-8 with or without a byte order mark. A row with more or fewer
        cells than the header is reported as a warning. Raises ``FeedError``
        when the file cannot be read.
        """
        if name not in self._names:
            return
        line = 1
        try:
            with self._open(name) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
                reader = csv.reader(text)
                try:
                    header = [h.strip() for h in next(reader)]
                except StopIteration:
                    return
                for values in reader:
                    start, line = line + 1, reader.line_num
                    if any("\x00" in v for v in values):
                        # Python 3.10 refuses NUL in csv itself; later versions pass it through.
                        raise FeedError(name, start, "broken CSV: line contains NUL",
                                        "CSV として読めません：NUL 文字があります")
                    if not any(v.strip() for v in values):
                        continue
                    if len(values) != len(header) and problems is not None:
                        more = len(values) > len(header)
                        problems.add(Problem(
                            "csv-extra-cells" if more else "csv-missing-cells",
                            f"the row has {len(values)} cells but the header has {len(header)}",
                            f"行のセルが {len(values)} 個で、見出しの {len(header)} 個と合いません",
                            file=name, line=start, level="warning",
                        ))
                    cells = {}
                    for col, v in zip(header, values, strict=False):
                        v = v.strip()
                        if v != "":
                            cells[col] = v
                    yield Row(cells, name, start)
        except UnicodeDecodeError as e:
            raise FeedError(name, line + 1, f"not UTF-8 ({e.reason} at byte {e.start}); GTFS files must be UTF-8",
                            f"UTF-8 ではありません（{e.start} バイト目）。GTFS のファイルは UTF-8 です") from e
        except csv.Error as e:
            raise FeedError(name, line + 1, f"broken CSV: {e}", f"CSV として読めません：{e}") from e
        except (zipfile.BadZipFile, OSError, EOFError) as e:
            raise FeedError(name, None, f"cannot read the file: {e}", f"ファイルを読めません：{e}") from e

    def _open(self, name: str):
        if self._zip is not None:
            return self._zip.open(self._names[name])
        return open(self._names[name], "rb")
