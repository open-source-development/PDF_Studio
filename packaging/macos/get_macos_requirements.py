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
Print the resolved macOS requirements for a given architecture.

Used by build_macos.sh to install the correct dependency versions for the
deployment target floor.
"""

import sys

sys.path.insert(0, str(__file__))
from dependency_floor import read_base_dependencies, resolve_requirements

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: get_macos_requirements.py <arch>", file=sys.stderr)
        sys.exit(1)
    arch = sys.argv[1]
    base = read_base_dependencies()
    for req in resolve_requirements(base, arch):
        print(req)