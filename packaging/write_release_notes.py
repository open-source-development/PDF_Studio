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

"""Write dist/RELEASE.txt from the installers that are actually present.

The release notes have to describe the files a user can download, so they are
generated from the contents of ``dist/`` instead of being maintained by hand.
A hand-maintained file drifts: it keeps listing installers that were renamed
or removed and stays silent about new ones.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def _read_version() -> str:
    """Return the project version from pyproject.toml.

    The release notes name the exact files a user can download, and those
    names carry the version. Reading the version from the project metadata
    keeps the notes correct when the version is bumped, instead of leaving
    them to describe files that were never built.
    """

    pyproject = ROOT / "pyproject.toml"
    try:
        text = pyproject.read_text(encoding="utf-8")
    except OSError:
        return "0.0.0"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("version"):
            _, _, value = stripped.partition("=")
            value = value.strip().strip('"').strip("'")
            if value:
                return value
    return "0.0.0"


VERSION = _read_version()

# The file names in the tables below carry the version, so they are written
# with a placeholder and filled in when the notes are built.
PLATFORMS = (
    (
        "Linux (Ubuntu/Debian x86_64)",
        ("pdfstudio_{version}_amd64.deb", "pdfstudio.deb"),
        "sudo apt install ./pdfstudio.deb",
        "Python, Qt, PyMuPDF, ONNX Runtime, RapidOCR and a Tesseract OCR "
        "runtime with English language data are bundled. Tesseract and "
        "LibreOffice are optional; neither is required.",
    ),
    (
        "Linux (portable archive, no package manager needed)",
        (
            "pdfstudio_{version}_amd64.tar.xz",
            "pdfstudio.tar.xz",
            "pdfstudio_{version}_amd64.tar.gz",
            "pdfstudio.tar.gz",
        ),
        "tar -xJf pdfstudio.tar.xz && ./pdfstudio/run.sh",
        "The same bundle without a package manager, for a machine that does "
        "not allow packages to be installed. It carries every library as "
        "well. The .tar.gz is the same bundle compressed with GZIP, for a "
        "machine whose XZ decompressor is not installed; unpack it with "
        "'tar -xzf pdfstudio.tar.gz && ./pdfstudio/run.sh'.",
    ),
    (
        "Windows (x64)",
        ("pdfstudio_{version}_x64.msi", "pdfstudio.msi"),
        "double-click pdfstudio.msi (or: msiexec /i pdfstudio.msi)",
        "Python, Qt, PyMuPDF, ONNX Runtime, RapidOCR, a Tesseract OCR runtime "
        "and the MSVC C++ runtime are bundled. No Visual C++ redistributable "
        "is required.",
    ),
    (
        "macOS (Apple Silicon, arm64)",
        ("pdfstudio_{version}_arm64.dmg", "pdfstudio_{version}_arm64.pkg"),
        "open pdfstudio_{version}_arm64.dmg, or install the .pkg with "
        'installer -pkg pdfstudio_{version}_arm64.pkg -target /',
        "The application bundle carries Python, Qt, PyMuPDF, ONNX Runtime, "
        "RapidOCR and a Tesseract OCR runtime with English language data.",
    ),
    (
        "macOS (Intel, x86_64)",
        ("pdfstudio_{version}_x64.dmg", "pdfstudio_{version}_x64.pkg"),
        "open pdfstudio_{version}_x64.dmg, or install the .pkg with "
        'installer -pkg pdfstudio_{version}_x64.pkg -target /',
        "The application bundle carries Python, Qt, PyMuPDF, ONNX Runtime, "
        "RapidOCR and a Tesseract OCR runtime with English language data.",
    ),
    (
        "macOS (universal2: Intel and Apple Silicon in one file)",
        ("pdfstudio_{version}_universal2.dmg", "pdfstudio_{version}_universal2.pkg"),
        "open pdfstudio_{version}_universal2.dmg, or install the .pkg with "
        'installer -pkg pdfstudio_{version}_universal2.pkg -target /',
        "One bundle that runs natively on both architectures. The two native "
        "builds are combined with lipo.",
    ),
)

SIGNING_NOTES = {
    "Windows": (
        "The MSI is unsigned. Windows SmartScreen may show an unknown-publisher "
        "warning until a trusted Authenticode certificate and reputation are "
        "applied."
    ),
    "macOS": (
        "The macOS installers are ad-hoc signed unless a Developer ID identity "
        "was supplied, so Gatekeeper may ask for Control-click -> Open on the "
        "first launch. Notarization has to be done on a Mac with a Developer "
        "ID Application and Installer certificate."
    ),
}

LICENCE_SECTION = """\
Licence and corresponding source
-------------------------------
PDF Studio is free software under the GNU Affero General Public License,
version 3 (AGPL-3.0-only). Copyright (c) 2026 Sandeep Lohani.

AGPL-3.0 section 6 requires the Corresponding Source - the source needed to
build, install, run and modify this work - to be offered to every recipient of
the object code. It is provided free of charge:

  * the "Source code (tar.gz)" and "Source code (zip)" archives that GitHub
    generates automatically for the release tag, and
  * the tag itself, which is the exact commit every artifact below was built
    from. The tag is named in this release note.

There is no charge, no registration and no obligation to buy anything. The
full licence text is in the LICENSE file, the copyright notice and the source
offer are in the NOTICE file, and both travel with every installer and archive
listed above. `docs/PACKAGING.md` documents how to rebuild each artifact from
the tagged source.

The third-party components bundled with PDF Studio keep their own licences.
Their notices are in THIRD_PARTY_NOTICES and their per-component obligations
are listed in docs/THIRD_PARTY_INVENTORY.md.
"""

REQUIREMENTS_HEAD = """\
Requirements
------------
  Linux     glibc 2.35 or newer - Ubuntu 22.04 and 24.04, Debian 12 and
            newer. Everything else the application needs is inside the
            bundle.
  Windows   64-bit Windows 10 (build 17763 or newer) and Windows 11."""

REQUIREMENTS_TAIL = """
Every binary in a bundle is checked against the minimum version for its
platform before the installer is written, so a build that would need a newer
system than the one listed above fails instead of shipping.
"""


def _macos_requirement(architectures: set[str]) -> str:
    """Describe the macOS versions the published installers need.

    The line only names the architectures that are really published. A
    reader who sees "on Apple Silicon" next to a release that carries no
    Apple Silicon installer would wait for a download that never comes.
    """
    if not architectures:
        return (
            "  macOS     10.15 (Catalina) or newer on Intel, 11.0 (Big Sur) or\n"
            "            newer on Apple Silicon. No macOS installer is published\n"
            "            in this release; see the note above."
        )
    if "universal2" in architectures:
        return (
            "  macOS     10.15 (Catalina) or newer on Intel, 11.0 (Big Sur) or\n"
            "            newer on Apple Silicon. The universal2 installer carries\n"
            "            both."
        )
    parts = []
    if "arm64" in architectures:
        parts.append("11.0 (Big Sur) or newer on Apple Silicon")
    if "x86_64" in architectures:
        parts.append("10.15 (Catalina) or newer on Intel")
    line = "  macOS     " + ", ".join(parts) + "."
    missing = []
    if "arm64" not in architectures:
        missing.append("Apple Silicon")
    if "x86_64" not in architectures:
        missing.append("Intel")
    if missing:
        line += (
            f"\n            No {' or '.join(missing)} installer is published in "
            "this release."
        )
    # The line is wrapped so that the notes stay inside eighty columns.
    if len(line) > 79 and "\n" not in line:
        head, _, tail = line.partition(", ")
        line = head + ",\n            " + tail
    return line

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_tag() -> str:
    """Return the tag the working tree was built from.

    AGPL-3.0 section 6 requires the Corresponding Source to be identifiable
    without ambiguity, so the release notes have to name the exact commit the
    installers were built from. On a GitHub release the ref is the tag; on a
    local build the tag that points at HEAD is used, and when there is none
    the notes say so instead of guessing.
    """
    # PDFSTUDIO_RELEASE_TAG is set by the release workflow when the build is
    # started by hand for an existing tag. On such a run GITHUB_REF_NAME is
    # the branch that was checked out, not the tag, so it must not be used.
    env_tag = os.environ.get("PDFSTUDIO_RELEASE_TAG", "") or os.environ.get(
        "GITHUB_REF_NAME", ""
    )
    if env_tag.startswith("v"):
        return env_tag
    for command in (
        ["git", "describe", "--tags", "--exact-match"],
        ["git", "rev-parse", "--short", "HEAD"],
    ):
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=False
        )
        if result.returncode == 0:
            found = result.stdout.strip()
            if found:
                return found
    return "the release this page belongs to"


def build_release_notes(dist: Path, version: str) -> str:
    tag = _source_tag()
    lines = [
        f"PDF Studio {version} - installers",
        "=" * (24 + len(version)),
        "",
        "Every installer is self-contained. A user does not have to install",
        "Python, Tesseract, or any other library: the application bundle",
        "carries its own interpreter, Qt, PDF engine and OCR runtime.",
        "",
        f"Every artifact below was built from tag {tag}.",
        "",
    ]

    present = False
    macos_expected = False
    macos_available = False
    macos_architectures: set[str] = set()
    for title, names, install, detail in PLATFORMS:
        # The file names and the install commands carry the version, which is
        # filled in here so that a version bump does not have to be copied
        # into this script by hand.
        names = [name.format(version=version) for name in names]
        install = install.format(version=version)
        detail = detail.format(version=version)
        available = [name for name in names if (dist / name).is_file()]
        is_macos = title.startswith("macOS")
        if is_macos:
            macos_expected = True
        if not available:
            continue
        present = True
        if is_macos:
            macos_available = True
            if "arm64" in title:
                macos_architectures.add("arm64")
            if "x86_64" in title:
                macos_architectures.add("x86_64")
            if "universal2" in title:
                macos_architectures.add("universal2")
        lines.append(title)
        for name in available:
            size = (dist / name).stat().st_size
            lines.append(f"  {name}  ({size / (1024 * 1024):.1f} MiB)")
        lines.append(f"  Install: {install}")
        lines.append(f"  {detail}")
        for platform, note in SIGNING_NOTES.items():
            if platform.lower() in title.lower():
                lines.append(f"  {note}")
        lines.append("")

    if not present:
        lines.append("No installers were found in dist/.")
        lines.append("")

    # The note is only correct when no macOS installer at all is present. One
    # architecture is enough to publish a macOS download, and saying "no macOS
    # installer is listed above" next to one that is listed would be wrong.
    if macos_expected and not macos_available:
        lines.append("macOS: built on demand")
        lines.append("")
        lines.append("No macOS installer is listed above because none is present")
        lines.append("in this folder. A macOS .dmg and .pkg have to be built on a")
        lines.append("Mac; PyInstaller cannot cross-build that bundle from Linux.")
        lines.append("They are therefore built on demand: the macos-arm64,")
        lines.append("macos-x64 and macos-universal2 jobs of the release workflow")
        lines.append("build them on GitHub's macOS runners when the release tag is")
        lines.append("pushed, and the GitHub Release page for that tag carries the")
        lines.append("downloads. The build script and the CI jobs are in the")
        lines.append("repository, so the same result can be reproduced locally on")
        lines.append("a Mac with 'packaging/macos/build_macos.sh'.")
        lines.append("")

    lines.append("Verify a download with:")
    lines.append("  sha256sum -c SHA256SUMS")
    lines.append("")

    lines.append(REQUIREMENTS_HEAD)
    lines.append(_macos_requirement(macos_architectures))
    lines.append(REQUIREMENTS_TAIL)

    lines.append(LICENCE_SECTION)

    checksum_files = sorted(dist.glob("pdfstudio*"))
    if checksum_files:
        lines.append("SHA-256")
        lines.append("-" * 7)
        for path in checksum_files:
            if path.is_file():
                lines.append(f"  {_sha256(path)}  {path.name}")
        lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write dist/RELEASE.txt.")
    parser.add_argument("--dist", type=Path, default=DIST)
    parser.add_argument("--version", default=VERSION)
    args = parser.parse_args(argv)

    dist = args.dist.resolve()
    if not dist.is_dir():
        print(f"error: {dist} does not exist", file=sys.stderr)
        return 1

    target = dist / "RELEASE.txt"
    target.write_text(build_release_notes(dist, args.version), encoding="utf-8")
    print(f"Wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
