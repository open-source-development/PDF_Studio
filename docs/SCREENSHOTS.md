# Screenshots

The pictures in [`docs/screenshots/`](screenshots/) are renders of the real
application. They are not mock-ups: the shipped main window is laid out and
painted by Qt, so they show the shipped theme, the shipped fonts and the
shipped icons.

Both appearances are shown for every screen. The theme is switched in
*View → Appearance* and is remembered between sessions.

| Picture | What it shows |
| --- | --- |
| `home-light.png`, `home-dark.png` | The start screen: the workspace buttons, the drop area and the recent documents. |
| `document-light-welcome.png`, `document-dark-welcome.png` | A document open in the reader: the thumbnail rail, the page canvas and the inspector with the document metadata. |
| `organize-light-welcome.png`, `organize-dark-welcome.png` | The page grid: reorder, rotate, insert, delete and extract pages. |
| `form-light-project-form.png`, `form-dark-project-form.png` | Fill & Sign: the form fields of the document with their type, value and write-back rule. |
| `hero-home.png`, `hero-document.png`, `hero-organize.png`, `hero-form.png` | The pairs above, composed side by side for the README. The background is transparent, so the picture fits both a light and a dark page. |

Every picture is 1600 × 1000 pixels; the composed pairs are 3292 × 1056
pixels.

## Regenerating them

```bash
python scripts/capture_screenshots.py
```

The script writes the pictures into `docs/screenshots/`. Run it from the
root of the repository, after installing the project and its development
dependencies:

```bash
python -m pip install -e ".[dev]"
```

### What the script does

- It redirects `PDF_STUDIO_HOME` to a throw-away directory, so the
  settings, the recent-document list and the recovery copies of the person
  running the script are never touched.
- It renders the window with Qt's **offscreen** platform plugin. That
  plugin is not connected to a window manager, so it cannot resize the
  window behind the script's back. Two runs produce the same bytes, and the
  pictures can be regenerated and checked on a build server.
- It puts a fixed list of recent documents into the store with fixed
  timestamps, so the home screen does not depend on what was opened before.
- It uses `WA_DontShowOnScreen` so the window is laid out and painted
  without ever being mapped on the screen.
- It checks the size of every picture it writes and fails if a picture does
  not come out at 1600 × 1000 pixels.

### Rendering on the real display

```bash
python scripts/capture_screenshots.py --native
```

`--native` renders on the real display instead. It looks the same, but the
window manager and the platform decide the scrollbar width and the rounding
of the page grid, so the bytes can differ from the offscreen render by a few
pixels. The pictures in this repository are the offscreen render.

### The samples

The document and the form screens show the synthetic samples from
[`samples/`](../samples/):

- `samples/welcome.pdf` — five pages with text, used for the reader and
  the page grid.
- `samples/project-form.pdf` — two pages with text fields, a check box and
  a choice field, used for Fill & Sign.

Regenerate them with `python scripts/make_samples.py`. The sample names are
part of the file names: a different sample produces a different file name.

## Checking them on a build server

The `screenshots` job in [`.github/workflows/tests.yml`](../.github/workflows/tests.yml)
renders the pictures on every run and checks that

- the render succeeds,
- every picture the README shows exists in the repository and in the fresh
  render, and
- every picture has the expected size.

The bytes are deliberately not compared. The exact pixels depend on the Qt
version of the runner, and a different Qt would report a difference that
nobody has to fix.

## Licence

The pictures are part of the project and are covered by the same
[AGPL-3.0-only](../LICENSE) licence as the source code.
