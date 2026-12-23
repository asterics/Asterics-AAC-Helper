# TranslateGrid for the browser (in development)

A web version of [TranslateGrid](../README.md): it translates AsTeRICS Grid backup files (`.grd`) in the browser, without
installation. The translation runs offline on the user's device, no text is sent to a server.

It has the functions of the desktop app for offline translation: choosing languages, translating, filtering, correcting,
removing languages and managing models. It works on computers, tablets and phones, in light and dark mode. Other
translation services are only available in the desktop app. Still missing: installing it as an app (PWA), so that the page
itself also opens without internet.

## Start

Needs [Node.js](https://nodejs.org) 24 or newer, and Python 3.10 or newer for the models.

```bash
npm install
python tools/fetch_models.py de sq
npm run dev
```

`fetch_models.py` copies the models of the given languages (about 25–50 MB each) into `public/models`. With `--list` it
shows all languages, without arguments it updates the present ones.

| Command | Purpose |
|---|---|
| `npm run dev` | the app with automatic reload |
| `npm test` | tests, including a comparison with the desktop app |
| `npm run build` | static website in `dist`, works in any folder of a web server |
| `npm run preview` | shows the result of the build |

## How it works

- **Engine and models:** Bergamot, the engine of Firefox's offline translation, with Mozilla's models. All languages are
  translated via English. A language pair such as German → Albanian needs about 40 MB of downloads.
- **Hosting:** Mozilla's servers don't serve the models to other web pages, so they have to be published together with the
  app. The app offers exactly the languages in `public/models/index.json`. The folder is not part of the repository.
- **Storage:** models are downloaded on request, checked with a checksum and kept in the private storage of the browser.
  The browser may delete them if storage gets low; the app asks it not to.
- **Label rules:** the same as in the desktop app. Short labels are translated into English with a more thorough search.
- **Address:** the page needs `https://` or `localhost`, otherwise browsers block the storage.

| Folder | Content |
|---|---|
| `src/core` | files, languages, label rules and checks; no browser functions |
| `src/engine` | worker with the engine, download and storage of the models |
| `src/engine/vendor` | the engine by Mozilla (MPL-2.0) |
| `src/core/project.ts` | the opened file: jobs, status of each translation |
| `src/ui`, `index.html` | user interface, without a framework |
| `tests` | tests for Node.js |

Changes to the label rules, languages or file handling must be made here and in `gridtranslate`; `npm test` finds
differences. To compare your own files as well, set `GRD_FILES=/path/a.grd;/path/b.grd`.
