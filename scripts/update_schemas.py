"""Refresh tests/schemas from datamodels.jp, or check that they are current (--check).

    python scripts/update_schemas.py          # download every schema the converters use
    python scripts/update_schemas.py --check  # exit 1 if a copy differs from the published one
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from datamodels_gtfs.realtime import TYPES as REALTIME_TYPES  # noqa: E402
from datamodels_gtfs.static import TYPES as STATIC_TYPES  # noqa: E402
from datamodels_gtfs.validate import BASE_URL, REF_PATH, SCHEMA_PATH  # noqa: E402

DEST = ROOT / "tests" / "schemas"


def fetch(path: str) -> dict:
    req = urllib.request.Request(BASE_URL + path, headers={"User-Agent": "datamodels-gtfs"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.load(resp)


def refs(node) -> set[str]:
    """The paths of the catalog documents that ``node`` refers to with ``$ref``."""
    found = set()
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith(BASE_URL):
            path = ref[len(BASE_URL):].split("#")[0]
            if not REF_PATH.fullmatch(path) or ".." in path.split("/"):
                raise SystemExit(f"refusing to copy {ref}: not a catalog schema path")
            found.add(path)
        for value in node.values():
            found |= refs(value)
    elif isinstance(node, list):
        for value in node:
            found |= refs(value)
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    todo = [SCHEMA_PATH.format(type=t) for t in (*STATIC_TYPES, *REALTIME_TYPES)]
    done: set[str] = set()
    while todo:
        name = todo.pop(0)
        if name in done:
            continue
        done.add(name)
        try:
            published = fetch(name)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"cannot read {BASE_URL + name}: {e}", file=sys.stderr)
            return 2
        todo.extend(sorted(refs(published) - done))
        path = DEST / name
        if args.check:
            local = json.loads(path.read_text("utf-8")) if path.exists() else None
            if local != published:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(published, ensure_ascii=False, indent=2) + "\n", "utf-8")
    if stale:
        print(f"out of date: {', '.join(stale)}; run python scripts/update_schemas.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
