# datamodels-gtfs

Convert GTFS-JP feeds into the entities of the [datamodels.jp](https://datamodels.jp) `transit`
subject (NGSI-LD, key-values or normalized), and GTFS Realtime feeds into TripUpdate,
VehiclePosition and ServiceAlert entities. `check` tests saved GTFS Realtime snapshots against the
GTFS-JP v4.0 Part 2 rules that a JSON Schema cannot check.

GTFS-JP のフィードを [datamodels.jp](https://datamodels.jp) の `transit` 分野のエンティティ
（NGSI-LD、キー・バリュー形式と正規化形式）に、GTFS Realtime のフィードを TripUpdate、
VehiclePosition、ServiceAlert のエンティティに変換するツールです。`check` は、保存した GTFS Realtime の
スナップショットを、JSON Schema では確かめられない GTFS-JP 第4.0版 第2部の規則で検査します。

> **Status: 0.1.0, the first release.** It converts every GTFS-JP static type and every GTFS Realtime
> type of the catalog's `transit` subject. Before 1.0.0, a minor version may change the command line
> and the entities written; see [CHANGELOG.md](https://github.com/geolonia/datamodels-gtfs/blob/main/CHANGELOG.md).
>
> **最初のリリース（0.1.0）です。** カタログの `transit` 分野にある GTFS-JP の静的フィードと GTFS Realtime の
> 型をすべて変換します。1.0.0 より前は、マイナーバージョンでコマンドラインや出力するエンティティが変わることが
> あります。[CHANGELOG.md](https://github.com/geolonia/datamodels-gtfs/blob/main/CHANGELOG.md) を見てください。

## Install / インストール

Python 3.10 or later. The one dependency is `protobuf`, for GTFS Realtime; the static conversion does
not load it. Validation needs `jsonschema` (the `validate` extra).

Python 3.10 以降。依存するパッケージは GTFS Realtime 用の `protobuf` だけで、静的なフィードの変換では
読み込みません。検証には `jsonschema`（`validate` の追加機能）を使います。

```bash
pip install "datamodels-gtfs[validate]"
```

As a command only, in its own environment / コマンドとしてだけ、専用の環境に入れるとき:

```bash
uv tool install "datamodels-gtfs[validate]"
```

## Use / 使い方

```bash
datamodels-gtfs static ToeiBus-GTFS.zip --feed-key 8000020130001-toeibus -o entities.jsonl
```

```bash
datamodels-gtfs realtime trip_update.pb --static Toei-Train-GTFS.zip --feed-key 8000020130001-toeitrain -o trips.jsonl
```

```bash
datamodels-gtfs validate entities.jsonl
```

- `static FEED` reads a GTFS zip file or folder and writes one entity per line (JSON Lines).
  `--normalized` writes the normalized form, with dates and date-times typed as the catalog's
  examples (`{"@type": "Date", "@value": "2026-04-01"}`); `--type Agency` limits the types.
- `--feed-key` goes into every id: `urn:ngsi-ld:<Type>:<feedKey>:<GTFS id>`. Use the publisher's
  13-digit corporate number (法人番号), a hyphen and a feed name
  ([geolonia/datamodels#358](https://github.com/geolonia/datamodels/issues/358)).
- Names are LanguageProperty values: the field's text in the feed language, plus its readings
  (`ja-Hrkt`) and translations from `translations.txt`. Dates become `YYYY-MM-DD` and times `HH:MM:SS` (still times of the service day, so
  `25:30:00` stays as it is); a reference
  to a row that does not exist is reported, and the Relationship is still written.
- Where GTFS-JP requires a value that the international GTFS reference lets you leave empty (one
  route colour without the other, an empty `routes.agency_id` in a feed with one agency), the
  international default is filled in with a `default-filled` warning. `--strict` checks at the
  GTFS-JP level instead: nothing is filled, and each one is a `required-missing` error. An empty
  `location_type` cell is not one of these: GTFS-JP v4 writes its values as "0 or empty", so it
  becomes `locationType: 0` with no problem, with or without `--strict`; a missing
  `location_type` column is still reported.
- Rules that span the rows of a trip are checked too: times at the first and last stop, and times
  and `shape_dist_traveled` along the trip. `stop_times.txt` is read row by row, so memory stays
  small (the 1.1 million stop times of the Toei bus feed take about 20 seconds and 90 MB). If the
  rows of a trip are not together in the file, the checks along a trip only see each run of rows,
  and one warning says so.
- Each `shape_id` of `shapes.txt` becomes one Shape: its points, in `shape_pt_sequence` order, make a
  LineString, and their `shape_dist_traveled` values the array `shapePtDistTraveled`, written only
  when every point has one and they increase. The points are kept in memory until the file is read
  (the 748 shapes of the Toei bus feed take under a second).
- `transfers.txt` has no id column, so a Transfer's id ends in a hash of its six key columns, as
  the catalog says; the id stays the same when rows are reordered. Besides the stops, trips and
  minimum time that each `transfer_type` needs, the tool checks that a trip belongs to the route
  on the same side and that types 4 and 5 name platforms, not stations.
- Fares (Fares V1): `price` is whole yen (`210.00` is read as 210); an empty `transfers` means
  unlimited transfers and is left out. A FareRule's id ends in a hash of its five columns, like a
  Transfer's; its zones are checked against the `zone_id` values of `stops.txt`. A missing
  `fare_attributes.txt` is a warning: GTFS-JP requires it unless the fares are too complex for it.
- An Attribution without `attribution_id` gets an id from a hash of its other columns, as the
  catalog says. At least one of the three roles must be 1, and at most one of agency, route and
  trip may be given (the others are reported and left out).
- Problems go to standard error with file, line and column, in English or Japanese (`--lang`, or
  from `LANG`); `--problems-json` also writes them as JSON. Exit codes: 0 when there are no errors
  (warnings only), 1 when the feed has errors (the entities are still written), 2 when the tool
  cannot run (no such feed, a bad `--feed-key`, a file that cannot be read); then nothing is written.
- `realtime FEED.pb` reads one GTFS Realtime feed (a fetch saved to a file) and writes a TripUpdate
  per run of a trip (`urn:ngsi-ld:TripUpdate:<feedKey>:<trip_id>:<service day>`, and `:<start time>`
  for a trip in frequencies.txt), a VehiclePosition per vehicle
  (`urn:ngsi-ld:VehiclePosition:<feedKey>:<vehicle.id>`; without `vehicle.id`, the TripUpdate key
  `<trip_id>:<service day>`, with the start time for a trip in frequencies.txt) and a ServiceAlert
  per alert (`urn:ngsi-ld:ServiceAlert:<feedKey>:<FeedEntity.id>`), following the catalog and the
  decisions of geolonia/datamodels#375: times as ISO 8601 with `+09:00`, enumerations by name, and in
  `--normalized` form `observedAt` on the measured values; alert texts are values per language.
  `--static` names the GTFS-JP feed it belongs to: trips, routes and stops are checked against it,
  the service day of a trip (or vehicle) without `start_date` comes from its calendar and timetable,
  and when a stop gives only `time` or only `delay` (GTFS-JP requires both), the other is worked out
  from the scheduled time in stop_times.txt (`scheduled_time` for NEW and REPLACEMENT trips), with a
  warning. Where there is no scheduled time for that stop, nothing is worked out and the missing
  value is an error.
  A run is told apart by its start time only for a trip in frequencies.txt, which needs `--static`:
  without it, a vehicle or trip update with a `start_time` but no `vehicle.id` (for a VehiclePosition)
  is reported and skipped. Problems name the feed entity and the field.
- `check FEED.pb…` reads saved snapshots of a GTFS Realtime feed and writes only problems, with the
  exit codes of `realtime`. Each snapshot gets the problems of `realtime` (with `--static`, such as
  trips missing from the static feed) and these GTFS-JP rules: `uncertainty` is 0 at a stop whose
  time is before the feed time (`uncertain-passed`); where a stop event gives both, `time` is the
  scheduled time + `delay` (`inconsistent-delay`; the scheduled time comes from `--static`, or from
  `scheduled_time` for NEW and REPLACEMENT trips); `header.timestamp` is no older than 10 minutes
  when fetched, as GTFS-JP renews it even without changes (`stale`; a feed made more than 30 s after
  it was fetched means a clock is wrong, a warning). The 30 s refresh of the content cannot be seen
  in a snapshot. An alert whose every active period ended more than a week before the feed time is
  reported (`alert-old`; one still going on, or without an end, is never old). Over consecutive
  snapshots of the trip update feed (in time order; empty snapshots, and those with only vehicles or
  alerts, are left out of this), a trip that leaves the feed before 1 minute after its arrival at the last stop is
  reported (`trip-dropped`, with `--static`): the arrival is the update's own time at the last stop,
  or the timetable's plus the last delay. Snapshots 5 minutes apart only show trips that left well
  before that minute. The rules look at the values the feed sends, not at values worked out from them.
  The fetch time is the file's modification time, or `--fetched-at` for a single snapshot. A
  snapshot that cannot be read stops the run with exit code 2.
- `validate` checks each entity against `https://datamodels.jp/schema/transit/<Type>/v1.json`:
  exit 1 when an entity does not match, 2 when the input or a schema cannot be read.

日本語：

- `static FEED` は GTFS の zip ファイルかフォルダを読み、1 行に 1 エンティティ（JSON Lines）を書きます。
  `--normalized` で正規化形式にし、日付と日時はカタログの例のとおり型付きで書きます
  （`{"@type": "Date", "@value": "2026-04-01"}`）。`--type Agency` で型を絞ります。
- `--feed-key` はすべての id に入ります（`urn:ngsi-ld:<型>:<feedKey>:<GTFS の ID>`）。提供する組織の
  法人番号（13 桁）、ハイフン、フィードの名前を勧めます。
- 名前は LanguageProperty です。フィードの言語の値に、`translations.txt` の読み（`ja-Hrkt`）と
  翻訳を加えます。日付は `YYYY-MM-DD`、時刻は `HH:MM:SS` にします（運行日の時刻のままなので、`25:30:00` もそのままです）。無い行への参照は報告し、Relationship はそのまま書きます。
- GTFS-JP では必須で、国際仕様では空にできる値（片方だけの路線の色、事業者が 1 つのフィードでの
  空の `routes.agency_id`）は、国際仕様の既定値を補い、`default-filled` の警告を出します。
  `--strict` を付けると GTFS-JP の水準で検査し、値を補わずに `required-missing` のエラーにします。
  空の `location_type` はこれに含みません。GTFS-JP 第4.0版では値が「0 または空」と書かれているため、
  `--strict` の有無にかかわらず問題なく `locationType: 0` になります。`location_type` の列自体が
  無い場合は、これまでどおり報告します。
- 便の行にまたがる規則も確かめます。始発と終着の時刻、便に沿った時刻と `shape_dist_traveled` です。
  `stop_times.txt` は 1 行ずつ読むので、メモリはあまり使いません（都営バスの 110 万件の停車時刻で
  約 20 秒、90 MB）。便の行がファイルの中でまとまっていないときは、便に沿った検査は続いた行の中だけで行い、
  そのことを 1 回だけ警告します。
- `shapes.txt` は `shape_id` ごとに 1 つの Shape にします。点を `shape_pt_sequence` の順に並べて
  LineString にし、`shape_dist_traveled` の値を配列 `shapePtDistTraveled` にします。配列は、すべての点に
  値があり、増えていくときだけ書きます。点はファイルを読み終えるまでメモリに置きます（都営バスの 748 の形状で
  1 秒かかりません）。
- `transfers.txt` には id の列が無いので、Transfer の id の末尾は、カタログのとおりキーの 6 列から作るハッシュです。
  行を並べ替えても id は変わりません。`transfer_type` ごとに必要な停留所、便、最小乗継時間のほか、同じ側の便が
  その路線に属すること、4 と 5 が駅ではなく乗り場を指すことも確かめます。
- 運賃（Fares V1）：`price` は円単位の整数です（`210.00` は 210 と読みます）。空の `transfers` は乗り換えが
  何回でもできることで、属性を省きます。FareRule の id の末尾は、Transfer と同じく 5 列から作るハッシュです。
  ゾーンは `stops.txt` の `zone_id` と照らし合わせます。`fare_attributes.txt` が無いときは警告です。運賃が
  複雑で表せない場合を除き、GTFS-JP では必須です。
- `attribution_id` の無い Attribution の id は、カタログのとおりほかの列から作るハッシュです。3 つの役割の
  少なくとも 1 つは 1 で、事業者、路線、便は 1 つまでです（ほかは報告して書きません）。
- 問題は標準エラーに、ファイル、行、列とともに英語か日本語で出ます（`--lang`、または `LANG`
  から）。`--problems-json` で JSON にも書きます。終了コードは、エラーが無ければ（警告だけなら）0、
  フィードにエラーがあれば 1（エンティティは書きます）、ツールが動けないとき（フィードが無い、
  `--feed-key` が正しくない、読めないファイルがある）は 2 で、このときは何も書きません。
- `realtime FEED.pb` は GTFS Realtime のフィード（取得してファイルに保存したもの）を読み、便の運行ごとに
  TripUpdate（`urn:ngsi-ld:TripUpdate:<feedKey>:<trip_id>:<運行日>`、frequencies.txt の便は
  `:<始発時刻>` を続けます）を、車両ごとに VehiclePosition（`urn:ngsi-ld:VehiclePosition:<feedKey>:<vehicle.id>`。
  `vehicle.id` が無いときは TripUpdate と同じ `<trip_id>:<運行日>` で、frequencies.txt の便は始発時刻を続けます）
  を、お知らせごとに ServiceAlert（`urn:ngsi-ld:ServiceAlert:<feedKey>:<FeedEntity.id>`）を書きます。
  カタログと geolonia/datamodels#375 の決定に従い、時刻は `+09:00` 付きの ISO 8601、列挙値は名前で書き、
  `--normalized` では測った値に `observedAt` を付けます。お知らせの文は言語ごとの値にします。`--static` で
  対応する GTFS-JP フィードを指定すると、便、路線、停留所を照らし合わせ、`start_date` の無い便（や車両）の
  運行日をカレンダーと時刻表から決め、停留所に `time` か `delay` の片方しか無いとき（GTFS-JP では両方必須）は、
  stop_times.txt の予定時刻（NEW と REPLACEMENT の便では `scheduled_time`）からもう片方を求めて警告を出します。
  その停留所の予定時刻が無いときは求めず、足りない値をエラーにします。始発時刻で運行を分けるのは
  frequencies.txt の便だけで、それには `--static` が必要なため、
  `--static` が無いときに `start_time` のある運行（VehiclePosition では `vehicle.id` の無い車両）は、
  報告して使いません。問題はフィードのエンティティと項目で示します。
- `check FEED.pb…` は、保存した GTFS Realtime フィードのスナップショットを読み、問題だけを書きます。終了コードは
  `realtime` と同じです。各スナップショットに、`realtime` の問題（`--static` があれば、静的フィードに無い便など）と、
  次の GTFS-JP の規則を当てはめます。時刻がフィードの時刻より前の停留所では `uncertainty` が 0
  （`uncertain-passed`）。停車イベントに両方あるときは `time` = 予定時刻 + `delay`（`inconsistent-delay`。
  予定時刻は `--static` から、NEW と REPLACEMENT の便では `scheduled_time` から取ります）。取得したとき、
  `header.timestamp` が 10 分より古くない（`stale`。GTFS-JP では変化が無くても更新します。取得より 30 秒以上
  あとに作られたフィードは時計のずれで、警告です）。内容を 30 秒ごとに更新する規則は、スナップショットでは
  確かめられません。すべての有効期間がフィードの時刻の 1 週間より前に終わったお知らせを報告します
  （`alert-old`。続いているお知らせや、終わりの無いお知らせは古くなりません）。便の更新のフィードの続いた
  スナップショット（時刻順。空のスナップショットと、車両やお知らせだけのスナップショットは除きます）で、終点に着いて 1 分たつ前に
  フィードから消えた便を報告します（`trip-dropped`、`--static` が必要）。着く時刻は、更新にある終点の時刻か、
  時刻表の時刻に最後の遅れを足したものです。5 分おきのスナップショットでは、その 1 分よりかなり前に消えた便
  だけが分かります。
  規則はフィードが送った値で確かめ、そこから求めた値は使いません。取得した時刻はファイルの更新日時で、
  スナップショットが 1 つなら `--fetched-at` でも指定できます。読めないスナップショットがあると、終了コード 2 で
  止まります。
- `validate` は、各エンティティを `https://datamodels.jp/schema/transit/<型>/v1.json` で検証します。
  合わないエンティティがあれば 1、入力やスキーマを読めなければ 2 で終わります。

## Develop / 開発

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run ruff check .
```

`tests/schemas/` holds copies of the published schemas, and of the catalog schemas they refer to,
so the tests run offline;
`uv run python scripts/update_schemas.py` refreshes them, and CI checks that they are current.
The test fixtures are extracts of Toei's real feeds; see [tests/fixtures/README.md](https://github.com/geolonia/datamodels-gtfs/blob/main/tests/fixtures/README.md)
for the source and licence.

### Release / リリース

Once, before the first release: on pypi.org, add a pending trusted publisher for the project
`datamodels-gtfs` with owner `geolonia`, repository `datamodels-gtfs`, workflow `publish.yml` and
environment `pypi`; in this repository's settings, create the environment `pypi`, limited to `v*` tags.
Without the publisher, PyPI refuses the upload: the GitHub release stays published, and the workflow
has to be run again once it is set up.

1. In a PR: set `__version__` in `src/datamodels_gtfs/__init__.py` and move the entries under
   Unreleased in [CHANGELOG.md](https://github.com/geolonia/datamodels-gtfs/blob/main/CHANGELOG.md) to a section for the version and the release date.
2. After it is merged, publish a GitHub release whose tag is `v` + the version, such as `v0.1.0`, on
   the merged commit. [publish.yml](https://github.com/geolonia/datamodels-gtfs/blob/main/.github/workflows/publish.yml) then checks the tag, runs the tests,
   builds the wheel and the sdist, and publishes them on PyPI by trusted publishing (no token is stored
   here). A pre-release publishes nothing.

最初のリリースの前に一度だけ: pypi.org で、プロジェクト `datamodels-gtfs` に pending trusted publisher
（owner `geolonia`、リポジトリ `datamodels-gtfs`、ワークフロー `publish.yml`、environment `pypi`）を
登録します。このリポジトリの設定では、`v*` タグだけが使える environment `pypi` を作ります。publisher が
無いと PyPI はアップロードを拒否します。GitHub のリリースは公開されたまま残るので、設定したあとで
ワークフローを再実行します。

1. PR で `src/datamodels_gtfs/__init__.py` の `__version__` を変え、[CHANGELOG.md](https://github.com/geolonia/datamodels-gtfs/blob/main/CHANGELOG.md) の
   Unreleased の項目を、そのバージョンとリリース日の節に移します。
2. マージ後、そのコミットに `v` + バージョン（例: `v0.1.0`）のタグで GitHub のリリースを公開します。
   [publish.yml](https://github.com/geolonia/datamodels-gtfs/blob/main/.github/workflows/publish.yml) がタグを確かめ、テストを実行し、wheel と sdist を作り、
   trusted publishing で PyPI に公開します（トークンはこのリポジトリに置きません）。プレリリースでは
   何も公開しません。

## Related / 関連

- [geolonia/datamodels](https://github.com/geolonia/datamodels): the catalog, whose `models/transit/`
  schemas, mappings and notes this tool follows.
- [gtfs-jp-kit](https://github.com/Jasonin2099/gtfs-jp-kit): GTFS-JP profile checks; general GTFS-JP
  rules found here are offered there.

## License / ライセンス

[MIT](https://github.com/geolonia/datamodels-gtfs/blob/main/LICENSE). `src/datamodels_gtfs/realtime/gtfs-realtime.proto` (and the descriptor built from it) is
from [google/transit](https://github.com/google/transit), Apache-2.0
([LICENSE-gtfs-realtime.txt](https://github.com/geolonia/datamodels-gtfs/blob/main/src/datamodels_gtfs/realtime/LICENSE-gtfs-realtime.txt)).
Test fixtures: see [tests/fixtures/README.md](https://github.com/geolonia/datamodels-gtfs/blob/main/tests/fixtures/README.md).
