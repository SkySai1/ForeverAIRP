import unittest
from dataclasses import replace

from foreverairp.wire import Request, Result
from support import Game


class PanelSettingsTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.options = self.game.g.ForeverAIRPSettings
        self.toggle = self.game.child(self.options, "CheckButton")
        self.icon = self.game.g.ForeverAIRPMinimapButton

    def test_minimap_button_opens_and_closes_settings(self):
        self.assertTrue(self.game.lua.eval("ForeverAIRPMinimapButton:GetParent() == Minimap"))
        self.assertFalse(self.options.shown)
        self.icon.fire(self.icon, "OnClick", "RightButton")
        self.assertTrue(self.options.shown)
        self.assertFalse(self.game.journal.shown)
        self.icon.fire(self.icon, "OnClick", "RightButton")
        self.assertFalse(self.options.shown)

    def test_settings_hide_and_show_the_panel_without_losing_selection(self):
        self.game.capture("Remember me")
        self.game.pen()
        self.game.command("settings")
        self.toggle.fire(self.toggle, "OnClick")
        self.assertFalse(self.game.panel.shown or self.game.g.ForeverAIRPDB.shown)
        self.toggle.fire(self.toggle, "OnClick")
        self.assertTrue(self.game.panel.shown and self.game.g.ForeverAIRPDB.shown)
        self.assertEqual(self.game.source.text, "Remember me")

    def test_closing_panel_updates_checkbox_and_visibility_after_reload(self):
        self.game.command("")
        self.game.click(self.game.panel, "")
        self.assertFalse(self.toggle.checked)
        game = Game(saved=dict(self.game.g.ForeverAIRPDB))
        game.capture()
        self.assertFalse(game.panel.shown)
        game.pen()
        self.assertTrue(game.panel.shown and game.g.ForeverAIRPDB.shown)
        self.assertTrue(game.child(game.g.ForeverAIRPSettings, "CheckButton").checked)

    def test_drag_saves_top_left_corner_and_restores_it_after_reload(self):
        panel = self.game.panel
        self.game.g.UIParent.left, self.game.g.UIParent.top = 0, 800
        panel.fire(panel, "OnDragStart")
        self.assertTrue(panel.moving)
        panel.left, panel.top = 350, 425
        panel.fire(panel, "OnDragStop")
        self.assertFalse(panel.moving)
        game = Game(saved=dict(self.game.g.ForeverAIRPDB))
        self.assertEqual((game.panel.point[1], game.panel.point[4], game.panel.point[5]), ("TOPLEFT", 350, -375))

    def test_minimap_created_at_login_and_slash_settings_work_beforehand(self):
        game = Game(before_load="localMap = Minimap; Minimap = nil")
        game.command("settings")
        self.assertTrue(game.g.ForeverAIRPSettings.shown)
        self.assertIsNone(game.g.ForeverAIRPMinimapButton)
        game.lua.execute('Minimap = localMap; dispatch("PLAYER_LOGIN")')
        self.assertIsNotNone(game.g.ForeverAIRPMinimapButton)


class ChatLinkTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.g = self.game.g

    def test_pencil_follows_original_markup_and_selects_clean_text_only(self):
        original = "Take |cff00ff00|Hitem:7|h[Меч]|h|r!"
        self.game.capture(original, "Ира", "CHAT_MSG_GUILD")
        displayed = self.g.ChatFrame1.messages[1]
        self.assertTrue(displayed.startswith(original + " |Haddon:ForeverAIRP:"))
        self.assertIn("|h|T", displayed)
        self.game.pen()
        self.assertEqual(self.game.source.text, "Take [Меч]!")
        self.game.click(self.game.panel, "Перевести")
        q = Request.parse(self.game.technical.text)
        self.assertEqual((q.original, q.author, q.channel), ("Take [Меч]!", "Ира", "GUILD"))

    def test_same_event_in_two_chat_tabs_and_the_event_frame_has_one_identity(self):
        event = "CHAT_MSG_CHANNEL"
        args = ("Hello", "Jaina", "", "2. Trade", None, None, 2, 2, "Trade", 0, 170, "guid", None, False)
        self.g.dispatchEvent(event, *args)
        decorated = self.g.filterChat(self.g.ChatFrame2, event, *args)
        self.assertFalse(decorated[0])
        self.assertEqual(decorated[2:], args[1:])
        self.g.displayChat(self.g.ChatFrame1, event, *args)
        self.assertEqual(self.g.ChatFrame1.messages[1], decorated[1])
        self.assertEqual((len(self.game.addon.outbox), len(self.game.addon.journal)), (1, 1))
        self.game.pen()
        self.game.click(self.game.panel, "Ответить")
        self.assertEqual(Request.parse(self.game.technical.text).channel, "CHANNEL:Trade")

    def test_pencil_resolves_npc_emote_speaker_but_preserves_percent_in_player_text(self):
        body = "%s кладёт образец с чистотой 50%%."
        self.game.capture(body, "Аптекарь", "CHAT_MSG_MONSTER_EMOTE")
        self.game.pen()
        self.assertEqual(self.game.source.text, "Аптекарь кладёт образец с чистотой 50%.")
        self.game.capture(body)
        self.game.pen()
        self.assertEqual(self.game.source.text, body)

    def test_identical_lines_without_native_id_still_have_distinct_pencils(self):
        for _ in range(2):
            self.game.capture("Encore", "Бард", "CHAT_MSG_MONSTER_SAY")
            self.g.displayChat(self.g.ChatFrame2, "CHAT_MSG_MONSTER_SAY", "Encore", "Бард")
        self.assertEqual(len(self.game.addon.journal), 2)
        self.assertNotEqual(self.g.ChatFrame1.messages[1], self.g.ChatFrame1.messages[2])
        self.assertEqual(list(self.g.ChatFrame1.messages.values()), list(self.g.ChatFrame2.messages.values()))
        for index in (2, 1):
            self.game.pen(index)
            self.game.click(self.game.panel, "Перевести")
            q = Request.parse(self.game.technical.text)
            self.assertEqual((q.channel, q.source_id), ("NPC_SAY", self.game.addon.journal[index].id))

    def test_identical_line_in_a_new_tab_on_a_later_frame_gets_its_own_link(self):
        self.game.capture("Echo")
        self.game.lua.execute("GetTime = function() return 16 end")
        self.g.displayChat(self.g.ChatFrame2, "CHAT_MSG_SAY", "Echo", "Jaina")
        self.g.dispatchEvent("CHAT_MSG_SAY", "Echo", "Jaina")
        self.g.clickMessage(self.g.ChatFrame2)
        self.game.click(self.game.panel, "Перевести")
        self.assertEqual(Request.parse(self.game.technical.text).source_id, self.game.addon.journal[2].id)

    def test_unavailable_values_invalid_utf8_and_unhandled_events_keep_chat_untouched(self):
        for event, body, author in (("CHAT_MSG_SAY", "secret", self.g.SECRET),
                                    ("CHAT_MSG_SAY", "protected-value", "A"),
                                    ("CHAT_MSG_SYSTEM", "Notice", "A"),
                                    ("CHAT_MSG_SAY", "界" * 683, "A")):
            self.g.dispatch(event, body, author)
        self.game.lua.execute('dispatch("CHAT_MSG_SAY", string.char(255), "A")')
        self.assertEqual(len(self.game.addon.journal), 0)
        self.assertTrue(self.game.lua.eval('not table.concat(ChatFrame1.messages):find("|Haddon:", 1, true)'))

    def test_expired_pencil_and_unrelated_links_preserve_the_active_request(self):
        self.game.capture("Old")
        for i in range(120):
            self.game.capture(str(i))
        self.game.pen()
        self.game.click(self.game.panel, "Ответить RP")
        packet = self.game.technical.text
        self.game.pen(1)
        self.assertEqual(self.game.technical.text, packet)
        self.game.click(self.game.panel, "")
        for link in ("item:7", "addon:Elsewhere:1", self.g.SECRET):
            self.g.SetItemRef(link, "link", "LeftButton", self.g.ChatFrame1)
        self.assertFalse(self.game.panel.shown)

    def test_deprecated_filter_and_link_hook_work_without_modern_namespaces(self):
        game = Game(before_load="ChatFrame_AddMessageEventFilter = ChatFrameUtil.AddMessageEventFilter; "
                                "ChatFrameUtil = nil; EventRegistry = nil")
        game.capture("Legacy")
        game.pen()
        self.assertEqual(game.source.text, "Legacy")
        game.g.SetItemRef("player:Alice", "", "LeftButton", game.g.ChatFrame1)
        self.assertEqual(game.g.lastLink, "player:Alice")


class CompactTranslationTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.game.capture("For |cff00ff00Azeroth|r!", "Анна", "CHAT_MSG_GUILD")

    def prepare(self, button):
        self.game.click(self.game.panel, button)
        return Request.parse(self.game.technical.text)

    def paste(self, request, *texts, field=None):
        target = self.game.translation if field is None else field
        target.edit(target, Result(request.id, request.operation, request.source_id, "en", texts).packet())

    def test_no_selection_disables_actions_and_new_messages_do_not_change_it(self):
        self.game.command("")
        for name in ("Перевести", "Ответить", "Ответить RP"):
            self.assertFalse(self.game.child(self.game.panel, "Button", name).enabled)
            self.game.click(self.game.panel, name)
        self.assertIsNone(self.game.addon.lastRequest)
        self.game.pen()
        self.game.capture("Next line", "Страж", "CHAT_MSG_MONSTER_YELL")
        self.assertEqual(self.game.source.text, "For Azeroth!")
        self.assertEqual(self.prepare("Ответить").author, "Анна")

    def test_switching_actions_replaces_only_metadata_and_reuses_pending_request(self):
        self.game.pen()
        queries = [self.prepare(label) for label in ("Перевести", "Ответить", "Ответить RP", "Перевести")]
        self.assertEqual([q.operation for q in queries], ["translate", "reply", "reply_rp", "translate"])
        self.assertEqual(len({q.id for q in queries}), 3)
        self.assertEqual(queries[0].character, "Руна Ветролист (EU)")
        self.assertEqual(queries[0], queries[-1])
        for q in queries:
            self.assertEqual(replace(q, id=queries[0].id, operation="translate"), queries[0])
        self.assertTrue(self.game.technical.focus and self.game.technical.highlight)
        self.assertFalse(self.game.transfer.shown or self.game.journal.shown)

    def test_surname_and_region_keep_namesake_players_in_separate_profiles(self):
        self.game.pen()
        first = self.prepare("Ответить RP")
        self.game.lua.execute('UnitName = function() return "Руна", "Седая" end')
        second = self.prepare("Ответить RP")
        self.game.lua.execute('GetCurrentRegionName = function() return "US" end')
        third = self.prepare("Ответить RP")
        self.assertEqual([q.character for q in (first, second, third)],
                         ["Руна Ветролист (EU)", "Руна Седая (EU)", "Руна Седая (US)"])
        self.assertEqual(len({first.id, second.id, third.id}), 3)

    def test_legacy_client_keeps_the_existing_realm_profile(self):
        self.game.lua.execute('RegionalUniqueNamesEnabled = nil; GetRealmName = function() return "Седой Лес" end; '
                              'UnitName = function() return "Руна" end')
        self.game.pen()
        self.assertEqual(self.prepare("Перевести").character, "Руна-Седой Лес")

    def test_regional_profile_uses_unmodified_name_even_when_a_realm_is_visible(self):
        self.game.lua.execute('UnitNameUnmodified = function() return "Руна", "Ветролист" end; '
                              'UnitName = function() return "Маска" end; GetRealmName = function() return "Realm" end')
        self.game.pen()
        self.assertEqual(self.prepare("Ответить RP").character, "Руна Ветролист (EU)")

    def test_hidden_realm_without_regional_flag_still_allows_the_selected_action(self):
        self.game.lua.execute('RegionalUniqueNamesEnabled = nil; GetRealmName = function() return SECRET end; '
                              'GetCurrentRegionName = function() return "" end')
        self.game.pen()
        query = self.prepare("Ответить")
        self.assertEqual((query.character, query.original), ("Руна Ветролист", "For Azeroth!"))

    def test_full_display_name_works_with_missing_realm_and_region_apis(self):
        self.game.lua.execute('UnitName = nil; RegionalUniqueNamesEnabled = nil; GetRealmName = nil; '
                              'GetCurrentRegionName = nil; GetUnitName = function() return "Руна Ветролист" end')
        self.game.pen()
        self.assertEqual(self.prepare("Перевести").character, "Руна Ветролист")

    def test_unavailable_or_invalid_identity_can_be_retried_on_the_same_selection(self):
        self.game.pen()
        for value in ('nil', 'SECRET', '"Руна", SECRET', '"Руна", string.char(255)', 'string.rep("я", 65)'):
            self.game.lua.execute(f'UnitName = function() return {value} end')
            self.game.click(self.game.panel, "Перевести")
            self.assertIsNone(self.game.addon.lastRequest)
            self.assertEqual(self.game.source.text, "For Azeroth!")
        self.game.lua.execute('UnitName = function() return "Руна", "Ветролист" end')
        self.assertEqual(self.prepare("Перевести").character, "Руна Ветролист (EU)")

    def test_failed_action_clears_previous_metadata_and_delayed_results_stay_in_history(self):
        self.game.pen()
        q = self.prepare("Ответить")
        self.game.lua.execute("UnitName = function() return SECRET end")
        self.game.click(self.game.panel, "Ответить RP")
        self.assertEqual(self.game.source.text, q.original)
        self.paste(q, "Перевод", "Ответ")
        self.assertEqual((self.game.translation.text, self.game.reply.text), ("", ""))
        self.assertEqual(self.game.addon.history[1].requestID, q.id)

    def test_full_size_source_and_packet_remain_selectable_in_scrolled_field(self):
        line = "🍃" * 512
        self.game.capture(line)
        self.game.pen()
        field = self.game.source
        scroll = field.parent
        scroll.scrollRange = 80
        scroll.fire(scroll, "OnMouseWheel", -2)
        self.assertEqual((field.text, scroll.scroll), (line, 48))
        q = self.prepare("Ответить")
        self.assertEqual((q.original, self.game.technical.cursor, self.game.technical.highlight), (line, 0, True))
        self.assertEqual(field.text, line)

    def test_paste_in_still_focused_request_shows_translation_and_selects_it_for_copy(self):
        self.game.pen()
        q = self.prepare("Перевести")
        self.paste(q, "За Азерот!", field=self.game.technical)
        self.assertEqual(self.game.source.text, "For Azeroth!")
        self.assertEqual(self.game.translation.text, "За Азерот!")
        self.assertTrue(self.game.translation.focus and self.game.translation.highlight)
        self.assertTrue(self.game.reply.IsVisible(self.game.reply))
        self.assertEqual(self.game.reply.text, "")
        self.assertFalse(self.game.chat.shown or self.game.drafts.shown)
        self.assertEqual(self.game.g.sent, 0)
        self.assertEqual(self.prepare("Перевести"), q)

    def test_reply_and_translation_are_separately_copyable_and_long_reply_is_complete(self):
        self.game.pen()
        q = self.prepare("Ответить RP")
        answer = "🍃|界" * 200
        self.paste(q, "Привет", answer)
        self.assertEqual((self.game.translation.text, self.game.reply.text), ("Привет", answer))
        self.assertTrue(self.game.reply.IsVisible(self.game.reply) and self.game.reply.highlight)
        self.assertEqual("".join(self.game.addon.drafts.values()), answer)
        self.assertIsNone(self.game.g.activeChat)
        self.prepare("Перевести")
        self.assertTrue(self.game.reply.IsVisible(self.game.reply))
        self.assertEqual((self.game.translation.text, self.game.reply.text), ("", ""))

    def test_late_result_for_previous_action_cannot_replace_the_latest_answer(self):
        self.game.pen()
        earlier = self.prepare("Ответить")
        latest = self.prepare("Ответить RP")
        self.paste(latest, "Перевод", "*Кланяется.*")
        self.paste(earlier, "Другой перевод", "Привет.")
        self.assertEqual((self.game.translation.text, self.game.reply.text), ("Перевод", "*Кланяется.*"))
        self.assertFalse(self.game.drafts.shown)

    def test_result_for_another_line_is_restored_only_when_its_own_pencil_is_clicked(self):
        self.game.pen()
        first = self.prepare("Ответить")
        self.game.capture("Well?", "Страж")
        self.game.pen()
        second = self.prepare("Перевести")
        self.paste(first, "Перевод", "За Орду!")
        self.assertEqual((self.game.source.text, self.game.technical.text, self.game.translation.text),
                         (second.original, second.packet(), ""))
        self.game.pen(1)
        self.assertEqual((self.game.source.text, self.game.translation.text, self.game.reply.text),
                         ("For Azeroth!", "Перевод", "За Орду!"))

    def test_damaged_result_replay_and_conflict_do_not_duplicate_history_or_replace_text(self):
        self.game.pen()
        q = self.prepare("Ответить")
        result = Result(q.id, q.operation, q.source_id, "en", ("Эй!", "Эй!"))
        self.game.translation.edit(self.game.translation, result.packet()[:-2] + "ff")
        self.assertEqual((len(self.game.addon.history), len(self.game.addon.drafts)), (0, 0))
        self.game.deliver(result.packet())
        self.game.deliver(result.packet())
        self.game.deliver(replace(result, texts=("Чужое", "Другое")).packet())
        self.assertEqual((len(self.game.addon.history), len(self.game.addon.drafts)), (1, 1))
        self.assertEqual((self.game.translation.text, self.game.reply.text), ("Эй!", "Эй!"))
