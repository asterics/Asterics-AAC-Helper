"""NLLB-200 ("No Language Left Behind") by Meta: download, remove and use the model.

The models are the versions converted for CTranslate2 by the OpenNMT project, the makers of CTranslate2
(int8, runs on the CPU). The text is split into tokens with Meta's original SentencePiece model.
CTranslate2 and SentencePiece are already installed for LibreTranslate, no further package is needed.
Licence of the models: CC-BY-NC 4.0 (non-commercial use only).
"""
import gc
import hashlib
import os
import re
import shutil
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .languages import NLLB_LANGUAGES, canonical, language_name
from .models import Cancelled, ModelError

_HF = "https://huggingface.co"
_TOKENIZER = (f"{_HF}/facebook/nllb-200-distilled-600M/resolve/f8d333a098d19b4fd9a8b18f94170487ad3f821d/"
              "sentencepiece.bpe.model", 4852054, "14bb8dfb35c0ffdea7bc01e56cea38b9e3d5efcdcb9c251d6b40538e1aab555a")


@dataclass(frozen=True)
class Variant:
    id: str
    name: str
    folder: str
    repo: str  # Hugging Face repository and revision
    model_size: int
    model_sha256: str
    memory_gb: int  # about this much free memory is needed while translating
    note: str

    @property
    def download_size(self):
        return self.model_size + 5921176 + 1071 + _TOKENIZER[1]

    def describe(self):
        return f"{self.name} – {self.download_size / 1e9:.1f} GB download, needs about {self.memory_gb} GB memory. {self.note}"


VARIANTS = {
    v.id: v for v in (
        Variant("1.3B", "Standard (1.3B)", "nllb-200-distilled-1.3B",
                "OpenNMT/nllb-200-distilled-1.3B-ct2-int8/resolve/70f572adafa4794890ce7826156a4209717855af",
                1377755738, "89dc4b9eb7f4dcd3ff36023c9b1c55fcecb47ddc0df97ab31b068ef9cf194940", 3,
                "Recommended."),
        Variant("3.3B", "Large (3.3B)", "nllb-200-3.3B",
                "OpenNMT/nllb-200-3.3B-ct2-int8/resolve/28d998cc8548ad62f4f98cf8860928c3af99b97b",
                3356047962, "b7540c4e19aa2a5079c89241ffccb49711705ca8b1d255cea00c3216dc7d5165", 6,
                "Better for some texts, worse for others, and about three times slower."),
    )
}
DEFAULT = "1.3B"


def data_dir():
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "translategrid" / "nllb"


def variant(variant_id):
    return VARIANTS.get(variant_id) or VARIANTS[DEFAULT]


def model_dir(variant_id):
    return data_dir() / variant(variant_id).folder


def is_installed(variant_id):
    folder = model_dir(variant_id)
    return all((folder / name).is_file() for name in ("model.bin", "config.json", "shared_vocabulary.json",
                                                         "sentencepiece.bpe.model"))


def to_flores(code):
    """FLORES-200 code of a grid language, e.g. "de" -> "deu_Latn"."""
    return NLLB_LANGUAGES.get(canonical(code))


def _download(url, target, size, sha256, progress, is_cancelled):
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "TranslateGrid"})
        with urllib.request.urlopen(request, timeout=30) as response, part.open("wb") as out:
            done = 0
            while chunk := response.read(1024 * 1024):
                if is_cancelled():
                    raise Cancelled()
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress(done)
        if done != size:
            raise ModelError(f"The download of {target.name} is incomplete.")
        if sha256 and digest.hexdigest() != sha256:
            raise ModelError(f"The download of {target.name} is damaged (wrong checksum).")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def install(variant_id, progress=lambda percent: None, is_cancelled=lambda: False):
    """Downloads the model into the data folder. Files that are already there are kept."""
    v = variant(variant_id)
    folder = model_dir(v.id)
    folder.mkdir(parents=True, exist_ok=True)
    files = [
        ("model.bin", f"{_HF}/{v.repo}/model.bin", v.model_size, v.model_sha256),
        ("config.json", f"{_HF}/{v.repo}/config.json", 1071, ""),
        ("shared_vocabulary.json", f"{_HF}/{v.repo}/shared_vocabulary.json", 5921176, ""),
        ("sentencepiece.bpe.model", *_TOKENIZER),
    ]
    total, finished = v.download_size, 0
    for name, url, size, sha256 in files:
        target = folder / name
        if not (target.is_file() and target.stat().st_size == size):
            try:
                _download(url, target, size, sha256, lambda done: progress(int(100 * (finished + done) / total)),
                          is_cancelled)
            except (Cancelled, ModelError):
                if not any(folder.iterdir()):
                    folder.rmdir()
                raise
            except Exception as e:
                raise ModelError(f"The NLLB model could not be downloaded: {e}") from e
        finished += size
    progress(100)


def uninstall(variant_id):
    release()
    shutil.rmtree(model_dir(variant_id), ignore_errors=True)


# ---------- translating ----------

_lock = threading.Lock()
_loaded = {}  # variant id -> (translator, tokenizer)


def release():
    with _lock:
        _loaded.clear()
    gc.collect()


def _load(variant_id):
    if variant_id not in _loaded:
        import ctranslate2
        import sentencepiece

        if not is_installed(variant_id):
            raise ModelError("The NLLB model is not installed. Install it in the settings.")
        _loaded.clear()  # only one model in memory
        folder = str(model_dir(variant_id))
        translator = ctranslate2.Translator(folder, device="cpu", compute_type="int8",
                                            intra_threads=min(8, os.cpu_count() or 4))
        tokenizer = sentencepiece.SentencePieceProcessor(model_file=os.path.join(folder, "sentencepiece.bpe.model"))
        _loaded[variant_id] = translator, tokenizer
    return _loaded[variant_id]


# the word in quotes at the start of the answer, also in '"Mandarin" means ...'
_QUOTED = re.compile(r'^\W*["“„«»‘’\'](.+?)["”“«»‘’\'](?:\W|$)')
_QUOTES = ' "“”„«»‘’\''


def _run(text, src, tgt, variant_id, hypotheses=1):
    with _lock:
        translator, tokenizer = _load(variant(variant_id).id)
        tokens = [src, *tokenizer.encode(text, out_type=str), "</s>"]
        result = translator.translate_batch([tokens], target_prefix=[[tgt]], beam_size=max(4, hypotheses),
                                            num_hypotheses=hypotheses, max_decoding_length=max(32, 3 * len(tokens)))
        return [tokenizer.decode(words[1:] if words and words[0] == tgt else words)
                for words in result[0].hypotheses]


def translate_text(text, source, target, variant_id=DEFAULT):
    """Translates one text. NLLB was trained on sentences: for single words it sometimes invents a phrase
    ("Apfel" -> "Fruit and nuts"). If the result is much longer than the text, the text is translated again
    in quotes, which mostly gives the plain word."""
    src, tgt = to_flores(source), to_flores(target)
    for code, flores in ((source, src), (target, tgt)):
        if not flores:
            raise ModelError(f"NLLB-200 does not support {language_name(code)}.")
    result = _first_line(text, _run(text, src, tgt, variant_id)[0])
    words = len(text.split())
    if words <= 2 and len(result.split()) > words + 1:
        candidates = _run(f'"{text.strip()}"', src, tgt, variant_id, hypotheses=5)
        quoted = [m.group(1) for m in (_QUOTED.match(c.strip()) for c in candidates) if m]
        # a word in quotes is the best answer, otherwise any short one
        unquoted = [c for c in candidates if not any(q in c for q in '"“”„«»')]
        for candidate in [*quoted, *unquoted]:
            plain = candidate.strip(_QUOTES)
            if plain and len(plain.split()) <= words + 1:
                return plain
    return result


def _first_line(text, result):
    """NLLB sometimes answers with a dialogue, e.g. "- How are you? - Good." for "Wie geht es dir?"."""
    stripped = result.strip()
    if stripped.startswith("- ") and not text.lstrip().startswith("-"):
        parts = [p.strip() for p in stripped.split(" - ") if p.strip(" -")]
        return parts[0].lstrip("- ").strip() if parts else stripped
    return result
