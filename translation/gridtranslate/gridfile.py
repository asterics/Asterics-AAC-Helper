"""Reading, changing and writing AsTeRICS Grid backup files (.grd)."""
import json
import os
from copy import deepcopy
from pathlib import Path

from .languages import is_language_code, normalize

# Dictionary keys whose value is a map of translations, e.g. "label": {"de": "Hallo", "en": "Hello"}
KIND_NAMES = {
    "label": "Label",
    "pronunciation": "Pronunciation",
    "speakText": "Spoken text",
    "description": "Description",
    "name": "Name",
    "text": "Text",
    "title": "Title",
}


def _is_translation_map(key, value):
    if not isinstance(value, dict) or not value:
        return False
    if not all(is_language_code(k) and (v is None or isinstance(v, str)) for k, v in value.items()):
        return False
    # {"id": "..."} alone is an identifier, not an Indonesian text
    return key in KIND_NAMES or "id" not in value


class MapEntry:
    """A text stored as {"de": "...", "en": "..."}."""

    def __init__(self, data, kind, grid):
        self.data, self.kind, self.grid = data, kind, grid

    def _key(self, lang):
        return next((k for k in self.data if normalize(k) == lang), lang)

    def languages(self):
        return [normalize(k) for k, v in self.data.items() if v and v.strip()]

    def get(self, lang):
        return self.data.get(self._key(lang)) or ""

    def set(self, lang, text):
        self.data[self._key(lang)] = text

    def remove(self, lang):
        self.data.pop(self._key(lang), None)


class WordFormsEntry:
    """The word forms of a grid element. The first form of each language is used for translating."""

    kind = "Word form"

    def __init__(self, forms, grid):
        self.forms, self.grid = forms, grid

    def _first(self, lang):
        return next((f for f in self.forms if isinstance(f, dict) and normalize(f.get("lang")) == lang), None)

    def languages(self):
        found = []
        for form in self.forms:
            if isinstance(form, dict) and form.get("lang") and (form.get("value") or "").strip():
                lang = normalize(form["lang"])
                if lang not in found:
                    found.append(lang)
        return found

    def get(self, lang):
        form = self._first(lang)
        return (form.get("value") or "") if form else ""

    def set(self, lang, text):
        form = self._first(lang)
        if form is None:
            if not text:
                return
            template = next((f for f in self.forms if isinstance(f, dict) and f.get("lang")), {})
            form = deepcopy(template)
            form["lang"] = lang
            if form.get("pronunciation"):
                form["pronunciation"] = ""  # belongs to the other language
            self.forms.append(form)
        form["value"] = text

    def remove(self, lang):
        # word forms without a language are valid for all languages and are kept
        self.forms[:] = [f for f in self.forms if not (isinstance(f, dict) and normalize(f.get("lang")) == lang)]


class GridFile:
    def __init__(self, path):
        self.path = Path(path)
        text = self.path.read_text(encoding="utf-8-sig")
        self.data = json.loads(text)
        if not isinstance(self.data, dict) or not isinstance(self.data.get("grids"), list):
            raise ValueError("This is not an AsTeRICS Grid backup file: it contains no grids.")
        self._indented = "\n" in text[:200]
        self.entries = []
        for number, grid in enumerate(self.data["grids"], 1):
            self._collect(grid, self._grid_name(grid, number), "")
        for key, value in self.data.items():
            if key != "grids":
                self._collect(value, "(general)", key)

    def _grid_name(self, grid, number):
        label = grid.get("label") if isinstance(grid, dict) else None
        if isinstance(label, dict):
            name = label.get(self.content_language()) or next((v for v in label.values() if v), None)
            if name:
                return name
        return f"Grid {number}"

    def _collect(self, obj, grid, key):
        if isinstance(obj, dict):
            if _is_translation_map(key, obj):
                if any(v and v.strip() for v in obj.values()):
                    self.entries.append(MapEntry(obj, KIND_NAMES.get(key, key), grid))
                return
            for k, v in obj.items():
                if k == "wordForms" and isinstance(v, list):
                    entry = WordFormsEntry(v, grid)
                    if entry.languages():
                        self.entries.append(entry)
                else:
                    self._collect(v, grid, k)
        elif isinstance(obj, list):
            for item in obj:
                self._collect(item, grid, key)

    @property
    def grid_count(self):
        return len(self.data["grids"])

    def content_language(self):
        """The language that was active when the backup was made."""
        metadata = self.data.get("metadata")
        config = metadata.get("localeConfig") if isinstance(metadata, dict) else None
        return normalize(config.get("contentLang")) if isinstance(config, dict) else ""

    def coverage(self):
        """Number of texts per language, most complete language first."""
        counts = {}
        for entry in self.entries:
            for lang in entry.languages():
                counts[lang] = counts.get(lang, 0) + 1
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

    def best_source(self):
        counts = self.coverage()
        content = self.content_language()
        if content in counts and counts[content] >= 0.8 * max(counts.values()):
            return content
        return next(iter(counts), "")

    def entries_lost_by_removing(self, langs):
        """Number of texts that exist only in the given languages."""
        langs = set(langs)
        return sum(1 for e in self.entries if set(e.languages()) <= langs and e.languages())

    def remove_languages(self, langs):
        for entry in self.entries:
            for lang in langs:
                entry.remove(lang)
        self.entries = [e for e in self.entries if e.languages()]

    def save(self, path):
        path = Path(path)
        temp = path.with_name(path.name + ".tmp")
        with temp.open("w", encoding="utf-8") as f:
            if self._indented:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            else:
                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
        self.path = path


def choose_source(entry, preferred):
    """Returns (language, text) to translate from. Falls back to another language if needed."""
    text = entry.get(preferred)
    if text.strip():
        return preferred, text
    available = entry.languages()
    for lang in ("en", "de"):
        if lang in available:
            return lang, entry.get(lang)
    return (available[0], entry.get(available[0])) if available else ("", "")


def find_suspicious(entries, source, target):
    """Finds translations that should be checked by a person. Returns {entry index: reason}."""
    reasons, sources_by_text = {}, {}
    for i, entry in enumerate(entries):
        src, trg = entry.get(source).strip(), entry.get(target).strip()
        if not src or not trg or source == target:
            continue
        if any(c.isalpha() for c in trg):
            if src.casefold() == trg.casefold():
                reasons[i] = "Same text as in the source language"
            sources_by_text.setdefault(trg.casefold(), {}).setdefault(src.casefold(), []).append(i)
    for by_source in sources_by_text.values():
        if len(by_source) > 1:
            for indexes in by_source.values():
                for i in indexes:
                    reasons.setdefault(i, f"Same translation for {len(by_source)} different source texts")
    return reasons
