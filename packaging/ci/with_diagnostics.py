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

"""Run a build command and publish its output when it fails.

The log of a workflow run can only be read with an account that has access
to the repository, so a failure that is not visible in the step output is a
failure that cannot be diagnosed by anyone who does not have that account.
The end of the output is therefore written to the workflow's error
annotations, which are part of the public check results and can be read
with nothing but the repository's public API.

    usage: with_diagnostics.py <title> <command> [arguments...]

The command is run with its output captured. The output is repeated in the
step output as it is produced, and when the command fails the tail of the
output is added as an error annotation. The exit status of the command is
the exit status of this script, so the step still fails.
"""

from __future__ import annotations

import subprocess
import sys
from collections import deque

# The annotation carries the end of the output: the part that explains the
# failure is almost always the last one, and the annotation has a size
# limit.
TAIL_BYTES = 3500

# The number of lines that are repeated in the error annotation.
TAIL_LINES = 40


def escape(text: str) -> str:
    """Escape a string so that it can be used in a workflow command.

    A workflow command is parsed line by line, so a newline in the message
    would end the command, and a percent sign would start an escape
    sequence of its own.
    """
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(
            "usage: with_diagnostics.py <title> <command> [arguments...]",
            file=sys.stderr,
        )
        return 2

    title = argv[1]
    command = argv[2:]

    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    # The output is repeated while it is produced, so the step log holds the
    # whole build, and the last lines are kept for the annotation.
    tail: deque[str] = deque(maxlen=TAIL_LINES)
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", file=sys.stderr)
        tail.append(line)

    status = process.wait()

    if status != 0:
        body = "".join(tail)[-TAIL_BYTES:]
        # Write the error annotation to STDOUT so GitHub Actions parses it.
        # Stderr is also printed above for the step log, but annotations
        # are only read from stdout.
        print(
            f"::error title={escape(title)} failed "
            f"(exit {status})::{escape(body)}"
        )

    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
