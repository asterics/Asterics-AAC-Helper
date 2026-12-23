"""Single letters in labels, and checks that find doubtful translations.

The web version has the same rules in web/src/core/checks.ts, its tests compare both.
"""
import re
import unicodedata

_SCRIPTS = ("LATIN", "GREEK", "CYRILLIC")
_BRACKETS = re.compile(r"(\s*(\w)\s*\()([^()]+)(\)\s*)")
_AT_END = re.compile(r"(\s*)(\S.*?)(\s+(\w(?:/\w)?)\s*)", re.DOTALL)


def _script(char):
    script = unicodedata.name(char, "").split(" ")[0]
    return script if char.isalpha() and script in _SCRIPTS else ""


def is_letter(text, lang):
    """A letter of the alphabet: "A", "b", also "Aa" or "A/a". Not a word like the English "I" or a Chinese character."""
    core = unicodedata.normalize("NFC", text.strip())
    if not core or (lang == "en" and core == "I") or core.lower() == "я":
        return False
    letters = core[0] + core[-1] if len(core) > 1 else core
    return (all(_script(c) for c in letters) and letters.lower() == letters[0].lower() * len(letters)
            and not core[1:-1].strip(" /,-") and (len(core) == 1 or letters[0] != letters[1]))


def split_letter(text, lang):
    """Separates a letter that must stay: "D (Englisch)" -> ("D (", "Englisch", ")", "D"), "Plan B" -> ("", "Plan", " B", "B").

    Returns None if there is no such letter."""
    m = _BRACKETS.fullmatch(text)
    if m and is_letter(m[2], lang) and m[3].strip():
        return m[1], m[3], m[4], m[2]
    m = _AT_END.fullmatch(text)
    if m and m[4][0].isupper() and is_letter(m[4], lang) and re.search(r"[^\W\d_]{2}", m[2]):
        return m[1], m[2], m[3], m[4]
    return None


def _repeated(text):
    words = text.casefold().split()
    return any(a == b for a, b in zip(words, words[1:]))


def _mistake(src, trg, source, english):
    """A reason why this single translation is doubtful, or an empty text."""
    split = split_letter(src, source)
    if split and split[3] not in re.findall(r"\w(?:/\w)?(?!\w)", trg):
        return f"The letter {split[3]} is missing"
    if "(" in src and "(" not in trg and "（" not in trg:
        return "The part in brackets is missing"
    if any(c.isdigit() for c in src) and not any(c.isdigit() for c in trg):
        return "The number is missing"
    if _repeated(trg) and not _repeated(src):
        return "A word is repeated"
    if trg[-1] in ":;" and src[-1] not in ":;":
        return "Additional punctuation at the end"
    if src.casefold() == trg.casefold():
        return "" if src.isupper() and len(src) <= 4 else "Same text as in the source language"
    if english.casefold() == trg.casefold():
        return "Possibly still English"
    return ""


def _skeleton(text):
    """What similar words have in common: "Cafe" and "coffee" -> "cf"."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn")
    return re.sub(r"(.)\1+", r"\1", re.sub("[aeiouy]", "", plain))


def _count_meanings(texts):
    """How many of the texts differ in meaning. Each is a map of language -> text. Texts that are the same or similar in
    any language count as one: they have the same translation, so they are most likely the same word."""
    groups = []
    for text in {tuple(sorted(t.items())): t for t in texts}.values():
        keys = {(lang, value.casefold()) for lang, value in text.items()}
        bones = [(lang, _skeleton(value)) for lang, value in text.items()]
        similar = [g for g in groups if keys & g[0] or any(
            lang == other and min(len(a), len(b)) > 1 and (a.startswith(b) or b.startswith(a))
            for lang, a in bones for other, b in g[1])]
        groups = [g for g in groups if g not in similar]
        groups.append((keys.union(*(g[0] for g in similar)), bones + [b for g in similar for b in g[1]]))
    return len(groups)


def find_suspicious(entries, source, target):
    """Finds translations that should be checked by a person. Returns {entry index: reason}."""
    reasons, same = {}, {}
    if source == target:
        return reasons
    for i, entry in enumerate(entries):
        src, trg = entry.get(source).strip(), entry.get(target).strip()
        if not src or not trg or not any(c.isalpha() for c in src):
            continue
        if is_letter(src, source):
            # another alphabet can have another letter, e.g. in Greek
            if src.casefold() != trg.casefold() and not (len(trg) == 1 and _script(trg) != _script(src[0])):
                reasons[i] = "A single letter should stay the same"
            continue
        if not any(c.isalpha() for c in trg):
            continue
        reason = _mistake(src, trg, source, entry.get("en").strip() if target != "en" else "")
        if reason:
            reasons[i] = reason
        else:
            same.setdefault(trg.casefold(), []).append(i)
    for indexes in same.values():
        if len({entries[i].get(source).strip().casefold() for i in indexes}) < 2:
            continue
        count = _count_meanings([{lang: entries[i].get(lang).strip() for lang in entries[i].languages() if lang != target}
                                 for i in indexes])
        if count > 1:
            for i in indexes:
                reasons[i] = f"Same translation for {count} different texts"
    return reasons
