import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from foreverairp.wire import RESULT_MARK, Request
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
        game.command("legacyimport")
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
                content = json.loads(data["messages"][1]["content"])
                output = "*Packs the pipe with tobacco.*" if "utterance" in content else "За Азерот!"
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
        game.command("")
        game.click(game.journal, "Перевести")
        query = Request.parse(game.field.text)
        self.clipboard.put(game.field.text)
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(len(self.app.outputs), 1, self.app.status.get())
        game.deliver(self.clipboard.text)
        game.deliver(self.clipboard.text)
        self.assertEqual(list(game.lines.messages.values()), ["[GUILD] Ира (en): За Азерот!"])
        self.assertEqual(game.addon.history[1].requestID, query.id)
        self.assertEqual(len(game.addon.outbox), 0)
        self.app.values["rp"].set(True)
        editor = game.child(game.journal, "EditBox")
        editor.edit(editor, "*Набиваю трубку табаком.*")
        game.click(game.journal, "Своя реплика")
        self.clipboard.put(game.field.text)
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        game.deliver(self.clipboard.text)
        game.deliver(self.clipboard.text)
        self.assertEqual((len(game.addon.drafts), game.editor.text), (1, "*Packs the pipe with tobacco.*"))
        self.assertIsNone(game.g.activeChat)
        game.editor.edit(game.editor, "*Packs the old pipe with tobacco.*")
        game.click(game.drafts, "Вставить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("*Packs the old pipe with tobacco.*", 0))
        self.assertEqual([path for path, _ in requests], ["/v1/chat/completions"] * 2)
        self.assertEqual([req["messages"][1]["role"] for _, req in requests], ["user", "user"])
        outgoing = json.loads(requests[1][1]["messages"][1]["content"])
        self.assertEqual((outgoing["utterance"], outgoing["selected"]["author"]), ("*Набиваю трубку табаком.*", "Ира"))
        self.assertEqual(self.root.bell.call_count, 2)
