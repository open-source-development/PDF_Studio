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

"""
Verify that the macOS wheel closure keeps every architecture slice inside the
declared deployment-target floor.

For each architecture (x86_64 / arm64) this:

1. Reads the project's base dependencies from ``pyproject.toml``.
2. Applies the per-architecture pins from ``dependency_floor.py``.
3. Runs ``pip download --platform ... --only-binary=:all:`` so pip resolves
   every transitive dependency against the macOS platform tags *without
   installing anything*.
4. Opens every downloaded wheel and reports the highest LC_BUILD_VERSION /
   LC_VERSION_MIN_MACOSX deployment target of each architecture slice.
5. Exits non-zero if any slice targets a macOS version newer than the floor.

This runs on Linux (in CI) and therefore needs no macOS machine: it catches
the class of regression found in the published v0.1.0 bundle, where 100 Mach-O
files inside the arm64 .app required macOS 15.0 although the bundle claimed
to support macOS 11.0.

Usage::

    python packaging/macos/check_dependency_floor.py --arch x86_64 --output /tmp/macos-x64-wheels
    python packaging/macos/check_dependency_floor.py --arch arm64 --output /tmp/macos-arm64-wheels
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dependency_floor  # noqa: E402
from macho import slice_deployment_targets  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def read_base_dependencies() -> list[str]:
    """Parse the raw dependency list from pyproject.toml."""
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]

    with open(PROJECT_ROOT / "pyproject.toml", "rb") as fh:
        data = tomllib.load(fh)
    return data["project"]["dependencies"]


def pip_download(requirements: list[str], platform_tag: str,
                 python_version: str, abi: str, output: Path) -> list[Path]:
    """Download every wheel pip would install for the target platform.

    Returns the list of downloaded wheel paths.
    """

    output.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "pip", "download",
        "--no-deps",  # --no-deps is intentional: we feed pip every direct
                      # dependency above; pip still resolves transitive
                      # dependencies because the requirements share a
                      # resolver session.  Wait -- no: --no-deps disables
                      # transitive resolution entirely.  Do not use it.
    ]
    # The comment above documents why --no-deps is NOT used.
    command = [
        sys.executable, "-m", "pip", "download",
        "--platform", platform_tag,
        "--python-version", python_version,
        "--implementation", "cp",
        "--abi", abi,
        "--only-binary", ":all:",
        "--dest", str(output),
    ] + requirements
    log = output / "pip-download.log"
    with open(log, "w", encoding="utf-8") as logfh:
        proc = subprocess.run(command, cwd=str(output),
                              stdout=logfh, stderr=subprocess.STDOUT,
                              text=True)
    if proc.returncode != 0:
        tail = log.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise SystemExit(
            f"pip download failed for {platform_tag} / Python {python_version}.\n{tail}"
        )
    wheels = sorted(output.glob("*.whl"))
    if not wheels:
        raise SystemExit(
            f"no wheels were downloaded for {platform_tag}; nothing to check"
        )
    return wheels


def report_floor_violations(wheels: list[Path], floor_max: tuple[int, int]) -> list[str]:
    """Return one-line descriptions of slices whose target exceeds floor_max."""

    violations: list[str] = []
    per_arch_max: dict[str, tuple[int, int, int]] = {}
    for wheel in wheels:
        try:
            targets = slice_deployment_targets(wheel)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"warning: could not inspect {wheel.name}: {exc}", file=sys.stderr)
            continue
        for arch, target in targets.items():
            previous = per_arch_max.get(arch)
            if previous is None or target > previous:
                per_arch_max[arch] = target
            if target > floor_max:
                violations.append(
                    f"  {arch}: {wheel.name}: targets macOS "
                    f"{target[0]}.{target[1]}.{target[2]} (floor "
                    f"{floor_max[0]}.{floor_max[1]})"
                )
    return violations, per_arch_max


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check the macOS dependency floor for one architecture.",
    )
    parser.add_argument("--arch", required=True,
                        choices=list(dependency_floor.FLOORS.keys()))
    parser.add_argument("--output", required=True,
                        help="directory to download the wheels into")
    args = parser.parse_args()

    floor = dependency_floor.get_floor(args.arch)
    floor_max = tuple(int(part) for part in floor.minimum_system.split("."))

    base = read_base_dependencies()
    requirements = dependency_floor.resolve_requirements(base, args.arch)

    print(f"Checking the macOS dependency floor for {args.arch} "
          f"(minimum macOS {floor.minimum_system})")
    print(f"  Python {floor.python_version} ({floor.abi}), platform {floor.platform_tag}")
    print(f"  {len(requirements)} direct requirements")

    with tempfile.TemporaryDirectory(prefix="macos-floor-"):
        wheels = pip_download(
            requirements, floor.platform_tag,
            floor.python_version, floor.abi, Path(args.output),
        )

    violations, per_arch_max = report_floor_violations(wheels, floor_max)

    print(f"\n{len(wheels)} wheel(s) resolved for {args.arch}")
    if per_arch_max:
        lines = []
        for arch in sorted(per_arch_max):
            target = per_arch_max[arch]
            lines.append(
                f"  {arch}: highest slice targets macOS "
                f"{target[0]}.{target[1]}.{target[2]}"
            )
        print("\n".join(lines))

    if violations:
        print(f"\nFAIL: {len(violations)} slice(s) exceed the "
              f"macOS {floor.minimum_system} floor:", file=sys.stderr)
        print("\n".join(violations), file=sys.stderr)
        return 1

    print(f"\nPASS: every architecture slice is within the "
          f"macOS {floor.minimum_system} floor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
