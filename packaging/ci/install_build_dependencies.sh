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

# Install everything the Linux build needs.
#
# The build runs inside an ubuntu:22.04 container on a GitHub runner. The
# container starts with an empty package cache and no retry, so a single
# failed request to the archive leaves the job without a compiler and without
# an explanation. The package lists are therefore refreshed a few times
# before they are used, and the archive is asked over IPv4, which is the
# address family a container on the runner can always reach.
#
# The container image has no Python, so packaging/ci/bootstrap_python.sh runs
# before this script and publishes an interpreter as "python3". This script
# uses it to resolve the runtime library names.
#
# The script is meant to be run through packaging/ci/with_diagnostics.py, so
# that the reason for a failure is published as an error annotation that can
# be read without an account:
#
#   python3 packaging/ci/with_diagnostics.py \
#     "Installing the build dependencies" \
#     bash packaging/ci/install_build_dependencies.sh

set -euo pipefail

# The build tools, and then the runtime libraries that the frozen bundle
# itself needs. The bundling step copies the operating system's own graphics
# and image libraries into the bundle, and it can only copy what is
# installed: when libtiff, libwebp, libxcb or the Wayland client libraries are
# not there, the library resolution cannot produce a self-contained bundle.
# They are installed here rather than fetched from the archive one package at
# a time, which is far slower and can silently drift.
readonly BUILD_PACKAGES=(
    autoconf
    automake
    binutils
    build-essential
    ca-certificates
    cmake
    curl
    dpkg-dev
    fakeroot
    libarchive-dev
    libicu-dev
    libjpeg-dev
    libjpeg-turbo8-dev
    libpng-dev
    libtool
    ninja-build
    patchelf
    pkg-config
    zlib1g-dev
)

# How many times a failing archive request is repeated.
readonly ATTEMPTS=3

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
        if [ "$attempt" -ge "$ATTEMPTS" ]; then
            echo "==> ${*} failed after ${attempt} attempts" >&2
            return "$status"
        fi
        echo "==> ${*} failed (attempt ${attempt}), trying again" >&2
        attempt=$((attempt + 1))
        sleep $((attempt * 5))
    done
}

echo "==> Refreshing the package lists"
retry apt-get "${APT_OPTIONS[@]}" update

echo "==> Installing the build tools"
retry apt-get "${APT_OPTIONS[@]}" install -y --no-install-recommends \
    "${BUILD_PACKAGES[@]}"

# Install the runtime libraries that the frozen bundle needs. The package
# list resolves the t64 transition names automatically, so the same file
# works on Ubuntu 22.04 and 24.04.
echo "==> Installing the runtime libraries"
python3 packaging/ci/install_runtime_packages.py
