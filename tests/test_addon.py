import unittest

from foreverairp.wire import pack, unpack
from support import Game, draft, translated


class AddonCase(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.addon = self.game.addon
        self.receive_packet = self.addon["import"]


class CaptureTests(AddonCase):
    def test_event_exports_visible_text_and_author_as_utf8(self):
        self.game.capture(" |cffaacc00|Hitem:7|h[Меч]|h|r\nготов ", "Йорик")
        row, = unpack(self.addon.export())
        self.assertEqual((row.text, row.author, row.channel), ("[Меч] готов", "Йорик", "SAY"))

    def test_custom_channel_prefers_base_name(self):
        self.game.g.dispatch("CHAT_MSG_CHANNEL", "hello", "Me", "", "1. General", None, None, None, 1, "General")
        self.assertEqual(unpack(self.addon.export())[0].channel, "CHANNEL:General")

    def test_missing_and_protected_values_are_skipped(self):
        for text, author in [(None, "A"), ("hi", None), (self.game.g.SECRET, "A"), ("hi", "protected-value")]:
            self.game.capture(text, author)
        self.game.capture(event="CHAT_MSG_SYSTEM")
        self.assertEqual(self.addon.export(), "")

    def test_hidden_channel_name_falls_back_to_public_name(self):
        self.game.g.dispatch("CHAT_MSG_CHANNEL", "hi", "A", "", "Trade", None, None, None, 2, self.game.g.SECRET)
        self.assertEqual(unpack(self.addon.export())[0].channel, "CHANNEL:Trade")

    def test_repeated_export_retains_order_and_ids_and_caps_page(self):
        for i in range(10):
            self.game.capture(str(i))
        packet = self.addon.export()
        rows = unpack(packet)
        self.assertEqual([r.text for r in rows], list("01234567"))
        self.assertEqual(len({r.id for r in rows}), 8)
        self.assertEqual(self.addon.export(), packet)
        self.assertEqual(len(self.addon.outbox), 10)

    def test_queue_evicts_oldest_and_counts_loss(self):
        for i in range(123):
            self.game.capture(str(i))
        self.assertEqual((len(self.addon.outbox), self.addon.dropped, self.addon.outbox[1].text), (120, 3, "3"))

    def test_utf8_byte_limit_includes_exact_boundary(self):
        self.game.capture("界" * 682 + "ab")
        self.game.capture("界" * 683)
        self.game.lua.execute('dispatch("CHAT_MSG_SAY", string.char(255), "A")')
        row, = unpack(self.addon.export())
        self.assertEqual(len(row.text.encode()), 2048)

    def test_unicode_space_only_event_does_not_block_delivery_of_next_message(self):
        self.game.capture("\u00a0\u2003\u3000")
        self.game.capture("ready")
        row, = unpack(self.addon.export())
        self.assertEqual(row.text, "ready")


class ImportTests(AddonCase):
    def test_translation_acknowledges_only_matching_id(self):
        self.game.capture("one")
        self.game.capture("two")
        first, second = unpack(self.addon.export())
        packet = pack([translated(id=second.id)])
        self.assertEqual(self.receive_packet(packet), (1, None))
        self.assertEqual(unpack(self.addon.export()), [first])
        self.assertEqual(self.receive_packet(packet), (0, None))
        self.assertEqual(len(self.addon.history), 1)

    def test_bad_last_row_rolls_back_whole_batch(self):
        packet = pack([translated(), draft()])
        self.assertIsNone(self.receive_packet(packet[:-1] + "z"))
        self.assertEqual((len(self.addon.history), len(self.addon.drafts)), (0, 0))
        self.assertEqual(self.receive_packet(packet), (2, 1))

    def test_rejects_bad_version_type_and_row_count(self):
        packet = pack([draft()])
        for bad in (packet.replace("FARP1", "FARP2"), packet.replace(";D,", ";C,"), packet + ";",
                    "FARP1" + (";" + packet.split(";")[1]) * 9):
            with self.subTest(bad=bad):
                self.assertIsNone(self.receive_packet(bad))
        self.assertEqual(len(self.addon.drafts), 0)

    def test_control_bytes_and_invalid_utf8_fail_before_display(self):
        for encoded in ("00", "0a", "eda080", "e228a1", "f4908080", "c0ae", "e282"):
            with self.subTest(encoded=encoded):
                self.assertIsNone(self.receive_packet("FARP1;D,x,,,," + encoded))
        self.assertEqual(len(self.addon.drafts), 0)

    def test_split_without_spaces_respects_escaped_pipes_and_utf8(self):
        text = "🍃|界" * 110
        count, start = self.receive_packet(pack([draft(text)]))
        parts = list(self.addon.drafts.values())
        self.assertEqual((count, start, "".join(parts)), (1, 1, text))
        self.assertTrue(all(0 < len(part.replace("|", "||").encode()) <= 255 for part in parts))

    def test_same_id_is_scoped_by_kind_and_repeated_drafts_are_idempotent(self):
        packet = pack([translated(id="shared"), draft(id="shared"), draft(id="shared")])
        self.assertEqual(self.receive_packet(packet), (2, 1))
        self.assertEqual(self.receive_packet(packet), (0, None))
        self.assertEqual((len(self.addon.history), len(self.addon.drafts)), (1, 1))


class TranslationWindowTests(AddonCase):
    def test_legacy_export_highlights_the_repeatable_batch(self):
        self.game.command("history")
        self.game.capture()
        self.game.command("legacy")
        self.assertTrue(self.game.chat.shown and self.game.transfer.shown and self.game.field.highlight)
        self.assertEqual(self.game.field.text, self.addon.export())

    def test_render_escapes_wow_markup(self):
        self.game.receive(translated("Привет |Hitem:1|h", author="|r"))
        self.assertTrue(self.game.chat.shown)
        self.assertEqual(self.game.lines.messages[1], "[SAY] ||r (en): Привет ||Hitem:1||h")

    def test_filter_cycles_unique_channels_in_order_and_returns_to_all(self):
        self.game.receive(translated("one"), translated("two", "2", "GUILD"), translated("three", "3", "GUILD"))
        self.game.click(self.game.chat, "Все каналы")
        self.assertEqual(len(self.game.lines.messages), 2)
        self.game.click(self.game.chat, "GUILD")
        self.assertEqual(len(self.game.lines.messages), 1)
        self.game.click(self.game.chat, "SAY")
        self.assertEqual(len(self.game.lines.messages), 3)

    def test_filter_persists_on_import_and_replay(self):
        self.game.receive(translated("one"))
        self.game.click(self.game.chat, "Все каналы")
        self.game.receive(translated("two", "2", "GUILD"), translated("three", "3"))
        self.game.receive(translated("three", "3"))
        self.assertEqual(list(self.game.lines.messages.values()), ["[SAY] Thrall (en): one", "[SAY] Thrall (en): three"])

    def test_invalid_import_leaves_result_field_ready_for_correction(self):
        self.game.capture()
        self.game.pen()
        self.game.command("import")
        self.game.translation.edit(self.game.translation, "invalid")
        self.assertTrue(self.game.panel.shown and self.game.translation.focus)
        self.assertEqual(self.game.translation.text, "")
        self.assertFalse(self.game.chat.shown)
        self.assertFalse(self.game.lines.messages[1])

    def test_scrolls_both_directions(self):
        lines = self.game.lines
        for delta, direction in [(1, "up"), (-1, "down")]:
            lines.fire(lines, "OnMouseWheel", delta)
            self.assertEqual(lines.direction, direction)


class DraftWindowTests(AddonCase):
    def test_import_opens_first_new_draft_and_retains_edits(self):
        self.game.receive(draft("one"))
        self.game.editor.edit(self.game.editor, "my edit")
        self.game.receive(draft("two", "2"))
        self.assertTrue(self.game.drafts.shown)
        self.assertEqual(self.game.editor.text, "two")
        self.game.click(self.game.drafts, "<")
        self.assertEqual(self.game.editor.text, "my edit")

    def test_navigation_clamps_at_both_ends(self):
        self.game.receive(draft("one"), draft("two", "2"))
        for button, expected in [("<", "one"), (">", "two"), (">", "two"), ("<", "one")]:
            self.game.click(self.game.drafts, button)
            self.assertEqual(self.game.editor.text, expected)

    def test_insert_opens_chat_with_literal_text_and_never_sends(self):
        self.game.receive(draft("|r Текст"))
        self.game.click(self.game.drafts, "Вставить в чат")
        self.assertEqual(self.game.g.activeChat.text, "||r Текст")
        self.assertTrue(self.game.g.activeChat.focus)
        self.assertEqual(self.game.g.sent, 0)

    def test_insert_appends_to_existing_chat_without_changing_channel(self):
        self.game.g.ChatFrameUtil.OpenChat("Before ", None)
        box = self.game.g.activeChat
        box.channel = "GUILD"
        self.game.receive(draft("after"))
        self.game.click(self.game.drafts, "Вставить в чат")
        self.assertEqual((box.text, box.channel, self.game.g.sent), ("Before after", "GUILD", 0))

    def test_edited_slash_command_and_overlong_line_leave_chat_alone(self):
        self.game.receive(draft())
        for text in ("   /logout", "я" * 128, "  "):
            self.game.editor.edit(self.game.editor, text)
            self.game.click(self.game.drafts, "Вставить в чат")
            self.assertIsNone(self.game.g.activeChat)
        self.assertEqual(self.game.g.sent, 0)

    def test_existing_command_and_protected_input_are_preserved(self):
        self.game.receive(draft())
        for text in ("/w Jaina ", "protected-value"):
            self.game.g.ChatFrameUtil.OpenChat(text, None)
            self.game.click(self.game.drafts, "Вставить в чат")
            self.assertEqual(self.game.g.activeChat.text, text)

    def test_packet_replay_keeps_current_draft_position(self):
        rows = (draft("one"), draft("two", "2"))
        self.game.receive(*rows)
        self.game.click(self.game.drafts, ">")
        self.game.receive(*rows)
        self.assertEqual((self.game.editor.text, len(self.addon.drafts)), ("two", 2))
