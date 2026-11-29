"""Workflow dialogs for open, merge, convert, protect, sign and settings."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import APP_CREDIT, APP_TAGLINE, SUPPORT_EMAIL, __version__, icons
from pdf_studio.core.types import (
    Metadata,
    PDF_PERM_ACCESSIBILITY,
    PDF_PERM_ANNOTATE,
    PDF_PERM_ASSEMBLE,
    PDF_PERM_COPY,
    PDF_PERM_FORM,
    PDF_PERM_MODIFY,
    PDF_PERM_PRINT,
    PDF_PERM_PRINT_HQ,
    PdfSecurityInfo,
)
from pdf_studio.legal import documents as legal_documents
from pdf_studio.services.document_import import (
    IMPORT_FILTER,
    can_import,
    import_capabilities,
)
from pdf_studio.services.ocr import (
    ocr_available,
    ocr_engine_description,
    ocr_engine_label,
    rapidocr_available,
    refresh_ocr_backends,
    tesseract_available,
    tesseract_runtime,
)
from pdf_studio.storage.recovery import RecoveryEntry
from pdf_studio.storage.settings import Settings
from pdf_studio.theme import palette
from pdf_studio.ui.widgets import SectionLabel, icon_button

# Fixed size for text placed on a page. PDF text does not reflow, so there is
# no word-processor style size picker in the text dialogs.
TEXT_PLACEMENT_SIZE = 12.0


def _primary(text: str, parent=None) -> QPushButton:
    btn = QPushButton(text, parent)
    btn.setObjectName("Primary")
    btn.setCursor(Qt.PointingHandCursor)
    # Never let a button steal the Enter key unless it is explicitly marked
    # as the default button by BaseDialog.add_accept().
    btn.setAutoDefault(False)
    return btn


def _plain(text: str, parent=None) -> QPushButton:
    btn = QPushButton(text, parent)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setAutoDefault(False)
    return btn


class BaseDialog(QDialog):
    def __init__(self, title: str, subtitle: str = "", parent=None, width: int = 520) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(width)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        heading = QLabel(title, self)
        heading.setStyleSheet("font-size: 18px; font-weight: 600;")
        root.addWidget(heading)
        if subtitle:
            sub = QLabel(subtitle, self)
            sub.setObjectName("Muted")
            sub.setWordWrap(True)
            root.addWidget(sub)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        root.addLayout(self.body, 1)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        self.footer.addStretch(1)
        root.addLayout(self.footer)
        self._root = root

    def add_cancel(self, text: str = "Cancel") -> QPushButton:
        btn = _plain(text, self)
        btn.clicked.connect(self.reject)
        self.footer.addWidget(btn)
        return btn

    def add_accept(self, text: str = "Continue", callback=None) -> QPushButton:
        btn = _primary(text, self)
        if callback is None:
            btn.clicked.connect(self.accept)
        else:
            btn.clicked.connect(callback)
        # The accept button is the only default in the dialog, so Enter
        # confirms it instead of triggering Cancel or a Browse button.
        btn.setDefault(True)
        self.footer.addWidget(btn)
        return btn

    def form(self) -> QFormLayout:
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.body.addLayout(form)
        return form

    def path_row(self, label: str, default: str, *, directory: bool = False) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit(default, self)
        row.addWidget(edit, 1)
        btn = _plain("Browse…", self)
        row.addWidget(btn)

        def browse() -> None:
            if directory:
                path = QFileDialog.getExistingDirectory(self, label, edit.text() or str(Path.home()))
            else:
                path, _ = QFileDialog.getSaveFileName(self, label, edit.text(), "PDF documents (*.pdf)")
            if path:
                edit.setText(path)

        btn.clicked.connect(browse)
        self.body.addWidget(QLabel(label, self))
        self.body.addLayout(row)
        return edit


# --------------------------------------------------------------------- password
class PasswordDialog(QDialog):
    def __init__(self, filename: str, incorrect: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Password required")
        self.setModal(True)
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(11)
        title = QLabel("This document is protected", self)
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)
        name = QLabel(filename, self)
        name.setObjectName("Muted")
        layout.addWidget(name)
        message = QLabel(
            "Enter the document password to open it. The password is used locally and is never stored.",
            self,
        )
        message.setWordWrap(True)
        layout.addWidget(message)
        self.password = QLineEdit(self)
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Document password")
        self.password.setClearButtonEnabled(True)
        layout.addWidget(self.password)
        if incorrect:
            error = QLabel("That password did not match. Try again.", self)
            error.setObjectName("Error")
            layout.addWidget(error)
        self.show_password = QCheckBox("Show password", self)
        self.show_password.toggled.connect(
            lambda checked: self.password.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        layout.addWidget(self.show_password)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = _plain("Cancel", self)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        unlock = _primary("Unlock document", self)
        unlock.setDefault(True)
        unlock.clicked.connect(self.accept)
        buttons.addWidget(unlock)
        layout.addLayout(buttons)
        self.password.setFocus()

    @staticmethod
    def ask(parent, filename: str, incorrect: bool = False) -> str | None:
        dlg = PasswordDialog(filename, incorrect=incorrect, parent=parent)
        if dlg.exec() == QDialog.Accepted:
            return dlg.password.text()
        return None


# --------------------------------------------------------------------- metadata
class MetadataDialog(BaseDialog):
    def __init__(self, metadata: Metadata, parent=None) -> None:
        super().__init__(
            "Document details",
            "These values are stored as document metadata. They do not change the page content.",
            parent,
            width=540,
        )
        form = self.form()
        self.title_edit = QLineEdit(metadata.title, self)
        self.author_edit = QLineEdit(metadata.author, self)
        self.subject_edit = QLineEdit(metadata.subject, self)
        self.keywords_edit = QLineEdit(metadata.keywords, self)
        self.creator_edit = QLineEdit(metadata.creator, self)
        self.producer_edit = QLineEdit(metadata.producer, self)
        form.addRow("Title", self.title_edit)
        form.addRow("Author", self.author_edit)
        form.addRow("Subject", self.subject_edit)
        form.addRow("Keywords", self.keywords_edit)
        form.addRow("Creator", self.creator_edit)
        form.addRow("Producer", self.producer_edit)
        hint = QLabel("Leave fields blank to remove them. Use Protect → Clean metadata for a full scrub.", self)
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Save details", self._accept)
        self._metadata = metadata

    def _accept(self) -> None:
        self.accept()

    def result_metadata(self) -> Metadata:
        return Metadata(
            title=self.title_edit.text().strip(),
            author=self.author_edit.text().strip(),
            subject=self.subject_edit.text().strip(),
            keywords=self.keywords_edit.text().strip(),
            creator=self.creator_edit.text().strip(),
            producer=self.producer_edit.text().strip(),
            creation_date=self._metadata.creation_date,
            mod_date=self._metadata.mod_date,
            format=self._metadata.format,
        )


# --------------------------------------------------------------------- merge
class MergeDialog(BaseDialog):
    def __init__(self, parent=None, initial: list[str] | None = None) -> None:
        super().__init__(
            "Merge PDFs",
            "Combine documents in the order shown. The source files are never modified.",
            parent,
            width=590,
        )
        self.list = QListWidget(self)
        self.list.setMinimumHeight(180)
        self.body.addWidget(self.list)
        row = QHBoxLayout()
        add = _plain("Add PDFs…", self)
        add.clicked.connect(self._add)
        remove = _plain("Remove", self)
        remove.clicked.connect(self._remove)
        up = icon_button("arrow-up", "Move up", size=14, button_size=28)
        up.clicked.connect(lambda: self._move(-1))
        down = icon_button("arrow-down", "Move down", size=14, button_size=28)
        down.clicked.connect(lambda: self._move(1))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        row.addWidget(up)
        row.addWidget(down)
        self.body.addLayout(row)
        self.output = self.path_row("Save merged PDF as", str(Path.home() / "merged.pdf"))
        self.add_cancel()
        self.add_accept("Merge", self._accept)
        for path in initial or []:
            if path:
                self.list.addItem(path)

    def _add(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", "", "PDF documents (*.pdf)")
        for path in paths:
            self.list.addItem(path)

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        target = row + delta
        if 0 <= target < self.list.count():
            item = self.list.takeItem(row)
            self.list.insertItem(target, item)
            self.list.setCurrentRow(target)

    def _accept(self) -> None:
        paths = [self.list.item(i).text() for i in range(self.list.count())]
        if not paths:
            QMessageBox.warning(self, "No files", "Add at least one PDF to merge.")
            return
        output = self.output.text().strip()
        if not output:
            QMessageBox.warning(self, "No output", "Choose where to save the merged PDF.")
            return
        if not output.lower().endswith(".pdf"):
            output += ".pdf"
            self.output.setText(output)
        self.accept()


# ----------------------------------------------------------- images to PDF
class ImagesToPdfDialog(BaseDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Images to PDF",
            "Each image is placed on its own page with its aspect ratio preserved.",
            parent,
            width=570,
        )
        self.list = QListWidget(self)
        self.list.setMinimumHeight(160)
        self.body.addWidget(self.list)
        row = QHBoxLayout()
        add = _plain("Add images…", self)
        add.clicked.connect(self._add)
        remove = _plain("Remove", self)
        remove.clicked.connect(self._remove)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        combo_label = QLabel("Page size", self)
        row.addWidget(combo_label)
        self.page_size = QComboBox(self)
        self.page_size.addItem("Fit image", "fit")
        self.page_size.addItem("A4", "a4")
        self.page_size.addItem("Letter", "letter")
        row.addWidget(self.page_size)
        self.body.addLayout(row)
        self.output = self.path_row("Save PDF as", str(Path.home() / "images.pdf"))
        self.add_cancel()
        self.add_accept("Create PDF", self._accept)

    def _add(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add images", "", "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)"
        )
        for path in paths:
            self.list.addItem(path)

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _accept(self) -> None:
        if self.list.count() == 0:
            QMessageBox.warning(self, "No images", "Add at least one image.")
            return
        output = self.output.text().strip()
        if not output:
            QMessageBox.warning(self, "No output", "Choose where to save the PDF.")
            return
        if not output.lower().endswith(".pdf"):
            output += ".pdf"
            self.output.setText(output)
        self.accept()


# ------------------------------------------------------------- import to PDF
class ImportPdfDialog(BaseDialog):
    """Collect files and conversion options for Word/Excel/text/image import."""

    def __init__(self, parent=None, initial: list[str] | None = None) -> None:
        super().__init__(
            "Import files to PDF",
            "Convert Word, Excel, PowerPoint, text, HTML and images into PDF. "
            "The original files are never modified.",
            parent,
            width=640,
        )
        capabilities = import_capabilities()
        self.list = QListWidget(self)
        self.list.setMinimumHeight(155)
        self.body.addWidget(self.list)
        row = QHBoxLayout()
        add = _plain("Add files…", self)
        add.clicked.connect(self._add)
        remove = _plain("Remove", self)
        remove.clicked.connect(self._remove)
        up = icon_button("arrow-up", "Move up", size=14, button_size=28)
        up.clicked.connect(lambda: self._move(-1))
        down = icon_button("arrow-down", "Move down", size=14, button_size=28)
        down.clicked.connect(lambda: self._move(1))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        row.addWidget(up)
        row.addWidget(down)
        self.body.addLayout(row)

        self.combine = QCheckBox("Combine all files into one PDF", self)
        self.combine.toggled.connect(self._update_output_mode)
        self.body.addWidget(self.combine)

        form = self.form()
        self.page_size = QComboBox(self)
        self.page_size.addItem("Automatic (from the source)", "auto")
        self.page_size.addItem("A4", "a4")
        self.page_size.addItem("US Letter", "letter")
        form.addRow("Page size", self.page_size)
        self.orientation = QComboBox(self)
        self.orientation.addItem("Automatic", "auto")
        self.orientation.addItem("Portrait", "portrait")
        self.orientation.addItem("Landscape", "landscape")
        form.addRow("Orientation", self.orientation)
        self.engine = QComboBox(self)
        self.engine.addItem("Automatic (best available)", "auto")
        self.engine.addItem("Built-in converter", "native")
        self.engine.addItem("LibreOffice", "libreoffice")
        if not capabilities.get("libreoffice"):
            index = self.engine.findData("libreoffice")
            if index >= 0:
                self.engine.model().item(index).setEnabled(False)
        form.addRow("Conversion engine", self.engine)

        if capabilities.get("libreoffice"):
            engine_note = (
                "LibreOffice is available and will be used automatically for "
                "Office files. The built-in converter remains available."
            )
        else:
            engine_note = (
                "LibreOffice was not found. The built-in converter handles DOCX, "
                "XLSX, PPTX, text, HTML and images. Legacy DOC, XLS, PPT, ODT, "
                "ODS, ODP and RTF files still need LibreOffice."
            )
        note = QLabel(engine_note, self)
        note.setObjectName("Hint")
        note.setWordWrap(True)
        self.body.addWidget(note)

        self.output = QLineEdit(self)
        self._output_label = QLabel("Save PDF as", self)
        out_row = QHBoxLayout()
        out_row.addWidget(self.output, 1)
        self._browse = _plain("Browse…", self)
        self._browse.clicked.connect(self._browse_output)
        out_row.addWidget(self._browse)
        self.body.addWidget(self._output_label)
        self.body.addLayout(out_row)
        out_hint = QLabel(
            "Batch imports write collision-safe PDF names into the chosen folder. "
            "A combined import writes one PDF.",
            self,
        )
        out_hint.setObjectName("Hint")
        out_hint.setWordWrap(True)
        self.body.addWidget(out_hint)

        self.add_cancel()
        self.add_accept("Import to PDF", self._accept)
        for path in initial or []:
            if str(path).strip():
                self.list.addItem(str(path))
        self.list.model().rowsInserted.connect(self._update_output_mode)
        self.list.model().rowsRemoved.connect(self._update_output_mode)
        self._update_output_mode(force=True)

    # ----------------------------------------------------------------- inputs
    def _add(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add files to import", "", IMPORT_FILTER
        )
        for path in paths:
            existing = {
                self.list.item(index).text() for index in range(self.list.count())
            }
            if path not in existing:
                self.list.addItem(path)

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        target = row + delta
        if 0 <= target < self.list.count():
            item = self.list.takeItem(row)
            self.list.insertItem(target, item)
            self.list.setCurrentRow(target)

    def sources(self) -> list[str]:
        return [self.list.item(index).text() for index in range(self.list.count())]

    # ---------------------------------------------------------------- output
    def _file_mode(self) -> bool:
        return self.combine.isChecked() or self.list.count() == 1

    def _default_output(self) -> str:
        sources = self.sources()
        first = Path(sources[0]) if sources else None
        folder = first.parent if first is not None else Path.home()
        name = first.stem if first is not None else "Imported document"
        return str(folder / f"{name}.pdf") if self._file_mode() else str(folder)

    def _update_output_mode(self, *_args, force: bool = False) -> None:
        if not hasattr(self, "output"):
            return
        old_default = getattr(self, "_last_default", "")
        current = self.output.text().strip()
        mode_changed = getattr(self, "_last_file_mode", None) != self._file_mode()
        if force or not current or current == old_default or mode_changed:
            self._last_default = self._default_output()
            self.output.setText(self._last_default)
        else:
            self._last_default = self._default_output()
        self._last_file_mode = self._file_mode()
        self._output_label.setText(
            "Save combined PDF as" if self.combine.isChecked() else
            ("Save PDF as" if self._file_mode() else "Output folder")
        )
        self._browse.setText("Browse…")

    def _browse_output(self) -> None:
        current = self.output.text().strip()
        if self._file_mode():
            initial = current if current else self._default_output()
            path, _ = QFileDialog.getSaveFileName(
                self, "Save imported PDF", initial, "PDF documents (*.pdf)"
            )
            if path:
                self.output.setText(self._ensure_suffix(path))
        else:
            initial = current if current else str(Path.home())
            path = QFileDialog.getExistingDirectory(
                self, "Choose output folder", initial
            )
            if path:
                self.output.setText(path)

    @staticmethod
    def _ensure_suffix(path: str) -> str:
        return path if path.lower().endswith(".pdf") else f"{path}.pdf"

    def _accept(self) -> None:
        sources = self.sources()
        if not sources:
            QMessageBox.warning(self, "No files", "Add at least one file to import.")
            return
        missing = [path for path in sources if not Path(path).expanduser().is_file()]
        if missing:
            QMessageBox.warning(
                self,
                "File not found",
                f"{Path(missing[0]).name} no longer exists. Remove it and try again.",
            )
            return
        unsupported = [path for path in sources if not can_import(path)]
        if unsupported:
            QMessageBox.warning(
                self,
                "Unsupported file",
                f"{Path(unsupported[0]).name} cannot be imported. "
                "Choose Word, Excel, PowerPoint, text, HTML or an image.",
            )
            return
        output = self.output.text().strip()
        if not output:
            QMessageBox.warning(
                self,
                "No output",
                "Choose a PDF file name or output folder.",
            )
            return
        if self._file_mode():
            output = self._ensure_suffix(output)
            self.output.setText(output)
            if Path(output).expanduser().is_dir():
                QMessageBox.warning(
                    self,
                    "File name needed",
                    "Choose a PDF file name, not a folder, for this import.",
                )
                return
        self.accept()

    def values(self) -> dict[str, object]:
        return {
            "paths": self.sources(),
            "combine": self.combine.isChecked(),
            "output": self.output.text().strip(),
            "file_mode": self._file_mode(),
            "page_size": str(self.page_size.currentData() or "auto"),
            "orientation": str(self.orientation.currentData() or "auto"),
            "engine": str(self.engine.currentData() or "auto"),
        }


# ----------------------------------------------------------- PDF to images
class PdfToImagesDialog(BaseDialog):
    def __init__(self, source_name: str, default_stem: str, parent=None) -> None:
        super().__init__(
            "Export pages as images",
            f"Render every page of {source_name} to image files. The PDF is not modified.",
            parent,
            width=540,
        )
        form = self.form()
        self.format = QComboBox(self)
        self.format.addItem("PNG", "png")
        self.format.addItem("JPEG", "jpg")
        form.addRow("Format", self.format)
        self.dpi = QComboBox(self)
        for value in (96, 150, 300, 600):
            self.dpi.addItem(f"{value} DPI", value)
        self.dpi.setCurrentIndex(1)
        form.addRow("Resolution", self.dpi)
        self.output_dir = QLineEdit(str(Path.home() / f"{default_stem}_images"), self)
        row = QHBoxLayout()
        row.addWidget(self.output_dir, 1)
        browse = _plain("Browse…", self)
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        self.body.addWidget(QLabel("Output folder", self))
        self.body.addLayout(row)
        hint = QLabel("All pages are exported. Large documents may take a moment.", self)
        hint.setObjectName("Hint")
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Export images", self._accept)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Output folder", self.output_dir.text())
        if path:
            self.output_dir.setText(path)

    def _accept(self) -> None:
        if not self.output_dir.text().strip():
            QMessageBox.warning(self, "No folder", "Choose an output folder.")
            return
        self.accept()


# --------------------------------------------------------------------- split
class SplitDialog(BaseDialog):
    def __init__(self, page_count: int, default_stem: str, parent=None) -> None:
        super().__init__(
            "Split document",
            f"Create separate PDF files from {page_count} pages. Sources remain untouched.",
            parent,
            width=560,
        )
        self.page_count = page_count
        self.every_page = QRadioButton("One file per page", self)
        self.every_page.setChecked(True)
        self.every_n = QRadioButton("Every", self)
        self.n_spin = QSpinBox(self)
        self.n_spin.setRange(1, max(1, page_count))
        self.n_spin.setValue(5)
        row = QHBoxLayout()
        row.addWidget(self.every_n)
        row.addWidget(self.n_spin)
        row.addWidget(QLabel("pages", self))
        row.addStretch(1)
        self.custom = QRadioButton("Custom ranges", self)
        self.ranges = QLineEdit(self)
        self.ranges.setPlaceholderText("e.g. 1-3, 5, 8-10")
        self.body.addWidget(self.every_page)
        self.body.addLayout(row)
        self.body.addWidget(self.custom)
        self.body.addWidget(self.ranges)
        hint = QLabel("Pages are 1-based. Ranges are inclusive.", self)
        hint.setObjectName("Hint")
        self.body.addWidget(hint)
        self.output_dir = QLineEdit(str(Path.home() / f"{default_stem}_split"), self)
        browse = _plain("Browse…", self)
        browse.clicked.connect(self._browse)
        out_row = QHBoxLayout()
        out_row.addWidget(self.output_dir, 1)
        out_row.addWidget(browse)
        self.body.addWidget(QLabel("Output folder", self))
        self.body.addLayout(out_row)
        self.add_cancel()
        self.add_accept("Split PDF", self._accept)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Output folder", self.output_dir.text())
        if path:
            self.output_dir.setText(path)

    def _parse_ranges(self) -> list[tuple[int, int]] | None:
        if self.every_page.isChecked():
            return [(i, i) for i in range(self.page_count)]
        if self.every_n.isChecked():
            n = self.n_spin.value()
            return [(i, min(i + n - 1, self.page_count - 1)) for i in range(0, self.page_count, n)]
        ranges: list[tuple[int, int]] = []
        raw = self.ranges.text().strip()
        if not raw:
            QMessageBox.warning(self, "No ranges", "Enter page ranges such as 1-3, 5, 8-10.")
            return None
        for part in re.split(r"[,\s]+", raw):
            if not part:
                continue
            if "-" in part:
                a, _, b = part.partition("-")
                try:
                    start, end = int(a), int(b)
                except ValueError:
                    QMessageBox.warning(self, "Invalid range", f"'{part}' is not a valid page range.")
                    return None
            else:
                try:
                    start = end = int(part)
                except ValueError:
                    QMessageBox.warning(self, "Invalid range", f"'{part}' is not a page number.")
                    return None
            if not (1 <= start <= end <= self.page_count):
                QMessageBox.warning(
                    self, "Out of range", f"Range '{part}' must be between 1 and {self.page_count}."
                )
                return None
            ranges.append((start - 1, end - 1))
        if not ranges:
            QMessageBox.warning(self, "No ranges", "Enter at least one page range.")
            return None
        return ranges

    def _accept(self) -> None:
        if not self.output_dir.text().strip():
            QMessageBox.warning(self, "No folder", "Choose an output folder.")
            return
        if self._parse_ranges() is None:
            return
        self.accept()

    def result_ranges(self) -> list[tuple[int, int]]:
        ranges = self._parse_ranges()
        return ranges or []


# -------------------------------------------------------------------- protect
class ProtectDialog(BaseDialog):
    ENCRYPTION_FORMATS = [
        ("AES-256 (recommended)", "aes256"),
        ("AES-128 (compatibility)", "aes128"),
        ("RC4-128 (legacy, weak)", "rc4-128"),
    ]
    PERMISSION_PRESETS = [
        ("Custom permissions", "custom"),
        ("Read-only (no printing or copying)", "readonly"),
        ("Print only", "print"),
        ("Comments and forms allowed", "review"),
        ("Full access", "full"),
    ]

    def __init__(self, already_encrypted: bool = False, parent=None) -> None:
        super().__init__(
            "Protect document",
            "Write a protected copy. Choose an opening password, an owner "
            "password, encryption strength and the actions the copy allows.",
            parent,
            width=570,
        )
        self.remove_encryption = QCheckBox(
            "Remove existing password and permission restrictions", self
        )
        self.remove_encryption.setVisible(already_encrypted)
        if already_encrypted:
            self.body.addWidget(self.remove_encryption)
            self.remove_encryption.toggled.connect(self._update_state)

        form = self.form()
        self._protect_form = form
        self.require_open = QCheckBox(
            "Require a password to open this copy", self
        )
        self.require_open.setChecked(True)
        self.require_open.toggled.connect(self._update_state)
        form.addRow(self.require_open)

        self.password = QLineEdit(self)
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("At least 6 characters recommended")
        self.confirm = QLineEdit(self)
        self.confirm.setEchoMode(QLineEdit.Password)
        form.addRow("Open password", self.password)
        form.addRow("Confirm", self.confirm)

        self.separate_owner = QCheckBox(
            "Use a separate owner password to control permissions", self
        )
        self.separate_owner.toggled.connect(self._update_state)
        form.addRow(self.separate_owner)
        self.owner = QLineEdit(self)
        self.owner.setEchoMode(QLineEdit.Password)
        self.owner.setPlaceholderText(
            "Required when the copy opens without a password"
        )
        self.owner_confirm = QLineEdit(self)
        self.owner_confirm.setEchoMode(QLineEdit.Password)
        form.addRow("Owner password", self.owner)
        form.addRow("Owner confirm", self.owner_confirm)

        self.encryption = QComboBox(self)
        for label, value in self.ENCRYPTION_FORMATS:
            self.encryption.addItem(label, value)
        form.addRow("Encryption", self.encryption)

        self.preset = QComboBox(self)
        for label, value in self.PERMISSION_PRESETS:
            self.preset.addItem(label, value)
        self.preset.setCurrentIndex(len(self.PERMISSION_PRESETS) - 1)
        self.preset.currentIndexChanged.connect(self._apply_preset)
        form.addRow("Permission preset", self.preset)

        self.body.addWidget(SectionLabel("Allow", self))
        self.allow_print = QCheckBox("Printing (including high quality)", self)
        self.allow_print.setChecked(True)
        self.allow_modify = QCheckBox("Changing the document", self)
        self.allow_modify.setChecked(True)
        self.allow_copy = QCheckBox("Copying text and images", self)
        self.allow_copy.setChecked(True)
        self.allow_annotate = QCheckBox("Comments, forms and signatures", self)
        self.allow_annotate.setChecked(True)
        self.allow_access = QCheckBox("Accessibility extraction", self)
        self.allow_access.setChecked(True)
        self.allow_assemble = QCheckBox("Page assembly and bookmarks", self)
        self.allow_assemble.setChecked(True)
        grid = QHBoxLayout()
        left = QVBoxLayout()
        right = QVBoxLayout()
        left.addWidget(self.allow_print)
        left.addWidget(self.allow_modify)
        left.addWidget(self.allow_copy)
        right.addWidget(self.allow_annotate)
        right.addWidget(self.allow_access)
        right.addWidget(self.allow_assemble)
        grid.addLayout(left)
        grid.addLayout(right)
        self.body.addLayout(grid)
        warning = QLabel(
            "A lost password cannot be recovered. AES-256 is the strongest "
            "option; RC4 is included only for very old readers. Owner "
            "permissions are enforced by the viewer, not by a digital signature.",
            self,
        )
        warning.setObjectName("Hint")
        warning.setWordWrap(True)
        self.body.addWidget(warning)
        self.add_cancel()
        self.add_accept("Continue", self._accept)
        self._update_state()

    def _row_visible(self, field: QWidget, visible: bool) -> None:
        label = self._protect_form.labelForField(field)
        if label is not None:
            label.setVisible(visible)
        field.setVisible(visible)

    def _update_state(self) -> None:
        removing = self.remove_encryption.isChecked()
        requires_open = self.require_open.isChecked()
        separate = self.separate_owner.isChecked() and not removing
        owner_needed = (not requires_open) or separate
        for widget in (
            self.require_open,
            self.separate_owner,
            self.encryption,
            self.preset,
            self.allow_print,
            self.allow_modify,
            self.allow_copy,
            self.allow_annotate,
            self.allow_access,
            self.allow_assemble,
        ):
            widget.setEnabled(not removing)
        self.password.setEnabled(not removing and requires_open)
        self.confirm.setEnabled(not removing and requires_open)
        self.separate_owner.setEnabled(not removing and requires_open)
        self.owner.setEnabled(not removing and owner_needed)
        self.owner_confirm.setEnabled(not removing and owner_needed)
        self._row_visible(self.password, not removing and requires_open)
        self._row_visible(self.confirm, not removing and requires_open)
        self._row_visible(self.separate_owner, not removing and requires_open)
        self._row_visible(self.owner, not removing and owner_needed)
        self._row_visible(self.owner_confirm, not removing and owner_needed)
        self._row_visible(self.encryption, not removing)
        self._row_visible(self.preset, not removing)
        if not requires_open:
            self.owner.setPlaceholderText("Required to enforce restrictions")
        else:
            self.owner.setPlaceholderText(
                "Required when a separate owner password is chosen"
            )

    def _apply_preset(self) -> None:
        preset = self.preset.currentData()
        if preset == "custom":
            return
        values = {
            "readonly": {
                "print": False,
                "modify": False,
                "copy": False,
                "annotate": False,
                "access": True,
                "assemble": False,
            },
            "print": {
                "print": True,
                "modify": False,
                "copy": False,
                "annotate": False,
                "access": True,
                "assemble": False,
            },
            "review": {
                "print": True,
                "modify": False,
                "copy": True,
                "annotate": True,
                "access": True,
                "assemble": False,
            },
            "full": {
                "print": True,
                "modify": True,
                "copy": True,
                "annotate": True,
                "access": True,
                "assemble": True,
            },
        }.get(str(preset), {})
        for key, widget in (
            ("print", self.allow_print),
            ("modify", self.allow_modify),
            ("copy", self.allow_copy),
            ("annotate", self.allow_annotate),
            ("access", self.allow_access),
            ("assemble", self.allow_assemble),
        ):
            if key in values:
                widget.setChecked(bool(values[key]))

    def _accept(self) -> None:
        if self.remove_encryption.isChecked():
            self.accept()
            return
        requires_open = self.require_open.isChecked()
        password = self.password.text()
        if requires_open:
            if not password:
                QMessageBox.warning(
                    self,
                    "Password required",
                    "Enter an opening password, or uncheck the opening-password option.",
                )
                return
            if password != self.confirm.text():
                QMessageBox.warning(
                    self, "Passwords differ", "The two opening passwords do not match."
                )
                return
            if len(password) < 6:
                answer = QMessageBox.question(
                    self,
                    "Short password",
                    "This password is shorter than six characters. Use it anyway?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    return
        separate = self.separate_owner.isChecked()
        if (not requires_open or separate) and not self.owner.text():
            QMessageBox.warning(
                self,
                "Owner password required",
                "Enter the owner password that will control permissions for this copy.",
            )
            return
        if separate and self.owner.text() != self.owner_confirm.text():
            QMessageBox.warning(
                self, "Passwords differ", "The two owner passwords do not match."
            )
            return
        self.accept()

    def permissions(self) -> int:
        if self.remove_encryption.isChecked():
            return 4095
        perms = 4095
        if not self.allow_print.isChecked():
            perms &= ~PDF_PERM_PRINT & ~PDF_PERM_PRINT_HQ
        if not self.allow_modify.isChecked():
            perms &= ~PDF_PERM_MODIFY
        if not self.allow_copy.isChecked():
            perms &= ~PDF_PERM_COPY
        if not self.allow_annotate.isChecked():
            perms &= ~PDF_PERM_ANNOTATE & ~PDF_PERM_FORM
        if not self.allow_access.isChecked():
            perms &= ~PDF_PERM_ACCESSIBILITY
        if not self.allow_assemble.isChecked():
            perms &= ~PDF_PERM_ASSEMBLE
        return perms

    def requires_open_password(self) -> bool:
        return self.require_open.isChecked() and not self.remove_encryption.isChecked()

    def user_password(self) -> str | None:
        if not self.requires_open_password():
            return None
        return self.password.text() or None

    def owner_password(self) -> str | None:
        if self.remove_encryption.isChecked():
            return None
        if self.separate_owner.isChecked() and self.requires_open_password():
            return self.owner.text() or self.password.text() or None
        if not self.require_open.isChecked():
            return self.owner.text() or None
        return self.password.text() or None

    def encryption_method(self) -> str:
        return str(self.encryption.currentData() or "aes256")


# --------------------------------------------------------------------- unlock
class UnlockDialog(BaseDialog):
    """Choose the output and credentials for a decrypted copy."""

    def __init__(
        self,
        filename: str,
        security: PdfSecurityInfo | None = None,
        parent=None,
    ) -> None:
        super().__init__(
            "Unlock PDF",
            "Create a copy without encryption or permission restrictions. "
            "The original file is never modified.",
            parent,
            width=570,
        )
        self._source = str(Path(filename).expanduser())
        self.security = security
        info = QLabel(self._security_summary(), self)
        info.setObjectName("Hint")
        info.setWordWrap(True)
        self.body.addWidget(info)

        form = self.form()
        self.password = QLineEdit(self)
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText(
            "Required to open this PDF"
            if security is not None and security.password_required
            else "Only needed if the PDF asks for a password"
        )
        form.addRow("Password", self.password)
        self.show_password = QCheckBox("Show password", self)
        self.show_password.toggled.connect(
            lambda checked: self.password.setEchoMode(
                QLineEdit.Normal if checked else QLineEdit.Password
            )
        )
        form.addRow(self.show_password)

        self.clean_metadata = QCheckBox(
            "Also remove document metadata while unlocking", self
        )
        self.body.addWidget(self.clean_metadata)
        warning = QLabel(
            "Unlocking removes the password and owner restrictions from the new "
            "copy. Keep the original if you need its protection. A lost password "
            "still cannot be recovered.",
            self,
        )
        warning.setObjectName("Hint")
        warning.setWordWrap(True)
        self.body.addWidget(warning)

        source = Path(self._source)
        default = source.with_name(f"{source.stem}_unlocked.pdf")
        self.output = self.path_row("Save unlocked copy as", str(default))
        self.add_cancel()
        self.add_accept("Unlock PDF", self._accept)

    def _security_summary(self) -> str:
        security = self.security
        if security is None:
            return "This document is protected and needs a password before it can be unlocked."
        if not security.encrypted:
            return "This PDF is not encrypted. No unlocking is needed."
        details = security.encryption or "Encrypted PDF"
        if security.password_required:
            details += " · a password is required to open it"
        elif security.restricted:
            details += " · permissions are restricted, but no opening password is set"
        else:
            details += " · no permission restrictions were detected"
        return details

    def password_value(self) -> str | None:
        text = self.password.text()
        return text or None

    def _accept(self) -> None:
        if self.security is not None and self.security.password_required and not self.password.text():
            QMessageBox.warning(
                self,
                "Password required",
                "Enter the password that opens this PDF.",
            )
            return
        output = self.output.text().strip()
        if not output:
            QMessageBox.warning(self, "No output", "Choose where to save the unlocked copy.")
            return
        if not output.lower().endswith(".pdf"):
            output += ".pdf"
            self.output.setText(output)
        try:
            source = Path(self._source).expanduser().resolve()
            target = Path(output).expanduser().resolve()
        except (OSError, RuntimeError):
            source = Path(self._source).expanduser()
            target = Path(output).expanduser()
        if source == target:
            QMessageBox.warning(
                self,
                "Choose another file",
                "The unlocked copy must have a different name from the protected original.",
            )
            return
        self.accept()

    def values(self) -> dict[str, object]:
        return {
            "output": self.output.text().strip(),
            "password": self.password_value(),
            "clean_metadata": self.clean_metadata.isChecked(),
        }


# ------------------------------------------------------------------- compress
class CompressDialog(BaseDialog):
    def __init__(self, filename: str, parent=None) -> None:
        super().__init__(
            "Compress PDF",
            f"Create a smaller copy of {filename}. The original stays unchanged.",
            parent,
            width=550,
        )
        self.preset = QComboBox(self)
        self.preset.addItem("Balanced — clean up and compress", "balanced")
        self.preset.addItem("Light — minimal changes", "light")
        self.preset.addItem("Strong — remove hidden data and thumbnails", "strong")
        form = self.form()
        form.addRow("Preset", self.preset)
        hint = QLabel(
            "Compression rewrites the file. Scanned images may not shrink much. "
            "A strong pass removes metadata, scripts and duplicate objects.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.output = self.path_row("Save compressed copy as", str(Path.home() / f"{Path(filename).stem}_compressed.pdf"))
        self.add_cancel()
        self.add_accept("Compress", self._accept)

    def _accept(self) -> None:
        if not self.output.text().strip():
            QMessageBox.warning(self, "No output", "Choose where to save the compressed PDF.")
            return
        self.accept()


# ------------------------------------------------------------------ signature
class SignaturePad(QWidget):
    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(190)
        self.setCursor(Qt.CrossCursor)
        self._strokes: list[list[QPoint]] = []
        self._current: list[QPoint] = []
        self.setStyleSheet(
            f"background: {palette().panel}; border: 1px dashed {palette().border_strong}; border-radius: 8px;"
        )

    def clear(self) -> None:
        self._strokes.clear()
        self._current.clear()
        self.update()
        self.changed.emit()

    def is_empty(self) -> bool:
        return not any(len(s) > 1 for s in self._strokes) and len(self._current) < 2

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._current = [event.position().toPoint()]
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.LeftButton:
            self._current.append(event.position().toPoint())
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if len(self._current) > 1:
                self._strokes.append(self._current)
            self._current = []
            self.changed.emit()
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(24, 38, 58), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for stroke in self._strokes:
            self._draw(p, stroke)
        self._draw(p, self._current)
        p.setPen(QPen(QColor(palette().border), 1, Qt.DashLine))
        p.drawLine(24, self.height() - 36, self.width() - 24, self.height() - 36)
        p.end()

    @staticmethod
    def _draw(p: QPainter, points: list[QPoint]) -> None:
        if len(points) < 2:
            return
        for a, b in zip(points, points[1:]):
            p.drawLine(a, b)

    def to_png(self) -> bytes:
        image = QImage(720, 260, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.scale(720 / max(1, self.width()), 260 / max(1, self.height()))
        p.setPen(QPen(QColor(24, 38, 58), 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for stroke in self._strokes:
            for a, b in zip(stroke, stroke[1:]):
                p.drawLine(a, b)
        p.end()
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(buffer.data())


class SignatureDialog(BaseDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Add signature",
            "Create a signature appearance. This is a visual signature, not a cryptographic digital signature.",
            parent,
            width=620,
        )
        tabs = QTabWidget(self)
        tabs.setDocumentMode(True)
        typed = QWidget(self)
        tl = QVBoxLayout(typed)
        tl.setContentsMargins(14, 14, 14, 14)
        tl.setSpacing(8)
        name_label = QLabel("Name to draw", typed)
        name_label.setObjectName("Muted")
        tl.addWidget(name_label)
        self.name_edit = QLineEdit(typed)
        self.name_edit.setPlaceholderText("Type your name")
        tl.addWidget(self.name_edit)
        style_row = QHBoxLayout()
        style_row.addWidget(QLabel("Style", typed))
        self.style_combo = QComboBox(typed)
        self.style_combo.addItem("Chancery", "Z003")
        self.style_combo.addItem("Serif italic", "IBM Plex Serif")
        self.style_combo.addItem("Sans", "IBM Plex Sans")
        style_row.addWidget(self.style_combo, 1)
        tl.addLayout(style_row)
        self.preview = QLabel(typed)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(180)
        self.preview.setStyleSheet(
            f"background: {palette().page}; border: 1px solid {palette().border}; border-radius: 8px;"
        )
        tl.addWidget(self.preview, 1)
        tl.addWidget(
            QLabel("The appearance is placed on the page and saved with the PDF.", typed)
        )
        self.name_edit.textChanged.connect(self._update_preview)
        self.style_combo.currentIndexChanged.connect(self._update_preview)
        tabs.addTab(typed, "Type")
        drawn = QWidget(self)
        dl = QVBoxLayout(drawn)
        dl.setContentsMargins(14, 14, 14, 14)
        dl.setSpacing(8)
        self.pad = SignaturePad(drawn)
        self.pad.changed.connect(self._pad_changed)
        dl.addWidget(self.pad, 1)
        clear = _plain("Clear drawing", drawn)
        clear.clicked.connect(self.pad.clear)
        dl.addWidget(clear, 0, Qt.AlignRight)
        tabs.addTab(drawn, "Draw")
        self.tabs = tabs
        self.body.addWidget(tabs)
        self.add_cancel()
        self.add_accept("Use signature", self._accept)
        self._png: bytes | None = None
        self._update_preview()

    def _update_preview(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            self.preview.setText("Your signature preview")
            self.preview.setPixmap(QPixmap())
            self._png = None
            return
        image = self._typed_image(name)
        pm = QPixmap.fromImage(image)
        self.preview.setPixmap(pm.scaled(self.preview.width() - 28, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._png = self._image_png(image)
        self.preview.setText("")

    def _typed_image(self, name: str) -> QImage:
        image = QImage(840, 260, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        family = self.style_combo.currentData() or "Z003"
        available = set(QFontDatabase.families())
        if family not in available:
            family = "IBM Plex Serif"
        font = QFont(family, 76)
        font.setItalic(family != "Z003")
        font.setWeight(QFont.Normal)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setFont(font)
        p.setPen(QColor(20, 35, 55))
        p.drawText(QRect(12, 12, 816, 220), Qt.AlignHCenter | Qt.AlignVCenter, name)
        p.end()
        return image

    def _image_png(self, image: QImage) -> bytes:
        # Trim transparent edges so placement is predictable.
        rect = self._content_rect(image)
        cropped = image.copy(rect) if not rect.isEmpty() else image
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        cropped.save(buffer, "PNG")
        return bytes(buffer.data())

    @staticmethod
    def _content_rect(image: QImage) -> QRect:
        # Keep a little breathing room; scan alpha rows/columns.
        left, right, top, bottom = image.width(), 0, image.height(), 0
        for y in range(0, image.height(), 2):
            for x in range(0, image.width(), 2):
                if image.pixelColor(x, y).alpha() > 10:
                    left = min(left, x)
                    right = max(right, x)
                    top = min(top, y)
                    bottom = max(bottom, y)
        if right <= left or bottom <= top:
            return QRect(0, 0, image.width(), image.height())
        return QRect(max(0, left - 12), max(0, top - 12), right - left + 24, bottom - top + 24)

    def _pad_changed(self) -> None:
        if not self.pad.is_empty():
            self._png = self.pad.to_png()

    def _accept(self) -> None:
        if self.tabs.currentIndex() == 0:
            name = self.name_edit.text().strip()
            if not name:
                QMessageBox.warning(self, "Signature required", "Type your name or draw a signature.")
                return
            image = self._typed_image(name)
            self._png = self._image_png(image)
        else:
            if self.pad.is_empty():
                QMessageBox.warning(self, "Signature required", "Draw a signature or use the Type tab.")
                return
            self._png = self.pad.to_png()
        self.accept()

    def png(self) -> bytes | None:
        return self._png


# ----------------------------------------------------------------------- text
class NoteDialog(BaseDialog):
    def __init__(self, parent=None, title: str = "Add note", author: str = "You") -> None:
        super().__init__(title, "The note is attached to the page as a PDF annotation.", parent, width=460)
        self.text = QPlainTextEdit(self)
        self.text.setPlaceholderText("Write your comment…")
        self.text.setMinimumHeight(130)
        self.text.setTabChangesFocus(True)
        self.body.addWidget(self.text)
        author_row = QHBoxLayout()
        author_row.addWidget(QLabel("Author", self))
        self.author = QLineEdit(author, self)
        author_row.addWidget(self.author, 1)
        self.body.addLayout(author_row)
        self.add_cancel()
        self.add_accept("Add note", self._accept)
        self.text.setFocus()

    def _accept(self) -> None:
        if not self.text.toPlainText().strip():
            QMessageBox.warning(self, "Empty note", "Write a note before adding it.")
            return
        self.accept()


class TextBoxDialog(BaseDialog):
    """Collect plain text to place on a page.

    This is a PDF text placement box, not a word processor: there is no font
    toolbar, no bold/italic, and no bullet lists. The size is fixed so the
    placed text stays predictable.
    """

    def __init__(self, parent=None, title: str = "Add text box") -> None:
        super().__init__(
            title,
            "Type the text to place on the page. Press Enter for a new line.",
            parent,
            width=480,
        )
        self.text = QPlainTextEdit(self)
        self.text.setPlaceholderText("Type the text to place on the page…")
        self.text.setMinimumHeight(140)
        self.text.setTabChangesFocus(True)
        self.body.addWidget(self.text)
        self.add_cancel()
        self.add_accept("Add text", self._accept)
        self.text.setFocus()

    def _accept(self) -> None:
        if not self.text.toPlainText().strip():
            QMessageBox.warning(self, "No text", "Enter some text first.")
            return
        self.accept()


class EditTextDialog(BaseDialog):
    """Rewrite one existing text span in place."""

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(
            "Edit text",
            "Rewrite this line in place. The replacement keeps the original "
            "font size and colour; text does not reflow like a Word paragraph. "
            "Leave the field empty to delete the line.",
            parent,
            width=540,
        )
        form = self.form()
        self.field = QLineEdit(text, self)
        self.field.selectAll()
        form.addRow("Text", self.field)
        hint = QLabel(
            "Use Find and replace for changes across many lines, or export to "
            "Word when the document needs true paragraph reflow.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Apply", self._accept)
        self.field.returnPressed.connect(self._accept)

    def _accept(self) -> None:
        self.accept()

    def text(self) -> str:
        return self.field.text()


class WatermarkDialog(BaseDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Add watermark",
            "Place a text watermark on every page. This changes page content when saved.",
            parent,
            width=480,
        )
        form = self.form()
        self.text = QLineEdit("CONFIDENTIAL", self)
        form.addRow("Text", self.text)
        self.opacity = QSlider(Qt.Horizontal, self)
        self.opacity.setRange(5, 80)
        self.opacity.setValue(18)
        form.addRow("Opacity", self.opacity)
        self.diagonal = QCheckBox("Diagonal", self)
        self.diagonal.setChecked(True)
        self.body.addWidget(self.diagonal)
        self.add_cancel()
        self.add_accept("Apply watermark", self._accept)

    def _accept(self) -> None:
        if not self.text.text().strip():
            QMessageBox.warning(self, "No text", "Enter watermark text.")
            return
        self.accept()


class HeaderFooterDialog(BaseDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "Add page numbers",
            "Append a page number to every page. Existing content is not changed.",
            parent,
            width=460,
        )
        form = self.form()
        self.position = QComboBox(self)
        self.position.addItem("Bottom centre", "bottom")
        self.position.addItem("Bottom right", "bottom_right")
        self.position.addItem("Top right", "top_right")
        form.addRow("Position", self.position)
        self.start = QSpinBox(self)
        self.start.setRange(1, 9999)
        self.start.setValue(1)
        form.addRow("Start at", self.start)
        self.add_cancel()
        self.add_accept("Add page numbers", self.accept)


# ------------------------------------------------------------------- redaction
class RedactDialog(BaseDialog):
    def __init__(self, area_count: int, parent=None) -> None:
        super().__init__(
            "Permanently redact content?",
            "Redaction removes the underlying text and pixels, not just the visible rectangle. "
            "This cannot be undone after saving.",
            parent,
            width=520,
        )
        warning = QLabel(
            f"{area_count} selected area{'s' if area_count != 1 else ''} will be removed.\n\n"
            "• Text under the selection is deleted.\n"
            "• Image pixels in the area are erased.\n"
            "• The change is irreversible once the PDF is saved.\n\n"
            "Verify the result before sharing the file. A copy is safer than overwriting the original.",
            self,
        )
        warning.setWordWrap(True)
        self.body.addWidget(warning)
        confirm = QCheckBox("I understand this cannot be undone after saving", self)
        self.body.addWidget(confirm)
        self._confirm = confirm
        self.add_cancel()
        start = self.add_accept("Redact and review", self._accept)
        self._start = start

    def _accept(self) -> None:
        if not self._confirm.isChecked():
            QMessageBox.warning(self, "Confirmation needed", "Tick the confirmation box to continue.")
            return
        self.accept()


# -------------------------------------------------------------------- recovery
class RecoveryDialog(BaseDialog):
    """Choose which unsaved documents to restore after an unclean shutdown."""

    def __init__(self, entries: list[RecoveryEntry], parent=None) -> None:
        super().__init__(
            "Recover unsaved work",
            "PDF Studio found documents that were not saved when the application last closed. "
            "Recovery copies stay on this device and are removed after you recover or discard them.",
            parent,
            width=640,
        )
        self.discard_selected = False
        self.list = QListWidget(self)
        self.list.setMinimumHeight(190)
        for entry in entries:
            pages = f"{entry.page_count} page{'s' if entry.page_count != 1 else ''}"
            text = f"{entry.display_name}\n{entry.source_label}  ·  {pages}  ·  {entry.when}"
            item = QListWidgetItem(text, self.list)
            item.setData(Qt.UserRole, entry.key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            item.setToolTip(entry.source_label)
        self.body.addWidget(self.list)
        hint = QLabel(
            "Recovered documents open as modified files. Saving writes to the original "
            "path only after the usual confirmation. Encrypted documents will ask for "
            "their password again.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel("Not now")
        discard = _plain("Discard selected", self)
        discard.clicked.connect(self._discard)
        self.footer.addWidget(discard)
        self.add_accept("Recover selected", self._recover)

    def selected_keys(self) -> list[str]:
        keys: list[str] = []
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item.checkState() == Qt.Checked:
                keys.append(str(item.data(Qt.UserRole)))
        return keys

    def _selected_items(self) -> list[QListWidgetItem]:
        return [
            self.list.item(index)
            for index in range(self.list.count())
            if self.list.item(index).checkState() == Qt.Checked
        ]

    def _recover(self) -> None:
        if not self._selected_items():
            QMessageBox.information(self, "Nothing selected", "Select at least one document to recover.")
            return
        self.discard_selected = False
        self.accept()

    def _discard(self) -> None:
        if not self._selected_items():
            QMessageBox.information(self, "Nothing selected", "Select at least one document to discard.")
            return
        answer = QMessageBox.question(
            self,
            "Discard recovery copies?",
            "The selected unsaved recovery copies will be deleted. This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.discard_selected = True
        self.accept()


# --------------------------------------------------------------- text editing
class FindReplaceTextDialog(BaseDialog):
    """Acrobat-style in-place text replacement dialog."""

    def __init__(self, page_count: int, current_page: int, parent=None) -> None:
        super().__init__(
            "Find and replace text",
            "Replace existing PDF text in place. PDF pages do not reflow, so long "
            "replacements may overlap nearby content. Undo is available before saving.",
            parent,
            width=560,
        )
        form = self.form()
        self.find = QLineEdit(self)
        self.find.setPlaceholderText("Text to find")
        form.addRow("Find", self.find)
        self.replace = QLineEdit(self)
        self.replace.setPlaceholderText("Replacement text (leave empty to delete)")
        form.addRow("Replace with", self.replace)
        self.case = QCheckBox("Match case", self)
        self.case.setChecked(True)
        self.body.addWidget(self.case)
        self.scope = QComboBox(self)
        self.scope.addItem("Whole document", "all")
        if page_count > 0:
            self.scope.addItem(f"Current page ({current_page + 1})", "current")
        form.addRow("Scope", self.scope)
        hint = QLabel(
            "Only text spans that exactly contain the search text are changed. "
            "For paragraph reflow, export to Word and edit there instead.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Replace all", self._accept)

    def _accept(self) -> None:
        if not self.find.text().strip():
            QMessageBox.warning(self, "Enter text", "Enter the text you want to find.")
            return
        self.accept()

    def values(self) -> dict:
        return {
            "search": self.find.text(),
            "replacement": self.replace.text(),
            "case_sensitive": self.case.isChecked(),
            "scope": str(self.scope.currentData() or "all"),
        }


# ---------------------------------------------------------------------- export
class ExportDialog(BaseDialog):
    """Choose an Acrobat-style Office export format and output file."""

    FORMATS = [
        (
            "Word document (.docx)",
            "docx",
            "docx",
            "Editable paragraphs, tables and images. Use this when you want "\
            "to rewrite the document like a normal Word file.",
        ),
        (
            "Excel workbook (.xlsx)",
            "xlsx",
            "xlsx",
            "Detected tables become worksheets. Pages without a ruled table "\
            "are written as text rows.",
        ),
        (
            "PowerPoint presentation (.pptx)",
            "pptx",
            "pptx",
            "Each PDF page becomes a full-slide image. The visual page is kept, "\
            "but slide text is not a native editable text frame.",
        ),
        (
            "Web page (.html)",
            "html",
            "html",
            "Positioned, editable text in one self-contained HTML file. Images "\
            "are not embedded; use Word or PowerPoint when images matter.",
        ),
    ]

    def __init__(self, stem: str, folder: str, page_count: int, parent=None) -> None:
        super().__init__(
            "Export PDF",
            "Create an editable copy locally. The open PDF is not changed.",
            parent,
            width=580,
        )
        self._stem = stem or "document"
        self._folder = folder
        self._page_count = page_count
        form = self.form()
        self.format = QComboBox(self)
        for label, data, _suffix, _note in self.FORMATS:
            self.format.addItem(label, data)
        self.format.currentIndexChanged.connect(self._format_changed)
        form.addRow("Export as", self.format)

        self.output = QLineEdit(self)
        self.output.setText(self._default_path("docx"))
        browse = _plain("Browse…", self)
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.output, 1)
        row.addWidget(browse)
        form.addRow("Output file", row)

        self.note = QLabel(self)
        self.note.setObjectName("Hint")
        self.note.setWordWrap(True)
        self.body.addWidget(self.note)
        hint = QLabel(
            "For a scanned PDF, run OCR first so Word and Excel can receive "\
            "searchable text instead of page pictures.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Export", self._accept)
        self._format_changed()

    def _suffix(self) -> str:
        data = self.format.currentData() or "docx"
        for _label, _data, suffix, _note in self.FORMATS:
            if _data == data:
                return suffix
        return "docx"

    def _default_path(self, suffix: str) -> str:
        return str(Path(self._folder) / f"{self._stem}.{suffix}")

    def _format_changed(self) -> None:
        suffix = self._suffix()
        current = Path(self.output.text().strip()) if self.output.text().strip() else None
        if current is None or current.suffix.lower().lstrip(".") in {
            item[2] for item in self.FORMATS
        }:
            self.output.setText(self._default_path(suffix))
        for _label, data, _suffix, note in self.FORMATS:
            if data == self.format.currentData():
                self.note.setText(note)
                break

    def _browse(self) -> None:
        suffix = self._suffix()
        label = next(
            (item[0] for item in self.FORMATS if item[1] == self.format.currentData()),
            "Office file",
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export PDF",
            self.output.text().strip() or self._default_path(suffix),
            f"{label} (*.{suffix});;All files (*)",
        )
        if path:
            if not path.lower().endswith(f".{suffix}"):
                path += f".{suffix}"
            self.output.setText(path)

    def _accept(self) -> None:
        path = self.output.text().strip()
        if not path:
            QMessageBox.warning(self, "Choose an output", "Choose a file name for the export.")
            return
        suffix = self._suffix()
        if not path.lower().endswith(f".{suffix}"):
            path += f".{suffix}"
            self.output.setText(path)
        self.accept()

    def selected_format(self) -> str:
        return str(self.format.currentData() or "docx")

    def output_path(self) -> str:
        return self.output.text().strip()


# ------------------------------------------------------------------------- OCR
class OcrDialog(BaseDialog):
    """Choose the local OCR engine, the pages to process and where to put the result.

    The dialog reports how many pages were detected as scans, so the user can
    see what OCR will actually do before anything runs.
    """

    TARGET_DOCUMENT = "document"
    TARGET_COPY = "copy"
    SCOPE_DETECTED = "detected"
    SCOPE_ALL = "all"
    SCOPE_CURRENT = "current"
    SCOPE_RANGE = "range"

    def __init__(
        self,
        settings: Settings,
        parent=None,
        *,
        session=None,
        current_page: int = 0,
        target: str = TARGET_DOCUMENT,
    ) -> None:
        super().__init__(
            "Recognise text with OCR",
            "OCR runs entirely on this device. Recognised text can be added to the open "
            "document so you can correct it straight away, or written to a separate "
            "searchable copy.",
            parent,
            width=600,
        )
        self.settings = settings
        self.session = session
        self.current_page = max(0, int(current_page))
        form = self.form()

        self.target = QComboBox(self)
        self.target.addItem("Add text to this document (editable)", self.TARGET_DOCUMENT)
        self.target.addItem("Save a searchable copy", self.TARGET_COPY)
        requested = str(target or self.TARGET_DOCUMENT)
        target_index = self.target.findData(requested)
        self.target.setCurrentIndex(max(0, target_index))
        self.target.currentIndexChanged.connect(self._refresh_status)
        form.addRow("Result", self.target)

        self.scope = QComboBox(self)
        self.scope.addItem("Scanned pages only (detected)", self.SCOPE_DETECTED)
        self.scope.addItem("All pages", self.SCOPE_ALL)
        self.scope.addItem("This page only", self.SCOPE_CURRENT)
        self.scope.addItem("Page range…", self.SCOPE_RANGE)
        self.scope.currentIndexChanged.connect(self._refresh_status)
        form.addRow("Pages", self.scope)

        self.range_edit = QLineEdit(self)
        self.range_edit.setPlaceholderText("e.g. 1-4, 7")
        self.range_edit.textChanged.connect(self._refresh_status)
        form.addRow("Range", self.range_edit)

        self.engine = QComboBox(self)
        self.engine.addItem("Automatic (best available)", "auto")
        self.engine.addItem("RapidOCR (bundled, no install)", "rapidocr")
        self.engine.addItem("Tesseract (bundled or system)", "tesseract")
        if not rapidocr_available():
            self.engine.model().item(1).setEnabled(False)
        if not tesseract_available():
            self.engine.model().item(2).setEnabled(False)
        current = str(settings.get("ocr/engine", "auto"))
        index = self.engine.findData(current)
        self.engine.setCurrentIndex(max(0, index))
        self.engine.currentIndexChanged.connect(self._refresh_status)
        form.addRow("OCR engine", self.engine)

        self.engine_status = QLabel(self)
        self.engine_status.setObjectName("Hint")
        self.engine_status.setWordWrap(True)
        self.body.addWidget(self.engine_status)

        self.language = QComboBox(self)
        self.language.addItem("English", "eng")
        form.addRow("Language", self.language)

        self.dpi = QComboBox(self)
        for value in (150, 200, 300, 400, 600):
            self.dpi.addItem(f"{value} DPI", value)
        current_dpi = int(settings.get("ocr/dpi", 300))
        dpi_index = self.dpi.findData(current_dpi)
        self.dpi.setCurrentIndex(max(0, dpi_index))
        form.addRow("Render resolution", self.dpi)

        self.force = QCheckBox(
            "Re-run OCR on pages that already contain text", self
        )
        self.body.addWidget(self.force)

        self.scope_status = QLabel(self)
        self.scope_status.setObjectName("Hint")
        self.scope_status.setWordWrap(True)
        self.body.addWidget(self.scope_status)

        hint = QLabel(
            "RapidOCR is bundled and needs no system package. Tesseract is used when it "
            "is bundled with the application or installed on the system, and needs "
            "English language data. If a page already has text, leave the re-run option "
            "off to keep the existing text layer.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.accept_button = self.add_accept("Run OCR", self.accept)
        self._refresh_status()

    def _detected_pages(self) -> list[int]:
        if self.session is None:
            return []
        try:
            return list(self.session.ocr_pages_needing_recognition())
        except Exception:
            return []

    def _parse_range(self, total: int) -> list[int]:
        """Turn a typed range such as ``1-4, 7`` into zero-based page indexes."""
        text = self.range_edit.text().strip()
        if not text:
            return []
        pages: list[int] = []
        for chunk in text.replace(";", ",").split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            if "-" in chunk:
                start_text, _, end_text = chunk.partition("-")
                try:
                    start = int(start_text.strip())
                    end = int(end_text.strip())
                except ValueError:
                    continue
                if start > end:
                    start, end = end, start
                pages.extend(range(start - 1, end))
            else:
                try:
                    pages.append(int(chunk) - 1)
                except ValueError:
                    continue
        return [p for p in pages if 0 <= p < total]

    def _total_pages(self) -> int:
        if self.session is None:
            return 0
        try:
            return int(self.session.page_count)
        except Exception:
            return 0

    def _selected_pages(self) -> list[int]:
        scope = str(self.scope.currentData() or self.SCOPE_DETECTED)
        total = self._total_pages()
        if scope == self.SCOPE_ALL:
            return list(range(total))
        if scope == self.SCOPE_CURRENT:
            if self.current_page < total:
                return [self.current_page]
            return []
        if scope == self.SCOPE_RANGE:
            return self._parse_range(total)
        return self._detected_pages()

    def _refresh_engine_labels(self) -> None:
        """Name the real engine behind each choice.

        "Automatic" says which engine it will actually use, and the
        Tesseract entry carries its version, so the user can see that a
        specific build is present rather than trusting a generic label.
        """
        auto = ocr_engine_description("auto")
        self.engine.setItemText(
            0, f"Automatic ({auto})" if auto else "Automatic (best available)"
        )
        tess = ocr_engine_description("tesseract")
        if tess:
            self.engine.setItemText(2, tess)
            return
        self.engine.setItemText(2, "Tesseract (not installed)")

    def _refresh_status(self) -> None:
        refresh_ocr_backends()
        preference = str(self.engine.currentData() or "auto")
        self._refresh_engine_labels()
        if ocr_available(preference):
            description = ocr_engine_description(preference)
            detail = f"Ready: {description} will process the pages on this device."
            runtime = tesseract_runtime()
            if preference in ("tesseract", "auto") and runtime.binary:
                detail += f"\nExecutable: {runtime.binary}"
            self.engine_status.setText(detail)
            self.engine_status.setStyleSheet("")
        else:
            if preference == "tesseract":
                detail = (
                    "Tesseract is not ready. It needs the tesseract command, English "
                    "language data, and pytesseract. Choose RapidOCR, or install "
                    "Tesseract and try again."
                )
            elif preference == "rapidocr":
                detail = (
                    "RapidOCR is not available in this installation. Reinstall the "
                    "application's OCR dependencies."
                )
            else:
                detail = (
                    "No OCR engine is available. Reinstall the application's RapidOCR "
                    "dependencies or install Tesseract."
                )
            self.engine_status.setText(detail)
            self.engine_status.setStyleSheet(f"color: {palette().danger};")
        scope = str(self.scope.currentData() or self.SCOPE_DETECTED)
        self.range_edit.setEnabled(scope == self.SCOPE_RANGE)
        detected = self._detected_pages()
        selected = self._selected_pages()
        total = self._total_pages()
        if total <= 0:
            self.scope_status.setText("No document is open.")
            self.accept_button.setEnabled(False)
            return
        self.accept_button.setEnabled(bool(selected))
        if scope == self.SCOPE_DETECTED:
            if detected:
                listed = ", ".join(str(page + 1) for page in detected[:8])
                more = "" if len(detected) <= 8 else f" (+{len(detected) - 8} more)"
                self.scope_status.setText(
                    f"{len(detected)} of {total} pages are scans without a text layer "
                    f"and will be recognised: pages {listed}{more}."
                )
                return
            self.scope_status.setText(
                "No scanned pages without a text layer were found. "
                "Choose All pages to recognise text anyway."
            )
            return
        if scope == self.SCOPE_RANGE:
            if selected:
                self.scope_status.setText(f"{len(selected)} page(s) will be recognised.")
                return
            self.scope_status.setText("Enter a valid page range, for example 1-4.")
            return
        self.scope_status.setText(f"{len(selected)} page(s) will be recognised.")

    def values(self) -> dict:
        return {
            "engine": str(self.engine.currentData() or "auto"),
            "language": str(self.language.currentData() or "eng"),
            "dpi": int(self.dpi.currentData() or 300),
            "force": self.force.isChecked(),
            "target": str(self.target.currentData() or self.TARGET_DOCUMENT),
            "scope": str(self.scope.currentData() or self.SCOPE_DETECTED),
            "pages": self._selected_pages(),
        }


# -------------------------------------------------------------------- settings
class SettingsDialog(BaseDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__("Preferences", "Application-wide behaviour and defaults.", parent, width=560)
        self.settings = settings
        form = self.form()
        self.theme = QComboBox(self)
        self.theme.addItem("Light", "light")
        self.theme.addItem("Dark", "dark")
        idx = 1 if settings.theme == "dark" else 0
        self.theme.setCurrentIndex(idx)
        form.addRow("Appearance", self.theme)
        self.fit = QComboBox(self)
        self.fit.addItem("Fit width", "width")
        self.fit.addItem("Fit page", "page")
        current_fit = str(settings.get("reading/fit_mode", "width"))
        self.fit.setCurrentIndex(1 if current_fit == "page" else 0)
        form.addRow("Default zoom", self.fit)
        self.layout = QComboBox(self)
        self.layout.addItem("Continuous", "continuous")
        self.layout.addItem("Single page", "single")
        current_layout = str(settings.get("reading/default_layout", "continuous"))
        self.layout.setCurrentIndex(1 if current_layout == "single" else 0)
        form.addRow("Default layout", self.layout)
        self.ocr_engine = QComboBox(self)
        self.ocr_engine.addItem("Automatic (best available)", "auto")
        self.ocr_engine.addItem("RapidOCR (bundled, no install)", "rapidocr")
        self.ocr_engine.addItem("Tesseract (system command)", "tesseract")
        current_ocr = str(settings.get("ocr/engine", "auto"))
        index = self.ocr_engine.findData(current_ocr)
        self.ocr_engine.setCurrentIndex(max(0, index))
        form.addRow("OCR engine", self.ocr_engine)
        self.ocr_status = QLabel(self)
        self.ocr_status.setObjectName("Hint")
        self.ocr_status.setWordWrap(True)
        self.body.addWidget(self.ocr_status)
        self.ocr_engine.currentIndexChanged.connect(self._refresh_ocr_status)
        self._refresh_ocr_status()
        self.recent_limit = QSpinBox(self)
        self.recent_limit.setRange(4, 30)
        self.recent_limit.setValue(int(settings.get("files/recent_limit", 12)))
        form.addRow("Recent documents", self.recent_limit)
        self.keep_backup = QCheckBox("Keep a .bak copy when overwriting a document", self)
        self.keep_backup.setChecked(bool(settings.get("files/keep_backup", True)))
        self.body.addWidget(self.keep_backup)
        self.confirm_overwrite = QCheckBox("Ask before overwriting an open document", self)
        self.confirm_overwrite.setChecked(bool(settings.get("files/confirm_overwrite", True)))
        self.body.addWidget(self.confirm_overwrite)
        self.remember_recent = QCheckBox("Remember recently opened documents", self)
        self.remember_recent.setChecked(bool(settings.get("privacy/remember_recent", True)))
        self.body.addWidget(self.remember_recent)
        self.recovery_enabled = QCheckBox(
            "Keep temporary recovery copies of unsaved documents", self
        )
        self.recovery_enabled.setChecked(
            bool(settings.get("files/recovery_enabled", True))
        )
        self.body.addWidget(self.recovery_enabled)
        self.check_external_changes = QCheckBox(
            "Warn when an open file changes on disk", self
        )
        self.check_external_changes.setChecked(
            bool(settings.get("files/check_external_changes", True))
        )
        self.body.addWidget(self.check_external_changes)
        hint = QLabel(
            "OCR runs locally. RapidOCR is bundled and works without extra setup; "
            "Tesseract is used automatically when installed, or when selected above. "
            "LibreOffice is still required for Office conversion and is not bundled. "
            "Recovery copies stay in the application-data folder and never store passwords.",
            self,
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.add_cancel()
        self.add_accept("Save preferences", self._accept)

    def _refresh_ocr_status(self) -> None:
        preference = str(self.ocr_engine.currentData() or "auto")
        if ocr_available(preference):
            self.ocr_status.setText(
                f"Ready: {ocr_engine_label(preference)} will be used."
            )
            self.ocr_status.setStyleSheet("")
        elif preference == "tesseract":
            self.ocr_status.setText(
                "Tesseract is not installed. RapidOCR can still be selected."
            )
            self.ocr_status.setStyleSheet(f"color: {palette().danger};")
        else:
            self.ocr_status.setText(
                "This OCR engine is not available in the current installation."
            )
            self.ocr_status.setStyleSheet(f"color: {palette().danger};")

    def _accept(self) -> None:
        self.settings.theme = self.theme.currentData()
        self.settings.set("reading/fit_mode", self.fit.currentData())
        self.settings.set("reading/default_layout", self.layout.currentData())
        self.settings.set("ocr/engine", self.ocr_engine.currentData())
        self.settings.set("files/recent_limit", self.recent_limit.value())
        self.settings.set("files/keep_backup", self.keep_backup.isChecked())
        self.settings.set("files/confirm_overwrite", self.confirm_overwrite.isChecked())
        self.settings.set("privacy/remember_recent", self.remember_recent.isChecked())
        self.settings.set("files/recovery_enabled", self.recovery_enabled.isChecked())
        self.settings.set(
            "files/check_external_changes", self.check_external_changes.isChecked()
        )
        self.settings.sync()
        self.accept()


# ----------------------------------------------------------------------- about
class AboutDialog(BaseDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(
            "About PDF Studio",
            "An independent, local-first PDF workspace.",
            parent,
            width=520,
        )
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        container = QWidget(scroll)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)
        logo = QLabel(container)
        logo.setPixmap(icons.logo_pixmap(52))
        layout.addWidget(logo)
        text = QLabel(
            f"<b>PDF Studio</b> {__version__}<br><i>{APP_TAGLINE}</i><br><br>"
            "Reader, comment, organize, edit, fill and protect — built as one "
            "coherent workspace. Files stay on this device unless you explicitly "
            "use an external service.<br><br>"
            f"<b>Designed and built by {APP_CREDIT}</b><br><br>"
            "Not affiliated with Adobe. Acrobat is referenced only as a category "
            "benchmark. PDF Studio does not claim legal compliance or "
            "cryptographic signature validation.<br><br>"
            "<span style='color:#777'>PDF Studio is free software under the "
            "GNU Affero General Public License v3. You may run, study, modify "
            "and redistribute it under that licence. There is no warranty. "
            "The full text is in the LICENSE file and under Legal & licences.</span>",
            container,
        )
        text.setWordWrap(True)
        text.setOpenExternalLinks(False)
        layout.addWidget(text)
        legal_btn = _plain("Terms, privacy and licences…", container)
        legal_btn.setToolTip(
            "Read the terms of use, the privacy notice, the licensing policy and "
            "the third-party notices."
        )
        legal_btn.clicked.connect(lambda: LegalDialog(self).exec())
        layout.addWidget(legal_btn)
        layout.addWidget(self._ocr_engines_box(container))
        scroll.setWidget(container)
        self.body.addWidget(scroll)
        self.add_accept("Close")

    @staticmethod
    def _ocr_engines_box(parent=None) -> QGroupBox:
        """Show which OCR engines this installation can actually use."""
        box = QGroupBox("OCR engines on this device", parent)
        box.setObjectName("Card")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        runtime = tesseract_runtime()
        if rapidocr_available():
            rapid = QLabel("RapidOCR — ready (bundled, runs locally)", box)
        else:
            rapid = QLabel("RapidOCR — not available in this installation", box)
        rapid.setWordWrap(True)
        layout.addWidget(rapid)
        if runtime.available:
            version = runtime.version or "installed"
            tess = QLabel(f"Tesseract — {version}", box)
            tess.setWordWrap(True)
            layout.addWidget(tess)
            if runtime.source_label:
                source = QLabel(f"Bundled with the application ({runtime.source_label})", box)
                source.setObjectName("Hint")
                source.setWordWrap(True)
                layout.addWidget(source)
            if runtime.binary:
                path = QLabel(runtime.binary, box)
                path.setObjectName("Hint")
                path.setWordWrap(True)
                path.setTextInteractionFlags(Qt.TextSelectableByMouse)
                layout.addWidget(path)
        else:
            tess = QLabel(
                "Tesseract — not found. Install it, or use the bundled RapidOCR.",
                box,
            )
            tess.setWordWrap(True)
            layout.addWidget(tess)
        note = QLabel("OCR never sends your document anywhere.", box)
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout.addWidget(note)
        return box


class LegalDialog(BaseDialog):
    """Show the terms, privacy notice, licensing policy and notices.

    The wording comes from :mod:`pdf_studio.legal`, which is the same source
    the repository documents and the installers are generated from, so the
    application can never quote terms that differ from the ones that ship.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(
            "Legal & licences",
            "The rules that apply to PDF Studio and the notices for the "
            "third-party components it uses.",
            parent,
            width=640,
        )
        tabs = QTabWidget(self)
        for document in legal_documents():
            browser = QTextBrowser(tabs)
            browser.setOpenExternalLinks(True)
            browser.setMarkdown(document.body)
            browser.setObjectName("LegalText")
            tabs.addTab(browser, document.title)
        self.body.addWidget(tabs, 1)
        note = QLabel(f"Questions about these documents? Contact {SUPPORT_EMAIL}.", self)
        note.setObjectName("Hint")
        note.setWordWrap(True)
        self.body.addWidget(note)
        self.add_accept("Close")


class ShortcutsDialog(BaseDialog):
    SHORTCUTS = [
        ("File", "Ctrl+O", "Open a PDF"),
        ("File", "Ctrl+S", "Save"),
        ("File", "Ctrl+Shift+S", "Save As"),
        ("File", "Ctrl+W", "Close document"),
        ("File", "Ctrl+E", "Export to Word, Excel or PowerPoint"),
        ("File", "Ctrl+Shift+O", "Recover unsaved work"),
        ("Window", "Ctrl+M", "Minimize window"),
        ("Window", "F11", "Full screen"),
        ("Read", "Ctrl+F", "Find in document"),
        ("Read", "F3 / Shift+F3", "Next / previous match"),
        ("Read", "Ctrl++ / Ctrl+-", "Zoom in / out"),
        ("Read", "Ctrl+0", "Actual size"),
        ("Read", "Ctrl+1", "Fit width"),
        ("Read", "Ctrl+2", "Fit page"),
        ("Read", "Ctrl+C", "Copy selected text"),
        ("Read", "Ctrl+A", "Select text on page"),
        ("Edit", "Ctrl+Z", "Undo"),
        ("Edit", "Ctrl+Shift+Z", "Redo"),
        ("Edit", "Ctrl+H", "Find and replace text"),
        ("Navigation", "Page Up / Page Down", "Previous / next page"),
        ("Navigation", "Ctrl+Tab", "Next document"),
        ("Comment", "H", "Highlight tool"),
        ("Comment", "U", "Underline tool"),
        ("Comment", "N", "Note tool"),
        ("View", "Escape", "Clear selection / return to Select"),
        ("View", "F11", "Full screen"),
    ]

    def __init__(self, parent=None) -> None:
        super().__init__("Keyboard shortcuts", "Work without leaving the keyboard.", parent, width=560)
        form = QFormLayout()
        form.setHorizontalSpacing(22)
        form.setVerticalSpacing(7)
        for group, key, desc in self.SHORTCUTS:
            row = QLabel(f"<span style='color:{palette().faint}'>{group}</span>  &nbsp; {desc}", self)
            chord = QLabel(key, self)
            chord.setStyleSheet("font-weight: 600; font-family: 'IBM Plex Mono', monospace;")
            form.addRow(chord, row)
        self.body.addLayout(form)
        self.add_accept("Close")


class CommandPalette(BaseDialog):
    """Command palette: search and run any tool like ⌘K in pdfcraft."""

    def __init__(self, parent=None) -> None:
        super().__init__("Command Palette", "Search and run any tool.", parent, width=600)
        self.setModal(True)

        # Search field
        self.search = QLineEdit(self.body)
        self.search.setPlaceholderText("Type a command…")
        self.search.setObjectName("PaletteSearch")
        self.search.textChanged.connect(self._filter)
        self.body.addWidget(self.search)

        # Results list
        self.results = QListWidget(self.body)
        self.results.setObjectName("PaletteResults")
        self.results.setSelectionMode(QAbstractItemView.SingleSelection)
        self.results.itemActivated.connect(self._activate)
        self.body.addWidget(self.results, 1)

        # Build command list from parent window actions
        self._commands: list[tuple[str, str, object]] = []  # (label, shortcut, callback)
        self._build_commands()
        self._filter("")

        self.search.setFocus()

    def _build_commands(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        # Collect all QActions from the main window
        for action in parent.actions():
            text = action.text()
            if not text or text.startswith("..."):
                continue
            shortcuts = action.shortcuts()
            shortcut = ""
            if shortcuts:
                shortcut = shortcuts[0].toString(QKeySequence.NativeText)
            self._commands.append((text, shortcut, action))
        self._populate(self._commands)

    def _populate(self, commands: list[tuple[str, str, object]]) -> None:
        self.results.clear()
        for label, shortcut, callback in commands:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, (label, shortcut, callback))
            text = f"{label}"
            if shortcut:
                text += f"    {shortcut}"
            item.setText(text)
            self.results.addItem(item)

    def _filter(self, text: str) -> None:
        text = text.strip().lower()
        self.results.clear()
        for label, shortcut, callback in self._commands:
            if text in label.lower():
                item = QListWidgetItem()
                item.setData(Qt.UserRole, (label, shortcut, callback))
                display = f"{label}"
                if shortcut:
                    display += f"    {shortcut}"
                item.setText(display)
                self.results.addItem(item)
        if self.results.count() > 0:
            self.results.setCurrentRow(0)

    def _activate(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if data:
            _, _, callback = data
            callback()
            self.accept()
