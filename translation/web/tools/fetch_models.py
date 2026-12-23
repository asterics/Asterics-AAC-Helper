"""Copies translation models of Mozilla into public/models, from where the app offers them for download.

    python tools/fetch_models.py de sq es     languages to add, each for both directions if available
    python tools/fetch_models.py --published  the languages in languages.txt, as on the published website
    python tools/fetch_models.py --all        all languages, about 2 GB: only for your own server
    python tools/fetch_models.py              updates the languages that are already there
    python tools/fetch_models.py --list       shows all languages with their size

The models are the ones of Firefox (licence: MPL-2.0). Web pages can't load them from Mozilla directly,
so they have to be published together with the app.
"""
import gzip
import hashlib
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WEB.parent))
from gridtranslate.languages import LANGUAGE_NAMES, canonical, language_label  # noqa: E402

REGISTRY = "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/db/models.json"
TARGET = WEB / "public" / "models"
LIMIT = 950e6  # bytes
FILE_TYPES = {"model": "model", "lexicalShortlist": "lex", "vocab": "vocab", "srcVocab": "srcvocab",
              "trgVocab": "trgvocab"}


def fetch(url, method="GET"):
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "TranslateGrid"})
    return urllib.request.urlopen(request, timeout=120)


def model_size(m):
    return m["files"]["model"]["uncompressedSize"]


def released_models():
    with fetch(REGISTRY) as response:
        registry = json.load(response)
    found = {}
    for candidates in registry["models"].values():
        for m in candidates:
            if m.get("releaseStatus") in ("Release", "Release Desktop"):
                key = canonical(m["sourceLanguage"]), canonical(m["targetLanguage"])
                # of several released models the larger one is newer and better
                if key not in found or model_size(m) > model_size(found[key]):
                    found[key] = m
    return registry["baseUrl"], found


def download(base_url, key, m):
    """Returns the entry for index.json. Files that are already there are not loaded again."""
    folder = TARGET / f"{key[0]}-{key[1]}"
    folder.mkdir(parents=True, exist_ok=True)
    version = m["files"]["model"]["uncompressedHash"][:16]
    files = {}
    for kind, info in m["files"].items():
        if kind not in FILE_TYPES:
            sys.exit(f"Unknown file type: {kind}")
        # not named .gz, because some web servers would tell the browser to unpack it on the way
        target = folder / f"{FILE_TYPES[kind]}-{version}.bin"
        if not target.exists():
            with fetch(f"{base_url}/{info['path']}") as response:
                data = response.read()
            gzip.decompress(data)  # fails if damaged
            temp = target.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.replace(target)
        data = target.read_bytes()
        unpacked = gzip.decompress(data)
        if info.get("uncompressedHash") not in (None, hashlib.sha256(unpacked).hexdigest()):
            target.unlink()
            sys.exit(f"{target.name} is damaged, please try again.")
        files[FILE_TYPES[kind]] = {
            "path": target.relative_to(TARGET).as_posix(), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "unpackedSize": len(unpacked), "name": info["path"].rsplit("/", 1)[-1].removesuffix(".gz"),
        }
    for old in folder.iterdir():
        if old.name not in {Path(f["path"]).name for f in files.values()}:
            old.unlink()
    return {"source": key[0], "target": key[1], "version": version, "files": files}


def main():
    base_url, released = released_models()
    if sys.argv[1:] == ["--list"]:
        for code in sorted({c for key in released for c in key} - {"en"}, key=language_label):
            size = sum(info.get("uncompressedSize", 0) for key, m in released.items() if code in key for info in m["files"].values())
            ways = " (only from English)" if (code, "en") not in released else " (only into English)" if ("en", code) not in released else ""
            print(f"{language_label(code)}{ways}: about {size * 0.75 / 1e6:.0f} MB")
        return
    index = TARGET / "index.json"
    present = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
    codes = sys.argv[1:]
    if codes == ["--published"]:
        lines = (WEB / "languages.txt").read_text(encoding="utf-8").splitlines()
        codes = " ".join(line for line in lines if not line.startswith("#")).split()
    elif codes == ["--all"]:
        codes = [c for key in released for c in key if c in LANGUAGE_NAMES]
    wanted = {canonical(code) for code in codes} - {"en"}
    unknown = wanted - {c for key in released for c in key}
    if unknown:
        sys.exit(f"There are no models for: {', '.join(sorted(unknown))}. See --list.")
    wanted |= {c for m in present for c in (m["source"], m["target"])} - {"en"}
    if not wanted:
        sys.exit(__doc__)
    keys = sorted(key for key in released if wanted & set(key))
    with ThreadPoolExecutor(4) as pool:
        result = list(pool.map(lambda key: download(base_url, key, released[key]), keys))
    index.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    size = sum(f["size"] for m in result for f in m["files"].values())
    print(f"{len(result)} models for {', '.join(sorted(wanted))}: {size / 1e6:.0f} MB in {TARGET}")
    if size > LIMIT:
        print("Warning: this is too much for GitHub Pages, which allows 1 GB.")
        if sys.argv[1:] == ["--published"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
