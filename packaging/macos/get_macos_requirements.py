#!/usr/bin/env python3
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