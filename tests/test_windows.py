import ctypes
import json
import sys
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import Mock

from foreverairp.settings import Settings
from foreverairp.windows import read_secret, server_key_path, watch_hotkey, write_secret


class KeySequence:
    """Drive Win32 message delivery and key state without consuming real keystrokes."""
    def __init__(self, ticks):
        self.ticks = iter(ticks)
        self.user32 = Mock()
        self.user32.RegisterHotKey.return_value = True
        self.user32.PeekMessageW.side_effect = self.peek
        self.user32.GetAsyncKeyState.side_effect = lambda _: self.state
        self.wait(0)

    def wait(self, _):
        item = next(self.ticks, None)
        self.done = item is None
        if item:
            self.pending, self.state = item

    def is_set(self):
        return self.done

    def peek(self, address, hwnd, first, last, remove):
        if self.pending:
            self.pending -= 1
            ctypes.cast(address, ctypes.POINTER(wintypes.MSG)).contents.wParam = 1
            return 1
        return 0


class WindowsTests(unittest.TestCase):
    def test_global_registration_and_exact_press_release_edges(self):
        keys = KeySequence([(1, 0x8001), (0, 0x8000), (0, 1), (1, 0)])
        edges, ready = [], Mock()
        watch_hotkey("F8", keys, edges.append, ready, user32=keys.user32)
        keys.user32.RegisterHotKey.assert_called_once_with(None, 1, 0x4000, 0x77)
        keys.user32.UnregisterHotKey.assert_called_once_with(None, 1)
        ready.assert_called_once()
        self.assertEqual(edges, [True, False, True, False])

    def test_rapid_repress_between_polls_still_closes_each_recording(self):
        keys = KeySequence([(1, 0x8000), (1, 0)])
        edges = []
        watch_hotkey("F24", keys, edges.append, lambda: None, user32=keys.user32)
        self.assertEqual(edges, [True, False, True, False])

    def test_an_occupied_hotkey_reports_failure_without_claiming_key(self):
        keys = KeySequence([])
        keys.user32.RegisterHotKey.return_value = False
        ready = Mock()
        with self.assertRaisesRegex(ValueError, "F8"):
            watch_hotkey("F8", keys, Mock(), ready, user32=keys.user32)
        ready.assert_not_called()
        keys.user32.UnregisterHotKey.assert_not_called()

    def test_registration_is_released_if_receiver_raises(self):
        keys = KeySequence([(1, 0x8000)])
        with self.assertRaises(RuntimeError):
            watch_hotkey("F2", keys, Mock(side_effect=RuntimeError()), Mock(), user32=keys.user32)
        keys.user32.UnregisterHotKey.assert_called_once_with(None, 1)

    def test_unsupported_key_does_not_start_listening(self):
        keys = KeySequence([])
        with self.assertRaises(ValueError):
            watch_hotkey("A", keys, Mock(), Mock(), user32=keys.user32)
        keys.user32.RegisterHotKey.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "требуется Windows DPAPI")
    def test_windows_protects_secrets_and_keeps_each_server_key_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            first = server_key_path(directory, "https://one.example/v1/")
            second = server_key_path(directory, "https://two.example/v1")
            key = b"sample-key-for-dpapi-test"
            write_secret(first, key)
            self.assertEqual(read_secret(server_key_path(directory, "https://one.example/v1")), key)
            self.assertNotIn(key, first.read_bytes())
            self.assertEqual(read_secret(second), b"")
            first.write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "расшифровать"):
                read_secret(first)

    def test_settings_restore_new_defaults_and_ignore_unrelated_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"target":"fr","extra":3}', encoding="utf-8")
            settings = Settings.load(path)
            self.assertEqual((settings.target, settings.hotkey), ("fr", "F8"))
            settings.save(path)
            self.assertNotIn("extra", json.loads(path.read_bytes()))
            self.assertNotIn("key", json.loads(path.read_bytes()))

    def test_invalid_settings_cannot_overwrite_saved_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            Settings().save(path)
            with self.assertRaises(ValueError):
                Settings(hotkey="F25").save(path)
            self.assertEqual(Settings.load(path), Settings())
