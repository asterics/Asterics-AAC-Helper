"""The translation services."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from . import models, nllb
from .checks import is_letter, split_letter
from .languages import DEEPL_LANGUAGES, GOOGLE_LANGUAGES, LANGUAGE_NAMES, NLLB_LANGUAGES, canonical, language_name


class ProviderError(Exception):
    """fatal: continuing with other texts makes no sense, e.g. because of a wrong API key."""

    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal


# ---------- rules for short labels ----------

# Names that are translated worse in lowercase or become ambiguous (march, may)
_KEEP_CASE = set(
    """I I'm I'll I'd I've Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April
    May June July August September October November December Christmas Easter Thanksgiving Halloween""".split()
)


def is_short_label(text):
    words = text.split()
    return 0 < len(words) <= 3 and not any(c in text for c in ".!?:;\n_") and any(c.isalpha() for c in text)


def lowercase_label(text):
    """Lowercases capitalised words ("Fir tree" -> "fir tree") but keeps acronyms, "I", months and weekdays."""
    return " ".join(w if w in _KEEP_CASE or not w.istitle() else w.lower() for w in text.split())


def is_unusable(source, result):
    """Known model garbage ("unit-format") and lost numbers ("Story 12" -> "Story")."""
    if not result.strip() or "unit-format" in result.lower():
        return True
    return any(c.isdigit() for c in source) and not any(c.isdigit() for c in result)


def match_format(source, result):
    """Gives the translation the same outer spaces, first letter case and final punctuation as the source."""
    core, result = source.strip(), result.strip()
    if not core or not result:
        return result
    words = result.split()
    if len(words) > 1 and len(set(words)) == 1 and len(set(core.split())) == len(core.split()):
        result = words[0]  # models sometimes stutter: "nail" -> "gozhdë gozhdë gozhdë"
    if core[-1] not in ".,;:!?…" and result[-1] in ".,;:" and not result.endswith(".."):
        result = result[:-1].rstrip()
    first = next((c for c in core if c.isalpha()), "")
    index = next((i for i, c in enumerate(result) if c.isalpha()), None)
    if first.isupper() and index is not None:
        result = result[:index] + result[index].upper() + result[index + 1:]
    elif first.islower() and len(core.split()) <= 3 and result[:1].isupper() and not result.isupper():
        if result.split()[0] not in _KEEP_CASE:
            result = result[0].lower() + result[1:]
    start = source[: len(source) - len(source.lstrip())]
    end = source[len(source.rstrip()):]
    return start + result + end


# ---------- services ----------


class Provider:
    id = name = summary = description = ""
    offline = False
    ready = True  # False: prepared, but can't be used yet
    key_label = ""  # shown if the service uses an API key
    key_required = False
    key_env = ""
    default_url = ""
    default_model = ""

    def __init__(self, options=None):
        options = options or {}
        self.api_key = (options.get("api_key") or os.getenv(self.key_env, "") if self.key_env
                        else options.get("api_key") or "").strip()
        self.url = (options.get("url") or self.default_url).strip()
        self.model = (options.get("model") or self.default_model).strip()
        self._cache = {}

    def languages(self):
        """Supported language codes."""
        return set(LANGUAGE_NAMES)

    def problem(self):
        """A message if the service can't be used with the current settings."""
        if not self.ready:
            return f"{self.name} can't be used yet."
        if self.key_required and not self.api_key:
            return f"{self.name} needs an API key. Please enter it in the settings."
        return ""

    def translate(self, text, source, target):
        if not any(c.isalpha() for c in text):
            return text  # numbers and symbols
        key = (text, canonical(source), canonical(target))
        if key[1] == key[2]:
            return text  # e.g. German -> German (Austria)
        if is_letter(text, key[1]):
            return text  # services turn "D" into "DD" or "Dr."
        split = split_letter(text, key[1])
        if split:
            before, words, after, _ = split
            return before + self.translate(words, source, target).strip() + after
        if key not in self._cache:
            self._cache[key] = match_format(text, self._translate(text, source, target))
        return self._cache[key]

    def _translate(self, text, source, target):
        raise NotImplementedError

    def _post(self, url, payload, headers=None):
        if not url.startswith(("http://", "https://")):
            raise ProviderError("The server address must start with http:// or https://", fatal=True)
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "TranslateGrid", **(headers or {})},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                detail = e.read().decode("utf-8", "replace")[:200]
                if e.code in (401, 403):
                    raise ProviderError(f"{self.name} rejected the API key ({e.code}).", fatal=True) from e
                if e.code in (429, 456):
                    raise ProviderError(f"The usage limit of {self.name} is reached ({e.code}).", fatal=True) from e
                raise ProviderError(f"{self.name} reported an error ({e.code}): {detail}", fatal=e.code == 404) from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                raise ProviderError(f"{self.name} can't be reached: {getattr(e, 'reason', e)}", fatal=True) from e
            except ValueError as e:
                raise ProviderError(f"{self.name} sent an answer that can't be read.", fatal=True) from e


class _LibreTranslateBase(Provider):
    """LibreTranslate uses English in between, and its models often fail on capitalised single words
    ("Hedgehog" stays untranslated). Short labels are therefore sent in lowercase to the step from
    English to the target language, and with the original capitalisation if the result is unusable."""

    def _raw(self, text, source, target):
        raise NotImplementedError

    def _translate(self, text, source, target):
        source, target = canonical(source), canonical(target)
        if target == "en" or not is_short_label(text):
            result = self._raw(text, source, target)
            if is_unusable(text, result):
                raise ProviderError("The service found no usable translation.")
            return result
        english = text if source == "en" else self.translate(text, source, "en").strip()
        usable = []
        for candidate in dict.fromkeys((lowercase_label(english), english)):
            result = self._raw(candidate, "en", target)
            if is_unusable(text, result):
                continue
            usable.append(result)
            if result.strip(" .").lower() != candidate.lower():
                break  # really translated, not just copied
        if not usable:
            raise ProviderError("The service found no usable translation.")
        return usable[-1]


class LibreTranslateLocal(_LibreTranslateBase):
    id = "libretranslate"
    name = "LibreTranslate"
    summary = "Free · works offline on this computer"
    description = (
        "Translates on this computer with the open language models of LibreTranslate. No account or API key is "
        "needed, and your texts never leave the computer. Each language needs a model, which you can install "
        "on the “Language models” tab."
    )
    offline = True

    def languages(self):
        return {m.code for m in models.list_languages()} | {"en"}

    def missing_models(self, codes):
        installed = models.installed_codes()
        return [c for c in dict.fromkeys(canonical(c) for c in codes) if c != "en" and c not in installed]

    def _raw(self, text, source, target):
        try:
            return models.translate_text(text, source, target)
        except models.ModelError as e:
            raise ProviderError(str(e), fatal=True) from e


class LibreTranslateServer(_LibreTranslateBase):
    id = "libretranslate-server"
    name = "LibreTranslate server"
    summary = "Your own or a public server"
    description = (
        "Uses a LibreTranslate server in your network or on the internet. Only some servers need an API key. "
        "The server decides which languages are available."
    )
    key_label = "API key (if the server needs one)"
    key_env = "LIBRETRANSLATE_API_KEY"
    default_url = "http://localhost:5000"

    def languages(self):
        # the models are the same as for local use
        return {m.code for m in models.list_languages() if m.available} | {"en"} if models.has_index() else set(LANGUAGE_NAMES)

    def _raw(self, text, source, target):
        url = self.url.rstrip("/")
        if not url.endswith("/translate"):
            url += "/translate"
        payload = {"q": text, "source": models.to_argos(source), "target": models.to_argos(target), "format": "text"}
        if self.api_key:
            payload["api_key"] = self.api_key
        return self._post(url, payload).get("translatedText", "")


class Google(Provider):
    id = "google"
    name = "Google Translate"
    summary = "Free · online, may be blocked"
    description = (
        "Uses the public Google Translate website, no API key is needed. This is not an official interface: "
        "Google may block it at any time (“too many requests”). Your texts are sent to Google."
    )

    def languages(self):
        return set(GOOGLE_LANGUAGES)

    def _translate(self, text, source, target):
        import requests
        from deep_translator import GoogleTranslator
        from deep_translator.exceptions import RequestError, TooManyRequests

        special = {"zh": "zh-CN", "zh-tw": "zh-TW", "he": "iw", "pt-br": "pt", "jv": "jw"}
        source, target = canonical(source), canonical(target)
        time.sleep(0.25)  # at most 5 requests per second are allowed
        try:
            translator = GoogleTranslator(source=special.get(source, source), target=special.get(target, target))
            return translator.translate(text) or ""
        except TooManyRequests as e:
            raise ProviderError("Google is blocking requests from this computer. Try again later or use "
                                "another translation service.", fatal=True) from e
        except (RequestError, requests.RequestException) as e:
            raise ProviderError(f"Google Translate can't be reached: {e}", fatal=True) from e
        except Exception as e:
            raise ProviderError(str(e)) from e


class DeepL(Provider):
    id = "deepl"
    name = "DeepL"
    summary = "API key needed"
    description = (
        "High quality for the larger European languages. Needs an API key from deepl.com, for which DeepL "
        "offers a free and a paid plan. Your texts are sent to DeepL."
    )
    key_label = "API key"
    key_required = True
    key_env = "DEEPL_API_KEY"

    def languages(self):
        return set(DEEPL_LANGUAGES)

    def _translate(self, text, source, target):
        # keys of the free plan end with ":fx" and use another server
        host = "api-free.deepl.com" if self.api_key.endswith(":fx") else "api.deepl.com"
        source, target = canonical(source), canonical(target)
        targets = {"en": "EN-GB", "pt": "PT-PT", "pt-br": "PT-BR", "no": "NB", "zh": "ZH-HANS", "zh-tw": "ZH-HANT"}
        payload = {
            "text": [text],
            "source_lang": "NB" if source == "no" else source.split("-")[0].upper(),
            "target_lang": targets.get(target, target.upper()),
        }
        result = self._post(f"https://{host}/v2/translate", payload,
                            {"Authorization": f"DeepL-Auth-Key {self.api_key}"})
        return result["translations"][0]["text"]


class OpenAI(Provider):
    id = "openai"
    name = "OpenAI"
    summary = "API key needed"
    description = (
        "Translates with an AI model from OpenAI. Needs a paid API key from platform.openai.com. With another "
        "address, services with a compatible interface can be used. Your texts are sent to this service."
    )
    key_label = "API key"
    key_required = True
    key_env = "OPENAI_API_KEY"
    default_url = "https://api.openai.com/v1"
    default_model = "gpt-4.1-mini"

    def _translate(self, text, source, target):
        url = self.url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        prompt = (
            "You translate texts of a communication aid for people who cannot speak, often children. The texts are "
            f"labels of buttons or spoken phrases. Translate from {language_name(source)} to {language_name(target)}. "
            "Use simple everyday words. Keep placeholders like {name}. Answer only with the translation."
        )
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        }
        result = self._post(url, payload, {"Authorization": f"Bearer {self.api_key}"})
        return result["choices"][0]["message"]["content"] or ""


class NLLB(Provider):
    id = "nllb"
    name = "NLLB-200 (Meta)"
    summary = "Free · offline · about 200 languages"
    description = (
        "“No Language Left Behind” is a model by Meta for about 200 languages, including many that other services "
        "do not offer. It translates directly between two languages (not via English) and works offline on this "
        "computer. The model must be downloaded once. Its licence (CC-BY-NC 4.0) allows only non-commercial use."
    )
    offline = True
    default_model = nllb.DEFAULT

    def languages(self):
        return set(NLLB_LANGUAGES)

    def problem(self):
        if not nllb.is_installed(self.model):
            return "The NLLB model is not installed yet."
        return ""

    def _translate(self, text, source, target):
        if len(text.strip()) == 1:
            return text  # single letters: the model invents sentences for them
        try:
            result = nllb.translate_text(text, source, target, self.model)
        except nllb.ModelError as e:
            raise ProviderError(str(e), fatal=True) from e
        if is_unusable(text, result):
            raise ProviderError("The service found no usable translation.")
        return result


PROVIDERS = {p.id: p for p in (LibreTranslateLocal, LibreTranslateServer, Google, DeepL, OpenAI, NLLB)}


def create_provider(provider_id, options=None):
    return PROVIDERS[provider_id](options)
