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

"""Install the runtime libraries the frozen application needs.

The list in ``packaging/ci/runtime-packages.txt`` names the shared libraries
that Qt, the image codecs and the input methods need from the operating
system. Some of those packages were renamed in Ubuntu 24.04 - the t64
transition moved ``libglib2.0-0`` to ``libglib2.0-0t64`` - while Ubuntu 22.04
still uses the old names.

A list with one name per line therefore only works on one release. This
script reads the list, resolves every group of alternatives against the
archive that is actually configured, and installs the result in a single
transaction. The same file therefore works on both supported releases, and a
package that disappears from an archive is reported instead of silently
skipped.

Usage::

    python packaging/ci/install_runtime_packages.py
    python packaging/ci/install_runtime_packages.py --list
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


DEFAULT_FILE = Path(__file__).resolve().parent / "runtime-packages.txt"


def parse_packages(path: Path) -> list[list[str]]:
    """Read the package list.

    Every line is one group of alternatives. A line without a ``|`` is a
    single package name; a line with one names the packages that provide
    the same library on different releases, newest first.

    A group whose first name starts with ``?`` is optional: it is
    installed when the archive offers it and skipped when it does not.
    Some libraries only exist in newer releases - ``libsharpyuv0`` arrived
    with the libwebp 1.5 in Ubuntu 24.04 - and the release that predates
    them does not need them.
    """
    groups: list[list[str]] = []
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names = [name.strip() for name in line.split("|") if name.strip()]
        if not names:
            raise ValueError(f"{path}:{number}: the line has no package name")
        groups.append(names)
    return groups


def available(name: str) -> bool:
    """Whether the configured archive offers a package."""
    result = subprocess.run(
        ["apt-cache", "show", name],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def resolve(groups: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    """Pick the first available package of every group."""
    chosen: list[str] = []
    missing: list[list[str]] = []
    for names in groups:
        for name in names:
            if name.startswith("?"):
                # An optional group is never an error: the library it names
                # only exists on the newer releases.
                name = name[1:]
                if available(name):
                    chosen.append(name)
                break
            if available(name):
                chosen.append(name)
                break
        else:
            missing.append(names)
    return chosen, missing


def install(packages: list[str]) -> int:
    """Install the packages in a single transaction."""
    if not packages:
        return 0
    command = [
        "apt-get",
        "install",
        "-y",
        "--no-install-recommends",
        *packages,
    ]
    # A CI runner is not root, a build container is. The package manager has
    # to run as root either way.
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        command = ["sudo", *command]
    print("==> Installing the runtime libraries")
    result = subprocess.run(command, check=False)
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install the runtime libraries, resolving release specific names."
    )
    parser.add_argument(
        "--packages-file",
        type=Path,
        default=DEFAULT_FILE,
        help="the package list to read (default: packaging/ci/runtime-packages.txt)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="print the resolved package names and exit without installing",
    )
    args = parser.parse_args(argv)

    if not args.packages_file.is_file():
        print(f"error: {args.packages_file} does not exist", file=sys.stderr)
        return 1

    groups = parse_packages(args.packages_file)
    chosen, missing = resolve(groups)

    for name in chosen:
        print(name)
    if missing:
        for names in missing:
            print(
                f"error: none of {', '.join(names)} is available in the archive",
                file=sys.stderr,
            )
        return 1

    if args.list:
        return 0
    return install(chosen)


if __name__ == "__main__":
    sys.exit(main())
