"""Language models of LibreTranslate (Argos Translate): list, install, remove and use them.

The models are shared with other programs that use Argos Translate, e.g. a LibreTranslate server.
Every model translates from or to English, other language pairs are translated via English.
"""
import gc
import json
import urllib.request
from dataclasses import dataclass, field

from .languages import canonical, language_name

# Argos codes that differ from the codes used in the grids
_TO_ARGOS = {"no": "nb", "zh-tw": "zt", "pt-br": "pb"}
_FROM_ARGOS = {v: k for k, v in _TO_ARGOS.items()}


class ModelError(Exception):
    pass


class Cancelled(Exception):
    pass


def to_argos(code):
    code = canonical(code)
    return _TO_ARGOS.get(code, code)


def from_argos(code):
    return _FROM_ARGOS.get(code, canonical(code))


@dataclass
class LanguageModel:
    code: str  # grid language code
    name: str
    available: list = field(default_factory=list)  # models offered for download
    installed: list = field(default_factory=list)

    @property
    def is_installed(self):
        pairs = {(p.from_code, p.to_code) for p in self.installed}
        argos = to_argos(self.code)
        return (argos, "en") in pairs and ("en", argos) in pairs

    @property
    def size(self):
        return sum(f.stat().st_size for p in self.installed for f in p.package_path.rglob("*") if f.is_file())


def _argos():
    from argostranslate import package, settings, translate

    return package, settings, translate


def has_index():
    return _argos()[1].local_package_index.exists()


def update_index():
    """Downloads the list of available models."""
    _, settings, _ = _argos()
    try:
        with urllib.request.urlopen(settings.remote_package_index, timeout=30) as response:
            data = response.read()
        json.loads(data)
    except Exception as e:
        raise ModelError(f"The list of language models could not be downloaded: {e}") from e
    settings.local_package_index.write_bytes(data)


def _version(pkg):
    return tuple(int(p) if p.isdigit() else 0 for p in pkg.package_version.split("."))


def list_languages():
    """All languages that are installed or can be installed, sorted by name."""
    package, _, _ = _argos()
    languages = {}

    def add(pkg, attribute):
        if pkg.type != "translate" or "en" not in (pkg.from_code, pkg.to_code):
            return
        code = from_argos(pkg.to_code if pkg.from_code == "en" else pkg.from_code)
        model = languages.setdefault(code, LanguageModel(code, language_name(code)))
        getattr(model, attribute).append(pkg)

    for pkg in package.get_installed_packages():
        add(pkg, "installed")
    if has_index():
        newest = {}
        for pkg in package.get_available_packages():
            pair = (pkg.from_code, pkg.to_code)
            if pair not in newest or _version(pkg) > _version(newest[pair]):
                newest[pair] = pkg
        for pkg in newest.values():
            add(pkg, "available")
    return sorted(languages.values(), key=lambda m: m.name)


def installed_codes():
    codes = {m.code for m in list_languages() if m.is_installed}
    return codes | {"en"} if codes else codes


def install(code, progress=lambda percent: None, is_cancelled=lambda: False):
    """Downloads and installs the models for one language (both directions from/to English)."""
    package, settings, translate = _argos()
    if not has_index():
        update_index()
    model = next((m for m in list_languages() if m.code == code), None)
    present = {(p.from_code, p.to_code) for p in model.installed} if model else set()
    todo = [p for p in model.available if (p.from_code, p.to_code) not in present] if model else []
    if not todo and not (model and model.is_installed):
        raise ModelError(f"There is no language model for {language_name(code)}.")

    for number, pkg in enumerate(todo):
        target = settings.downloads_dir / f"{package.argospm_package_name(pkg)}.part"
        errors = []
        for link in (link for link in pkg.links if link.startswith("http")):
            try:
                request = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0 TranslateGrid"})
                with urllib.request.urlopen(request, timeout=30) as response, target.open("wb") as out:
                    total, done = int(response.headers.get("Content-Length") or 0), 0
                    while chunk := response.read(256 * 1024):
                        if is_cancelled():
                            raise Cancelled()
                        out.write(chunk)
                        done += len(chunk)
                        if total:
                            progress(int(100 * (number + done / total) / len(todo)))
                if total and done != total:
                    raise ModelError("the download is incomplete")
                package.install_from_path(target)
                break
            except Cancelled:
                raise
            except Exception as e:
                errors.append(str(e))
            finally:
                target.unlink(missing_ok=True)
        else:
            raise ModelError(f"The model for {language_name(code)} could not be downloaded: {'; '.join(errors)}")
    # The first use loads data for splitting sentences, so do it while we are online.
    for source, dest in ((to_argos(code), "en"), ("en", to_argos(code))):
        translate.get_translation_from_codes(source, dest).translate("Test")
    progress(100)


def uninstall(code):
    package, _, translate = _argos()
    translate.get_installed_languages.cache_clear()
    gc.collect()  # release the model files, otherwise Windows can't delete them
    for model in list_languages():
        if model.code == code:
            for pkg in model.installed:
                package.uninstall(pkg)


def translate_text(text, source, target):
    _, _, translate = _argos()
    source, target = to_argos(source), to_argos(target)
    installed = {lang.code for lang in translate.get_installed_languages()}
    for code in (source, target):
        if code not in installed:
            raise ModelError(f"The language model for {language_name(from_argos(code))} is not installed.")
    translation = translate.get_translation_from_codes(source, target)
    if translation is None:
        raise ModelError(f"No model for {language_name(source)} → {language_name(target)}.")
    return translation.translate(text)
