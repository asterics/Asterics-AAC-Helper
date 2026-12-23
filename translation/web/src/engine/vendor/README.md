# Bergamot translation engine

Files by Mozilla, the engine behind the offline translation of Firefox. Licence: MPL-2.0.

| File | Source |
|---|---|
| `bergamot-translator.js` | `mozilla-firefox/firefox`, commit `48d55cf7ec80093903e2ef7f58b61a84a22ef716`, `toolkit/components/translations/bergamot-translator/` |
| `bergamot-translator.wasm.bin` | Firefox Remote Settings, collection `translations-wasm-v2`, version 4.0 (engine v0.6.0), recompressed with gzip |

The source code is in [mozilla/translations](https://github.com/mozilla/translations) (folder `inference`).
Two lines of the loader are changed, so that it works as a JavaScript module: `global_object = globalThis` and the
`export` at the end. Always update both files together.
