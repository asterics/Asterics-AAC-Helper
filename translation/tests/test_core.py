"""Tests without internet, language models or window. Run in the translation folder: python -m unittest"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gridtranslate import nllb, providers
from gridtranslate.checks import find_suspicious, is_letter, split_letter
from gridtranslate.gridfile import GridFile, choose_source
from gridtranslate.languages import GOOGLE_LANGUAGES, NLLB_LANGUAGES, LANGUAGE_NAMES, canonical, is_language_code
from gridtranslate.settings import Settings

SAMPLE = {
    "grids": [{
        "id": "g1", "label": {"de": "Start", "en": "Home"},
        "gridElements": [
            {"label": {"de": "Igel", "en": "Hedgehog"}, "pronunciation": {}, "image": {"id": "x"}, "wordForms": []},
            {"label": {"de": "Apfel"}, "wordForms": [
                {"lang": "de", "tags": ["PLURAL"], "value": "Äpfel", "pronunciation": "epfl"}, {"value": "neutral"}]},
            {"label": {"en": "Only English"}, "actions": [{"speakText": {"de": "Hallo"}, "speakLanguage": "de"}]},
        ],
    }],
    "metadata": {"localeConfig": {"contentLang": "de"}},
}


class FakeLibre(providers._LibreTranslateBase):
    answers = {("Igel", "en"): "Hedgehog", ("Hedgehog", "sq"): "Hedgehog", ("hedgehog", "sq"): "iriq",
               ("Pulli", "en"): "Pulli", ("Pulli", "sq"): "unit-format", ("pulli", "sq"): "Unit-format",
               ("Bild 6", "en"): "Picture 6", ("picture 6", "sq"): "Figura", ("Picture 6", "sq"): "Figura 6"}

    def _raw(self, text, source, target):
        return self.answers[text, target]


class GridFileTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "a.grd"
        self.path.write_text(json.dumps(SAMPLE), encoding="utf-8-sig")
        self.file = GridFile(self.path)

    def test_finds_texts(self):
        self.assertEqual(len(self.file.entries), 6)
        self.assertEqual(self.file.coverage(), {"de": 5, "en": 3})
        self.assertEqual(self.file.best_source(), "de")

    def test_fallback_source(self):
        entry = next(e for e in self.file.entries if e.get("en") == "Only English")
        self.assertEqual(choose_source(entry, "de"), ("en", "Only English"))

    def test_word_form_is_added_for_new_language(self):
        entry = next(e for e in self.file.entries if e.kind == "Word form")
        entry.set("sq", "Mollë")
        self.assertEqual(entry.forms[-1], {"lang": "sq", "tags": ["PLURAL"], "value": "Mollë", "pronunciation": ""})
        self.assertEqual(entry.forms[1], {"value": "neutral"})

    def test_save_and_remove(self):
        self.assertEqual(self.file.entries_lost_by_removing(["en"]), 1)
        target = Path(self.folder.name) / "b.grd"
        self.file.save(target)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), SAMPLE)
        self.file.remove_languages(["en"])
        self.assertEqual(self.file.coverage(), {"de": 5})

    def test_rejects_other_files(self):
        self.path.write_text('{"a": 1}', encoding="utf-8")
        self.assertRaises(ValueError, GridFile, self.path)

    def test_suspicious(self):
        for entry in self.file.entries:
            if entry.get("de") in ("Igel", "Apfel", "Start"):
                entry.set("sq", "x")
        self.assertEqual(len(find_suspicious(self.file.entries, "de", "sq")), 3)


class ProviderTest(unittest.TestCase):
    def test_libretranslate_label_rules(self):
        fake = FakeLibre()
        self.assertEqual(fake.translate("Igel", "de", "sq"), "Iriq")
        self.assertEqual(fake.translate("Bild 6", "de", "sq"), "Figura 6")
        self.assertEqual(fake.translate("31", "de", "sq"), "31")
        self.assertRaises(providers.ProviderError, fake.translate, "Pulli", "de", "sq")

    def test_letters_stay(self):
        fake = FakeLibre()
        for text in ("D", "p", "Aa", "Z/z"):
            self.assertEqual(fake.translate(text, "de", "sq"), text)
        self.assertEqual(fake.translate("D (Igel)", "de", "sq"), "D (Iriq)")
        self.assertTrue(is_letter("I", "de"))
        self.assertFalse(is_letter("I", "en"))
        self.assertFalse(is_letter("犬", "zh"))
        self.assertIsNone(split_letter("you and I", "en"))

    def test_match_format(self):
        self.assertEqual(providers.match_format("Heute ist ", "Today,"), "Today ")
        self.assertEqual(providers.match_format("spielen", "Play."), "play")
        self.assertEqual(providers.match_format("Hallo!", "hello!"), "Hello!")
        self.assertEqual(providers.match_format("ich", "I"), "I")

    def _request(self, provider, answer, source="de", target="en"):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(answer).encode()
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            result = provider.translate("Hallo", source, target)
        request = urlopen.call_args[0][0]
        return result, request, json.loads(request.data)

    def test_deepl(self):
        provider = providers.DeepL({"api_key": "k:fx"})
        result, request, data = self._request(provider, {"translations": [{"text": "Hello"}]})
        self.assertEqual((result, data["target_lang"]), ("Hello", "EN-GB"))
        self.assertIn("api-free.deepl.com", request.full_url)

    def test_openai_and_server(self):
        answer = {"choices": [{"message": {"content": "Hello"}}]}
        result, request, data = self._request(providers.OpenAI({"api_key": "k"}), answer)
        self.assertEqual((result, request.full_url), ("Hello", "https://api.openai.com/v1/chat/completions"))
        server = providers.LibreTranslateServer({"url": "http://localhost:5000/"})
        result, request, data = self._request(server, {"translatedText": "Hello"})
        self.assertEqual((result, request.full_url), ("Hello", "http://localhost:5000/translate"))
        self.assertNotIn("api_key", data)

    def test_problem(self):
        with mock.patch.dict("os.environ", clear=True):
            self.assertIn("API key", providers.DeepL().problem())
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(nllb, "data_dir", lambda: Path(folder)):
            self.assertIn("not installed", providers.NLLB().problem())


class NLLBTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual([nllb.to_flores(c) for c in ("de", "de-AT", "sq", "zh-tw")],
                         ["deu_Latn", "deu_Latn", "als_Latn", "zho_Hant"])
        self.assertIsNone(nllb.to_flores("xx"))

    def test_invented_phrases_are_replaced(self):
        answers = {
            "Apfel": ["Fruit and nuts"], '"Apfel"': ['"Bananas and apples"', '"apple"'],
            "Hallo": ["How are you ?"], '"Hallo"': ['"Hello, how are you?', "What's up?"],
            "Wie geht es dir?": ["- How are you? - Good."],
            "Ich möchte spielen": ["I want to play"],
            "Saft": ["Fruit and nuts"], '"Saft"': ['"Juice\' means', 'Juice" means'],
        }
        with mock.patch.object(nllb, "_run", lambda text, *a, **k: answers[text]):
            self.assertEqual(nllb.translate_text("Apfel", "de", "en"), "apple")
            self.assertEqual(nllb.translate_text("Hallo", "de", "en"), "What's up?")
            self.assertEqual(nllb.translate_text("Wie geht es dir?", "de", "en"), "How are you?")
            self.assertEqual(nllb.translate_text("Ich möchte spielen", "de", "en"), "I want to play")
            self.assertEqual(nllb.translate_text("Saft", "de", "en"), "Juice")
            with self.assertRaises(nllb.ModelError):
                nllb.translate_text("Hallo", "de", "xx")
            # single letters are not sent to the model
            self.assertEqual(providers.NLLB().translate("A", "de", "en"), "A")

    def test_download_is_checked(self):
        class Response:
            def __init__(self, data):
                self.data = [data, b""]
            def read(self, _):
                return self.data.pop(0)
            def __enter__(self):
                return self
            def __exit__(self, *_):
                return False
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "model.bin"
            with mock.patch("urllib.request.urlopen", lambda *a, **k: Response(b"abc")):
                with self.assertRaises(nllb.ModelError):
                    nllb._download("https://x", target, 4, "", lambda d: None, lambda: False)  # too short
                with self.assertRaises(nllb.ModelError):
                    nllb._download("https://x", target, 3, "0" * 64, lambda d: None, lambda: False)  # checksum
                self.assertEqual(list(Path(folder).iterdir()), [])
                nllb._download("https://x", target, 3, hashlib.sha256(b"abc").hexdigest(), lambda d: None, lambda: False)
                self.assertEqual(target.read_bytes(), b"abc")


class OtherTest(unittest.TestCase):
    def test_languages(self):
        for codes in (GOOGLE_LANGUAGES, NLLB_LANGUAGES, providers.DEEPL_LANGUAGES):
            self.assertLessEqual(set(codes), set(LANGUAGE_NAMES))
        self.assertEqual([canonical(c) for c in ("de_AT", "nb", "zh-CN", "zh-TW")], ["de", "no", "zh", "zh-tw"])
        self.assertFalse(is_language_code("url"))

    def test_key_is_only_stored_if_wanted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x" / "settings.json"
            settings = Settings(path)
            settings.for_provider("deepl").update(api_key="secret", remember_key=False)
            settings.save()
            self.assertNotIn("secret", path.read_text())
            settings.for_provider("deepl")["remember_key"] = True
            settings.save()
            self.assertEqual(Settings(path).for_provider("deepl")["api_key"], "secret")


if __name__ == "__main__":
    unittest.main()
