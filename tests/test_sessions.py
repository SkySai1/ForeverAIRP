import math
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from foreverairp.context import ContextStore
from foreverairp.wire import MAX_PACKET, DialogueTurn, Request, Result
from support import ADDON, Game, request


class PanelCase(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.panel = self.game.panel
        self.g = self.game.g
        self.share = self.g.ForeverAIRPShareHistory
        self.history = self.g.ForeverAIRPConversationLines

    def click(self, label):
        self.game.click(self.panel, label)

    def select(self, text="Tea?", author="Страж", event="CHAT_MSG_MONSTER_SAY"):
        self.game.capture(text, author, event)
        self.game.pen()

    def prepare(self, button="Ответить"):
        self.click(button)
        return Request.parse(self.game.technical.text)

    def result(self, query, *texts):
        self.game.deliver(Result(query.id, query.operation, query.source_id, "en", texts).packet())

    def edit(self, text):
        self.game.reply.edit(self.game.reply, text)


class SessionWindowTests(PanelCase):
    def test_first_activation_by_map_and_pencil_uses_one_tab(self):
        self.assertFalse(self.panel.shown)
        icon = self.g.ForeverAIRPMinimapButton
        icon.fire(icon, "OnClick", "LeftButton")
        first_tab = self.game.child(self.panel, "Button", "Сеанс 1")
        self.assertTrue(first_tab.enabled and first_tab.mark.shown)
        self.select()
        first = self.prepare()
        self.select("Another?", "Анна", "CHAT_MSG_SAY")
        second = self.prepare()
        self.assertEqual(first.session_id, second.session_id)
        self.assertNotEqual(first.source_id, second.source_id)
        self.assertFalse(self.g.ForeverAIRPSettings.shown)

    def test_tabs_restore_selected_text_technical_packet_and_unsent_edit(self):
        self.select()
        first = self.prepare()
        self.result(first, "Чай?", "Да.")
        self.edit("Спасибо!")
        self.click("+")
        self.assertEqual((self.game.source.text, self.game.technical.text, self.game.reply.text), ("", "", ""))
        self.game.pen(1)
        second = self.prepare()
        self.assertNotEqual(first.session_id, second.session_id)
        self.assertNotEqual(first.id, second.id)
        self.click("Сеанс 1")
        self.assertEqual((self.game.technical.text, self.game.reply.text), (first.packet(), "Спасибо!"))

    def test_close_then_pencil_starts_new_session_and_keeps_old_history_in_its_tab(self):
        self.select("First")
        first = self.prepare()
        self.click("")
        self.select("Second")
        self.assertNotEqual(first.session_id, self.prepare().session_id)
        self.click("История")
        self.assertEqual(list(self.history.messages.values()), ["Страж · Second"])
        self.click("Сеанс 1")
        self.assertEqual(list(self.history.messages.values()), ["Страж · First"])

    def test_many_tabs_remain_reachable_in_both_directions(self):
        self.select("First")
        first = self.prepare()
        for i in range(5):
            self.click("+")
            self.select(str(i))
        self.click("<")
        self.click("Сеанс 1")
        self.assertEqual(self.game.technical.text, first.packet())
        self.click(">")
        self.click("Сеанс 6")
        self.assertEqual(self.game.source.text, "4")

    def test_late_reply_to_another_tab_updates_only_its_original_line(self):
        self.select()
        first = self.prepare()
        self.click("+")
        self.game.pen(1)
        second = self.prepare()
        self.result(first, "Первый", "Старый ответ")
        self.assertEqual((self.game.reply.text, self.game.technical.text), ("", second.packet()))
        self.click("Сеанс 1")
        self.assertEqual(self.game.reply.text, "Старый ответ")

    def test_expired_request_releases_its_packet_but_keeps_the_tab_result(self):
        self.select()
        first = self.prepare()
        self.result(first, "Перевод", "Ответ")
        self.click("+")
        self.game.lua.execute('local addon = ...; for i = 1, 512 do addon.request("draft", nil, tostring(i)) end',
                              self.game.addon)
        self.click("Сеанс 1")
        self.assertEqual((self.game.technical.text, self.game.translation.text, self.game.reply.text), ("", "Перевод", "Ответ"))
        self.assertNotEqual(self.prepare().id, first.id)


class SessionDeletionTests(PanelCase):
    def delete(self):
        self.click("Удалить сеанс")
        self.g.answerPopup(True)

    def visible_tabs(self):
        return [tab.text for tab in self.game.addon.translationUI.tabs.values() if tab.shown]

    def test_cancel_keeps_selected_line_history_and_request(self):
        self.select()
        query = self.prepare()
        self.click("История")
        self.click("Удалить сеанс")
        self.assertIn("сеанс 1", self.g.popup.text)
        self.g.answerPopup(False)
        self.assertEqual(self.visible_tabs(), ["Сеанс 1"])
        self.assertEqual((self.game.technical.text, self.history.messages[1]), (query.packet(), "Страж · Tea?"))
        self.result(query, "Чай?", "Yes!")
        self.assertEqual(self.game.reply.text, "Yes!")

    def test_removing_middle_tab_preserves_numbers_paging_and_neighbor_drafts(self):
        self.game.command("")
        for number in range(2, 6):
            self.click("+")
            self.click("Своя реплика")
            self.game.source.edit(self.game.source, str(number))
        self.click("<")  # The third tab is now active.
        self.delete()
        self.assertEqual(self.visible_tabs(), ["Сеанс 1", "Сеанс 2", "Сеанс 4"])
        self.assertEqual(self.game.source.text, "4")
        self.click(">")
        self.assertEqual(self.game.source.text, "5")
        self.click("+")
        self.assertEqual(self.visible_tabs(), ["Сеанс 5", "Сеанс 6"])
        self.delete()
        self.assertEqual(self.game.source.text, "5")

    def test_removing_final_tab_opens_a_fresh_empty_conversation(self):
        self.select()
        self.share.fire(self.share, "OnClick")
        query = self.prepare()
        self.click("История")
        self.delete()
        self.assertEqual(self.visible_tabs(), ["Сеанс 2"])
        self.assertFalse(self.game.source.text or self.game.technical.text or self.share.checked)
        self.assertIn("пока нет", self.history.messages[1])
        self.assertIsNone(self.game.addon.lastRequest)
        self.game.pen()
        self.assertNotEqual(self.prepare().session_id, query.session_id)

    def test_deleted_requests_and_reviews_cannot_deliver_into_a_surviving_tab(self):
        self.select()
        deleted = self.prepare()
        self.edit("A review to forget")
        review = self.prepare("Перевести ответ")
        self.click("Своя реплика")
        self.game.source.edit(self.game.source, "До встречи")
        own = self.prepare("Перевести RP")
        self.click("+")
        self.game.pen()
        survivor = self.prepare()
        self.click("Сеанс 1")
        self.delete()
        for old, values in ((deleted, ("Old", "Wrong reply")), (review, ("Old review",)), (own, ("Old draft",))):
            self.result(old, *values)
            self.assertEqual(self.game.technical.text, survivor.packet())
            self.assertIn("Нет соответствующего запроса", self.game.addon.translationUI.status.text)
        self.assertEqual((len(self.game.addon.history), len(self.game.addon.drafts)), (0, 0))
        self.result(survivor, "Чай?", "Yes!")
        self.assertEqual(self.game.reply.text, "Yes!")

    def test_stale_confirmation_cannot_remove_the_newly_selected_tab(self):
        self.select()
        first = self.prepare()
        self.click("+")
        self.click("Удалить сеанс")
        dialog = self.g.popup
        self.click("Сеанс 1")
        self.assertIsNone(self.g.popup)
        self.g.StaticPopupDialogs[dialog.which].OnAccept(dialog, dialog.data)
        self.assertEqual(self.visible_tabs(), ["Сеанс 1", "Сеанс 2"])
        self.assertEqual(self.game.technical.text, first.packet())


class ModeSelectionTests(PanelCase):
    def assert_mode(self, own):
        layout = self.game.addon.translationUI
        for button, label, selected in ((layout.chatMode, "Реплика из чата", not own),
                                        (layout.ownMode, "Своя реплика", own)):
            self.assertTrue(button.IsVisible(button))
            self.assertEqual((button.text, button.mark.shown, button.locked), (label, selected, selected))
        self.assertEqual(self.panel.titleLabel.text, "Своя реплика" if own else "Перевод чата")

    def test_empty_tab_identifies_chat_mode_and_offers_both_choices(self):
        self.game.command("")
        self.assert_mode(False)
        self.click("Своя реплика")
        self.assert_mode(True)
        self.assertTrue(self.game.source.editable and self.game.source.focus)

    def test_reselecting_active_mode_keeps_the_request_selected(self):
        self.select()
        query = self.prepare()
        self.click("Реплика из чата")
        self.assertTrue(self.game.technical.focus and self.game.technical.highlight)
        self.assertEqual(self.game.technical.text, query.packet())
        self.click("Своя реплика")
        self.game.source.edit(self.game.source, "Черновик")
        self.click("Своя реплика")
        self.assert_mode(True)
        self.assertEqual(self.game.source.text, "Черновик")

    def test_each_session_restores_its_own_mode_indicator(self):
        self.game.command("")
        self.click("Своя реплика")
        self.click("+")
        self.assert_mode(False)
        self.click("Сеанс 1")
        self.assert_mode(True)
        self.click("Сеанс 2")
        self.assert_mode(False)

    def test_pencil_selects_chat_mode_and_preserves_unsent_own_text(self):
        self.game.command("")
        self.click("Своя реплика")
        self.game.source.edit(self.game.source, "Ещё пишу")
        self.select()
        self.assert_mode(False)
        self.assertEqual(self.game.source.text, "Tea?")
        self.click("Своя реплика")
        self.assert_mode(True)
        self.assertEqual(self.game.source.text, "Ещё пишу")

    def test_collapsed_title_identifies_mode_and_restore_keeps_both_choices(self):
        self.game.command("")
        self.click("Своя реплика")
        self.click("–")
        self.assertEqual(self.panel.titleLabel.text, "Своя реплика")
        self.click("+")
        self.assert_mode(True)


class CollapseTests(PanelCase):
    def test_collapse_leaves_title_and_restore_button_visible(self):
        self.select()
        self.click("–")
        self.assertTrue(self.panel.shown)
        self.assertLess(self.panel.height, 40)
        self.assertFalse(self.game.source.IsVisible(self.game.source))
        self.assertTrue(self.game.child(self.panel, "Button", "+").IsVisible(self.game.child(self.panel, "Button", "+")))

    def test_restore_keeps_all_four_fields_and_the_active_request(self):
        self.select()
        query = self.prepare()
        self.result(query, "Чай?", "Да!")
        self.edit("Да, пожалуйста.")
        self.click("–")
        self.click("+")
        self.assertEqual([field.text for field in (self.game.source, self.game.technical, self.game.translation, self.game.reply)],
                         [query.original, query.packet(), "Чай?", "Да, пожалуйста."])

    def test_minimap_restores_collapsed_session(self):
        self.select()
        query = self.prepare()
        self.click("–")
        icon = self.g.ForeverAIRPMinimapButton
        icon.fire(icon, "OnClick", "LeftButton")
        self.assertTrue(self.game.technical.IsVisible(self.game.technical))
        self.assertEqual(self.prepare(), query)

    def test_new_pencil_after_collapse_uses_the_same_session(self):
        self.select()
        query = self.prepare()
        self.click("–")
        self.select("More?")
        self.assertEqual(self.prepare().session_id, query.session_id)

    def test_hidden_results_do_not_expand_window_or_leave_a_typing_focus(self):
        self.select()
        query = self.prepare()
        self.click("История")
        self.click("–")
        self.assertFalse(self.game.technical.focus or self.g.ForeverAIRPConversationHistory.shown)
        packet = Result(query.id, query.operation, query.source_id, "en", ("Чай?", "Да")).packet()
        self.game.addon.receivePacket(packet, False)
        self.assertLess(self.panel.height, 40)
        self.click("+")
        self.assertEqual(self.game.reply.text, "Да")


class PanelErgonomicsTests(PanelCase):
    def test_empty_tab_explains_the_pencil_and_keeps_its_size_after_selection(self):
        self.game.command("")
        layout = self.game.addon.translationUI
        empty_height = self.panel.height
        self.assertTrue(layout.emptyTitle.IsVisible(layout.emptyTitle))
        self.assertIn("карандаш", layout.status.text)
        self.assertFalse(self.game.source.IsVisible(self.game.source))
        self.assertFalse(layout.send.IsVisible(layout.send))
        self.select()
        self.assertEqual(self.panel.height, empty_height)
        self.assertFalse(layout.emptyTitle.shown)
        self.assertTrue(self.game.source.IsVisible(self.game.source))
        self.click("+")
        self.assertEqual(self.panel.height, empty_height)

    def test_active_tab_has_a_visible_mark_and_reclick_keeps_keyboard_selection(self):
        self.select()
        self.prepare()
        tab = self.game.child(self.panel, "Button", "Сеанс 1")
        self.click("Сеанс 1")
        self.assertTrue(tab.enabled and tab.mark.shown and self.game.technical.focus and self.game.technical.highlight)
        self.click("+")
        self.assertFalse(tab.mark.shown)
        self.assertTrue(self.game.child(self.panel, "Button", "Сеанс 2").mark.shown)

    def test_navigation_only_shows_directions_with_a_destination(self):
        self.game.command("")
        layout = self.game.addon.translationUI
        self.assertFalse(layout.back.shown or layout.forward.shown)
        for _ in range(3):
            self.click("+")
        self.assertTrue(layout.back.shown)
        self.assertFalse(layout.forward.shown)
        self.click("<")
        self.assertTrue(layout.forward.shown)
        self.assertFalse(layout.back.shown)

    def test_source_and_answer_each_line_up_with_their_own_translation(self):
        self.select()
        for left, right in ((self.game.source, self.game.translation), (self.game.reply, self.game.reply_translation)):
            a, b = left.parent.parent, right.parent.parent
            self.assertEqual((a.point[3], a.height, a.width), (b.point[3], b.height, b.width))
            self.assertLess(a.point[2] + a.width, b.point[2])
            self.assertLessEqual(b.point[2] + b.width, self.panel.width)
        self.assertFalse(self.game.technical.multiline)
        self.assertLess(self.game.technical.parent.height, self.game.source.parent.parent.height)
        self.assertGreaterEqual(self.panel.bgColor[4], 0.95)

    def test_current_action_is_highlighted_and_only_packet_gets_focus_when_prepared(self):
        self.select()
        actions = self.game.addon.translationUI.actions
        self.prepare("Ответить")
        self.assertEqual([b.locked for b in actions.values()], [False, True, False])
        self.prepare("Ответить RP")
        self.assertEqual([b.locked for b in actions.values()], [False, False, True])
        self.assertTrue(self.game.technical.focus)
        self.assertIn("Ctrl+V", self.game.addon.translationUI.status.text)

    def test_import_command_in_empty_tab_provides_a_visible_paste_destination(self):
        self.game.command("")
        self.game.command("import")
        self.assertTrue(self.game.field.IsVisible(self.game.field) and self.game.field.focus)
        self.assertFalse(self.game.translation.IsVisible(self.game.translation))
        self.game.field.edit(self.game.field, "invalid")
        self.assertTrue(self.game.transfer.shown and self.game.field.focus and self.game.field.highlight)


class FixedPanelSizeTests(PanelCase):
    def setUp(self):
        super().setUp()
        self.game.command("")
        self.size = (self.panel.width, self.panel.height)

    def assert_expanded_size(self):
        self.assertEqual((self.panel.width, self.panel.height), self.size)

    def test_long_incoming_line_and_reply_keep_the_empty_window_dimensions(self):
        self.select("Я" * 1024)
        self.assert_expanded_size()
        self.result(self.prepare(), "T" * 2048, "R" * 2048, "П" * 1024)
        self.assert_expanded_size()
        self.click("+")
        self.assert_expanded_size()

    def test_own_fields_use_the_window_width_and_revert_to_columns_for_chat(self):
        self.select()
        source, translation = self.game.source, self.game.translation
        column_width = source.area.width
        self.click("Своя реплика")
        self.game.source.edit(self.game.source, "д" * 1024)
        self.result(self.prepare("Перевести RP"), "T" * 2048)
        self.assert_expanded_size()
        self.assertGreater(source.area.width, column_width)
        self.assertEqual((source.area.width, source.area.point[2]), (translation.area.width, translation.area.point[2]))
        self.assertLess(translation.area.point[3], source.area.point[3] - source.area.height)
        self.click("Реплика из чата")
        self.assertEqual((source.area.width, translation.area.width), (column_width, column_width))
        self.assert_expanded_size()

    def test_wheel_over_either_editor_or_viewport_scrolls_only_that_field_and_clamps(self):
        self.select("long " * 400)
        field = self.game.source
        viewport = field.viewport
        viewport.scrollRange = 55
        field.fire(field, "OnMouseWheel", -1)
        self.assertEqual(viewport.scroll, 24)
        viewport.fire(viewport, "OnMouseWheel", -5)
        self.assertEqual(viewport.scroll, 55)
        field.fire(field, "OnMouseWheel", 5)
        self.assertEqual(viewport.scroll, 0)
        self.assertEqual(self.game.translation.viewport.GetVerticalScroll(self.game.translation.viewport), 0)
        self.assert_expanded_size()

    def test_scrolled_cursor_and_replacing_a_long_line_never_resize_the_window(self):
        self.select("long " * 400)
        field = self.game.source
        viewport = field.viewport
        viewport.height = 52
        field.fire(field, "OnCursorChanged", 0, -180, 1, 14)
        self.assertEqual(viewport.scroll, 142)
        self.select("Short line")
        self.assertEqual(viewport.scroll, 0)
        self.assert_expanded_size()

    def test_scrolled_editor_hit_area_stays_inside_its_field(self):
        self.select("long " * 400)
        field = self.game.source
        viewport = field.viewport
        field.height, viewport.height, viewport.scroll = 180, 52, 48
        viewport.fire(viewport, "OnVerticalScroll", 48)
        self.assertEqual(tuple(field.hitInsets.values()), (0, 0, 48, 80))
        field.height, viewport.scroll = 18, 0
        viewport.fire(viewport, "OnScrollRangeChanged", 0, 0)
        self.assertEqual(tuple(field.hitInsets.values()), (0, 0, 0, 0))

    def test_only_explicit_collapse_changes_height_and_restores_the_original_size(self):
        for mode in ("Реплика из чата", "Своя реплика"):
            self.click(mode)
            self.click("–")
            self.assertLess(self.panel.height, self.size[1])
            self.assertEqual(self.panel.width, self.size[0])
            self.click("+")
            self.assert_expanded_size()


class ReplyReviewTests(PanelCase):
    def setUp(self):
        super().setUp()
        self.select()
        self.base = self.prepare()
        self.result(self.base, "Чай?", "Yes, please.", "Да, пожалуйста.")
        self.meaning = self.game.reply_translation
        self.review = self.game.addon.translationUI.review

    def test_only_the_outgoing_reply_is_staged_and_replay_adds_no_second_draft(self):
        self.assertEqual(self.meaning.text, "Да, пожалуйста.")
        self.assertFalse(self.review.shown)
        self.result(self.base, "Чай?", "Yes, please.", "Да, пожалуйста.")
        self.assertEqual(list(self.game.addon.drafts.values()), ["Yes, please."])
        self.click("Отправить в чат")
        self.assertEqual((self.g.activeChat.text, self.g.sent), ("Yes, please.", 0))

    def test_edit_clears_the_previous_meaning_and_undo_restores_it_without_another_request(self):
        self.edit("No, thanks.")
        self.assertTrue(self.review.shown)
        self.assertEqual(self.meaning.text, "")
        self.edit("")
        self.assertFalse(self.review.shown or self.game.addon.translationUI.send.enabled)
        self.edit("Yes, please.")
        self.assertEqual(self.meaning.text, "Да, пожалуйста.")
        self.assertFalse(self.review.shown)
        self.assertEqual(self.game.technical.text, self.base.packet())

    def test_review_updates_only_the_explanation_and_selects_it_for_copy(self):
        self.edit("No honey.")
        query = self.prepare("Перевести ответ")
        self.assertEqual((query.operation, query.body, query.source_id, query.session_id, query.session_version),
                         ("translate_reply", "No honey.", self.base.source_id, self.base.session_id, 2))
        self.result(query, "Без мёда.")
        self.assertTrue(self.meaning.focus and self.meaning.highlight)
        self.assertEqual((self.game.translation.text, self.game.reply.text, self.meaning.text), ("Чай?", "No honey.", "Без мёда."))
        self.assertEqual((len(self.game.addon.history), len(self.game.addon.drafts)), (1, 1))
        self.click("История")
        self.assertEqual(self.history.messages[2], self.base.character + " · Yes, please.")
        self.click("Отправить в чат")
        self.assertEqual((self.g.activeChat.text, self.g.sent), ("No honey.", 0))
        self.assertEqual(self.history.messages[2], self.base.character + " · No honey.")

    def test_late_review_of_an_earlier_edit_or_another_tab_cannot_overwrite_current_meaning(self):
        self.edit("One")
        earlier = self.prepare("Перевести ответ")
        self.edit("Two")
        current = self.prepare("Перевести ответ")
        self.result(earlier, "Один")
        self.assertEqual((self.game.reply.text, self.meaning.text), ("Two", ""))
        self.click("+")
        self.select("Another line")
        self.result(current, "Два")
        self.assertEqual((self.game.reply.text, self.meaning.text), ("", ""))
        self.click("Сеанс 1")
        self.assertEqual((self.game.reply.text, self.meaning.text), ("Two", "Два"))

    def test_legacy_pair_allows_the_missing_meaning_to_be_requested_explicitly(self):
        self.select("Coffee?")
        query = self.prepare()
        self.result(query, "Кофе?", "Maybe.")
        self.assertTrue(self.review.shown)
        self.assertEqual(self.meaning.text, "")
        followup = self.prepare("Перевести ответ")
        self.result(followup, "Может быть.")
        self.assertEqual((self.game.reply.text, self.meaning.text), ("Maybe.", "Может быть."))

    def test_corrupted_utf8_or_surplus_fields_leave_all_text_untouched(self):
        self.select("Coffee?")
        query = self.prepare()
        result = Result(query.id, query.operation, query.source_id, "en", ("Кофе?", "Yes.", "я" * 1024))
        for bad in (result.packet()[:-2] + "ff", result.packet() + ",61", result.packet() + "61"):
            self.meaning.edit(self.meaning, bad)
            self.assertEqual((self.game.translation.text, self.game.reply.text, self.meaning.text), ("", "", ""))
        self.meaning.edit(self.meaning, result.packet())
        self.assertEqual(self.meaning.text, "я" * 1024)

    def test_switching_history_while_reviewing_never_exposes_the_old_shared_packet(self):
        self.share.fire(self.share, "OnClick")
        self.select("Honey?")
        shared = self.prepare()
        self.result(shared, "Мёд?", "A spoon.", "Одну ложку.")
        self.edit("Two spoons.")
        self.assertTrue(self.prepare("Перевести ответ").history)
        self.share.fire(self.share, "OnClick")
        self.assertFalse(Request.parse(self.game.technical.text).share_history)
        self.edit("Three spoons.")
        self.assertEqual(self.game.technical.text, "")
        self.assertEqual(self.game.translation.text, "Мёд?")
        self.assertFalse(self.prepare("Перевести ответ").history)


class MinimapDragTests(PanelCase):
    def drag(self, x, y):
        icon = self.g.ForeverAIRPMinimapButton
        self.g.cursorX, self.g.cursorY = x, y
        icon.fire(icon, "OnMouseDown")
        icon.fire(icon, "OnDragStart")
        icon.fire(icon, "OnUpdate", 0.02)
        icon.fire(icon, "OnDragStop")
        return icon

    def test_drag_projects_to_the_rim_in_each_quadrant(self):
        for x, y in ((190, 130), (43, 134), (27, 24), (108, 40)):
            icon = self.drag(x, y)
            dx, dy = icon.point[4], icon.point[5]
            self.assertAlmostEqual(math.hypot(dx, dy), 70)
            self.assertAlmostEqual(math.atan2(dy, dx), math.atan2(y - 100, x - 100))

    def test_scaled_map_uses_cursor_coordinates_in_its_own_space(self):
        self.g.Minimap.scale = 1.5
        icon = self.drag(150, 300)
        self.assertAlmostEqual(icon.point[4], 0)
        self.assertAlmostEqual(icon.point[5], 70)

    def test_release_does_not_open_settings_or_translation_and_next_click_works(self):
        icon = self.drag(190, 100)
        icon.fire(icon, "OnClick", "LeftButton")
        self.assertFalse(self.panel.shown or self.g.ForeverAIRPSettings.shown)
        self.assertIsNone(icon.GetScript(icon, "OnUpdate"))
        icon.fire(icon, "OnMouseDown")
        icon.fire(icon, "OnClick", "RightButton")
        self.assertTrue(self.g.ForeverAIRPSettings.shown)

    def test_saved_angle_is_restored_and_position_tracks_map_size(self):
        self.drag(170, 100)
        game = Game(saved=dict(self.g.ForeverAIRPDB))
        icon = game.g.ForeverAIRPMinimapButton
        self.assertAlmostEqual(icon.point[4], 70)
        game.g.Minimap.SetSize(game.g.Minimap, 200, 120)
        game.g.Minimap.fire(game.g.Minimap, "OnSizeChanged")
        self.assertAlmostEqual(icon.point[4], 100)

    def test_square_map_uses_its_edge_and_center_does_not_jump(self):
        self.game.lua.execute('GetMinimapShape = function() return "SQUARE" end')
        icon = self.drag(200, 200)
        self.assertAlmostEqual(icon.point[4], 70)
        self.assertAlmostEqual(icon.point[5], 70)
        self.drag(100, 100)
        self.assertAlmostEqual(icon.point[4], 70)
        self.assertAlmostEqual(icon.point[5], 70)

    def test_chat_pencil_uses_alpha_asset_with_empty_corners_and_visible_strokes(self):
        self.select()
        self.assertIn(r"|h|TInterface\AddOns\ForeverAIRP\Media\Pencil:14:14|t|h", self.g.ChatFrame1.messages[1])
        image = (ADDON / "Media" / "Pencil.tga").read_bytes()
        w, h, depth, desc = struct.unpack_from("<HHBB", image, 12)
        self.assertEqual((w, h, depth, desc & 15), (32, 32, 32, 8))
        alpha = image[21::4]
        self.assertEqual([alpha[i] for i in (0, w - 1, -w, -1)], [0] * 4)
        self.assertGreater(alpha.count(0), w * h // 2)
        self.assertIn(255, alpha)


class ConversationHistoryTests(PanelCase):
    def test_checkbox_default_is_configurable_for_new_sessions(self):
        self.select()
        self.assertFalse(self.share.checked)
        default = self.g.ForeverAIRPDefaultHistory
        default.fire(default, "OnClick")
        self.assertFalse(self.share.checked)
        self.click("+")
        self.assertTrue(self.share.checked)
        game = Game(saved=dict(self.g.ForeverAIRPDB))
        game.command("")
        self.assertTrue(game.g.ForeverAIRPShareHistory.checked)

    def test_ai_answer_then_inserted_edit_is_used_but_uncommitted_typing_is_not(self):
        self.select()
        query = self.prepare()
        self.result(query, "Чаю?", "Yes, please.")
        self.edit("Edited")
        self.click("История")
        self.assertEqual(list(self.history.messages.values()), ["Страж · Tea?", query.character + " · Yes, please."])
        self.click("Отправить в чат")
        self.edit("Unsent")
        self.result(query, "Чаю?", "Yes, please.")
        self.assertEqual(list(self.history.messages.values()), ["Страж · Tea?", query.character + " · Edited"])
        self.assertEqual(self.game.reply.text, "Unsent")

    def test_toggle_rebuilds_technical_packet_and_restores_identical_snapshot(self):
        self.select("Hello!")
        previous = self.prepare()
        self.result(previous, "Привет!", "Welcome.")
        self.select("More?", "Игрок", "CHAT_MSG_SAY")
        without = self.prepare()
        self.share.fire(self.share, "OnClick")
        with_history = Request.parse(self.game.technical.text)
        self.assertEqual(with_history.history, (DialogueTurn(previous.source_id, previous.channel, "Страж", "Hello!",
                                                            previous.character, "Welcome."),))
        self.assertNotEqual(without.id, with_history.id)
        self.share.fire(self.share, "OnClick")
        self.assertEqual(Request.parse(self.game.technical.text), without)
        self.assertFalse(without.share_history or without.history)

    def test_session_keeps_selection_order_and_deduplicates_reopened_pencil(self):
        self.select("One", "NPC")
        self.select("Two", "Игрок", "CHAT_MSG_SAY")
        self.game.pen(1)
        self.select("Three")
        self.share.fire(self.share, "OnClick")
        query = self.prepare()
        self.assertEqual([(t.author, t.original, t.reply) for t in query.history], [("NPC", "One", ""), ("Игрок", "Two", "")])
        self.click("+")
        self.game.pen(3)
        self.share.fire(self.share, "OnClick")
        self.assertEqual(self.prepare().history, ())

    def test_editing_a_prior_accepted_reply_creates_a_new_request_snapshot(self):
        self.select("Tea?")
        query = self.prepare()
        self.result(query, "Чай?", "Yes.")
        self.select("Honey?")
        self.share.fire(self.share, "OnClick")
        previous = self.prepare()
        self.game.pen(1)
        self.edit("No, thank you.")
        self.click("Отправить в чат")
        self.game.pen(2)
        current = self.prepare()
        self.assertNotEqual(current.id, previous.id)
        self.assertEqual((previous.history[0].reply, current.history[0].reply), ("Yes.", "No, thank you."))

    def test_long_history_uses_complete_utf8_turns_and_retains_full_local_history(self):
        self.select("Start")
        self.share.fire(self.share, "OnClick")
        for i in range(14):
            self.select("🍃" * 510 + str(i))
        query = self.prepare("Перевести")
        self.assertLessEqual(len(query.packet()), MAX_PACKET)
        self.assertGreater(len(query.history), 1)
        self.assertLess(len(query.history), 14)
        self.assertEqual([t.original for t in query.history],
                         ["🍃" * 510 + str(i) for i in range(13 - len(query.history), 13)])
        self.click("История")
        self.assertEqual(len(self.history.messages), 15)

    def test_tooltip_explains_both_sources_and_escaped_chat_markup(self):
        self.select("A | B")
        self.click("История")
        self.assertEqual(self.history.messages[1], "Страж · A || B")
        self.share.fire(self.share, "OnEnter")
        self.assertIn("ответ ИИ", self.g.GameTooltip.text)
        self.assertIn("момент вставки", self.g.GameTooltip.text)


class ReplyInsertionTests(PanelCase):
    def setUp(self):
        super().setUp()
        self.select()
        self.query = self.prepare()
        self.result(self.query, "Чай?", "Yes.")

    def test_button_opens_chat_with_current_edit_and_leaves_enter_to_player(self):
        self.edit("Thank you | friend")
        self.click("Отправить в чат")
        self.assertEqual(self.g.activeChat.text, "Thank you || friend")
        self.assertEqual(self.g.sent, 0)

    def test_insert_appends_to_the_existing_chat_field_without_changing_channel(self):
        self.g.ChatFrameUtil.OpenChat("Prefix ", self.g.ChatFrame1)
        original_box = self.g.activeChat
        self.click("Отправить в чат")
        self.assertEqual(original_box.text, "Prefix Yes.")
        self.assertEqual(self.g.sent, 0)

    def test_command_and_invalid_multiline_edits_preserve_suggested_history(self):
        for text in ("/quit", "One\nTwo", "界" * 683):
            self.edit(text)
            self.click("Отправить в чат")
            self.assertIsNone(self.g.activeChat)
        self.click("История")
        self.assertEqual(self.history.messages[2], self.query.character + " · Yes.")

    def test_long_reply_inserts_whole_unicode_parts_only_after_manual_clear(self):
        text = "🍃|界" * 100
        self.edit(text)
        self.click("Отправить в чат")
        first = self.g.activeChat.text
        self.click("Отправить в чат")
        self.assertEqual(self.g.activeChat.text, first)
        parts = [first]
        while len("".join(parts)) < len(text.replace("|", "||")):
            self.g.activeChat.SetText(self.g.activeChat, "")
            self.click("Отправить в чат")
            part = self.g.activeChat.text
            self.assertTrue(part and len(part.encode()) <= 255)
            parts.append(part)
        self.assertEqual("".join(parts), text.replace("|", "||"))
        self.assertEqual(self.g.sent, 0)

    def test_empty_reply_disables_insertion_and_successful_retry_records_new_text(self):
        self.edit("")
        self.assertFalse(self.game.child(self.panel, "Button", "Отправить в чат").enabled)
        self.g.ChatFrameUtil.OpenChat("/say ", self.g.ChatFrame1)
        self.edit("Edited")
        self.click("Отправить в чат")
        self.assertEqual(self.g.activeChat.text, "/say ")
        self.g.activeChat.SetText(self.g.activeChat, "")
        self.click("Отправить в чат")
        self.click("История")
        self.assertEqual(self.history.messages[2], self.query.character + " · Edited")


class SessionPacketTests(unittest.TestCase):
    def setUp(self):
        self.turn = DialogueTurn("source1", "SAY", "Имя", "Tea? 🍃;|,", "Игрок", "Yes!")
        self.query = replace(request(), session_id="tab1", share_history=True, history=(self.turn,))

    def test_old_packets_still_round_trip_byte_for_byte(self):
        old = request().packet()
        self.assertEqual(Request.parse(old).packet(), old)
        self.assertEqual(Request.parse(old).session_id, "")

    def test_multilingual_turn_round_trips_with_delimiters_and_one_empty_reply(self):
        other = replace(self.turn, source_id="source2", responder="", reply="")
        query = replace(self.query, history=(self.turn, other))
        self.assertEqual(Request.parse(query.packet()), query)

    def test_invalid_length_flags_duplicates_and_partial_turns_are_rejected(self):
        packet = self.query.packet()
        for bad in (packet.replace(",S1,", ",S3,"), packet.replace(",tab1,1,", ",tab1,0,"),
                    packet.replace(",tab1,1,", ",bad id,1,"), packet.rsplit(",", 1)[0], packet + ",ff",
                    packet.replace(",source1,", ",line,"), packet + packet[packet.index(",source1,"):],
                    packet[:-2] + "ff", packet + "aa" * MAX_PACKET):
            with self.subTest(bad=bad[-18:]), self.assertRaises(ValueError):
                Request.parse(bad)

    def test_off_or_empty_session_never_imports_legacy_database_dialogue(self):
        store = ContextStore(Path(self.enterContext(tempfile.TemporaryDirectory())))
        for i, query in enumerate((request(), replace(self.query, history=(), share_history=False),
                                   replace(self.query, session_id="other", history=()))):
            query = replace(query, id=f"q{i}", source_id=f"s{i}")
            generate = Mock(return_value=Result(query.id, query.operation, query.source_id, "en", ("Hello",)))
            store.process(query, generate)
            self.assertEqual(generate.call_args.args[1], [])

    def test_model_history_preserves_source_then_reply_and_outgoing_whisper_recipient(self):
        store = ContextStore(Path(self.enterContext(tempfile.TemporaryDirectory())))
        query = replace(self.query, history=(replace(self.turn, channel="WHISPER_OUT"),))
        generate = Mock(return_value=Result(query.id, query.operation, query.source_id, "en", ("Hello",)))
        store.process(query, generate)
        self.assertEqual(generate.call_args.args[1], [
            {"author": query.character, "recipient": "Имя", "text": self.turn.original},
            {"author": "Игрок", "text": "Yes!"},
        ])
        self.assertFalse(store.process(query, generate)[1])
        generate.assert_called_once()
