"""Background threads, so that the window stays responsive."""
import time

from PySide6.QtCore import QThread, Signal

from . import models, nllb
from .providers import ProviderError


class TranslateWorker(QThread):
    """Translates jobs of the form (entry index, source language, target language, text)."""

    result = Signal(int, str, str)  # entry index, target language, translation
    failed = Signal(int, str, str)  # entry index, target language, error
    progress = Signal(int, str)  # number of finished jobs, current text
    aborted = Signal(str)  # the service can't continue

    def __init__(self, provider, jobs, parent=None):
        super().__init__(parent)
        self.provider, self.jobs = provider, jobs
        self.cancelled = False
        self.succeeded = self.errors = 0

    def run(self):
        last = 0.0
        for number, (index, source, target, text) in enumerate(self.jobs):
            if self.cancelled:
                return
            if time.monotonic() - last > 0.05:
                last = time.monotonic()
                self.progress.emit(number, text)
            try:
                translation = self.provider.translate(text, source, target)
                self.succeeded += 1
                self.result.emit(index, target, translation)
            except Exception as e:
                self.errors += 1
                self.failed.emit(index, target, str(e))
                if isinstance(e, ProviderError) and e.fatal:
                    self.aborted.emit(str(e))
                    return
        self.progress.emit(len(self.jobs), "")


class ModelWorker(QThread):
    """Installs or removes language models, or updates the list of available models."""

    progress = Signal(str, int)  # language code, percent
    done = Signal(str)  # error message, empty if successful

    def __init__(self, action, codes=(), parent=None):
        super().__init__(parent)
        self.action, self.codes = action, list(codes)
        self.cancelled = False

    def run(self):
        try:
            if self.action == "update":
                models.update_index()
            for code in self.codes:
                self.progress.emit(code, 0)
                if self.action == "install":
                    models.install(code, lambda p, c=code: self.progress.emit(c, p), lambda: self.cancelled)
                elif self.action == "remove":
                    models.uninstall(code)
                elif self.action == "nllb-install":
                    nllb.install(code, lambda p, c=code: self.progress.emit(c, p), lambda: self.cancelled)
                elif self.action == "nllb-remove":
                    nllb.uninstall(code)
            self.done.emit("")
        except (models.Cancelled, nllb.Cancelled):
            self.done.emit("")
        except Exception as e:
            self.done.emit(str(e))


class TestWorker(QThread):
    """Translates one word to check the settings of a service."""

    done = Signal(bool, str)

    def __init__(self, provider, parent=None):
        super().__init__(parent)
        self.provider = provider

    def run(self):
        try:
            problem = self.provider.problem()
            if problem:
                self.done.emit(False, problem)
                return
            result = self.provider.translate("Hello", "en", "de")
            self.done.emit(True, f"It works: “Hello” is “{result}” in German.")
        except Exception as e:
            self.done.emit(False, str(e))
