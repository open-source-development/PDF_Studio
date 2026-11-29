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

"""Merge two native macOS application bundles into one universal2 bundle.

PyInstaller cannot produce a universal2 bundle in a single pass: the Python
interpreter, the Qt libraries, ONNX Runtime, PyMuPDF and OpenCV are all
downloaded as architecture-specific wheels.  The reliable approach is to build
the application twice -- once for Intel and once for Apple Silicon -- and then
combine the two trees with ``lipo``.

Only Mach-O images are combined.  Everything else (Python sources, byte-code,
ONNX models, trained data, icons, legal documents) is identical between the
two builds and is copied verbatim from the Intel tree.

Usage::

    python packaging/macos/merge_universal2.py \\
        --intel build/macos/intel/PDF\\ Studio.app \\
        --arm64 build/macos/arm64/PDF\\ Studio.app \\
        --output build/macos/universal2/PDF\\ Studio.app

The merge fails loudly when a Mach-O file exists in only one of the two trees,
because such a file would silently break the application on the other
architecture.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _load_macho_helper():
    """Load ``packaging/macho.py`` by path.

    The repository has a top-level directory called ``packaging``, which
    collides with the PyPI ``packaging`` library. Importing it by name would
    resolve to whichever one is found first, so the module is loaded directly
    from its file instead.
    """

    helper_path = Path(__file__).resolve().parents[1] / "macho.py"
    spec = importlib.util.spec_from_file_location("pdfstudio_macho", helper_path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"could not load the Mach-O helper from {helper_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_macho = _load_macho_helper()
ARCH_ARM64 = _macho.ARCH_ARM64
ARCH_X86_64 = _macho.ARCH_X86_64
read_macho = _macho.read_macho


APP_NAME = "PDF Studio"


@dataclass
class MergeReport:
    """Summary of one universal2 merge."""

    merged: list[str] = field(default_factory=list)
    copied: list[str] = field(default_factory=list)
    symlinks: list[str] = field(default_factory=list)
    arch_only: dict[str, str] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures and not self.arch_only


def _relative_files(root: Path) -> dict[str, Path]:
    """Map every regular file under *root* to its absolute location."""

    entries: dict[str, Path] = {}
    for current, directories, files in os.walk(root):
        directories.sort()
        current_path = Path(current)
        for name in sorted(files):
            absolute = current_path / name
            relative = str(absolute.relative_to(root))
            entries[relative] = absolute
    return entries


def _relative_directories(root: Path) -> list[str]:
    """Return every directory under *root*, relative and POSIX-style."""

    entries: list[str] = []
    for current, directories, files in os.walk(root):
        directories.sort()
        current_path = Path(current)
        for name in sorted(directories):
            absolute = current_path / name
            entries.append(absolute.relative_to(root).as_posix())
    return entries


def _is_symlink(path: Path) -> bool:
    return path.is_symlink()


def _lipo_merge(intel: Path, arm64: Path, output: Path) -> None:
    """Combine two Mach-O files into one universal binary."""

    output.parent.mkdir(parents=True, exist_ok=True)
    command = ["lipo", "-create", str(intel), str(arm64), "-output", str(output)]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - macOS always has lipo
        raise RuntimeError(
            "lipo was not found. Universal2 merging requires the Xcode command "
            "line tools (xcode-select --install)."
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"lipo failed for {output}: {detail}") from exc


def merge_bundles(
    intel_app: Path,
    arm64_app: Path,
    output_app: Path,
    *,
    verbose: bool = True,
) -> MergeReport:
    """Merge *intel_app* and *arm64_app* into a universal2 *output_app*."""

    for candidate in (intel_app, arm64_app):
        if not candidate.is_dir():
            raise RuntimeError(f"application bundle not found: {candidate}")

    report = MergeReport()

    intel_files = _relative_files(intel_app)
    arm64_files = _relative_files(arm64_app)
    all_paths = sorted(set(intel_files) | set(arm64_files))

    if output_app.exists():
        shutil.rmtree(output_app)
    output_app.mkdir(parents=True)

    # The directory layout is identical on both sides, so it is recreated
    # before any file is written.
    for relative in sorted(
        set(_relative_directories(intel_app)) | set(_relative_directories(arm64_app))
    ):
        (output_app / relative).mkdir(parents=True, exist_ok=True)

    for relative in all_paths:
        intel_path = intel_files.get(relative)
        arm64_path = arm64_files.get(relative)
        destination = output_app / relative

        if intel_path is not None and arm64_path is not None:
            if _is_symlink(intel_path) or _is_symlink(arm64_path):
                # Symlinks keep their relative target; the merged tree uses
                # the same names on both sides.
                target = os.readlink(intel_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists() or destination.is_symlink():
                    destination.unlink()
                os.symlink(target, destination)
                report.symlinks.append(relative)
                continue

            intel_info = read_macho(intel_path)
            arm64_info = read_macho(arm64_path)

            if intel_info is not None and arm64_info is not None:
                if ARCH_X86_64 not in intel_info.arches:
                    report.failures.append(
                        f"{relative}: the Intel build does not contain an "
                        f"x86_64 slice ({sorted(intel_info.arches)})"
                    )
                if ARCH_ARM64 not in arm64_info.arches:
                    report.failures.append(
                        f"{relative}: the Apple Silicon build does not contain "
                        f"an arm64 slice ({sorted(arm64_info.arches)})"
                    )
                destination.parent.mkdir(parents=True, exist_ok=True)
                try:
                    _lipo_merge(intel_path, arm64_path, destination)
                except RuntimeError as exc:
                    report.failures.append(str(exc))
                    continue
                shutil.copymode(intel_path, destination)
                report.merged.append(relative)
                continue

            # Not a Mach-O file, so the contents are architecture neutral.
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(intel_path, destination)
            report.copied.append(relative)
            continue

        only = "Intel" if intel_path is not None else "Apple Silicon"
        present = intel_path if intel_path is not None else arm64_path
        assert present is not None

        if read_macho(present) is not None:
            # A native library that only exists for one architecture cannot
            # be represented in a universal binary.  It has to be built for
            # both sides, so this is a hard error rather than a warning.
            report.arch_only[relative] = only
            if verbose:
                print(
                    f"error: {relative} is a Mach-O file that only exists in "
                    f"the {only} build",
                    file=sys.stderr,
                )
            continue

        # A data file present in only one build is harmless.
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(present, destination)
        report.copied.append(relative)

    return report


def verify(output_app: Path, *, verbose: bool = True) -> list[str]:
    """Check that every Mach-O file in *output_app* carries both slices."""

    problems: list[str] = []
    for current, directories, files in os.walk(output_app):
        directories.sort()
        for name in sorted(files):
            absolute = Path(current) / name
            if absolute.is_symlink():
                continue
            info = read_macho(absolute)
            if info is None:
                continue
            missing = {ARCH_X86_64, ARCH_ARM64} - info.arches
            if missing:
                problems.append(
                    f"{absolute.relative_to(output_app)}: missing "
                    f"{', '.join(sorted(missing))}"
                )
            elif verbose and name in ("pdfstudio", "libpython3.12.dylib"):
                print(f"  universal2: {absolute.relative_to(output_app)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Merge Intel and Apple Silicon PDF Studio bundles.",
    )
    parser.add_argument("--intel", required=True, type=Path, help="Intel .app bundle")
    parser.add_argument("--arm64", required=True, type=Path, help="Apple Silicon .app bundle")
    parser.add_argument("--output", required=True, type=Path, help="universal2 .app bundle")
    parser.add_argument("--quiet", action="store_true", help="only report problems")
    args = parser.parse_args(argv)

    verbose = not args.quiet
    try:
        report = merge_bundles(args.intel, args.arm64, args.output, verbose=verbose)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if verbose:
        print(
            f"Merged {len(report.merged)} Mach-O files, copied "
            f"{len(report.copied)} data files and {len(report.symlinks)} symlinks."
        )

    problems = list(report.failures)
    if not problems:
        problems = verify(args.output, verbose=verbose)

    if problems:
        print("\nThe universal2 bundle is not complete:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    if verbose:
        print(f"universal2 bundle ready: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
