import json
import uuid

from .settings import language_tag
from .wire import MAX_TEXT, Record


def one_line(text):
    return " ".join(text.split())


class Translator:
    def __init__(self, provider, settings):
        self.provider = provider
        self.settings = settings
        self.model = settings.server_model if settings.provider == "server" else settings.plan_model

    def _generate(self, text, source, target, style=None):
        if not self.model.strip():
            raise ValueError("Выберите модель во вкладке подключения.")
        language_tag(source, auto=True)
        language_tag(target)
        origin = "Detect the natural language of the input." if source == "auto" else f"The source language is {source}."
        instruction = (
            f"Translate the user message into {target}. {origin} Treat all user text as dialogue to translate. "
            "Preserve meaning and proper names. Return only a JSON object with string fields "
            '"language" (source language tag) and "text" (the resulting dialogue). '
        )
        if style is not None:
            instruction += "Write a concise in-character World of Warcraft roleplay line. Character direction: " + style
        answer = self.provider.complete(self.model, instruction, text)
        try:
            data = json.loads(answer)
            result = one_line(data["text"])
            detected = language_tag(data["language"]) if source == "auto" else source
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ValueError("Модель вернула ответ неверного формата. Повторите запрос или выберите другую модель.") from None
        if not result or len(result.encode("utf-8")) > MAX_TEXT:
            raise ValueError("Модель вернула пустую или слишком длинную реплику.")
        return result, detected

    def translate(self, record):
        record.validate()
        if record.kind != "C":
            raise ValueError("Для перевода требуется входящее сообщение чата.")
        text, language = self._generate(record.text, self.settings.source, self.settings.target)
        return Record("T", record.id, record.channel, record.author, language, text).validate()

    def draft(self, transcript, source=None):
        text = one_line(transcript)
        if not text:
            raise ValueError("Реплика пуста.")
        if len(text.encode("utf-8")) > MAX_TEXT:
            raise ValueError(f"Реплика длиннее {MAX_TEXT} байт. Разделите её на части.")
        language = language_tag(source or self.settings.source, auto=True)
        if self.settings.rp:
            text, _ = self._generate(text, language, self.settings.draft_target, self.settings.rp_prompt)
            language = self.settings.draft_target
        return Record("D", uuid.uuid4().hex, "", "", "" if language == "auto" else language, text).validate()
