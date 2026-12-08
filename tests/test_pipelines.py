import json
import unittest
from dataclasses import replace
from unittest.mock import Mock

from foreverairp.context import Profile
from foreverairp.service import Translator
from foreverairp.settings import Settings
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
