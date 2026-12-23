# TranslateGrid for the browser

**Open the app: <https://asterics.github.io/Asterics-AAC-Helper/>**

A web version of [TranslateGrid](../README.md): it translates AsTeRICS Grid backup files (`.grd`) in the browser, without
installation. The translation runs offline on the user's device, no text is sent to a server.

It has the functions of the desktop app for offline translation: choosing languages, translating, filtering, correcting,
removing languages and managing models. The layout adapts to computers, tablets and phones, in light and dark mode. Other
translation services are only available in the desktop app. It can be installed as an app and then also starts without
internet. Tested in Chromium and Firefox on Linux, not yet in Safari and on real tablets.

## Running it on your own computer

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

The offline start only works in the built version: `npm run build`, then `npm run preview`.

## Installing the app

- **Chrome, Edge:** click *Install app* at the top. On computers, `.grd` files can then be opened with the app directly.
- **iPhone, iPad:** in Safari, open the Share menu and choose *Add to Home Screen*. The installed app has its own storage,
  so download the models there.
- **Firefox on computers:** can't install apps, but the page also opens without internet once it was visited.

After an update of the website the app offers to reload. Until then the old version stays complete.

## Publishing

`.github/workflows/translategrid-web.yml` tests every pull request and publishes the `main` branch at
<https://asterics.github.io/Asterics-AAC-Helper/>. This needs one setting in the repository: *Settings → Pages → Source: GitHub Actions*.

To publish the app on another web server, run `python tools/fetch_models.py --published` and `npm run build`, and copy the
content of `dist`. The server must use `https://`.

### Offering more languages

Users download only the languages they need, whenever they need them. But they can only choose from the languages that are
published with the app:

1. See what is available and how large it is: `python tools/fetch_models.py --list`
2. Add the language code to [languages.txt](languages.txt), e.g. `el` for Greek.
3. Try it on your computer: `python tools/fetch_models.py --published`, then `npm run dev`. The script shows the total size.
4. Merge the change into `main`. The website is published again, and the app offers the new language the next time it is
   opened with internet. Nobody has to install the app again.

The current 17 languages need 730 MB. GitHub Pages allows 1 GB for the whole website, so there is room for about five more;
the script stops the publishing at 950 MB. GitHub also has a limit of about 100 GB of downloads per month, which is enough
for about 2000 users who download two or three languages. Beyond that, or for all languages (about 2 GB), use your own
server for the models.

### Hosting the models on your own server

The app can stay on GitHub Pages, only the models move:

1. Get the models: `python tools/fetch_models.py --all`, or with a list of codes instead of `--all`.
2. Copy the content of `public/models` to a folder of your server, e.g. `https://example.org/models/`. It contains
   `index.json` and a folder for each direction, such as `de-en`.
3. Allow access from other websites for this folder, with the header `Access-Control-Allow-Origin: *`.
   - Apache (`.htaccess`, needs `mod_headers`): `Header set Access-Control-Allow-Origin "*"`
   - nginx (in the `location` block): `add_header Access-Control-Allow-Origin "*";`
4. Test it before changing the app: open the app with `?models=https://example.org/models/` at the end of its address.
5. In the repository, create the variable `MODELS_URL` with this address: *Settings → Secrets and variables → Actions →
   Variables*. Then run the workflow *TranslateGrid web* again. The models are no longer published on GitHub Pages, and
   `languages.txt` is not used any more.

If you build the app yourself, delete `public/models` first and set the address with
`VITE_MODELS=https://example.org/models/ npm run build`.

To add a language later, run `fetch_models.py` with its code and copy the folder again; the app needs no change. Without a
code, the script updates the present languages to Mozilla's newest models. Copy `index.json` last, so that it never lists
files that are still missing. Models that users already have keep working in any case.

## How it works

- **Engine and models:** Bergamot, the engine of Firefox's offline translation, with Mozilla's models. All languages are
  translated via English. A language pair such as German → Albanian needs about 40 MB of downloads.
- **Hosting:** Mozilla's servers don't serve the models to other web pages, so they are published with the app or on your own
  server. The app offers exactly the languages in the `index.json` there. `public/models` is not part of the repository.
- **Storage:** models are downloaded on request, checked with a checksum and kept in the private storage of the browser.
  The browser may delete them if storage gets low; the app asks it not to.
- **Automatic saving:** unsaved work is kept in the browser every two seconds. If the page was closed before saving, the
  start page offers to continue or delete it. It is deleted as soon as the work is saved as a file. On shared devices,
  save or delete the work at the end, because others can open it in the same browser.
- **Label rules:** the same as in the desktop app. Short labels are translated into English with a more thorough search.
- **Address:** the page needs `https://` or `localhost`, otherwise browsers block the storage.

| Folder | Content |
|---|---|
| `src/core` | files, languages, label rules and checks; no browser functions |
| `src/engine` | worker with the engine, download and storage of the models |
| `src/engine/vendor` | the engine by Mozilla (MPL-2.0) |
| `src/core/project.ts` | the opened file: jobs, status of each translation |
| `src/pwa`, `public` | offline start, updates, installing, icons |
| `src/ui`, `index.html` | user interface, without a framework |
| `tests` | tests for Node.js |

Changes to the label rules, languages or file handling must be made here and in `gridtranslate`; `npm test` finds
differences. To compare your own files as well, set `GRD_FILES=/path/a.grd;/path/b.grd`.
