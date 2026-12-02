# datamodels-gtfs

Convert GTFS-JP feeds into the entities of the [datamodels.jp](https://datamodels.jp) `transit`
subject (NGSI-LD, key-values or normalized). Planned next: GTFS Realtime conversion, and checks
of GTFS Realtime feeds against the GTFS-JP v4.0 Part 2 rules that a JSON Schema cannot check
(not implemented yet).

GTFS-JP のフィードを [datamodels.jp](https://datamodels.jp) の `transit` 分野のエンティティ
（NGSI-LD、キー・バリュー形式と正規化形式）に変換するツールです。GTFS Realtime の変換と、
JSON Schema では確かめられない GTFS-JP 第4.0版 第2部の規則による GTFS Realtime フィードの検査は、
これから作ります（まだありません）。

> **Status: early development.** Only `agency.txt` → Agency is converted so far. The plan and the
> order of the next types are in [#1](https://github.com/geolonia/datamodels-gtfs/issues/1).
>
> **開発の初期段階です。** 今は `agency.txt` → Agency だけを変換します。計画と次に対応する型の順番は
> [#1](https://github.com/geolonia/datamodels-gtfs/issues/1) にあります。

## Install / インストール

Python 3.10 or later. The static conversion needs no other package; validation needs
`jsonschema` (the `validate` extra).

Python 3.10 以降。静的なフィードの変換には、ほかのパッケージは要りません。検証には `jsonschema`
（`validate` の追加機能）を使います。

```bash
pip install "datamodels-gtfs[validate] @ git+https://github.com/geolonia/datamodels-gtfs"
```

## Use / 使い方

```bash
datamodels-gtfs static ToeiBus-GTFS.zip --feed-key 8000020130001-toeibus -o entities.jsonl
```

```bash
datamodels-gtfs validate entities.jsonl
```

- `static FEED` reads a GTFS zip file or folder and writes one entity per line (JSON Lines).
  `--normalized` writes the normalized form; `--type Agency` limits the types.
- `--feed-key` goes into every id: `urn:ngsi-ld:<Type>:<feedKey>:<GTFS id>`. Use the publisher's
  13-digit corporate number (法人番号), a hyphen and a feed name
  ([geolonia/datamodels#358](https://github.com/geolonia/datamodels/issues/358)).
- Names are LanguageProperty values: the field's text in the feed language, plus its readings
  (`ja-Hrkt`) and translations from `translations.txt`.
- Problems go to standard error with file, line and column, in English or Japanese (`--lang`, or
  from `LANG`); `--problems-json` also writes them as JSON. Exit codes: 0 when there are no errors
  (warnings only), 1 when the feed has errors (the entities are still written), 2 when the tool
  cannot run (no such feed, a bad `--feed-key`, a file that cannot be read); then nothing is written.
- `validate` checks each entity against `https://datamodels.jp/schema/transit/<Type>/v1.json`:
  exit 1 when an entity does not match, 2 when the input or a schema cannot be read.

日本語：

- `static FEED` は GTFS の zip ファイルかフォルダを読み、1 行に 1 エンティティ（JSON Lines）を書きます。
  `--normalized` で正規化形式、`--type Agency` で型を絞ります。
- `--feed-key` はすべての id に入ります（`urn:ngsi-ld:<型>:<feedKey>:<GTFS の ID>`）。提供する組織の
  法人番号（13 桁）、ハイフン、フィードの名前を勧めます。
- 名前は LanguageProperty です。フィードの言語の値に、`translations.txt` の読み（`ja-Hrkt`）と
  翻訳を加えます。
- 問題は標準エラーに、ファイル、行、列とともに英語か日本語で出ます（`--lang`、または `LANG`
  から）。`--problems-json` で JSON にも書きます。終了コードは、エラーが無ければ（警告だけなら）0、
  フィードにエラーがあれば 1（エンティティは書きます）、ツールが動けないとき（フィードが無い、
  `--feed-key` が正しくない、読めないファイルがある）は 2 で、このときは何も書きません。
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

`tests/schemas/` holds copies of the published schemas so the tests run offline;
`uv run python scripts/update_schemas.py` refreshes them, and CI checks that they are current.
The test fixtures are extracts of Toei's real feeds; see [tests/fixtures/README.md](tests/fixtures/README.md)
for the source and licence.

## Related / 関連

- [geolonia/datamodels](https://github.com/geolonia/datamodels): the catalog, whose `models/transit/`
  schemas, mappings and notes this tool follows.
- [gtfs-jp-kit](https://github.com/Jasonin2099/gtfs-jp-kit): GTFS-JP profile checks; general GTFS-JP
  rules found here are offered there.

## License / ライセンス

[MIT](LICENSE). Test fixtures: CC BY 4.0, 東京都交通局 / 公共交通オープンデータセンター.
