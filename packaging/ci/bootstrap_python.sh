#!/usr/bin/env bash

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

# Install a usable Python in a bare Ubuntu container.
#
# The Linux build job runs inside an "ubuntu:22.04" container. That image
# ships no Python at all: "python3" is not on the PATH, and the
# "actions/setup-python" action cannot help, because it installs the
# interpreter into the *host* tool cache, which the container cannot use.
# The first build attempt failed for exactly that reason, with an error that
# said nothing more useful than "python3: command not found".
#
# Ubuntu 22.04 only offers Python 3.10, and the project requires 3.11 or
# newer, so the interpreter comes from the deadsnakes PPA, which publishes
# 3.11 and 3.12 packages for jammy.
#
# The script also puts "python" and "python3" on the PATH as symlinks to the
# installed interpreter, so every later step can use the same command no
# matter which name it prefers.
#
# It is meant to run as root inside the container:
#
#   bash packaging/ci/bootstrap_python.sh

set -euo pipefail

# The interpreter version the build uses. It has to satisfy the
# "requires-python" floor of the project and the versions the pinned wheels
# are published for.
readonly PYTHON_VERSION="${PDFSTUDIO_BUILD_PYTHON_VERSION:-3.12}"

# The Ubuntu series of the container. The deadsnakes PPA publishes a package
# per series, and the wrong series fails with "404 Not Found".
readonly UBUNTU_CODENAME="${PDFSTUDIO_UBUNTU_CODENAME:-$(. /etc/os-release && echo "${VERSION_CODENAME:-}")}"

# Options that make the archive request survive a slow or partly broken
# network: more retries inside apt itself, and IPv4 rather than IPv6.
readonly APT_OPTIONS=(
    -o Acquire::Retries=3
    -o Acquire::ForceIPv4=true
    -o Acquire::http::Timeout=30
    -o Acquire::https::Timeout=30
)

retry() {
    # Run a command until it succeeds, and report how many attempts it took.
    local attempt=1
    local status=0
    while true; do
        set +e
        "$@"
        status=$?
        set -e
        if [ "$status" -eq 0 ]; then
            return 0
        fi
        if [ "$attempt" -ge 3 ]; then
            echo "==> ${*} failed after ${attempt} attempts" >&2
            return "$status"
        fi
        echo "==> ${*} failed (attempt ${attempt}), trying again" >&2
        attempt=$((attempt + 1))
        sleep $((attempt * 5))
    done
}

if [ "$(id -u)" -ne 0 ]; then
    echo "error: this script has to run as root (it installs system packages)" >&2
    exit 1
fi

if [ -z "$UBUNTU_CODENAME" ]; then
    echo "error: could not determine the Ubuntu series of this system" >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive

echo "==> Refreshing the package lists"
retry apt-get "${APT_OPTIONS[@]}" update

# software-properties-common provides "add-apt-repository", which is the
# supported way to add the PPA: it fetches and verifies the signing key
# instead of trusting an unchecked URL.
echo "==> Installing the repository tools"
retry apt-get "${APT_OPTIONS[@]}" install -y --no-install-recommends \
    ca-certificates \
    curl \
    gnupg \
    software-properties-common

echo "==> Adding the deadsnakes repository for $UBUNTU_CODENAME"
retry add-apt-repository -y ppa:deadsnakes/ppa
retry apt-get "${APT_OPTIONS[@]}" update

echo "==> Installing Python $PYTHON_VERSION"
retry apt-get "${APT_OPTIONS[@]}" install -y --no-install-recommends \
    "python${PYTHON_VERSION}" \
    "python${PYTHON_VERSION}-venv" \
    "python${PYTHON_VERSION}-dev"

INTERPRETER="/usr/bin/python${PYTHON_VERSION}"
if [ ! -x "$INTERPRETER" ]; then
    echo "error: $INTERPRETER was not installed" >&2
    exit 1
fi

# The container image may already have a "python3" from a package that was
# pulled in as a dependency (software-properties-common needs one). The
# symlinks below point the generic names at the interpreter the build
# actually wants, and /usr/local/bin comes first on the PATH.
echo "==> Publishing the interpreter as python and python3"
ln -sf "$INTERPRETER" /usr/local/bin/python
ln -sf "$INTERPRETER" /usr/local/bin/python3

echo "==> Checking the interpreter"
python3 --version
python3 -c 'import sys; assert sys.version_info[:2] >= (3, 11), sys.version'

# A virtual environment is created with "python -m venv", which needs the
# ensurepip module of the interpreter. It is missing when the interpreter is
# installed without the venv package, and the failure only shows up much
# later, in a step that then looks like a packaging problem.
echo "==> Checking that a virtual environment can be created"
VENV="$(mktemp -d)"
trap 'rm -rf "$VENV"' EXIT
python3 -m venv "$VENV/venv"
"$VENV/venv/bin/python" --version

echo "==> Python $PYTHON_VERSION is ready"
