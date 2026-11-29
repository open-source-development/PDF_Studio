#!/bin/sh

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

# Start PDF Studio from an unpacked portable archive.
#
# The archive contains the complete application: the Python runtime, the Qt
# libraries, the OCR models, the Tesseract runtime and every shared library
# the application needs. Nothing has to be installed on the machine.
set -e

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$HERE/pdfstudio" "$@"
