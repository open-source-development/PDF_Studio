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

"""Compatibility shim for building under Wine.

Wine 9 does not implement the ``CopyFile2`` Windows API, and CPython's
``shutil.copyfile`` calls it for every file that is not empty. The call
aborts the process instead of raising an exception, which breaks pip,
setuptools and anything else that copies files.

The copy is therefore done with plain reads and writes. The result is
identical for the build.

This file is copied into the Windows virtual environment's ``site-packages``
by ``packaging/windows/setup_wine_python.sh``, where Python imports it
automatically at start-up. It only changes the behaviour on Windows, so it is
inert everywhere else.
"""

import os
import shutil

if os.name == "nt":

    def _copyfile(src, dst, *, follow_symlinks=True):
        with open(src, "rb") as source, open(dst, "wb") as target:
            shutil.copyfileobj(source, target)
        return dst

    def _copy2(src, dst, *, follow_symlinks=True):
        _copyfile(src, dst, follow_symlinks=follow_symlinks)
        shutil.copystat(src, dst, follow_symlinks=follow_symlinks)
        return dst

    shutil.copyfile = _copyfile
    shutil.copy2 = _copy2
