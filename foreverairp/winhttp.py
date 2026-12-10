"""Use WinHTTP's current-user proxy selection while streaming the response to urllib."""

import ctypes
import io
from contextlib import ExitStack
from ctypes import POINTER, byref, c_int, c_size_t, c_void_p
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, WORD
from email.parser import Parser
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.response import addinfourl

from .i18n import tr

WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY = 4
WINHTTP_FLAG_SECURE = 0x00800000
WINHTTP_OPTION_DISABLE_FEATURE = 63
WINHTTP_DISABLE_COOKIES = 1
WINHTTP_DISABLE_REDIRECTS = 2
WINHTTP_QUERY_RAW_HEADERS_CRLF = 22
ERROR_INSUFFICIENT_BUFFER = 122

_dll = ctypes.WinDLL("winhttp", use_last_error=True)


def _bind(name, result, *args):
    func = getattr(_dll, name)
    func.restype = result
    func.argtypes = args
    return func


_open = _bind("WinHttpOpen", HANDLE, LPCWSTR, DWORD, LPCWSTR, LPCWSTR, DWORD)
_connect = _bind("WinHttpConnect", HANDLE, HANDLE, LPCWSTR, WORD, DWORD)
_open_request = _bind("WinHttpOpenRequest", HANDLE, HANDLE, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, c_void_p, DWORD)
_set_option = _bind("WinHttpSetOption", BOOL, HANDLE, DWORD, c_void_p, DWORD)
_timeouts = _bind("WinHttpSetTimeouts", BOOL, HANDLE, c_int, c_int, c_int, c_int)
_send = _bind("WinHttpSendRequest", BOOL, HANDLE, LPCWSTR, DWORD, c_void_p, DWORD, DWORD, c_size_t)
_receive = _bind("WinHttpReceiveResponse", BOOL, HANDLE, c_void_p)
_headers = _bind("WinHttpQueryHeaders", BOOL, HANDLE, DWORD, LPCWSTR, c_void_p, POINTER(DWORD), POINTER(DWORD))
_read = _bind("WinHttpReadData", BOOL, HANDLE, c_void_p, DWORD, POINTER(DWORD))
_close = _bind("WinHttpCloseHandle", BOOL, HANDLE)


def _checked(result):
    if not result:
        raise URLError(ctypes.WinError(ctypes.get_last_error()))
    return result


class _Body(io.RawIOBase):
    def __init__(self, request, handles):
        self.request = request
        self.handles = handles

    def readable(self):
        return True

    def readinto(self, buffer):
        count = DWORD()
        data = (ctypes.c_char * len(buffer)).from_buffer(buffer)
        _checked(_read(self.request, data, len(buffer), byref(count)))
        return count.value

    def close(self):
        self.handles.close()
        super().close()


def _response_headers(request):
    size = DWORD()
    if not _headers(request, WINHTTP_QUERY_RAW_HEADERS_CRLF, None, None, byref(size), None):
        if ctypes.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            _checked(False)
    raw = ctypes.create_unicode_buffer(size.value // ctypes.sizeof(ctypes.c_wchar))
    _checked(_headers(request, WINHTTP_QUERY_RAW_HEADERS_CRLF, None, raw, byref(size), None))
    status_line, _, fields = raw.value.partition("\r\n")
    _, code, *reason = status_line.split(" ", 2)
    return int(code), reason[0] if reason else "", Parser().parsestr(fields)


def open_request(req):
    url = urlsplit(req.full_url)
    secure = url.scheme == "https"
    host = url.hostname.encode("idna").decode("ascii")
    if ":" in host:
        host = f"[{host}]"
    headers = []
    for name, value in req.header_items():
        if name.lower() in {"host", "content-length", "proxy-authorization"}:
            continue
        if ":" in name or any(c in name or c in value for c in "\r\n\0"):
            raise ValueError(tr("Invalid character in an HTTP header."))
        headers.append(f"{name}: {value}\r\n")
    with ExitStack() as handles:
        session = _checked(_open("ForeverAIRP", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, None, None, 0))
        handles.callback(_close, session)
        ms = max(1, int(req.timeout * 1000))
        _checked(_timeouts(session, ms, ms, ms, ms))
        connection = _checked(_connect(session, host, url.port or (443 if secure else 80), 0))
        handles.callback(_close, connection)
        request = _checked(_open_request(connection, req.get_method(), req.selector, None, None, None,
                                         WINHTTP_FLAG_SECURE if secure else 0))
        handles.callback(_close, request)
        # urllib applies the caller's redirect policy and selects a route for the next host.
        disabled = DWORD(WINHTTP_DISABLE_COOKIES | WINHTTP_DISABLE_REDIRECTS)
        _checked(_set_option(request, WINHTTP_OPTION_DISABLE_FEATURE, byref(disabled), ctypes.sizeof(disabled)))
        size = len(req.data or b"")
        _checked(_send(request, "".join(headers), -1, req.data, size, size, 0))
        _checked(_receive(request, None))
        code, reason, fields = _response_headers(request)
        stream = io.BufferedReader(_Body(request, handles.pop_all()))
        response = addinfourl(stream, fields, req.full_url, code)
        response.msg = reason
        return response
