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

"""Regenerate the legal documents from the canonical text in the package.

The application, the repository documentation and the shipped installers must
all show the same wording, so the text lives in ``src/pdf_studio/legal/`` and
the Markdown files under ``docs/`` are generated from it.

Usage::

    python scripts/render_legal_docs.py           # write the files
    python scripts/render_legal_docs.py --check   # fail if they are stale

``tests/test_legal.py`` runs the check, so a forgotten regeneration fails the
test suite instead of shipping two different versions of the terms.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from pdf_studio import __version__  # noqa: E402
from pdf_studio.legal.inventory import INVENTORY, REVIEWED_ON  # noqa: E402
from pdf_studio.legal.texts import (  # noqa: E402
    LICENSING,
    PRIVACY,
    TERMS,
    THIRD_PARTY_NOTICES,
)

DOCS = ROOT / "docs"


def _inventory_markdown() -> str:
    """Render the dependency inventory as Markdown."""

    lines = [
        "# PDF Studio - Third-Party Inventory",
        "",
        f"- **Last reviewed:** {REVIEWED_ON}",
        f"- **Applies to:** PDF Studio {__version__} and later",
        "- **Developer:** Sandeep Lohani",
        "",
        "Every third-party component the application ships or depends on, with "
        "the version that was reviewed, the licence, and the obligation that "
        "licence creates. This file is generated from "
        "`src/pdf_studio/legal/inventory.py`; edit that file and run "
        "`python scripts/render_legal_docs.py`.",
        "",
        "## Summary",
        "",
        f"- **Components inventoried:** {len(INVENTORY)}",
        f"- **Shipped with the application:** "
        f"{sum(1 for item in INVENTORY if item.shipped)}",
        f"- **Build-time or development only:** "
        f"{sum(1 for item in INVENTORY if not item.shipped)}",
        "",
        "The one component that decided how the application may be released is "
        "**PyMuPDF**, which is AGPL-3.0 or Artifex Commercial dual licensed. "
        "PDF Studio uses the AGPL-3.0 option and is therefore itself released "
        "under AGPL-3.0. See `docs/LICENSING.md` section 2.",
        "",
    ]

    current_group = None
    for item in INVENTORY:
        group = "Shipped with the application" if item.shipped else (
            "Build-time or development only"
        )
        if group != current_group:
            current_group = group
            lines.extend([f"## {group}", ""])

        lines.extend(
            [
                f"### {item.name}",
                "",
                f"- **Version reviewed:** {item.version}",
                f"- **Licence:** {item.license}",
                f"- **Role:** {item.role}",
                f"- **Project:** {item.project}",
                f"- **Status:** {item.status}",
                f"- **Obligation:** {item.obligation}",
                "",
            ]
        )

    lines.extend(
        [
            "## Adding a dependency",
            "",
            "Before a dependency is added, read `docs/LICENSING.md` section 12: "
            "record it in `src/pdf_studio/legal/inventory.py`, read the licence "
            "in full, decide whether it is copyleft, decide whether it is "
            "shipped or optional and linked statically or dynamically, and "
            "confirm that copyleft or restricted terms are compatible with the "
            "release. Then regenerate this file and the notices.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def _targets() -> dict[Path, str]:
    """Return every generated file and the content it should hold."""

    return {
        DOCS / "TERMS.md": TERMS.strip() + "\n",
        DOCS / "PRIVACY.md": PRIVACY.strip() + "\n",
        DOCS / "LICENSING.md": LICENSING.strip() + "\n",
        DOCS / "THIRD_PARTY_INVENTORY.md": _inventory_markdown(),
        ROOT / "THIRD_PARTY_NOTICES": THIRD_PARTY_NOTICES.strip() + "\n",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not write; exit non-zero if a file is missing or stale",
    )
    args = parser.parse_args(argv)

    stale: list[str] = []
    for path, content in _targets().items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current == content:
            continue
        stale.append(str(path.relative_to(ROOT)))
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")

    if args.check and stale:
        print("Legal documents are out of date:", file=sys.stderr)
        for name in stale:
            print(f"  {name}", file=sys.stderr)
        print(
            "Run: python scripts/render_legal_docs.py",
            file=sys.stderr,
        )
        return 1

    if not stale:
        print("Legal documents are up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
