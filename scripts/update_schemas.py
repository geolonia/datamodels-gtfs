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

from datamodels_gtfs.static import TYPES  # noqa: E402
from datamodels_gtfs.validate import SCHEMA_URL  # noqa: E402

DEST = ROOT / "tests" / "schemas" / "transit"


def fetch(entity_type: str) -> dict:
    req = urllib.request.Request(SCHEMA_URL.format(type=entity_type), headers={"User-Agent": "datamodels-gtfs"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.load(resp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    for t in TYPES:
        try:
            published = fetch(t)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"cannot read the schema of {t} from datamodels.jp: {e}", file=sys.stderr)
            return 2
        path = DEST / t / "v1.json"
        if args.check:
            local = json.loads(path.read_text("utf-8")) if path.exists() else None
            if local != published:
                stale.append(t)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(published, ensure_ascii=False, indent=2) + "\n", "utf-8")
    if stale:
        print(f"out of date: {', '.join(stale)}; run python scripts/update_schemas.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
