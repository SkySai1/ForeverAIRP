import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from foreverairp.settings import Settings
from foreverairp.voice import MAX_PCM, RATE, LocalRecognizer, PushToTalk, run_voice


PCM = b"\x01\x00\xff\xff" * 80


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        self.recognizer = LocalRecognizer(self.model)
        self.model.transcribe.return_value = ([SimpleNamespace(text="  Good "), SimpleNamespace(text="morning!")],
                                              SimpleNamespace(language="en"))

    def test_auto_transcribes_full_pcm_as_mono_wave_and_returns_detected_language(self):
        def transcribe(audio, language, vad_filter):
            self.assertIsNone(language)
            self.assertTrue(vad_filter)
            with wave.open(audio, "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, RATE))
                self.assertEqual(wav.readframes(wav.getnframes()), PCM)
            return self.model.transcribe.return_value

        self.model.transcribe.side_effect = transcribe
        self.assertEqual(self.recognizer.recognize(PCM, "auto"), ("Good morning!", "en"))

    def test_language_variant_uses_base_hint_and_preserves_full_tag(self):
        self.assertEqual(self.recognizer.recognize(PCM, "pt-BR")[1], "pt-BR")
        self.assertEqual(self.model.transcribe.call_args.kwargs["language"], "pt")

    def test_empty_silent_and_invalid_pcm_do_not_invoke_model(self):
        for pcm in (b"", bytes(320), b"x", bytes(MAX_PCM + 2)):
            with self.subTest(length=len(pcm)), self.assertRaises(ValueError):
                self.recognizer.recognize(pcm, "auto")
        self.model.transcribe.assert_not_called()

    def test_no_speech_segments_give_an_actionable_error(self):
        self.model.transcribe.return_value = (iter([SimpleNamespace(text="  ")]), SimpleNamespace(language="en"))
        with self.assertRaisesRegex(ValueError, "не распознана"):
            self.recognizer.recognize(PCM, "auto")

    def test_generator_is_consumed_while_wave_is_open(self):
        def transcribe(audio, **kwargs):
            def segments():
                self.assertFalse(audio.closed)
                yield SimpleNamespace(text="one")
                yield SimpleNamespace(text="two")
            return segments(), SimpleNamespace(language="en")

        self.model.transcribe.side_effect = transcribe
        self.assertEqual(self.recognizer.recognize(PCM, "en")[0], "one two")

    def test_load_requires_local_assets_and_disables_model_downloads(self):
        module = SimpleNamespace(WhisperModel=Mock(return_value=self.model))
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, faster_whisper=module):
            with self.assertRaisesRegex(ValueError, "локальную"):
                LocalRecognizer.load(temp)
            module.WhisperModel.assert_not_called()
            for name in ("model.bin", "tokenizer.json"):
                (Path(temp) / name).touch()
            self.assertIs(LocalRecognizer.load(temp).model, self.model)
            module.WhisperModel.assert_called_once_with(temp, device="cpu", compute_type="int8", local_files_only=True)


class PushToTalkTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock()
        self.ptt = PushToTalk(self.factory)

    def audio(self, data=PCM, status=None):
        self.factory.call_args.kwargs["callback"](data, len(data) // 2, None, status)

    def test_held_key_creates_one_stream_and_joins_pcm_chunks_in_order(self):
        self.ptt.press()
        self.audio(PCM[:40])
        self.ptt.press()
        self.audio(PCM[40:])
        self.assertEqual(self.ptt.release(), PCM)
        self.assertEqual(self.factory.call_count, 1)
        self.assertEqual(self.factory.call_args.kwargs["channels"], 1)
        self.factory.return_value.close.assert_called_once()

    def test_spurious_release_and_cancellation_produce_no_transcript(self):
        self.assertIsNone(self.ptt.release())
        self.ptt.press()
        self.audio()
        self.ptt.cancel()
        self.assertIsNone(self.ptt.release())
        self.assertFalse(self.ptt.pcm)

    def test_device_start_failure_releases_stream_and_next_press_succeeds(self):
        self.factory.return_value.start.side_effect = [OSError("busy"), None]
        with self.assertRaises(OSError):
            self.ptt.press()
        self.factory.return_value.close.assert_called_once()
        self.ptt.press()
        self.audio()
        self.assertEqual(self.ptt.release(), PCM)

    def test_independent_presses_never_share_samples(self):
        for sample in (PCM, b"\x02\x00" * 20):
            self.ptt.press()
            self.audio(sample)
            self.assertEqual(self.ptt.release(), sample)
        self.assertIsNone(self.ptt.release())

    def test_empty_recording_and_overrun_are_reported_on_release(self):
        self.ptt.press()
        with self.assertRaisesRegex(ValueError, "пуста"):
            self.ptt.release()
        self.ptt.press()
        self.audio(status="input overflow")
        with self.assertRaisesRegex(ValueError, "пропустил"):
            self.ptt.release()

    def test_duration_limit_rejects_partial_recording(self):
        self.ptt.press()
        self.audio(bytes(MAX_PCM))
        self.audio(b"\x01\x00")
        self.assertEqual(len(self.ptt.pcm), MAX_PCM)
        with self.assertRaisesRegex(ValueError, "секунд"):
            self.ptt.release()

    def test_can_capture_a_second_utterance_while_recognizer_is_busy(self):
        stopped, transcribing, second_captured = (threading.Event() for _ in range(3))
        recordings, transcripts, errors = [], [], []

        def listen(key, stop, edge, ready):
            ready()
            edge(True)
            edge(False)
            if transcribing.wait(2):
                edge(True)
                edge(False)
            stop.wait(3)

        def microphone(callback, **kwargs):
            data = bytes([len(recordings) + 1, 0]) * 80
            recordings.append(data)
            return SimpleNamespace(start=lambda: callback(data, 80, None, None), close=lambda: None,
                                   stop=lambda: second_captured.set() if len(recordings) == 2 else None)

        def recognize(pcm, language):
            transcribing.set()
            if not second_captured.wait(2):
                raise ValueError("Second capture stalled")
            return str(pcm[0]), "en"

        def notify(kind, value):
            if kind == "transcript":
                transcripts.append(value)
                if len(transcripts) == 2:
                    stopped.set()
            elif kind == "error":
                errors.append(value)

        with patch.dict(sys.modules, sounddevice=SimpleNamespace(RawInputStream=microphone)), \
                patch("foreverairp.voice.watch_hotkey", side_effect=listen), \
                patch.object(LocalRecognizer, "load", return_value=SimpleNamespace(recognize=recognize)):
            run_voice(Settings(), stopped, notify)
        self.assertEqual((transcripts, errors), ([("1", "en"), ("2", "en")], []))
