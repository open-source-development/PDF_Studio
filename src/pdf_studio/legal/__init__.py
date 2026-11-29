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

"""Legal documents for PDF Studio.

The canonical wording lives in :mod:`pdf_studio.legal.texts` and the
dependency inventory in :mod:`pdf_studio.legal.inventory`. Keeping the text in
the package means the application, the repository documents and the shipped
installers all show exactly the same wording.

``scripts/render_legal_docs.py`` regenerates the Markdown files under
``docs/`` and the root ``THIRD_PARTY_NOTICES`` file from these constants, and
``tests/test_legal.py`` fails when the generated files drift out of date.
"""

from __future__ import annotations

from .texts import (
    CONTACT_EMAIL,
    DOCUMENT_TITLES,
    LICENSING,
    PRIVACY,
    TERMS,
    THIRD_PARTY_NOTICES,
    documents,
)

__all__ = [
    "CONTACT_EMAIL",
    "DOCUMENT_TITLES",
    "LICENSING",
    "PRIVACY",
    "TERMS",
    "THIRD_PARTY_NOTICES",
    "documents",
]
