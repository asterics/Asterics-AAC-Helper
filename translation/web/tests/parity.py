"""Does the same as parity.test.ts with the Python code of the desktop app. Input and output: JSON."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gridtranslate import providers  # noqa: E402
from gridtranslate.checks import find_suspicious, is_letter, split_letter  # noqa: E402
from gridtranslate.gridfile import GridFile, choose_source  # noqa: E402
from gridtranslate.languages import LANGUAGE_NAMES, canonical, is_language_code, language_label  # noqa: E402

job = json.load(sys.stdin)
out = {"files": [], "names": LANGUAGE_NAMES}
for path in job["files"]:
    f = GridFile(path)
    source = f.best_source()
    result = {"coverage": list(f.coverage().items()), "source": source, "count": len(f.entries), "grids": f.grid_count,
              "texts": [[e.kind, e.grid, *choose_source(e, source)] for e in f.entries],
              "checks": {lang: sorted(map(list, find_suspicious(f.entries, source, lang).items())) for lang in f.coverage()}}
    for i, e in enumerate(f.entries):
        e.set("fr", f"é {i % 50} “x” / \\")
    result["checksNew"] = sorted(map(list, find_suspicious(f.entries, source, "fr").items()))
    result["lost"] = f.entries_lost_by_removing(["en", "sq"])
    f.remove_languages(["en"])
    with tempfile.TemporaryDirectory() as folder:
        f.save(Path(folder) / "x")
        result["saved"] = (Path(folder) / "x").read_bytes().decode("utf-8")
    out["files"].append(result)
out["format"] = [providers.match_format(s, r) for s, r in job["pairs"]]
out["unusable"] = [providers.is_unusable(s, r) for s, r in job["pairs"]]
out["short"] = [providers.is_short_label(t) for t in job["texts"]]
out["lower"] = [providers.lowercase_label(t) for t in job["texts"]]
out["letters"] = [[is_letter(t, lang), list(split_letter(t, lang) or [])] for t in job["texts"] for lang in ("de", "en")]
out["codes"] = [[canonical(c), is_language_code(c), language_label(c)] for c in job["codes"]]
sys.stdout.reconfigure(encoding="utf-8")
json.dump(out, sys.stdout)
