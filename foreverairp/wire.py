"""Single-line ASCII clipboard packets shared with the Lua 5.1 addon."""

import re
from dataclasses import dataclass

from .i18n import tr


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
            raise ValueError(tr("Invalid message type or ID."))
        if not self.text.strip() or (self.kind != "D" and not self.channel.strip()):
            raise ValueError(tr("The message is missing text or a channel."))
        for value, limit in zip(self.fields(), FIELD_LIMITS):
            if len(value.encode("utf-8")) > limit or re.search(r"[\x00-\x1f\x7f]", value):
                raise ValueError(tr("A message field is too long or contains control characters."))
        return self


def pack(records):
    rows = [HEADER]
    for record in records:
        record.validate()
        fields = [value.encode("utf-8").hex() for value in record.fields()]
        rows.append(",".join([record.kind, record.id, *fields]))
    if not 1 <= len(rows) - 1 <= MAX_ROWS:
        raise ValueError(tr("Select between 1 and {0} messages.", MAX_ROWS))
    return ";".join(rows)


def unpack(packet, kinds=("C",)):
    if len(packet) > MAX_PACKET:
        raise ValueError(tr("Packet exceeds the size limit."))
    header, *rows = packet.strip().split(";")
    if header != HEADER or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError(tr("Copy a packet from the ForeverAIRP exchange window."))
    records = []
    for row in rows:
        parts = row.split(",")
        if len(parts) != 6 or parts[0] not in kinds:
            raise ValueError(tr("The packet contains an invalid message type."))
        fields = [_decoded(value, limit) for value, limit in zip(parts[2:], FIELD_LIMITS)]
        records.append(Record(*parts[:2], *fields).validate())
    return records


REQUEST_MARK = "FARP2;Q,"
RESULT_MARK = "FARP2;R,"
REPLY_OPERATIONS = {"reply", "reply_rp"}
OPERATIONS = {"translate", "translate_reply", "explain", "suggest", "draft", "draft_rp", "voice"} | REPLY_OPERATIONS
TEXT_INPUT_OPERATIONS = {"draft", "draft_rp", "translate_reply"}


def _encoded(value, limit, required=False):
    data = value.encode("utf-8")
    if len(data) > limit or re.search(r"[\x00-\x1f\x7f]", value) or (required and not value.strip()):
        raise ValueError(tr("Invalid text in the ForeverAIRP packet."))
    return data.hex()


def _decoded(field, limit):
    if len(field) > 2 * limit or not re.fullmatch(r"(?:[a-fA-F0-9]{2})*", field):
        raise ValueError(tr("Damaged field in the ForeverAIRP packet."))
    try:
        return bytes.fromhex(field).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(tr("Invalid UTF-8 in the ForeverAIRP packet.")) from None


def _envelope(request_id, operation, source_id):
    if not ID.fullmatch(request_id) or operation not in OPERATIONS:
        raise ValueError(tr("Unknown operation or request ID."))
    if not ID.fullmatch(source_id) and not (source_id == "" and operation in {"draft", "draft_rp", "voice"}):
        raise ValueError(tr("Invalid reference to the source message."))
    return [request_id, operation, source_id]


@dataclass(frozen=True)
class DialogueTurn:
    source_id: str
    channel: str
    author: str
    original: str
    responder: str
    reply: str

    def fields(self):
        if not ID.fullmatch(self.source_id) or bool(self.responder) != bool(self.reply):
            raise ValueError(tr("Damaged session history entry."))
        return (self.source_id, _encoded(self.channel, 128, True), _encoded(self.author, 128),
                _encoded(self.original, MAX_TEXT, True), _encoded(self.responder, 128, bool(self.reply)),
                _encoded(self.reply, MAX_TEXT, bool(self.responder)))

    def messages(self, character):
        line = {"author": self.author, "text": self.original}
        if self.channel == "WHISPER_OUT":
            line.update(author=character, recipient=self.author)
        yield line
        if self.reply:
            yield {"author": self.responder, "text": self.reply}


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
    session_id: str = ""
    share_history: bool = False
    history: tuple[DialogueTurn, ...] = ()
    session_version: int = 1

    def packet(self):
        fields = _envelope(self.id, self.operation, self.source_id)
        if not self.source_id and (self.channel or self.author or self.original):
            raise ValueError(tr("Context requires a message ID."))
        if self.body and self.operation not in TEXT_INPUT_OPERATIONS:
            raise ValueError(tr("Unexpected text in the request."))
        fields.extend((_encoded(self.character, 128, True), _encoded(self.channel, 128, bool(self.source_id)),
                       _encoded(self.author, 128), _encoded(self.original, MAX_TEXT, bool(self.source_id)),
                       _encoded(self.body, MAX_TEXT, self.operation in TEXT_INPUT_OPERATIONS)))
        if self.session_id:
            if (self.session_version not in (1, 2) or not ID.fullmatch(self.session_id)
                    or (self.history and not self.share_history)):
                raise ValueError(tr("Invalid session history."))
            fields.extend((f"S{self.session_version}", self.session_id, "1" if self.share_history else "0"))
            seen = {self.source_id}
            for turn in self.history:
                if turn.source_id in seen:
                    raise ValueError(tr("Duplicate source message in history."))
                seen.add(turn.source_id)
                fields.extend(turn.fields())
        elif self.history or self.share_history or self.session_version != 1:
            raise ValueError(tr("History requires a session."))
        packet = REQUEST_MARK + ",".join(fields)
        if len(packet) > MAX_PACKET:
            raise ValueError(tr("Packet exceeds the size limit."))
        return packet

    @classmethod
    def parse(cls, packet):
        if len(packet) > MAX_PACKET or not packet.startswith(REQUEST_MARK):
            raise ValueError(tr("Expected a ForeverAIRP version 2 request."))
        fields = packet[len(REQUEST_MARK):].split(",")
        if len(fields) < 8:
            raise ValueError(tr("Incomplete ForeverAIRP request."))
        session_id, share, history, version = "", False, [], 1
        if len(fields) != 8:
            if (len(fields) < 11 or fields[8] not in ("S1", "S2") or not ID.fullmatch(fields[9])
                    or fields[10] not in {"0", "1"} or (len(fields) - 11) % 6):
                raise ValueError(tr("Damaged session data."))
            session_id, share, version = fields[9], fields[10] == "1", int(fields[8][1])
            for i in range(11, len(fields), 6):
                values = (_decoded(f, n) for f, n in zip(fields[i + 1:i + 6], (128, 128, MAX_TEXT, 128, MAX_TEXT)))
                history.append(DialogueTurn(fields[i], *values))
        request = cls(*fields[:3], *(_decoded(f, n) for f, n in zip(fields[3:8], (128, 128, 128, MAX_TEXT, MAX_TEXT))),
                      session_id, share, tuple(history), version)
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
            raise ValueError(tr("The result does not match the request."))
        return self

    def packet(self):
        fields = _envelope(self.id, self.operation, self.source_id)
        if self.operation in REPLY_OPERATIONS:
            counts = (2, 3)  # Older requests return the source translation and the outgoing reply.
        else:
            counts = (3,) if self.operation == "suggest" else (1,)
        if len(self.texts) not in counts:
            raise ValueError(tr("Invalid number of text fields in the result."))
        if self.operation == "suggest" and len(set(self.texts)) != 3:
            raise ValueError(tr("Reply options must be distinct."))
        fields.append(_encoded(self.language, 35, True))
        fields.extend(_encoded(text, MAX_TEXT, True) for text in self.texts)
        return RESULT_MARK + ",".join(fields)

    @classmethod
    def parse(cls, packet):
        if len(packet) > MAX_PACKET or not packet.startswith(RESULT_MARK):
            raise ValueError(tr("Expected a ForeverAIRP version 2 result."))
        fields = packet[len(RESULT_MARK):].split(",")
        if not 5 <= len(fields) <= 7:
            raise ValueError(tr("Damaged ForeverAIRP result."))
        result = cls(*fields[:3], _decoded(fields[3], 35), tuple(_decoded(f, MAX_TEXT) for f in fields[4:]))
        result.packet()
        return result
