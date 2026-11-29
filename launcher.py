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

"""One-command launcher for PDF Studio.

The user only needs Python 3.11+ installed. This launcher:

  1. detects Windows, Linux or macOS,
  2. creates a ``.venv`` next to this file if one does not exist,
  3. installs the runtime dependencies from ``requirements.txt`` and installs
     this project in editable mode so ``python -m pdf_studio`` resolves,
  4. launches PDF Studio with the virtual environment's interpreter.

It works no matter where the project folder is extracted: every path is
resolved relative to this file.

Usage
-----
    python launcher.py                 # set up (if needed) and launch
    python launcher.py --setup-only    # install everything, do not launch
    python launcher.py --reinstall     # force a fresh dependency install
    python launcher.py --recreate      # rebuild the virtual environment
    python launcher.py -- theme dark   # any extra argument is passed to the app

Notes
-----
* Python must already be installed and reachable as ``python`` (Windows/macOS)
  or ``python3`` (Linux). ``run.sh`` and ``run.bat`` are provided for systems
  where ``python`` is not on the PATH.
* Internet access is needed for the first dependency installation only.
* Some Linux distributions ship Python without ``venv`` support. On Debian and
  Ubuntu install ``python3-venv``; the launcher prints the exact command.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "PDF Studio"
MIN_PYTHON = (3, 11)

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
PYPROJECT = ROOT / "pyproject.toml"
STAMP = VENV_DIR / ".pdfstudio-deps.sha256"

IS_WINDOWS = os.name == "nt" or sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def platform_name() -> str:
    """Human-readable operating system name."""
    if IS_WINDOWS:
        return "Windows"
    if IS_MACOS:
        return "macOS"
    return "Linux"


def step(message: str) -> None:
    print(f"[{APP_NAME}] {message}", flush=True)


def run(command: list[str], *, cwd: Path | None = None) -> None:
    """Run a command, raising a readable error if it fails."""
    try:
        subprocess.run(command, cwd=str(cwd) if cwd else None, check=True)
    except FileNotFoundError as exc:
        raise LauncherError(f"Command not found: {command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        raise LauncherError(
            f"Command failed with exit code {exc.returncode}: {' '.join(command)}"
        ) from exc


class LauncherError(RuntimeError):
    """A user-facing launcher failure with an actionable message."""


# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------
def venv_python(base: Path = VENV_DIR) -> Path:
    """Return the interpreter path inside a virtual environment."""
    if IS_WINDOWS:
        return base / "Scripts" / "python.exe"
    return base / "bin" / "python"


def check_python_version() -> None:
    if sys.version_info < MIN_PYTHON:
        required = ".".join(str(part) for part in MIN_PYTHON)
        current = ".".join(str(part) for part in sys.version_info[:3])
        raise LauncherError(
            f"Python {required}+ is required, but this is Python {current}.\n"
            f"Install a newer Python and run 'python launcher.py' again."
        )


def create_venv() -> Path:
    """Create the virtual environment next to this file."""
    step(f"Creating a virtual environment in {VENV_DIR} ...")
    if VENV_DIR.exists():
        shutil.rmtree(VENV_DIR, ignore_errors=True)

    try:
        run([sys.executable, "-m", "venv", str(VENV_DIR)])
    except LauncherError as exc:
        hint = ""
        if not IS_WINDOWS:
            hint = (
                "\n\nPython was installed without venv support. Install it with:\n"
                "    sudo apt install python3-venv     # Debian / Ubuntu\n"
                "    sudo dnf install python3-virtualenv  # Fedora\n"
                "or download Python from python.org and re-run this script."
            )
        raise LauncherError(f"Could not create the virtual environment.{hint}") from exc

    python = venv_python()
    if not python.exists():
        raise LauncherError(f"The virtual environment was created but {python} is missing.")

    # Some Python builds ship a venv without pip; recover from that.
    if not _pip_available(python):
        step("pip is missing from the virtual environment; bootstrapping it ...")
        try:
            run([str(python), "-m", "ensurepip", "--upgrade"])
        except LauncherError as exc:
            raise LauncherError(
                "pip could not be installed into the virtual environment."
                + (
                    "\n\nOn Debian / Ubuntu install the venv package:\n"
                    "    sudo apt install python3-venv"
                    if not IS_WINDOWS
                    else ""
                )
            ) from exc
    return python


def _pip_available(python: Path) -> bool:
    probe = subprocess.run(
        [str(python), "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return probe.returncode == 0


def ensure_venv(*, recreate: bool = False) -> Path:
    """Make sure a working virtual environment exists and return its Python."""
    python = venv_python()
    if recreate and VENV_DIR.exists():
        step("Recreating the virtual environment ...")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        return create_venv()
    if not python.exists():
        return create_venv()
    if not _pip_available(python):
        step("The existing virtual environment has no pip; recreating it ...")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        return create_venv()
    return python


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------
def dependency_fingerprint() -> str:
    """Hash the dependency inputs so unchanged setups are not reinstalled."""
    digest = hashlib.sha256()
    for path in (REQUIREMENTS, PYPROJECT):
        digest.update(path.name.encode("utf-8"))
        if path.exists():
            digest.update(path.read_bytes())
        else:
            digest.update(b"<missing>")
    return digest.hexdigest()


def install_dependencies(python: Path, *, force: bool = False) -> None:
    """Install runtime dependencies and the project itself."""
    if not REQUIREMENTS.exists():
        raise LauncherError(f"requirements.txt was not found at {REQUIREMENTS}.")

    fingerprint = dependency_fingerprint()
    if not force and STAMP.exists() and STAMP.read_text(encoding="utf-8").strip() == fingerprint:
        step("Dependencies are already up to date.")
        return

    step("Installing dependencies (first run only, this takes a few minutes) ...")
    run([str(python), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])
    run([str(python), "-m", "pip", "install", "-r", str(REQUIREMENTS)])

    # Install this project in editable mode so "python -m pdf_studio" resolves.
    # --no-deps keeps the dependency set defined by requirements.txt.
    run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--editable",
            str(ROOT),
            "--no-deps",
            "--no-build-isolation",
        ]
    )

    try:
        STAMP.write_text(fingerprint, encoding="utf-8")
    except OSError:
        pass


def preflight(python: Path) -> None:
    """Fail early with a readable message if the install is incomplete."""
    probe = subprocess.run(
        [str(python), "-c", "import PySide6, pymupdf; import pdf_studio"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if probe.returncode != 0:
        raise LauncherError(
            "The environment is installed but PDF Studio cannot be imported.\n"
            f"{probe.stdout.strip()}\n\n"
            "Run 'python launcher.py --reinstall' to repair it."
        )


# --------------------------------------------------------------------------
# Launch
# --------------------------------------------------------------------------
def launch_app(python: Path, app_args: list[str]) -> int:
    step(f"Starting {APP_NAME} ...")
    command = [str(python), "-m", "pdf_studio", *app_args]
    try:
        return subprocess.call(command, cwd=str(ROOT))
    except KeyboardInterrupt:
        return 130


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        prog="launcher.py",
        description=f"{APP_NAME} launcher: prepares the environment and starts the app.",
    )
    parser.add_argument(
        "--setup-only",
        action="store_true",
        help="install everything but do not start the application.",
    )
    parser.add_argument(
        "--reinstall",
        action="store_true",
        help="reinstall the dependencies even if they are already up to date.",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="delete and rebuild the .venv before installing.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="print the launcher version and exit.",
    )

    known, extra = parser.parse_known_args(argv)
    return known, extra


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    options, app_args = parse_args(argv)

    print("=" * 52)
    print(f"  {APP_NAME} launcher")
    print(f"  platform : {platform_name()} ({sys.platform})")
    print(f"  python   : {sys.version.split()[0]} ({sys.executable})")
    print(f"  project  : {ROOT}")
    print("=" * 52)

    if options.version:
        print(f"{APP_NAME} launcher 1.0")
        return 0

    try:
        check_python_version()
        python = ensure_venv(recreate=options.recreate)
        install_dependencies(python, force=options.reinstall)
        preflight(python)
    except LauncherError as exc:
        print(f"\n[ERROR] {exc}\n", file=sys.stderr)
        return 1

    if options.setup_only:
        step("Setup complete. Run 'python launcher.py' to start the app.")
        return 0

    return launch_app(python, app_args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        raise SystemExit(130)
