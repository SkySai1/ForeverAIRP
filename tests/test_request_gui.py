import json
import struct
import sys
import threading
import wave
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from foreverairp.clipboard import ClipboardBusy
from foreverairp.voice import LocalRecognizer
from foreverairp.windows import play_cue, speak_translation
from foreverairp.wire import RESULT_MARK, Request, Result
from support import Game, GuiCase, request, translated


class RequestGuiCase(GuiCase):
    def setUp(self):
        super().setUp()
        self.app.values["server_model"].set("local")
        self.provider = Mock()
        self.provider.complete.return_value = json.dumps({"language": "en", "text": "Перевод | <tag>"})
        self.enterContext(patch.object(self.app, "_provider", return_value=self.provider))

    def deliver(self, query):
        self.clipboard.put(query.packet())
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        return Result.parse(self.clipboard.text)


class RequestGuiTests(RequestGuiCase):
    def test_slow_provider_cannot_overwrite_unrelated_clipboard_and_recopy_recovers_without_inference(self):
        query = request()
        started, release = threading.Event(), threading.Event()

        def complete(*_):
            started.set()
            self.assertTrue(release.wait(2))
            return self.provider.complete.return_value

        self.provider.complete.side_effect = complete
        self.clipboard.put(query.packet())
        self.wait_for(started.is_set)
        self.clipboard.put("Личный текст")
        release.set()
        self.wait_for(lambda: "Буфер изменился" in self.app.status.get())
        self.assertEqual(self.clipboard.text, "Личный текст")
        self.root.bell.assert_not_called()
        self.assertEqual(self.heard(), ["received", "ready"])
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.app.copy()
        self.app.values["server_model"].set("")
        result = self.deliver(query)
        self.assertEqual(put.call_args.args[0], result.packet())
        self.assertEqual(self.provider.complete.call_count, 1)

    def test_bad_packet_and_provider_failure_allow_explicit_recopy(self):
        self.clipboard.put("FARP2;Q,bad")
        self.wait_for(lambda: "Ошибка чтения" in self.app.status.get())
        self.assertEqual(self.heard(), [])
        query = request()
        self.provider.complete.side_effect = [ValueError("HTTP 429"), self.provider.complete.return_value]
        self.clipboard.put(query.packet())
        self.wait_for(lambda: "429" in self.app.status.get())
        self.assertEqual(self.heard(), ["received"])
        self.assertEqual(self.clipboard.text, query.packet())
        self.assertEqual(self.deliver(query).id, query.id)
        self.assertEqual(len(self.app.outputs), 1)

    def test_temporarily_locked_clipboard_keeps_finished_result_until_publish(self):
        query = request()
        with patch.object(self.clipboard, "replace", side_effect=ClipboardBusy) as write:
            self.clipboard.put(query.packet())
            self.wait_for(lambda: write.call_count >= 2)
            self.assertEqual(self.clipboard.text, query.packet())
            self.root.bell.assert_not_called()
            self.assertEqual(self.heard(), ["received"])
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(self.provider.complete.call_count, 1)
        self.assertEqual(self.heard(), ["received", "ready"])

    def test_second_request_arriving_during_first_is_processed_in_order(self):
        query = request()
        second = replace(query, operation="explain", id="next")
        release = threading.Event()
        calls = []

        def work(_, instruction, data):
            calls.append(instruction)
            if len(calls) == 1:
                release.wait(2)
            return self.provider.complete.return_value

        self.provider.complete.side_effect = work
        self.clipboard.put(query.packet())
        self.wait_for(lambda: len(calls) == 1)
        self.clipboard.put(second.packet())
        self.wait_for(lambda: second.id in self.app.exchange.waiting)
        release.set()
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(Result.parse(self.clipboard.text).id, second.id)
        self.assertEqual(self.app.outgoing.get_children(), ("R-req", "R-next"))
        self.assertIn("Explain", calls[1])

    def test_profile_editor_persists_notes_and_applies_them_on_next_request(self):
        query = request("draft")
        self.app.profile_name.set(query.character)
        self.app.profile_fields["biography"].insert("1.0", "Старый следопыт")
        self.app._save_profile()
        self.finish_job()
        self.app.profile_fields["biography"].delete("1.0", "end")
        self.app._load_profile()
        self.assertEqual(self.app.profile_fields["biography"].get("1.0", "end-1c"), "Старый следопыт")
        self.deliver(query)
        payload = json.loads(self.provider.complete.call_args.args[-1])
        self.assertEqual(payload["biography"], "Старый следопыт")

    def test_manual_copy_rejects_mixing_two_correlated_envelopes(self):
        self.deliver(request())
        self.deliver(request("explain", id="second"))
        self.app.outgoing.selection_set(self.app.outgoing.get_children())
        with patch.object(self.root, "clipboard_clear") as clear:
            self.app._action(self.app.copy)
        clear.assert_not_called()
        self.assertIn("один результат", self.app.status.get())

    def test_npc_explanation_and_three_replies_return_to_selected_lua_journal_row(self):
        game = Game()
        game.capture("Light be with you.", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.command("journal")
        game.click(game.journal, "Объяснить")
        explanation = self.deliver(Request.parse(game.field.text))
        game.deliver(explanation.packet())
        self.assertEqual(game.addon.history[1].kind, "E")
        self.assertEqual(game.addon.history[1].author, "Страж")
        game.click(game.journal, "Варианты ответа")
        self.provider.complete.return_value = json.dumps({"language": "en", "options": ["Thank you.", "Farewell.", "*Bows.*"]})
        options = self.deliver(Request.parse(game.field.text))
        game.deliver(options.packet())
        game.click(game.journal, "Повторить запрос")
        game.deliver(self.deliver(Request.parse(game.field.text)).packet())
        self.assertEqual(list(game.addon.drafts.values()), ["Thank you.", "Farewell.", "*Bows.*"])
        self.assertEqual(self.provider.complete.call_count, 2)
        self.assertIsNone(game.g.activeChat)


class VoiceRequestTests(RequestGuiCase):
    def idle_mic(self):
        device = {}

        def listen(settings, stopped, notify):
            device["notify"] = notify
            notify("ready", settings.hotkey)
            stopped.wait(4)

        self.enterContext(patch("foreverairp.gui.run_voice", side_effect=listen))
        query = request("voice", source_id="")
        self.clipboard.put(query.packet())
        self.wait_for(lambda: self.app.awaiting_voice and "notify" in device)
        return query, device["notify"]

    def test_game_voice_request_uses_local_pcm_asr_then_returns_an_editable_correlated_draft(self):
        game = Game()
        game.capture("Tea?", "Страж", "CHAT_MSG_MONSTER_SAY")
        game.command("journal")
        game.click(game.journal, "Голос")
        query = Request.parse(game.field.text)
        press = threading.Event()
        pcm = b"\x01\x00\x02\x00" * 60

        def hotkey(name, stopped, edge, ready):
            ready()
            if press.wait(2):
                edge(True)
                edge(False)
            stopped.wait(4)

        def stream(callback, **_):
            return SimpleNamespace(start=lambda: callback(pcm, 120, None, None), stop=lambda: None, close=lambda: None)

        recognizer = Mock()
        recognizer.recognize.return_value = ("Да, пожалуйста!", "ru")
        with patch.dict(sys.modules, sounddevice=SimpleNamespace(RawInputStream=stream)), \
                patch.object(LocalRecognizer, "load", return_value=recognizer), \
                patch("foreverairp.voice.watch_hotkey", side_effect=hotkey):
            self.clipboard.put(game.field.text)
            self.wait_for(lambda: self.app.status.get() == "Для записи удерживайте F8.")
            press.set()
            self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
            self.app.toggle_voice()
            self.wait_for(lambda: self.app.voice_stop is None)
        recognizer.recognize.assert_called_once_with(pcm, "auto")
        result = Result.parse(self.clipboard.text)
        self.assertEqual((result.id, result.source_id), (query.id, query.source_id))
        content = json.loads(self.provider.complete.call_args.args[-1])
        self.assertEqual((content["utterance"], content["selected"]["author"]), ("Да, пожалуйста!", "Страж"))
        game.deliver(self.clipboard.text)
        self.assertEqual((game.editor.text, game.g.sent), (result.texts[0], 0))

    def test_older_unbound_transcript_stays_in_editor_until_requested_recording_arrives(self):
        query, notify = self.idle_mic()
        notify("transcript", ("старая запись", "ru"))
        self.wait_for(lambda: self.app.editor.get("1.0", "end-1c") == "старая запись")
        self.provider.complete.assert_not_called()
        ticket = notify("press", None)
        self.assertEqual(ticket, query.id)
        self.assertIsNone(notify("press", None))
        notify("voice_result", ("foreign", ("не моя", "ru")))
        notify("voice_result", (ticket, ("Новая запись", "ru")))
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(json.loads(self.provider.complete.call_args.args[-1])["utterance"], "Новая запись")

    def test_new_text_request_waits_for_earlier_voice_job_and_receives_its_own_result(self):
        query, notify = self.idle_mic()
        self.clipboard.put(request(id="typed").packet())
        self.wait_for(lambda: "typed" in self.app.exchange.waiting)
        ticket = notify("press", None)
        self.assertEqual(ticket, query.id)
        notify("voice_result", (ticket, ("Мой ответ", "ru")))
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(Result.parse(self.clipboard.text).id, "typed")
        self.assertEqual(self.app.outgoing.get_children(), ("R-req", "R-typed"))

    def test_turning_microphone_off_releases_unrecorded_job_and_continues_queue(self):
        self.idle_mic()
        self.clipboard.put(request(id="typed").packet())
        self.wait_for(lambda: "typed" in self.app.exchange.waiting)
        self.app.toggle_voice()
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(self.app.outgoing.get_children(), ("R-req", "R-typed"))
        self.assertEqual(self.app.transactions.rows["R-req"].state, "failed")
        self.assertFalse(self.app.awaiting_voice)

    def test_cached_voice_result_can_be_delivered_without_starting_microphone(self):
        query = request("voice")
        result = Result(query.id, query.operation, query.source_id, "en", ("Hello",))
        self.app.memory.process(query, lambda *_: result)
        with patch.object(self.app, "toggle_voice", side_effect=AssertionError):
            self.assertEqual(self.deliver(query), result)
        self.provider.complete.assert_not_called()

    def test_asr_failure_releases_request_and_never_touches_clipboard(self):
        query, notify = self.idle_mic()
        notify("voice_error", (notify("press", None), "Не распознана речь"))
        self.wait_for(lambda: "Не распознана речь" in self.app.status.get())
        self.assertEqual(self.clipboard.text, query.packet())
        self.assertIsNone(self.app.exchange.active)
        self.provider.complete.assert_not_called()


class NotificationTests(RequestGuiCase):
    def test_bundled_cues_contain_distinct_pcm_sounds_and_receipt_is_shorter(self):
        sound_dir = Path(__file__).resolve().parents[1] / "foreverairp" / "sounds"
        durations, pitches = [], []
        for name in ("received", "ready"):
            with wave.open(str(sound_dir / (name + ".wav")), "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth()), (1, 2))
                durations.append(wav.getnframes() / wav.getframerate())
                samples = [v for v, in struct.iter_unpack("<h", wav.readframes(wav.getframerate() // 16))]
                self.assertGreater(max(samples), 1000)
                pitches.append(sum(a <= 0 < b for a, b in zip(samples, samples[1:])))
        self.assertLess(durations[0], durations[1] / 2)
        self.assertNotEqual(*pitches)

    def test_recopy_while_request_is_running_does_not_repeat_the_received_sound(self):
        query = request()
        release, started = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def work(*_):
            started.set()
            release.wait(3)
            return self.provider.complete.return_value

        self.provider.complete.side_effect = work
        self.clipboard.put(query.packet())
        self.wait_for(started.is_set)
        self.clipboard.put(query.packet())
        self.wait_for(lambda: self.app.exchange.sequence == self.clipboard.sequence())
        self.assertEqual(self.heard(), ["received"])
        release.set()
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(self.heard(), ["received", "ready"])

    def test_waiting_request_sounds_as_soon_as_it_is_queued(self):
        self.app.busy = True
        self.clipboard.put(request().packet())
        self.wait_for(lambda: bool(self.app.exchange.waiting))
        self.assertEqual(self.heard(), ["received"])
        self.provider.complete.assert_not_called()
        self.app.busy = False
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(self.heard(), ["received", "ready"])

    def test_audio_playback_is_sequential_and_does_not_block_tk_or_the_clipboard(self):
        release, seen = threading.Event(), []
        self.addCleanup(release.set)

        def play(name):
            seen.append((name, threading.get_ident()))
            if name == "received":
                release.wait(3)

        self.cues.side_effect = play
        self.deliver(request())
        self.assertEqual([name for name, _ in seen], ["received"])
        release.set()
        self.assertEqual(self.heard(), ["received", "ready"])
        self.assertEqual(seen[0][1], seen[1][1])
        self.assertNotEqual(seen[0][1], threading.get_ident())

    def test_missing_audio_device_leaves_result_available_without_system_beep(self):
        audio = Mock(SND_FILENAME=0x20000, SND_NODEFAULT=2)
        audio.PlaySound.side_effect = RuntimeError("no device")
        with patch.dict(sys.modules, winsound=audio):
            self.cues.side_effect = play_cue
            result = self.deliver(request())
            self.assertEqual(self.heard(), ["received", "ready"])
        calls = audio.PlaySound.call_args_list
        self.assertEqual([Path(c.args[0]).name for c in calls], ["received.wav", "ready.wav"])
        self.assertTrue(all(c.args[1] == 0x20002 for c in calls))
        self.assertEqual(Result.parse(self.clipboard.text), result)
        self.root.bell.assert_not_called()


class SpeechTests(RequestGuiCase):
    def test_reply_operations_speak_only_the_translation_once_per_new_result(self):
        self.app.values["speak_translations"].set(True)
        self.provider.complete.return_value = json.dumps({"language": "en", "translation": "Чаю?", "reply": "Please!"})
        with patch("foreverairp.gui.speak_translation") as speak:
            for op in ("reply", "reply_rp"):
                query = request(op, id=op)
                self.deliver(query)
                self.deliver(query)
            self.app.speaker.submit(lambda: None).result(2)
        self.assertEqual([call.args[0] for call in speak.call_args_list], ["Чаю?", "Чаю?"])

    def test_disabled_by_default_but_completion_still_signals(self):
        with patch("foreverairp.gui.speak_translation") as speak:
            self.deliver(request())
        speak.assert_not_called()
        self.assertEqual(self.heard(), ["received", "ready"])

    def test_slow_speech_runs_off_tk_and_a_cached_delivery_does_not_repeat_it(self):
        self.app.values["speak_translations"].set(True)
        release, started = threading.Event(), threading.Event()
        threads = []

        def speak(text, stopped):
            threads.append(threading.get_ident())
            started.set()
            release.wait(3)

        with patch("foreverairp.gui.speak_translation", side_effect=speak) as voice:
            query = request()
            self.deliver(query)
            self.wait_for(started.is_set)
            self.deliver(query)
            release.set()
            self.app.speaker.submit(lambda: None).result(2)
        voice.assert_called_once_with("Перевод | <tag>", self.app.speech_stop)
        self.assertNotEqual(threads[0], threading.get_ident())
        self.assertEqual(self.heard(), ["received", "ready"] * 2)

    def test_explanation_and_draft_are_silent_even_when_speech_is_enabled(self):
        self.app.values["speak_translations"].set(True)
        with patch("foreverairp.gui.speak_translation") as speak:
            self.deliver(request("explain"))
            self.deliver(request("draft", id="two"))
            self.app.speaker.submit(lambda: None).result(2)
        speak.assert_not_called()

    def test_speech_device_error_leaves_result_available_in_clipboard_and_gui(self):
        self.app.values["speak_translations"].set(True)
        with patch("foreverairp.gui.speak_translation", side_effect=OSError("голос недоступен")):
            result = self.deliver(request())
            self.wait_for(lambda: "голос недоступен" in self.app.status.get())
        self.assertEqual(self.app.outputs["R-req"], result)
        self.assertEqual(self.clipboard.text, result.packet())

    def test_manual_log_translation_can_be_spoken_once(self):
        self.app.values["speak_translations"].set(True)
        with patch("foreverairp.gui.speak_translation") as speak:
            self.app._add_output(translated())
            self.app._add_output(translated())
            self.app.speaker.submit(lambda: None).result(2)
        speak.assert_called_once_with(translated().text, self.app.speech_stop)

    def test_sapi_interprets_markup_as_plain_text_and_releases_com_on_failure(self):
        pythoncom = Mock()
        speech = Mock()
        speech.Speak.side_effect = OSError("no voice")
        with patch.dict(sys.modules, pythoncom=pythoncom, **{"win32com.client": SimpleNamespace(Dispatch=lambda _: speech)}):
            with self.assertRaises(OSError):
                speak_translation("<volume>строка</volume>", threading.Event())
        speech.Speak.assert_called_once_with("<volume>строка</volume>", 17)
        pythoncom.CoInitialize.assert_called_once()
        pythoncom.CoUninitialize.assert_called_once()

    def test_disabling_speech_cancels_the_active_voice_and_pending_utterances(self):
        self.app.values["speak_translations"].set(True)
        stopped = self.app.speech_stop
        speech = Mock()
        speech.WaitUntilDone.side_effect = lambda _: self.app.values["speak_translations"].set(False) or False
        modules = {"pythoncom": Mock(), "win32com.client": SimpleNamespace(Dispatch=lambda _: speech)}
        with patch.dict(sys.modules, modules):
            speak_translation("первая", stopped)
            speak_translation("вторая", stopped)
        self.assertEqual([c.args for c in speech.Speak.call_args_list], [("первая", 17), ("", 3)])
