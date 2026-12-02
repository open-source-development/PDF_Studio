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
The macOS dependency floor specification.

This module is the single source of truth for the minimum macOS versions that
each architecture's bundle claims to support, the Python versions used to build
them, and the pinned package versions that keep every wheel's deployment target
within that floor.

The goal is to ship an x86_64 bundle that loads on macOS 10.15 (Catalina) and
an arm64 bundle that loads on macOS 11.0 (Big Sur).  PySide6 6.4.3 is the
last release whose x86_64 slice targets macOS 10.14; PySide6 6.7.3 targets
macOS 11.0 on arm64 and is compatible with Python 3.11.

The floor check (``check_dependency_floor.py``) runs on Linux in CI and
verifies that the full wheel closure for each architecture resolves without any
Mach-O slice exceeding the declared floor.  This catches regressions before
the macOS build jobs run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

# The floor specification for each architecture.  All version strings are
# the exact requirement to pass to pip (``==X.Y.Z``).  The Python version
# is the *minor* version (e.g. ``3.11``) and the ABI tag is the corresponding
# CPython ABI (``cp311``).
FLOORS: dict[str, "ArchFloor"] = {}


@dataclass(frozen=True)
class ArchFloor:
    """All constraints for one macOS architecture."""

    # The architecture name: "x86_64" or "arm64"
    arch: str
    # The minimum macOS version the bundle claims to support.
    minimum_system: str
    # The pip platform tag to resolve wheels for.
    platform_tag: str
    # The Python minor version to use (e.g. "3.11").
    python_version: str
    # The CPython ABI tag (e.g. "cp311").
    abi: str
    # Pinned versions that override the project's default dependencies.
    overrides: Mapping[str, str]


# ---------------------------------------------------------------------------
# x86_64 – Intel Macs, minimum macOS 10.15 (Catalina)
# ---------------------------------------------------------------------------
# Python 3.11 is required because PySide6-Essentials 6.4.3 declares
# requires-python="<3.12,>=3.7".  The official Python 3.11 macOS installer
# targets macOS 10.9, so the bundled interpreter also loads on Catalina.
FLOORS["x86_64"] = ArchFloor(
    arch="x86_64",
    minimum_system="10.15",
    platform_tag="macosx_10_15_x86_64",
    python_version="3.11",
    abi="cp311",
    overrides={
        # PySide6 6.4.3 ships a universal2 wheel whose x86_64 slice targets
        # macOS 10.14 (verified by check_dependency_floor.py).  6.5.x+ need 11.0.
        "PySide6-Essentials": "6.4.3",
        "shiboken6": "6.4.3",
        # onnxruntime 1.16.3 is the last with a macosx_10_15_x86_64 wheel.
        "onnxruntime": "1.16.3",
        # opencv-python 4.6.0.66 is the last with a macosx_10_15_x86_64 wheel.
        "opencv-python": "4.6.0.66",
        # numpy 1.26.4 has macosx_10_9_x86_64 wheels.
        "numpy": "1.26.4",
        # shapely 2.0.7 has macosx_10_9_x86_64 wheels.
        "shapely": "2.0.7",
        # lxml 5.3.0 has macosx_10_9_universal2 wheels (x86_64 slice 10.9).
        "lxml": "5.3.0",
        # PyYAML 6.0.2 has macosx_10_9_x86_64 wheels.
        "PyYAML": "6.0.2",
        # Pillow 11.3.0 has macosx_10_10_x86_64 wheels.
        "Pillow": "11.3.0",
        # PyMuPDF 1.26.7 is the last 1.26.x with macosx_10_9_x86_64 wheels.
        # pdf2docx>=0.5.13 requires PyMuPDF>=1.26.7.
        "PyMuPDF": "1.26.7",
        # fonttools is pure Python but we pin for reproducibility.
        "fonttools": "4.55.3",
    },
)


# ---------------------------------------------------------------------------
# arm64 – Apple Silicon Macs, minimum macOS 11.0 (Big Sur)
# ---------------------------------------------------------------------------
# Python 3.11 is used for consistency with the x86_64 build.  The official
# Python 3.11 universal2 installer has an arm64 slice that targets macOS 11.0.
FLOORS["arm64"] = ArchFloor(
    arch="arm64",
    minimum_system="11.0",
    platform_tag="macosx_11_0_arm64",
    python_version="3.11",
    abi="cp311",
    overrides={
        # PySide6 6.7.3 ships macosx_11_0_universal2; arm64 slice targets 11.0.
        "PySide6-Essentials": "6.7.3",
        "shiboken6": "6.7.3",
        # onnxruntime 1.19.2 has cp311 macosx_11_0_universal2 wheels.
        "onnxruntime": "1.19.2",
        # opencv-python 4.10.0.84 has macosx_11_0_arm64 wheels (actual minos 11.0).
        "opencv-python": "4.10.0.84",
        "numpy": "1.26.4",
        "shapely": "2.0.7",
        "lxml": "5.3.0",
        "PyYAML": "6.0.2",
        "Pillow": "11.3.0",
        # PyMuPDF 1.26.7 satisfies pdf2docx>=0.5.13 and keeps macosx_11_0_arm64.
        "PyMuPDF": "1.26.7",
        "fonttools": "4.55.3",
    },
)


def get_floor(arch: str) -> ArchFloor:
    """Return the floor specification for *arch*."""
    try:
        return FLOORS[arch]
    except KeyError:
        raise ValueError(f"unknown architecture: {arch!r}; use x86_64 or arm64")


def resolve_requirements(base_dependencies: list[str], arch: str) -> list[str]:
    """
    Apply the per-architecture overrides to the project's base dependency list.

    Returns a list of ``name==version`` strings suitable for ``pip install``.
    The base dependencies are expected to be the raw ``project.dependencies``
    entries (e.g. ``PySide6-Essentials==6.10.3``).  The overrides replace the
    pinned version for the listed packages; all other dependencies are kept
    as-is.  Overrides for packages that do *not* appear in the base list
    (transitive-only dependencies like numpy, onnxruntime, opencv-python)
    are appended so the resolver sees the pin.
    """
    floor = get_floor(arch)
    overrides = dict(floor.overrides)
    result: list[str] = []
    seen: set[str] = set()

    def normalize(name: str) -> str:
        name = name.split("[")[0]
        for spec in ("==", ">=", "<=", ">", "<", "~=", "!="):
            if spec in name:
                name = name.split(spec)[0]
                break
        return name.strip()

    for dep in base_dependencies:
        name = normalize(dep)
        if name in overrides:
            result.append(f"{name}=={overrides[name]}")
        else:
            result.append(dep)
        seen.add(name)

    # Add transitive-only overrides that are not already covered by base deps.
    for name, version in overrides.items():
        if name not in seen:
            result.append(f"{name}=={version}")

    return result


def iter_archs() -> list[str]:
    """Return the list of supported architectures."""
    return list(FLOORS.keys())


def read_base_dependencies() -> list[str]:
    """Parse the raw dependency list from pyproject.toml."""
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]

    from pathlib import Path

    project_root = Path(__file__).resolve().parents[2]
    with open(project_root / "pyproject.toml", "rb") as fh:
        data = tomllib.load(fh)
    return data["project"]["dependencies"]


if __name__ == "__main__":
    import json
    import sys

    # Allow: python -m packaging.macos.dependency_floor x86_64
    # to pretty-print the floor for one arch, or no args for all.
    if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        arch = sys.argv[1]
        floor = get_floor(arch)
        print(json.dumps({
            "arch": floor.arch,
            "minimum_system": floor.minimum_system,
            "platform_tag": floor.platform_tag,
            "python_version": floor.python_version,
            "abi": floor.abi,
            "overrides": floor.overrides,
        }, indent=2))
    elif len(sys.argv) > 1 and sys.argv[1] == "--python-version":
        arch = sys.argv[2]
        floor = get_floor(arch)
        print(floor.python_version)
    elif len(sys.argv) > 1 and sys.argv[1] == "--minimum-system":
        arch = sys.argv[2]
        floor = get_floor(arch)
        print(floor.minimum_system)
    else:
        print(json.dumps({k: {
            "minimum_system": v.minimum_system,
            "platform_tag": v.platform_tag,
            "python_version": v.python_version,
            "abi": v.abi,
            "overrides": v.overrides,
        } for k, v in FLOORS.items()}, indent=2))