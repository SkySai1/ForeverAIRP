import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from support import Game, GuiCase


class ExchangeTests(GuiCase):
    def test_log_follow_delivers_new_unicode_lines_and_translations_to_addon(self):
        game = Game()
        path = self.directory / "WoWChatLog.txt"
        path.write_bytes(b"Old says: old\n")
        self.app.values["log_path"].set(str(path))
        self.app.toggle_log()
        self.wait_for(lambda: self.app.status.get().startswith("Ожидание"))
        with path.open("ab") as stream:
            stream.write("[Guild] [Ира]: Hello\r\n".encode())
        self.wait_for(lambda: len(self.app.inbox.records) == 1)
        self.app.toggle_log()
        self.app.values["server_model"].set("test-model")
        with patch("foreverairp.providers.CompatibleServer.complete", return_value='{"language":"en","text":"Привет"}'):
            self.app.translate()
            self.finish_job()
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.app.copy()
        game.command("import")
        game.field.edit(game.field, put.call_args.args[0])
        game.click(game.transfer, "Принять")
        self.assertEqual(list(game.lines.messages.values()), ["[GUILD] Ира (en): Привет"])
        self.assertEqual(game.addon.history[1].id, next(iter(self.app.inbox.records)))

    def test_game_event_to_http_translation_and_reviewed_draft_in_chat(self):
        game = Game()
        requests = []

        class CompatibleHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, data))
                output = "За Азерот!" if data["messages"][1]["content"] == "For Azeroth!" else "Light guide us!"
                reply = json.dumps({"choices": [{"message": {"content": json.dumps({"language": "en", "text": output})}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), CompatibleHandler))
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        self.app.values["base_url"].set(f"http://127.0.0.1:{server.server_port}/v1")
        self.app.values["server_model"].set("test-model")
        game.capture("For Azeroth!", "Ира", "CHAT_MSG_GUILD")
        game.command("export")
        with patch.object(self.root, "clipboard_get", return_value=game.field.text):
            self.app.paste()
            self.app.paste()
        self.app.translate()
        self.finish_job()
        self.assertEqual(len(self.app.outputs), 1, self.app.status.get())

        def deliver():
            with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as clipboard:
                self.app.copy()
            game.command("import")
            game.field.edit(game.field, clipboard.call_args.args[0])
            game.field.fire(game.field, "OnEnterPressed")

        deliver()
        deliver()
        self.assertEqual(list(game.lines.messages.values()), ["[GUILD] Ира (en): За Азерот!"])
        self.assertEqual(len(game.addon.outbox), 0)
        self.app.values["rp"].set(True)
        self.app.editor.insert("1.0", "В добрый путь.")
        self.app.draft()
        self.finish_job()
        deliver()
        deliver()
        self.assertEqual((len(game.addon.drafts), game.editor.text), (1, "Light guide us!"))
        self.assertIsNone(game.g.activeChat)
        game.editor.edit(game.editor, "Light guide us, friend!")
        game.click(game.drafts, "Вставить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("Light guide us, friend!", 0))
        self.assertEqual([path for path, _ in requests], ["/v1/chat/completions"] * 2)
        self.assertEqual([req["messages"][1]["role"] for _, req in requests], ["user", "user"])
