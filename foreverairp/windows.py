"""Windows account-bound storage and push-to-talk key notifications."""

import ctypes
import hashlib
from ctypes import wintypes
from pathlib import Path

from .settings import HOTKEYS, write_atomic


def play_cue(name):
    """Play one bundled cue on the notification worker."""
    try:
        import winsound
        path = Path(__file__).with_name("sounds") / (name + ".wav")
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
    except (ImportError, OSError, RuntimeError):
        pass  # The clipboard and the visual status also work without an audio device.


def read_secret(path):
    try:
        encrypted = path.read_bytes()
    except FileNotFoundError:
        return b""
    import pywintypes
    import win32crypt

    try:
        return win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1]
    except pywintypes.error as exc:
        raise ValueError("Windows не удалось расшифровать учётные данные этого пользователя.") from exc


def write_secret(path, data):
    import win32crypt

    encrypted = win32crypt.CryptProtectData(data, "ForeverAIRP", None, None, None, 1)
    write_atomic(path, encrypted)


def server_key_path(directory, url):
    origin = hashlib.sha256(url.rstrip("/").encode("utf-8")).hexdigest()
    return directory / ("server-" + origin + ".bin")


def speak_translation(text, stopped):
    """Run on a worker; SAPI uses the installed Windows voice and literal text."""
    if stopped.is_set():
        return
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        voice = Dispatch("SAPI.SpVoice")
        voice.Speak(text, 17)  # SVSFlagsAsync | SVSFIsNotXML
        while not voice.WaitUntilDone(100):
            if stopped.is_set():
                voice.Speak("", 3)  # SVSFlagsAsync | SVSFPurgeBeforeSpeak
                break
    finally:
        pythoncom.CoUninitialize()


def watch_hotkey(name, stopped, edge, ready, *, user32=None):
    """Own the registration on this thread. Callbacks only enqueue notifications."""
    if name not in HOTKEYS:
        raise ValueError("Выберите горячую клавишу от F1 до F24.")
    if user32 is None:
        user32 = ctypes.windll.user32
    virtual_key = 0x70 + HOTKEYS.index(name)
    if not user32.RegisterHotKey(None, 1, 0x4000, virtual_key):  # MOD_NOREPEAT
        raise ValueError(f"Windows не удалось зарегистрировать {name}. Выберите другую клавишу.")
    held = False
    message = wintypes.MSG()
    try:
        ready()
        while not stopped.is_set():
            while user32.PeekMessageW(ctypes.byref(message), None, 0x0312, 0x0312, 1):  # WM_HOTKEY
                if message.wParam == 1:
                    if held:
                        edge(False)  # Another press implies a release between polls.
                    edge(True)
                    held = True
            if held and not user32.GetAsyncKeyState(virtual_key) & 0x8000:
                edge(False)
                held = False
            stopped.wait(0.01)
    finally:
        user32.UnregisterHotKey(None, 1)
