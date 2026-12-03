"""Vendor gtfs-realtime.proto from google/transit and rebuild its serialized descriptor.

    uv run python scripts/update_proto.py [COMMIT]

Downloads gtfs-realtime/proto/gtfs-realtime.proto at COMMIT (default: the pinned one below) into
src/datamodels_gtfs/realtime/ and writes gtfs-realtime.desc next to it with protoc from grpcio-tools
(run through uvx, so it is not a dependency of the project). Review the diff of the .proto before
committing: a new field or enum value may need a change in the converters and the catalog (#375 D17).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

# google/transit commit of the vendored file (2026-08-17).
COMMIT = "474750a163088673df718838d4a1bb093391f9af"
URL = "https://raw.githubusercontent.com/google/transit/{commit}/gtfs-realtime/proto/gtfs-realtime.proto"
HERE = Path(__file__).resolve().parent.parent / "src" / "datamodels_gtfs" / "realtime"


def main() -> int:
    commit = sys.argv[1] if len(sys.argv) > 1 else COMMIT
    with urllib.request.urlopen(URL.format(commit=commit), timeout=30) as response:  # noqa: S310 - fixed host
        proto = response.read()
    # Build in a temporary folder and replace both files only when protoc succeeds, so the .desc the
    # converters read never goes out of step with the .proto in the repository.
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "gtfs-realtime.proto").write_bytes(proto)
        subprocess.run(["uvx", "--from", "grpcio-tools", "python", "-m", "grpc_tools.protoc", "-I.",
                        "--descriptor_set_out=gtfs-realtime.desc", "gtfs-realtime.proto"], cwd=tmp, check=True)
        for name in ("gtfs-realtime.proto", "gtfs-realtime.desc"):
            shutil.copyfile(Path(tmp) / name, HERE / name)
    print(f"gtfs-realtime.proto at {commit} and gtfs-realtime.desc written to {HERE}")
    if commit != COMMIT:
        print("update COMMIT in scripts/update_proto.py too")
    return 0

if __name__ == "__main__":
    sys.exit(main())
