"""Command line: ``datamodels-gtfs static``, ``realtime``, ``check`` and ``validate``."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

from . import __version__
from .feed import Feed, FeedError
from .problems import Problems


def _default_lang() -> str:
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "ja" if value.lower().startswith("ja") else "en"
    return "en"


def _parser() -> argparse.ArgumentParser:
    from .realtime import TYPES as REALTIME_TYPES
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
    s.add_argument("--strict", action="store_true",
                   help="GTFS-JP level: do not fill international defaults (empty location_type, route colours, "
                   "the only agency); report them as errors / "
                   "GTFS-JP の水準で検査し、国際仕様の既定値を補わずエラーにする")
    s.add_argument("-o", "--output", help="JSON Lines file (default: standard output) / 出力ファイル")
    s.add_argument("--problems-json", help="also write the problems as JSON / 問題を JSON でも書く")

    r = sub.add_parser("realtime", help="convert a GTFS Realtime feed / GTFS Realtime フィードを変換")
    r.add_argument("feed", help="GTFS Realtime feed (.pb) / GTFS Realtime のフィード（.pb）")
    r.add_argument("--feed-key", required=True, help="feed key of the static feed / 静的フィードのキー")
    r.add_argument("--static", help="the GTFS-JP feed it belongs to (zip or folder): references are checked "
                   "against it / 対応する GTFS-JP フィード。参照を照らし合わせる")
    r.add_argument("--type", action="append", choices=REALTIME_TYPES, dest="types",
                   help="convert only this type (repeatable) / この型だけを変換（複数可）")
    r.add_argument("--normalized", action="store_true", help="normalized form, with observedAt / 正規化形式で出力")
    r.add_argument("-o", "--output", help="JSON Lines file (default: standard output) / 出力ファイル")
    r.add_argument("--problems-json", help="also write the problems as JSON / 問題を JSON でも書く")

    c = sub.add_parser("check", help="check GTFS Realtime snapshots against GTFS-JP / "
                       "GTFS Realtime を GTFS-JP で検査")
    c.add_argument("feeds", nargs="+", metavar="feed",
                   help="saved GTFS Realtime snapshots (.pb), in the order they were fetched / "
                   "保存したスナップショット（取得した順）")
    c.add_argument("--feed-key", required=True, help="feed key of the static feed / 静的フィードのキー")
    c.add_argument("--static", help="the GTFS-JP feed it belongs to (zip or folder) / 対応する GTFS-JP フィード")
    c.add_argument("--fetched-at", help="when the snapshot was fetched: ISO 8601 (JST without an offset) or POSIX "
                   "seconds; one snapshot only (default: the file's modification time) / 取得した日時")
    c.add_argument("--problems-json", help="also write the problems as JSON / 問題を JSON でも書く")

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


def _summary(lang: str, count: int, problems: Problems) -> str:
    errors = len(problems.errors)
    if lang == "ja":
        return f"{count} 件のエンティティ、エラー {errors} 件、警告 {len(problems) - errors} 件"
    return f"{count} entities, {errors} errors, {len(problems) - errors} warnings"


def _write(args, problems: Problems, entities) -> tuple[int, int]:
    """Write ``entities()`` as JSON Lines to ``args.output`` or standard output: (count, status).

    Entities go to a temporary file first (next to the output, or in the temp folder for standard
    output) and are moved or copied only when the run succeeds, so a feed that cannot be read leaves no
    partial JSON Lines behind. An output that is not a regular file (/dev/null, /dev/stdout, a FIFO) is
    copied into, as standard output is: no file can be made next to it, nor moved onto it.
    """
    count = 0
    tmp = None
    status = 0
    try:
        special = bool(args.output) and os.path.exists(args.output) and not os.path.isfile(args.output)
        out_dir = os.path.dirname(os.path.abspath(args.output)) if args.output and not special else None
        fd, tmp = tempfile.mkstemp(prefix=".datamodels-gtfs-", suffix=".jsonl", dir=out_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            for entity in entities():
                stream.write(json.dumps(entity, ensure_ascii=False) + "\n")
                count += 1
        if args.output and not special:
            os.replace(tmp, args.output)
            tmp = None
        elif special:
            with open(tmp, encoding="utf-8") as f, open(args.output, "w", encoding="utf-8") as out:
                shutil.copyfileobj(f, out)
        else:
            with open(tmp, encoding="utf-8") as f:
                shutil.copyfileobj(f, sys.stdout)
            sys.stdout.flush()
        status = 1 if problems.errors else 0
    except FeedError as e:
        problems.add(e.problem)
        status = 2
    except OSError as e:
        # The output cannot be written (no such folder, no permission, disk full).
        print(f"cannot write the output: {e}", file=sys.stderr)
        status = 2
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
    return count, status


def _finish(args, problems: Problems, count: int, status: int) -> int:
    try:
        _report(problems, args.lang, args.problems_json)
    except OSError as e:
        print(f"cannot write the problems file: {e}", file=sys.stderr)
        status = 2
    print(_summary(args.lang, count, problems), file=sys.stderr)
    return status


def _static(args) -> int:
    from .ids import check_feed_key
    from .static import convert

    try:
        check_feed_key(args.feed_key)
        feed = Feed(args.feed)
    except (ValueError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 2
    problems = Problems()
    with feed:
        count, status = _write(args, problems, lambda: convert(feed, args.feed_key, args.types, args.normalized,
                                                               problems, args.strict))
    return _finish(args, problems, count, status)


def _realtime(args) -> int:
    from contextlib import nullcontext

    from .ids import check_feed_key
    from .realtime import FeedUnreadable, convert
    from .realtime.proto import ProtobufMissing

    try:
        check_feed_key(args.feed_key)
        with open(args.feed, "rb") as f:
            data = f.read()
        static = Feed(args.static) if args.static else None
    except (ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 2
    problems = Problems()
    try:
        with static if static is not None else nullcontext():
            # The feed is parsed before anything is written, so an unreadable one leaves no output.
            entities = list(convert(data, args.feed_key, static, args.types, args.normalized, problems,
                                    os.path.basename(args.feed)))
            count, status = _write(args, problems, lambda: entities)
    except (FeedUnreadable, ProtobufMissing) as e:
        print(f"{args.feed}: {e}", file=sys.stderr)
        return 2
    except FeedError as e:
        problems.add(e.problem)
        count, status = 0, 2
    return _finish(args, problems, count, status)


def _check(args) -> int:
    from contextlib import nullcontext

    from .ids import check_feed_key
    from .realtime import FeedUnreadable
    from .realtime.check import Snapshot, check, parse_time
    from .realtime.proto import ProtobufMissing

    if args.fetched_at is not None and len(args.feeds) > 1:
        print("--fetched-at is for one snapshot; with several, each file's modification time is used",
              file=sys.stderr)
        return 2
    try:
        check_feed_key(args.feed_key)
        fetched_at = parse_time(args.fetched_at) if args.fetched_at is not None else None
        static = Feed(args.static) if args.static else None
    except (ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 2

    def snapshots():  # one at a time: many snapshots would not fit in memory together
        for path in args.feeds:
            with open(path, "rb") as f:
                when = fetched_at if fetched_at is not None else int(os.fstat(f.fileno()).st_mtime)
                yield Snapshot(f.read(), when, path)  # the path as given: same file names in other folders

    problems = Problems()
    try:
        with static if static is not None else nullcontext():
            count = check(snapshots(), args.feed_key, static, problems)
    except (FeedUnreadable, ProtobufMissing, OSError) as e:
        print(e, file=sys.stderr)
        return 2
    except FeedError as e:
        problems.add(e.problem)
        return _finish(args, problems, 0, 2)
    return _finish(args, problems, count, 1 if problems.errors else 0)


def _validate(args) -> int:
    from .validate import SchemaStore, ToolError, errors

    store = SchemaStore(args.schemas)
    bad = total = 0
    try:
        stream = sys.stdin if args.input == "-" else open(args.input, encoding="utf-8")
    except OSError as e:
        print(e, file=sys.stderr)
        return 2
    try:
        with stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                total += 1
                try:
                    entity = json.loads(line)
                except json.JSONDecodeError as e:
                    entity, found = None, [f"(line): not JSON: {e}"]
                else:
                    found = errors(entity, store)
                if found:
                    bad += 1
                    eid = entity.get("id") if isinstance(entity, dict) else None
                    for msg in found:
                        print(f"{args.input}:{line_no} {eid}: {msg}", file=sys.stderr)
    except ToolError as e:
        print(e, file=sys.stderr)
        return 2
    except (UnicodeError, OSError) as e:
        print(f"{args.input}: cannot read the input: {e}", file=sys.stderr)
        return 2
    if args.lang == "ja":
        print(f"{total} 件中 {bad} 件がスキーマに合いません", file=sys.stderr)
    else:
        print(f"{bad} of {total} entities do not match their schema", file=sys.stderr)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "static":
        return _static(args)
    if args.command == "realtime":
        return _realtime(args)
    if args.command == "check":
        return _check(args)
    return _validate(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
