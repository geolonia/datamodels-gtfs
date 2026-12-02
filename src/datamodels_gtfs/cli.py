"""Command line: ``datamodels-gtfs static`` and ``datamodels-gtfs validate``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import nullcontext

from . import __version__
from .feed import Feed
from .problems import Problems


def _default_lang() -> str:
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "ja" if value.lower().startswith("ja") else "en"
    return "en"


def _parser() -> argparse.ArgumentParser:
    from .static import TYPES

    p = argparse.ArgumentParser(
        prog="datamodels-gtfs",
        description="Convert GTFS-JP feeds to datamodels.jp transit entities (NGSI-LD). "
        "GTFS-JP フィードを datamodels.jp の transit エンティティ（NGSI-LD）に変換します。",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--lang", choices=("en", "ja"), default=_default_lang(),
                   help="language of messages (default: from LANG) / メッセージの言語")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("static", help="convert a GTFS-JP feed / GTFS-JP フィードを変換")
    s.add_argument("feed", help="GTFS zip file or folder / GTFS の zip ファイルかフォルダ")
    s.add_argument("--feed-key", required=True,
                   help="feed key in the ids, such as 8000020130001-toeibus (corporate number, a hyphen and "
                   "a feed name) / id に入るフィードのキー")
    s.add_argument("--type", action="append", choices=TYPES, dest="types",
                   help="convert only this type (repeatable) / この型だけを変換（複数可）")
    s.add_argument("--normalized", action="store_true", help="normalized form / 正規化形式で出力")
    s.add_argument("-o", "--output", help="JSON Lines file (default: standard output) / 出力ファイル")
    s.add_argument("--problems-json", help="also write the problems as JSON / 問題を JSON でも書く")

    v = sub.add_parser("validate", help="validate entities against the published schemas / スキーマで検証")
    v.add_argument("input", help="JSON Lines file, or - for standard input / JSON Lines ファイル")
    v.add_argument("--schemas", help="folder with transit/<Type>/v1.json instead of datamodels.jp "
                   "(or $DATAMODELS_GTFS_SCHEMAS) / datamodels.jp の代わりに使うスキーマのフォルダ")
    return p


def _report(problems: Problems, lang: str, path: str | None) -> None:
    for p in problems:
        print(p.format(lang), file=sys.stderr)
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump([p.as_dict() for p in problems], f, ensure_ascii=False, indent=2)
            f.write("\n")


def _static(args) -> int:
    from .static import convert

    problems = Problems()
    count = 0
    try:
        feed = Feed(args.feed)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 2
    out_cm = open(args.output, "w", encoding="utf-8") if args.output else nullcontext(sys.stdout)
    with feed, out_cm as out:
        try:
            for entity in convert(feed, args.feed_key, args.types, args.normalized, problems):
                out.write(json.dumps(entity, ensure_ascii=False) + "\n")
                count += 1
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
    _report(problems, args.lang, args.problems_json)
    errors = len(problems.errors)
    if args.lang == "ja":
        summary = f"{count} 件のエンティティ、エラー {errors} 件、警告 {len(problems) - errors} 件"
    else:
        summary = f"{count} entities, {errors} errors, {len(problems) - errors} warnings"
    print(summary, file=sys.stderr)
    return 1 if errors else 0


def _validate(args) -> int:
    from .validate import SchemaStore, errors

    store = SchemaStore(args.schemas)
    bad = total = 0
    stream = sys.stdin if args.input == "-" else open(args.input, encoding="utf-8")
    with stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            total += 1
            entity = json.loads(line)
            found = errors(entity, store)
            if found:
                bad += 1
                for msg in found:
                    print(f"{args.input}:{line_no} {entity.get('id')}: {msg}", file=sys.stderr)
    if args.lang == "ja":
        print(f"{total} 件中 {bad} 件がスキーマに合いません", file=sys.stderr)
    else:
        print(f"{bad} of {total} entities do not match their schema", file=sys.stderr)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "static":
        return _static(args)
    return _validate(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
