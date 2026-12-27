# Improve grid translations

Helps to review, correct and complete the translations in AsTeRICS Grid files (`.grd`, `.grd.json`). It consists of two parts:

- **The skill** ([SKILL.md](SKILL.md)): instructions for [Claude Code](https://claude.com/claude-code). Claude reads every text
  together with its board and corrects the translations.
- **The script** ([scripts/grid_texts.py](scripts/grid_texts.py)): lists, applies and checks translations. Claude uses it, but
  it also works without Claude. It does not translate anything itself.

For a quick automatic translation, or to correct single texts in a table, use [TranslateGrid](../../../translation/README.md).

## Using the skill

You need Claude Code, Python 3.10 or newer and a copy of this repository. Nothing else has to be installed.

1. Start Claude Code in the folder of this repository.
2. Say what you need, with the path of the file. Claude finds the skill by itself, or type `/improve-grid-translations` first:
   - *Improve the translations in /path/to/clinic.grd. The German texts are correct.*
   - *Check only the French and Turkish translations in /path/to/clinic.grd.*
   - *Add Czech to /path/to/clinic.grd.*
3. Answer the questions. For example, Claude asks if a language has only a few translations, because these often come from
   copied cells: should it be removed or completed?
4. Read the summary, and have native speakers check at least the critical texts (yes/no, pain, allergies, medication …).
   [TranslateGrid](https://asterics.github.io/Asterics-AAC-Helper/) is useful for that.
5. Import the file into AsTeRICS Grid and look at some boards.

The file is changed directly. The first version is kept next to it with `_ORIGINAL` in its name.

**Privacy:** Claude Code sends the texts it reads to Anthropic. Remove personal texts from the file first if they should not
leave your computer.

## Using the script

Work in the folder with your grid file, outside this repository. The examples are for Linux and macOS. The first line saves
the path of the script, so that the commands stay short; adjust it to the place of your copy:

```bash
GRID=~/Asterics-AAC-Helper/.claude/skills/improve-grid-translations/scripts/grid_texts.py
python3 "$GRID" --help
```

On Windows, write `python` instead of `python3` and the full path of the script instead of `"$GRID"`.

| Command | Purpose |
|---|---|
| `dump` | writes all boards and translations to text files |
| `pictograms` | shows what the pictures of certain texts mean |
| `reuse` | creates corrections from another, already corrected file |
| `apply` | writes corrections into the file |
| `remove` | removes languages |
| `check` | finds missing and doubtful translations, compares two versions |

`python3 "$GRID" apply --help` shows all options of a command. The most important ones:

| Option | Meaning |
|---|---|
| `--source de` | language with the correct texts; without it, the main language of the file |
| `--langs fr,es` | only these languages |
| `--out FILE` | for `apply` and `remove`: write a new file instead of changing the old one |
| `--dry-run` | for `apply` and `remove`: only show what would change |

### Example: correcting translations by hand

**1. List the texts**

```bash
python3 "$GRID" dump clinic.grd --out work/dump
```

`boards.txt` shows the labels of each board. The `dump_….txt` files show each text with its translations:

```
138|gut|8L,30L,32L
  en: fine [8L] // Good [30L,32L]
  fr: bien
```

`138` is the ID of the text. `8L,30L,32L` are its places: the number of the board and the kind of text (`L` label, `G` name
of the board, `S` spoken text, `X` other). Here, English has different translations on different boards.

**2. Write the corrections** into one file per language, named after the language code, e.g. `work/fixes/en.txt`:

```
# ID|translation for all places
138|good
# ID@places|translation only for these places
138@8L|fine
```

**3. Try and apply them**

```bash
python3 "$GRID" apply clinic.grd work/fixes --dry-run
python3 "$GRID" apply clinic.grd work/fixes
```

With `--tidy`, stray spaces and full stops are removed as well. If a line contains a mistake, e.g. an unknown ID, nothing is
written.

**4. Check the result**

```bash
python3 "$GRID" check clinic.grd --against clinic_ORIGINAL.grd
```

`Other differences` must be 0: then only translations were changed. The other lists are hints, not every line is a mistake.

### More examples

```bash
# What do the pictures of the texts 138 and 140 show?
python3 "$GRID" pictograms clinic.grd --ids 138,140 --out work/pictures

# Take over translations from a corrected file with the same source texts, then apply them
python3 "$GRID" reuse clinic.grd corrected.grd --out work/reused
python3 "$GRID" apply clinic.grd work/reused

# Remove Czech and Hebrew
python3 "$GRID" remove clinic.grd --langs cs,he
```

- `reuse` lists texts with several possible translations in `ambiguous.md`. They have to be decided by hand.
- `pictograms` asks api.arasaac.org for the meaning of pictogram numbers. All other commands work offline.
- IDs are valid only for the file they were listed from, and only as long as its source texts stay the same.

## Safety

- Texts of the source language, pictures, IDs and the structure of the boards are never changed. `apply` and `remove` compare
  the result with the original before saving, and write nothing if anything else differs.
- `remove` keeps texts that exist in no other language.
- Languages with less than 25 % of the texts are reported as `ASK THE USER` and left out, unless they are named with `--langs`.
- Don't add `.grd` files of users to this repository, they can contain personal texts and photos.

## Changing it

The script uses the file handling and checks in `translation/gridtranslate`, so it needs the whole repository, and changes
there can affect it. It has no automated tests yet: try changes on a copy of a file, and compare with `check --against`.
