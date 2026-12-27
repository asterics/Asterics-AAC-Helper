#!/usr/bin/env python3
"""Lists, corrects and checks the translations of AsTeRICS Grid files (.grd, .grd.json). Needs only Python 3.10+.

Every different source text has an ID: its position in the file. The IDs stay valid as long as the source texts are not
changed, and this script never changes them. A place is the number of the board and the kind of text: 32L = label on
board 32, 32G = name of board 32, 32S = spoken text on board 32, 32X = other text. See SKILL.md for the workflow.
"""
import argparse
import base64
import json
import re
import shutil
import sys
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "translation"))
from gridtranslate.checks import find_suspicious, is_letter  # noqa: E402
from gridtranslate.gridfile import GridFile, _is_translation_map  # noqa: E402
from gridtranslate.languages import is_language_code, normalize  # noqa: E402

SCRIPTS = {
    **dict.fromkeys(("ru", "uk", "bg", "sr", "mk", "be"), ("CYRILLIC",)),
    **dict.fromkeys(("ar", "fa", "ur", "ps"), ("ARABIC",)),
    **dict.fromkeys(("hi", "mr", "ne"), ("DEVANAGARI",)),
    "he": ("HEBREW",), "bn": ("BENGALI",), "el": ("GREEK",), "zh": ("CJK",), "ja": ("CJK", "HIRAGANA", "KATAKANA"),
}
FULL_STOPS = ".。।۔"
SPARSE = 0.25  # languages with fewer translations are probably left over from copied cells


def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def comparable(text):
    return clean(text).rstrip(FULL_STOPS).rstrip().casefold()


class Texts:
    """The texts of a file, with IDs and places."""

    def __init__(self, path, source):
        raw = Path(path).read_bytes()
        self.bom = raw.startswith(b"\xef\xbb\xbf")
        self.file = GridFile(path)
        self.source = normalize(source) or self.file.best_source()
        self.boards, self.entries, self.places = [], [], []
        self.without_source = 0
        for number, grid in enumerate(self.file.data["grids"]):
            self.file.entries = []
            self.file._collect(grid, "", "")
            label = grid.get("label")
            self.boards.append(clean(next((e.get(self.source) for e in self.file.entries
                                           if isinstance(label, dict) and getattr(e, "data", None) is label), "")))
            for entry in self.file.entries:
                if not clean(entry.get(self.source)):
                    self.without_source += 1
                    continue
                kind = {"Label": "L", "Spoken text": "S"}.get(entry.kind, "X")
                self.entries.append(entry)
                self.places.append(f"{number}{'G' if getattr(entry, 'data', None) is label else kind}")
        self.ids = {}  # source text -> ID
        for entry in self.entries:
            self.ids.setdefault(clean(entry.get(self.source)), len(self.ids))
        self.by_id = defaultdict(list)  # ID -> [(entry, place)]
        for entry, place in zip(self.entries, self.places):
            self.by_id[self.id_of(entry)].append((entry, place))
        self.names = list(self.ids)

    def id_of(self, entry):
        return self.ids[clean(entry.get(self.source))]

    def languages(self):
        counts = Counter(lang for entry in self.entries for lang in set(entry.languages()))
        return [lang for lang, _ in counts.most_common() if lang != self.source]

    def needs_translation(self, entry):
        text = clean(entry.get(self.source))
        return any(c.isalpha() for c in text) and not is_letter(text, self.source)

    def coverage(self):
        """{language: (translated places, places that need a translation)}"""
        entries = [e for e in self.entries if self.needs_translation(e)]
        return {lang: (sum(bool(clean(e.get(lang))) for e in entries), len(entries)) for lang in self.languages()}

    def sparse(self):
        return [lang for lang, (found, total) in self.coverage().items() if found < SPARSE * total]

    def dumps(self):
        style = {"indent": 2} if self.file._indented else {"separators": (",", ":")}
        text = json.dumps(self.file.data, ensure_ascii=False, **style)
        return (b"\xef\xbb\xbf" if self.bom else b"") + text.encode("utf-8")


def wanted_languages(texts, option):
    if not option:
        sparse = texts.sparse()
        return [lang for lang in texts.languages() if lang not in sparse]
    langs = [normalize(lang) for lang in option.split(",") if lang.strip()]
    for lang in langs:
        if not is_language_code(lang) or lang == texts.source:
            sys.exit(f"Not a language to translate into: {lang}")
    return langs


def report_sparse(texts):
    coverage = texts.coverage()
    for lang in texts.sparse():
        found, total = coverage[lang]
        boards = dict.fromkeys(p[:-1] for e, p in zip(texts.entries, texts.places) if clean(e.get(lang)))
        names = ", ".join(f"{b} {texts.boards[int(b)]}" for b in list(boards)[:5]) + (" …" if len(boards) > 5 else "")
        print(f"ASK THE USER: {lang} has only {found} of {total} translations ({found / total:.0%}), on {len(boards)} boards: "
              f"{names}. Remove or complete it? Left out unless named with --langs.")


# ---------- dump ----------

def command_dump(args):
    texts = Texts(args.file, args.source)
    langs = wanted_languages(texts, args.langs)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "boards.txt").open("w", encoding="utf-8") as f:
        for number, name in enumerate(texts.boards):
            labels = [f"{texts.id_of(e)}:{clean(e.get(texts.source))}" for e, place in zip(texts.entries, texts.places)
                      if place == f"{number}L"]
            f.write(f"{number} {name} | {' | '.join(labels)}\n")
    for start in range(0, len(langs), args.per_file):
        group = langs[start:start + args.per_file]
        with (out / f"dump_{'_'.join(group)}.txt").open("w", encoding="utf-8") as f:
            for number, name in enumerate(texts.names):
                found = texts.by_id[number]
                if not any(texts.needs_translation(e) for e, _ in found):
                    continue
                f.write(f"{number}|{name}|{','.join(dict.fromkeys(p for _, p in found))}\n")
                for lang in group:
                    variants = defaultdict(list)
                    for entry, place in found:
                        variants[clean(entry.get(lang)) or "(MISSING)"].append(place)
                    f.write(f"  {lang}: " + " // ".join(
                        v if len(variants) == 1 else f"{v} [{','.join(dict.fromkeys(p))}]" for v, p in variants.items()) + "\n")
    print(f"Source language {texts.source}, {len(texts.boards)} boards, {len(texts.names)} different texts, "
          f"{len(texts.entries)} places, {len(langs)} languages: {', '.join(langs)}")
    if texts.without_source:
        print(f"{texts.without_source} places have no text in the source language and are ignored.")
    print(f"Written to {out}")
    report_sparse(texts)


# ---------- fixes ----------

def read_fixes(folders, texts):
    """{language: {(ID, place or ""): text}}. Later folders win."""
    fixes, problems = defaultdict(dict), []
    for folder in folders:
        files = sorted(Path(folder).glob("*.txt"))
        if not files:
            problems.append(f"{folder}: no .txt files")
        for path in files:
            lang, here = normalize(path.stem), {}
            if not is_language_code(lang) or lang == texts.source:
                problems.append(f"{path}: the file name is not a language to translate into")
                continue
            for row, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                if not line.strip() or line.startswith("#"):
                    continue
                m = re.fullmatch(r"(\d+)(?:@([0-9LGSX,]+))?\|(.*)", line)
                if not m or not m[3].strip():
                    problems.append(f"{path}:{row}: expected ID|text or ID@PLACE,PLACE|text: {line}")
                    continue
                number = int(m[1])
                if number >= len(texts.names):
                    problems.append(f"{path}:{row}: unknown ID {number}")
                    continue
                known = {place for _, place in texts.by_id[number]}
                for place in m[2].split(",") if m[2] else [""]:
                    if place and place not in known:
                        problems.append(f"{path}:{row}: “{texts.names[number]}” is not at {place}, but at {', '.join(sorted(known))}")
                    elif here.get((number, place), m[3].strip()) != m[3].strip():
                        problems.append(f"{path}:{row}: two different texts for {number}{'@' + place if place else ''}")
                    here[number, place] = m[3].strip()
            fixes[lang].update(here)
    return fixes, problems


def tidied(source, text):
    """Without surrounding or double spaces and without a full stop that the source text doesn't have."""
    text = clean(text)
    if (len(text) > 1 and text[-1] in FULL_STOPS and not text.endswith("..") and clean(source)[-1] not in ".!?…:"
            and "." not in text[:-1]):
        text = text[:-1].rstrip()
    return text


def command_apply(args):
    texts = Texts(args.file, args.source)
    if texts.dumps() != Path(args.file).read_bytes():
        print("Note: this file is formatted differently from an AsTeRICS Grid export. Its formatting will change.")
    fixes, problems = read_fixes(args.fixes, texts)
    if problems:
        sys.exit("Nothing was written:\n" + "\n".join(problems))
    counts = defaultdict(Counter)
    for lang in sorted(set(fixes) | set(texts.languages() if args.tidy else ())):
        for entry, place in zip(texts.entries, texts.places):
            number, old = texts.id_of(entry), entry.get(lang)
            new = fixes[lang].get((number, place)) or fixes[lang].get((number, "")) or old
            how = "changed" if clean(old) else "added"
            if new == old and args.tidy and old.strip():
                new, how = tidied(entry.get(texts.source), old), "tidied"
            if new != old:
                entry.set(lang, new)
                counts[lang][how] += 1
    total = sum(counts.values(), Counter())
    for lang, count in sorted(counts.items()):
        print(f"{lang}: " + ", ".join(f"{n} {how}" for how, n in count.items()))
    print("Total: " + (", ".join(f"{n} {how}" for how, n in total.items()) or "no changes"))
    write(texts, args, total)


def write(texts, args, total):
    """Writes the file if nothing but translations changed, and keeps the original."""
    if args.dry_run or not total:
        print("Nothing was written.")
        return
    original = Path(args.file).read_bytes()
    out = Path(args.out or args.file)
    if out.exists() and out.resolve() == Path(args.file).resolve():
        backup = out.with_name(f"{out.name.removesuffix('.json').removesuffix('.grd')}_ORIGINAL{'.grd.json' if out.name.endswith('.json') else '.grd'}")
        if not backup.exists():  # the first version is the original, never replace it
            shutil.copy2(out, backup)
        print(f"Original: {backup}")
    elif out.exists() and not args.overwrite:
        sys.exit(f"{out} exists already. Use --overwrite to replace it.")
    temp = out.with_name(out.name + ".tmp")
    temp.write_bytes(texts.dumps())
    difference = compare(json.loads(original.decode("utf-8-sig")), json.loads(temp.read_bytes().decode("utf-8-sig")), texts.source)
    if difference[1]:
        temp.unlink()
        sys.exit("Nothing was written, because more than translations would change:\n" + "\n".join(difference[1][:20]))
    temp.replace(out)
    print(f"Written: {out}")


def command_remove(args):
    texts = Texts(args.file, args.source)
    langs = wanted_languages(texts, args.langs)
    texts.file.entries = []
    texts.file._collect(texts.file.data, "", "")
    total = 0
    for lang in langs:
        found = [e for e in texts.file.entries if clean(e.get(lang))]
        only = [e for e in found if set(e.languages()) <= set(langs)]
        for entry in texts.file.entries:
            if entry not in only:
                entry.remove(lang)
        total += len(found) - len(only)
        print(f"{lang}: {len(found) - len(only)} removed" + (
            f", {len(only)} kept, because the text exists in no other language" if only else ""))
    write(texts, args, total)


# ---------- reuse ----------

def command_reuse(args):
    texts, reference = Texts(args.file, args.source), Texts(args.reference, args.source)
    langs, out = wanted_languages(reference, args.langs), Path(args.out)
    if not args.langs:
        sparse = texts.sparse()
        langs = [lang for lang in langs if lang not in sparse]
    out.mkdir(parents=True, exist_ok=True)
    if any(out.glob("*.txt")):
        sys.exit(f"{out} already contains .txt files.")
    lines, ambiguous = defaultdict(list), {}
    by_text = defaultdict(list)
    for name, number in reference.ids.items():
        by_text[name.casefold()] += reference.by_id[number]
    matched = 0
    for number, name in enumerate(texts.names):
        found = by_text.get(name.casefold(), [])
        if not found or not any(texts.needs_translation(e) for e, _ in texts.by_id[number]):
            continue
        matched += 1
        for lang in langs:
            variants = defaultdict(list)
            for entry, place in found:
                if clean(entry.get(lang)):
                    variants[comparable(entry.get(lang))].append((clean(entry.get(lang)), place))
            if len(variants) > 1:
                ambiguous.setdefault(number, {})[lang] = [
                    f"{v[0][0]} [{', '.join(dict.fromkeys(reference.boards[int(p[:-1])] or p for _, p in v))}]" for v in variants.values()]
            elif variants:
                new = next(iter(variants.values()))[0][0]
                if any(comparable(e.get(lang)) != comparable(new) for e, _ in texts.by_id[number]):
                    lines[lang].append(f"{number}|{new}")
    for lang, content in lines.items():
        (out / f"{lang}.txt").write_text("\n".join(content) + "\n", encoding="utf-8")
    print(f"{matched} of {len(texts.names)} texts are also in the reference. Fixes written to {out}: "
          + ", ".join(f"{lang} {len(content)}" for lang, content in lines.items()))
    report_sparse(texts)
    if ambiguous:
        report = out / "ambiguous.md"
        with report.open("w", encoding="utf-8") as f:
            f.write("Not in the fixes, because the reference has several translations. Choose by the board.\n")
            for number, found in ambiguous.items():
                f.write(f"\n{number}|{texts.names[number]}|{','.join(dict.fromkeys(p for _, p in texts.by_id[number]))}\n")
                f.writelines(f"  {lang}: {' // '.join(v)}\n" for lang, v in found.items())
        print(f"{len(ambiguous)} texts have several translations in the reference, see {report}")


# ---------- pictograms ----------

def command_pictograms(args):
    texts, out = Texts(args.file, args.source), Path(args.out) if args.out else None
    wanted = {int(i) for i in args.ids.split(",")}
    jobs = []
    for number, grid in enumerate(texts.file.data["grids"]):
        for element in grid.get("gridElements", []):
            label = element.get("label")
            name = clean(label.get(texts.source)) if isinstance(label, dict) else ""
            if name and texts.ids.get(name) in wanted:
                jobs.append((texts.ids[name], name, number, element.get("image") or {}))

    def describe(job):
        number, name, board, image = job
        match = re.search(r"arasaac\.org/.*?/(\d+)", image.get("url") or "")
        if match:
            try:
                address = f"https://api.arasaac.org/api/pictograms/en/{match[1]}"
                with urllib.request.urlopen(address, timeout=15) as answer:
                    words = [k.get("keyword") for k in json.load(answer).get("keywords", [])]
                info = f"ARASAAC {match[1]}: {', '.join(filter(None, words)) or 'no keywords'}"
            except (OSError, ValueError) as e:
                info = f"ARASAAC {match[1]}: not available ({e})"
        elif image.get("data"):
            info = "picture in the file, use --out to save it"
            data = re.fullmatch(r"data:image/([a-z]+)[^,]*;base64,(.*)", image["data"], re.DOTALL)
            if out and data:
                out.mkdir(parents=True, exist_ok=True)
                path = out / f"{number}_board{board}.{data[1]}"
                path.write_bytes(base64.b64decode(data[2]))
                info = f"picture saved as {path}"
        else:
            info = image.get("url") or "no picture"
        return f"{number}|{name}|{board} {texts.boards[board]}|{info}"

    with ThreadPoolExecutor(6) as pool:
        for line in pool.map(describe, jobs):
            print(line)


# ---------- check ----------

def compare(a, b, source, path=()):
    """Compares two files: (number of changed translations per language, other differences)."""
    changed, other = Counter(), []

    def walk(x, y, path):
        if type(x) is not type(y):
            other.append(f"{path}: different type")
        elif isinstance(x, dict):
            name = next((p for p in reversed(path) if isinstance(p, str)), "")
            codes = _is_translation_map(name, {**x, **y})
            for key in {**x, **y}:
                if x.get(key) == y.get(key) and (key in x) == (key in y):
                    continue
                values = x.get(key, ""), y.get(key, "")
                if codes and all(v is None or isinstance(v, str) for v in values) and normalize(key) != source:
                    changed[normalize(key)] += 1
                elif key not in x or key not in y:
                    other.append(f"{'/'.join(map(str, (*path, key)))}: only in one file")
                else:
                    walk(x[key], y[key], (*path, key))
        elif isinstance(x, list):
            if path and path[-1] == "wordForms" and x != y:
                kept = [[f for f in forms if normalize(f.get("lang")) in ("", source)] for forms in (x, y)]
                if kept[0] == kept[1]:
                    changed["word forms"] += 1
                    return
            if len(x) != len(y):
                other.append(f"{'/'.join(map(str, path))}: different length")
            for number, (one, two) in enumerate(zip(x, y)):
                walk(one, two, (*path, number))
        elif x != y:
            other.append(f"{'/'.join(map(str, path))}: {str(x)[:60]} -> {str(y)[:60]}")

    walk(a, b, path)
    return changed, other


def foreign_script(lang, text):
    allowed = SCRIPTS.get(lang, ("LATIN",))
    for char in text:
        script = unicodedata.name(char, "").split(" ")[0]
        if char.isalpha() and script in {s for group in SCRIPTS.values() for s in group} and script not in allowed:
            return True
    return False


def command_check(args):
    texts = Texts(args.file, args.source)
    langs = wanted_languages(texts, args.langs)
    entries = [e for e in texts.entries if texts.needs_translation(e)]
    places = [p for e, p in zip(texts.entries, texts.places) if texts.needs_translation(e)]
    print(f"Source language {texts.source}, {len(entries)} places that need a translation")
    if not args.langs:
        report_sparse(texts)
    if args.against:
        old = json.loads(Path(args.against).read_text(encoding="utf-8-sig"))
        changed, other = compare(old, texts.file.data, texts.source)
        print(f"\nChanged translations: {sum(changed.values())} ({', '.join(f'{k} {v}' for k, v in sorted(changed.items()))})")
        print(f"Other differences: {len(other)}{' (must be 0 after apply)' if other else ''}")
        for line in other[:20]:
            print("  " + line)

    def show(title, found):
        print(f"\n{title}: {len(found)}")
        for line in found[:args.limit]:
            print("  " + line)
        if len(found) > args.limit:
            print(f"  … {len(found) - args.limit} more, use --limit")

    describe = lambda i, lang: f"{lang} {texts.id_of(entries[i])}@{places[i]} {clean(entries[i].get(texts.source))} = {clean(entries[i].get(lang))}"
    missing = {lang: [i for i, e in enumerate(entries) if not clean(e.get(lang))] for lang in langs}
    show("Missing translations", [
        f"{lang}: {len(found)}, e.g. {', '.join(dict.fromkeys(clean(entries[i].get(texts.source)) for i in found[:8]))}"
        for lang, found in missing.items() if found])
    show("Letters of another script", [describe(i, lang) for lang in langs for i, e in enumerate(entries)
                                       if foreign_script(lang, clean(e.get(lang)))])

    # different texts with the same translation on one board: often swapped, shifted or imprecise
    double = []
    for lang in langs:
        same = defaultdict(set)
        for entry, place in zip(entries, places):
            if place[-1] == "L" and clean(entry.get(lang)):
                same[place[:-1], comparable(entry.get(lang))].add(clean(entry.get(texts.source)))
        double += [f"{lang} {board} {texts.boards[int(board)]}: {' / '.join(sorted(found))} = {text}"
                   for (board, text), found in same.items() if len({f.casefold() for f in found}) > 1]
    show("Same translation for different texts on one board", double)

    # texts of one language copied into another, e.g. Arabic in Persian
    copied = []
    for one in langs:
        for two in langs:
            if one >= two or SCRIPTS.get(one, "LATIN") != SCRIPTS.get(two, "LATIN"):
                continue
            pairs = defaultdict(list)
            for entry, place in zip(entries, places):
                x, y, z = (comparable(entry.get(lang)) for lang in (one, two, texts.source))
                if place[-1] == "L" and x and y and x != z:
                    pairs[place[:-1]].append(x == y)
            copied += [f"{one} = {two} for {sum(p)} of {len(p)} labels on {board} {texts.boards[int(board)]}"
                       for board, p in pairs.items() if len(p) >= 4 and sum(p) / len(p) > 0.6]
    show("Boards that are the same in two languages", copied)

    if args.doubtful:
        show("Doubtful (rules of TranslateGrid)", [
            f"{describe(i, lang)} ({reason})" for lang in langs
            for i, reason in find_suspicious(entries, texts.source, lang).items() if not reason.startswith("Same translation")])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, function, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("file", help=".grd or .grd.json file")
        sub.add_argument("--source", default="", help="language with the reliable texts, default: main language of the file")
        sub.set_defaults(run=function)
        return sub

    sub = command("dump", command_dump, "Writes boards and translations to text files for reading.")
    sub.add_argument("--out", required=True, help="folder for the text files")
    sub.add_argument("--langs", help="e.g. fr,es (default: all in the file, except barely translated ones)")
    sub.add_argument("--per-file", type=int, default=5, help="languages per text file")
    sub = command("pictograms", command_pictograms, "Shows what the pictures of ambiguous texts mean (asks api.arasaac.org).")
    sub.add_argument("--ids", required=True, help="IDs from dump, e.g. 12,85")
    sub.add_argument("--out", help="folder for pictures that are stored in the file")
    sub = command("reuse", command_reuse, "Creates fixes from another, already corrected file with the same source texts.")
    sub.add_argument("reference", help="corrected file")
    sub.add_argument("--out", required=True, help="empty folder for the fixes")
    sub.add_argument("--langs")
    sub = command("apply", command_apply, "Writes the fixes into the file. Keeps a copy of the original.")
    sub.add_argument("fixes", nargs="+", help="folders with <language>.txt files, later folders win")
    sub.add_argument("--out", help="write a new file instead of changing this one")
    sub.add_argument("--overwrite", action="store_true", help="allow replacing the --out file")
    sub.add_argument("--tidy", action="store_true", help="also remove stray spaces and full stops")
    sub.add_argument("--dry-run", action="store_true")
    sub = command("remove", command_remove, "Removes languages from the file. Keeps a copy of the original.")
    sub.add_argument("--langs", required=True, help="e.g. cs,he")
    sub.add_argument("--out", help="write a new file instead of changing this one")
    sub.add_argument("--overwrite", action="store_true", help="allow replacing the --out file")
    sub.add_argument("--dry-run", action="store_true")
    sub = command("check", command_check, "Looks for missing and doubtful translations, and compares with the original.")
    sub.add_argument("--against", help="original file: shows whether only translations were changed")
    sub.add_argument("--langs")
    sub.add_argument("--doubtful", action="store_true", help="also apply the rules of TranslateGrid (many false alarms)")
    sub.add_argument("--limit", type=int, default=40, help="lines per check")
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
