"""Local character profiles, selected dialogue and replayable clipboard results."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass

from .i18n import tr
from .wire import Result


@dataclass(frozen=True)
class Profile:
    character: str
    biography: str = ""
    style: str = ""
    lore: str = ""
    glossary: str = ""


class ContextStore:
    def __init__(self, directory):
        self.path = directory / "context.sqlite3"

    @contextmanager
    def database(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS profiles (
                    character TEXT PRIMARY KEY, biography TEXT NOT NULL, style TEXT NOT NULL,
                    lore TEXT NOT NULL, glossary TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS results (id TEXT PRIMARY KEY, request TEXT NOT NULL, packet TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS dialogue (
                    character TEXT, source_id TEXT, channel TEXT, author TEXT, original TEXT,
                    PRIMARY KEY (character, source_id)
                );
                CREATE INDEX IF NOT EXISTS conversation ON dialogue(character, channel, author);
            """)
            yield db

    def characters(self):
        with self.database() as db:
            return [row[0] for row in db.execute("SELECT character FROM profiles ORDER BY character")]

    @staticmethod
    def _profile(db, name):
        row = db.execute("SELECT biography, style, lore, glossary FROM profiles WHERE character=?", (name,)).fetchone()
        return Profile(name, *row) if row else Profile(name)

    def profile(self, name):
        with self.database() as db:
            return self._profile(db, name)

    def save_profile(self, profile):
        name, *notes = astuple(profile)
        if not name.strip() or len(name.encode()) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise ValueError(tr("Enter a character profile name (up to 128 bytes)."))
        if any(len(note.encode()) > 4096 for note in notes):
            raise ValueError(tr("Each profile field can contain up to 4096 UTF-8 bytes."))
        with self.database() as db:
            db.execute("INSERT OR REPLACE INTO profiles VALUES (?,?,?,?,?)", (name, *notes))

    @staticmethod
    def _cached(db, request):
        row = db.execute("SELECT request, packet FROM results WHERE id=?", (request.id,)).fetchone()
        if row:
            if row[0] != request.packet():
                raise ValueError(tr("This ID belongs to another request."))
            return Result.parse(row[1]).check_request(request)
        return None

    def recall(self, request):
        with self.database() as db:
            return self._cached(db, request)

    def process(self, request, generate):
        packet = request.packet()
        with self.database() as db:
            # One writer across companion instances. A crash rolls back both the result and the history.
            db.execute("BEGIN IMMEDIATE")
            cached = self._cached(db, request)
            if cached:
                return cached, False
            history = [message for turn in request.history for message in turn.messages(request.character)]
            if request.source_id:
                key = (request.character, request.source_id)
                line = (request.channel, request.author, request.original)
                previous = db.execute("SELECT channel, author, original FROM dialogue WHERE character=? AND source_id=?",
                                      key).fetchone()
                if previous and previous != line:
                    raise ValueError(tr("The source message ID already belongs to different text."))
                if not request.session_id and request.author.strip():
                    channels = (("WHISPER", "WHISPER_OUT") if request.channel in {"WHISPER", "WHISPER_OUT"}
                                else (request.channel, request.channel))
                    rows = db.execute("""
                        SELECT channel, original FROM dialogue WHERE character=? AND channel IN (?,?) AND author=?
                        AND source_id<>? ORDER BY rowid DESC LIMIT 8
                    """, (request.character, *channels, request.author, request.source_id)).fetchall()
                    history = [{"author": request.character if channel == "WHISPER_OUT" else request.author, "text": text}
                               for channel, text in reversed(rows)]
                db.execute("INSERT OR IGNORE INTO dialogue VALUES (?,?,?,?,?)", (*key, *line))
            profile = self._profile(db, request.character)
            result = generate(profile, history).check_request(request)
            db.execute("INSERT OR IGNORE INTO profiles VALUES (?,?,?,?,?)", astuple(profile))
            db.execute("INSERT INTO results VALUES (?,?,?)", (request.id, packet, result.packet()))
            return result, True
