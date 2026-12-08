import hashlib
import io
import sys
import tempfile
import threading
import unittest
from concurrent.futures import CancelledError, ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from unittest.mock import Mock, patch

from foreverairp import asr_model
from foreverairp.settings import Settings
from foreverairp.voice import LocalRecognizer
from support import GuiCase


FILES = {
    "config.json": b'{"num_languages": 99}',
    "tokenizer.json": b'{"version": "1.0"}',
    "vocabulary.txt": b"hello\nworld\n",
    "model.bin": bytes(range(256)) * 4,
}
MANIFEST = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in FILES.items()}


class ModelDownloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(asr_model, "MODEL_FILES", MANIFEST))
        self.responses = FILES.copy()
        self.http = self.enterContext(patch.object(asr_model, "open_url", side_effect=self.open_file))
        self.stopped = threading.Event()
        self.percentages = []

    def open_file(self, url, *, timeout):
        self.assertGreater(timeout, 0)
        name = url.removeprefix(asr_model.MODEL_URL + "/")
        return io.BytesIO(self.responses[name])

    def download(self):
        return asr_model.download_asr_model(self.directory, self.stopped, self.percentages.append)

    def test_installs_exact_files_and_reports_bounded_monotonic_progress(self):
        folder = self.download()
        self.assertTrue(folder.is_relative_to(self.directory / "models"))
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, FILES)
        self.assertEqual(self.percentages, sorted(set(self.percentages)))
        self.assertEqual((self.percentages[0], self.percentages[-1]), (0, 100))

    def test_repeat_uses_verified_cache_offline(self):
        folder = self.download()
        self.http.reset_mock()
        self.http.side_effect = AssertionError("Unexpected network access")
        self.assertEqual(self.download(), folder)
        self.http.assert_not_called()

    def test_replaces_only_a_corrupt_file_even_when_its_size_matches(self):
        folder = self.download()
        (folder / "tokenizer.json").write_bytes(b"x" * len(FILES["tokenizer.json"]))
        self.http.reset_mock()
        self.download()
        self.assertEqual([call.args[0] for call in self.http.call_args_list], [asr_model.MODEL_URL + "/tokenizer.json"])
        self.assertEqual((folder / "tokenizer.json").read_bytes(), FILES["tokenizer.json"])

    def test_incomplete_oversized_and_wrong_digest_responses_never_replace_target(self):
        folder = self.download()
        target = folder / "model.bin"
        target.write_bytes(b"old")
        weights = FILES["model.bin"]
        for damaged in (weights[:-1], weights + b"x", b"x" * len(weights)):
            self.responses["model.bin"] = damaged
            self.percentages.clear()
            with self.subTest(length=len(damaged)), self.assertRaises(ValueError):
                self.download()
            self.assertEqual(target.read_bytes(), b"old")
            self.assertEqual(list(folder.glob("*.part")), [])
            self.assertNotIn(100, self.percentages)

    def test_cancel_mid_file_cleans_partial_and_retry_reuses_completed_files(self):
        def stop_halfway(percent):
            if percent >= 50:
                self.stopped.set()

        with patch.object(asr_model, "CHUNK_SIZE", 32), self.assertRaises(CancelledError):
            asr_model.download_asr_model(self.directory, self.stopped, stop_halfway)
        self.assertFalse(list(self.directory.rglob("*.part")))
        self.assertFalse(list(self.directory.rglob("model.bin")))
        self.http.reset_mock()
        self.stopped.clear()
        folder = self.download()
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual((folder / "model.bin").read_bytes(), FILES["model.bin"])

    def test_cancel_before_start_creates_no_files_and_sends_no_request(self):
        self.stopped.set()
        with self.assertRaises(CancelledError):
            self.download()
        self.http.assert_not_called()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_http_failure_reports_file_and_status_and_can_be_retried(self):
        self.http.side_effect = HTTPError(asr_model.MODEL_URL, 503, "not available", {}, io.BytesIO())
        with self.assertRaisesRegex(ValueError, "HTTP 503.*config.json"):
            self.download()
        self.http.side_effect = self.open_file
        self.assertTrue((self.download() / "model.bin").is_file())

    def test_two_installers_can_finish_in_the_same_cache(self):
        barrier = threading.Barrier(2)

        def together(url, **kwargs):
            if url.endswith("/model.bin"):
                barrier.wait(timeout=3)
            return self.open_file(url, **kwargs)

        self.http.side_effect = together
        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs = [workers.submit(asr_model.download_asr_model, self.directory, self.stopped, lambda _: None)
                    for _ in range(2)]
            first, second = [job.result(timeout=5) for job in jobs]
        self.assertEqual(first, second)
        self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()}, FILES)


class DownloadGuiTests(GuiCase):
    def test_button_downloads_over_http_and_selects_a_persisted_offline_asr_path(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = FILES[self.path.lstrip("/")]
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), Handler))
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        Settings(hotkey="F4").save(self.app.settings_path)
        self.app.values["hotkey"].set("F9")
        with patch.object(asr_model, "MODEL_FILES", MANIFEST), \
                patch.object(asr_model, "MODEL_URL", f"http://127.0.0.1:{server.server_port}"):
            self.app.download_button.invoke()
            self.wait_for(lambda: self.app.download_stop is None)
        settings = Settings.load(self.app.settings_path)
        self.assertEqual(settings.hotkey, "F4")
        self.assertEqual(self.app.values["hotkey"].get(), "F9")
        self.assertEqual(self.app.settings().model_dir, settings.model_dir)
        self.assertEqual((Path(settings.model_dir) / "model.bin").read_bytes(), FILES["model.bin"])
        module = SimpleNamespace(WhisperModel=Mock())
        with patch.dict(sys.modules, faster_whisper=module):
            LocalRecognizer.load(settings.model_dir)
        module.WhisperModel.assert_called_once_with(settings.model_dir, device="cpu", compute_type="int8",
                                                   local_files_only=True)

    def test_progress_duplicate_clicks_and_chat_work_during_download(self):
        release = threading.Event()
        owner_thread = threading.get_ident()

        def download(directory, stop, progress):
            self.assertNotEqual(threading.get_ident(), owner_thread)
            progress(42)
            release.wait(3)
            return directory / "ready"

        with patch("foreverairp.gui.download_asr_model", side_effect=download) as fetch:
            self.app.download_button.invoke()
            try:
                self.wait_for(lambda: self.app.download_progress.get() == "42 %")
                self.app.download_button.invoke()
                self.app.editor.insert("1.0", "Привет")
                self.app.draft(original=True)
                self.finish_job()
                self.assertEqual(next(iter(self.app.outputs.values())).text, "Привет")
            finally:
                release.set()
            self.wait_for(lambda: self.app.download_stop is None)
            self.assertEqual(fetch.call_count, 1)

    def test_failure_retains_selected_model_and_allows_retry(self):
        previous = str(self.directory / "custom")
        ready = self.directory / "ready"
        self.app.values["model_dir"].set(previous)
        self.app.save()
        with patch("foreverairp.gui.download_asr_model", side_effect=[ValueError("HTTP 503"), ready]):
            self.app.download_button.invoke()
            self.wait_for(lambda: self.app.download_stop is None)
            self.assertIn("503", self.app.status.get())
            self.assertEqual(self.app.values["model_dir"].get(), previous)
            self.assertEqual(Settings.load(self.app.settings_path).model_dir, previous)
            self.app.download_button.invoke()
            self.wait_for(lambda: self.app.download_stop is None)
        self.assertEqual(Settings.load(self.app.settings_path).model_dir, str(ready))

    def test_cancelling_keeps_manual_choice_even_if_the_worker_finishes(self):
        def wait_until_cancelled(directory, stop, progress):
            stop.wait(3)
            return directory / "ready"

        self.app.values["model_dir"].set("custom")
        with patch("foreverairp.gui.download_asr_model", side_effect=wait_until_cancelled):
            self.app.download_button.invoke()
            self.app.cancel_download_button.invoke()
            self.wait_for(lambda: self.app.download_stop is None)
        self.assertIn("отменено", self.app.status.get())
        self.assertEqual(self.app.values["model_dir"].get(), "custom")
        self.assertFalse(self.app.settings_path.exists())

    def test_newer_manual_selection_survives_download_completion(self):
        with patch("foreverairp.gui.download_asr_model", return_value=self.directory / "ready"):
            self.app.download_button.invoke()
            self.app.values["model_dir"].set("another-model")
            self.wait_for(lambda: self.app.download_stop is None)
        self.assertEqual(self.app.values["model_dir"].get(), "another-model")
        self.assertFalse(self.app.settings_path.exists())

    def test_closing_window_cancels_the_download(self):
        exited = threading.Event()

        def wait_for_close(directory, stop, progress):
            if stop.wait(3):
                exited.set()
            raise CancelledError()

        with patch("foreverairp.gui.download_asr_model", side_effect=wait_for_close):
            self.app.download_button.invoke()
            self.app.close()
            self.assertTrue(exited.wait(2))
        self.assertFalse(self.app.settings_path.exists())
