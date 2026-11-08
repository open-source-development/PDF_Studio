#!/usr/bin/env bash
# Convenience wrapper for Linux and macOS.
#
# Many Linux systems expose Python as "python3" rather than "python". This
# script finds a suitable interpreter and hands over to launcher.py.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
elif command -v python >/dev/null 2>&1; then
    PYTHON=python
else
    echo "PDF Studio: Python 3.11+ was not found on this system." >&2
    echo "Install it from https://www.python.org/downloads/ and run this script again." >&2
    exit 1
fi

exec "$PYTHON" "$HERE/launcher.py" "$@"
