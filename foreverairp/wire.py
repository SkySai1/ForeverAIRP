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
        fields = [_decoded(value, limit) for value, limit in zip(parts[2:], FIELD_LIMITS)]
        records.append(Record(*parts[:2], *fields).validate())
    return records


REQUEST_MARK = "FARP2;Q,"
RESULT_MARK = "FARP2;R,"
REPLY_OPERATIONS = {"reply", "reply_rp"}
OPERATIONS = {"translate", "explain", "suggest", "draft", "voice"} | REPLY_OPERATIONS


def _encoded(value, limit, required=False):
    data = value.encode("utf-8")
    if len(data) > limit or re.search(r"[\x00-\x1f\x7f]", value) or (required and not value.strip()):
        raise ValueError("Недопустимый текст в пакете ForeverAIRP.")
    return data.hex()


def _decoded(field, limit):
    if len(field) > 2 * limit or not re.fullmatch(r"(?:[a-fA-F0-9]{2})*", field):
        raise ValueError("Повреждено поле пакета ForeverAIRP.")
    try:
        return bytes.fromhex(field).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("Повреждён UTF-8 в пакете ForeverAIRP.") from None


def _envelope(request_id, operation, source_id):
    if not ID.fullmatch(request_id) or operation not in OPERATIONS:
        raise ValueError("Неизвестная операция или идентификатор запроса.")
    if not ID.fullmatch(source_id) and not (source_id == "" and operation in {"draft", "voice"}):
        raise ValueError("Некорректная ссылка на исходную реплику.")
    return [request_id, operation, source_id]


@dataclass(frozen=True)
class Request:
    id: str
    operation: str
    source_id: str
    character: str
    channel: str
    author: str
    original: str
    body: str = ""

    def packet(self):
        fields = _envelope(self.id, self.operation, self.source_id)
        if not self.source_id and (self.channel or self.author or self.original):
            raise ValueError("Для контекста требуется идентификатор реплики.")
        if self.body and self.operation != "draft":
            raise ValueError("Лишний текст в запросе.")
        fields.extend((_encoded(self.character, 128, True), _encoded(self.channel, 128, bool(self.source_id)),
                       _encoded(self.author, 128), _encoded(self.original, MAX_TEXT, bool(self.source_id)),
                       _encoded(self.body, MAX_TEXT, self.operation == "draft")))
        return REQUEST_MARK + ",".join(fields)

    @classmethod
    def parse(cls, packet):
        if len(packet) > MAX_PACKET or not packet.startswith(REQUEST_MARK):
            raise ValueError("Ожидался запрос ForeverAIRP версии 2.")
        fields = packet[len(REQUEST_MARK):].split(",")
        if len(fields) != 8:
            raise ValueError("Неполный запрос ForeverAIRP.")
        request = cls(*fields[:3], *(_decoded(f, n) for f, n in zip(fields[3:], (128, 128, 128, MAX_TEXT, MAX_TEXT))))
        request.packet()
        return request


@dataclass(frozen=True)
class Result:
    id: str
    operation: str
    source_id: str
    language: str
    texts: tuple[str, ...]

    def check_request(self, request):
        if (self.id, self.operation, self.source_id) != (request.id, request.operation, request.source_id):
            raise ValueError("Результат не соответствует запросу.")
        return self

    def packet(self):
        fields = _envelope(self.id, self.operation, self.source_id)
        count = 3 if self.operation == "suggest" else 1
        if self.operation in REPLY_OPERATIONS:
            count = 2
        if len(self.texts) != count:
            raise ValueError("Неверное количество текстовых полей в результате.")
        if self.operation == "suggest" and len(set(self.texts)) != count:
            raise ValueError("Варианты ответа должны различаться.")
        fields.append(_encoded(self.language, 35, True))
        fields.extend(_encoded(text, MAX_TEXT, True) for text in self.texts)
        return RESULT_MARK + ",".join(fields)

    @classmethod
    def parse(cls, packet):
        if len(packet) > MAX_PACKET or not packet.startswith(RESULT_MARK):
            raise ValueError("Ожидался результат ForeverAIRP версии 2.")
        fields = packet[len(RESULT_MARK):].split(",")
        if not 5 <= len(fields) <= 7:
            raise ValueError("Повреждён результат ForeverAIRP.")
        result = cls(*fields[:3], _decoded(fields[3], 35), tuple(_decoded(f, MAX_TEXT) for f in fields[4:]))
        result.packet()
        return result
