import unittest
from dataclasses import replace

from foreverairp.wire import MAX_PACKET, Request, Result, pack
from support import Game, draft, request


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.game.command("journal")

    def action(self, label):
        self.game.click(self.game.journal, label)
        return Request.parse(self.game.field.text)

    def test_selected_player_line_stays_selected_when_npc_speaks(self):
        self.game.capture("One")
        self.game.capture("Two")
        self.game.click(self.game.journal, "[SAY] Jaina · One")
        self.game.capture("Three", "Страж", "CHAT_MSG_MONSTER_SAY")
        chosen = self.action("Объяснить")
        self.assertEqual((chosen.operation, chosen.original, chosen.character), ("explain", "One", "Руна Ветролист (EU)"))
        self.assertTrue(self.game.field.highlight)

    def test_last_page_tracks_npc_dialogue_and_older_pages_keep_original_order(self):
        for i in range(12):
            self.game.capture(str(i), "Страж", "CHAT_MSG_MONSTER_WHISPER")
        self.assertEqual(self.action("Перевести").channel, "NPC_WHISPER")
        self.game.click(self.game.journal, "<")
        self.assertEqual(self.action("Варианты ответа").original, "5")
        self.game.click(self.game.journal, "Последняя")
        self.assertEqual(self.action("Объяснить").original, "11")

    def test_distinct_operations_share_source_and_reuse_unfinished_requests(self):
        self.game.capture("Привет, |друг; 🐉")
        translate = self.action("Перевести")
        explain = self.action("Объяснить")
        self.assertNotEqual(translate.id, explain.id)
        self.assertEqual((translate.source_id, translate.original), (explain.source_id, "Привет, |друг; 🐉"))
        self.assertEqual(self.action("Перевести"), translate)
        self.game.click(self.game.journal, "Повторить запрос")
        self.assertEqual(self.game.field.text, translate.packet())

    def test_standalone_draft_preserves_emote_and_requires_nonempty_body(self):
        self.game.click(self.game.journal, "Своя реплика")
        self.assertEqual(self.game.field.text, "")
        editor = self.game.child(self.game.journal, "EditBox")
        editor.edit(editor, "*Набиваю трубку табаком.*")
        row = self.action("Своя реплика")
        self.assertEqual((row.source_id, row.original, row.body), ("", "", "*Набиваю трубку табаком.*"))
        self.game.capture("Tea?")
        linked = self.action("Своя реплика")
        self.assertEqual((linked.original, linked.body), ("Tea?", row.body))

    def test_clear_selection_allows_voice_without_forwarding_other_players(self):
        self.game.capture()
        self.game.click(self.game.journal, "Без контекста реплики")
        self.assertEqual(self.action("Голос").source_id, "")
        self.game.click(self.game.journal, "Перевести")
        self.assertEqual(self.game.field.text, "")

    def test_missing_character_and_oversize_utf8_draft_create_no_request(self):
        self.game.capture()
        editor = self.game.child(self.game.journal, "EditBox")
        editor.edit(editor, "界" * 683)
        self.game.click(self.game.journal, "Своя реплика")
        self.assertIsNone(self.game.addon.lastRequest)
        self.game.lua.execute('UnitName = function() return SECRET end')
        self.game.click(self.game.journal, "Перевести")
        self.assertIsNone(self.game.addon.lastRequest)


class CorrelationTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.game.capture("Hello")
        self.game.command("export")
        self.request = Request.parse(self.game.technical.text)
        self.result = Result(self.request.id, "translate", self.request.source_id, "en", ("Привет",))
        self.receive = self.game.addon["import"]

    def test_foreign_request_wrong_operation_and_wrong_source_are_rejected(self):
        for bad in (replace(self.result, id="unknown"), replace(self.result, operation="explain"),
                    replace(self.result, source_id="other"), self.request):
            self.game.deliver(bad.packet())
            self.assertTrue(self.game.panel.shown)
            self.assertEqual(self.game.translation.text, "")
        self.assertEqual((len(self.game.addon.history), len(self.game.addon.outbox)), (0, 1))

    def test_first_result_is_idempotent_and_conflicting_replay_cannot_replace_it(self):
        self.game.deliver(self.result.packet())
        self.game.deliver(self.result.packet())
        self.game.deliver(replace(self.result, texts=("Чужой ответ",)).packet())
        row = self.game.addon.history[1]
        self.assertEqual((len(self.game.addon.history), row.requestID, row.text), (1, self.request.id, "Привет"))
        self.assertEqual((len(self.game.addon.journal), len(self.game.addon.outbox)), (1, 0))
        self.assertEqual(self.game.translation.text, "Привет")

    def test_out_of_order_results_keep_the_original_author_and_line(self):
        self.game.capture("Well?", "Анна", "CHAT_MSG_GUILD")
        self.game.command("journal")
        self.game.click(self.game.journal, "Объяснить")
        other = Request.parse(self.game.field.text)
        self.game.deliver(Result(other.id, other.operation, other.source_id, "ru", ("Объяснение",)).packet())
        self.game.deliver(self.result.packet())
        self.assertEqual([self.game.addon.history[i].author for i in (1, 2)], ["Анна", "Jaina"])
        self.assertIn("Объяснение", self.game.lines.messages[1])
        self.assertEqual(self.game.addon.outbox[1].id, other.source_id)

    def test_invalid_last_variant_rolls_back_all_then_player_chooses_and_edits_second(self):
        self.game.command("journal")
        self.game.click(self.game.journal, "Варианты ответа")
        q = Request.parse(self.game.field.text)
        result = Result(q.id, q.operation, q.source_id, "en", ("A", "B | C", "D"))
        self.game.deliver(result.packet()[:-2] + "ff")
        self.assertEqual(len(self.game.addon.drafts), 0)
        self.game.deliver(result.packet())
        self.game.click(self.game.drafts, ">")
        self.assertIn("Вариант 2", self.game.addon.draftLabels[2])
        self.assertEqual(self.game.editor.text, "B | C")
        self.game.deliver(result.packet())
        self.assertIsNone(self.game.g.activeChat)
        self.game.editor.edit(self.game.editor, "B | edited")
        self.game.click(self.game.drafts, "Вставить в чат")
        self.assertEqual((self.game.g.activeChat.text, self.game.g.sent), ("B || edited", 0))

    def test_unmatched_old_format_requires_explicit_legacy_import(self):
        packet = pack([draft()])
        self.game.command("import")
        self.game.translation.edit(self.game.translation, packet)
        self.assertTrue(self.game.panel.shown)
        self.assertEqual(len(self.game.addon.drafts), 0)
        self.game.deliver(packet)
        self.assertEqual(len(self.game.addon.drafts), 1)

    def test_evicted_source_can_receive_pending_translation_without_changing_new_selection(self):
        for i in range(121):
            self.game.capture(str(i))
        self.game.pen()
        self.game.deliver(self.result.packet())
        self.assertEqual(self.game.addon.history[1].author, "Jaina")
        self.game.command("export")
        self.assertEqual(Request.parse(self.game.technical.text).original, "120")

    def test_legacy_client_chat_functions_insert_without_sending(self):
        self.game.lua.execute("ChatEdit_GetActiveWindow = ChatFrameUtil.GetActiveWindow; "
                              "ChatFrame_OpenChat = ChatFrameUtil.OpenChat; ChatFrameUtil = nil")
        self.game.receive(draft())
        self.game.click(self.game.drafts, "Вставить в чат")
        self.assertEqual((self.game.g.activeChat.text, self.game.g.sent), ("В путь!", 0))


class PacketTests(unittest.TestCase):
    def test_direction_exact_marker_and_single_envelope_are_required(self):
        packet = request().packet()
        for bad in (" " + packet, packet + ";", packet + ";" + packet, packet.replace("FARP2;Q", "FARP2;R"),
                    packet.replace("FARP2", "FARP3"), packet + "f" * MAX_PACKET):
            with self.subTest(bad=bad[:12]), self.assertRaises(ValueError):
                Request.parse(bad)

    def test_standalone_only_for_player_operations(self):
        for op in ("translate", "explain", "suggest", "reply", "reply_rp"):
            with self.subTest(op=op), self.assertRaises(ValueError):
                request(op, source_id="").packet()
        for op in ("voice", "draft"):
            row = request(op, source_id="")
            self.assertEqual(Request.parse(row.packet()), row)
            with self.assertRaises(ValueError):
                replace(row, author="Someone").packet()

    def test_byte_bounds_punctuation_and_invalid_utf8(self):
        row = replace(request("draft"), body="界" * 681 + ";,|ab")
        self.assertEqual(Request.parse(row.packet()), row)
        with self.assertRaises(ValueError):
            replace(row, body=row.body + "x").packet()
        for bad in ("ff", "00", "e282", "1", "zz"):
            with self.subTest(field=bad), self.assertRaises(ValueError):
                Request.parse(row.packet().rsplit(",", 1)[0] + "," + bad)

    def test_unsupported_operation_or_extra_user_input_is_rejected(self):
        for row in (replace(request(), operation="anything"), replace(request("voice"), body="surprise"),
                    replace(request("draft"), body="\u3000"), replace(request(), id="id;2")):
            with self.assertRaises(ValueError):
                row.packet()

    def test_option_order_cardinality_and_duplicates(self):
        row = Result("q", "suggest", "s", "ru", ("в лес", "в горы", "домой"))
        self.assertEqual(Result.parse(row.packet()), row)
        for texts in (("x",), ("x", "y", "x"), ("x", "", "y"), ("x", "y", "z", "w")):
            with self.subTest(texts=texts), self.assertRaises(ValueError):
                replace(row, texts=texts).packet()

    def test_combined_results_accept_legacy_pair_and_three_bounded_fields_in_order(self):
        for operation in ("reply", "reply_rp"):
            result = Result("q", operation, "s", "en", ("я" * 1024, "Ответ"))
            self.assertEqual(Result.parse(result.packet()), result)
            extended = replace(result, texts=(*result.texts, "Перевод ответа"))
            self.assertEqual(Result.parse(extended.packet()), extended)
            for texts in (("x",), ("x", "y", "z", "w"), ("x", " "), ("x", "я" * 1025),
                          ("x", "y", " "), ("x", "y", "я" * 1025)):
                with self.subTest(operation=operation, count=len(texts)), self.assertRaises(ValueError):
                    replace(result, texts=texts).packet()
