#!/usr/bin/env python3
"""Add the AGPL-3.0 header to every source file in the repository.

Run once, then review the diff:

    .venv/bin/python scripts/apply_license_headers.py            # write
    .venv/bin/python scripts/apply_license_headers.py --check    # verify
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PY_HEADER = '''\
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
'''

SH_HEADER = '''\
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
'''

XML_HEADER = '''\
<!--
  PDF Studio - a local-first desktop PDF workspace.

  Copyright (C) 2026 Sandeep Lohani

  This program is free software: you can redistribute it and/or modify
  it under the terms of the GNU Affero General Public License as published by
  the Free Software Foundation, either version 3 of the License, or
  (at your option) any later version.

  This program is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU Affero General Public License for more details.

  You should have received a copy of the GNU Affero General Public License
  along with this program.  If not, see <https://www.gnu.org/licenses/>.
-->
'''

BAT_HEADER = '''\
@rem PDF Studio - a local-first desktop PDF workspace.
@rem
@rem Copyright (C) 2026 Sandeep Lohani
@rem
@rem This program is free software: you can redistribute it and/or modify
@rem it under the terms of the GNU Affero General Public License as published by
@rem the Free Software Foundation, either version 3 of the License, or
@rem (at your option) any later version.
@rem
@rem This program is distributed in the hope that it will be useful,
@rem but WITHOUT ANY WARRANTY; without even the implied warranty of
@rem MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
@rem GNU Affero General Public License for more details.
@rem
@rem You should have received a copy of the GNU Affero General Public License
@rem along with this program.  If not, see <https://www.gnu.org/licenses/>.
'''

MARKER = "GNU Affero General Public License"

IGNORED_DIRECTORIES = {".git", ".venv", "dist", "build", "__pycache__"}

TARGETS: dict[str, str] = {
    ".py": PY_HEADER,
    ".sh": SH_HEADER,
    ".yml": SH_HEADER,
    ".yaml": SH_HEADER,
    ".spec": SH_HEADER,
    ".ps1": SH_HEADER,
    ".toml": SH_HEADER,
    ".desktop": SH_HEADER,
    ".wxs": XML_HEADER,
    ".bat": BAT_HEADER,
}


def _is_excluded(path: Path) -> bool:
    """Decide whether a file is outside the published tree.

    A virtual environment is not part of the project, so the licence header
    script must never touch one. The names are matched as a prefix because the
    repository keeps a separate environment per target platform
    (`.venv-windows`, `.venv-macos-arm64`, and so on), and writing into the
    wrong one would corrupt an unrelated build.
    """
    return any(
        part in IGNORED_DIRECTORIES or part.startswith(".venv")
        for part in path.parts
    )


def _candidates() -> list[Path]:
    paths: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if _is_excluded(path):
            continue
        if path.suffix.lower() not in TARGETS:
            continue
        if path.resolve() == Path(__file__).resolve():
            continue
        paths.append(path)
    return sorted(paths)


def _apply(path: Path, header: str) -> str:
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return text
    lines = text.splitlines(keepends=True)
    body = text
    prefix = ""
    if lines and lines[0].startswith("#!"):
        prefix = lines[0]
        body = "".join(lines[1:])
    if not body.strip():
        return text
    body = body.lstrip("\n")

    if "<?xml" in body:
        body = _apply_xml(body, header)
    elif prefix:
        return f"{prefix}\n{header}\n{body}"
    else:
        return f"{header}\n{body}"
    return f"{prefix}\n{body}" if prefix else body


def _apply_xml(body: str, header: str) -> str:
    """Put the licence comment into an XML document without breaking it.

    An XML declaration has to be the very first thing in the document. A
    parser rejects a document that opens with a comment and carries the
    declaration further down, so the declaration is moved to the top and the
    comment is placed behind it.
    """
    start = body.find("<?xml")
    end = body.find("?>", start)
    if end < 0:
        return f"{header}\n{body}"
    end += 2
    declaration = body[start:end]
    before = body[:start].strip("\n")
    after = body[end:].lstrip("\n")
    result = f"{declaration}\n\n{header}"
    if before:
        result += f"\n{before}"
    if after:
        result += f"\n{after}"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only report")
    args = parser.parse_args(argv)

    stale: list[str] = []
    for path in _candidates():
        header = TARGETS[path.suffix.lower()]
        current = path.read_text(encoding="utf-8")
        updated = _apply(path, header)
        if updated == current:
            continue
        stale.append(str(path.relative_to(ROOT)))
        if not args.check:
            path.write_text(updated, encoding="utf-8")

    if args.check and stale:
        print("Files without the licence header:", file=sys.stderr)
        for name in stale:
            print(f"  {name}", file=sys.stderr)
        return 1
    print(f"{len(stale)} file(s) {'need the header' if args.check else 'updated'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
