import io
import json
import threading
import time
from functools import partial
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from foreverairp import plan
from foreverairp.providers import ChatGPTPlan
from foreverairp.wire import RESULT_MARK, Request
from support import Game, GuiCase


class ExchangeTests(GuiCase):
    def test_browser_sign_in_verifies_identity_before_loading_models_and_translating_game_chat(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        authorization = {}
        calls = []

        def browser(url):
            authorization.update(parse_qs(urlsplit(url).query))
            callback = urlsplit(authorization["redirect_uri"][0])
            connection = HTTPConnection(callback.hostname, callback.port, timeout=3)
            self.addCleanup(connection.close)
            fields = urlencode(dict(code="test-code", client_id="issued-client", state=authorization["state"][0]))
            connection.request("GET", callback.path + "?" + fields)
            return True

        def transport(req, **_):
            calls.append(req.full_url)
            if req.full_url == plan.TOKEN_URL:
                form = parse_qs(req.data.decode())
                self.assertEqual(form["redirect_uri"], authorization["redirect_uri"])
                self.assertEqual((form["client_id"], form["code"]), (["issued-client"], ["test-code"]))
                now = int(time.time())
                token = jwt.encode(dict(iss=plan.ISSUER, sub="test-player", aud="issued-client",
                                        iat=now + 3, nbf=now + 3, exp=now + 3600, nonce=authorization["nonce"][0]),
                                   private_key, algorithm="RS256", headers={"kid": "new-key"})
                data = dict(id_token=token, scope=plan.SCOPE, access_token="test-access", expires_in=3600)
            elif req.full_url == plan.ISSUER + "/.well-known/jwks.json":
                self.assertIsNone(req.get_header("Authorization"))
                self.assertEqual(req.get_header("Cache-control"), "no-cache")
                keys = [] if calls.count(req.full_url) == 1 else [{**public, "kid": "new-key", "use": "sig"}]
                data = {"keys": keys}
            else:
                self.assertEqual(req.get_header("Authorization"), "Bearer test-access")
                if req.full_url == ChatGPTPlan.URL + "/responses":
                    self.assertEqual(json.loads(req.data)["model"], "account-model")
                    delta = {"type": "response.output_text.delta", "delta": '{"language":"en","text":"Привет"}'}
                    return io.BytesIO(b"data: " + json.dumps(delta).encode()
                                      + b'\n\ndata: {"type":"response.completed"}\n\n')
                self.assertEqual(req.full_url, ChatGPTPlan.URL + "/models")
                data = {"models": [{"slug": "account-model", "display_name": "Test model", "visibility": "list"}]}
            return io.BytesIO(json.dumps(data).encode())

        saved = {}
        self.enterContext(patch.object(plan, "read_secret", side_effect=lambda path: saved.get(path, b"")))
        self.enterContext(patch.object(plan, "write_secret", side_effect=saved.__setitem__))
        self.enterContext(patch.object(plan, "authorization_code", partial(plan.authorization_code, open_browser=browser)))
        self.enterContext(patch("foreverairp.providers.open_url", side_effect=transport))
        self.app.sign_in()
        self.finish_job()
        self.assertEqual(self.app.values["plan_model"].get(), "account-model", self.app.status.get())
        self.assertEqual(plan.PlanSession(self.directory).token(), "test-access")
        game = Game()
        game.capture("Hello", "Jaina")
        game.pen()
        game.click(game.panel, "Перевести")
        self.clipboard.put(game.technical.text)
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        game.deliver(self.clipboard.text)
        self.assertEqual((game.translation.text, game.g.sent), ("Привет", 0))
        key_url = plan.ISSUER + "/.well-known/jwks.json"
        self.assertEqual(calls, [plan.TOKEN_URL, key_url, key_url,
                                 ChatGPTPlan.URL + "/models", ChatGPTPlan.URL + "/responses"])

    def test_french_game_request_through_http_has_copyable_metadata_in_russian_transaction_view(self):
        calls = self.connect_server(lambda *_: {"language": "fr", "text": "Привет, друг!"})
        game = Game(before_load='function GetLocale() return "frFR" end')
        game.capture("Salut, mon ami !", "Éloïse")
        game.pen()
        game.click(game.panel, "Traduire")
        packet = game.technical.text
        self.clipboard.put(packet)
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        key, = self.app.outgoing.get_children()
        log = self.app.transactions
        log.open(key)
        self.assertIn("Доставлено", log.heading.cget("text"))
        row = log.rows[key]
        self.assertEqual((row.original, row.author, row.request, row.result),
                         ("Salut, mon ami !", "Éloïse", packet, self.clipboard.text))
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            log.copy_buttons["result"].invoke()
        game.deliver(put.call_args.args[0])
        self.assertEqual((len(calls), game.translation.text, game.g.sent), (1, "Привет, друг!", 0))

    def test_chatgpt_plan_translates_the_selected_line_as_one_user_message(self):
        self.app.values["provider"].set("chatgpt")
        self.app.values["plan_model"].set("plan-model")
        self.app.plan_models = [("plan-model", "Plan Model")]
        self.app.plan = SimpleNamespace(token=lambda: "test-token")
        game = Game()
        game.capture('Hello, "Вера"!', "Страж")
        game.pen()
        game.click(game.panel, "Перевести")

        answer = {"language": "en", "text": "Привет, Вера!"}
        event = {"type": "response.output_text.delta", "delta": json.dumps(answer)}
        stream = b"data: " + json.dumps(event).encode() + b'\n\ndata: {"type":"response.completed"}\n\n'
        with patch("foreverairp.providers.open_url", return_value=io.BytesIO(stream)) as http:
            self.clipboard.put(game.technical.text)
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))

        payload = json.loads(http.call_args.args[0].data)
        self.assertEqual(len(payload["input"]), 1)
        message = payload["input"][0]
        self.assertEqual(message["role"], "user")
        self.assertEqual(json.loads(message["content"])["selected"],
                         {"channel": "SAY", "author": "Страж", "text": 'Hello, "Вера"!'})
        self.assertNotIn("Вера", payload["instructions"])
        game.deliver(self.clipboard.text)
        self.assertEqual(game.translation.text, answer["text"])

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

    def connect_server(self, respond):
        requests = []

        class CompatibleHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, data))
                content = json.loads(data["messages"][1]["content"])
                answer = respond(data["messages"][0]["content"], content)
                reply = json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}]}).encode()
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
        return requests

    def test_game_event_to_http_translation_and_reviewed_draft_in_chat(self):
        def respond(_, content):
            output = "*Packs the pipe with tobacco.*" if "utterance" in content else "За Азерот!"
            return {"language": "en", "text": output}

        requests = self.connect_server(respond)
        game = Game()
        game.capture("For Azeroth!", "Ира", "CHAT_MSG_GUILD")
        game.pen()
        game.click(game.panel, "Перевести")
        query = Request.parse(game.technical.text)
        self.clipboard.put(game.technical.text)
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(len(self.app.outputs), 1, self.app.status.get())
        game.deliver(self.clipboard.text)
        game.deliver(self.clipboard.text)
        self.assertEqual(list(game.lines.messages.values()), ["[GUILD] Ира (en): За Азерот!"])
        self.assertEqual(game.translation.text, "За Азерот!")
        self.assertFalse(game.chat.shown or game.drafts.shown)
        self.assertEqual(game.addon.history[1].requestID, query.id)
        self.assertEqual(len(game.addon.outbox), 0)
        self.app.values["rp"].set(True)
        game.command("journal")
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
        self.assertEqual(self.heard(), ["received", "ready"] * 2)

    def test_only_enabled_session_history_and_staged_reply_reach_the_model(self):
        def respond(_, content):
            return {"language": "en", "translation": "Перевод", "reply": "AI suggestion.",
                    "reply_translation": "Предложение ИИ."}

        calls = self.connect_server(respond)
        game = Game()
        share = game.g.ForeverAIRPShareHistory

        def send_packet():
            self.clipboard.put(game.technical.text)
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
            game.deliver(self.clipboard.text)
            return json.loads(calls[-1][1]["messages"][1]["content"])

        game.capture("Tea?", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.pen()
        game.click(game.panel, "Ответить")
        self.assertEqual(send_packet()["history"], [])
        game.reply.edit(game.reply, "Yes, with honey.")
        game.click(game.panel, "Отправить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("Yes, with honey.", 0))
        game.reply.edit(game.reply, "An unsent change")
        game.capture("Which honey?", "Бармен", "CHAT_MSG_SAY")
        game.pen()
        share.fire(share, "OnClick")
        game.click(game.panel, "Ответить")
        context = send_packet()
        self.assertEqual(context["history"], [{"author": "Страж", "text": "Tea?"},
                                              {"author": context["character"], "text": "Yes, with honey."}])
        self.assertEqual(context["selected"]["author"], "Бармен")
        share.fire(share, "OnClick")
        self.assertEqual(send_packet()["history"], [])
        game.click(game.panel, "+")
        game.capture("More tea?", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.pen()
        share.fire(share, "OnClick")
        game.click(game.panel, "Ответить")
        self.assertEqual(send_packet()["history"], [])

    def test_chat_pencil_to_http_plain_and_rp_replies_and_manual_chat_paste(self):
        def respond(instruction, payload):
            self.assertEqual(payload["selected"]["text"], "Tea?")
            self.assertEqual(payload["character"], "Руна Ветролист (EU)")
            reply = "*Raises a cup.*" if "royal court" in instruction else "Yes, please."
            translated = "*Поднимает чашку.*" if "royal court" in instruction else "Да, пожалуйста."
            return {"language": "en", "translation": "Чаю?", "reply": reply, "reply_translation": translated}

        calls = self.connect_server(respond)
        self.app.values["rp_prompt"].set("Speak as at the royal court.")
        game = Game()
        game.capture("Tea?", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.capture("Next!", "Капитан", "CHAT_MSG_YELL")
        game.pen(1)
        for label, expected, meaning in (("Ответить", "Yes, please.", "Да, пожалуйста."),
                                         ("Ответить RP", "*Raises a cup.*", "*Поднимает чашку.*")):
            game.click(game.panel, label)
            self.assertTrue(game.technical.focus and game.technical.highlight)
            packet = game.technical.text
            for _ in range(2):
                self.clipboard.put(packet)
                self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
                game.translation.edit(game.translation, self.clipboard.text)
                self.assertEqual((game.translation.text, game.reply.text, game.reply_translation.text),
                                 ("Чаю?", expected, meaning))
                self.assertTrue(game.reply.focus and game.reply.highlight)
            self.assertIsNone(game.g.activeChat)
        self.assertEqual(len(calls), 2)
        self.assertEqual(list(game.addon.drafts.values()), ["Yes, please.", "*Raises a cup.*"])
        self.clipboard.put(game.reply.text)
        game.g.ChatFrameUtil.OpenChat("", game.g.DEFAULT_CHAT_FRAME)
        game.g.activeChat.Insert(game.g.activeChat, self.clipboard.text)
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("*Raises a cup.*", 0))

    def test_edited_reply_returns_from_http_to_its_own_field_and_chat_uses_the_edit(self):
        def respond(_, content):
            if "utterance" in content:
                return {"language": "en", "text": "Только воду, пожалуйста."}
            return {"language": "en", "translation": "Чаю?", "reply": "With lemon.", "reply_translation": "С лимоном."}

        calls = self.connect_server(respond)
        game = Game()
        game.capture("Tea?", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.pen()
        game.click(game.panel, "Ответить RP")

        def exchange():
            game_packet = game.technical.text
            self.clipboard.put(game_packet)
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
            game.technical.edit(game.technical, self.clipboard.text)

        exchange()
        self.assertEqual(game.reply_translation.text, "С лимоном.")
        game.reply.edit(game.reply, "Just water, please.")
        self.assertEqual(game.reply_translation.text, "")
        game.click(game.panel, "Перевести ответ")
        for _ in range(2):
            exchange()
        self.assertEqual(len(calls), 2)
        user_data = json.loads(calls[1][1]["messages"][1]["content"])
        self.assertEqual((user_data["selected"]["text"], user_data["utterance"]), ("Tea?", "Just water, please."))
        self.assertEqual((game.translation.text, game.reply_translation.text), ("Чаю?", "Только воду, пожалуйста."))
        game.click(game.panel, "Отправить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("Just water, please.", 0))

    def test_standalone_composition_goes_through_clipboard_http_and_back_into_the_same_window(self):
        def respond(_, content):
            text = "Asseyez-vous près du feu." if content["utterance"] == "Садитесь у огня." else "Je vais chercher du thé."
            return {"language": "ru", "text": text}

        calls = self.connect_server(respond)
        self.app.values["target"].set("de")
        self.app.values["draft_target"].set("fr")
        self.app.values["rp"].set(False)
        game = Game()
        game.g.ForeverAIRPMinimapButton.fire(game.g.ForeverAIRPMinimapButton, "OnClick", "LeftButton")
        game.click(game.panel, "Своя реплика")

        def exchange(text):
            game.source.edit(game.source, text)
            game.click(game.panel, "Перевести")
            self.clipboard.put(game.technical.text)
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
            game.technical.edit(game.technical, self.clipboard.text)

        exchange("Садитесь у огня.")
        self.assertEqual((game.source.text, game.translation.text), ("Садитесь у огня.", "Asseyez-vous près du feu."))
        first = calls[0][1]["messages"]
        self.assertEqual(first[1]["role"], "user")
        self.assertNotIn("Садитесь", first[0]["content"])
        self.assertIn("into fr", first[0]["content"])
        self.assertNotIn("in-character", first[0]["content"])
        user = json.loads(first[1]["content"])
        self.assertEqual((user["utterance"], user["history"]), ("Садитесь у огня.", []))
        self.assertNotIn("selected", user)
        self.assertFalse(game.drafts.shown or game.journal.shown or game.transfer.shown)
        self.assertIsNone(game.g.activeChat)
        game.translation.edit(game.translation, "Venez près du feu.")
        game.click(game.panel, "Отправить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("Venez près du feu.", 0))
        game.click(game.panel, "Написать ещё")
        game.g.ForeverAIRPShareHistory.fire(game.g.ForeverAIRPShareHistory, "OnClick")
        exchange("Я принесу чай.")
        self.assertEqual(game.translation.text, "Je vais chercher du thé.")
        second = json.loads(calls[1][1]["messages"][1]["content"])
        self.assertEqual(second["history"], [{"author": user["character"], "text": "Venez près du feu."}])
        self.assertNotIn("selected", second)
        self.assertEqual(self.heard(), ["received", "ready"] * 2)

    def test_explicit_compose_styles_round_trip_through_lua_clipboard_and_http(self):
        style = "Говори голосом дозорной."

        def respond(instruction, content):
            text = "*Salutes.* I stand ready." if style in instruction else "I'm ready."
            return {"language": "ru", "text": text}

        calls = self.connect_server(respond)
        self.app.values["rp_prompt"].set(style)
        self.app.values["draft_target"].set("en")
        game = Game()
        game.capture("Ready?", "Дозорный")
        game.pen()
        game.click(game.panel, "Своя реплика")
        share = game.g.ForeverAIRPShareHistory
        share.fire(share, "OnClick")
        game.source.edit(game.source, "Я готова.")
        for action, auto, op, expected in (("Перевести", True, "draft", "I'm ready."),
                                           ("Перевести RP", False, "draft_rp", "*Salutes.* I stand ready.")):
            self.app.values["rp"].set(auto)
            game.click(game.panel, action)
            query = Request.parse(game.technical.text)
            self.assertEqual((query.operation, query.source_id), (op, ""))
            self.clipboard.put(query.packet())
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
            game.technical.edit(game.technical, self.clipboard.text)
            self.assertEqual((game.translation.text, game.source.text), (expected, "Я готова."))
            payload = json.loads(calls[-1][1]["messages"][1]["content"])
            self.assertEqual(payload["history"], [{"author": "Дозорный", "text": "Ready?"}])
            self.assertEqual(payload["utterance"], "Я готова.")
            self.assertNotIn("selected", payload)
        self.clipboard.put(query.packet())
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(len(calls), 2)
        game.technical.edit(game.technical, self.clipboard.text)
        self.assertIsNone(game.g.activeChat)
        game.click(game.panel, "Отправить в чат")
        self.assertEqual((game.g.activeChat.text, game.g.sent), ("*Salutes.* I stand ready.", 0))
