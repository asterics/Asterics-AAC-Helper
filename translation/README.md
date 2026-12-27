# TranslateGrid

TranslateGrid translates communication grids of [AsTeRICS Grid](https://grid.asterics.eu) into other languages.
It opens a backup file (`.grd`), fills in missing translations and saves the result as a new file.

By default it uses the open language models of LibreTranslate. They work offline, are free, and your texts never
leave your computer.

**Without installation:** open the web version at **<https://asterics.github.io/Asterics-AAC-Helper/>**. It runs in the browser,
translates offline with 17 languages besides English, and also keeps your texts on your device. See [web](web/README.md) for
details. The desktop app described here offers more languages and translation services.

## Installation

You need [Python](https://www.python.org/downloads/) 3.10 or newer, about 0.5 GB of disk space and about
100 to 400 MB more for each language.

Run this once in the `translation` folder:

```bash
python install.py
```

The script installs everything into its own folder (`.venv-…`) and does not change your other Python packages.
On some systems the command is `python3` instead of `python`. On Linux the script may ask to install the system
package `libxcb-cursor0`, which is needed to open the window.

- **Update:** run `install.py` again.
- **Uninstall:** delete the `.venv-…` folder. Remove the language models in the app first (*Settings → Language models*).

## Start

```bash
python translateGrid.py
```

You can also add a file name to open it directly: `python translateGrid.py my-backup.grd`

## Translating a grid

1. In AsTeRICS Grid, save a backup of your grids to a file.
2. In TranslateGrid, click **Open grid file…** or drop the file into the window.
3. Choose the language to **translate from**. Use the one whose texts are most reliable.
4. Tick the languages to **translate into**. With **Add a language…** you can add new ones.
5. If a language model is missing, click **Download and install**. This needs an internet connection once.
6. Click **Translate**. You can stop at any time, finished translations are kept.
7. Check the result in the table and double-click a translation to correct it.
8. Click **Save as…** and restore the new file in AsTeRICS Grid. Your original file is only changed if you choose
   to overwrite it.

**Please let someone who speaks the language check the result.** Labels often consist of a single word, and without
context automatic translations are often wrong.

For large or important grids, [Claude Code can review the translations in the context of the boards](../.claude/skills/improve-grid-translations/README.md) (needs a Claude account, texts are sent to Anthropic).

### Finding mistakes

| Filter | Shows |
|---|---|
| Missing | texts without a translation |
| New or changed | what was translated or edited since opening the file |
| Failed | texts for which the service found no usable translation |
| Please check | doubtful translations: changed letters, missing numbers or brackets, repeated words, texts that stayed the same or English, or the same translation for clearly different texts |

Single letters (“A”, “b”) are never translated. Select a row to see why it should be checked. The filter can't find every mistake. It also works for languages that
were already in the file, for example labels that were copied but never translated.

### More functions

- **Replace existing translations** translates texts again that already have a translation.
- **Translate selected again** does this only for the selected rows.
- **Remove languages from file…** removes the languages you tick, and warns you if texts would be lost.

## Translation services

Choose the service on the main page or under *Settings → Translation service*, where you can also enter API keys, test
the connection and see all supported languages.

| Service | Cost | Texts are sent to | Notes |
|---|---|---|---|
| **LibreTranslate** (default) | free | nobody, works offline | about 50 languages |
| LibreTranslate server | depends on the server | the server | for a server of your own or a public one |
| Google Translate | free | Google | unofficial access that Google may block at any time |
| DeepL | free or paid plan, API key | DeepL | high quality for the larger European languages |
| OpenAI | paid, API key | OpenAI | also works with compatible services at another address |
| NLLB-200 (Meta) | free | nobody, works offline | about 200 languages, also rare ones; non-commercial use only |

API keys are only stored if you tick *Remember the key*. They are then saved unencrypted in your user folder.
Instead, you can set the environment variable `DEEPL_API_KEY`, `OPENAI_API_KEY` or `LIBRETRANSLATE_API_KEY`.

## Language models

Under *Settings → Language models* you can install and remove languages for LibreTranslate. All languages are translated
via English, so German → Albanian needs the models for German and Albanian. The models are shared with other programs
that use Argos Translate, such as a LibreTranslate server on the same computer.

## NLLB-200

NLLB-200 (“No Language Left Behind”) by Meta translates directly between about 200 languages. Its model is downloaded
once, under *Settings → Translation service → NLLB-200*, or with *Download and install* on the main page:

| Model | Download | Memory needed | Speed (one text) |
|---|---|---|---|
| Standard (1.3B), recommended | 1.4 GB | about 2.5 GB | about 0.2 s (a grid of 940 texts: 1.5 min) |
| Large (3.3B) | 3.4 GB | about 6 GB | about 0.5 s (a grid of 940 texts: 4 min) |

Good to know:

- The licence of the model (CC-BY-NC 4.0) allows only **non-commercial** use.
- NLLB was trained on sentences. For single words it sometimes invents a phrase (“Apfel” → “Fruit and nuts”); the app
  detects most of these cases and translates the word again. It also likes to add articles (“Garten” → “el jardín”).
  The large model is not generally better: in a test with 40 German labels it was better for some
  (“Saft” → “Lëng”) and worse for others (“Igel” → “Freshwater fish”).
  As with every service: let a speaker check the result.
- The models are the CTranslate2 versions of the OpenNMT project, stored in `~/.local/share/translategrid/nllb`
  (Windows: `%LOCALAPPDATA%\translategrid\nllb`). Downloads are checked with checksums.

## For developers

| File | Content |
|---|---|
| `translateGrid.py`, `install.py` | start and installation |
| `gridtranslate/gridfile.py` | reading and writing `.grd` files |
| `gridtranslate/checks.py` | single letters, finding doubtful translations |
| `gridtranslate/providers.py` | translation services |
| `gridtranslate/models.py` | LibreTranslate language models |
| `gridtranslate/nllb.py` | NLLB-200 model: download and translation |
| `gridtranslate/languages.py` | language names and supported languages |
| `gridtranslate/app.py`, `settings_page.py` | user interface |

Run the tests in the `translation` folder with `python -m unittest` (no internet or language models needed).
