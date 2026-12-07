"""Single-line ASCII clipboard packets shared with the Lua 5.1 addon."""

import re
from dataclasses import dataclass

HEADER = "FARP1"
MAX_ROWS = 8
MAX_PACKET = 49152
MAX_TEXT = 2048
FIELD_LIMITS = (128, 128, 35, MAX_TEXT)
ID = re.compile(r"[A-Za-z0-9._-]{1,80}")


@dataclass(frozen=True)
class Record:
    kind: str
    id: str
    channel: str
    author: str
    language: str
    text: str

    def fields(self):
        return self.channel, self.author, self.language, self.text

    def validate(self):
        if self.kind not in {"C", "T", "D"} or not ID.fullmatch(self.id):
            raise ValueError("Некорректный тип или идентификатор сообщения.")
        if not self.text.strip() or (self.kind != "D" and not self.channel.strip()):
            raise ValueError("В сообщении отсутствует текст или канал.")
        for value, limit in zip(self.fields(), FIELD_LIMITS):
            if len(value.encode("utf-8")) > limit or re.search(r"[\x00-\x1f\x7f]", value):
                raise ValueError("Поле сообщения слишком длинное или содержит управляющие символы.")
        return self


def pack(records):
    rows = [HEADER]
    for record in records:
        record.validate()
        fields = [value.encode("utf-8").hex() for value in record.fields()]
        rows.append(",".join([record.kind, record.id, *fields]))
    if not 1 <= len(rows) - 1 <= MAX_ROWS:
        raise ValueError(f"Выберите от 1 до {MAX_ROWS} сообщений.")
    return ";".join(rows)


def unpack(packet, kinds=("C",)):
    if len(packet) > MAX_PACKET:
        raise ValueError("Превышен размер пакета.")
    header, *rows = packet.strip().split(";")
    if header != HEADER or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("Скопируйте пакет из окна обмена ForeverAIRP.")
    records = []
    for row in rows:
        parts = row.split(",")
        if len(parts) != 6 or parts[0] not in kinds:
            raise ValueError("Пакет содержит сообщение неверного типа.")
        fields = []
        for value, limit in zip(parts[2:], FIELD_LIMITS):
            if len(value) > limit * 2 or not re.fullmatch(r"(?:[a-fA-F0-9]{2})*", value):
                raise ValueError("Повреждено поле пакета.")
            try:
                fields.append(bytes.fromhex(value).decode("utf-8"))
            except UnicodeDecodeError as exc:
                raise ValueError("Поле пакета содержит повреждённый UTF-8.") from exc
        records.append(Record(*parts[:2], *fields).validate())
    return records
