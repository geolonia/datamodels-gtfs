"""Reading a GTFS feed from a zip file or a folder."""

from __future__ import annotations

import csv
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

    def header(self, name: str) -> list[str]:
        """The column names of ``name``, from its first line only (cheap for a large file); [] if absent.

        A file that cannot be read gives [], and ``rows()`` reports why when the file is converted.
        """
        if name not in self._names:
            return []
        try:
            with self._open(name) as raw:
                first = raw.readline().decode("utf-8-sig")
            return [h.strip() for h in next(csv.reader([first], strict=True), [])]
        except (FeedError, UnicodeDecodeError, csv.Error, zipfile.BadZipFile, OSError, EOFError):
            return []

    def rows(self, name: str, problems: Problems | None = None) -> Iterator[Row]:
        """Yield the rows of ``name`` (such as ``agency.txt``); nothing if the file is absent.

        Reads UTF-8 with or without a byte order mark. A row with more or fewer
        cells than the header is reported as a warning. Raises ``FeedError``
        when the file cannot be read.
        """
        if name not in self._names:
            return
        line = 0  # last line of the last complete record; CSV errors are reported on line + 1

        def decoded(raw):
            # Line by line, so an invalid byte is reported on its own line.
            for number, data in enumerate(raw, 1):
                try:
                    yield data.decode("utf-8-sig" if number == 1 else "utf-8")
                except UnicodeDecodeError as e:
                    raise FeedError(
                        name, number, f"not UTF-8 ({e.reason} at byte {e.start + 1} of the line); "
                        "GTFS files must be UTF-8",
                        f"UTF-8 ではありません（この行の {e.start + 1} バイト目）。GTFS のファイルは UTF-8 です",
                    ) from e

        try:
            with self._open(name) as raw:
                reader = csv.reader(decoded(raw), strict=True)
                try:
                    header = [h.strip() for h in next(reader)]
                except StopIteration:
                    return
                line = reader.line_num
                if any("\x00" in h for h in header):
                    raise FeedError(name, 1, "broken CSV: the header contains NUL",
                                    "CSV として読めません：見出しに NUL 文字があります")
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
        except csv.Error as e:
            raise FeedError(name, line + 1, f"broken CSV: {e}", f"CSV として読めません：{e}") from e
        except (zipfile.BadZipFile, OSError, EOFError) as e:
            raise FeedError(name, None, f"cannot read the file: {e}", f"ファイルを読めません：{e}") from e

    def _open(self, name: str):
        if self._zip is not None:
            info = self._zip.getinfo(self._names[name])
            if info.flag_bits & 0x1:
                raise FeedError(name, None, "the file is encrypted in the zip; GTFS feeds must not be",
                                "zip の中でファイルが暗号化されています。GTFS のフィードは暗号化しません")
            return self._zip.open(info)
        return open(self._names[name], "rb")
