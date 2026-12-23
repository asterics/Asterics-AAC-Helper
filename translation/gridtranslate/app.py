"""Main window."""
import sys
import time
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSplitter,
    QStackedWidget, QTableView, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import models, nllb, style
from .checks import find_suspicious
from .gridfile import GridFile, choose_source
from .languages import canonical, language_label, language_name
from .providers import PROVIDERS, create_provider
from .settings import Settings
from .settings_page import SettingsPage
from .widgets import SearchCombo, button, card, label, select_row, set_state
from .workers import TranslateWorker

FILE_FILTER = "AsTeRICS Grid backup (*.grd);;All files (*)"
COLUMNS = ["Grid", "Type", "Source text", "Translation", "Status"]
FILTERS = ["All texts", "Missing", "New or changed", "Failed", "Please check"]


class TextModel(QAbstractTableModel):
    """The texts of the file with their translation into one language."""

    edited = Signal()

    def __init__(self):
        super().__init__()
        self.file = None
        self.source = self.target = ""
        self.new = {}  # (entry index, language) -> "Translated" | "Edited"
        self.errors = {}  # (entry index, language) -> message
        self.checks = {}
        self.read_only = False

    def load(self, file):
        self.beginResetModel()
        self.file, self.new, self.errors, self.checks = file, {}, {}, {}
        self.endResetModel()

    def show(self, source, target):
        self.beginResetModel()
        self.source, self.target = source, target
        self.endResetModel()
        self.update_checks()

    def update_checks(self):
        self.checks = find_suspicious(self.file.entries, self.source, self.target) if self.file else {}
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, len(COLUMNS) - 1))

    def status(self, row):
        """(filter name, short text, colour, explanation)"""
        key = (row, self.target)
        text = self.file.entries[row].get(self.target)
        if key in self.errors:
            return "Failed", "Failed", style.RED, self.errors[key]
        if not text:
            return "Missing", "Missing", style.MUTED, ""
        if row in self.checks:
            return "Please check", "Please check", style.AMBER, self.checks[row]
        if key in self.new:
            return "New or changed", self.new[key], style.GREEN, "Not saved yet or changed since opening the file"
        return "", "Available", style.MUTED, ""

    def matches(self, row, name):
        if name == "New or changed":
            return (row, self.target) in self.new
        return name == FILTERS[0] or self.status(row)[0] == name

    def set_text(self, row, lang, text, how):
        self.file.entries[row].set(lang, text)
        self.new[(row, lang)] = how
        self.errors.pop((row, lang), None)
        self.row_changed(row, lang)

    def set_error(self, row, lang, message):
        self.errors[(row, lang)] = message
        self.row_changed(row, lang)

    def row_changed(self, row, lang):
        if lang == self.target:
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or not self.file else len(self.file.entries)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if section == 2 and self.source:
                return f"{language_name(self.source)} (source)"
            if section == 3 and self.target:
                return f"{language_name(self.target)} (double-click to edit)"
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        entry, column = self.file.entries[index.row()], index.column()
        if role in (Qt.DisplayRole, Qt.EditRole):
            if column == 0:
                return entry.grid
            if column == 1:
                return entry.kind
            if column == 2:
                lang, text = choose_source(entry, self.source)
                return text if lang == self.source else f"[{lang}] {text}"
            if column == 3:
                return entry.get(self.target)
            return self.status(index.row())[1]
        if role == Qt.ForegroundRole:
            if column == 4:
                return QColor(self.status(index.row())[2])
            if column < 2:
                return QColor(style.MUTED)
        if role == Qt.ToolTipRole:
            if column == 4:
                return self.status(index.row())[3] or None
            return str(self.data(index) or "") or None
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.column() == 3 and self.target and self.target != self.source and not self.read_only:
            flags |= Qt.ItemIsEditable
        return flags

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or value == self.file.entries[index.row()].get(self.target):
            return False
        self.set_text(index.row(), self.target, value, "Edited")
        self.edited.emit()
        return True


class TextFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.name, self.text = FILTERS[0], ""
        self.setSortCaseSensitivity(Qt.CaseInsensitive)
        # Rows must not disappear under the user's hands while editing or translating
        self.setDynamicSortFilter(False)

    def apply(self, name, text):
        self.name, self.text = name, text.strip().casefold()
        self.invalidate()

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        if not model.matches(row, self.name):
            return False
        return not self.text or any(
            self.text in str(model.data(model.index(row, c)) or "").casefold() for c in (0, 2, 3))


class RemoveLanguagesDialog(QDialog):
    def __init__(self, file, parent):
        super().__init__(parent)
        self.file = file
        self.setWindowTitle("Remove languages")
        layout = QVBoxLayout(self)
        layout.addWidget(label("Which languages should be removed from the file?", "heading"))
        layout.addWidget(label("All texts in the ticked languages are removed, the other languages stay. Your "
                               "original file is not changed until you save over it.", "muted", wrap=True))
        layout.addWidget(select_row("Languages in the file", lambda: self._set_all(True), lambda: self._set_all(False)))
        self.boxes = {}
        area = QWidget()
        inner = QVBoxLayout(area)
        for lang, count in file.coverage().items():
            box = QCheckBox(f"{language_label(lang)} – {count} texts")
            box.toggled.connect(self._update)
            self.boxes[lang] = box
            inner.addWidget(box)
        inner.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(area)
        layout.addWidget(scroll, 1)
        self.info = label("", "muted", wrap=True)
        layout.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = buttons.addButton("Remove languages", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(460, 420)
        self._update()

    def _set_all(self, on):
        for box in self.boxes.values():
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self._update()

    def removed(self):
        return [lang for lang, box in self.boxes.items() if box.isChecked()]

    def _update(self):
        removed = self.removed()
        lost = self.file.entries_lost_by_removing(removed) if removed else 0
        self.ok.setEnabled(bool(removed) and len(removed) < len(self.boxes))
        count = len(removed)
        self.ok.setText(f"Remove {count} language{'s' if count != 1 else ''}" if removed else "Remove languages")
        if not removed:
            set_state(self.info, "muted", "Tick the languages you want to remove.")
        elif len(removed) == len(self.boxes):
            set_state(self.info, "bad", "At least one language must stay. Untick a language to keep it.")
        elif lost:
            set_state(self.info, "bad", f"Warning: {lost} texts exist only in the languages you are removing and would "
                                        "be lost completely. Translate them first to keep them.")
        else:
            set_state(self.info, "good", "No text is lost: every text also exists in a language that stays.")


class StartPage(QWidget):
    open_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground)
        area = QFrame()
        area.setObjectName("dropArea")
        area.setMaximumSize(680, 400)
        box = QVBoxLayout(area)
        box.setContentsMargins(40, 36, 40, 36)
        box.setSpacing(14)
        title = label("Translate a communication grid", "bigHeading")
        text = label(
            "1.  In AsTeRICS Grid, save a backup of your grids to a .grd file.\n"
            "2.  Open this file here, choose the languages and translate.\n"
            "3.  Check the translations, save the new file and restore it in AsTeRICS Grid.", wrap=True)
        hint = label("or drop the file into this window", "muted")
        hint.setAlignment(Qt.AlignCenter)
        box.addStretch()
        box.addWidget(title)
        box.addWidget(text)
        box.addSpacing(8)
        box.addWidget(button("Open grid file…", self.open_clicked.emit, primary=True))
        box.addWidget(hint)
        box.addStretch()
        row = QHBoxLayout(self)
        row.addStretch(1)
        row.addWidget(area, 6)
        row.addStretch(1)


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or Settings()
        if self.settings.provider not in PROVIDERS or not PROVIDERS[self.settings.provider].ready:
            self.settings.provider = "libretranslate"
        self.file = None
        self.original_path = None
        self.unsaved = False
        self.worker = None
        self.targets = {}  # language -> selected
        self.setAcceptDrops(True)
        self.resize(1280, 820)
        self.setMinimumSize(960, 620)

        self.settings_page = SettingsPage(self.settings)
        self.settings_page.services.changed.connect(self.refresh)
        self.settings_page.models.changed.connect(self.refresh)
        self.settings_page.models.progressed.connect(self._model_progress)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)

        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        self.pages = QStackedWidget()
        self.start_page = StartPage()
        self.start_page.open_clicked.connect(self.open_dialog)
        self.work_page = self._build_work_page()
        log_page = QWidget()
        log_page.setObjectName("page")
        log_page.setAttribute(Qt.WA_StyledBackground)
        log_layout = QVBoxLayout(log_page)
        log_layout.setContentsMargins(16, 16, 16, 16)
        frame, box = card("Activity log")
        box.addWidget(self.log_view)
        log_layout.addWidget(frame)
        self.log_page = log_page
        for page in (self.start_page, self.work_page, self.settings_page, self.log_page):
            self.pages.addWidget(page)
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        for keys, slot in ((QKeySequence.Open, self.open_dialog), (QKeySequence.Save, self.save_dialog)):
            QShortcut(keys, self, slot)
        self.show_page("translate")
        self.refresh()
        if not models.has_index():
            QTimer.singleShot(200, lambda: self.settings_page.models.start("update"))

    # ---------- layout ----------

    def _build_header(self):
        header = QFrame()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 8, 16, 8)
        row.addWidget(label("TranslateGrid", "appTitle"))
        row.addSpacing(16)
        self.nav = {}
        for name, text in (("translate", "Translate"), ("settings", "Settings"), ("log", "Activity log")):
            nav = QPushButton(text)
            nav.setCheckable(True)
            nav.clicked.connect(lambda _=False, n=name: self.show_page(n))
            self.nav[name] = nav
            row.addWidget(nav)
        row.addStretch()
        self.file_label = label()
        row.addWidget(self.file_label)
        row.addSpacing(12)
        self.open_button = button("Open…", self.open_dialog, tip="Open a .grd file (Ctrl+O)")
        self.save_button = button("Save as…", self.save_dialog, tip="Save the translated file (Ctrl+S)")
        row.addWidget(self.open_button)
        row.addWidget(self.save_button)
        return header

    def _build_work_page(self):
        page = QWidget()
        page.setObjectName("page")
        page.setAttribute(Qt.WA_StyledBackground)

        left = QWidget()
        left.setObjectName("page")
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(12)

        # 1. source and target languages
        frame, box = card("1. Languages")
        self.file_info = label("", "muted", wrap=True)
        box.addWidget(self.file_info)
        box.addWidget(label("Translate from"))
        self.source_combo = QComboBox()
        self.source_combo.activated.connect(lambda _: self._source_changed())
        box.addWidget(self.source_combo)
        self.targets_row = select_row("Translate into", lambda: self._set_all_targets(True),
                                      lambda: self._set_all_targets(False))
        box.addWidget(self.targets_row)
        self.language_table = QTableWidget(0, 2)
        self.language_table.horizontalHeader().hide()
        self.language_table.verticalHeader().hide()
        self.language_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.language_table.setColumnWidth(1, 116)
        self.language_table.setSelectionMode(QTableWidget.NoSelection)
        self.language_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.language_table.setShowGrid(False)
        self.language_table.setMinimumHeight(130)
        self.language_table.itemChanged.connect(self._target_toggled)
        box.addWidget(self.language_table)
        self.add_combo = SearchCombo("Add a language…")
        self.add_combo.activated.connect(lambda _: self._add_target())
        box.addWidget(self.add_combo)
        self.remove_button = button("Remove languages from file…", self.remove_languages)
        box.addWidget(self.remove_button)
        column.addWidget(frame)

        # 2. service
        frame, box = card("2. Translation service")
        self.provider_combo = QComboBox()
        for pid, cls in PROVIDERS.items():
            self.provider_combo.addItem(cls.name if cls.ready else f"{cls.name} – planned", pid)
            if not cls.ready:
                self.provider_combo.model().item(self.provider_combo.count() - 1).setEnabled(False)
        self.provider_combo.activated.connect(lambda _: self._provider_changed())
        box.addWidget(self.provider_combo)
        self.service_state = label("", "muted", wrap=True)
        box.addWidget(self.service_state)
        self.fix_button = button("", self._fix_service)
        box.addWidget(self.fix_button)
        self.model_progress = QProgressBar()
        self.model_cancel = button("Cancel", lambda: self.settings_page.models.stop())
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.model_progress, 1)
        progress_row.addWidget(self.model_cancel)
        box.addLayout(progress_row)
        column.addWidget(frame)

        # 3. start
        frame, box = card("3. Translate")
        self.replace_box = QCheckBox("Replace existing translations")
        self.replace_box.setToolTip("Also translates texts again that already have a translation.")
        self.replace_box.toggled.connect(lambda _: self.refresh())
        box.addWidget(self.replace_box)
        self.start_button = button("", self.start, primary=True)
        box.addWidget(self.start_button)
        column.addWidget(frame)
        column.addStretch()

        scroll = QScrollArea()
        scroll.setObjectName("page")
        scroll.setWidget(left)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(330)

        # table
        frame, box = card()
        self.view_combo = QComboBox()
        self.view_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.view_combo.setMinimumWidth(130)
        self.view_combo.activated.connect(lambda _: self._show_texts())
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(FILTERS)
        self.filter_combo.activated.connect(lambda _: self._apply_filter())
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._apply_filter())
        row = QHBoxLayout()
        row.addWidget(label("Texts", "heading"))
        row.addSpacing(8)
        row.addWidget(label("in"))
        row.addWidget(self.view_combo)
        row.addWidget(self.filter_combo)
        row.addWidget(self.search, 1)
        box.addLayout(row)

        self.model = TextModel()
        self.model.edited.connect(self._edited)
        self.filter = TextFilter()
        self.filter.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.filter)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for c, width in ((0, 150), (1, 105), (4, 110)):
            self.table.setColumnWidth(c, width)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_selection())
        box.addWidget(self.table, 1)

        self.table_info = label("", "muted")
        self.again_button = button("Translate selected again", self.translate_selected,
                                   tip="Replaces the translation of the selected rows")
        row = QHBoxLayout()
        row.addWidget(self.table_info, 1)
        row.addWidget(self.again_button)
        box.addLayout(row)

        self.progress_area = QFrame()
        row = QHBoxLayout(self.progress_area)
        row.setContentsMargins(0, 0, 0, 0)
        self.progress_bar = QProgressBar()
        self.progress_text = QLabel()
        self.progress_text.setMinimumWidth(260)
        self.cancel_button = button("Stop", self.stop)
        row.addWidget(self.progress_bar, 1)
        row.addWidget(self.progress_text)
        row.addWidget(self.cancel_button)
        box.addWidget(self.progress_area)
        self.progress_area.hide()
        self.result_label = label("", "good", wrap=True)
        self.result_label.hide()
        box.addWidget(self.result_label)

        splitter = QSplitter()
        splitter.addWidget(scroll)
        splitter.addWidget(frame)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 900])
        splitter.setChildrenCollapsible(False)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(splitter)
        return page

    def show_page(self, name):
        for key, nav in self.nav.items():
            nav.setChecked(key == name)
        pages = {"settings": self.settings_page, "log": self.log_page}
        self.pages.setCurrentWidget(pages.get(name) or (self.work_page if self.file else self.start_page))

    def log(self, text):
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    # ---------- files ----------

    @property
    def busy(self):
        return bool(self.worker and self.worker.isRunning())

    def open_dialog(self):
        if self.busy:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open grid file", self.settings.last_folder, FILE_FILTER)
        if path:
            self.open_file(path)

    def open_file(self, path):
        if self.busy or not self._confirm_discard():
            return
        try:
            file = GridFile(path)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "The file can't be opened", f"{Path(path).name}\n\n{e}")
            return
        if not file.entries:
            QMessageBox.warning(self, "Nothing to translate", "This file contains no texts.")
            return
        self.file, self.original_path, self.unsaved = file, file.path, False
        self.settings.last_folder = str(file.path.parent)
        self.settings.save()
        source, coverage = file.best_source(), file.coverage()
        self.targets = {lang: count < coverage[source] for lang, count in coverage.items() if lang != source}
        self.source_combo.clear()
        for lang, count in coverage.items():
            self.source_combo.addItem(f"{language_label(lang)} – {count} texts", lang)
        self.source_combo.setCurrentIndex(self.source_combo.findData(source))
        self.model.load(file)
        self.filter_combo.setCurrentIndex(0)
        self.search.clear()
        self.result_label.hide()
        self.log(f"Opened {file.path} ({file.grid_count} grids, {len(file.entries)} texts)")
        self.refresh()
        self._show_texts()
        self.show_page("translate")

    def save_dialog(self):
        if not self.file or self.busy:
            return False
        path = self.file.path
        if path == self.original_path:
            path = path.with_name(f"{path.stem}.translated.grd")
        chosen, _ = QFileDialog.getSaveFileName(self, "Save grid file", str(path), FILE_FILTER)
        return self.save_file(chosen) if chosen else False

    def save_file(self, path):
        path = Path(path)
        if not path.suffix:
            path = path.with_suffix(".grd")
        try:
            self.file.save(path)
        except OSError as e:
            QMessageBox.critical(self, "The file can't be saved", str(e))
            return False
        self.unsaved = False
        self.log(f"Saved {path}")
        self._show_result("good", f"Saved as {path.name}. You can now restore this file in AsTeRICS Grid.")
        self.refresh()
        return True

    def _confirm_discard(self):
        """Asks what to do with unsaved changes. Returns False if the user wants to stay."""
        if not self.unsaved:
            return True
        answer = QMessageBox.question(
            self, "Unsaved changes", "Do you want to save your changes first?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return self.save_dialog() if answer == QMessageBox.Save else answer == QMessageBox.Discard

    def closeEvent(self, event):
        if self.busy:
            answer = QMessageBox.question(self, "Translation is running", "Stop the translation and close the app?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.stop()
            self.worker.wait()
        if not self._confirm_discard():
            event.ignore()
            return
        for worker in (self.settings_page.models.worker, self.settings_page.services.worker):
            if worker and worker.isRunning():
                worker.cancelled = True
                worker.wait()
        event.accept()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and not self.busy:
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = event.mimeData().urls()[0].toLocalFile()
        if path:
            QTimer.singleShot(0, lambda: self.open_file(path))

    # ---------- languages and service ----------

    @property
    def source(self):
        return self.source_combo.currentData() or ""

    def selected_targets(self):
        return [lang for lang, on in self.targets.items() if on]

    def provider(self):
        return create_provider(self.settings.provider, self.settings.for_provider(self.settings.provider))

    def _source_changed(self):
        source = self.source
        coverage = self.file.coverage()
        for lang in coverage:
            if lang != source:
                self.targets.setdefault(lang, False)
        self.targets.pop(source, None)
        self.refresh()
        self._show_texts()

    def _target_toggled(self, item):
        if item.column() == 0:
            self.targets[item.data(Qt.UserRole)] = item.checkState() == Qt.Checked
            QTimer.singleShot(0, self.refresh)

    def _set_all_targets(self, on):
        for lang in self.targets:
            self.targets[lang] = on
        self.refresh()

    def _add_target(self):
        lang = self.add_combo.currentData()
        self.add_combo.setCurrentIndex(-1)
        self.add_combo.clearEditText()
        if lang:
            self.targets[lang] = True
            self.refresh()
            self.view_combo.setCurrentIndex(self.view_combo.findData(lang))
            self._show_texts()

    def _provider_changed(self):
        self.settings.provider = self.provider_combo.currentData()
        self.settings.save()
        self.settings_page.services.refresh()
        self.refresh()

    def _fix_service(self):
        provider = self.provider()
        if self.settings.provider == "libretranslate" and self._missing:
            self.settings_page.models.start("install", self._missing)
        elif provider.id == "nllb" and not nllb.is_installed(provider.model):
            self.settings_page.models.start("nllb-install", [nllb.variant(provider.model).id])
        else:
            self.settings_page.services.refresh()
            self.settings_page.tabs.setCurrentWidget(self.settings_page.services)
            self.show_page("settings")

    def remove_languages(self):
        dialog = RemoveLanguagesDialog(self.file, self)
        if dialog.exec() == QDialog.Accepted:
            self.apply_removal(dialog.removed())

    def apply_removal(self, removed):
        marks = [(self.file.entries[row], lang, how) for (row, lang), how in self.model.new.items()]
        self.file.remove_languages(removed)
        source = self.source
        self.targets = {lang: on for lang, on in self.targets.items() if lang not in removed}
        # entries may have been removed, so the row numbers can be different now
        self.model.load(self.file)
        rows = {id(entry): row for row, entry in enumerate(self.file.entries)}
        self.model.new = {(rows[id(entry)], lang): how for entry, lang, how in marks
                          if id(entry) in rows and lang not in removed}
        coverage = self.file.coverage()
        self.source_combo.clear()
        for lang, count in coverage.items():
            self.source_combo.addItem(f"{language_label(lang)} – {count} texts", lang)
        self.source_combo.setCurrentIndex(
            self.source_combo.findData(source if source in coverage else self.file.best_source()))
        self.targets.pop(self.source, None)
        self.unsaved = True
        names = ", ".join(language_name(lang) for lang in removed)
        self.log(f"Removed languages: {names}")
        self._show_result("good", f"Removed from the file: {names}. Use “Save as…” to keep this change.")
        self.refresh()
        self._show_texts()

    def jobs(self, rows=None, targets=None, replace=False):
        result = []
        for lang in targets if targets is not None else self.selected_targets():
            for row in rows if rows is not None else range(len(self.file.entries)):
                entry = self.file.entries[row]
                if entry.get(lang).strip() and not replace:
                    continue
                source, text = choose_source(entry, self.source)
                if text.strip() and source != lang:
                    result.append((row, source, lang, text))
        return result

    def refresh(self):
        """Updates everything that depends on the file, the languages and the service."""
        busy = self.busy
        name = self.file.path.name if self.file else ""
        self.setWindowTitle(f"{name}{' *' if self.unsaved else ''} – TranslateGrid" if name else "TranslateGrid")
        self.file_label.setText(f"{name}{'  •  not saved' if self.unsaved else ''}")
        self.open_button.setEnabled(not busy)
        self.save_button.setEnabled(bool(self.file) and not busy)
        self.provider_combo.setCurrentIndex(self.provider_combo.findData(self.settings.provider))
        if not self.file:
            return

        provider = self.provider()
        supported = provider.languages()
        coverage, total = self.file.coverage(), len(self.file.entries)
        self.file_info.setText(f"{self.file.grid_count} grids with {total} texts")

        self.language_table.blockSignals(True)
        self.language_table.setRowCount(len(self.targets))
        for row, (lang, on) in enumerate(self.targets.items()):
            item = QTableWidgetItem(language_label(lang))
            item.setData(Qt.UserRole, lang)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self.language_table.setItem(row, 0, item)
            bar = QProgressBar()
            bar.setRange(0, total)
            bar.setValue(coverage.get(lang, 0))
            bar.setFormat(f"{coverage.get(lang, 0)} of {total}")
            bar.setToolTip(f"{coverage.get(lang, 0)} of {total} texts are available in {language_name(lang)}")
            holder = QWidget()
            inner = QHBoxLayout(holder)
            inner.setContentsMargins(2, 2, 4, 2)
            inner.addWidget(bar)
            self.language_table.setCellWidget(row, 1, holder)
        self.language_table.blockSignals(False)

        installed = models.installed_codes() if provider.id == "libretranslate" else None
        known = {canonical(c) for c in [*self.targets, self.source]}
        self.add_combo.clear()
        for lang in sorted(supported - known, key=language_name):
            note = " – model installed" if installed and lang in installed else ""
            self.add_combo.addItem(f"{language_label(lang)}{note}", lang)
        self.add_combo.setCurrentIndex(-1)

        shown = self.view_combo.currentData()
        self.view_combo.clear()
        for lang in self.targets:
            self.view_combo.addItem(language_name(lang), lang)
        index = self.view_combo.findData(shown)
        if index < 0:
            selected = self.selected_targets()
            index = self.view_combo.findData(selected[0]) if selected else 0
        self.view_combo.setCurrentIndex(index)

        # is the service ready?
        targets = self.selected_targets()
        jobs = self.jobs(replace=self.replace_box.isChecked())
        used = list(dict.fromkeys([self.source, *targets, *(job[1] for job in jobs)]))
        unsupported = [lang for lang in used if canonical(lang) not in supported] if targets else []
        self._missing = []
        installing = self.settings_page.models.busy
        state, message, fix = "good", "✓ Ready", ""
        if provider.id == "nllb" and installing and self.settings_page.models.worker.action.startswith("nllb"):
            state, message = "muted", "Please wait, the NLLB model is being changed…"
        elif provider.id == "nllb" and not nllb.is_installed(provider.model):
            v = nllb.variant(provider.model)
            state, message, fix = "warn", (f"The NLLB model must be downloaded once "
                                           f"({v.download_size / 1e9:.1f} GB)."), "Download and install"
        elif provider.problem():
            state, message, fix = "warn", provider.problem(), "Open settings…"
        elif unsupported:
            names = ", ".join(language_name(lang) for lang in unsupported)
            state, message, fix = "warn", f"{provider.name} does not support {names}.", "Choose another service…"
        elif provider.id == "libretranslate":
            self._missing = provider.missing_models(used)
            if installing:
                state, message = "muted", "Please wait, the language models are being changed…"
            elif self._missing:
                names = ", ".join(language_name(lang) for lang in self._missing)
                state, message, fix = "warn", f"Language model needed for: {names}", "Download and install"
            else:
                message = "✓ Ready – works offline on this computer"
        elif provider.id == "nllb":
            message = "✓ Ready – works offline on this computer"
        set_state(self.service_state, state, message)
        self.fix_button.setText(fix)
        self.fix_button.setVisible(bool(fix) and not busy)
        self.model_progress.setVisible(installing)
        self.model_cancel.setVisible(installing)

        self._ready = state == "good"
        for widget in (self.source_combo, self.language_table, self.add_combo, self.provider_combo, self.replace_box,
                       *self.targets_row.buttons):
            widget.setEnabled(not busy)
        self.remove_button.setEnabled(not busy and len(coverage) > 1)
        self.start_button.setEnabled(self._ready and bool(jobs) and not busy)
        if not targets:
            self.start_button.setText("Select a language to translate into")
        elif not jobs:
            self.start_button.setText("Nothing is missing")
        else:
            self.start_button.setText(f"Translate {len(jobs)} {'text' if len(jobs) == 1 else 'texts'}")
        self._update_selection()

    def _model_progress(self, code, percent):
        self.model_progress.setRange(0, 100 if percent else 0)
        self.model_progress.setValue(percent)

    # ---------- table ----------

    def _show_texts(self):
        self.model.show(self.source, self.view_combo.currentData() or "")
        self._apply_filter()

    def _apply_filter(self):
        self.filter.apply(self.filter_combo.currentText(), self.search.text())
        self._update_selection()

    def selected_rows(self):
        return [self.filter.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()]

    def _update_selection(self):
        if not self.file:
            return
        rows = self.selected_rows()
        count = len(rows)
        shown = f"{self.filter.rowCount()} of {self.model.rowCount()} texts shown"
        reason = self.model.status(rows[0])[3] if count == 1 and self.model.target else ""
        self.table_info.setText(reason or (f"{shown}, {count} selected" if count else shown))
        self.again_button.setEnabled(bool(count and self.model.target) and self._service_ok_for_view())

    def _service_ok_for_view(self):
        provider = self.provider()
        if self.busy or provider.problem() or self.settings_page.models.busy:
            return False
        langs = [self.source, self.model.target]
        if any(canonical(lang) not in provider.languages() for lang in langs):
            return False
        return provider.id != "libretranslate" or not provider.missing_models(langs)

    def _edited(self):
        self.unsaved = True
        self.model.update_checks()
        QTimer.singleShot(0, self.refresh)

    # ---------- translating ----------

    def start(self):
        replace = self.replace_box.isChecked()
        jobs = self.jobs(replace=replace)
        existing = sum(1 for row, _, lang, _ in jobs if self.file.entries[row].get(lang).strip())
        if existing:
            question = f"{existing} existing translations will be replaced, including corrections made by hand. Continue?"
            if QMessageBox.question(self, "Replace existing translations", question) != QMessageBox.Yes:
                return
        target = jobs[0][2]
        if self.view_combo.currentData() not in self.selected_targets():
            self.view_combo.setCurrentIndex(self.view_combo.findData(target))
            self._show_texts()
        self._run(jobs)

    def translate_selected(self):
        jobs = self.jobs(self.selected_rows(), [self.model.target], replace=True)
        if jobs:
            self._run(jobs)

    def _run(self, jobs):
        if self.busy or not jobs:
            return
        provider = self.provider()
        self.worker = TranslateWorker(provider, jobs, self)
        self.worker.result.connect(self._translated)
        self.worker.failed.connect(self._failed)
        self.worker.progress.connect(self._progressed)
        self.worker.aborted.connect(self._aborted)
        self.worker.finished.connect(self._finished)
        self._abort_message = ""
        self.started = time.monotonic()
        self.progress_bar.setRange(0, len(jobs))
        self.progress_bar.setValue(0)
        self.result_label.hide()
        self.progress_area.show()
        self.cancel_button.setEnabled(True)
        self.model.read_only = True
        targets = ", ".join(language_name(t) for t in dict.fromkeys(j[2] for j in jobs))
        self.log(f"Translating {len(jobs)} {'text' if len(jobs) == 1 else 'texts'} into {targets} with {provider.name}")
        self.worker.start()
        self.settings_page.models.set_locked(True)
        self.refresh()

    def stop(self):
        if self.busy:
            self.worker.cancelled = True
            self.cancel_button.setEnabled(False)

    def _translated(self, row, lang, text):
        self.model.set_text(row, lang, text, "Translated")
        self.unsaved = True

    def _failed(self, row, lang, message):
        self.model.set_error(row, lang, message)
        source = choose_source(self.file.entries[row], self.source)[1]
        self.log(f"Failed: “{source}” → {language_name(lang)}: {message}")

    def _progressed(self, done, text):
        self.progress_bar.setValue(done)
        remaining = ""
        if done >= 10:
            seconds = (time.monotonic() - self.started) / done * (self.progress_bar.maximum() - done)
            remaining = f"about {seconds / 60:.0f} min left" if seconds > 90 else f"about {seconds:.0f} s left"
        short = text.strip().replace("\n", " ")
        self.progress_text.setText(f"{short[:24] + '…' if len(short) > 24 else short}   {remaining}")

    def _aborted(self, message):
        self._abort_message = message

    def _finished(self):
        worker = self.worker
        self.progress_area.hide()
        self.model.read_only = False
        self.settings_page.models.set_locked(False)
        self.model.update_checks()
        self.refresh()
        self._apply_filter()
        summary = f"{worker.succeeded} {'text' if worker.succeeded == 1 else 'texts'} translated"
        if worker.errors:
            summary += f", {worker.errors} failed (see the filter “Failed”)"
        if self._abort_message:
            self._show_result("bad", f"Stopped: {self._abort_message}  {summary}.")
        elif worker.cancelled:
            self._show_result("warn", f"Stopped. {summary}.")
        else:
            hint = f" {len(self.model.checks)} look doubtful (filter “Please check”)." if self.model.checks else ""
            self._show_result("warn" if worker.errors else "good",
                              f"Finished: {summary}.{hint} Please let someone who speaks the language check the "
                              "result, then save the file.")
        self.log(summary + (f" – {self._abort_message}" if self._abort_message else ""))

    def _show_result(self, state, text):
        set_state(self.result_label, state, text)
        self.result_label.show()


def main(argv=None):
    argv = sys.argv if argv is None else argv
    app = QApplication(argv[:1])
    app.setApplicationName("TranslateGrid")
    app.setStyle("Fusion")
    app.setPalette(style.palette())
    app.setStyleSheet(style.STYLE)
    window = MainWindow()
    window.show()
    if len(argv) > 1:
        QTimer.singleShot(0, lambda: window.open_file(argv[1]))
    return app.exec()
