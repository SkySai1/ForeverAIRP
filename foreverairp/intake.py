"""Read native chat logs and accept identified messages from the addon."""

import hashlib
import os
import re
from pathlib import Path

from .i18n import tr
from .wire import Record


class Inbox:
    def __init__(self):
        self.records = {}

    def add(self, records):
        new = {}
        for row in records:
            row.validate()
            if row.kind != "C":
                raise ValueError(tr("Expected an incoming chat message."))
            previous = self.records.get(row.id) or new.get(row.id)
            if previous is None:
                new[row.id] = row
            elif previous != row:
                raise ValueError(tr("Different messages have the same ID."))
        self.records.update(new)
        return list(new.values())


_TIMESTAMP = re.compile(r"^\d{1,2}/\d{1,2}(?:/\d{2,4})?\s+\d{1,2}:\d{2}:\d{2}(?:\.\d+)?\s+")
_AUTHOR = r"(?:\[([^\]]+)\]|([^\s:\[\]]+))"
_CHANNEL_LINE = re.compile(r"^\[([^\]]+)\]\s*" + _AUTHOR + r"\s*:\s*(.+)$")
_SPOKEN = re.compile(_AUTHOR + r"\s+(says|yells|whispers|говорит|кричит|шепчет|sagt|schreit|flüstert|"
                     r"dit|crie|(?:vous )?chuchote|dice|grita|(?:te )?susurra)(?: вам| Euch)?\s*:\s*(.+)$", re.I)
_OUTGOING = re.compile(r"(?:To|Кому|An|À|Para)\s+" + _AUTHOR + r"\s*:\s*(.+)$", re.I)
_CHANNELS = {
    "guild": "GUILD", "гильдия": "GUILD", "party": "PARTY", "группа": "PARTY",
    "party leader": "PARTY", "лидер группы": "PARTY", "raid": "RAID", "рейд": "RAID",
    "raid leader": "RAID", "лидер рейда": "RAID", "officer": "OFFICER", "офицеры": "OFFICER",
    "say": "SAY", "says": "SAY", "говорит": "SAY", "yell": "YELL", "yells": "YELL",
    "кричит": "YELL", "whisper": "WHISPER", "whispers": "WHISPER", "шепчет": "WHISPER",
    "instance": "INSTANCE", "instance leader": "INSTANCE", "raid warning": "RAID_WARNING",
    "sagt": "SAY", "dit": "SAY", "dice": "SAY", "schreit": "YELL", "crie": "YELL", "grita": "YELL",
    "flüstert": "WHISPER", "chuchote": "WHISPER", "vous chuchote": "WHISPER", "susurra": "WHISPER",
    "te susurra": "WHISPER", "gilde": "GUILD", "guilde": "GUILD", "hermandad": "GUILD",
    "gruppe": "PARTY", "groupe": "PARTY", "grupo": "PARTY", "schlachtzug": "RAID", "banda": "RAID",
    "offizier": "OFFICER", "officier": "OFFICER", "oficial": "OFFICER",
}


def parse_chat(line, record_id):
    line = _TIMESTAMP.sub("", line.strip().lstrip("\ufeff"), count=1)
    line = re.sub(r"\|c[\da-fA-F]{8}|\|r", "", line)
    line = re.sub(r"\|H[^|]*\|h(.*?)\|h", r"\1", line)
    line = re.sub(r"\|T[^|]*\|t|\|A[^|]*\|a", "", line)
    if match := _CHANNEL_LINE.fullmatch(line):
        channel, bracketed, plain, text = match.groups()
        channel = _CHANNELS.get(channel.casefold(), "CHANNEL:" + re.sub(r"^\d+\.\s*", "", channel))
    elif match := _SPOKEN.fullmatch(line):
        bracketed, plain, verb, text = match.groups()
        channel = _CHANNELS[verb.casefold()]
    elif match := _OUTGOING.fullmatch(line):
        bracketed, plain, text = match.groups()
        channel = "WHISPER_OUT"
    else:
        return None
    try:
        return Record("C", record_id, channel, bracketed or plain, "", text.strip()).validate()
    except ValueError:
        return None


class ChatLog:
    """Follow new complete UTF-8 lines. A new or rotated file starts at byte zero."""

    def __init__(self, path):
        self.path = Path(path)
        self.identity = None
        self.offset = 0
        self.anchor = b""
        self.skip_line = False
        self.generation = 0
        try:
            with self.path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                self.identity = (stat.st_dev, stat.st_ino)
                self.offset = stream.seek(0, os.SEEK_END)
                self.anchor = self._anchor(stream)
                self.skip_line = bool(self.anchor and not self.anchor.endswith(b"\n"))
        except FileNotFoundError:
            pass

    def _anchor(self, stream):
        size = min(self.offset, 64)
        stream.seek(self.offset - size)
        return stream.read(size)

    def read_new(self):
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            return []
        with stream:
            stat = os.fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino)
            if identity != self.identity or stat.st_size < self.offset or self._anchor(stream) != self.anchor:
                self.identity = identity
                self.generation += 1
                self.offset = 0
                self.skip_line = False
            stream.seek(self.offset)
            records = []
            # Bound each poll, including the memory used for a damaged or very long line.
            end = self.offset + 65536
            while self.offset < end:
                raw = stream.readline(8192)
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    if len(raw) < 8192:
                        break
                    self.skip_line = True
                elif self.skip_line:
                    self.skip_line = False
                else:
                    key = f"{identity}:{self.generation}:{self.offset}:".encode("ascii")
                    record_id = "log-" + hashlib.blake2s(key + raw, digest_size=16).hexdigest()
                    try:
                        row = parse_chat(raw.decode("utf-8"), record_id)
                    except UnicodeDecodeError:
                        row = None
                    if row:
                        records.append(row)
                self.offset = stream.tell()
            self.anchor = self._anchor(stream)
            return records
