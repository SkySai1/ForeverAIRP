import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from lupa.lua51 import LuaRuntime

from foreverairp.gui import App
from foreverairp.wire import Record, pack


ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "ForeverAIRP"


def incoming(text="For Azeroth!", id="one", channel="SAY", author="Thrall"):
    return Record("C", id, channel, author, "", text)


def translated(text="За Азерот!", id="one", channel="SAY", author="Thrall"):
    return Record("T", id, channel, author, "en", text)


def draft(text="В путь!", id="draft"):
    return Record("D", id, "", "", "ru", text)


class Game:
    def __init__(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.g = self.lua.globals()
        self.lua.execute((ROOT / "tests" / "wow.lua").read_text(encoding="utf-8"))
        self.addon = self.lua.table()
        for line in (ADDON / "ForeverAIRP.toc").read_text().splitlines():
            if line.endswith(".lua"):
                self.lua.execute((ADDON / line).read_text(encoding="utf-8"), "ForeverAIRP", self.addon)
        self.chat = self.g.ForeverAIRPTranslations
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
        self.command("import")
        self.field.edit(self.field, pack(rows))
        self.click(self.transfer, "Принять")

    def capture(self, text="Hello", author="Jaina", event="CHAT_MSG_SAY"):
        self.g.dispatch(event, text, author)


class GuiCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = App(self.root, self.directory)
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
