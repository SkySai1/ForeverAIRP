import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from foreverairp.context import ContextStore, Profile
from foreverairp.wire import Result
from support import request


class ContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.store = ContextStore(self.directory)
        self.row = request()

    def process(self, row, observe=None):
        def generate(profile, history):
            if observe:
                observe(profile, history)
            return Result(row.id, row.operation, row.source_id, "en", ("Перевод",))
        return self.store.process(row, generate)

    def test_profile_and_knowledge_survive_restart_and_remain_character_specific(self):
        profile = Profile(self.row.character, "Кузнец из Штормграда", "Говори коротко.", "В городе ярмарка.", "Клин = меч")
        self.store.save_profile(profile)
        reloaded = ContextStore(self.directory)
        self.assertEqual(reloaded.characters(), [profile.character])
        self.assertEqual(reloaded.profile(profile.character), profile)
        self.assertEqual(reloaded.profile("Руна-Иной мир"), Profile("Руна-Иной мир"))
        observe = Mock()
        self.process(self.row, observe)
        observe.assert_called_once_with(profile, [])

    def test_invalid_profile_edits_preserve_saved_notes(self):
        profile = Profile("Hero-Realm", style="Old")
        self.store.save_profile(profile)
        for bad in (replace(profile, lore="я" * 2049), replace(profile, character="\u3000"),
                    replace(profile, character="x\nworld")):
            with self.assertRaises(ValueError):
                self.store.save_profile(bad)
        self.assertEqual(self.store.profile(profile.character), profile)

    def test_history_is_limited_ordered_and_scoped_by_speaker_channel_and_character(self):
        for i in range(10):
            self.process(replace(self.row, id=f"q{i}", source_id=f"s{i}", original=f"line{i}"))
        for i, change in enumerate(({"author": "Other"}, {"channel": "RAID"}, {"character": "Other-Realm"})):
            self.process(replace(self.row, id=f"other{i}", source_id=f"other{i}", original="private", **change))
        observe = Mock()
        self.process(self.row, observe)
        self.assertEqual([r["text"] for r in observe.call_args.args[1]], [f"line{i}" for i in range(2, 10)])

    def test_same_line_used_for_another_operation_does_not_repeat_it_in_history(self):
        self.process(self.row)
        observe = Mock()
        self.process(replace(self.row, id="explain", operation="explain"), observe)
        self.assertEqual(observe.call_args.args[1], [])
        self.process(replace(self.row, id="next", source_id="next"), observe)
        self.assertEqual(observe.call_args.args[1], [{"author": "Thrall", "text": self.row.original}])

    def test_unrelated_standalone_draft_sees_no_dialogue(self):
        self.process(self.row)
        observe = Mock()
        self.process(request("draft", id="draft", source_id=""), observe)
        self.assertEqual(observe.call_args.args[1], [])

    def test_selected_whispers_remember_both_sides_of_the_same_private_conversation(self):
        whisper = replace(self.row, channel="WHISPER", original="Tea?")
        self.process(whisper)
        self.process(replace(whisper, id="w2", source_id="s2", channel="WHISPER_OUT", original="Yes, please."))
        self.process(replace(whisper, id="w3", source_id="s3", author="Other", original="Other whisper"))
        observe = Mock()
        self.process(replace(whisper, id="w4", source_id="s4", original="Here."), observe)
        self.assertEqual(observe.call_args.args[1], [{"author": "Thrall", "text": "Tea?"},
                                                    {"author": self.row.character, "text": "Yes, please."}])

    def test_cached_result_survives_restart_and_model_errors_do_not_create_partial_history(self):
        with self.assertRaisesRegex(RuntimeError, "provider"):
            self.store.process(self.row, Mock(side_effect=RuntimeError("provider")))
        self.assertIsNone(self.store.recall(self.row))
        observe = Mock()
        result, fresh = self.process(self.row, observe)
        self.assertTrue(fresh)
        self.assertEqual(observe.call_args.args[1], [])
        cached = ContextStore(self.directory).process(self.row, Mock(side_effect=AssertionError))
        self.assertEqual(cached, (result, False))

    def test_changed_request_or_source_identity_cannot_replace_past_result(self):
        result, _ = self.process(self.row)
        with self.assertRaisesRegex(ValueError, "request"):
            self.process(replace(self.row, operation="explain"))
        with self.assertRaisesRegex(ValueError, "source message"):
            self.process(replace(self.row, id="new", original="changed"))
        self.assertEqual(self.store.recall(self.row), result)

    def test_concurrent_instances_generate_once_and_get_the_same_result(self):
        release, started = threading.Event(), threading.Event()
        result = Result(self.row.id, self.row.operation, self.row.source_id, "en", ("Ответ",))

        def generate(*_):
            started.set()
            self.assertTrue(release.wait(2))
            return result

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.store.process, self.row, generate)
            self.assertTrue(started.wait(1))
            other = pool.submit(ContextStore(self.directory).process, self.row, Mock(side_effect=AssertionError))
            release.set()
            self.assertEqual((first.result(), other.result()), ((result, True), (result, False)))
