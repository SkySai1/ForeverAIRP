import unittest
from dataclasses import replace

from foreverairp.wire import Request, Result
from support import Game


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.game.command("")
        self.view = self.game.addon.translationUI

    def click(self, label):
        self.game.click(self.game.panel, label)

    def write(self, text):
        self.game.source.edit(self.game.source, text)

    def prepare(self):
        self.click("Перевести")
        return Request.parse(self.game.technical.text)

    def paste(self, request, *texts):
        packet = Result(request.id, request.operation, request.source_id, "en", texts).packet()
        self.game.technical.edit(self.game.technical, packet)

    def test_empty_session_reuses_the_panel_and_focuses_the_manual_input(self):
        self.assertTrue(self.view.composeToggle.IsVisible(self.view.composeToggle))
        self.click("Своя реплика")
        self.assertTrue(self.game.source.focus and self.game.source.editable)
        self.assertEqual((self.view.sourceLabel.text, self.view.translationLabel.text), ("Ваш текст", "Перевод для чата"))
        self.assertFalse(self.game.journal.shown or self.game.drafts.shown or self.game.transfer.shown)
        self.assertFalse(self.game.reply.IsVisible(self.game.reply))
        self.write("\u3000")
        self.assertFalse(self.view.actions[1].enabled or self.view.send.enabled)
        self.click("Перевести")
        self.assertEqual(self.game.technical.text, "")
        self.click("К чату")
        self.assertTrue(self.view.emptyTitle.IsVisible(self.view.emptyTitle))
        self.assertFalse(self.game.source.editable)

    def test_request_contains_only_the_typed_utterance_and_reuses_the_pending_id(self):
        self.game.capture("Someone else's news", "Страж")
        self.game.pen()
        self.click("Своя реплика")
        text = 'FARP2;Q, пишу сам | 🍃, "Привет!"'
        self.write(text)
        query = self.prepare()
        self.assertEqual((query.operation, query.body, query.source_id, query.author, query.channel, query.original),
                         ("draft", text, "", "", "", ""))
        self.assertTrue(query.session_id)
        self.assertEqual(query.session_version, 1)
        self.assertFalse(query.history or query.share_history)
        self.assertTrue(self.game.technical.focus and self.game.technical.highlight)
        self.assertEqual(self.prepare(), query)

    def test_source_edit_invalidates_pending_output_and_wrong_packets_preserve_the_new_draft(self):
        self.click("Своя реплика")
        self.write("Один")
        first = self.prepare()
        self.write("Два")
        self.assertEqual(self.game.technical.text, "")
        self.paste(first, "One")
        self.assertFalse(self.view.send.enabled)
        self.assertEqual((self.game.source.text, self.game.translation.text), ("Два", ""))
        second = self.prepare()
        self.paste(second, "Two")
        self.game.translation.edit(self.game.translation, "Two, please.")
        self.paste(first, "One")
        self.paste(second, "Two")
        self.paste(replace(second, id="foreign"), "Other")
        self.assertEqual((self.game.source.text, self.game.translation.text), ("Два", "Two, please."))
        self.assertEqual(self.game.g.sent, 0)

    def test_incoming_reply_and_own_draft_can_finish_in_either_view(self):
        self.game.capture("Tea?", "Страж")
        self.game.pen()
        self.click("Ответить RP")
        incoming = Request.parse(self.game.technical.text)
        self.click("Своя реплика")
        self.write("Я ищу кузнеца.")
        own = self.prepare()
        self.paste(incoming, "Чай?", "*Nods.*", "*Кивает.*")
        self.assertEqual((self.game.source.text, self.game.translation.text), (own.body, ""))
        self.click("К чату")
        self.game.reply.edit(self.game.reply, "Yes, with honey.")
        self.paste(own, "I'm looking for the smith.")
        self.assertEqual((self.game.source.text, self.game.translation.text, self.game.reply.text),
                         (incoming.original, "Чай?", "Yes, with honey."))
        self.click("Своя реплика")
        self.assertEqual((self.game.source.text, self.game.translation.text), (own.body, "I'm looking for the smith."))
        self.assertEqual(len(self.game.addon.journal), 1)

    def test_identical_input_in_two_tabs_and_collapse_keep_independent_results(self):
        self.click("Своя реплика")
        self.write("Привет")
        first = self.prepare()
        self.click("–")
        self.click("+")
        self.assertEqual(self.game.technical.text, first.packet())
        self.click("+")
        self.click("Своя реплика")
        self.write(first.body)
        second = self.prepare()
        self.assertNotEqual(first.session_id, second.session_id)
        self.assertNotEqual(first.id, second.id)
        self.paste(first, "Hi")
        self.paste(second, "Hello")
        self.click("Сеанс 1")
        self.assertEqual(self.game.translation.text, "Hi")
        self.click("Сеанс 2")
        self.assertEqual(self.game.translation.text, "Hello")

    def test_invalid_input_and_temporarily_unavailable_character_can_be_corrected_in_place(self):
        self.click("Своя реплика")
        for invalid in ("я" * 1025, "a\nb", "a\x7fb"):
            self.write(invalid)
            self.click("Перевести")
            self.assertEqual((self.game.source.text, self.game.technical.text), (invalid, ""))
            self.assertFalse(self.view.send.enabled)
            self.assertIsNone(self.game.addon.lastRequest)
        text = "🍃" * 512
        self.write(text)
        self.game.lua.execute("localName = UnitName; UnitName = function() return SECRET end")
        self.click("Перевести")
        self.assertEqual(self.game.technical.text, "")
        self.assertIn("Имя", self.view.status.text)
        self.game.lua.execute("UnitName = localName")
        self.assertEqual(self.prepare().body, text)

    def test_only_a_successfully_staged_edit_enters_history_and_context(self):
        self.click("Своя реплика")
        share = self.view.share
        share.fire(share, "OnClick")
        self.write("Доброе утро!")
        first = self.prepare()
        self.paste(first, "Good morning!")
        self.click("История")
        history = self.game.g.ForeverAIRPConversationLines
        self.assertIn("пока нет", history.messages[1])
        self.game.translation.edit(self.game.translation, "/say now")
        self.click("Отправить в чат")
        self.assertIsNone(self.game.g.activeChat)
        self.assertIn("пока нет", history.messages[1])
        self.game.translation.edit(self.game.translation, "Morning, friend!")
        self.click("Отправить в чат")
        self.assertEqual((self.game.g.activeChat.text, self.game.g.sent), ("Morning, friend!", 0))
        self.assertEqual(list(history.messages.values()), [first.character + " · Morning, friend!"])
        self.assertEqual(self.prepare(), first)
        self.click("Написать ещё")
        self.assertTrue(self.game.source.focus)
        self.assertEqual((self.game.source.text, self.game.translation.text, self.game.technical.text), ("", "", ""))
        self.write("Пойдём?")
        next_query = self.prepare()
        self.assertEqual([(t.author, t.original, t.reply) for t in next_query.history], [(first.character, "Morning, friend!", "")])
        self.game.capture("Yes?", "Страж")
        self.game.pen()
        self.assertEqual(self.prepare().history, next_query.history)
        share.fire(share, "OnClick")
        self.assertFalse(Request.parse(self.game.technical.text).history)
        self.click("Своя реплика")
        self.assertEqual(self.game.technical.text, "")
        self.assertFalse(self.prepare().history)

    def test_long_translated_message_uses_manual_chat_parts_without_duplicate_history(self):
        self.click("Своя реплика")
        self.write("Листья")
        query = self.prepare()
        text = "🍃" * 74 + "|"
        self.paste(query, text)
        self.click("Отправить в чат")
        editor = self.game.g.activeChat
        first = editor.text
        self.assertLessEqual(len(first.encode()), 255)
        self.assertFalse(self.view.writeNext.shown)
        self.click("Отправить в чат")
        self.assertEqual(editor.text, first)
        editor.SetText(editor, "")
        self.click("Отправить в чат")
        self.assertEqual(first + editor.text, text.replace("|", "||"))
        self.assertTrue(self.view.writeNext.shown)
        self.click("История")
        self.assertEqual(len(self.game.g.ForeverAIRPConversationLines.messages), 1)
        self.assertEqual(self.game.g.sent, 0)

    def test_existing_chat_input_and_repeated_insert_are_preserved(self):
        self.click("Своя реплика")
        self.write("Добрый вечер")
        self.paste(self.prepare(), "Good evening.")
        self.game.g.ChatFrameUtil.OpenChat("Unfinished guild message", self.game.g.ChatFrame1)
        editor = self.game.g.activeChat
        self.click("Отправить в чат")
        self.assertEqual(editor.text, "Unfinished guild message")
        self.assertFalse(self.view.writeNext.shown)
        editor.SetText(editor, "")
        self.click("Отправить в чат")
        self.click("Отправить в чат")
        self.assertEqual((editor.text, self.game.g.sent), ("Good evening.", 0))

    def test_an_explicit_new_message_with_identical_text_has_its_own_request(self):
        self.click("Своя реплика")
        self.write("Привет")
        first = self.prepare()
        self.paste(first, "Hi")
        self.click("Отправить в чат")
        self.click("Написать ещё")
        self.write(first.body)
        second = self.prepare()
        self.assertEqual(replace(second, id=first.id), first)
        self.assertNotEqual(first.id, second.id)
        self.paste(first, "Hi")
        self.assertEqual(self.game.translation.text, "")
        self.paste(second, "Hello")
        self.assertEqual(self.game.translation.text, "Hello")
        self.assertEqual(self.prepare(), second)

    def test_chat_pencil_and_export_keep_the_original_chat_workflow_and_unsent_input(self):
        self.click("Своя реплика")
        self.write("Черновик без запроса")
        self.game.capture("Hello", "Страж")
        self.game.pen()
        self.assertEqual((self.game.source.text, self.view.sourceLabel.text), ("Hello", "Исходная реплика"))
        self.click("Своя реплика")
        self.game.command("export")
        exported = Request.parse(self.game.technical.text)
        self.assertEqual((exported.operation, exported.original), ("translate", "Hello"))
        self.click("Своя реплика")
        self.assertEqual(self.game.source.text, "Черновик без запроса")
        self.game.translation.edit(self.game.translation, "Too early")
        self.assertEqual(self.game.translation.text, "")
        self.assertFalse(self.view.send.enabled)

    def test_compose_switch_keeps_paged_tabs_and_both_arrows_reachable(self):
        for _ in range(6):
            self.click("+")
        self.click("<")
        controls = [*self.view.tabs.values(), self.view.add, self.view.back, self.view.forward, self.view.composeToggle]
        end = 0
        for button in controls:
            self.assertTrue(button.IsVisible(button))
            self.assertGreaterEqual(button.point[2], end)
            end = button.point[2] + button.width
        self.assertLessEqual(end, self.game.panel.width)
        self.click("Своя реплика")
        self.write("Черновик шестого сеанса")
        self.click(">")
        self.click("<")
        self.click("Сеанс 6")
        self.assertEqual(self.game.source.text, "Черновик шестого сеанса")
