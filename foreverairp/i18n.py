"""Interface language for the desktop process. Model input and wire packets bypass this module."""

import ctypes
import json
import locale
import sys
from functools import lru_cache
from pathlib import Path


LANGUAGES = {"en": "English", "ru": "Русский", "de": "Deutsch", "fr": "Français", "es": "Español"}


def system_language():
    if sys.platform == "win32":
        name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    else:
        name = locale.getlocale()[0] or ""
    return name.replace("-", "_").split("_")[0].lower()


@lru_cache(maxsize=len(LANGUAGES))
def catalog(language):
    if language == "en":
        return {}
    path = Path(__file__).with_name("locales") / (language + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


_messages = {}


def set_language(preference):
    language = system_language() if preference == "auto" else preference
    global _messages
    _messages = catalog(language if language in LANGUAGES else "en")


def tr(message, *values):
    translated = _messages.get(message, message)
    return translated.format(*values) if values else translated
