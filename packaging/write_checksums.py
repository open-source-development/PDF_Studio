#!/usr/bin/env python3

# PDF Studio - a local-first desktop PDF workspace.
#
# Copyright (C) 2026 Sandeep Lohani
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Write dist/SHA256SUMS for every installer that is present.

The checksum file has to be regenerated whenever an installer is rebuilt.
A stale SHA256SUMS file is worse than no checksum file at all, because it
makes a perfectly good download look tampered with.

The script is written in Python rather than shell so that the Linux, macOS
and Windows build scripts can all call it.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

# The unversioned aliases and the versioned files are both listed, so a user
# can verify whichever name they downloaded.
PATTERNS = (
    "pdfstudio.deb",
    "pdfstudio_*.deb",
    "pdfstudio.msi",
    "pdfstudio_*.msi",
    "pdfstudio.dmg",
    "pdfstudio_*.dmg",
    "pdfstudio.pkg",
    "pdfstudio_*.pkg",
    "pdfstudio.tar.xz",
    "pdfstudio_*.tar.xz",
    "pdfstudio.tar.gz",
    "pdfstudio_*.tar.gz",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def collect(dist: Path) -> list[Path]:
    """Return every installer in *dist*, sorted by name."""

    found: list[Path] = []
    seen: set[str] = set()
    for pattern in PATTERNS:
        for artifact in sorted(dist.glob(pattern)):
            if not artifact.is_file():
                continue
            if artifact.name in seen:
                continue
            seen.add(artifact.name)
            found.append(artifact)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write dist/SHA256SUMS.")
    parser.add_argument("--dist", type=Path, default=DIST)
    args = parser.parse_args(argv)

    dist = args.dist.resolve()
    if not dist.is_dir():
        print(f"error: {dist} does not exist", file=sys.stderr)
        return 1

    artifacts = collect(dist)
    if not artifacts:
        print(f"error: no installers were found in {dist}", file=sys.stderr)
        return 1

    lines = [f"{sha256(path)}  {path.name}" for path in artifacts]
    (dist / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {dist / 'SHA256SUMS'} with {len(artifacts)} artifact(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
