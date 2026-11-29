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

"""Generate deterministic sample PDFs used for demos and smoke tests.

Run from the project root:

    .venv/bin/python scripts/make_samples.py

The files are written to ``samples/``. They are synthetic and contain no
personal data.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
IMAGES = SAMPLES / "images"

PAGE_W, PAGE_H = 595.0, 842.0
MARGIN = 58.0
INK = (0.13, 0.12, 0.11)
MUTED = (0.42, 0.40, 0.37)
FAINT = (0.58, 0.56, 0.52)
ACCENT = (0.17, 0.42, 0.39)
ACCENT_SOFT = (0.86, 0.93, 0.90)
PAPER = (0.985, 0.982, 0.975)
LINE = (0.87, 0.85, 0.82)

FONT_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _footer(page: fitz.Page, number: int, total: int, label: str, *, show_total: bool = True) -> None:
    page.draw_line(
        fitz.Point(MARGIN, PAGE_H - 50),
        fitz.Point(PAGE_W - MARGIN, PAGE_H - 50),
        color=LINE,
        width=0.6,
    )
    page.insert_text(
        (MARGIN, PAGE_H - 34),
        label,
        fontname="helv",
        fontsize=8,
        color=FAINT,
    )
    counter = f"{number} / {total}" if show_total else str(number)
    page.insert_text(
        (PAGE_W - MARGIN - 42, PAGE_H - 34),
        counter,
        fontname="helv",
        fontsize=8,
        color=FAINT,
    )


def _new_page(
    document: fitz.Document,
    number: int,
    total: int,
    label: str,
    *,
    show_total: bool = True,
) -> fitz.Page:
    page = document.new_page(width=PAGE_W, height=PAGE_H)
    page.draw_rect(page.rect, color=None, fill=PAPER)
    page.insert_text((MARGIN, 44), "PDF STUDIO · SAMPLE", fontname="hebo", fontsize=8, color=ACCENT)
    page.insert_text((PAGE_W - MARGIN - 86, 44), label.upper(), fontname="helv", fontsize=8, color=FAINT)
    page.draw_line(
        fitz.Point(MARGIN, 54),
        fitz.Point(PAGE_W - MARGIN, 54),
        color=LINE,
        width=0.6,
    )
    _footer(page, number, total, "PDF Studio sample · synthetic content", show_total=show_total)
    return page


def _heading(page: fitz.Page, y: float, text: str, *, size: float = 27) -> float:
    page.insert_text((MARGIN, y), text, fontname="hebo", fontsize=size, color=INK)
    return y + size * 1.35


def _subheading(page: fitz.Page, y: float, text: str) -> float:
    page.insert_text((MARGIN, y), text, fontname="hebo", fontsize=12, color=ACCENT)
    return y + 20


def _paragraph(
    page: fitz.Page,
    y: float,
    text: str,
    *,
    width: float | None = None,
    size: float = 10.5,
    color: tuple[float, float, float] = MUTED,
    leading: float = 1.55,
) -> float:
    rect = fitz.Rect(MARGIN, y, PAGE_W - MARGIN if width is None else MARGIN + width, PAGE_H - 70)
    return page.insert_textbox(
        rect,
        text,
        fontname="helv",
        fontsize=size,
        color=color,
        align=fitz.TEXT_ALIGN_LEFT,
        lineheight=leading,
    )


def _bullet_list(page: fitz.Page, y: float, items: list[str], *, size: float = 10.5) -> float:
    for item in items:
        page.draw_circle((MARGIN + 3, y - 3.5), 2.2, color=None, fill=ACCENT)
        used = page.insert_textbox(
            fitz.Rect(MARGIN + 16, y - 14, PAGE_W - MARGIN, y + 80),
            item,
            fontname="helv",
            fontsize=size,
            color=MUTED,
            lineheight=1.45,
        )
        lines = max(1, int((14 - used) / 14) + 1) if used < 0 else 1
        y += 15 + (lines - 1) * 14
    return y


def _label_value(page: fitz.Page, y: float, label: str, value: str) -> None:
    page.insert_text((MARGIN, y), label.upper(), fontname="hebo", fontsize=7.5, color=FAINT)
    page.insert_text((MARGIN, y + 16), value, fontname="helv", fontsize=10, color=INK)


def make_welcome() -> Path:
    document = fitz.open()
    total = 5

    page = _new_page(document, 1, total, "Welcome")
    page.draw_rect(fitz.Rect(MARGIN, 92, PAGE_W - MARGIN, 104), color=None, fill=ACCENT)
    y = _heading(page, 158, "A calmer place", size=35)
    y = _heading(page, y + 4, "for your PDFs.", size=35)
    y = _paragraph(
        page,
        y + 10,
        "Read, review, organise, sign and protect documents in one local-first "
        "workspace. Your files stay on this device unless you explicitly share them.",
        width=410,
        size=12,
        color=MUTED,
    )
    card_y = y + 28
    page.draw_rect(
        fitz.Rect(MARGIN, card_y, PAGE_W - MARGIN, card_y + 142),
        color=LINE,
        fill=(1, 1, 1),
        width=0.8,
    )
    page.insert_text((MARGIN + 20, card_y + 29), "TRY THESE FIRST", fontname="hebo", fontsize=8, color=ACCENT)
    demos = [
        ("Read", "Open a page, select text, and search the whole document."),
        ("Comment", "Highlight a phrase or attach a note to a passage."),
        ("Organise", "Reorder, rotate, duplicate, or extract pages."),
        ("Fill & Sign", "Complete supported form fields and place a signature image."),
    ]
    row_y = card_y + 54
    for title, detail in demos:
        page.insert_text((MARGIN + 20, row_y), title, fontname="hebo", fontsize=10, color=INK)
        page.insert_text((MARGIN + 105, row_y), detail, fontname="helv", fontsize=8.8, color=MUTED)
        row_y += 22
    page.insert_text(
        (MARGIN, PAGE_H - 88),
        "Everything in this preview runs locally. No account is required.",
        fontname="helv",
        fontsize=9,
        color=FAINT,
    )

    page = _new_page(document, 2, total, "Reading & review")
    y = _heading(page, 104, "Read closely.", size=29)
    y = _paragraph(
        page,
        y + 2,
        "The reader uses crisp, off-thread rendering. Scroll continuously or turn "
        "pages one at a time. The sidebar keeps thumbnails, bookmarks, comments and "
        "attachments within reach without covering the page.",
        width=450,
        size=11,
    )
    y += 20
    y = _subheading(page, y, "Annotate without leaving the page")
    y = _bullet_list(
        page,
        y,
        [
            "Select text with the pointer, then choose highlight, underline or strikethrough.",
            "Drop notes, text boxes and freehand ink directly on the page.",
            "Comment cards retain author, colour and content; everything can be flattened later.",
            "Search results jump to the exact line, including documents with many pages.",
        ],
    )
    y += 12
    page.draw_rect(fitz.Rect(MARGIN, y, PAGE_W - MARGIN, y + 92), color=None, fill=ACCENT_SOFT)
    page.insert_text((MARGIN + 18, y + 27), "A note on safety", fontname="hebo", fontsize=11, color=ACCENT)
    page.insert_textbox(
        fitz.Rect(MARGIN + 18, y + 38, PAGE_W - MARGIN - 18, y + 80),
        "Saving writes a temporary file first and replaces the original only after validation. "
        "The previous version is kept as a .bak copy when the setting is enabled.",
        fontname="helv",
        fontsize=9.2,
        color=INK,
        lineheight=1.35,
    )

    page = _new_page(document, 3, total, "Organise")
    y = _heading(page, 104, "Put pages in order.", size=29)
    y = _paragraph(
        page,
        y + 2,
        "The organise view is a page grid, not a list of filenames. Select pages, "
        "rotate them, duplicate them, or drag a file in to append its pages.",
        width=440,
        size=11,
    )
    y += 22
    headers = ["Task", "Where", "Result"]
    widths = [200, 150, 130]
    row_y = y
    x = MARGIN
    for header, width in zip(headers, widths):
        page.insert_text((x, row_y), header.upper(), fontname="hebo", fontsize=7.5, color=FAINT)
        x += width
    page.draw_line(fitz.Point(MARGIN, row_y + 7), fitz.Point(PAGE_W - MARGIN, row_y + 7), color=LINE, width=0.6)
    rows = [
        ("Reorder or move", "Organise", "New page order"),
        ("Rotate or delete", "Organise", "Changed page content"),
        ("Extract selection", "Organise", "A new PDF copy"),
        ("Append a PDF", "Organise", "Pages added to the end"),
    ]
    row_y += 27
    for row in rows:
        x = MARGIN
        for value, width in zip(row, widths):
            page.insert_text((x, row_y), value, fontname="helv", fontsize=9.5, color=MUTED)
            x += width
        page.draw_line(
            fitz.Point(MARGIN, row_y + 8),
            fitz.Point(PAGE_W - MARGIN, row_y + 8),
            color=LINE,
            width=0.4,
        )
        row_y += 29
    page.insert_text(
        (MARGIN, row_y + 24),
        "Undo works for document operations. A save prompt appears before closing a changed file.",
        fontname="helv",
        fontsize=9,
        color=FAINT,
    )

    page = _new_page(document, 4, total, "Convert")
    y = _heading(page, 104, "Convert, honestly.", size=29)
    y = _paragraph(
        page,
        y + 2,
        "Tools that need external software say so before doing any work. The preview "
        "does not silently upload a document to a conversion service.",
        width=450,
        size=11,
    )
    y += 24
    tools = [
        ("Merge & split", "Built in", "Combine PDFs or split by page ranges."),
        ("Images to PDF", "Built in", "Choose a page size and assemble image pages."),
        ("Compress a copy", "Built in", "Rebuild a copy; the open file is untouched."),
        ("OCR", "Tesseract required", "Adds a searchable text layer to a copy."),
        ("Office to PDF", "LibreOffice required", "Uses a local LibreOffice installation."),
    ]
    for title, status, detail in tools:
        page.insert_text((MARGIN, y), title, fontname="hebo", fontsize=10.5, color=INK)
        page.insert_text((MARGIN + 142, y), status, fontname="helv", fontsize=8.5, color=ACCENT if status == "Built in" else MUTED)
        page.insert_text((MARGIN + 245, y), detail, fontname="helv", fontsize=8.8, color=MUTED)
        y += 26
    page.draw_rect(fitz.Rect(MARGIN, y + 6, PAGE_W - MARGIN, y + 70), color=LINE, fill=(1, 1, 1), width=0.7)
    page.insert_text((MARGIN + 16, y + 29), "Limitations are a feature", fontname="hebo", fontsize=10, color=INK)
    page.insert_textbox(
        fitz.Rect(MARGIN + 16, y + 38, PAGE_W - MARGIN - 16, y + 64),
        "Editing existing body text is not offered. Pixel signatures are not cryptographic signatures.",
        fontname="helv",
        fontsize=8.8,
        color=MUTED,
    )

    page = _new_page(document, 5, total, "Local-first")
    y = _heading(page, 104, "Your files, your device.", size=29)
    y = _paragraph(
        page,
        y + 2,
        "This sample document was generated locally. It contains synthetic text and "
        "no personal information. Use it to try selection, search, annotations and the "
        "compare workflow without risking a real document.",
        width=450,
        size=11,
    )
    y += 26
    _label_value(page, y, "Sample created", "For PDF Studio development preview")
    _label_value(page, y + 62, "Engine", "PyMuPDF")
    _label_value(page, y + 124, "Data", "Synthetic; safe to edit")
    page.draw_rect(fitz.Rect(MARGIN, y + 186, PAGE_W - MARGIN, y + 252), color=None, fill=ACCENT_SOFT)
    page.insert_text(
        (MARGIN + 18, y + 214),
        "Start with the welcome sample, then open compare-before.pdf",
        fontname="hebo",
        fontsize=9.5,
        color=ACCENT,
    )
    page.insert_text(
        (MARGIN + 18, y + 232),
        "and compare it with compare-after.pdf in Convert.",
        fontname="helv",
        fontsize=9.2,
        color=ACCENT,
    )

    output = SAMPLES / "welcome.pdf"
    document.set_metadata(
        {
            "title": "PDF Studio - welcome sample",
            "author": "PDF Studio",
            "subject": "A synthetic document for trying the reader",
            "keywords": "PDF Studio, sample, local-first",
            "creator": "scripts/make_samples.py",
            "producer": "PyMuPDF",
        }
    )
    document.save(output, garbage=3, deflate=True)
    document.close()
    return output


def make_forms() -> Path:
    document = fitz.open()
    total = 2
    page = _new_page(document, 1, total, "Project intake")
    y = _heading(page, 104, "Project intake", size=29)
    y = _paragraph(
        page,
        y + 2,
        "This synthetic form exercises text, checkbox and choice widgets. "
        "Tab between fields and confirm that values persist when you save a copy.",
        width=440,
        size=10.5,
    )
    fields = [
        (y + 24, "Full name", "full_name", "text", ""),
        (y + 78, "Email address", "email", "text", ""),
        (y + 132, "Organisation", "organisation", "text", ""),
        (y + 186, "Project title", "project_title", "text", ""),
    ]
    for top, label, name, _kind, value in fields:
        page.insert_text((MARGIN, top), label, fontname="hebo", fontsize=8, color=FAINT)
        rect = fitz.Rect(MARGIN, top + 7, PAGE_W - MARGIN, top + 35)
        widget = fitz.Widget()
        widget.field_name = name
        widget.field_label = label
        widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
        widget.rect = rect
        widget.text_font = "Helv"
        widget.text_fontsize = 10
        widget.field_value = value
        widget.border_width = 0.7
        widget.border_color = (0.62, 0.60, 0.56)
        widget.fill_color = (1, 1, 1)
        page.add_widget(widget)

    y += 244
    page.insert_text((MARGIN, y + 18), "Priority", fontname="hebo", fontsize=8, color=FAINT)
    combo = fitz.Widget()
    combo.field_name = "priority"
    combo.field_label = "Priority"
    combo.field_type = fitz.PDF_WIDGET_TYPE_COMBOBOX
    combo.choice_values = ["Low", "Normal", "High", "Urgent"]
    combo.field_value = "Normal"
    combo.rect = fitz.Rect(MARGIN, y + 26, MARGIN + 200, y + 54)
    combo.text_font = "Helv"
    combo.text_fontsize = 10
    combo.border_width = 0.7
    combo.border_color = (0.62, 0.60, 0.56)
    combo.fill_color = (1, 1, 1)
    page.add_widget(combo)

    check = fitz.Widget()
    check.field_name = "newsletter"
    check.field_label = "Send a local newsletter"
    check.field_type = fitz.PDF_WIDGET_TYPE_CHECKBOX
    check.rect = fitz.Rect(MARGIN, y + 80, MARGIN + 15, y + 95)
    check.field_value = False
    check.border_width = 0.8
    check.border_color = (0.62, 0.60, 0.56)
    check.fill_color = (1, 1, 1)
    page.add_widget(check)
    page.insert_text((MARGIN + 24, y + 91), "Send a local newsletter", fontname="helv", fontsize=9.5, color=MUTED)

    page.insert_text((MARGIN, y + 137), "Notes", fontname="hebo", fontsize=8, color=FAINT)
    notes = fitz.Widget()
    notes.field_name = "notes"
    notes.field_label = "Notes"
    notes.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    notes.field_flags = fitz.PDF_TX_FIELD_IS_MULTILINE
    notes.rect = fitz.Rect(MARGIN, y + 145, PAGE_W - MARGIN, y + 235)
    notes.text_font = "Helv"
    notes.text_fontsize = 10
    notes.border_width = 0.7
    notes.border_color = (0.62, 0.60, 0.56)
    notes.fill_color = (1, 1, 1)
    page.add_widget(notes)

    page = _new_page(document, 2, total, "Form notes")
    y = _heading(page, 104, "A note about forms", size=27)
    _paragraph(
        page,
        y + 4,
        "Values entered here are stored as PDF form-field values, not flattened into "
        "the page unless you explicitly flatten annotations. Signature fields and "
        "cryptographic signing are outside this preview. An image signature is only "
        "an appearance on the page.\n\n"
        "If a form is read-only or uses an unusual field type, the field inspector "
        "reports that honestly instead of guessing.",
        width=440,
        size=11,
    )

    output = SAMPLES / "project-form.pdf"
    document.set_metadata(
        {
            "title": "Project intake (sample form)",
            "author": "PDF Studio",
            "subject": "Synthetic PDF form fields",
            "creator": "scripts/make_samples.py",
            "producer": "PyMuPDF",
        }
    )
    document.save(output, garbage=3, deflate=True)
    document.close()
    return output


def _pillow_page(text_lines: list[tuple[str, int, str]], filename: Path) -> None:
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1240, 154), fill="#f1eee7")
    draw.text((90, 52), "SCANNED FIELD NOTES", fill="#6d6961", font=ImageFont.truetype(FONT_BOLD, 24))
    y = 248
    for line, size, color in text_lines:
        font = ImageFont.truetype(FONT_REGULAR, size)
        draw.text((100, y), line, fill=color, font=font)
        y += int(size * 1.7)
    draw.line((100, 1546, 1140, 1546), fill="#d8d2c7", width=2)
    draw.text((100, 1588), "SYNTHETIC SCAN · no personal data", fill="#969187", font=ImageFont.truetype(FONT_REGULAR, 22))
    image.save(filename, quality=92)


def make_scan() -> Path:
    scan_path = IMAGES / "scan-notes.png"
    _pillow_page(
        [
            ("Field notes", 54, "#211f1b"),
            ("", 10, "#211f1b"),
            ("The text on this page is pixels, not a text layer.", 27, "#4e4a44"),
            ("RapidOCR adds a searchable layer locally, with no cloud upload.", 27, "#4e4a44"),
            ("", 10, "#211f1b"),
            ("1.  Check the site boundary before the survey.", 30, "#211f1b"),
            ("2.  Photograph the north elevation at midday.", 30, "#211f1b"),
            ("3.  Mark damp patches on the lower floor plan.", 30, "#211f1b"),
            ("", 10, "#211f1b"),
            ("Signed off by the field team.", 27, "#6d6961"),
        ],
        scan_path,
    )
    document = fitz.open()
    # This sample must genuinely have no text layer. Do not use _new_page()
    # here: it would add vector header/footer text on top of the scan image and
    # make OCR skip the page because PyMuPDF already sees extractable text.
    page = document.new_page(width=PAGE_W, height=PAGE_H)
    page.draw_rect(page.rect, color=None, fill=PAPER)
    page.insert_image(
        fitz.Rect(0, 0, PAGE_W, PAGE_H),
        filename=str(scan_path),
        keep_proportion=True,
    )
    output = SAMPLES / "scan-without-text.pdf"
    document.set_metadata(
        {
            "title": "Scanned field notes (image only)",
            "author": "PDF Studio",
            "subject": "Synthetic image-only PDF for OCR testing",
            "creator": "scripts/make_samples.py",
            "producer": "PyMuPDF",
        }
    )
    document.save(output, garbage=3, deflate=True)
    document.close()
    return output


def make_compare_pair() -> tuple[Path, Path]:
    def base_page(document, number, total, label, title, body, *, stamp: bool = False):
        page = _new_page(document, number, total, label, show_total=False)
        y = _heading(page, 112, title, size=30)
        _paragraph(page, y + 4, body, width=440, size=11)
        if stamp:
            page.draw_rect(fitz.Rect(PAGE_W - MARGIN - 140, 150, PAGE_W - MARGIN, 194), color=ACCENT, fill=ACCENT_SOFT)
            page.insert_text((PAGE_W - MARGIN - 124, 178), "REVIEWED", fontname="hebo", fontsize=16, color=ACCENT)
        return page

    before = fitz.open()
    pages = [
        (
            "Proposal",
            "Draft proposal",
            "This first draft describes a neighbourhood library with a reading room, "
            "a small workshop and a covered courtyard. The budget assumes a spring start.",
            False,
        ),
        (
            "Scope",
            "Scope of work",
            "The project includes schematic design, a planning application, and a "
            "construction set. Structural and services engineering are separate fees.",
            False,
        ),
        (
            "Review",
            "Review notes",
            "The design review asked for clearer wayfinding at the entrance and a "
            "quieter study area on the upper floor.",
            False,
        ),
        (
            "Appendix",
            "Appendix A",
            "This appendix is present only in the earlier draft. It lists the original "
            "room schedule and is removed before the revision is issued.",
            False,
        ),
    ]
    for index, (label, title, body, stamp) in enumerate(pages, start=1):
        base_page(before, index, len(pages), label, title, body, stamp=stamp)

    after = fitz.open()
    revised = [
        (
            "Proposal",
            "Draft proposal",
            "This second draft describes a neighbourhood library with a reading room, "
            "a larger workshop and a covered courtyard. The budget assumes an autumn start.",
            False,
        ),
        (
            "Scope",
            "Scope of work",
            "The project includes schematic design, a planning application, and a "
            "construction set. Structural and services engineering are separate fees.",
            False,
        ),
        (
            "Review",
            "Review notes",
            "The design review asked for clearer wayfinding at the entrance and a "
            "quieter study area on the upper floor.",
            True,
        ),
    ]
    for index, (label, title, body, stamp) in enumerate(revised, start=1):
        base_page(after, index, len(revised), label, title, body, stamp=stamp)

    for document, name, title in (
        (before, "compare-before.pdf", "Library proposal - first draft"),
        (after, "compare-after.pdf", "Library proposal - second draft"),
    ):
        document.set_metadata(
            {
                "title": title,
                "author": "PDF Studio",
                "subject": "Synthetic document for comparing two drafts",
                "creator": "scripts/make_samples.py",
                "producer": "PyMuPDF",
            }
        )
        document.save(SAMPLES / name, garbage=3, deflate=True)
        document.close()
    return SAMPLES / "compare-before.pdf", SAMPLES / "compare-after.pdf"


def make_convert_images() -> list[Path]:
    outputs: list[Path] = []
    for index, (caption, background, ink) in enumerate(
        [
            ("North elevation", "#dcebe7", "#235851"),
            ("Courtyard study", "#f6e3e0", "#7d3029"),
        ],
        start=1,
    ):
        image = Image.new("RGB", (1400, 900), background)
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 50, 1350, 850), outline=ink, width=3)
        draw.line((100, 700, 1300, 700), fill=ink, width=3)
        draw.rectangle((180, 300, 520, 700), outline=ink, width=3)
        draw.rectangle((620, 220, 1180, 700), outline=ink, width=3)
        draw.text(
            (100, 100),
            f"{index:02d}",
            fill=ink,
            font=ImageFont.truetype(FONT_BOLD, 52),
        )
        draw.text(
            (100, 760),
            caption,
            fill=ink,
            font=ImageFont.truetype(FONT_REGULAR, 34),
        )
        output = IMAGES / f"conversion-{index}.png"
        image.save(output)
        outputs.append(output)
    return outputs


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    IMAGES.mkdir(parents=True, exist_ok=True)
    made = [
        make_welcome(),
        make_forms(),
        make_scan(),
        *make_compare_pair(),
        *make_convert_images(),
    ]
    print("Created:")
    for path in made:
        print(f"  {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
