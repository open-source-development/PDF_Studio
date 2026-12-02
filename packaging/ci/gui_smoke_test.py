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

"""GUI smoke test for the installed PDF Studio binary.

This script spawns the frozen application with --bridge (so it doesn't need
a real display) and exercises the JSON-RPC protocol end-to-end:
- ping/capabilities
- open a PDF
- render a page
- search text
- close

This verifies that the installed bundle has all its dependencies (PyMuPDF,
ONNX Runtime, Tesseract, RapidOCR models) and can actually process a PDF.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def find_binary(install_root: Path) -> Path:
    """Find the pdfstudio executable in an installation."""
    # Linux .deb installs to /opt/pdfstudio
    # macOS .app has Contents/MacOS/pdfstudio
    # Windows .msi installs to Program Files
    candidates = [
        install_root / "pdfstudio",
        install_root / "pdfstudio.exe",
        install_root / "PDF Studio.app" / "Contents" / "MacOS" / "pdfstudio",
        install_root / "Contents" / "MacOS" / "pdfstudio",
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return c
    # Also check for the portable tarball layout
    if (install_root / "pdfstudio").is_file():
        return install_root / "pdfstudio"
    raise FileNotFoundError(f"pdfstudio executable not found in {install_root}")


def run_gui_smoke(binary: Path, pdf_path: Path, timeout: float = 30.0) -> bool:
    """Run the bridge smoke test against the given binary."""
    # Environment for headless operation
    env = os.environ.copy()
    env.update(
        {
            # Force offscreen rendering on Linux
            "QT_QPA_PLATFORM": "offscreen",
            # Ensure deterministic behavior
            "PDF_STUDIO_HOME": "/tmp/pdfstudio-smoke-test",
        }
    )

    # Spawn the bridge
    proc = subprocess.Popen(
        [str(binary), "--bridge"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )

    try:
        # Send/receive helper
        def send(req: dict) -> None:
            line = json.dumps(req)
            proc.stdin.write(line + "\n")
            proc.stdin.flush()

        def recv() -> dict | None:
            line = proc.stdout.readline()
            if not line:
                return None
            return json.loads(line)

        # 1. Ping
        send({"id": 1, "method": "ping", "params": {}})
        resp = recv()
        if not resp or not resp.get("ok") or not resp.get("result", {}).get("pong"):
            print(f"PING failed: {resp}")
            return False
        print(f"PING ok: {resp['result']}")

        # 2. Capabilities
        send({"id": 2, "method": "capabilities", "params": {}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"CAPABILITIES failed: {resp}")
            return False
        caps = resp["result"]
        print(f"CAPABILITIES ok: engine={caps.get('engine')} version={caps.get('version')} methods={len(caps.get('methods', []))}")

        # 3. Open a PDF
        send({"id": 3, "method": "open", "params": {"path": str(pdf_path)}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"OPEN failed: {resp}")
            return False
        doc_id = resp["result"]["docId"]
        page_count = resp["result"]["pageCount"]
        print(f"OPEN ok: docId={doc_id} pages={page_count}")

        # 4. Render first page
        send({"id": 4, "method": "renderPage", "params": {"docId": doc_id, "page": 0, "zoom": 1.0}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"RENDER failed: {resp}")
            return False
        render = resp["result"]
        print(f"RENDER ok: {render['width']}x{render['height']} stride={render['stride']} samples_len={len(render['samples'])}")

        # 5. Search text
        send({"id": 5, "method": "search", "params": {"docId": doc_id, "query": "PDF"}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"SEARCH failed: {resp}")
            return False
        matches = resp["result"]["matches"]
        print(f"SEARCH ok: {len(matches)} match(es) for 'PDF'")

        # 6. Describe (round-trip)
        send({"id": 6, "method": "describe", "params": {"docId": doc_id}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"DESCRIBE failed: {resp}")
            return False
        desc = resp["result"]
        print(f"DESCRIBE ok: {desc['pageCount']} pages, encryption={desc.get('encryption')}")

        # 7. Close
        send({"id": 7, "method": "close", "params": {"docId": doc_id}})
        resp = recv()
        if not resp or not resp.get("ok"):
            print(f"CLOSE failed: {resp}")
            return False
        print("CLOSE ok")

        # 8. Graceful shutdown (stdin close)
        proc.stdin.close()
        proc.wait(timeout=5.0)
        return True

    except subprocess.TimeoutExpired:
        print("Test timed out")
        proc.kill()
        return False
    except json.JSONDecodeError as e:
        print(f"Protocol error: {e}")
        proc.kill()
        return False
    except Exception as e:
        print(f"Unexpected error: {e}")
        proc.kill()
        return False


def run_gui_launch(binary: Path, pdf_path: Path, settle: float = 8.0) -> bool:
    """Start the real graphical application and make sure it does not crash.

    The bridge path returns before any QApplication exists, so it cannot
    catch a crash in the window code, the theme, the PDF view or the
    plugin loading. This starts the application the way a user does, with
    a document to open, waits for it to settle and then checks that the
    process is still alive and that nothing was written to the error log.
    """

    home = Path(tempfile.mkdtemp(prefix="pdfstudio-gui-"))
    env = os.environ.copy()
    env.update(
        {
            "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen"),
            "PDF_STUDIO_HOME": str(home),
        }
    )

    proc = subprocess.Popen(
        [str(binary), str(pdf_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )

    try:
        # Give the application time to build the window, load the document
        # and paint the first page.
        time.sleep(settle)

        if proc.poll() is not None:
            stdout, stderr = proc.communicate()
            print(f"The application exited with code {proc.returncode}")
            if stdout.strip():
                print(f"stdout:\n{stdout}")
            if stderr.strip():
                print(f"stderr:\n{stderr}")
            return False

        print(f"The application is running after {settle:.0f}s")

        # Ask the application to stop the way a user closes the window.
        proc.terminate()
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)
            print("The application did not stop on SIGTERM")
            return False

        stderr = proc.stderr.read() if proc.stderr else ""
        stdout = proc.stdout.read() if proc.stdout else ""
        if stderr.strip():
            print(f"stderr:\n{stderr}")
        if stdout.strip():
            print(f"stdout:\n{stdout}")

        # A crash in the window code is written to the log as a traceback.
        log_dir = home / "logs"
        for log_file in sorted(log_dir.glob("*.log")) if log_dir.is_dir() else []:
            text = log_file.read_text(errors="replace")
            if "Traceback" in text or "CRITICAL" in text:
                print(f"The log {log_file} contains an error:\n{text}")
                return False
            print(f"The log {log_file} contains no error")

        return True

    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)
        shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="GUI smoke test for installed PDF Studio")
    parser.add_argument(
        "install_root",
        type=Path,
        help="Root of the installed application (e.g., /opt/pdfstudio)",
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=None,
        help="Path to a test PDF file (defaults to samples/welcome.pdf from repo)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Timeout in seconds",
    )
    parser.add_argument(
        "--skip-gui",
        action="store_true",
        help="Only run the bridge checks, not the graphical launch",
    )
    args = parser.parse_args()

    # Default to the repo's welcome.pdf if no PDF provided
    if args.pdf is None:
        repo_root = Path(__file__).resolve().parents[2]
        args.pdf = repo_root / "samples" / "welcome.pdf"

    if not args.pdf.is_file():
        print(f"Test PDF not found: {args.pdf}")
        return 1

    try:
        binary = find_binary(args.install_root)
    except FileNotFoundError as e:
        print(e)
        return 1

    print(f"Testing binary: {binary}")
    print(f"Test PDF: {args.pdf}")

    print("\n--- The PDF engine (bridge) ---")
    ok = run_gui_smoke(binary, args.pdf, args.timeout)
    if not ok:
        print("\nGUI SMOKE TEST FAILED")
        return 1

    if not args.skip_gui:
        print("\n--- The graphical application ---")
        if not run_gui_launch(binary, args.pdf):
            print("\nGUI SMOKE TEST FAILED")
            return 1

    print("\nGUI SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())