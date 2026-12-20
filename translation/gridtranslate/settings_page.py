"""Settings: choice of the translation service and management of the language models."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QHeaderView, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QProgressBar, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import models, nllb
from .languages import language_name
from .providers import PROVIDERS, create_provider
from .widgets import button, card, label, set_state
from .workers import ModelWorker, TestWorker


class ServicePage(QWidget):
    changed = Signal()
    open_models = Signal()

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.worker = None
        self._loading = False

        self.list = QListWidget()
        self.list.setFixedWidth(290)
        self.list.setSpacing(3)
        for pid in PROVIDERS:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, pid)
            self.list.addItem(item)
        self.list.currentItemChanged.connect(lambda *_: self._show())

        frame, box = card()
        self.title = label("", "heading")
        self.description = label("", "", wrap=True)
        self.use = button("Use this service", self._use, primary=True)
        self.state = label("", "good")
        row = QHBoxLayout()
        row.addWidget(self.use)
        row.addWidget(self.state)
        row.addStretch()

        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.show_key = QCheckBox("Show")
        self.show_key.toggled.connect(
            lambda on: self.key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        key_row = QHBoxLayout()
        key_row.addWidget(self.key, 1)
        key_row.addWidget(self.show_key)
        self.key_widget = QWidget()
        self.key_widget.setLayout(key_row)
        key_row.setContentsMargins(0, 0, 0, 0)
        self.remember = QCheckBox("Remember the key on this computer (stored unencrypted in your user folder)")
        self.url = QLineEdit()
        self.model = QLineEdit()
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignLeft)
        self.form.addRow("API key", self.key_widget)
        self.form.addRow("", self.remember)
        self.form.addRow("Address", self.url)
        self.form.addRow("Model", self.model)
        for edit in (self.key, self.url, self.model):
            edit.textEdited.connect(lambda _: self._store())
        self.remember.toggled.connect(lambda _: self._store())

        # NLLB: choice and download of the model
        self.nllb_combo = QComboBox()
        for v in nllb.VARIANTS.values():
            self.nllb_combo.addItem(v.name, v.id)
        self.nllb_combo.activated.connect(lambda _: self._nllb_chosen())
        self.nllb_info = label("", "muted", wrap=True)
        self.nllb_button = button("", self._nllb_action)
        self.nllb_progress = QProgressBar()
        self.nllb_cancel = button("Cancel", lambda: self.models_page and self.models_page.stop())
        nllb_row = QHBoxLayout()
        nllb_row.setContentsMargins(0, 0, 0, 0)
        nllb_row.addWidget(self.nllb_combo)
        nllb_row.addWidget(self.nllb_button)
        nllb_row.addWidget(self.nllb_progress, 1)
        nllb_row.addWidget(self.nllb_cancel)
        nllb_row.addStretch()
        self.nllb_widget = QWidget()
        nllb_box = QVBoxLayout(self.nllb_widget)
        nllb_box.setContentsMargins(0, 0, 0, 0)
        nllb_box.addLayout(nllb_row)
        nllb_box.addWidget(self.nllb_info)
        self.form.addRow("Model", self.nllb_widget)
        self.models_page = None  # set by SettingsPage, runs the downloads

        self.test = button("Test connection", self._test)
        self.models_button = button("Manage language models…", self.open_models.emit)
        self.test_result = label("", "muted", wrap=True)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test)
        test_row.addWidget(self.models_button)
        test_row.addWidget(self.test_result, 1)

        self.languages_title = label("", "heading")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search language…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.languages = QListWidget()
        self.languages.setFlow(QListWidget.LeftToRight)
        self.languages.setWrapping(True)
        self.languages.setResizeMode(QListWidget.Adjust)
        self.languages.setSelectionMode(QListWidget.NoSelection)
        self.languages.setFocusPolicy(Qt.NoFocus)
        self.languages.setSpacing(4)

        for item in (self.title, self.description, row, self.form, test_row):
            box.addLayout(item) if hasattr(item, "addRow") or hasattr(item, "addStretch") else box.addWidget(item)
        box.addSpacing(8)
        box.addWidget(self.languages_title)
        box.addWidget(self.search)
        box.addWidget(self.languages, 1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.list)
        layout.addWidget(frame, 1)
        self.refresh()
        self.list.setCurrentRow(list(PROVIDERS).index(settings.provider))

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else self.settings.provider

    def refresh(self):
        for i, (pid, cls) in enumerate(PROVIDERS.items()):
            mark = "✓ " if pid == self.settings.provider else ""
            self.list.item(i).setText(f"{mark}{cls.name}\n{cls.summary}")
        if self.list.currentItem():
            self._show()

    def _show(self):
        pid = self.current()
        cls = PROVIDERS[pid]
        options = self.settings.for_provider(pid)
        self._loading = True
        self.title.setText(cls.name)
        self.description.setText(cls.description)
        self.key.setText(options.get("api_key", ""))
        self.show_key.setChecked(False)
        self.remember.setChecked(bool(options.get("remember_key")))
        self.url.setText(options.get("url", ""))
        self.url.setPlaceholderText(cls.default_url)
        self.model.setText(options.get("model", ""))
        self.model.setPlaceholderText(cls.default_model)
        self._loading = False

        self.form.labelForField(self.key_widget).setText(cls.key_label or "API key")
        self.form.setRowVisible(self.key_widget, bool(cls.key_label))
        self.form.setRowVisible(self.remember, bool(cls.key_label))
        self.form.setRowVisible(self.url, bool(cls.default_url))
        self.form.setRowVisible(self.model, bool(cls.default_model) and pid != "nllb")
        self.form.setRowVisible(self.nllb_widget, pid == "nllb")
        if pid == "nllb":
            self._show_nllb()
        self.test.setVisible(not cls.offline or pid == "nllb")
        self.models_button.setVisible(pid == "libretranslate")
        self.test_result.setText("")

        active = pid == self.settings.provider
        self.use.setVisible(not active)
        self.use.setEnabled(cls.ready)
        if active:
            set_state(self.state, "good", "✓ This service is used for translating")
        else:
            set_state(self.state, "warn", "" if cls.ready else "Not available yet")

        codes = sorted(create_provider(pid).languages(), key=language_name)
        self.languages_title.setText(f"Supported languages ({len(codes)})")
        self.languages.clear()
        self.languages.addItems([f"{language_name(c)} ({c})" for c in codes])
        self._filter(self.search.text())

    # ---------- NLLB model ----------

    def _nllb_variant(self):
        return nllb.variant(self.settings.for_provider("nllb").get("model")).id

    def _nllb_busy(self):
        page = self.models_page
        return bool(page and page.busy and page.worker.action.startswith("nllb"))

    def _show_nllb(self):
        v = nllb.variant(self._nllb_variant())
        self.nllb_combo.setCurrentIndex(self.nllb_combo.findData(v.id))
        installed = nllb.is_installed(v.id)
        busy = self.models_page.busy if self.models_page else False
        downloading = self._nllb_busy()
        self.nllb_combo.setEnabled(not busy)
        self.nllb_button.setText("Remove" if installed else "Download and install")
        self.nllb_button.setVisible(not downloading)
        self.nllb_button.setEnabled(not busy and not (self.models_page and self.models_page.locked))
        self.nllb_progress.setVisible(downloading)
        self.nllb_cancel.setVisible(downloading)
        if downloading:
            state, text = "muted", f"Downloading {v.name}… ({v.download_size / 1e9:.1f} GB)"
        elif installed:
            state, text = "good", f"✓ Installed. {v.describe()}"
        else:
            state, text = "warn", f"Not installed. {v.describe()}"
        set_state(self.nllb_info, state, text)

    def _nllb_chosen(self):
        self.settings.for_provider("nllb")["model"] = self.nllb_combo.currentData()
        self.settings.save()
        nllb.release()
        self._show_nllb()
        self.changed.emit()

    def _nllb_action(self):
        if not self.models_page:
            return
        v = nllb.variant(self._nllb_variant())
        if nllb.is_installed(v.id):
            question = f"Remove the NLLB model {v.name}?\n\nThis frees {v.download_size / 1e9:.1f} GB. You can download it again later."
            if QMessageBox.question(self, "Remove NLLB model", question) == QMessageBox.Yes:
                self.models_page.start("nllb-remove", [v.id])
        else:
            self.models_page.start("nllb-install", [v.id])

    def nllb_progress_changed(self, code, percent):
        if self._nllb_busy():
            self.nllb_progress.setRange(0, 100 if percent else 0)
            self.nllb_progress.setValue(percent)

    def _filter(self, text):
        for i in range(self.languages.count()):
            item = self.languages.item(i)
            item.setHidden(text.strip().lower() not in item.text().lower())

    def _store(self):
        if self._loading:
            return
        options = self.settings.for_provider(self.current())
        for name, edit in (("api_key", self.key), ("url", self.url), ("model", self.model)):
            if name == "model" and self.current() == "nllb":
                continue  # chosen with its own box
            value = edit.text().strip()
            if value:
                options[name] = value
            else:
                options.pop(name, None)
        options["remember_key"] = self.remember.isChecked()
        self.settings.save()
        self.changed.emit()

    def _use(self):
        self.settings.provider = self.current()
        self.settings.save()
        self.refresh()
        self.changed.emit()

    def _test(self):
        if self.worker and self.worker.isRunning():
            return
        self.test.setEnabled(False)
        set_state(self.test_result, "muted", "Testing…")
        pid = self.current()
        self.worker = TestWorker(create_provider(pid, self.settings.for_provider(pid)), self)
        self.worker.done.connect(lambda ok, text: self._tested(pid, ok, text))
        self.worker.start()

    def _tested(self, pid, ok, text):
        self.test.setEnabled(True)
        if pid == self.current():
            set_state(self.test_result, "good" if ok else "bad", text)


class ModelsPage(QWidget):
    changed = Signal()
    progressed = Signal(str, int)  # language code, percent

    def __init__(self):
        super().__init__()
        self.worker = None
        self.locked = False  # while texts are being translated
        self.rows = {}

        frame, box = card()
        box.addWidget(label("Language models for LibreTranslate", "heading"))
        box.addWidget(label(
            "Install a model for every language you want to translate from or into. English is always included, "
            "because all other languages are translated via English. A model needs about 100 to 400 MB.",
            "muted", wrap=True))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search language…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.only_installed = QCheckBox("Only installed")
        self.only_installed.toggled.connect(self._filter)
        self.update_button = button("Update list", lambda: self.start("update"), tip="Look for new language models")
        row = QHBoxLayout()
        row.addWidget(self.search, 1)
        row.addWidget(self.only_installed)
        row.addWidget(self.update_button)
        box.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Language", "Status", "Size", ""])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in ((1, 170), (2, 100), (3, 130)):
            self.table.setColumnWidth(column, width)
        box.addWidget(self.table, 1)

        self.status = label("", "muted", wrap=True)
        self.progress = QProgressBar()
        self.cancel = button("Cancel", self.stop)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.progress, 1)
        row.addWidget(self.cancel)
        box.addLayout(row)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.addWidget(frame)
        self._set_busy(False)
        self.refresh()

    @property
    def busy(self):
        return bool(self.worker and self.worker.isRunning())

    def refresh(self):
        languages = [m for m in models.list_languages() if m.code != "en"]
        languages.sort(key=lambda m: (not m.is_installed, m.name))
        self.table.setRowCount(len(languages))
        self.rows = {}
        installed = total = 0
        for row, model in enumerate(languages):
            self.rows[model.code] = model
            self.table.setItem(row, 0, QTableWidgetItem(f"{model.name} ({model.code})"))
            size = model.size if model.installed else 0
            status = QTableWidgetItem("✓ Installed" if model.is_installed else "Incomplete" if model.installed
                                      else "Not installed")
            if model.is_installed:
                installed += 1
                status.setForeground(Qt.darkGreen)
            total += size
            self.table.setItem(row, 1, status)
            self.table.setItem(row, 2, QTableWidgetItem(f"{size / 1e6:.0f} MB" if size else ""))
            code = model.code
            action = button("Remove", lambda c=code: self._remove(c)) if model.is_installed else button(
                "Install", lambda c=code: self.start("install", [c]))
            action.setEnabled(not self.busy and not self.locked)
            holder = QWidget()
            inner = QHBoxLayout(holder)
            inner.setContentsMargins(4, 3, 4, 3)
            inner.addWidget(action)
            self.table.setCellWidget(row, 3, holder)
        if not self.busy:
            if languages:
                set_state(self.status, "muted", f"{installed} of {len(languages)} languages installed, "
                                                f"{total / 1e6:.0f} MB used")
            else:
                set_state(self.status, "warn", "The list is empty. Connect to the internet and click “Update list”.")
        self._filter()

    def set_locked(self, locked):
        self.locked = locked
        self.refresh()
        self.update_button.setEnabled(not locked and not self.busy)

    def _filter(self, *_):
        text = self.search.text().strip().lower()
        for row in range(self.table.rowCount()):
            hidden = text not in self.table.item(row, 0).text().lower()
            if self.only_installed.isChecked() and self.table.item(row, 1).text() == "Not installed":
                hidden = True
            self.table.setRowHidden(row, hidden)

    def _set_busy(self, busy):
        self.progress.setVisible(busy)
        self.cancel.setVisible(busy)
        self.update_button.setEnabled(not busy and not self.locked)

    def _remove(self, code):
        name = language_name(code)
        question = (f"Remove the language model for {name}?\n\nIt is also used by other programs based on Argos "
                    "Translate, such as a LibreTranslate server. You can download it again later.")
        if QMessageBox.question(self, "Remove language model", question) == QMessageBox.Yes:
            self.start("remove", [code])

    def start(self, action, codes=()):
        if self.busy or self.locked:
            return
        self.worker = ModelWorker(action, codes, self)
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._result)
        self.worker.finished.connect(self._finished)
        self._error = ""
        set_state(self.status, "muted", "Updating the list of language models…" if action == "update" else "")
        self.progress.setRange(0, 0)
        self.worker.start()
        self._set_busy(True)
        self.refresh()
        self.changed.emit()

    def stop(self):
        if self.busy:
            self.worker.cancelled = True
            self.cancel.setEnabled(False)
            self.status.setText("Cancelling…")

    def _progress(self, code, percent):
        verb = "Removing" if self.worker.action.endswith("remove") else "Installing"
        name = f"the NLLB model {nllb.variant(code).name}" if self.worker.action.startswith("nllb") else language_name(code)
        if not self.worker.cancelled:
            self.status.setText(f"{verb} {name}…")
        self.progress.setRange(0, 100 if percent else 0)
        self.progress.setValue(percent)
        self.progressed.emit(code, percent)

    def _result(self, error):
        self._error = error

    def _finished(self):
        self._set_busy(False)
        self.cancel.setEnabled(True)
        self.refresh()
        if self._error:
            set_state(self.status, "bad", self._error)
        self.changed.emit()


class SettingsPage(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.services = ServicePage(settings)
        self.models = ModelsPage()
        self.tabs.addTab(self.services, "Translation service")
        self.tabs.addTab(self.models, "Language models")
        self.services.open_models.connect(self.show_models)
        self.services.models_page = self.models
        self.models.progressed.connect(self.services.nllb_progress_changed)
        self.models.changed.connect(self.services.refresh)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.addWidget(self.tabs)

    def show_models(self):
        self.tabs.setCurrentWidget(self.models)
