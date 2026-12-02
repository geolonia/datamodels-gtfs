# Test fixtures

Small extracts of real GTFS-JP feeds, saved on 2026-12-02 from the
公共交通オープンデータセンター (ODPT, Public Transportation Open Data Center):

| Folder | Source | `feed_version` |
|---|---|---|
| `toei-bus/` | [都営バス GTFS-JP](https://ckan.odpt.org/dataset/b_bus_gtfs_jp-toei) (`ToeiBus-GTFS.zip`) | 20261202_030911 |
| `toei-train/` | [都営地下鉄・都電・日暮里舎人ライナー GTFS](https://ckan.odpt.org/dataset/train-toei) (`Toei-Train-GTFS.zip`) | 20261120 |

Files are copied unchanged, except `translations.txt`, which keeps the header
and only the rows the tests use.

Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Credit: 東京都交通局 / 公共交通オープンデータセンター (Bureau of Transportation,
Tokyo Metropolitan Government / Public Transportation Open Data Center).

`../schemas/` holds copies of the catalog's published schemas
(`https://datamodels.jp/schema/transit/<Type>/v1.json`), so the tests run
offline; `python scripts/update_schemas.py --check` compares them with the
published ones.
