PDF Studio - portable version
=============================

This archive contains the complete application. The Python runtime, the Qt
libraries, the OCR models, the Tesseract runtime and every shared library
are all inside it. Nothing has to be installed on the machine, and no
administrator rights are needed.

Starting the application
------------------------

    ./pdfstudio/run.sh

or

    ./pdfstudio/pdfstudio

A file can be opened by passing it on the command line:

    ./pdfstudio/run.sh document.pdf

Creating a launcher
-------------------

To add PDF Studio to the applications menu, copy the desktop entry to your
own directory and point it at the launcher:

    mkdir -p ~/.local/share/applications
    cp pdfstudio/pdfstudio.desktop ~/.local/share/applications/
    $EDITOR ~/.local/share/applications/pdfstudio.desktop

In the desktop entry, replace the two lines

    TryExec=/opt/pdfstudio/pdfstudio
    Exec=/opt/pdfstudio/pdfstudio %F

with the full path of the launcher, for example

    TryExec=/home/you/pdfstudio/run.sh
    Exec=/home/you/pdfstudio/run.sh %F

Requirements
------------

The archive is built for 64 bit Linux and needs glibc 2.38 or newer, so
Ubuntu 24.04 and Debian 12 or newer. Everything else is part of the
archive: the XCB client libraries, Wayland, the TIFF codec and the OpenGL
dispatchers are all inside it. If the machine has its own graphics driver,
that driver is used; otherwise the application falls back to the copy in
the archive.

The same bundle is published compressed with XZ and with GZIP. XZ produces
the smaller file; use the GZIP archive when the machine has no XZ
decompressor installed.

Licence
-------

PDF Studio is free software under the GNU Affero General Public License,
version 3 (AGPL-3.0-only), copyright (c) 2026 Sandeep Lohani.

You may run, study, modify and redistribute it, in source or binary form, with
no fee. If you redistribute this application or a modified version of it, you
must pass on the licence, keep every copyright, licence and attribution notice
intact, state prominently that you modified the work and the date of the
change, and offer the Corresponding Source of what you distribute.

The licence text is in the LICENSE file, and the copyright notice and the
source offer are in the NOTICE file, next to this README inside
pdfstudio/_internal/pdf_studio/legal/. The source of every published build is
the release tag named in the release note, and GitHub publishes the source
archives for that tag automatically, free of charge.

The application is provided without any warranty, as far as the law allows.
The bundled third-party components keep their own licences; the notices are in
THIRD_PARTY_NOTICES.

The application is normally used with a graphical session. It can also be
started without a display for a quick check:

    ./pdfstudio/run.sh --version
