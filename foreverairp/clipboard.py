"""Poll only the marked request direction and conditionally replace a clipboard snapshot."""

import ctypes
from contextlib import contextmanager
from dataclasses import dataclass

from .wire import MAX_PACKET, REQUEST_MARK, Request


class ClipboardBusy(Exception):
    pass


class WindowsClipboard:
    def __init__(self, hwnd):
        import win32clipboard

        self.api = win32clipboard
        self.hwnd = hwnd
        self.memory = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, result in (("GlobalSize", ctypes.c_size_t), ("GlobalLock", ctypes.c_void_p),
                             ("GlobalUnlock", ctypes.c_int)):
            function = getattr(self.memory, name)
            function.argtypes = [ctypes.c_void_p]
            function.restype = result

    @contextmanager
    def _open(self):
        try:
            self.api.OpenClipboard(self.hwnd)
        except self.api.error as exc:
            raise ClipboardBusy from exc
        try:
            yield
        finally:
            self.api.CloseClipboard()

    def sequence(self):
        return self.api.GetClipboardSequenceNumber()

    def _marked_text(self):
        if not self.api.IsClipboardFormatAvailable(self.api.CF_UNICODETEXT):
            return None
        handle = int(self.api.GetClipboardDataHandle(self.api.CF_UNICODETEXT))
        capacity = self.memory.GlobalSize(handle) // ctypes.sizeof(ctypes.c_wchar)
        if capacity < len(REQUEST_MARK):
            return None
        address = self.memory.GlobalLock(handle)
        if not address:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if ctypes.wstring_at(address, len(REQUEST_MARK)) != REQUEST_MARK:
                return None
            return ctypes.wstring_at(address, min(capacity, MAX_PACKET + 1)).partition("\0")[0]
        finally:
            self.memory.GlobalUnlock(handle)

    def read(self):
        with self._open():
            text = self._marked_text()
            return self.sequence(), text

    def replace(self, sequence, expected, result):
        with self._open():
            if self.sequence() != sequence or self._marked_text() != expected or self.sequence() != sequence:
                return False
            self.api.EmptyClipboard()
            self.api.SetClipboardText(result, self.api.CF_UNICODETEXT)
            return True


@dataclass
class ClipboardJob:
    request: Request
    sequence: int
    packet: str


class ClipboardRequests:
    def __init__(self, clipboard):
        self.clipboard = clipboard
        self.sequence = None
        self.waiting = {}
        self.active = None

    def poll(self):
        if self.clipboard.sequence() == self.sequence:
            return
        self.sequence, packet = self.clipboard.read()
        if packet is None:
            return
        request = Request.parse(packet)
        previous = self.active if self.active and self.active.request.id == request.id else self.waiting.get(request.id)
        if previous:
            if previous.request != request:
                raise ValueError("Разные запросы имеют одинаковый идентификатор.")
            previous.sequence, previous.packet = self.sequence, packet
        elif len(self.waiting) < 120:
            self.waiting[request.id] = ClipboardJob(request, self.sequence, packet)
            return True
        else:
            raise ValueError("Очередь заполнена. Скопируйте запрос ещё раз после обработки.")

    def take(self):
        if self.active is None and self.waiting:
            self.active = self.waiting.pop(next(iter(self.waiting)))
            return self.active
        return None

    def publish(self, result):
        job = self.active
        result.check_request(job.request)
        replaced = self.clipboard.replace(job.sequence, job.packet, result.packet())
        self.active = None
        return replaced
