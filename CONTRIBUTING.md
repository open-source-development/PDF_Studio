# Contributing to PDF Studio

Thanks for taking the time to help. This is a small, self-contained desktop
project, and a focused, well-described change is worth more than a large one.

## Licence

PDF Studio is released under the **GNU Affero General Public License, version
3** (AGPL-3.0-only). By contributing you agree that your contribution is
licensed under the same terms. If you need your work under a different licence,
say so explicitly in the pull request before you send it.

Every source file carries the AGPL header. If you add a file, copy the header
from a neighbouring file, or run:

```bash
.venv/bin/python scripts/apply_license_headers.py
```

## Getting set up

You need Python 3.11 or newer.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pdf_studio
```

`python launcher.py` does the same thing and creates the environment for you.

## Before you open a pull request

Run the whole gate set:

```bash
.venv/bin/python -m pytest
.venv/bin/python -m pyflakes src/pdf_studio tests scripts packaging launcher.py
.venv/bin/python -m compileall -q src
```

The tests redirect all application state with `PDF_STUDIO_HOME` and run Qt
offscreen, so they work without a display. Please make sure the suite passes
and that new behaviour has a test.

For the shell scripts, check the syntax with `bash -n <script>`.

## Screenshots

The pictures in `docs/screenshots/` are renders of the real application, not
mock-ups. If you change the interface, refresh them:

```bash
.venv/bin/python scripts/capture_screenshots.py
```

The script renders the window with Qt's offscreen plugin, so two runs
produce the same bytes. It writes into `docs/screenshots/` and never touches
the settings, the recents or the recovery copies of the machine it runs on.
`docs/SCREENSHOTS.md` explains the details.

## Style

- Follow the surrounding code. The project uses 4-space indentation, `from
  __future__ import annotations`, and type hints on public functions.
- Keep the layering intact: the UI does not import the PDF engine, and every
  engine call goes through `src/pdf_studio/engines/`.
- Every edit to an open document goes through `DocumentSession`, so that undo,
  dirty state and safe saving keep working.
- Long-running work belongs off the UI thread. Use the existing task and
  thread helpers rather than starting a bare thread.
- Keep the user-visible text and the legal documents in step. The canonical
  legal wording lives in `src/pdf_studio/legal/texts.py`; regenerate the
  documents under `docs/` with:

  ```bash
  .venv/bin/python scripts/render_legal_docs.py
  ```

## Adding a dependency

1. Record it in `src/pdf_studio/legal/inventory.py`.
2. Read the licence in full, not just the label on the package index.
3. Decide whether it ships, and whether it is linked statically or dynamically.
4. Confirm the licence allows the intended use.
5. Run `scripts/render_legal_docs.py` and update the inventory.

## Commit messages

Write the subject in the imperative mood, in one line:

```text
Add a page-thumbnail context menu
Fix the OCR copy dialog losing its page range
```

## Reporting bugs

Open an issue with the issue template. A bug report that says what you did,
what you expected and what happened is worth ten reports that say "it does not
work". If you can attach the offending PDF, please do — but use a document you
are allowed to share, and remove anything personal first.

## Security problems

Do not open a public issue. See `SECURITY.md`.

## Pull requests

- One topic per pull request.
- Describe what changed and why, and how you tested it.
- Update `CHANGELOG.md` under "Unreleased" when the change is user-visible.
- Keep the diff readable. A reviewer has to understand it.

By sending a pull request you agree to publish your contribution under the
AGPL-3.0-only licence.
