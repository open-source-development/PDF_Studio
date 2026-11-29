# PDF Studio - Privacy Notice

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio 0.1.0 and later
- **Developer:** Sandeep Lohani
- **Contact:** osdev.admin@gmail.com

## 1. The short version

PDF Studio is local-first. It has no account system, no analytics, no
advertising, no tracking and no telemetry. The application does not send your
documents, your OCR results or your personal data to the developer or to
anyone else. OCR runs on your own device.

## 2. Who is responsible

The developer is responsible for the processing described here.
Developer: Sandeep Lohani. Contact: osdev.admin@gmail.com.

## 3. What stays on your device

PDF Studio reads and writes only on the device it runs on. The following data
is stored locally, under your user account:

- **The files you open.** Documents are read in place. They are not uploaded,
  and they are not copied into the application's own storage, except for the
  optional backup and recovery files described below.
- **Settings** (`settings.ini`): interface preferences, the selected OCR
  engine, the window layout, and similar configuration.
- **Recent-file library** (`library.db`, a SQLite database): the full path,
  file name, open time, page count and pinned flag for the files you opened.
  It never stores document contents.
- **Logs** (`logs/`): technical events and error messages. Log entries can
  contain file paths and short excerpts of error text.
- **Cache** (`cache/`): rendered page thumbnails and temporary render output.
- **Recovery data** (`recovery/`): autosaved session state, written when
  recovery is enabled, so an interrupted edit can be resumed.
- **Backups**: if you keep backups enabled, a copy of a saved file may be
  written beside the original.

## 4. Where those files live

- **Windows:** `%APPDATA%\PDFStudio` for settings, library and logs;
  `%LOCALAPPDATA%\PDFStudio\cache` for the cache.
- **macOS:** `~/Library/Application Support/PDFStudio` for settings, library
  and logs; `~/Library/Caches/PDFStudio` for the cache.
- **Linux:** `$XDG_DATA_HOME/pdf-studio` (by default
  `~/.local/share/pdf-studio`) for settings, library and logs;
  `$XDG_CACHE_HOME/pdf-studio` (by default `~/.cache/pdf-studio`) for the
  cache.
- **All platforms:** setting the `PDF_STUDIO_HOME` environment variable
  redirects all of the above to a directory you choose, which is useful for a
  portable installation.

## 5. What is never collected

- No document contents, extracted text, OCR output, document metadata or
  thumbnails are transmitted anywhere.
- No usage analytics, crash telemetry, error reporting or device
  fingerprinting.
- No advertising, no profiling, and no third-party tracking.
- No cookies: the application does not use a browser, a web view, or an
  advertising identifier.

## 6. OCR

Both OCR engines run locally.

- **RapidOCR** runs inside the application through ONNX Runtime. Its models
  are bundled with the application.
- **Tesseract** is a separate local program with its language data on the
  same device.

No network connection is needed for OCR, and no cloud OCR service is used or
offered. Recognised text is written back into the document you are editing on
your own device.

## 7. Network access

The application's own code does not make network requests. There is no
automatic update check, no crash upload, and no phone-home behaviour.

If you use an operating-system feature that requires the internet - for
example opening a link in your browser, or installing an optional dependency
such as LibreOffice - that traffic is handled by the operating system or by
the installer and is outside the scope of this notice.

## 8. Third-party components

The application bundles third-party components, all of which run locally and
none of which collect or transmit data. Their licences are listed in the
Third-Party Notices. In summary: PyMuPDF and MuPDF (AGPL-3.0), Qt through
PySide6 and shiboken6 (LGPL-3.0), Tesseract and Leptonica (Apache-2.0 and
BSD-2-Clause), RapidOCR (Apache-2.0), ONNX Runtime (MIT), OpenCV (Apache-2.0),
Pillow (MIT-CMU), and the Office export libraries (MIT and BSD).

PDF Studio itself is published under the GNU Affero General Public License,
version 3. That licence requires the source code to be published and offered
alongside every binary; it imposes no condition on the documents you open.

## 9. Optional external programs

PDF Studio can hand a document to LibreOffice for conversion if LibreOffice
is installed on your device. LibreOffice is a separate program with its own
licence and privacy policy, and it runs on your device. PDF Studio does not
send anything to it beyond the file you asked it to convert.

## 10. Permissions and system access

PDF Studio runs with the privileges of the user who starts it. It does not
request administrator rights, elevated permissions, or access to files
outside the ones you open. It reads the files you choose, writes where you
choose, and keeps its own state in the directories listed in section 4.

## 11. Children

The application is a professional tool and is not directed at children under
13, or under the equivalent age in your jurisdiction. Because no personal
data is collected, the application does not knowingly collect data from
children.

## 12. Your choices and how to control local data

- Turn off **Remember recent files** in Settings to stop the recent-file
  library from being written.
- Clear the recent-file list from the sidebar.
- Delete the application data directory listed in section 4 to remove every
  local trace.
- Use `PDF_STUDIO_HOME` to keep all state in a directory you can delete
  yourself.

## 13. Retention

Local data is kept only on your device and only as long as you keep it. It is
deleted when you delete the files, clear the recent list, uninstall the
application and delete its data directory, or reset the device.

## 14. International transfers

None. No personal data is collected, so no data is transferred across
borders.

## 15. Security

Keeping your documents on your own device removes the largest category of
risk for document handling, but it is not a claim of certified security. Use
operating-system accounts, disk encryption and screen locking in the normal
way, and treat the machine as sensitive if the documents are.

## 16. Changes to this notice

The developer may update this notice. The version shipped with each release
controls for that release.

## 17. Contact

Developer: Sandeep Lohani
Contact: osdev.admin@gmail.com
