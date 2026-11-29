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

"""Application window: documents, tabs, modes, tools, tasks and search.

This module owns application-level behaviour. It talks to documents through
:class:`DocumentSession` and to slow work through background services; it never
imports a PDF library directly.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import (
    QAction,
    QColor,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QKeySequence,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import APP_NAME, __version__, icons
from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfError, PdfPasswordRequired
from pdf_studio.core.types import PdfSecurityInfo
from pdf_studio.core.utils import human_size
from pdf_studio.services.compare import compare_documents
from pdf_studio.services.conversions import (
    compress_copy,
    convert_office_document,
    create_pdf_from_images,
    decrypt_copy,
    export_page_images,
    export_text,
    inspect_pdf_security,
    libreoffice_available,
    merge_pdfs,
    protect_copy,
    split_copy,
)
from pdf_studio.services.document_import import (
    IMPORT_FILTER,
    can_import,
    import_to_pdf,
)
from pdf_studio.services.ocr import (
    ocr_available,
    ocr_engine_label,
    ocr_pdf_copy,
    recognise_pages,
)
from pdf_studio.services.office_export import (
    pdf_to_docx,
    pdf_to_html,
    pdf_to_pptx,
    pdf_to_xlsx,
)
from pdf_studio.services.printing import print_document
from pdf_studio.services.search import SearchController
from pdf_studio.services.tasks import BackgroundTask
from pdf_studio.storage.recovery import RecoveryStore
from pdf_studio.storage.recent import RecentStore
from pdf_studio.storage.settings import Settings
from pdf_studio.theme import apply_theme
from pdf_studio.ui.chrome import ContextToolbar, HeaderBar, ModeBar, StatusBar
from pdf_studio.ui.compare import CompareDialog
from pdf_studio.ui.dialogs import (
    AboutDialog,
    CommandPalette,
    CompressDialog,
    EditTextDialog,
    ExportDialog,
    FindReplaceTextDialog,
    HeaderFooterDialog,
    ImagesToPdfDialog,
    ImportPdfDialog,
    LegalDialog,
    MergeDialog,
    MetadataDialog,
    NoteDialog,
    OcrDialog,
    PasswordDialog,
    PdfToImagesDialog,
    ProtectDialog,
    RecoveryDialog,
    RedactDialog,
    SettingsDialog,
    ShortcutsDialog,
    SignatureDialog,
    SplitDialog,
    TEXT_PLACEMENT_SIZE,
    TextBoxDialog,
    UnlockDialog,
    WatermarkDialog,
)
from pdf_studio.ui.home import HomeView
from pdf_studio.ui.panels import (
    TAB_ATTACHMENTS,
    TAB_COMMENTS,
    TAB_PAGES,
    TAB_SEARCH,
    LeftPanel,
    RightPanel,
)
from pdf_studio.ui.viewer import TOOL_HINTS
from pdf_studio.ui.widgets import Toast, icon_button
from pdf_studio.ui.workspace import DocumentWorkspace

_TAB_OBJECT_NAME = "DocumentTabs"


class MainWindow(QMainWindow):
    VERSION = __version__

    def __init__(
        self,
        settings: Settings | None = None,
        recent: RecentStore | None = None,
        recovery: RecoveryStore | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or Settings()
        self.recent_store = recent or RecentStore(
            limit=int(self.settings.get("files/recent_limit", 12))
        )
        self.recovery_store = recovery or RecoveryStore()
        self._last_dir = str(self.settings.get("files/last_dir", str(Path.home())))

        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self.settings.theme)

        self._workspaces: list[DocumentWorkspace] = []
        self._tabs: list[DocumentWorkspace | None] = [None]  # slot 0 is Start
        self._mode = "home"
        self._doc_modes: dict[DocumentWorkspace, str] = {}
        self._last_workspace: DocumentWorkspace | None = None
        self._left_enabled = bool(self.settings.get("window/left_panel", True))
        self._right_enabled = bool(self.settings.get("window/right_panel", True))
        self._left_width = int(self.settings.get("window/left_width", 280))
        self._right_width = int(self.settings.get("window/right_width", 292))
        self._right_context = "document"
        self._right_annotation: tuple[int, int] | None = None
        self._signature_png: bytes | None = None

        self._search_matches: list = []
        self._search_active = -1
        self._search_query = ""
        self._search_running = False

        self._tasks: set[BackgroundTask] = set()
        self._closing = False
        self._recovery_keys: dict[DocumentWorkspace, str] = {}
        self._recovery_timers: dict[DocumentWorkspace, QTimer] = {}
        self._external_changed: set[DocumentWorkspace] = set()
        self._recovery_offered = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.app_icon())
        # The window is fully maximisable: the native title bar keeps its
        # maximise/restore button and the in-app header offers the same
        # action. Maximising is never offered from the overflow (Help) menu.
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.setMinimumSize(
                min(860, max(640, available.width() - 40)),
                min(560, max(420, available.height() - 80)),
            )
        else:
            self.setMinimumSize(860, 560)
        self.setAcceptDrops(True)
        self.setObjectName("MainWindow")

        self._build_ui()
        self._build_actions()
        self._connect_signals()
        self._restore_window_state()
        self._connect_screen_signals()
        self._load_recents()
        self._set_mode("home")
        self._update_action_states()
        self._external_timer = QTimer(self)
        self._external_timer.setInterval(2000)
        self._external_timer.timeout.connect(self._check_external_changes)
        if bool(self.settings.get("files/check_external_changes", True)):
            self._external_timer.start()

    # ------------------------------------------------------------------ shell
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("AppShell")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = HeaderBar(central)
        root.addWidget(self.header)

        self.tab_strip = QFrame(central)
        self.tab_strip.setObjectName("TabStrip")
        self.tab_strip.setFixedHeight(37)
        tab_row = QHBoxLayout(self.tab_strip)
        tab_row.setContentsMargins(10, 0, 8, 0)
        tab_row.setSpacing(4)
        self.tabs = QTabBar(self.tab_strip)
        self.tabs.setObjectName(_TAB_OBJECT_NAME)
        self.tabs.setDocumentMode(True)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(False)
        self.tabs.setTabsClosable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.addTab(icons.icon("house"), "Start")
        self.tabs.setTabToolTip(0, "Start and recent documents")
        self.tabs.setTabButton(0, QTabBar.RightSide, None)
        tab_row.addWidget(self.tabs, 1)
        self.tab_new = QToolButton(self.tab_strip)
        self.tab_new.setObjectName("IconButton")
        self.tab_new.setIcon(icons.icon("plus"))
        self.tab_new.setIconSize(self.tab_new.iconSize())
        self.tab_new.setToolTip("Open another PDF")
        self.tab_new.setAutoRaise(True)
        self.tab_new.setCursor(Qt.PointingHandCursor)
        tab_row.addWidget(self.tab_new)
        self.tab_strip.hide()
        root.addWidget(self.tab_strip)

        self.mode_bar = ModeBar(central)
        root.addWidget(self.mode_bar)
        self.context = ContextToolbar(central)
        root.addWidget(self.context)

        self.splitter = QSplitter(Qt.Horizontal, central)
        self.splitter.setObjectName("WorkspaceSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)

        self.left_panel = LeftPanel(self.splitter)
        self.left_panel.setMinimumWidth(236)
        self.center_stack = QStackedWidget(self.splitter)
        self.center_stack.setObjectName("CenterStack")
        self.home = HomeView(self.center_stack)
        self.center_stack.addWidget(self.home)
        self.right_panel = RightPanel(self.splitter)
        self.right_panel.setMinimumWidth(248)
        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.center_stack)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([self._left_width, 900, self._right_width])
        root.addWidget(self.splitter, 1)

        self.status = StatusBar(central)
        root.addWidget(self.status)
        self.setCentralWidget(central)

        self.toast = Toast(self)

    def _build_actions(self) -> None:
        self.act_open = self._action("Open PDF…", self.open_files, "Ctrl+O")
        self.act_import = self._action(
            "Import files to PDF…", self.import_files, "Ctrl+Shift+I"
        )
        self.act_unlock = self._action(
            "Unlock PDF…", self.unlock_pdf, "Ctrl+Shift+U"
        )
        self.act_save = self._action("Save", self.save, "Ctrl+S")
        self.act_save_as = self._action("Save As…", self.save_as, "Ctrl+Shift+S")
        self.act_settings = self._action("Preferences…", self.open_settings, "Ctrl+,")
        self.act_print = self._action("Print…", self.print_active, "Ctrl+P")
        self.act_close = self._action("Close document", self.close_active, "Ctrl+W",)
        self.act_quit = self._action("Quit", self.close, "Ctrl+Q")
        self.act_recovery = self._action(
            "Recover unsaved work…", lambda: self.offer_recovery(True), "Ctrl+Shift+O"
        )

        self.act_undo = self._action("Undo", self.undo, "Ctrl+Z")
        self.act_redo = self._action(
            "Redo", self.redo, ["Ctrl+Shift+Z", "Ctrl+Y"]
        )
        self.act_copy = self._action("Copy", self.copy, "Ctrl+C")
        self.act_select_all = self._action("Select all", self.select_all, "Ctrl+A")
        self.act_find = self._action("Find in document", self.focus_search, "Ctrl+F")
        self.act_find_next = self._action("Next match", self.search_next, "F3")
        self.act_find_prev = self._action(
            "Previous match", self.search_previous, "Shift+F3"
        )
        self.act_replace_text = self._action(
            "Find and replace text…", self.replace_text, "Ctrl+H"
        )

        self.act_zoom_in = self._action(
            "Zoom in", self.zoom_in, ["Ctrl++", "Ctrl+="]
        )
        self.act_zoom_out = self._action("Zoom out", self.zoom_out, "Ctrl+-")
        self.act_actual = self._action("Actual size", self.actual_size, "Ctrl+0")
        self.act_fit_width = self._action("Fit width", self.fit_width, "Ctrl+1")
        self.act_fit_page = self._action("Fit page", self.fit_page, "Ctrl+2")
        self.act_fullscreen = self._action("Full screen", self.toggle_fullscreen, "F11")
        self.act_minimize = self._action(
            "Minimize window", lambda: self.showMinimized(), "Ctrl+M"
        )
        self.act_maximize = self._action(
            "Maximize / restore window", self.toggle_maximized, "Ctrl+Shift+M"
        )
        self.act_next_doc = self._action(
            "Next document", self.next_document, "Ctrl+Tab"
        )
        self.act_prev_doc = self._action(
            "Previous document", self.previous_document, "Ctrl+Shift+Tab"
        )

        self.act_left_panel = self._action(
            "Show thumbnails panel", self._toggle_left_panel, "Ctrl+Shift+L", checkable=True
        )
        self.act_right_panel = self._action(
            "Show properties panel", self._toggle_right_panel, "Ctrl+Shift+R", checkable=True
        )
        self.act_left_panel.setChecked(self._left_enabled)
        self.act_right_panel.setChecked(self._right_enabled)
        self.act_theme = self._action("Toggle theme", self.toggle_theme, "Ctrl+Shift+D")

        self.act_details = self._action("Document details…", self.edit_metadata)
        self.act_watermark = self._action("Add watermark…", self.add_watermark)
        self.act_page_numbers = self._action("Add page numbers…", self.add_page_numbers)
        self.act_attach = self._action("Attach a file…", self.attach_file)
        self.act_flatten = self._action("Flatten annotations", self.flatten_annotations)
        self.act_clean_metadata = self._action("Clean metadata", self.clean_metadata)
        self.act_sanitize = self._action("Sanitize document…", self.sanitize)

        self.act_merge = self._action("Merge PDFs…", self.merge_dialog)
        self.act_images = self._action("Images to PDF…", self.images_to_pdf)
        self.act_export = self._action("Export PDF…", self.export_document, "Ctrl+E")
        self.act_export_images = self._action("Export pages as images…", self.export_images)
        self.act_export_text = self._action("Extract text…", self.export_text)
        self.act_split = self._action("Split document…", self.split_document)
        self.act_compress = self._action("Compress a copy…", self.compress_copy)
        self.act_protect = self._action("Protect a copy…", self.protect_copy)
        self.act_ocr = self._action("OCR scanned PDF…", self.ocr_document)
        self.act_ocr_document = self._action(
            "Recognise text in this document…", self.ocr_document_in_session
        )
        self.act_office = self._action("Convert Office file…", self.convert_office)
        self.act_compare = self._action("Compare PDFs…", self.compare_documents)

        self.act_shortcuts = self._action("Keyboard shortcuts", self.show_shortcuts)
        self.act_legal = self._action("Legal & licences…", self.show_legal)
        self.act_about = self._action("About PDF Studio", self.show_about)
        self.act_preferences = self._action("Preferences…", self.preferences)

        self.act_command_palette = self._action(
            "Command Palette", self.show_command_palette, ["Ctrl+K", "Ctrl+Shift+P"]
        )

        self.act_menu = self._action("Application menu", self.show_app_menu)
        self.act_more = self._action("More tools", self.show_tools_menu)

    def _action(
        self,
        text: str,
        callback,
        shortcut: str | list[str] | None = None,
        *,
        checkable: bool = False,
    ) -> QAction:
        action = QAction(text, self)
        action.setCheckable(checkable)
        action.triggered.connect(callback)
        if shortcut is not None:
            sequences = [shortcut] if isinstance(shortcut, str) else list(shortcut)
            action.setShortcuts([QKeySequence(s) for s in sequences])
            action.setShortcutContext(Qt.WindowShortcut)
        self.addAction(action)
        return action

    def _connect_signals(self) -> None:
        self.header.searchRequested.connect(self.focus_search)
        self.header.themeRequested.connect(self.toggle_theme)
        self.header.menuRequested.connect(self.show_app_menu)
        self.header.settingsRequested.connect(self.preferences)
        self.header.minimizeRequested.connect(lambda: self.showMinimized())
        self.header.maximizeRequested.connect(self.toggle_maximized)
        self.header.closeRequested.connect(self.close)
        self.mode_bar.modeSelected.connect(self._choose_mode)
        self.mode_bar.moreRequested.connect(self.show_tools_menu)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._show_tab_menu)
        self.tab_new.clicked.connect(self.open_files)

        self.status.pageRequested.connect(self.goto_page)
        self.status.firstRequested.connect(lambda: self._goto_relative("first"))
        self.status.prevRequested.connect(lambda: self._goto_relative("prev"))
        self.status.nextRequested.connect(lambda: self._goto_relative("next"))
        self.status.lastRequested.connect(lambda: self._goto_relative("last"))
        self.status.zoomInRequested.connect(self.zoom_in)
        self.status.zoomOutRequested.connect(self.zoom_out)
        self.status.zoomRequested.connect(self.set_zoom)
        self.status.fitWidthRequested.connect(self.fit_width)
        self.status.fitPageRequested.connect(self.fit_page)
        self.status.layoutRequested.connect(self.set_layout)

        self.home.openRequested.connect(self.open_files)
        self.home.openPathsRequested.connect(self.open_paths)
        self.home.importRequested.connect(self.import_files)
        self.home.quickToolRequested.connect(self.run_quick_tool)
        self.home.removeRecentRequested.connect(self.remove_recent)
        self.home.pinRecentRequested.connect(self.pin_recent)
        self.home.clearRecentRequested.connect(self.clear_recents)

        self.left_panel.pageRequested.connect(self.goto_page)
        self.left_panel.annotationSelected.connect(self._show_annotation)
        self.left_panel.annotationDeleteRequested.connect(self._delete_annotation)
        self.left_panel.collapseRequested.connect(self._collapse_left_panel)
        self.left_panel.searchRequested.connect(self.start_search)
        self.left_panel.searchNextRequested.connect(self.search_next)
        self.left_panel.searchPrevRequested.connect(self.search_previous)
        self.left_panel.searchResultActivated.connect(self._activate_search_result)
        self.left_panel.toast.connect(self.show_toast)

        self.right_panel.closeRequested.connect(self._collapse_right_panel)
        self.right_panel.editMetadataRequested.connect(self.edit_metadata)
        self.right_panel.annotationUpdateRequested.connect(self._update_annotation_content)
        self.right_panel.annotationDeleteRequested.connect(self._delete_annotation)
        self.right_panel.annotationColorRequested.connect(self._set_annotation_color)
        self.right_panel.formValueChanged.connect(self._set_form_value)
        self.right_panel.signaturePlacementRequested.connect(self._place_signature_for_form)
        self.right_panel.pageRequested.connect(self.goto_page)

        self.search = SearchController(self)
        self.search.pageResults.connect(self._on_search_page)
        self.search.progress.connect(self._on_search_progress)
        self.search.finished.connect(self._on_search_finished)
        self.search.failed.connect(self._on_search_failed)

    # --------------------------------------------------------------- lifecycle
    def _restore_window_state(self) -> None:
        available = self._available_geometry()
        splitter_state = self.settings.get("window/splitter_state", b"")
        geometry = self.settings.get("window/geometry", b"")
        restored = False
        if geometry:
            try:
                restored = self.restoreGeometry(geometry)
            except (TypeError, ValueError):
                restored = False
        if (
            not restored
            or not self.size().isValid()
            or self.width() < 900
            or self.height() < 560
        ):
            self._apply_default_geometry(available)
        self._fit_to_screen(available)

        # Panels stay at their saved/default widths even on a small display;
        # they can be collapsed from the View menu. Automatically hiding them
        # here ignored a window the user had deliberately enlarged.
        if splitter_state:
            try:
                self.splitter.restoreState(splitter_state)
            except (TypeError, ValueError):
                pass
        else:
            self.splitter.setSizes([self._left_width, 900, self._right_width])

    @staticmethod
    def _available_geometry():
        screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    @staticmethod
    def _screen_for_rect(rect):
        if rect is not None and rect.isValid():
            screen = QGuiApplication.screenAt(rect.center())
            if screen is not None:
                return screen
            for candidate in QGuiApplication.screens():
                if candidate.availableGeometry().intersects(rect):
                    return candidate
        return QGuiApplication.primaryScreen()

    def _apply_default_geometry(self, available) -> None:
        if available is None:
            self.resize(1440, 900)
            return
        # Open maximised so the workspace fills the device screen. The user
        # can restore the window with the native title-bar button, the
        # in-app header button or Ctrl+Shift+M.
        self.showMaximized()

    def _fit_to_screen(self, available=None) -> None:
        if self.isMaximized() or self.isFullScreen():
            return
        screen = self._screen_for_rect(self.frameGeometry())
        area = screen.availableGeometry() if screen is not None else available
        if area is None:
            return
        width = min(max(self.width(), self.minimumWidth()), area.width())
        height = min(max(self.height(), self.minimumHeight()), area.height())
        if width != self.width() or height != self.height():
            self.resize(width, height)
        frame = self.frameGeometry()
        max_x = area.x() + area.width() - frame.width()
        max_y = area.y() + area.height() - frame.height()
        x = min(max(frame.x(), area.x()), max_x)
        y = min(max(frame.y(), area.y()), max_y)
        if x != frame.x() or y != frame.y():
            self.move(x, y)

    def _on_primary_screen_changed(self, _screen) -> None:
        self._on_screen_geometry_changed()

    def _on_screen_geometry_changed(self, _rect=None) -> None:
        if not self.isVisible() or self.isMaximized() or self.isFullScreen():
            return
        self._fit_to_screen()

    def _on_screens_changed(self, _screen=None) -> None:
        self._connect_screen_signals()
        self._on_screen_geometry_changed()

    def _connect_screen_signals(self) -> None:
        app = QApplication.instance()
        if app is not None and not getattr(self, "_screen_signals_connected", False):
            self._screen_signals_connected = True
            app.primaryScreenChanged.connect(self._on_primary_screen_changed)
            app.screenAdded.connect(self._on_screens_changed)
            app.screenRemoved.connect(self._on_screens_changed)
        targets = getattr(self, "_screen_geometry_targets", [])
        for screen in QGuiApplication.screens():
            if any(screen is existing for existing in targets):
                continue
            screen.availableGeometryChanged.connect(self._on_screen_geometry_changed)
            targets.append(screen)
        self._screen_geometry_targets = targets

    def _after_show(self) -> None:
        handle = self.windowHandle()
        if handle is not None and not getattr(self, "_handle_connected", False):
            self._handle_connected = True
            handle.screenChanged.connect(lambda _screen: self._fit_to_screen())
        self._fit_to_screen()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        # Geometry is only final once the native window exists, so run the
        # screen fit on the next event-loop turn rather than during __init__.
        if not getattr(self, "_show_settled", False):
            self._show_settled = True
            QTimer.singleShot(0, self._after_show)

    def _load_recents(self) -> None:
        try:
            self.home.set_recent(self.recent_store.list())
        except Exception as exc:  # noqa: BLE001 - library errors must stay non-fatal
            self.show_toast(f"Recent files unavailable: {exc}")

    def _remember_recent(self, path: str, pages: int) -> None:
        if not bool(self.settings.get("privacy/remember_recent", True)):
            return
        try:
            self.recent_store.add(path, pages)
            self._load_recents()
        except Exception as exc:  # noqa: BLE001
            self.show_toast(f"Could not update recent documents: {exc}")

    # ---------------------------------------------------------- crash recovery
    def _recovery_enabled(self) -> bool:
        return bool(self.settings.get("files/recovery_enabled", True))

    def _schedule_recovery(self, workspace: DocumentWorkspace) -> None:
        if not self._recovery_enabled():
            return
        if workspace not in self._workspaces or not workspace.session.is_modified:
            return
        timer = self._recovery_timers.get(workspace)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(1400)
            timer.timeout.connect(lambda ws=workspace: self._write_recovery(ws))
            self._recovery_timers[workspace] = timer
        timer.start()

    def _recovery_key(self, workspace: DocumentWorkspace) -> str:
        key = self._recovery_keys.get(workspace)
        if key is None:
            key = uuid4().hex
            self._recovery_keys[workspace] = key
        return key

    def _write_recovery(self, workspace: DocumentWorkspace) -> None:
        if not self._recovery_enabled():
            return
        if workspace not in self._workspaces:
            return
        session = workspace.session
        if not session.is_modified:
            self._clear_recovery(workspace)
            return
        try:
            data = session.encrypted_snapshot()
            source_path = "" if session.is_untitled else session.display_path
            signature = session.disk_signature
            self.recovery_store.save(
                self._recovery_key(workspace),
                data,
                display_name=session.display_name,
                source_path=source_path,
                page_count=session.page_count,
                encrypted=session.is_encrypted,
                source_mtime_ns=signature[0] if signature else None,
                source_size=signature[1] if signature else None,
            )
        except Exception as exc:  # noqa: BLE001 - recovery must never break editing
            self.show_toast(f"Could not write a recovery copy: {exc}")

    def _clear_recovery(self, workspace: DocumentWorkspace) -> None:
        timer = self._recovery_timers.pop(workspace, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        key = self._recovery_keys.pop(workspace, None)
        if key:
            try:
                self.recovery_store.remove(key)
            except OSError:
                pass

    def offer_recovery(self, notify: bool = False) -> None:
        """Show the recovery chooser. Called at startup or from the File menu."""
        if self._closing:
            return
        try:
            entries = self.recovery_store.list()
        except Exception as exc:  # noqa: BLE001
            self._show_error("Recovery unavailable", f"Could not inspect recovery copies.\n\n{exc}")
            return
        if not entries:
            if notify:
                self.show_toast("No unsaved recovery copies were found.")
            return
        self._recovery_offered = True
        dialog = RecoveryDialog(entries, self)
        if dialog.exec() != QDialog.Accepted:
            return
        selected = set(dialog.selected_keys())
        chosen = [entry for entry in entries if entry.key in selected]
        if dialog.discard_selected:
            for entry in chosen:
                self.recovery_store.remove(entry.key)
            self.show_toast(
                f"Discarded {len(chosen)} recovery cop{'y' if len(chosen) == 1 else 'ies'}."
            )
            return
        recovered = 0
        for entry in chosen:
            if self._recover_entry(entry):
                recovered += 1
        if recovered:
            self.show_toast(
                f"Recovered {recovered} unsaved document{'s' if recovered != 1 else ''}."
            )

    def _recover_entry(self, entry) -> bool:
        try:
            data = self.recovery_store.data(entry)
        except OSError as exc:
            self._show_error("Could not recover document", str(exc))
            return False

        source_path = entry.source_path
        display_name = None
        if source_path and self._workspace_for_path(source_path) is not None:
            source_path = ""
            display_name = f"Recovered {entry.display_name}"
        elif not source_path:
            display_name = entry.display_name

        password: str | None = None
        incorrect = False
        session = None
        for _attempt in range(4):
            try:
                session = DocumentSession.recover(
                    data,
                    source_path=source_path,
                    display_name=display_name,
                    password=password,
                    parent=self,
                    disk_signature=(
                        (entry.source_mtime_ns, entry.source_size)
                        if entry.source_mtime_ns is not None and entry.source_size is not None
                        else None
                    ),
                )
                break
            except PdfPasswordRequired:
                password = PasswordDialog.ask(
                    self, entry.display_name, incorrect=incorrect
                )
                if password is None:
                    return False
                incorrect = True
            except Exception as exc:  # noqa: BLE001
                self._show_error(
                    "Could not recover document",
                    f"{entry.display_name} could not be restored.\n\n{exc}",
                )
                return False
        if session is None:
            self._show_error(
                "Could not unlock recovered document",
                "The password did not match. The recovery copy was kept.",
            )
            return False
        try:
            workspace = self._build_workspace(session)
            self._activate_workspace(workspace, "read")
        except Exception as exc:  # noqa: BLE001
            session.close()
            self._show_error("Could not recover document", str(exc))
            return False
        self.recovery_store.remove(entry.key)
        self._recovery_keys.pop(workspace, None)
        self._schedule_recovery(workspace)
        return True

    # ------------------------------------------------------ external changes
    def _check_external_changes(self) -> None:
        if self._closing or not bool(self.settings.get("files/check_external_changes", True)):
            return
        for workspace in list(self._workspaces):
            try:
                status = workspace.session.source_status()
            except Exception:
                continue
            if status in ("changed", "missing"):
                if workspace not in self._external_changed:
                    self._external_changed.add(workspace)
                    self._update_tab(workspace)
                    if workspace is self._active_workspace():
                        self._update_header()
                        self._update_status_text()
                    self.show_toast(
                        f"{workspace.session.display_name} changed on disk. "
                        "Save will ask before overwriting."
                    )
            elif status == "ok" and workspace in self._external_changed:
                self._external_changed.discard(workspace)
                self._update_tab(workspace)
                if workspace is self._active_workspace():
                    self._update_header()
                    self._update_status_text()

    def _confirm_external_save(self, workspace: DocumentWorkspace) -> bool:
        session = workspace.session
        status = session.source_status()
        if status not in ("changed", "missing"):
            return True
        box = QMessageBox(self)
        box.setWindowTitle("File changed on disk")
        box.setIcon(QMessageBox.Warning)
        if status == "missing":
            box.setText(f'"{session.display_name}" is no longer at its original path.')
            box.setInformativeText(
                "Saving will recreate the file. Reloading is not possible because "
                "the source file is missing."
            )
            overwrite = box.addButton("Recreate file", QMessageBox.AcceptRole)
            reload_button = None
        else:
            box.setText(f'"{session.display_name}" changed outside PDF Studio.')
            box.setInformativeText(
                "Another application may have saved a newer version. Overwriting "
                "will replace those changes. Reloading discards the version open here."
            )
            overwrite = box.addButton("Overwrite", QMessageBox.DestructiveRole)
            reload_button = box.addButton("Reload from disk", QMessageBox.ActionRole)
        cancel = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel:
            return False
        if reload_button is not None and clicked is reload_button:
            try:
                session.reload_from_disk()
            except Exception as exc:  # noqa: BLE001
                self._show_error("Could not reload PDF", str(exc))
                return False
            self._external_changed.discard(workspace)
            self._update_tab(workspace)
            self._update_header()
            self._update_status_text()
            self.show_toast(f"Reloaded {session.display_name} from disk.")
            return False
        if clicked is overwrite:
            return True
        return False

    # -------------------------------------------------------------- workspaces
    def _active_workspace(self) -> DocumentWorkspace | None:
        widget = self.center_stack.currentWidget()
        return widget if isinstance(widget, DocumentWorkspace) else None

    def _workspace_index(self, workspace: DocumentWorkspace) -> int:
        try:
            return self._workspaces.index(workspace)
        except ValueError:
            return -1

    def _tab_index(self, workspace: DocumentWorkspace) -> int:
        try:
            return self._tabs.index(workspace)
        except ValueError:
            return -1

    def _workspace_for_path(self, path: str | Path) -> DocumentWorkspace | None:
        try:
            resolved = Path(path).expanduser().resolve()
        except (OSError, RuntimeError):
            return None
        for workspace in self._workspaces:
            session = workspace.session
            if session.is_untitled:
                continue
            try:
                if session.path.resolve() == resolved:
                    return workspace
            except (OSError, RuntimeError):
                continue
        return None

    def _build_workspace(self, session: DocumentSession) -> DocumentWorkspace:
        workspace = DocumentWorkspace(session, self)
        self._workspaces.append(workspace)
        self.center_stack.addWidget(workspace)

        workspace.modifiedChanged.connect(
            lambda modified, ws=workspace: self._on_workspace_modified(ws, modified)
        )
        workspace.saved.connect(lambda path, ws=workspace: self._on_workspace_saved(ws, path))
        workspace.documentChanged.connect(
            lambda structural, ws=workspace: self._on_workspace_changed(ws, structural)
        )
        workspace.toast.connect(self.show_toast)
        workspace.readPageRequested.connect(self._open_page_in_reader)
        workspace.organize.selectionChanged.connect(
            lambda _count, ws=workspace: self._on_organize_selection(ws)
        )
        workspace.organize.extractRequested.connect(
            lambda pages, path, ws=workspace: self._extract_pages(ws, pages, path)
        )

        viewer = workspace.viewer
        viewer.pageChanged.connect(lambda page, ws=workspace: self._on_page_changed(ws, page))
        viewer.zoomChanged.connect(lambda zoom, ws=workspace: self._on_zoom_changed(ws, zoom))
        viewer.selectionChanged.connect(
            lambda _page, text, _quads, ws=workspace: self._on_selection_changed(ws, text)
        )
        viewer.hintChanged.connect(self._on_tool_hint)
        viewer.toolChanged.connect(lambda _tool, ws=workspace: self._on_tool_changed(ws))
        viewer.noteRequested.connect(
            lambda page, x, y, ws=workspace: self._add_note_at(ws, page, x, y)
        )
        viewer.textboxRequested.connect(
            lambda page, x, y, ws=workspace: self._add_textbox_at(ws, page, x, y)
        )
        viewer.textRequested.connect(
            lambda page, x, y, ws=workspace: self._insert_text_at(ws, page, x, y)
        )
        viewer.editTextRequested.connect(
            lambda page, x, y, ws=workspace: self._edit_text_at(ws, page, x, y)
        )
        viewer.signatureRequested.connect(
            lambda page, x, y, ws=workspace: self._signature_clicked(ws, page, x, y)
        )
        viewer.imageRequested.connect(
            lambda page, x, y, ws=workspace: self._place_image_at(ws, page, x, y)
        )
        viewer.redactionRequested.connect(
            lambda page, quads, ws=workspace: self._redact_selection(ws, page, quads)
        )
        viewer.linkActivated.connect(self._open_link)
        viewer.annotationCreated.connect(
            lambda info, ws=workspace: self._annotation_created(ws, info)
        )

        index = self.tabs.count()
        self.tabs.blockSignals(True)
        self.tabs.addTab(icons.icon("file-text"), session.display_name)
        self.tabs.blockSignals(False)
        self._tabs.append(workspace)
        self._set_tab_identity(index, workspace)
        self._install_tab_close(index, workspace)
        self._update_tab(workspace)
        self.tab_strip.show()
        if session.is_modified:
            self._schedule_recovery(workspace)
        return workspace

    def _install_tab_close(self, index: int, workspace: DocumentWorkspace) -> None:
        """Give each document tab an explicit close control.

        QTabBar's built-in close button was being styled away by the global
        stylesheet, which left users with no visible way to close one of
        several open PDFs. A real QToolButton keeps the affordance visible and
        theme-aware in both light and dark modes.
        """
        close = icon_button(
            "x",
            f"Close {workspace.session.display_name}  (Ctrl+W)",
            size=12,
            button_size=22,
            object_name="TabClose",
        )
        close.clicked.connect(
            lambda _checked=False, ws=workspace: self._close_workspace(ws)
        )
        self.tabs.setTabButton(index, QTabBar.RightSide, close)

    def _set_tab_identity(self, index: int, workspace: DocumentWorkspace) -> None:
        session = workspace.session
        tip = session.display_name
        if not session.is_untitled:
            tip = f"{session.display_path}\n{session.page_count} pages"
        if workspace in self._external_changed:
            tip += "\nChanged on disk"
        self.tabs.setTabToolTip(index, tip)

    def _update_tab(self, workspace: DocumentWorkspace) -> None:
        index = self._tab_index(workspace)
        if index <= 0:
            return
        title = workspace.session.display_name
        if workspace.session.is_modified:
            title += "  •"
        self.tabs.setTabText(index, title)
        self._set_tab_identity(index, workspace)

    def _activate_workspace(
        self,
        workspace: DocumentWorkspace,
        mode: str | None = None,
    ) -> None:
        if workspace not in self._workspaces:
            return
        index = self._tab_index(workspace)
        if index < 0:
            return
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(index)
        self.tabs.blockSignals(False)
        self.center_stack.setCurrentWidget(workspace)
        self._last_workspace = workspace
        target = mode or self._doc_modes.get(workspace, "read")
        if target == "home":
            target = "read"
        self._set_mode(target)

    def _on_tab_changed(self, index: int) -> None:
        if index <= 0:
            self._set_mode("home")
            return
        if not (0 <= index < len(self._tabs)):
            return
        workspace = self._tabs[index]
        if workspace is not None:
            self._activate_workspace(workspace)

    def _on_tab_close_requested(self, index: int) -> None:
        if index <= 0 or index >= len(self._tabs):
            return
        workspace = self._tabs[index]
        if workspace is not None:
            self._close_workspace(workspace)

    def _show_tab_menu(self, position) -> None:
        index = self.tabs.tabAt(position)
        if index <= 0 or index >= len(self._tabs):
            return
        workspace = self._tabs[index]
        if workspace is None:
            return
        menu = QMenu(self)
        close = menu.addAction(
            icons.icon("x"), f"Close {workspace.session.display_name}"
        )
        close.triggered.connect(lambda: self._close_workspace(workspace))
        others = menu.addAction("Close other documents")
        others.setEnabled(len(self._workspaces) > 1)
        others.triggered.connect(lambda: self._close_other_documents(workspace))
        close_all = menu.addAction("Close all documents")
        close_all.triggered.connect(self._close_all_documents)
        menu.exec(self.tabs.mapToGlobal(position))

    def _close_other_documents(self, keep: DocumentWorkspace) -> None:
        for workspace in list(self._workspaces):
            if workspace is not keep:
                self._close_workspace(workspace)

    def _close_all_documents(self) -> None:
        for workspace in list(self._workspaces):
            self._close_workspace(workspace)

    def _on_workspace_modified(self, workspace: DocumentWorkspace, modified: bool) -> None:
        if modified:
            self._schedule_recovery(workspace)
        else:
            self._clear_recovery(workspace)
        self._update_tab(workspace)
        if workspace is self._active_workspace():
            self._update_header()
            self._update_action_states()

    def _on_workspace_saved(self, workspace: DocumentWorkspace, path: str) -> None:
        self._external_changed.discard(workspace)
        self._clear_recovery(workspace)
        self._update_tab(workspace)
        session = workspace.session
        self._remember_recent(path, session.page_count)
        if workspace is self._active_workspace():
            self._update_header()
            self._update_status_text()
            self._refresh_right_panel()
            self._update_action_states()
        self.show_toast(f"Saved {Path(path).name}")

    def _on_workspace_changed(self, workspace: DocumentWorkspace, structural: bool) -> None:
        self._schedule_recovery(workspace)
        self._update_tab(workspace)
        if workspace is not self._active_workspace():
            return
        if self._search_matches or self._search_running:
            self._cancel_search(clear_ui=True)
        self.left_panel.on_document_changed(structural)
        self._refresh_right_panel(structural=structural)
        self._sync_status()
        self._update_header()
        self._update_action_states()

    def _on_organize_selection(self, workspace: DocumentWorkspace) -> None:
        if workspace is not self._active_workspace():
            return
        try:
            summary = workspace.organize.selection_summary()
        except Exception:
            summary = ""
        if summary:
            self.status.set_status(summary, busy=bool(self._tasks) or self._search_running)

    # ------------------------------------------------------------------ open
    def _file_dir(self) -> str:
        path = Path(self._last_dir)
        return str(path if path.exists() else Path.home())

    def _remember_dir(self, path: str) -> None:
        if not path:
            return
        candidate = Path(path)
        directory = candidate if candidate.is_dir() else candidate.parent
        if directory.exists():
            self._last_dir = str(directory)
            self.settings.set("files/last_dir", self._last_dir)

    def open_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Open PDFs",
            self._file_dir(),
            "PDF documents (*.pdf *.PDF);;All files (*)",
        )
        if paths:
            self.open_paths(paths)

    def open_paths(self, paths: list[str]) -> None:
        if not paths:
            return
        self._remember_dir(paths[0])
        pdfs: list[str] = []
        imports: list[str] = []
        unsupported: list[str] = []
        seen: set[str] = set()
        for value in paths:
            path = str(value or "").strip()
            if not path or path in seen:
                continue
            seen.add(path)
            if path.lower().endswith(".pdf"):
                pdfs.append(path)
            elif can_import(path):
                imports.append(path)
            else:
                unsupported.append(path)
        for path in pdfs:
            self.open_path(path)
        if imports:
            self.import_to_pdf_workflow(imports)
        if unsupported and not pdfs and not imports:
            self.show_toast(
                "Drop a PDF, Word, Excel, PowerPoint, text, HTML or image file."
            )
        elif unsupported:
            self.show_toast(f"Skipped {Path(unsupported[0]).name}: unsupported file type.")

    def open_path(self, path: str, *, switch: bool = True) -> DocumentWorkspace | None:
        try:
            source = Path(path).expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            self._show_error("Could not open file", str(exc))
            return None
        if not source.exists():
            self._show_error("File not found", f"{source} no longer exists.")
            self._load_recents()
            return None
        existing = self._workspace_for_path(source)
        if existing is not None:
            self._activate_workspace(existing)
            self.show_toast(f"{source.name} is already open.")
            return existing

        session = self._open_session(source)
        if session is None:
            return None
        workspace = self._build_workspace(session)
        self._remember_recent(str(source), session.page_count)
        if switch:
            self._activate_workspace(workspace, "read")
        self._update_action_states()
        return workspace

    def _open_session(self, path: Path) -> DocumentSession | None:
        password: str | None = None
        incorrect = False
        for _attempt in range(4):
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                session = DocumentSession.open(path, password=password, parent=self)
                QApplication.restoreOverrideCursor()
                return session
            except PdfPasswordRequired:
                QApplication.restoreOverrideCursor()
                password = PasswordDialog.ask(self, path.name, incorrect=incorrect)
                if password is None:
                    return None
                incorrect = True
            except PdfError as exc:
                QApplication.restoreOverrideCursor()
                self._show_error("Could not open PDF", str(exc))
                return None
            except Exception as exc:  # noqa: BLE001
                QApplication.restoreOverrideCursor()
                self._show_error(
                    "Could not open PDF",
                    f"An unexpected error occurred while opening {path.name}.\n\n{exc}",
                )
                return None
            finally:
                if QApplication.overrideCursor() is not None:
                    QApplication.restoreOverrideCursor()
        self._show_error(
            "Could not unlock PDF", "The password did not match. Opening was cancelled."
        )
        return None

    # ------------------------------------------------------------------ close
    def close_active(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        self._close_workspace(workspace)

    def _close_workspace(self, workspace: DocumentWorkspace) -> None:
        if not self._confirm_close(workspace):
            return
        if workspace is self._active_workspace():
            self._cancel_search(clear_ui=True)

        index = self._tab_index(workspace)
        if index <= 0:
            return
        active_before = workspace is self._active_workspace()

        self.tabs.blockSignals(True)
        self.tabs.removeTab(index)
        self._tabs.pop(index)
        self.tabs.blockSignals(False)
        self._workspaces.remove(workspace)
        self._doc_modes.pop(workspace, None)
        self._clear_recovery(workspace)
        self._external_changed.discard(workspace)
        self.center_stack.removeWidget(workspace)
        workspace.stop()
        workspace.session.close()
        workspace.deleteLater()

        if not self._workspaces:
            self.tab_strip.hide()
            self._last_workspace = None
            self._set_mode("home")
            self._update_action_states()
            return

        if active_before:
            target_index = min(index, self.tabs.count() - 1)
            if target_index <= 0:
                target_index = self.tabs.count() - 1
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(target_index)
            self.tabs.blockSignals(False)
            target = self._tabs[target_index]
            if target is not None:
                self._activate_workspace(target)
            else:
                self._set_mode("home")
        else:
            active = self._active_workspace()
            if active is not None:
                index = self._tab_index(active)
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(index)
                self.tabs.blockSignals(False)
        self._update_action_states()

    def _confirm_close(self, workspace: DocumentWorkspace) -> bool:
        if not workspace.session.is_modified:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Save changes?")
        box.setIcon(QMessageBox.Question)
        box.setText(f'Save changes to "{workspace.session.display_name}" before closing?')
        box.setInformativeText("Your changes will be lost if you choose Don't Save.")
        save = box.addButton("Save", QMessageBox.AcceptRole)
        discard = box.addButton("Don't Save", QMessageBox.DestructiveRole)
        cancel = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel:
            return False
        if clicked is discard:
            return True
        if clicked is save:
            return self._save_workspace(workspace)
        return False

    # ------------------------------------------------------------------- save
    def _default_save_path(self, workspace: DocumentWorkspace) -> str:
        session = workspace.session
        if not session.is_untitled:
            return session.display_path
        documents = Path.home() / "Documents"
        folder = documents if documents.exists() else Path.home()
        return str(folder / session.display_name)

    def _ensure_pdf_suffix(self, path: str) -> str:
        return path if path.lower().endswith(".pdf") else f"{path}.pdf"

    def save(self) -> None:
        workspace = self._active_workspace()
        if workspace is not None:
            self._save_workspace(workspace)

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            # Apply changes that need a restart or immediate refresh
            apply_theme(QApplication.instance(), self.settings.theme)
            self._load_recents()

    def save_as(self) -> None:
        workspace = self._active_workspace()
        if workspace is not None:
            self._save_workspace(workspace, force_dialog=True)

            self._load_recents()

    def _save_workspace(self, workspace: DocumentWorkspace, *, force_dialog: bool = False) -> bool:
        session = workspace.session
        target = session.path
        if force_dialog or session.is_untitled:
            selected, _ = QFileDialog.getSaveFileName(
                self,
                "Save PDF",
                self._default_save_path(workspace),
                "PDF documents (*.pdf)",
            )
            if not selected:
                return False
            selected = self._ensure_pdf_suffix(selected)
            target = Path(selected).expanduser().resolve()
            other = self._workspace_for_path(target)
            if other is not None and other is not workspace:
                self._show_error(
                    "File already open",
                    "That PDF is open in another tab. Close it before overwriting it.",
                )
                return False
            self._remember_dir(str(target))
        try:
            if (
                not session.is_untitled
                and target.resolve() == session.path.resolve()
                and not self._confirm_external_save(workspace)
            ):
                return False
        except (OSError, RuntimeError):
            pass
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            session.save_as(
                target,
                make_backup=bool(self.settings.get("files/keep_backup", True)),
                preserve_encryption=True,
            )
        except PdfError as exc:
            self._show_error("Could not save PDF", str(exc))
            return False
        except Exception as exc:  # noqa: BLE001
            self._show_error(
                "Could not save PDF",
                f"An unexpected error occurred while saving.\n\n{exc}",
            )
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self._update_tab(workspace)
        return True

    # ------------------------------------------------------------- header state
    def _update_header(self) -> None:
        workspace = self._active_workspace()
        if workspace is None or self._mode == "home":
            self.header.set_document("Home", "", False)
            self.setWindowTitle(APP_NAME)
            return
        session = workspace.session
        path = "" if session.is_untitled else session.display_path
        if workspace in self._external_changed:
            path = f"{path}  ·  changed on disk" if path else "Changed on disk"
        self.header.set_document(session.display_name, path, session.is_modified)
        marker = " •" if session.is_modified else ""
        self.setWindowTitle(f"{session.display_name}{marker} — {APP_NAME}")

    def _sync_status(self) -> None:
        workspace = self._active_workspace()
        if workspace is None or self._mode == "home":
            self.status.set_document(1, 0, False)
            self.status.set_zoom(1.0)
            self.status.set_layout_text("continuous")
        else:
            viewer = workspace.viewer
            self.status.set_document(workspace.session.page_count, viewer.current_page, True)
            self.status.set_zoom(viewer.zoom)
            self.status.set_layout_text(viewer.layout_mode)
        self._update_status_text()

    def _update_status_text(self) -> None:
        if self._tasks:
            return
        workspace = self._active_workspace()
        if self._search_running:
            query = self._search_query or ""
            self.status.set_status(f'Searching for “{query}”…', busy=True)
            return
        if workspace is None or self._mode == "home":
            self.status.set_status("Ready", busy=False)
            return
        if workspace in self._external_changed:
            self.status.set_status(
                "Changed on disk · Save will ask before overwriting", busy=False
            )
            return
        count = workspace.session.page_count
        noun = "page" if count == 1 else "pages"
        self.status.set_status(f"Ready · {count} {noun}", busy=False)

    # ------------------------------------------------------------------- modes
    def _choose_mode(self, mode: str) -> None:
        if mode == "home":
            self._set_mode("home")
            return
        workspace = self._active_workspace()
        if workspace is None:
            if not self._workspaces:
                self.show_toast("Open a document first.")
                self.mode_bar.set_mode(self._mode)
                return
            workspace = self._last_workspace or self._workspaces[-1]
            self._activate_workspace(workspace, mode)
            return
        self._set_mode(mode)

    def _set_mode(self, mode: str, *, reset_tool: bool = True) -> None:
        if mode not in ("home", "read", "comment", "edit", "organize", "convert", "fill", "protect"):
            return
        workspace = self._active_workspace()
        if mode != "home" and workspace is None:
            if not self._workspaces:
                mode = "home"
            else:
                workspace = self._last_workspace or self._workspaces[-1]
                self.center_stack.setCurrentWidget(workspace)
        previous = self._mode
        if mode == "home":
            if previous != "home":
                self._capture_panel_widths()
                # Detach first: the last document may already have been closed.
                self.left_panel.set_workspace(None)
                self._cancel_search(clear_ui=True)
            self._mode = "home"
            self.center_stack.setCurrentWidget(self.home)
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(0)
            self.tabs.blockSignals(False)
            self.left_panel.set_workspace(None)
            self.left_panel.hide()
            self.right_panel.hide()
            self._right_context = "empty"
            self.home.set_recent(self._recents())
            self.home.scroll_to_top()
        else:
            assert workspace is not None
            self._mode = mode
            self._doc_modes[workspace] = mode
            self._last_workspace = workspace
            self.center_stack.setCurrentWidget(workspace)
            index = self._tab_index(workspace)
            if index > 0:
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(index)
                self.tabs.blockSignals(False)
            workspace.set_mode("organize" if mode == "organize" else "read")
            if reset_tool:
                # Entering Edit mode should put the caret on existing text
                # immediately. Requiring a second click on the "Edit text"
                # toolbar button made in-place editing look broken, especially
                # on OCR copies where the text layer is invisible.
                preferred_tool = "edittext" if mode == "edit" else "select"
                if workspace.viewer.tool != preferred_tool:
                    workspace.viewer.set_tool(preferred_tool)
            self.left_panel.set_workspace(workspace)
            default_tab = {
                "comment": TAB_COMMENTS,
                "read": TAB_PAGES,
                "edit": TAB_PAGES,
                "organize": TAB_PAGES,
                "convert": TAB_PAGES,
                "fill": TAB_PAGES,
                "protect": TAB_PAGES,
            }.get(mode, TAB_PAGES)
            if previous != mode or previous == "home":
                self.left_panel.show_tab(default_tab)
            if mode == "fill":
                self.right_panel.show_forms(workspace.session, workspace.viewer.current_page)
                self._right_context = "forms"
                self._right_annotation = None
            else:
                self.right_panel.show_document(workspace.session, workspace.viewer.current_page)
                self._right_context = "document"
                self._right_annotation = None
            self.left_panel.setVisible(self._left_enabled)
            self.right_panel.setVisible(self._right_enabled)
            if self._left_enabled or self._right_enabled:
                QTimer.singleShot(0, self._apply_panel_widths)
            workspace.activate()

        self.mode_bar.set_mode(mode)
        self.mode_bar.set_has_document(bool(self._workspaces))
        self._build_context()
        self._sync_status()
        self._update_header()
        self._update_action_states()

    def _build_context(self) -> None:
        toolbar = self.context
        toolbar.clear()
        mode = self._mode

        if mode == "home":
            toolbar.add_button(
                "open", "folder-open", "Open", "Open PDFs (Ctrl+O)", self.open_files,
                accent=True,
            )
            toolbar.add_button(
                "import", "file-up", "Import", "Convert a file to PDF (Ctrl+Shift+I)",
                self.import_files, accent=True,
            )
            toolbar.add_button(
                "merge", "merge", "Merge", "Combine PDFs into a new file", self.merge_dialog,
                accent=True,
            )
            toolbar.add_button(
                "images", "file-plus", "From images", "Create a PDF from images",
                self.images_to_pdf, accent=True,
            )
            toolbar.add_button(
                "compare", "git-compare", "Compare", "Review two versions",
                self.compare_documents, accent=True,
            )
        elif mode == "read":
            toolbar.add_icon(
                "select", "mouse-pointer", "Select text (V)", lambda: self._set_tool("select"),
                checkable=True, checked=True,
            )
            toolbar.add_icon(
                "hand", "hand", "Pan", lambda: self._set_tool("hand"), checkable=True
            )
            toolbar.add_separator()
            toolbar.add_icon(
                "rotate_left", "rotate-ccw", "Rotate page left", lambda: self._rotate_page(-90)
            )
            toolbar.add_icon(
                "rotate_right", "rotate-cw", "Rotate page right", lambda: self._rotate_page(90)
            )
            toolbar.add_separator()
            toolbar.add_button(
                "find", "search", "Find", "Search inside this document (Ctrl+F)", self.focus_search
            )
            toolbar.add_button(
                "layout", "grid-2x2", "Layout", "Toggle continuous / single-page layout",
                self.toggle_layout,
            )
            toolbar.add_button(
                "details", "file-search", "Details", "Document properties and metadata",
                self.edit_metadata,
            )
            toolbar.set_tool_group({"select": "select", "hand": "hand"}, self._current_tool())
        elif mode == "comment":
            toolbar.add_icon(
                "select", "mouse-pointer", "Select text", lambda: self._set_tool("select"),
                checkable=True, checked=True,
            )
            toolbar.add_icon(
                "highlight", "highlighter", "Highlight (H)",
                lambda: self._set_tool("highlight"), checkable=True,
            )
            toolbar.add_icon(
                "underline", "underline", "Underline (U)",
                lambda: self._set_tool("underline"), checkable=True,
            )
            toolbar.add_icon(
                "strikeout", "strikethrough", "Strikeout",
                lambda: self._set_tool("strikeout"), checkable=True,
            )
            toolbar.add_separator()
            toolbar.add_icon(
                "note", "sticky-note", "Note (N)", lambda: self._set_tool("note"),
                checkable=True,
            )
            toolbar.add_icon(
                "ink", "pen-tool", "Draw", lambda: self._set_tool("ink"), checkable=True
            )
            toolbar.add_icon(
                "rect", "square", "Rectangle", lambda: self._set_tool("rect"), checkable=True
            )
            toolbar.add_icon(
                "textbox", "type", "Text box", lambda: self._set_tool("textbox"), checkable=True
            )
            toolbar.add_icon(
                "stamp", "stamp", "Stamp", lambda: self._set_tool("stamp"), checkable=True
            )
            toolbar.add_separator()
            toolbar.add_icon(
                "colour", "square", "Annotation colour", self._pick_annotation_color
            )
            toolbar.add_button(
                "flatten", "layers", "Flatten", "Bake annotations into page content",
                self.flatten_annotations,
            )
            toolbar.set_tool_group(
                {
                    "select": "select",
                    "highlight": "highlight",
                    "underline": "underline",
                    "strikeout": "strikeout",
                    "note": "note",
                    "ink": "ink",
                    "rect": "rect",
                    "textbox": "textbox",
                    "stamp": "stamp",
                },
                self._current_tool(),
            )
        elif mode == "edit":
            toolbar.add_button(
                "edittext", "pencil-line", "Edit text", "Click existing text to rewrite it in place",
                lambda: self._set_tool("edittext"), checkable=True,
            )
            toolbar.add_icon(
                "select", "mouse-pointer", "Select text", lambda: self._set_tool("select"),
                checkable=True,
            )
            toolbar.add_button(
                "text", "type", "Add text", "Click the page to insert text",
                lambda: self._set_tool("text"), checkable=True,
            )
            toolbar.add_button(
                "textbox", "type", "Text box", "Drag on the page to place a text box",
                lambda: self._set_tool("textbox"), checkable=True,
            )
            toolbar.add_button(
                "image", "image", "Image", "Click the page to place an image",
                lambda: self._set_tool("image"), checkable=True,
            )
            toolbar.add_button(
                "replace", "file-search", "Replace", "Find and replace existing text (Ctrl+H)",
                self.replace_text,
            )
            toolbar.add_separator()
            toolbar.add_icon("undo", "undo-2", "Undo (Ctrl+Z)", self.undo)
            toolbar.add_icon("redo", "redo-2", "Redo (Ctrl+Shift+Z)", self.redo)
            toolbar.add_separator()
            toolbar.add_icon(
                "rotate_left", "rotate-ccw", "Rotate page left", lambda: self._rotate_page(-90)
            )
            toolbar.add_icon(
                "rotate_right", "rotate-cw", "Rotate page right", lambda: self._rotate_page(90)
            )
            toolbar.add_button(
                "details", "file-search", "Details", "Edit document metadata", self.edit_metadata
            )
            toolbar.set_tool_group(
                {
                    "select": "select",
                    "edittext": "edittext",
                    "text": "text",
                    "textbox": "textbox",
                    "image": "image",
                },
                self._current_tool(),
            )
        elif mode == "organize":
            toolbar.add_icon(
                "rotate_left", "rotate-ccw", "Rotate selected left",
                lambda: self._organize("rotate_selected", -90),
            )
            toolbar.add_icon(
                "rotate_right", "rotate-cw", "Rotate selected right",
                lambda: self._organize("rotate_selected", 90),
            )
            toolbar.add_icon(
                "move_left", "chevron-left", "Move selected earlier",
                lambda: self._organize("move_selected", -1),
            )
            toolbar.add_icon(
                "move_right", "chevron-right", "Move selected later",
                lambda: self._organize("move_selected", 1),
            )
            toolbar.add_separator()
            toolbar.add_icon(
                "duplicate", "copy", "Duplicate selected pages",
                lambda: self._organize("duplicate_selected"),
            )
            toolbar.add_icon(
                "delete", "trash-2", "Delete selected pages",
                lambda: self._organize("delete_selected"),
            )
            toolbar.add_icon(
                "blank", "file-plus", "Insert blank page",
                lambda: self._organize("insert_blank"),
            )
            toolbar.add_separator()
            toolbar.add_icon(
                "extract", "download", "Extract selected pages",
                lambda: self._organize("extract_selected"),
            )
            toolbar.add_icon(
                "insert_pdf", "combine", "Insert PDF pages",
                lambda: self._organize("insert_pdf"),
            )
            toolbar.add_icon(
                "merge_into", "merge", "Append PDFs to this document",
                lambda: self._organize("merge_into"),
            )
            toolbar.add_separator()
            toolbar.add_button(
                "read", "book-open", "Read", "Open the selected page in the reader",
                self._read_selected_page,
            )
        elif mode == "convert":
            toolbar.add_button(
                "export", "file-output", "Export", "Export to Word, Excel or PowerPoint",
                self.export_document,
            )
            toolbar.add_button(
                "images_out", "image", "To images", "Export every page as PNG or JPEG",
                self.export_images,
            )
            toolbar.add_button(
                "text_out", "file-text", "To text", "Extract document text",
                self.export_text,
            )
            toolbar.add_button(
                "split", "split", "Split", "Create separate PDF files", self.split_document
            )
            toolbar.add_separator()
            toolbar.add_button(
                "compress", "file-output", "Compress", "Write a smaller copy", self.compress_copy
            )
            toolbar.add_button(
                "ocr", "scan-text", "Recognise text",
                "Read text from scans and add it to this document",
                self.ocr_document_in_session,
            )
            toolbar.add_button(
                "ocr-copy", "file-output", "OCR copy",
                "Write a separate searchable copy of a scan",
                self.ocr_document,
            )
            toolbar.add_button(
                "protect", "lock", "Protect", "Write a password-protected copy",
                self.protect_copy,
            )
            toolbar.add_button(
                "unlock", "unlock", "Unlock", "Remove a known password from a copy",
                self.unlock_pdf,
            )
            toolbar.add_separator()
            toolbar.add_button(
                "merge", "merge", "Merge", "Combine PDFs", self.merge_dialog
            )
            toolbar.add_button(
                "images", "file-plus", "From images", "Create a PDF from images",
                self.images_to_pdf,
            )
            toolbar.add_button(
                "import", "file-up", "Import", "Convert a file to PDF",
                self.import_files,
            )
            toolbar.add_button(
                "office", "file-up", "Office", "Convert an Office file with LibreOffice",
                self.convert_office,
            )
        elif mode == "fill":
            toolbar.add_button(
                "signature", "signature", "Place signature",
                "Create and place a visual signature", self._start_signature_placement,
            )
            toolbar.add_button(
                "fields", "panel-right", "Form fields", "Show form fields in the properties panel",
                self._show_form_fields,
            )
            toolbar.add_separator()
            toolbar.add_button(
                "flatten", "layers", "Flatten", "Bake annotations and signatures into the page",
                self.flatten_annotations,
            )
            toolbar.add_button(
                "details", "file-search", "Details", "Document properties and metadata",
                self.edit_metadata,
            )
        elif mode == "protect":
            toolbar.add_icon(
                "select", "mouse-pointer", "Select text", lambda: self._set_tool("select"),
                checkable=True, checked=True,
            )
            toolbar.add_icon(
                "redact", "shield", "Redact", lambda: self._set_tool("redact"), checkable=True
            )
            toolbar.add_separator()
            toolbar.add_button(
                "protect", "lock", "Protect copy", "Save an encrypted copy", self.protect_copy
            )
            toolbar.add_button(
                "unlock", "unlock", "Unlock copy", "Remove a known password from a copy",
                self.unlock_pdf,
            )
            toolbar.add_button(
                "metadata", "file-text", "Metadata", "Edit document details", self.edit_metadata
            )
            toolbar.add_button(
                "watermark", "stamp", "Watermark", "Stamp text across every page",
                self.add_watermark,
            )
            toolbar.add_button(
                "numbers", "list", "Page numbers", "Number every page", self.add_page_numbers
            )
            toolbar.add_separator()
            toolbar.add_button(
                "clean", "wand-sparkles", "Clean", "Remove metadata and hidden data",
                self.clean_metadata,
            )
            toolbar.add_button(
                "sanitize", "shield", "Sanitize", "Remove attachments and links", self.sanitize
            )
            toolbar.add_button(
                "attach", "paperclip", "Attach", "Embed a file in this PDF", self.attach_file
            )
            toolbar.set_tool_group(
                {"select": "select", "redact": "redact"}, self._current_tool()
            )

        toolbar.finish()
        self._update_context_hint()

    def _update_context_hint(self) -> None:
        workspace = self._active_workspace()
        if workspace is None or self._mode == "home":
            self.context.set_hint("Workspace", "Open a PDF or choose a workflow below")
            return
        tool = workspace.viewer.tool
        if self._mode == "organize":
            self.context.set_hint(
                "Organize", "Drag to reorder · undo available until save"
            )
            return
        if self._mode == "convert":
            self.context.set_hint(
                "Convert", "Outputs are copies · source untouched"
            )
            return
        if self._mode == "edit" and tool == "edittext":
            self.context.set_hint(
                "Edit text", "Click any line to rewrite it in place · Ctrl+Z to undo"
            )
            return
        if self._mode == "edit" and tool == "select":
            self.context.set_hint(
                "Edit", "Select text to copy · choose Edit text to rewrite a line"
            )
            return
        if self._mode == "fill" and tool == "select":
            self.context.set_hint(
                "Fill & Sign", "Signatures are visual, not cryptographic"
            )
            return
        if self._mode == "protect" and tool == "select":
            self.context.set_hint(
                "Protect", "Redaction removes content · copies stay separate"
            )
            return
        title, detail = TOOL_HINTS.get(tool, ("", ""))
        if title:
            self.context.set_hint(title, detail)

    def _current_tool(self) -> str:
        workspace = self._active_workspace()
        return workspace.viewer.tool if workspace is not None else "select"

    def _set_tool(self, tool: str) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        if self._mode in ("home", "organize"):
            self._set_mode("read")
            workspace = self._active_workspace()
        if workspace is None:
            return
        workspace.viewer.set_tool(tool)
        workspace.viewer.setFocus(Qt.OtherFocusReason)

    def _on_tool_changed(self, workspace: DocumentWorkspace) -> None:
        if workspace is not self._active_workspace():
            return
        for tool in (
            "select",
            "hand",
            "highlight",
            "underline",
            "strikeout",
            "note",
            "ink",
            "rect",
            "textbox",
            "text",
            "image",
            "stamp",
            "signature",
            "redact",
        ):
            self.context.set_checked(tool, workspace.viewer.tool == tool)
        self._update_context_hint()

    def _on_tool_hint(self, _title: str, _detail: str) -> None:
        self._update_context_hint()

    def _pick_annotation_color(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        current = QColor.fromRgbF(*workspace.viewer.annotation_color)
        colour = QColorDialog.getColor(current, self, "Annotation colour")
        if not colour.isValid():
            return
        rgb = (colour.redF(), colour.greenF(), colour.blueF())
        workspace.viewer.set_annotation_color(rgb)
        self.show_toast("Annotation colour updated.")

    def _rotate_page(self, delta: int) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        page = workspace.viewer.current_page
        try:
            workspace.session.rotate_pages([page], delta)
            self.show_toast(f"Rotated page {page + 1}.")
        except PdfError as exc:
            self._show_error("Could not rotate page", str(exc))

    def toggle_layout(self) -> None:
        workspace = self._reader_workspace()
        if workspace is None:
            return
        viewer = workspace.viewer
        mode = "single" if viewer.layout_mode == "continuous" else "continuous"
        viewer.set_layout_mode(mode)
        self.status.set_layout_text(mode)

    def _organize(self, method: str, *args) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        try:
            getattr(workspace.organize, method)(*args)
        except Exception as exc:  # noqa: BLE001
            self.show_toast(str(exc))

    def _extract_pages(self, workspace: DocumentWorkspace, pages, path: str) -> None:
        output = self._ensure_pdf_suffix(path)
        try:
            output = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output = output
        if not self._confirm_output_path(output, title="Replace extracted PDF?"):
            return
        selected = [int(page) for page in pages]
        try:
            workspace.session.extract_pages(selected, output)
        except PdfError as exc:
            self._show_error("Could not extract pages", str(exc))
            return
        self._remember_dir(output)
        count = len(selected)
        message = (
            f"Extracted {count} page{'s' if count != 1 else ''} from "
            f"{workspace.session.display_name}."
        )
        self._offer_open_output(output, "Extraction complete", message)

    def _read_selected_page(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        pages = workspace.organize.selected_pages()
        page = pages[0] if pages else workspace.viewer.current_page
        self._set_mode("read")
        self.goto_page(page)

    def _open_page_in_reader(self, page: int) -> None:
        if self._mode == "organize":
            self._set_mode("read")
        self.goto_page(page)

    def _show_form_fields(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        self._ensure_right_panel(True)
        self.right_panel.show_forms(workspace.session, workspace.viewer.current_page)
        self._right_context = "forms"
        self._right_annotation = None

    # ---------------------------------------------------------------- panels
    def _recents(self):
        try:
            return self.recent_store.list()
        except Exception:
            return []

    def _capture_panel_widths(self) -> None:
        sizes = self.splitter.sizes()
        if len(sizes) == 3:
            if sizes[0] > 0:
                self._left_width = sizes[0]
            if sizes[2] > 0:
                self._right_width = sizes[2]

    def _apply_panel_widths(self) -> None:
        total = max(600, self.splitter.width())
        left = self._left_width if self._left_enabled else 0
        right = self._right_width if self._right_enabled else 0
        center = max(360, total - left - right - 2)
        self.splitter.setSizes([left, center, right])

    def _toggle_left_panel(self, checked: bool | None = None) -> None:
        self._ensure_left_panel(bool(checked) if checked is not None else not self._left_enabled)

    def _toggle_right_panel(self, checked: bool | None = None) -> None:
        self._ensure_right_panel(bool(checked) if checked is not None else not self._right_enabled)

    def _collapse_left_panel(self) -> None:
        self._ensure_left_panel(False)

    def _collapse_right_panel(self) -> None:
        self._ensure_right_panel(False)

    def _ensure_left_panel(self, shown: bool) -> None:
        if not shown:
            self._capture_panel_widths()
        self._left_enabled = bool(shown)
        if self._mode != "home":
            self.left_panel.setVisible(self._left_enabled)
            if self._left_enabled:
                QTimer.singleShot(0, self._apply_panel_widths)
        self.act_left_panel.blockSignals(True)
        self.act_left_panel.setChecked(self._left_enabled)
        self.act_left_panel.blockSignals(False)

    def _ensure_right_panel(self, shown: bool) -> None:
        if not shown:
            self._capture_panel_widths()
        self._right_enabled = bool(shown)
        if self._mode != "home":
            self.right_panel.setVisible(self._right_enabled)
            if self._right_enabled:
                QTimer.singleShot(0, self._apply_panel_widths)
        self.act_right_panel.blockSignals(True)
        self.act_right_panel.setChecked(self._right_enabled)
        self.act_right_panel.blockSignals(False)

    def _refresh_right_panel(self, *, structural: bool = False) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        session = workspace.session
        if self._right_context == "forms":
            if structural:
                self.right_panel.show_forms(session, workspace.viewer.current_page)
            else:
                self.right_panel.update_forms(session)
            return
        if self._right_context == "annotation" and self._right_annotation is not None:
            page, xref = self._right_annotation
            try:
                found = next(
                    (item for item in session.annotations(page) if item.xref == xref),
                    None,
                )
            except PdfError:
                found = None
            if found is not None:
                self.right_panel.show_annotation(found)
                return
            self._right_context = "document"
            self._right_annotation = None
        self.right_panel.show_document(session, workspace.viewer.current_page)

    def _show_annotation(self, info) -> None:
        self.right_panel.show_annotation(info)
        self._right_context = "annotation"
        self._right_annotation = (info.page, info.xref)

    def _annotation_created(self, workspace: DocumentWorkspace, info) -> None:
        if workspace is not self._active_workspace():
            return
        self.left_panel.on_document_changed(False)
        if self._right_enabled:
            self.right_panel.show_annotation(info)
            self._right_context = "annotation"
            self._right_annotation = (info.page, info.xref)
        self._update_action_states()

    def _update_annotation_content(self, page: int, xref: int, content: str) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        try:
            info = workspace.session.update_annotation(page, xref, content=content)
        except PdfError as exc:
            self._show_error("Could not update annotation", str(exc))
            return
        self._right_context = "annotation"
        self._right_annotation = (page, xref)
        self.right_panel.update_annotation(info)
        self.left_panel.on_document_changed(False)
        self.show_toast("Comment updated.")

    def _delete_annotation(self, page: int, xref: int) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        try:
            workspace.session.delete_annotation(page, xref)
        except PdfError as exc:
            self._show_error("Could not delete annotation", str(exc))
            return
        self._right_context = "document"
        self._right_annotation = None
        self.left_panel.on_document_changed(False)
        self._refresh_right_panel()
        self.show_toast("Annotation deleted.")

    def _set_annotation_color(self, page: int, xref: int, color) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        try:
            info = workspace.session.update_annotation(page, xref, color=color)
        except PdfError as exc:
            self._show_error("Could not change annotation colour", str(exc))
            return
        self.right_panel.update_annotation(info)
        self.left_panel.on_document_changed(False)
        self.show_toast("Annotation colour updated.")

    def _set_form_value(self, page: int, name: str, value) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        try:
            workspace.session.set_form_value(page, name, value)
        except PdfError as exc:
            self._show_error("Could not update form field", str(exc))

    # -------------------------------------------------------------- navigation
    def _reader_workspace(self) -> DocumentWorkspace | None:
        workspace = self._active_workspace()
        if workspace is None:
            return None
        if self._mode in ("home", "organize"):
            self._set_mode("read")
            workspace = self._active_workspace()
        return workspace

    def goto_page(self, page: int) -> None:
        workspace = self._reader_workspace()
        if workspace is None:
            return
        workspace.viewer.goto_page(page)

    def _goto_relative(self, where: str) -> None:
        workspace = self._reader_workspace()
        if workspace is None:
            return
        viewer = workspace.viewer
        if where == "first":
            viewer.first_page()
        elif where == "prev":
            viewer.prev_page()
        elif where == "next":
            viewer.next_page()
        elif where == "last":
            viewer.last_page()

    def zoom_in(self) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.zoom_in()

    def zoom_out(self) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.zoom_out()

    def set_zoom(self, zoom: float) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.set_zoom(zoom)

    def fit_width(self) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.fit_width()

    def fit_page(self) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.fit_page()

    def actual_size(self) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.actual_size()

    def set_layout(self, mode: str) -> None:
        workspace = self._reader_workspace()
        if workspace is not None:
            workspace.viewer.set_layout_mode(mode)
            self.status.set_layout_text(mode)

    def _on_page_changed(self, workspace: DocumentWorkspace, page: int) -> None:
        if workspace is not self._active_workspace():
            return
        self.status.set_current_page(page, workspace.session.page_count)
        self.left_panel.set_current_page(page)
        if self._right_context == "document":
            self.right_panel.refresh_document_page(page)

    def _on_zoom_changed(self, workspace: DocumentWorkspace, zoom: float) -> None:
        if workspace is self._active_workspace():
            self.status.set_zoom(zoom)

    def _on_selection_changed(self, workspace: DocumentWorkspace, text: str) -> None:
        if workspace is not self._active_workspace():
            return
        if text:
            self.status.set_selection_status(len(text))
        else:
            self._update_status_text()

    def _open_link(self, uri: str) -> None:
        url = QUrl(uri)
        if url.scheme().lower() not in ("http", "https", "mailto"):
            self.show_toast("Only web and email links are opened from PDF Studio.")
            return
        QDesktopServices.openUrl(url)
        self.show_toast("Opened link in your browser.")

    def next_document(self) -> None:
        if self.tabs.count() <= 2:
            return
        index = self.tabs.currentIndex()
        self.tabs.setCurrentIndex(1 if index >= self.tabs.count() - 1 else index + 1)

    def previous_document(self) -> None:
        if self.tabs.count() <= 2:
            return
        index = self.tabs.currentIndex()
        self.tabs.setCurrentIndex(self.tabs.count() - 1 if index <= 1 else index - 1)

    # ------------------------------------------------------------------ search
    def focus_search(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document to search inside it.")
            return
        self._ensure_left_panel(True)
        self.left_panel.show_tab(TAB_SEARCH)
        selection = workspace.viewer.selection_text.strip()
        if selection and len(selection) <= 120 and "\n" not in selection:
            self.left_panel.search_field.setText(selection)
        self.left_panel.focus_search()

    def start_search(self, query: str) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document to search inside it.")
            return
        query = query.strip()
        if not query:
            self._cancel_search(clear_ui=True)
            return
        self._ensure_left_panel(True)
        self.left_panel.search_started(query)
        workspace.viewer.clear_search()
        self._search_matches = []
        self._search_active = -1
        self._search_query = query
        self._search_running = True
        try:
            source = workspace.search_source()
        except Exception as exc:  # noqa: BLE001
            self._search_running = False
            self.left_panel.search_failed(str(exc))
            return
        self.search.start(source, query)
        self._update_status_text()

    def _on_search_page(self, page: int, matches) -> None:
        workspace = self._active_workspace()
        if workspace is None or not self._search_running:
            return
        self._search_matches.extend(matches)
        self.left_panel.add_search_matches(page, matches)
        workspace.viewer.set_search_matches(self._search_matches)

    def _on_search_progress(self, done: int, total: int) -> None:
        if not self._search_running:
            return
        self.status.set_status(f"Searching page {done} of {total}…", busy=True)

    def _on_search_finished(self, _count: int) -> None:
        workspace = self._active_workspace()
        self._search_running = False
        self.left_panel.finish_search(len(self._search_matches))
        if workspace is not None:
            workspace.viewer.set_search_matches(self._search_matches)
        self._update_status_text()

    def _on_search_failed(self, message: str) -> None:
        self._search_running = False
        self.left_panel.search_failed(message)
        self._update_status_text()

    def _search_step(self, delta: int) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        if not self._search_matches:
            if self._search_query:
                self.start_search(self._search_query)
            else:
                self.focus_search()
            return
        if self._search_running:
            self.show_toast("Search is still running.")
            return
        index = (self._search_active + delta) % len(self._search_matches)
        self._search_active = index
        workspace.viewer.goto_search_result(index)
        self.left_panel.set_active_result(index)
        self.left_panel.show_tab(TAB_SEARCH)

    def search_next(self) -> None:
        self._search_step(1)

    def search_previous(self) -> None:
        self._search_step(-1)

    def _activate_search_result(self, index: int) -> None:
        workspace = self._active_workspace()
        if workspace is None or not (0 <= index < len(self._search_matches)):
            return
        self._search_active = index
        workspace.viewer.goto_search_result(index)
        self.left_panel.set_active_result(index)

    def _cancel_search(self, *, clear_ui: bool = False) -> None:
        self.search.cancel()
        was_running = self._search_running
        self._search_running = False
        if clear_ui:
            workspace = self._active_workspace()
            if workspace is not None:
                workspace.viewer.clear_search()
            if hasattr(self, "left_panel"):
                self.left_panel.reset_search()
            self._search_matches = []
            self._search_active = -1
            self._search_query = ""
            if was_running:
                self._update_status_text()

    # ------------------------------------------------------------- basic edits
    @staticmethod
    def _text_focus():
        focus = QApplication.focusWidget()
        if isinstance(focus, (QLineEdit, QPlainTextEdit, QTextEdit)):
            return focus
        return None

    def undo(self) -> None:
        focus = self._text_focus()
        if focus is not None:
            focus.undo()
            return
        workspace = self._active_workspace()
        if workspace is None:
            return
        label = workspace.undo()
        if label:
            self.show_toast(f"Undid “{label}”.")
        else:
            self.show_toast("Nothing to undo.")

    def redo(self) -> None:
        focus = self._text_focus()
        if focus is not None:
            focus.redo()
            return
        workspace = self._active_workspace()
        if workspace is None:
            return
        label = workspace.redo()
        if label:
            self.show_toast(f"Redid “{label}”.")
        else:
            self.show_toast("Nothing to redo.")

    def copy(self) -> None:
        focus = self._text_focus()
        if focus is not None:
            focus.copy()
            return
        workspace = self._active_workspace()
        if workspace is not None:
            workspace.viewer.copy_selection()

    def select_all(self) -> None:
        focus = self._text_focus()
        if focus is not None:
            focus.selectAll()
            return
        workspace = self._active_workspace()
        if workspace is not None:
            workspace.viewer.select_all_on_page()

    def print_active(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document to print it.")
            return
        try:
            printed = print_document(workspace.session, self)
        except PdfError as exc:
            self._show_error("Could not print", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._show_error("Could not print", f"The print job failed.\n\n{exc}")
            return
        if printed:
            self.show_toast("Print job sent.")

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def toggle_maximized(self) -> None:
        """Maximise or restore the window.

        This is the window's own control (native title bar, in-app header
        button and Ctrl+Shift+M). It is deliberately not offered from the
        overflow menu.
        """
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        else:
            self.showMaximized()

    def toggle_theme(self) -> None:
        self._apply_theme("dark" if self.settings.theme == "light" else "light")

    def _apply_theme(self, mode: str) -> None:
        app = QApplication.instance()
        if app is None:
            return
        apply_theme(app, mode)
        self.settings.theme = mode
        self.settings.sync()
        self.header.refresh_theme()
        self.header.set_theme(mode)
        self.mode_bar.refresh_theme()
        self.status.refresh_theme()
        self.left_panel.refresh_theme()
        self.right_panel.refresh_theme()
        self.tabs.setTabIcon(0, icons.icon("house"))
        for index in range(1, self.tabs.count()):
            self.tabs.setTabIcon(index, icons.icon("file-text"))
            close = self.tabs.tabButton(index, QTabBar.RightSide)
            if close is not None:
                close.setIcon(icons.icon("x"))
        self.tab_new.setIcon(icons.icon("plus"))
        self._rebuild_home()
        self._build_context()
        self._sync_status()

    def _rebuild_home(self) -> None:
        if not hasattr(self, "home"):
            return
        old = self.home
        new = HomeView(self.center_stack)
        self._wire_home(new)
        new.set_recent(self._recents())
        self.center_stack.addWidget(new)
        if self.center_stack.currentWidget() is old:
            self.center_stack.setCurrentWidget(new)
        self.center_stack.removeWidget(old)
        old.deleteLater()
        self.home = new

    # --------------------------------------------------------------- preferences
    def preferences(self) -> None:
        old_theme = self.settings.theme
        remember_before = bool(self.settings.get("privacy/remember_recent", True))
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != SettingsDialog.Accepted:
            return
        try:
            self.recent_store.limit = max(4, int(self.settings.get("files/recent_limit", 12)))
        except (TypeError, ValueError):
            pass
        remember_after = bool(self.settings.get("privacy/remember_recent", True))
        if remember_before and not remember_after:
            answer = QMessageBox.question(
                self,
                "Forget recent documents?",
                "Recent document history is no longer being recorded. "
                "Clear the existing history as well? Pinned items are kept.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer == QMessageBox.Yes:
                try:
                    self.recent_store.clear()
                except Exception as exc:  # noqa: BLE001
                    self.show_toast(f"Could not clear history: {exc}")
        if self.settings.theme != old_theme:
            self._apply_theme(self.settings.theme)
        if bool(self.settings.get("files/check_external_changes", True)):
            self._external_timer.start()
        else:
            self._external_timer.stop()
            self._external_changed.clear()
        if not self._recovery_enabled():
            for workspace in list(self._workspaces):
                self._clear_recovery(workspace)
            try:
                self.recovery_store.clear()
            except OSError:
                pass
        self._load_recents()
        self.show_toast("Preferences saved.")

    def show_shortcuts(self) -> None:
        ShortcutsDialog(self).exec()

    def show_command_palette(self) -> None:
        CommandPalette(self).exec()

    def show_about(self) -> None:
        AboutDialog(self).exec()

    def show_legal(self) -> None:
        LegalDialog(self).exec()

    # ------------------------------------------------------------------ recents
    def remove_recent(self, path: str) -> None:
        try:
            self.recent_store.remove(path)
        except Exception as exc:  # noqa: BLE001
            self.show_toast(f"Could not update history: {exc}")
            return
        self._load_recents()

    def pin_recent(self, path: str) -> None:
        try:
            pinned = self.recent_store.toggle_pin(path)
        except Exception as exc:  # noqa: BLE001
            self.show_toast(f"Could not update history: {exc}")
            return
        self._load_recents()
        self.show_toast("Pinned to the top." if pinned else "Unpinned.")

    def clear_recents(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear recent documents",
            "Remove recent document history? Pinned documents are kept. "
            "The PDF files themselves are not deleted.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.recent_store.clear()
        except Exception as exc:  # noqa: BLE001
            self.show_toast(f"Could not clear history: {exc}")
            return
        self._load_recents()
        self.show_toast("Recent history cleared.")

    # ------------------------------------------------------------------- menus
    def show_app_menu(self) -> None:
        menu = self.build_app_menu()
        menu.exec(self.header.menu_global_rect())

    def build_app_menu(self) -> QMenu:
        """Build the application menu without opening it.

        Kept separate from :meth:`show_app_menu` so the menu contents can be
        inspected without a blocking popup.
        """
        self._update_action_states()
        menu = QMenu(self)
        file_menu = menu.addMenu("File")
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_import)
        file_menu.addAction(self.act_unlock)
        file_menu.addAction(self.act_recovery)
        recent_menu = file_menu.addMenu("Open recent")
        entries = self._recents()
        if entries:
            for entry in entries:
                action = recent_menu.addAction(entry.name)
                action.setToolTip(entry.path)
                action.triggered.connect(
                    lambda _checked=False, path=entry.path: self.open_path(path)
                )
            recent_menu.addSeparator()
            recent_menu.addAction("Clear history", self.clear_recents)
        else:
            recent_menu.addAction("No recent documents").setEnabled(False)
        file_menu.addSeparator()
        file_menu.addAction(self.act_save)
        file_menu.addAction(self.act_save_as)
        file_menu.addAction(self.act_export)
        file_menu.addAction(self.act_print)
        file_menu.addSeparator()
        file_menu.addAction(self.act_close)
        file_menu.addAction(self.act_quit)

        edit_menu = menu.addMenu("Edit")
        edit_menu.addAction(self.act_undo)
        edit_menu.addAction(self.act_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_copy)
        edit_menu.addAction(self.act_select_all)
        edit_menu.addAction(self.act_find)
        edit_menu.addAction(self.act_find_next)
        edit_menu.addAction(self.act_find_prev)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_replace_text)

        view_menu = menu.addMenu("View")
        view_menu.addAction(self.act_zoom_in)
        view_menu.addAction(self.act_zoom_out)
        view_menu.addAction(self.act_actual)
        view_menu.addAction(self.act_fit_width)
        view_menu.addAction(self.act_fit_page)
        view_menu.addSeparator()
        view_menu.addAction(self.act_left_panel)
        view_menu.addAction(self.act_right_panel)
        view_menu.addSeparator()
        view_menu.addAction(self.act_minimize)
        view_menu.addAction(self.act_fullscreen)
        view_menu.addAction(self.act_theme)

        tools_menu = menu.addMenu("Tools")
        for mode, label in (
            ("read", "Read"),
            ("comment", "Comment"),
            ("edit", "Edit"),
            ("organize", "Organize"),
            ("convert", "Convert"),
            ("fill", "Fill & Sign"),
            ("protect", "Protect"),
        ):
            action = tools_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, m=mode: self._choose_mode(m))
        tools_menu.addSeparator()
        tools_menu.addAction(self.act_compare)
        tools_menu.addAction(self.act_merge)
        tools_menu.addAction(self.act_images)
        tools_menu.addAction(self.act_import)
        tools_menu.addAction(self.act_unlock)
        tools_menu.addAction(self.act_export)
        tools_menu.addAction(self.act_export_images)
        tools_menu.addAction(self.act_export_text)
        tools_menu.addAction(self.act_split)
        tools_menu.addSeparator()
        tools_menu.addAction(self.act_compress)
        tools_menu.addAction(self.act_protect)
        tools_menu.addAction(self.act_ocr_document)
        tools_menu.addAction(self.act_ocr)
        tools_menu.addAction(self.act_office)
        tools_menu.addSeparator()
        tools_menu.addAction(self.act_details)
        tools_menu.addAction(self.act_watermark)
        tools_menu.addAction(self.act_page_numbers)
        tools_menu.addAction(self.act_attach)
        tools_menu.addAction(self.act_flatten)
        tools_menu.addAction(self.act_clean_metadata)
        tools_menu.addAction(self.act_sanitize)

        help_menu = menu.addMenu("Help")
        help_menu.addAction(self.act_shortcuts)
        help_menu.addAction(self.act_preferences)
        help_menu.addAction(self.act_legal)
        help_menu.addAction(self.act_about)
        # Note: the overflow menu never offers "Maximize / restore window".
        # Maximising belongs to the window itself (native title-bar button,
        # the in-app header button and Ctrl+Shift+M), so the Help section
        # stays limited to shortcuts, preferences and the About box.
        menu.addSeparator()
        version = menu.addAction(f"{APP_NAME} {self.VERSION}")
        version.setEnabled(False)

        return menu

    def show_tools_menu(self) -> None:
        self._update_action_states()
        menu = QMenu(self)
        menu.addAction(self.act_compare)
        menu.addAction(self.act_merge)
        menu.addAction(self.act_images)
        menu.addAction(self.act_import)
        menu.addAction(self.act_unlock)
        menu.addSeparator()
        menu.addAction(self.act_export)
        menu.addAction(self.act_export_images)
        menu.addAction(self.act_export_text)
        menu.addAction(self.act_split)
        menu.addAction(self.act_compress)
        menu.addAction(self.act_protect)
        menu.addAction(self.act_ocr_document)
        menu.addAction(self.act_ocr)
        menu.addAction(self.act_office)
        menu.addSeparator()
        menu.addAction(self.act_preferences)
        menu.exec(self.mode_bar.more_global_rect())

    # -------------------------------------------------------------- action state
    def _update_action_states(self) -> None:
        workspace = self._active_workspace()
        has_doc = workspace is not None
        for action in (
            self.act_save,
            self.act_save_as,
            self.act_print,
            self.act_close,
            self.act_copy,
            self.act_select_all,
            self.act_find,
            self.act_find_next,
            self.act_find_prev,
            self.act_replace_text,
            self.act_zoom_in,
            self.act_zoom_out,
            self.act_actual,
            self.act_fit_width,
            self.act_fit_page,
            self.act_export,
            self.act_details,
            self.act_watermark,
            self.act_page_numbers,
            self.act_attach,
            self.act_flatten,
            self.act_clean_metadata,
            self.act_sanitize,
        ):
            action.setEnabled(has_doc)
        self.act_undo.setEnabled(has_doc and workspace.session.can_undo)
        self.act_redo.setEnabled(has_doc and workspace.session.can_redo)
        self.act_next_doc.setEnabled(self.tabs.count() > 2)
        self.act_prev_doc.setEnabled(self.tabs.count() > 2)
        self.act_left_panel.setEnabled(has_doc)
        self.act_right_panel.setEnabled(has_doc)
        self.act_left_panel.blockSignals(True)
        self.act_right_panel.blockSignals(True)
        self.act_left_panel.setChecked(self._left_enabled)
        self.act_right_panel.setChecked(self._right_enabled)
        self.act_left_panel.blockSignals(False)
        self.act_right_panel.blockSignals(False)
        self.act_theme.setText(
            "Use dark appearance" if self.settings.theme == "light" else "Use light appearance"
        )
        self.mode_bar.set_has_document(bool(self._workspaces))

    # ----------------------------------------------------------------- lifecycle
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.isFullScreen() and event.key() == Qt.Key_Escape:
            self.showNormal()
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.toast.isVisible():
            self.toast._place()  # noqa: SLF001 - same package primitive

    def _show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)

    def show_toast(self, message: str) -> None:
        self.toast.show_message(message)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        running = [task for task in self._tasks if task.isRunning()]
        if running:
            QMessageBox.information(
                self,
                "Work is still running",
                "A conversion or comparison is still running. "
                "Wait for it to finish before closing PDF Studio.",
            )
            event.ignore()
            return
        for workspace in list(self._workspaces):
            if not self._confirm_close(workspace):
                event.ignore()
                return
        self.shutdown()
        event.accept()

    def shutdown(self) -> None:
        """Stop every background thread and close every open document.

        Called on close, on application quit, and when the window is garbage
        collected. Background threads must not outlive the documents they read.
        """
        if getattr(self, "_closing", False):
            return
        self._closing = True
        self._external_timer.stop()
        self._cancel_search(clear_ui=False)
        for workspace in list(self._workspaces):
            self._clear_recovery(workspace)
            try:
                workspace.stop()
                workspace.session.close()
            except Exception:
                pass
        self._workspaces.clear()
        self._save_window_state()
        try:
            self.recent_store.close()
        except Exception:
            pass

    def __del__(self) -> None:  # pragma: no cover - interpreter shutdown path
        try:
            self.shutdown()
        except Exception:  # noqa: BLE001
            pass

    def _save_window_state(self) -> None:
        self._capture_panel_widths()
        self.settings.set("window/geometry", self.saveGeometry())
        self.settings.set("window/splitter_state", self.splitter.saveState())
        self.settings.set("window/left_panel", self._left_enabled)
        self.settings.set("window/right_panel", self._right_enabled)
        self.settings.set("window/left_width", self._left_width)
        self.settings.set("window/right_width", self._right_width)
        self.settings.set("files/last_dir", self._last_dir)
        self.settings.sync()

    # ---------------------------------------------------------------- drag/drop
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            # Accept the drag if it contains local files. dropEvent() filters
            # for PDFs and explains when nothing usable was dropped; ignoring
            # the drag completely makes a failed drop look like a frozen app.
            if any(url.isLocalFile() for url in event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        local_paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        pdfs = [path for path in local_paths if path.lower().endswith(".pdf")]
        imports = [path for path in local_paths if can_import(path) and path not in pdfs]
        if pdfs or imports:
            event.acceptProposedAction()
            self.open_paths(pdfs + imports)
            return
        if local_paths:
            event.acceptProposedAction()
            self.show_toast(
                "Drop a PDF, Word, Excel, PowerPoint, text, HTML or image file."
            )
            return
        super().dropEvent(event)

    # ------------------------------------------------------------- home signals
    def _wire_home(self, home: HomeView) -> None:
        home.openRequested.connect(self.open_files)
        home.openPathsRequested.connect(self.open_paths)
        home.importRequested.connect(self.import_files)
        home.quickToolRequested.connect(self.run_quick_tool)
        home.removeRecentRequested.connect(self.remove_recent)
        home.pinRecentRequested.connect(self.pin_recent)
        home.clearRecentRequested.connect(self.clear_recents)

    # -------------------------------------------------------------- annotations
    def _notify_annotation(self, workspace: DocumentWorkspace, info) -> None:
        if workspace is self._active_workspace():
            self._annotation_created(workspace, info)

    def _add_note_at(self, workspace: DocumentWorkspace, page: int, x: float, y: float) -> None:
        dialog = NoteDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            info = workspace.session.add_note(
                page,
                (x, y),
                dialog.text.toPlainText().strip(),
                author=dialog.author.text().strip() or "You",
            )
        except PdfError as exc:
            self._show_error("Could not add note", str(exc))
            return
        self._notify_annotation(workspace, info)
        self.show_toast("Note added.")

    def _add_textbox_at(
        self, workspace: DocumentWorkspace, page: int, x: float, y: float
    ) -> None:
        dialog = TextBoxDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        width, height = workspace.session.page_size(page)
        left = max(12.0, min(float(x), width - 60.0))
        top = max(12.0, min(float(y), height - 50.0))
        right = min(width - 12.0, left + 230.0)
        bottom = min(height - 12.0, top + 86.0)
        try:
            info = workspace.session.add_freetext(
                page,
                (left, top, right, bottom),
                dialog.text.toPlainText().strip(),
                font_size=TEXT_PLACEMENT_SIZE,
            )
        except PdfError as exc:
            self._show_error("Could not add text box", str(exc))
            return
        self._notify_annotation(workspace, info)
        self.show_toast("Text box added.")

    def _insert_text_at(self, workspace: DocumentWorkspace, page: int, x: float, y: float) -> None:
        dialog = TextBoxDialog(self, title="Insert text on page")
        if dialog.exec() != QDialog.Accepted:
            return
        text = dialog.text.toPlainText().strip()
        if not text:
            return
        width, height = workspace.session.page_size(page)
        size = TEXT_PLACEMENT_SIZE
        left = max(8.0, min(float(x), width - 40.0))
        top = max(8.0, min(float(y), height - 30.0))
        right = max(left + 80.0, width - 24.0)
        lines = max(1, len(text.splitlines()))
        bottom = min(height - 12.0, top + 12.0 + lines * size * 1.5)
        try:
            workspace.session.insert_textbox(
                page, (left, top, right, bottom), text, font_size=size
            )
        except PdfError as exc:
            self._show_error("Could not add text", str(exc))
            return
        self.show_toast("Text added to the page.")

    def _edit_text_at(
        self, workspace: DocumentWorkspace, page: int, x: float, y: float
    ) -> None:
        try:
            span = workspace.session.text_span_at(page, x, y)
        except PdfError as exc:
            self._show_error("Could not read text", str(exc))
            return
        if span is None:
            self.show_toast("Click directly on a line of text to edit it.")
            return
        dialog = EditTextDialog(span.text, self)
        if dialog.exec() != QDialog.Accepted:
            return
        replacement = dialog.text()
        if replacement == span.text:
            return
        try:
            changed = workspace.session.replace_span(page, span, replacement)
        except PdfError as exc:
            self._show_error("Could not edit text", str(exc))
            return
        if changed:
            self.show_toast("Text updated in place. Use Ctrl+Z to undo.")

    def _place_image_at(
        self, workspace: DocumentWorkspace, page: int, x: float, y: float
    ) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Place image",
            self._file_dir(),
            "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)",
        )
        if not path:
            return
        self._remember_dir(path)
        image = QImage(path)
        if image.isNull():
            self._show_error("Could not read image", "That file is not a readable image.")
            return
        width, height = workspace.session.page_size(page)
        ratio = image.height() / max(1, image.width())
        target_w = min(240.0, width * 0.5)
        target_h = target_w * ratio
        if target_h > height * 0.55:
            target_h = height * 0.55
            target_w = target_h / max(0.01, ratio)
        left = max(12.0, min(float(x), width - target_w - 12.0))
        top = max(12.0, min(float(y), height - target_h - 12.0))
        try:
            workspace.session.place_image(
                page,
                (left, top, left + target_w, top + target_h),
                path=path,
            )
        except PdfError as exc:
            self._show_error("Could not place image", str(exc))
            return
        self.show_toast("Image placed on the page.")

    def _signature_bytes(self) -> bytes | None:
        if self._signature_png:
            return self._signature_png
        dialog = SignatureDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return None
        png = dialog.png()
        if not png:
            return None
        self._signature_png = png
        return png

    def _start_signature_placement(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            workspace = self._ensure_document("Choose a PDF to sign")
            if workspace is None:
                return
        png = self._signature_bytes()
        if png is None:
            return
        if self._mode != "fill":
            self._set_mode("fill")
            workspace = self._active_workspace() or workspace
        self._ensure_right_panel(True)
        workspace.viewer.set_tool("signature")
        workspace.viewer.setFocus(Qt.OtherFocusReason)
        self.show_toast("Click on the page to place the signature appearance.")

    def _signature_clicked(
        self, workspace: DocumentWorkspace, page: int, x: float, y: float
    ) -> None:
        png = self._signature_bytes()
        if not png:
            return
        image = QImage.fromData(png)
        width, height = workspace.session.page_size(page)
        ratio = image.height() / max(1, image.width()) if not image.isNull() else 60 / 190
        target_w = min(200.0, width * 0.42)
        target_h = max(24.0, target_w * ratio)
        if target_h > height * 0.2:
            target_h = height * 0.2
            target_w = target_h / max(0.01, ratio)
        left = max(10.0, min(float(x), width - target_w - 10.0))
        top = max(10.0, min(float(y) - target_h / 2, height - target_h - 10.0))
        try:
            workspace.session.place_image(
                page,
                (left, top, left + target_w, top + target_h),
                stream=png,
            )
        except PdfError as exc:
            self._show_error("Could not place signature", str(exc))
            return
        self._signature_png = None
        workspace.viewer.set_tool("select")
        self.show_toast("Signature appearance placed. This is not a cryptographic signature.")

    def _place_signature_for_form(self, page: int) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            return
        png = self._signature_bytes()
        if not png:
            return
        try:
            fields = workspace.session.form_fields()
        except PdfError as exc:
            self._show_error("Could not inspect form", str(exc))
            return
        target = next(
            (
                field
                for field in fields
                if field.page == page and field.is_signature and not field.read_only
            ),
            None,
        )
        if target is None:
            self._ensure_right_panel(True)
            workspace.viewer.set_tool("signature")
            self.show_toast("No signature field was found. Click on the page to place an appearance.")
            return
        try:
            workspace.session.place_image(page, target.rect, stream=png)
        except PdfError as exc:
            self._show_error("Could not place signature", str(exc))
            return
        self._signature_png = None
        self._refresh_right_panel()
        self.show_toast("Signature appearance placed in the form field.")

    def _redact_selection(
        self, workspace: DocumentWorkspace, page: int, quads
    ) -> None:
        dialog = RedactDialog(len(quads), self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            workspace.session.redact(page, quads)
        except PdfError as exc:
            self._show_error("Could not redact content", str(exc))
            return
        self.show_toast("Content removed. Save the document to make redaction permanent.")

    # ------------------------------------------------------------------ metadata
    def edit_metadata(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        try:
            metadata = workspace.session.metadata()
        except PdfError as exc:
            self._show_error("Could not read metadata", str(exc))
            return
        dialog = MetadataDialog(metadata, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            workspace.session.set_metadata(dialog.result_metadata())
        except PdfError as exc:
            self._show_error("Could not update metadata", str(exc))
            return
        self._refresh_right_panel()
        self.show_toast("Document details updated.")

    def add_watermark(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        dialog = WatermarkDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            workspace.session.add_watermark(
                dialog.text.text().strip(),
                opacity=dialog.opacity.value() / 100.0,
                diagonal=dialog.diagonal.isChecked(),
            )
        except PdfError as exc:
            self._show_error("Could not add watermark", str(exc))
            return
        self.show_toast("Watermark added to every page.")

    def add_page_numbers(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        dialog = HeaderFooterDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            workspace.session.add_page_numbers(
                position=dialog.position.currentData(),
                start=dialog.start.value(),
            )
        except PdfError as exc:
            self._show_error("Could not add page numbers", str(exc))
            return
        self.show_toast("Page numbers added.")

    def attach_file(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Attach a file", self._file_dir(), "All files (*)"
        )
        if not path:
            return
        self._remember_dir(path)
        try:
            workspace.session.add_attachment(path)
        except PdfError as exc:
            self._show_error("Could not attach file", str(exc))
            return
        self.left_panel.refresh()
        self.left_panel.show_tab(TAB_ATTACHMENTS)
        self._ensure_left_panel(True)
        self.show_toast(f"Attached {Path(path).name}.")

    def flatten_annotations(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        answer = QMessageBox.question(
            self,
            "Flatten annotations",
            "Bake comments, highlights and form appearances into page content? "
            "They can no longer be edited individually afterwards. "
            "Undo remains available until the document is saved.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            workspace.session.flatten_annotations()
        except PdfError as exc:
            self._show_error("Could not flatten annotations", str(exc))
            return
        self.left_panel.refresh()
        self._refresh_right_panel()
        self.show_toast("Annotations flattened into the page content.")

    def clean_metadata(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        answer = QMessageBox.question(
            self,
            "Clean metadata",
            "Remove document metadata, XMP, embedded files and scripts? "
            "This is a content change and is reversible with Undo until the document is saved.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            workspace.session.clean_metadata()
        except PdfError as exc:
            self._show_error("Could not clean metadata", str(exc))
            return
        self.left_panel.refresh()
        self._refresh_right_panel()
        self.show_toast("Document metadata cleaned.")

    def sanitize(self) -> None:
        workspace = self._active_workspace()
        if workspace is None:
            self.show_toast("Open a document first.")
            return
        answer = QMessageBox.question(
            self,
            "Sanitize document",
            "Remove all embedded attachments and hyperlinks? "
            "Comments and page content are kept. Undo remains available until save.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            workspace.session.sanitize(remove_attachments=True, remove_links=True)
        except PdfError as exc:
            self._show_error("Could not sanitize document", str(exc))
            return
        self.left_panel.refresh()
        self.show_toast("Attachments and links removed.")

    # ---------------------------------------------------------------- workflows
    def _ensure_document(self, title: str = "Choose a PDF") -> DocumentWorkspace | None:
        workspace = self._active_workspace()
        if workspace is not None:
            return workspace
        path, _ = QFileDialog.getOpenFileName(
            self, title, self._file_dir(), "PDF documents (*.pdf)"
        )
        if not path:
            return None
        return self.open_path(path)

    def _snapshot(self, workspace: DocumentWorkspace) -> bytes | None:
        try:
            return workspace.session.snapshot_bytes()
        except PdfError as exc:
            self._show_error("Could not read document", str(exc))
            return None

    def _confirm_output_path(self, path: str, *, title: str = "Replace file?") -> bool:
        target = Path(path).expanduser()
        other = self._workspace_for_path(target)
        if other is not None:
            self._show_error(
                "File is open",
                "That file is already open in a tab. Close it before writing a copy there.",
            )
            return False
        if not target.parent.exists():
            self._show_error("Folder not found", f"The folder {target.parent} does not exist.")
            return False
        if target.exists():
            answer = QMessageBox.question(
                self,
                title,
                f"{target.name} already exists. Replace it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return False
        return True

    def _confirm_output_directory(self, path: str) -> bool:
        directory = Path(path).expanduser()
        if directory.exists() and any(directory.iterdir()):
            answer = QMessageBox.question(
                self,
                "Folder is not empty",
                f"{directory.name} already contains files. "
                "Files with the same names may be replaced. Continue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            return answer == QMessageBox.Yes
        return True

    def _document_bytes_from_path(self, path: str) -> bytes | None:
        workspace = self._workspace_for_path(path)
        if workspace is not None:
            return self._snapshot(workspace)
        try:
            source = Path(path).expanduser().resolve()
        except (OSError, RuntimeError):
            return None
        session = self._open_session(source)
        if session is None:
            return None
        try:
            return session.snapshot_bytes()
        except PdfError as exc:
            self._show_error("Could not read PDF", str(exc))
            return None
        finally:
            session.close()
            session.deleteLater()

    def _offer_open_output(self, path: str, title: str, message: str) -> None:
        answer = QMessageBox.question(
            self,
            title,
            f"{message}\n\nOpen the new copy now?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            self.open_path(path)
        else:
            self.show_toast(f"{message} Saved as {Path(path).name}.")

    def _offer_open_exported(self, path: str, title: str, message: str) -> None:
        answer = QMessageBox.question(
            self,
            title,
            f"{message}\n\nOpen it with the system application now?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                self._show_error(
                    "Could not open the exported file",
                    f"The file was saved as {path}, but no application accepted it.",
                )
        else:
            self.show_toast(f"{message} Saved as {Path(path).name}.")

    # ------------------------------------------------------------------ import
    def import_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import files to PDF",
            self._file_dir(),
            IMPORT_FILTER,
        )
        if paths:
            self.import_to_pdf_workflow(paths)

    def import_to_pdf_workflow(self, paths: list[str]) -> None:
        sources: list[str] = []
        seen: set[str] = set()
        for value in paths:
            path = str(value or "").strip()
            if not path or path in seen:
                continue
            seen.add(path)
            if can_import(path):
                sources.append(path)
        if not sources:
            self._show_error(
                "Nothing to import",
                "Choose a Word, Excel, PowerPoint, text, HTML or image file.",
            )
            return
        self._remember_dir(sources[0])
        dialog = ImportPdfDialog(self, initial=sources)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        chosen = list(values["paths"])
        combine = bool(values["combine"])
        page_size = str(values["page_size"])
        orientation = str(values["orientation"])
        engine = str(values["engine"])
        output = str(values["output"])
        file_mode = bool(values["file_mode"])
        output_path: str | None = None
        output_dir: str | None = None
        if file_mode:
            output = self._ensure_pdf_suffix(output)
            try:
                output_path = str(Path(output).expanduser().resolve())
            except (OSError, RuntimeError):
                output_path = output
            if not self._confirm_output_path(
                output_path, title="Replace imported PDF?"
            ):
                return
            self._remember_dir(output_path)
        else:
            folder = Path(output).expanduser()
            if folder.exists() and not folder.is_dir():
                self._show_error(
                    "Choose a folder",
                    f"{folder} is a file. Choose an output folder for the batch import.",
                )
                return
            output_dir = str(folder)
            self._remember_dir(output_dir)

        def job(progress):
            return import_to_pdf(
                chosen,
                output_path=output_path,
                output_dir=output_dir,
                combine=combine,
                page_size=page_size,
                orientation=orientation,
                engine=engine,
                progress=progress,
            )

        def done(created):
            created = [str(path) for path in created]
            if not created:
                self.show_toast("No PDFs were created.")
                return
            if len(created) == 1:
                source_label = (
                    "the combined import"
                    if combine and len(chosen) > 1
                    else Path(chosen[0]).name
                )
                self._offer_open_output(
                    created[0],
                    "Import complete",
                    f"Created {Path(created[0]).name} from {source_label}.",
                )
            else:
                folder_name = Path(created[0]).parent.name
                self.show_toast(
                    f"Imported {len(created)} files to {folder_name}."
                )

        self._run_task(job, done)

    # ------------------------------------------------------------------ unlock
    def unlock_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose a protected PDF",
            self._file_dir(),
            "PDF documents (*.pdf *.PDF)",
        )
        if path:
            self._unlock_pdf_path(path)

    def _unlock_pdf_path(self, path: str) -> None:
        try:
            source = Path(path).expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            self._show_error("Could not open file", str(exc))
            return
        if not source.exists():
            self._show_error("File not found", f"{source} no longer exists.")
            return
        self._remember_dir(str(source))

        needs_password = False
        security: PdfSecurityInfo | None = None
        try:
            security, _pages = inspect_pdf_security(str(source))
        except PdfPasswordRequired:
            needs_password = True
            security = PdfSecurityInfo(encrypted=True, password_required=True)
        except PdfError as exc:
            self._show_error("Could not inspect PDF", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._show_error("Could not inspect PDF", f"The PDF could not be read.\n\n{exc}")
            return
        if security is not None and not security.encrypted:
            QMessageBox.information(
                self,
                "PDF is not protected",
                f"{source.name} has no password or permission restrictions. "
                "Nothing needs to be unlocked.",
            )
            return

        password: str | None = None
        while True:
            dialog = UnlockDialog(str(source), security, self)
            if dialog.exec() != QDialog.Accepted:
                return
            password = dialog.password_value() if needs_password else None
            if not needs_password:
                break
            try:
                verified, _pages = inspect_pdf_security(str(source), password)
            except PdfPasswordRequired:
                QMessageBox.warning(
                    self,
                    "Password did not match",
                    "That password does not open this PDF. Try again.",
                )
                security = PdfSecurityInfo(encrypted=True, password_required=True)
                continue
            except PdfError as exc:
                self._show_error("Could not unlock PDF", str(exc))
                return
            except Exception as exc:  # noqa: BLE001
                self._show_error(
                    "Could not unlock PDF",
                    f"The PDF could not be read with that password.\n\n{exc}",
                )
                return
            if not verified.encrypted:
                QMessageBox.information(
                    self,
                    "PDF is not protected",
                    "The PDF opened without restrictions. Nothing needs to be unlocked.",
                )
                return
            break

        values = dialog.values()
        output = str(values["output"]).strip()
        output = self._ensure_pdf_suffix(output)
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if Path(output_path) == source:
            self._show_error(
                "Choose another file",
                "The unlocked copy cannot overwrite the protected original.",
            )
            return
        if not self._confirm_output_path(
            output_path, title="Replace unlocked copy?"
        ):
            return
        self._remember_dir(output_path)
        clean_metadata = bool(values["clean_metadata"])

        def job(progress):
            return decrypt_copy(
                str(source),
                output_path,
                password=password,
                clean_metadata=clean_metadata,
                progress=progress,
            )

        def done(_result):
            self._offer_open_output(
                output_path,
                "Unlock complete",
                "The unprotected copy is ready.",
            )

        self._run_task(job, done)

    def merge_dialog(self) -> None:
        workspace = self._active_workspace()
        initial = []
        if workspace is not None and not workspace.session.is_untitled:
            initial = [workspace.session.display_path]
        dialog = MergeDialog(self, initial=initial)
        if dialog.exec() != QDialog.Accepted:
            return
        paths = [dialog.list.item(i).text() for i in range(dialog.list.count())]
        output = self._ensure_pdf_suffix(dialog.output.text().strip())
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if any(Path(item).expanduser().resolve() == Path(output_path) for item in paths):
            self._show_error(
                "Choose another output",
                "The merged file cannot overwrite one of its source PDFs.",
            )
            return
        if not self._confirm_output_path(output_path, title="Replace merged PDF?"):
            return
        self._remember_dir(output_path)

        def job(progress):
            progress("Merging PDFs", 0, max(1, len(paths)))
            count = merge_pdfs(paths, output_path)
            progress("Merge complete", 1, 1)
            return count

        def done(count):
            self.show_toast(f"Merged {count} pages into {Path(output_path).name}.")
            self.open_path(output_path)

        self._run_task(job, done)

    def images_to_pdf(self) -> None:
        dialog = ImagesToPdfDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        images = [dialog.list.item(i).text() for i in range(dialog.list.count())]
        output = self._ensure_pdf_suffix(dialog.output.text().strip())
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if not self._confirm_output_path(output_path, title="Replace PDF?"):
            return
        page_size = dialog.page_size.currentData() or "fit"
        self._remember_dir(output_path)

        def job(progress):
            progress("Building PDF from images", 0, len(images))
            count = create_pdf_from_images(images, output_path, page_size)
            progress("PDF created", 1, 1)
            return count

        def done(count):
            self.show_toast(f"Created {count}-page PDF: {Path(output_path).name}.")
            self.open_path(output_path)

        self._run_task(job, done)

    def export_images(self) -> None:
        workspace = self._ensure_document("Choose a PDF to export as images")
        if workspace is None:
            return
        stem = Path(workspace.session.display_name).stem or "document"
        dialog = PdfToImagesDialog(workspace.session.display_name, stem, self)
        if dialog.exec() != QDialog.Accepted:
            return
        folder = dialog.output_dir.text().strip()
        if not self._confirm_output_directory(folder):
            return
        data = self._snapshot(workspace)
        if data is None:
            return
        fmt = dialog.format.currentData() or "png"
        dpi = int(dialog.dpi.currentData() or 150)

        def job(progress):
            return export_page_images(
                data, stem, folder, fmt=fmt, dpi=dpi, progress=progress
            )

        def done(paths):
            folder_name = Path(folder).name
            self.show_toast(
                f"Exported {len(paths)} page{'s' if len(paths) != 1 else ''} to {folder_name}."
            )

        self._run_task(job, done)

    def export_text(self) -> None:
        workspace = self._ensure_document("Choose a PDF to extract text from")
        if workspace is None:
            return
        stem = Path(workspace.session.display_name).stem or "document"
        default = str(Path(self._file_dir()) / f"{stem}_text.txt")
        path, _ = QFileDialog.getSaveFileName(
            self, "Extract text", default, "Text files (*.txt);;All files (*)"
        )
        if not path:
            return
        if not path.lower().endswith(".txt"):
            path += ".txt"
        if not self._confirm_output_path(path, title="Replace text file?"):
            return
        data = self._snapshot(workspace)
        if data is None:
            return

        def job(progress):
            return export_text(data, stem, path, progress=progress)

        def done(_result):
            self.show_toast(f"Text extracted to {Path(path).name}.")

        self._run_task(job, done)

    def replace_text(self) -> None:
        workspace = self._ensure_document("Choose a PDF to edit")
        if workspace is None:
            return
        dialog = FindReplaceTextDialog(
            workspace.session.page_count, workspace.viewer.current_page, self
        )
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        search = str(values["search"])
        replacement = str(values["replacement"])
        if not search.strip():
            return
        if search == replacement:
            self.show_toast("The search and replacement text are identical.")
            return
        scope = str(values["scope"])
        pages = None if scope == "all" else [workspace.viewer.current_page]
        answer = QMessageBox.question(
            self,
            "Replace text in place?",
            "PDF text will be replaced without reflowing the page. Long "
            "replacements may overlap nearby content. You can undo this with "
            "Ctrl+Z before saving.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            count = workspace.session.replace_text(
                search,
                replacement,
                case_sensitive=bool(values["case_sensitive"]),
                pages=pages,
            )
        except PdfError as exc:
            self._show_error("Could not replace text", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._show_error("Could not replace text", f"The edit failed.\n\n{exc}")
            return
        if count == 0:
            self.show_toast("No matching text was found.")
            return
        self.show_toast(
            f"Replaced {count} text occurrence{'s' if count != 1 else ''}. "
            "Use Ctrl+Z to undo."
        )

    def export_document(self) -> None:
        workspace = self._ensure_document("Choose a PDF to export")
        if workspace is None:
            return
        stem = Path(workspace.session.display_name).stem or "document"
        dialog = ExportDialog(
            stem, self._file_dir(), workspace.session.page_count, self
        )
        if dialog.exec() != QDialog.Accepted:
            return
        fmt = dialog.selected_format()
        output = dialog.output_path()
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        labels = {
            "docx": ("Word document", "Replace Word file?"),
            "xlsx": ("Excel workbook", "Replace Excel file?"),
            "pptx": ("PowerPoint presentation", "Replace PowerPoint file?"),
            "html": ("HTML web page", "Replace HTML file?"),
        }
        label, replace_title = labels.get(fmt, ("Office file", "Replace file?"))
        if not self._confirm_output_path(output_path, title=replace_title):
            return
        self._remember_dir(output_path)
        data = self._snapshot(workspace)
        if data is None:
            return

        def job(progress):
            if fmt == "xlsx":
                return pdf_to_xlsx(data, output_path, progress=progress)
            if fmt == "pptx":
                return pdf_to_pptx(data, output_path, progress=progress)
            if fmt == "html":
                return pdf_to_html(
                    data,
                    output_path,
                    title=stem,
                    progress=progress,
                )
            return pdf_to_docx(data, output_path, progress=progress)

        def done(path):
            self._offer_open_exported(
                path,
                "Export complete",
                f"{label} created from {workspace.session.display_name}.",
            )

        self._run_task(job, done)

    def split_document(self) -> None:
        workspace = self._ensure_document("Choose a PDF to split")
        if workspace is None:
            return
        stem = Path(workspace.session.display_name).stem or "document"
        dialog = SplitDialog(workspace.session.page_count, stem, self)
        if dialog.exec() != QDialog.Accepted:
            return
        ranges = dialog.result_ranges()
        if not ranges:
            return
        folder = dialog.output_dir.text().strip()
        if not self._confirm_output_directory(folder):
            return
        data = self._snapshot(workspace)
        if data is None:
            return

        def job(progress):
            progress("Splitting PDF", 0, len(ranges))
            result = split_copy(data, ranges, folder, stem, progress=progress)
            return result

        def done(paths):
            self.show_toast(
                f"Created {len(paths)} PDF{'s' if len(paths) != 1 else ''} in {Path(folder).name}."
            )

        self._run_task(job, done)

    def compress_copy(self) -> None:
        workspace = self._ensure_document("Choose a PDF to compress")
        if workspace is None:
            return
        dialog = CompressDialog(workspace.session.display_name, self)
        if dialog.exec() != QDialog.Accepted:
            return
        output = self._ensure_pdf_suffix(dialog.output.text().strip())
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if not self._confirm_output_path(output_path, title="Replace compressed copy?"):
            return
        self._remember_dir(output_path)
        data = self._snapshot(workspace)
        if data is None:
            return
        preset = dialog.preset.currentData() or "balanced"

        def job(progress):
            return compress_copy(data, output_path, preset=preset, progress=progress)

        def done(sizes):
            before, after = sizes
            percent = round(100 * (1 - after / before)) if before else 0
            message = (
                f"Compressed {human_size(before)} to {human_size(after)}"
                + (f" ({percent}% smaller)" if percent > 0 else "")
                + "."
            )
            self._offer_open_output(output_path, "Compression complete", message)

        self._run_task(job, done)

    def protect_copy(self) -> None:
        workspace = self._ensure_document("Choose a PDF to protect")
        if workspace is None:
            return
        dialog = ProtectDialog(workspace.session.is_encrypted, self)
        if dialog.exec() != QDialog.Accepted:
            return
        default = str(Path(self._file_dir()) / f"{Path(workspace.session.display_name).stem}_protected.pdf")
        output, _ = QFileDialog.getSaveFileName(
            self, "Save protected copy", default, "PDF documents (*.pdf)"
        )
        if not output:
            return
        output = self._ensure_pdf_suffix(output)
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if not self._confirm_output_path(output_path, title="Replace protected copy?"):
            return
        self._remember_dir(output_path)
        data = self._snapshot(workspace)
        if data is None:
            return
        removing = dialog.remove_encryption.isChecked()
        password = None if removing else dialog.user_password()
        owner = None if removing else dialog.owner_password()
        permissions = dialog.permissions()
        encryption = dialog.encryption_method()

        def job(progress):
            return protect_copy(
                data,
                output_path,
                user_password=password,
                owner_password=owner,
                permissions=permissions,
                encryption=encryption,
                progress=progress,
            )

        def done(_result):
            message = (
                "Password protection removed in the copy."
                if removing
                else "The copy is encrypted with your password."
            )
            self._offer_open_output(output_path, "Protection complete", message)

        self._run_task(job, done)

    def _current_page_index(self, workspace) -> int:
        """Return the page the user is looking at, as a zero-based index."""
        try:
            return max(0, int(workspace.viewer.current_page))
        except Exception:
            return 0

    def ocr_document_in_session(self) -> None:
        """Recognise text in the open document and make it editable.

        This is the in-place OCR workflow: the recognised text becomes part of
        the document being edited, so a mis-read word can be corrected with
        click-to-edit and the visible scan is corrected as well.
        """
        self._run_ocr_workflow(target=OcrDialog.TARGET_DOCUMENT)

    def ocr_document(self) -> None:
        self._run_ocr_workflow(target=OcrDialog.TARGET_COPY)

    def _run_ocr_workflow(self, *, target: str = OcrDialog.TARGET_DOCUMENT) -> None:
        workspace = self._ensure_document("Choose a scanned PDF for OCR")
        if workspace is None:
            return
        current_page = self._current_page_index(workspace)
        dialog = OcrDialog(
            self.settings,
            self,
            session=workspace.session,
            current_page=current_page,
            target=target,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        options = dialog.values()
        preference = str(options["engine"])
        language = str(options["language"])
        dpi = int(options["dpi"])
        force = bool(options["force"])
        target = str(options.get("target", target))
        scope = str(options.get("scope", OcrDialog.SCOPE_DETECTED))
        pages = options.get("pages") or []
        engine_label = ocr_engine_label(preference)
        if not ocr_available(preference) or not engine_label:
            if preference == "tesseract" and ocr_available("rapidocr"):
                answer = QMessageBox.question(
                    self,
                    "Tesseract is not installed",
                    "Tesseract is not available on this system. Use the bundled "
                    "RapidOCR engine for this document instead?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if answer == QMessageBox.Yes:
                    preference = "rapidocr"
                    engine_label = ocr_engine_label(preference)
            if not ocr_available(preference) or not engine_label:
                if preference == "tesseract":
                    detail = (
                        "Tesseract was selected, but its command-line executable, "
                        "English language data, or pytesseract support is missing. "
                        "Choose RapidOCR, or install Tesseract and try again."
                    )
                elif preference == "rapidocr":
                    detail = (
                        "The bundled RapidOCR engine could not be found in this "
                        "installation. Reinstall the application's OCR dependencies, "
                        "or install Tesseract and select it."
                    )
                else:
                    detail = (
                        "No local OCR engine is available. Reinstall the application's "
                        "RapidOCR dependencies, or install Tesseract with English "
                        "language data and reopen this workflow."
                    )
                self._show_error(
                    "OCR engine not available",
                    f"{detail}\n\nNo OCR was run.",
                )
                return
        self.settings.set("ocr/engine", preference)
        self.settings.set("ocr/dpi", dpi)
        self.settings.sync()
        if target == OcrDialog.TARGET_DOCUMENT:
            self._ocr_in_session(
                workspace, preference, language, dpi, force, scope, pages
            )
            return
        stem = Path(workspace.session.display_name).stem or "document"
        default = str(Path(self._file_dir()) / f"{stem}_ocr.pdf")
        output, _ = QFileDialog.getSaveFileName(
            self, "Save searchable copy", default, "PDF documents (*.pdf)"
        )
        if not output:
            return
        output = self._ensure_pdf_suffix(output)
        try:
            output_path = str(Path(output).expanduser().resolve())
        except (OSError, RuntimeError):
            output_path = output
        if not self._confirm_output_path(output_path, title="Replace OCR copy?"):
            return
        self._remember_dir(output_path)
        data = self._snapshot(workspace)
        if data is None:
            return

        def job(progress):
            return ocr_pdf_copy(
                data,
                output_path,
                language=language,
                dpi=dpi,
                preference=preference,
                skip_existing=not force,
                progress=progress,
            )

        def done(result):
            _path, updated = result
            message = (
                f"Added a searchable text layer to {updated} page"
                f"{'s' if updated != 1 else ''} with {engine_label}."
            )
            # Open the searchable copy and land directly in Edit mode. On a
            # scanned page the OCR layer is invisible, so leaving the original
            # tab active made the successful OCR look like a no-op and hid the
            # click-to-edit workflow behind an extra mode/tool selection.
            if self.open_path(output_path) is not None:
                self._set_mode("edit")
                message += " Click any line of text to edit it."
            self.show_toast(message)

        self._run_task(job, done)

    def _ocr_in_session(
        self,
        workspace,
        preference: str,
        language: str,
        dpi: int,
        force: bool,
        scope: str,
        pages: list[int],
    ) -> None:
        """Run OCR on the open document so the text can be edited immediately.

        Recognition runs against an immutable snapshot on a background thread,
        exactly like every other long workflow. The result is then written into
        the open document on the UI thread, through the document session, so it
        can be undone and the page is searchable at once.
        """
        session = workspace.session
        if scope == OcrDialog.SCOPE_DETECTED:
            targets = None
        elif scope == OcrDialog.SCOPE_ALL:
            targets = list(range(session.page_count))
        else:
            targets = list(pages)
        if targets is not None and not targets:
            self._show_error(
                "No pages selected",
                "No pages matched the selection. Nothing was recognised.",
            )
            return
        data = self._snapshot(workspace)
        if data is None:
            return

        def job(progress):
            return recognise_pages(
                data,
                targets,
                language=language,
                dpi=dpi,
                preference=preference,
                force=force,
                progress=progress,
            )

        def done(recognition):
            inserted = session.apply_ocr_recognition(recognition)
            pages_done = len(recognition.pages)
            message = (
                f"Recognised {inserted} line{'s' if inserted != 1 else ''} on "
                f"{pages_done} page{'s' if pages_done != 1 else ''}. "
                "Click any line in Edit mode to correct it."
            )
            self._set_mode("edit")
            self.show_toast(message)

        self._run_task(job, done)

    def convert_office(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose an Office document",
            self._file_dir(),
            "Office documents (*.docx *.doc *.odt *.rtf *.pptx *.ppt *.odp *.xlsx *.xls *.ods)",
        )
        if not path:
            return
        self._remember_dir(path)
        if not libreoffice_available():
            self._show_error(
                "LibreOffice not found",
                "Office conversion needs a local LibreOffice installation. "
                "PDF Studio does not bundle it, and no conversion was attempted.",
            )
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Choose output folder", str(Path(path).parent)
        )
        if not folder:
            return
        expected = Path(folder) / f"{Path(path).stem}.pdf"
        if expected.exists():
            answer = QMessageBox.question(
                self,
                "PDF already exists",
                f"{expected.name} already exists in that folder. "
                "LibreOffice may replace it. Continue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        def job(progress):
            return convert_office_document(path, folder, progress=progress)

        def done(output):
            self.show_toast(f"Converted {Path(path).name} to {Path(output).name}.")
            self.open_path(output)

        self._run_task(job, done)

    def compare_documents(self) -> None:
        workspace = self._active_workspace()
        left_name = ""
        left_data: bytes | None = None
        right_name = ""
        right_data: bytes | None = None
        if workspace is not None:
            left_data = self._snapshot(workspace)
            if left_data is None:
                return
            left_name = workspace.session.display_name
            if workspace.session.is_modified:
                left_name += "  (current, unsaved)"
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Choose the PDF to compare against",
                self._file_dir(),
                "PDF documents (*.pdf)",
            )
            if not path:
                return
            self._remember_dir(path)
            other = self._workspace_for_path(path)
            if other is not None:
                right_data = self._snapshot(other)
                right_name = other.session.display_name
            else:
                right_data = self._document_bytes_from_path(path)
                right_name = Path(path).name
            if right_data is None:
                return
        else:
            first, _ = QFileDialog.getOpenFileName(
                self, "Choose the first PDF", self._file_dir(), "PDF documents (*.pdf)"
            )
            if not first:
                return
            second, _ = QFileDialog.getOpenFileName(
                self,
                "Choose the second PDF",
                str(Path(first).parent),
                "PDF documents (*.pdf)",
            )
            if not second:
                return
            left_data = self._document_bytes_from_path(first)
            right_data = self._document_bytes_from_path(second)
            left_name = Path(first).name
            right_name = Path(second).name
            if left_data is None or right_data is None:
                return

        def job(progress):
            return compare_documents(
                left_data, right_data, progress=progress, max_pages=250
            )

        def done(result):
            if result.left_pages == 0 and result.right_pages == 0:
                self._show_error("Nothing to compare", "Both documents are empty.")
                return
            CompareDialog(left_name, right_name, result, self).exec()

        self._run_task(job, done)

    def run_quick_tool(self, key: str) -> None:
        if key == "merge":
            self.merge_dialog()
        elif key == "compress":
            self.compress_copy()
        elif key == "export":
            self.export_document()
        elif key == "to_images":
            self.export_images()
        elif key == "images_to_pdf":
            self.images_to_pdf()
        elif key == "ocr":
            self.ocr_document()
        elif key == "redact":
            workspace = self._ensure_document("Choose a PDF to redact")
            if workspace is None:
                return
            self._set_mode("protect")
            workspace = self._active_workspace() or workspace
            workspace.viewer.set_tool("redact")
            workspace.viewer.setFocus(Qt.OtherFocusReason)
            self.show_toast("Drag across text to remove it permanently.")
        elif key == "split":
            self.split_document()
        elif key == "fill":
            workspace = self._ensure_document("Choose a PDF to fill and sign")
            if workspace is not None:
                self._set_mode("fill")
        elif key == "organize":
            workspace = self._ensure_document("Choose a PDF to organize")
            if workspace is not None:
                self._set_mode("organize")
        elif key == "compare":
            self.compare_documents()
        elif key == "protect":
            self.protect_copy()
        elif key == "unlock":
            self.unlock_pdf()
        elif key == "import":
            self.import_files()
        elif key == "watermark":
            self.add_watermark()
        elif key == "page_numbers":
            self.add_page_numbers()
        else:
            self.show_toast(f"“{key}” is not available in this version.")

    # -------------------------------------------------------------------- tasks
    def _run_task(self, fn, on_done, *, on_error=None) -> bool:
        if self._tasks:
            self.show_toast("A background task is already running. Wait for it to finish.")
            return False
        task = BackgroundTask(fn, self)
        self._tasks.add(task)
        task.progress.connect(self._task_progress)
        task.done.connect(
            lambda result, t=task, callback=on_done: self._task_done(t, callback, result)
        )
        task.failed.connect(
            lambda message, t=task, callback=on_error: self._task_failed(t, message, callback)
        )
        task.finished.connect(lambda t=task: self._task_finished(t))
        self.status.set_status("Working…", busy=True)
        task.start()
        self._update_action_states()
        return True

    def _task_progress(self, message: str, done: int, total: int) -> None:
        if total > 0:
            self.status.set_status(f"{message} · {done} of {total}", busy=True)
        else:
            self.status.set_status(message, busy=True)

    def _task_done(self, task: BackgroundTask, callback, result) -> None:
        try:
            callback(result)
        except Exception as exc:  # noqa: BLE001
            self._show_error("Operation failed", f"The task finished but could not be presented.\n\n{exc}")
        if task in self._tasks:
            self._update_status_text()

    def _task_failed(self, task: BackgroundTask, message: str, callback=None) -> None:
        if callback is not None:
            try:
                callback(message)
                return
            except Exception:
                pass
        self._show_error("Operation failed", message)
        if task in self._tasks:
            self._update_status_text()

    def _task_finished(self, task: BackgroundTask) -> None:
        self._tasks.discard(task)
        task.deleteLater()
        self._update_status_text()
        self._update_action_states()
