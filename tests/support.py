import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lupa.lua51 import LuaRuntime

from foreverairp.gui import App
from foreverairp.i18n import set_language
from foreverairp.wire import REQUEST_MARK, Record, Request, pack


ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "ForeverAIRP"


def incoming(text="For Azeroth!", id="one", channel="SAY", author="Thrall"):
    return Record("C", id, channel, author, "", text)


def translated(text="За Азерот!", id="one", channel="SAY", author="Thrall"):
    return Record("T", id, channel, author, "en", text)


def draft(text="В путь!", id="draft"):
    return Record("D", id, "", "", "ru", text)


def request(operation="translate", id="req", source_id="line", character="Руна-Forever", original="Lok'tar!"):
    return Request(id, operation, source_id, character, "SAY" if source_id else "", "Thrall" if source_id else "",
                   original if source_id else "", "*Набиваю трубку табаком.*" if operation == "draft" else "")


class Game:
    def __init__(self, *, saved=None, before_load=None):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.g = self.lua.globals()
        self.lua.execute((ROOT / "tests" / "wow.lua").read_text(encoding="utf-8"))
        if saved is not None:
            self.g.ForeverAIRPDB = self.lua.table_from(saved)
        if before_load:
            self.lua.execute(before_load)
        self.addon = self.lua.table()
        for line in (ADDON / "ForeverAIRP.toc").read_text(encoding="utf-8").splitlines():
            if line.endswith(".lua"):
                self.lua.execute((ADDON / line).read_text(encoding="utf-8"), "ForeverAIRP", self.addon)
        self.g.dispatch("ADDON_LOADED", "ForeverAIRP")
        self.panel = self.g.ForeverAIRPTranslation
        self.source = self.g.ForeverAIRPSourceText
        self.technical = self.g.ForeverAIRPRequestText
        self.translation = self.g.ForeverAIRPTranslationText
        self.reply = self.g.ForeverAIRPReplyText
        self.reply_translation = self.g.ForeverAIRPReplyTranslationText
        self.chat = self.g.ForeverAIRPTranslations
        self.journal = self.g.ForeverAIRPJournal
        self.drafts = self.g.ForeverAIRPDraft
        self.transfer = self.g.ForeverAIRPTransfer
        self.field = self.child(self.transfer, "EditBox")
        self.editor = self.child(self.drafts, "EditBox")
        self.lines = self.child(self.chat, "ScrollingMessageFrame")

    def child(self, parent, kind, text=None):
        return self.g.child(parent, kind, text)

    def click(self, parent, label):
        button = self.child(parent, "Button", label)
        button.fire(button, "OnClick")

    def command(self, argument):
        self.g.SlashCmdList.FOREVERAIRP(argument)

    def receive(self, *rows):
        self.deliver(pack(rows))

    def deliver(self, packet):
        if packet.startswith("FARP1;"):
            self.command("legacyimport")
            self.field.edit(self.field, packet)
            self.click(self.transfer, self.addon.L("Accept"))
        else:
            self.command("import")
            if self.field.focus:
                self.field.edit(self.field, packet)
            else:
                self.translation.edit(self.translation, packet)

    def capture(self, text="Hello", author="Jaina", event="CHAT_MSG_SAY"):
        self.g.dispatch(event, text, author)

    def pen(self, index=None):
        self.g.clickMessage(self.g.ChatFrame1, index)


class MemoryClipboard:
    def __init__(self):
        self.version = 0
        self.text = None

    def put(self, text):
        self.version += 1
        self.text = text

    def sequence(self):
        return self.version

    def read(self):
        marked = isinstance(self.text, str) and self.text.startswith(REQUEST_MARK)
        return self.version, self.text if marked else None

    def replace(self, sequence, expected, result):
        if self.version != sequence or self.text != expected:
            return False
        self.put(result)
        return True


class GuiCase(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("foreverairp.i18n.system_language", return_value="ru"))
        self.addCleanup(set_language, "en")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = tk.Tk()
        self.root.bell = Mock()
        self.cues = self.enterContext(patch("foreverairp.gui.play_cue"))
        self.root.withdraw()
        self.clipboard = MemoryClipboard()
        self.app = App(self.root, self.directory, clipboard=self.clipboard)
        self.root.update_idletasks()
        self.addCleanup(self.app.close)

    def wait_for(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while not condition():
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail(f"Timed out waiting for Tk. Status: {self.app.status.get()}")
            time.sleep(0.005)

    def finish_job(self):
        self.wait_for(lambda: not self.app.busy)

    def heard(self):
        self.app.sounds.submit(lambda: None).result(2)
        return [call.args[0] for call in self.cues.call_args_list]
