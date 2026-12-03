# Test fixtures

Small extracts of real GTFS-JP feeds, saved on 2026-12-02 from the
公共交通オープンデータセンター (ODPT, Public Transportation Open Data Center):

| Folder | Source | `feed_version` |
|---|---|---|
| `toei-bus/` | [都営バス GTFS-JP](https://ckan.odpt.org/dataset/b_bus_gtfs_jp-toei) (`ToeiBus-GTFS.zip`) | 20261202_030911 |
| `toei-train/` | [都営地下鉄・都電・日暮里舎人ライナー GTFS](https://ckan.odpt.org/dataset/train-toei) (`Toei-Train-GTFS.zip`) | 20261120 |

Rows are copied unchanged; some files keep the header and only the rows the
tests use (`translations.txt`, and the fare rules of the bus feed's three routes
and the first 30 of the train feed's).

Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Credit: 東京都交通局 / 公共交通オープンデータセンター (Bureau of Transportation,
Tokyo Metropolitan Government / Public Transportation Open Data Center).

`realtime/toei-train-vehicle.pb` is one fetch of Toei's GTFS Realtime vehicle
positions for the subway, tram and Nippori-Toneri Liner, saved unchanged on
2026-12-02 at 07:39 JST from ODPT's public API
(`https://api-public.odpt.org/api/v4/gtfs/realtime/toei_odpt_train_vehicle`).
Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), from the dataset
[都営地下鉄・都電・日暮里舎人ライナー GTFS-RT](https://ckan.odpt.org/dataset/r_train_gtfs_rt-odpt_train-toei).
Credit: 東京都交通局・公共交通オープンデータ協議会.
`realtime/toei-train-trip-update.pb` is an edited extract of one fetch of
`toei_odpt_train_trip_update` at the same time, from the same dataset and under the same licence and
credit: the header and three of its TripUpdates (entities 100561H0, 60030500 and 310731T0), unchanged
but written into a new message. `realtime/toei-train-static/`
has the rows of `Toei-Train-GTFS.zip` (`feed_version` 20261120) for those three trips: their trips,
stop times, calendar, routes and stops, copied unchanged.
`realtime/toei-train-alert.pb` is the fetch of `toei_odpt_train_alert` at 08:40 JST the same day,
saved unchanged, from the same dataset and under the same licence and credit: one alert about the
Asakusa Line. `realtime/servicealert-example.json` is a copy of the catalog's ServiceAlert example (CC0).
`realtime/tripupdate-example.json` is a copy of the catalog's TripUpdate example (CC0), and
`realtime/vehicleposition-example.json` is a copy of the catalog's example
(geolonia/datamodels, `models/transit/VehiclePosition/examples/example.json`, CC0).

`../schemas/` holds copies of the catalog's published schemas
(`https://datamodels.jp/schema/transit/<Type>/v1.json`), so the tests run
offline; `python scripts/update_schemas.py --check` compares them with the
published ones.
