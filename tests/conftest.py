from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
SCHEMAS = HERE / "schemas"


@pytest.fixture(autouse=True)
def english(monkeypatch):
    """Messages in English, whatever the locale: the CLI's default language comes from LC_ALL, LC_MESSAGES or LANG."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def make_feed(tmp_path):
    """Write a feed folder (or a zip with ``zip_dir``) from {file name: text}."""

    def make(files: dict[str, str], zip_dir: str | None = None, bom: bool = False) -> Path:
        prefix = "﻿" if bom else ""
        if zip_dir is None:
            folder = tmp_path / "feed"
            folder.mkdir(exist_ok=True)
            for name, text in files.items():
                (folder / name).write_text(prefix + text, encoding="utf-8")
            return folder
        path = tmp_path / "feed.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, text in files.items():
                z.writestr(f"{zip_dir}/{name}" if zip_dir else name, prefix + text)
        return path

    return make


@pytest.fixture(scope="session")
def schemas():
    from datamodels_gtfs.validate import SchemaStore

    return SchemaStore(SCHEMAS)
