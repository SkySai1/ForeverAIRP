import json
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .i18n import LANGUAGES, tr


HOTKEYS = tuple(f"F{i}" for i in range(1, 25))


def data_dir():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ForeverAIRP"


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def language_tag(value, *, auto=False):
    if auto and value == "auto":
        return value
    if (not isinstance(value, str) or len(value) > 35 or value == "auto"
            or not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", value)):
        raise ValueError(tr("Enter a language code such as ru, en or zh-Hant."))
    return value


@dataclass(frozen=True)
class Settings:
    provider: str = "server"
    base_url: str = "http://127.0.0.1:1234/v1"
    server_model: str = ""
    plan_model: str = ""
    source: str = "auto"
    target: str = "ru"
    draft_target: str = "en"
    rp: bool = False
    rp_prompt: str = "Speak as a traveler in Azeroth. Preserve the meaning and names."
    model_dir: str = ""
    hotkey: str = "F8"
    log_path: str = ""
    speak_translations: bool = False
    ui_language: str = "auto"

    def validate_connection(self):
        if self.provider not in {"server", "chatgpt"}:
            raise ValueError(tr("Choose a provider."))
        if self.provider == "server":
            hint = tr("Enter the server's base HTTP(S) URL, for example http://127.0.0.1:1234/v1.")
            try:
                url = urlsplit(self.base_url)
                port = url.port
            except ValueError as exc:
                raise ValueError(hint) from exc
            if (url.scheme not in {"http", "https"} or not url.hostname or port == 0
                    or url.username is not None or re.search(r"[?#\s\x00-\x1f\x7f]", self.base_url)):
                raise ValueError(hint)

    def validate(self):
        for field in fields(self):
            if type(getattr(self, field.name)) is not type(field.default):
                raise ValueError(tr("Invalid settings format."))
        self.validate_connection()
        if self.ui_language != "auto" and self.ui_language not in LANGUAGES:
            raise ValueError(tr("Choose a supported interface language."))
        language_tag(self.source, auto=True)
        language_tag(self.target)
        language_tag(self.draft_target)
        if self.hotkey not in HOTKEYS:
            raise ValueError(tr("Select a key from F1 to F24."))
        return self

    def save(self, path):
        self.validate()
        write_atomic(path, json.dumps(asdict(self), ensure_ascii=False, indent=2).encode("utf-8"))

    @classmethod
    def load(cls, path):
        if not path.exists():
            return cls(rp_prompt=tr(cls.rp_prompt))
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(tr("Expected a settings object."))
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data}).validate()
