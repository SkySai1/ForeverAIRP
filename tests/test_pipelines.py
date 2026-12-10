import json
import unittest
from dataclasses import replace
from unittest.mock import Mock

from foreverairp.context import Profile
from foreverairp.service import Translator
from foreverairp.settings import Settings
from foreverairp.wire import Result
from support import request


class PipelineCase(unittest.TestCase):
    def setUp(self):
        self.provider = Mock()
        self.settings = Settings(server_model="local", rp=True, rp_prompt="Global style", draft_target="de")
        self.profile = Profile("Руна-Forever", "Кузнец.", "Style for Руна", "Бал в Ратуше", "ЛФГ = поиск группы")
        self.service = Translator(self.provider, self.settings)

    def respond(self, operation, *, history=None, transcript=None):
        return self.service.respond(request(operation), self.profile, history or [], transcript)


class ExplanationTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.provider.complete.return_value = '{"language":"en","text":"Это орочье приветствие."}'

    def test_explanation_uses_readers_language_and_preserves_identity(self):
        result = self.respond("explain")
        self.assertEqual((result.id, result.source_id, result.operation, result.language, result.texts),
                         ("req", "line", "explain", "ru", ("Это орочье приветствие.",)))
        self.assertIn("into ru", self.provider.complete.call_args.args[1])

    def test_terms_and_lore_are_supplied_as_user_data(self):
        self.respond("explain")
        _, instruction, content = self.provider.complete.call_args.args
        self.assertIn("Explain", instruction)
        self.assertNotIn(self.profile.glossary, instruction)
        self.assertEqual(json.loads(content)["glossary"], self.profile.glossary)
        self.assertEqual(json.loads(content)["lore"], self.profile.lore)

    def test_explanation_keeps_previous_conversation_separate_from_selected_text(self):
        history = [{"author": "Thrall", "text": "old line"}]
        self.respond("explain", history=history)
        content = json.loads(self.provider.complete.call_args.args[-1])
        self.assertEqual((content["history"], content["selected"]["text"]), (history, "Lok'tar!"))
        self.assertNotIn("old line", self.provider.complete.call_args.args[1])

    def test_reading_a_term_does_not_apply_outgoing_character_direction(self):
        self.respond("explain")
        instruction = self.provider.complete.call_args.args[1]
        self.assertNotIn(self.profile.style, instruction)
        self.assertNotIn(self.settings.rp_prompt, instruction)

    def test_bad_output_and_retry_do_not_turn_explanation_into_an_outgoing_draft(self):
        self.provider.complete.side_effect = ["[]", self.provider.complete.return_value]
        with self.assertRaises(ValueError):
            self.respond("explain")
        self.assertEqual(self.respond("explain").operation, "explain")


class ReplyOptionsTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.provider.complete.return_value = json.dumps({"language": "en", "options": ["Ja!", "Nein.", "*nickt*"]})

    def test_three_independent_replies_keep_model_order(self):
        row = self.respond("suggest")
        self.assertEqual((row.texts, row.language), (("Ja!", "Nein.", "*nickt*"), "de"))
        self.assertIn("three different", self.provider.complete.call_args.args[1])

    def test_options_use_character_style_and_target_independent_of_original(self):
        self.respond("suggest")
        _, instruction, payload = self.provider.complete.call_args.args
        self.assertIn(self.profile.style, instruction)
        self.assertIn("into de", instruction)
        self.assertNotIn("Lok'tar!", instruction)
        self.assertEqual(json.loads(payload)["biography"], self.profile.biography)

    def test_text_pretending_to_be_a_list_and_wrong_cardinality_are_rejected(self):
        for value in ("abc", [], ["one", "two"], ["1", "2", "3", "4"]):
            self.provider.complete.return_value = json.dumps({"language": "en", "options": value})
            with self.assertRaises(ValueError):
                self.respond("suggest")

    def test_one_invalid_option_invalidates_all_three(self):
        for value in (" ", 17, "same", "x" * 2049):
            self.provider.complete.return_value = json.dumps({"language": "en", "options": ["ok", "same", value]})
            with self.assertRaises(ValueError):
                self.respond("suggest")

    def test_failed_options_can_be_regenerated_for_same_request(self):
        self.provider.complete.side_effect = [OSError("offline"), self.provider.complete.return_value]
        with self.assertRaises(OSError):
            self.respond("suggest")
        self.assertEqual(self.respond("suggest").id, "req")


class TranslatedReplyTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.answer = {"language": "orc", "translation": "Победы!", "reply": "Auch dir!"}
        self.provider.complete.return_value = json.dumps(self.answer)

    def test_one_call_returns_reader_translation_then_character_reply_for_both_actions(self):
        for action in ("reply", "reply_rp"):
            with self.subTest(action=action):
                result = self.respond(action)
                self.assertEqual(result, Result("req", action, "line", "orc", ("Победы!", "Auch dir!")))
                self.assertEqual(Result.parse(result.packet()), result)
                instruction = self.provider.complete.call_args.args[1]
                self.assertIn("into ru", instruction)
                self.assertIn("in de", instruction)
        self.assertEqual(self.provider.complete.call_count, 2)

    def test_plain_reply_uses_selected_line_and_history_as_data_even_when_rp_enabled(self):
        history = [{"author": "Thrall", "text": "The pass is clear."}]
        self.respond("reply", history=history)
        _, instruction, payload = self.provider.complete.call_args.args
        data = json.loads(payload)
        self.assertEqual((data["selected"]["text"], data["history"]), ("Lok'tar!", history))
        for text in ("Lok'tar!", history[0]["text"], self.profile.style, self.settings.rp_prompt):
            self.assertNotIn(text, instruction)
        self.assertIn("plain conversational", instruction)

    def test_explicit_rp_uses_profile_style_for_reply_with_global_switch_off(self):
        self.service = Translator(self.provider, replace(self.settings, rp=False))
        self.respond("reply_rp")
        instruction = self.provider.complete.call_args.args[1]
        self.assertIn("only to the reply", instruction)
        self.assertIn(self.profile.style, instruction)
        self.assertNotIn(self.settings.rp_prompt, instruction)

    def test_rp_falls_back_to_general_direction_and_respects_explicit_source(self):
        self.profile = replace(self.profile, style="")
        self.service = Translator(self.provider, replace(self.settings, source="zh-Hant"))
        row = self.respond("reply_rp")
        self.assertEqual(row.language, "zh-Hant")
        self.assertIn(self.settings.rp_prompt, self.provider.complete.call_args.args[1])

    def test_translation_and_reply_may_match_and_still_have_distinct_fields(self):
        self.provider.complete.return_value = json.dumps(dict(self.answer, translation="Эй!", reply="Эй!"))
        self.assertEqual(self.respond("reply").texts, ("Эй!", "Эй!"))

    def test_missing_empty_oversize_or_invalid_reply_never_returns_a_partial_result(self):
        for action in ("reply", "reply_rp"):
            for bad in ({"translation": "Hi", "language": "en"}, dict(self.answer, reply=None),
                        dict(self.answer, translation=" "), dict(self.answer, reply="я" * 1025),
                        dict(self.answer, language="auto")):
                self.provider.complete.return_value = json.dumps(bad)
                with self.subTest(action=action, fields=bad.keys()), self.assertRaises(ValueError):
                    self.respond(action)
        self.provider.complete.return_value = json.dumps(self.answer)
        self.assertEqual(self.respond("reply_rp").texts[1], "Auch dir!")

    def test_invalid_outgoing_language_prevents_both_requests(self):
        self.service = Translator(self.provider, replace(self.settings, draft_target="skip translation"))
        for action in ("reply", "reply_rp"):
            with self.assertRaises(ValueError):
                self.respond(action)
        self.provider.complete.assert_not_called()


class ReplyTranslationTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.query = replace(request("reply"), session_id="tab", session_version=2)
        self.answer = {"language": "orc", "translation": "Победы!", "reply": "*Hebt die Hand.*",
                       "reply_translation": "*Поднимает руку.*"}
        self.provider.complete.return_value = json.dumps(self.answer)

    def test_one_call_translates_the_exact_plain_or_rp_suggestion_for_the_reader(self):
        for op in ("reply", "reply_rp"):
            query = replace(self.query, operation=op)
            row = self.service.respond(query, self.profile, [])
            self.assertEqual(row.texts, ("Победы!", "*Hebt die Hand.*", "*Поднимает руку.*"))
            self.assertEqual(Result.parse(row.packet()).check_request(query), row)
            instruction = self.provider.complete.call_args.args[1]
            self.assertIn("exact proposed reply into ru", instruction)
            self.assertIn("in de", instruction)
        self.assertEqual(self.provider.complete.call_count, 2)

    def test_same_language_preserves_the_reply_verbatim_without_a_second_paraphrase(self):
        service = Translator(self.provider, replace(self.settings, target="de", draft_target="DE"))
        answer = dict(self.answer, translation="Sieg!", reply="*Nickt.*")
        del answer["reply_translation"]
        self.provider.complete.return_value = json.dumps(answer)
        self.assertEqual(service.respond(self.query, self.profile, []).texts, ("Sieg!", "*Nickt.*", "*Nickt.*"))
        self.assertNotIn("reply_translation", self.provider.complete.call_args.args[1])
        self.provider.complete.assert_called_once()

    def test_missing_empty_nontext_or_oversize_translation_can_be_retried(self):
        for value in (None, " ", 12, "я" * 1025):
            payload = dict(self.answer, reply_translation=value)
            if value is None:
                del payload["reply_translation"]
            self.provider.complete.return_value = json.dumps(payload)
            with self.subTest(value=type(value)), self.assertRaises(ValueError):
                self.service.respond(self.query, self.profile, [])
        self.provider.complete.return_value = json.dumps(dict(self.answer, reply_translation="я" * 1024))
        self.assertEqual(len(self.service.respond(self.query, self.profile, []).texts[2].encode()), 2048)

    def test_pre_session_and_s1_clients_receive_the_original_two_field_result(self):
        self.provider.complete.return_value = '{"language":"orc","translation":"Победы!","reply":"Auch dir!"}'
        for query in (request("reply"), replace(self.query, session_version=1)):
            self.assertEqual(self.service.respond(query, self.profile, []).texts, ("Победы!", "Auch dir!"))
            self.assertNotIn("reply_translation", self.provider.complete.call_args.args[1])

    def test_edited_reply_is_the_only_translation_subject_and_style_stays_out_of_the_prompt(self):
        service = Translator(self.provider, replace(self.settings, source="zh", target="it"))
        query = replace(self.query, operation="translate_reply", body='*Nods* | "Yes, captain."')
        self.provider.complete.return_value = '{"language":"en","text":"*Annuisce* Sì, capitano."}'
        row = service.respond(query, self.profile, [])
        self.assertEqual((row.texts, row.language), (("*Annuisce* Sì, capitano.",), "it"))
        _, instruction, payload = self.provider.complete.call_args.args
        self.assertIn("Detect", instruction)
        self.assertIn("utterance is the input", instruction)
        self.assertIn("into it", instruction)
        self.assertNotIn(self.profile.style, instruction)
        self.assertNotIn(query.body, instruction)
        self.assertEqual((json.loads(payload)["utterance"], json.loads(payload)["selected"]["text"]),
                         (query.body, query.original))

    def test_edit_operation_requires_selected_line_and_one_bounded_utterance(self):
        query = replace(self.query, operation="translate_reply", body="🍃" * 512)
        self.assertEqual(type(query).parse(query.packet()), query)
        for invalid in (replace(query, source_id=""), replace(query, body=""), replace(query, body=query.body + "!"),
                        replace(query, body="a\nb"), replace(query, session_version=3)):
            with self.assertRaises(ValueError):
                self.service.respond(invalid, self.profile, [])
        self.provider.complete.assert_not_called()


class CompositionStyleTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.plain = replace(request("draft", source_id=""), session_id="session", session_version=2)
        self.rp = replace(self.plain, operation="draft_rp")
        self.provider.complete.return_value = json.dumps({"language": "ru", "text": "*Nickt.* Auf geht's!"})

    def test_explicit_rp_uses_profile_with_automatic_styling_off(self):
        service = Translator(self.provider, replace(self.settings, rp=False, source="ru"))
        result = service.respond(self.rp, self.profile, [])
        _, instruction, payload = self.provider.complete.call_args.args
        self.assertIn(self.profile.style, instruction)
        self.assertNotIn(self.settings.rp_prompt, instruction)
        self.assertIn("into de", instruction)
        self.assertIn("source language is ru", instruction)
        self.assertEqual(json.loads(payload)["utterance"], self.rp.body)
        self.assertEqual((result.operation, result.language, result.source_id), ("draft_rp", "de", ""))
        self.assertEqual(Result.parse(result.packet()).check_request(self.rp), result)

    def test_plain_panel_button_keeps_automatic_character_direction_out_of_translation(self):
        self.service.respond(self.plain, self.profile, [])
        instruction = self.provider.complete.call_args.args[1]
        self.assertNotIn(self.profile.style, instruction)
        self.assertNotIn("in-character", instruction)
        self.assertIn("player's own utterance", instruction)

    def test_rp_falls_back_to_general_direction_without_mixing_history_into_instructions(self):
        history = [{"author": "Страж", "text": "Добро пожаловать!"}]
        profile = replace(self.profile, style="")
        self.service.respond(self.rp, profile, history)
        _, instruction, payload = self.provider.complete.call_args.args
        self.assertIn(self.settings.rp_prompt, instruction)
        self.assertEqual(json.loads(payload)["history"], history)
        self.assertNotIn(history[0]["text"], instruction)
        self.assertNotIn(self.rp.body, instruction)

    def test_older_standalone_session_and_journal_drafts_keep_automatic_rp(self):
        for query in (replace(self.plain, session_version=1), request("draft")):
            self.service.respond(query, self.profile, [])
            self.assertIn(self.profile.style, self.provider.complete.call_args.args[1])

    def test_rp_rejects_empty_oversize_or_mismatched_results_and_can_be_retried(self):
        for text in ("", "я" * 1025):
            with self.assertRaises(ValueError):
                self.service.respond(replace(self.rp, body=text), self.profile, [])
        self.provider.complete.assert_not_called()
        self.provider.complete.side_effect = ['{"language":"ru","reply":"extra"}', self.provider.complete.return_value]
        with self.assertRaises(ValueError):
            self.service.respond(self.rp, self.profile, [])
        result = self.service.respond(self.rp, self.profile, [])
        with self.assertRaises(ValueError):
            result.check_request(self.plain)
        self.assertEqual(len(result.texts), 1)


class OutgoingPipelineTests(PipelineCase):
    def setUp(self):
        super().setUp()
        self.provider.complete.return_value = json.dumps({"language": "ru", "text": "*Stopft die Pfeife.*"})

    def test_player_emote_and_selected_line_have_different_roles_in_user_data(self):
        row = self.respond("draft")
        _, instruction, payload = self.provider.complete.call_args.args
        data = json.loads(payload)
        self.assertEqual((data["selected"]["text"], data["utterance"]), ("Lok'tar!", "*Набиваю трубку табаком.*"))
        self.assertNotIn(data["utterance"], instruction)
        self.assertEqual((row.id, row.source_id, row.texts), ("req", "line", ("*Stopft die Pfeife.*",)))

    def test_disabling_style_still_translates_outgoing_text(self):
        self.service = Translator(self.provider, replace(self.settings, rp=False))
        self.assertEqual(self.respond("draft").language, "de")
        _, instruction, _ = self.provider.complete.call_args.args
        self.assertIn("into de", instruction)
        self.assertNotIn(self.profile.style, instruction)

    def test_profile_style_overrides_default_with_global_fallback(self):
        self.respond("draft")
        self.assertNotIn(self.settings.rp_prompt, self.provider.complete.call_args.args[1])
        self.profile = replace(self.profile, style="")
        self.respond("draft")
        self.assertIn(self.settings.rp_prompt, self.provider.complete.call_args.args[1])

    def test_voice_uses_asr_language_and_only_recognized_text(self):
        result = self.respond("voice", transcript=("Привет\n\nдруг", "ru"))
        _, instruction, payload = self.provider.complete.call_args.args
        self.assertEqual((result.operation, result.language), ("voice", "de"))
        self.assertIn("source language is ru", instruction)
        self.assertEqual(json.loads(payload)["utterance"], "Привет друг")

    def test_missing_empty_oversize_or_invalid_language_voice_fails_before_model(self):
        for value in (None, (" ", "ru"), ("🍃" * 513, "en"), ("Hey", "wrong language")):
            with self.assertRaises(ValueError):
                self.respond("voice", transcript=value)
        self.provider.complete.assert_not_called()
