import ctypes
import sys
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from foreverairp.clipboard import ClipboardBusy, ClipboardRequests, WindowsClipboard
from foreverairp.wire import Result
from support import MemoryClipboard, request


class ClipboardTests(unittest.TestCase):
    def setUp(self):
        self.board = MemoryClipboard()
        self.monitor = ClipboardRequests(self.board)
        self.req = request()
        self.result = Result(self.req.id, "translate", self.req.source_id, "en", ("Перевод",))

    def put(self, text):
        self.board.put(text)
        self.monitor.poll()

    def test_only_exact_request_direction_queues_work(self):
        for item in (None, b"image", "обычный текст", "note " + self.req.packet(), self.result.packet(),
                     "FARP1;C,a,,,aa,aa"):
            self.put(item)
            self.assertIsNone(self.monitor.take())
        self.put(self.req.packet())
        self.assertEqual(self.monitor.take().request, self.req)

    def test_malformed_marked_request_reported_once_and_next_request_is_accepted(self):
        with self.assertRaises(ValueError):
            self.put("FARP2;Q,bad")
        self.monitor.poll()
        self.assertIsNone(self.monitor.take())
        self.put(self.req.packet())
        self.assertEqual(self.monitor.take().request, self.req)

    def test_active_duplicate_refreshes_ticket_without_duplicate_work(self):
        self.put(self.req.packet())
        active = self.monitor.take()
        self.put(self.req.packet())
        self.assertEqual(active.sequence, self.board.sequence())
        self.assertTrue(self.monitor.publish(self.result))
        self.monitor.poll()
        self.assertEqual(self.board.text, self.result.packet())
        self.assertIsNone(self.monitor.take())

    def test_foreign_content_even_nontext_survives_late_result(self):
        for other in ("пароль", None, b"image"):
            self.put(self.req.packet())
            self.monitor.take()
            self.board.put(other)
            self.assertFalse(self.monitor.publish(self.result))
            self.assertEqual(self.board.text, other)

    def test_conflicting_active_request_cannot_steal_delivery(self):
        self.put(self.req.packet())
        self.monitor.take()
        collision = replace(self.req, body="different", operation="draft")
        with self.assertRaisesRegex(ValueError, "идентификатор"):
            self.put(collision.packet())
        self.assertFalse(self.monitor.publish(self.result))
        self.assertEqual(self.board.text, collision.packet())

    def test_result_for_another_operation_cannot_replace_the_active_request(self):
        self.put(self.req.packet())
        self.monitor.take()
        with self.assertRaisesRegex(ValueError, "не соответствует"):
            self.monitor.publish(replace(self.result, operation="explain"))
        self.assertEqual(self.board.text, self.req.packet())
        self.assertTrue(self.monitor.publish(self.result))

    def test_incoming_work_is_fifo_and_failure_allows_explicit_retry(self):
        self.put(self.req.packet())
        other = replace(self.req, id="two")
        self.put(other.packet())
        self.put(self.req.packet())
        self.assertEqual(self.monitor.take().request, self.req)
        self.monitor.active = None
        self.assertEqual(self.monitor.take().request, other)
        self.put(self.req.packet())
        self.monitor.active = None
        self.assertEqual(self.monitor.take().request, self.req)

    def test_temporary_clipboard_contention_retries_read_and_write(self):
        self.board.put(self.req.packet())
        with patch.object(self.board, "read", side_effect=ClipboardBusy):
            with self.assertRaises(ClipboardBusy):
                self.monitor.poll()
        self.monitor.poll()
        job = self.monitor.take()
        with patch.object(self.board, "replace", side_effect=ClipboardBusy):
            with self.assertRaises(ClipboardBusy):
                self.monitor.publish(self.result)
        self.assertIs(self.monitor.active, job)
        self.assertTrue(self.monitor.publish(self.result))


class WindowsClipboardTests(unittest.TestCase):
    """Exercise the native critical section against a private UTF-16/wchar buffer."""
    def setUp(self):
        self.packet = request().packet()
        self.set_text(self.packet)
        self.locked = False
        self.version = 17
        self.api = Mock(CF_UNICODETEXT=13, error=OSError)
        self.api.OpenClipboard.side_effect = self.open
        self.api.CloseClipboard.side_effect = self.close
        self.api.GetClipboardSequenceNumber.side_effect = lambda: self.version
        self.api.GetClipboardDataHandle.return_value = 22
        self.api.IsClipboardFormatAvailable.return_value = True
        self.clip = WindowsClipboard.__new__(WindowsClipboard)
        self.clip.hwnd = 12
        self.clip.api = self.api
        self.clip.memory = SimpleNamespace(GlobalLock=lambda _: ctypes.addressof(self.buffer),
                                           GlobalUnlock=Mock(), GlobalSize=lambda _: ctypes.sizeof(self.buffer))

    def set_text(self, text):
        self.buffer = ctypes.create_unicode_buffer(text)

    def open(self, hwnd):
        self.assertEqual(hwnd, 12)
        self.assertFalse(self.locked)
        self.locked = True

    def close(self):
        self.assertTrue(self.locked)
        self.locked = False

    def test_prefix_only_is_read_for_unrelated_text(self):
        self.set_text("ordinary text" * 10000)
        with patch("ctypes.wstring_at", wraps=ctypes.wstring_at) as read:
            self.assertEqual(self.clip.read(), (17, None))
        self.assertEqual([c.args[1] for c in read.call_args_list], [len("FARP2;Q,")])
        self.assertFalse(self.locked)

    def test_nontext_does_not_read_global_memory(self):
        self.api.IsClipboardFormatAvailable.return_value = False
        self.assertEqual(self.clip.read(), (17, None))
        self.api.GetClipboardDataHandle.assert_not_called()

    def test_compare_empty_and_write_all_occur_under_one_lock(self):
        events = []
        self.api.EmptyClipboard.side_effect = lambda: events.append(("empty", self.locked))
        self.api.SetClipboardText.side_effect = lambda text, fmt: events.append((text, self.locked, fmt))
        self.assertTrue(self.clip.replace(17, self.packet, "result"))
        self.assertEqual(events, [("empty", True), ("result", True, 13)])
        self.api.OpenClipboard.assert_called_once()
        self.assertFalse(self.locked)

    def test_changed_sequence_or_contents_preserve_all_clipboard_formats(self):
        self.assertFalse(self.clip.replace(16, self.packet, "new"))
        self.assertFalse(self.clip.replace(17, "other request", "new"))
        self.api.GetClipboardSequenceNumber.side_effect = [17, 18]
        self.assertFalse(self.clip.replace(17, self.packet, "new"))
        self.api.EmptyClipboard.assert_not_called()

    def test_busy_and_write_failure_leave_lock_ownership_consistent(self):
        self.api.OpenClipboard.side_effect = OSError("busy")
        with self.assertRaises(ClipboardBusy):
            self.clip.read()
        self.api.CloseClipboard.assert_not_called()
        self.api.OpenClipboard.side_effect = self.open
        self.api.SetClipboardText.side_effect = OSError("write")
        with self.assertRaises(OSError):
            self.clip.replace(17, self.packet, "result")
        self.assertFalse(self.locked)

    @unittest.skipUnless(sys.platform == "win32", "требуется Win32 GlobalAlloc")
    def test_reads_real_windows_movable_memory_without_accessing_users_clipboard(self):
        clip = WindowsClipboard(12)
        kernel = clip.memory
        kernel.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel.GlobalAlloc.restype = ctypes.c_void_p
        kernel.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel.GlobalFree.restype = ctypes.c_void_p
        handle = kernel.GlobalAlloc(2, ctypes.sizeof(self.buffer))  # GMEM_MOVEABLE
        self.assertTrue(handle)
        self.addCleanup(kernel.GlobalFree, handle)
        address = kernel.GlobalLock(handle)
        self.assertTrue(address)
        try:
            ctypes.memmove(address, self.buffer, ctypes.sizeof(self.buffer))
        finally:
            kernel.GlobalUnlock(handle)
        clip.api = self.api
        self.api.GetClipboardDataHandle.return_value = handle
        self.assertEqual(clip.read(), (17, self.packet))
