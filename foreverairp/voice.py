"""Local speech recognition. Optional voice packages are imported on activation."""

import io
import queue
import threading
import wave
from pathlib import Path

from .settings import language_tag
from .windows import watch_hotkey

RATE = 16000
MAX_SECONDS = 60
MAX_PCM = RATE * 2 * MAX_SECONDS


class LocalRecognizer:
    def __init__(self, model):
        self.model = model

    @classmethod
    def load(cls, directory):
        path = Path(directory)
        if not directory or not all((path / name).is_file() for name in ("model.bin", "tokenizer.json")):
            raise ValueError("Выберите локальную папку с model.bin и tokenizer.json или скачайте Whisper small во вкладке «Языки и ввод».")
        from faster_whisper import WhisperModel

        return cls(WhisperModel(str(path), device="cpu", compute_type="int8", local_files_only=True))

    def recognize(self, pcm, source):
        language_tag(source, auto=True)
        if len(pcm) % 2 or len(pcm) > MAX_PCM:
            raise ValueError("Некорректная длина записи микрофона.")
        if not any(pcm):
            raise ValueError("Микрофон не записал звук.")
        with io.BytesIO() as audio:
            with wave.open(audio, "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                wav.writeframes(pcm)
            audio.seek(0)
            hint = None if source == "auto" else source.split("-")[0].lower()
            segments, info = self.model.transcribe(audio, language=hint, vad_filter=True)
            text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        if not text:
            raise ValueError("В записи не распознана речь.")
        return text, language_tag(info.language) if source == "auto" else source


class PushToTalk:
    """Press/release is serialized by the capture worker; PortAudio supplies the PCM."""

    def __init__(self, stream_factory):
        self.stream_factory = stream_factory
        self.stream = None
        self.pcm = bytearray()
        self.error = ""

    def _capture(self, data, frames, timing, status):
        if status:
            self.error = "Микрофон пропустил часть записи. Повторите реплику."
        elif len(self.pcm) + len(data) > MAX_PCM:
            self.error = f"Реплика длиннее {MAX_SECONDS} секунд. Запишите её по частям."
        elif not self.error:
            self.pcm.extend(data)

    def press(self):
        if self.stream is not None:
            return
        self.pcm.clear()
        self.error = ""
        self.stream = self.stream_factory(samplerate=RATE, channels=1, dtype="int16", callback=self._capture)
        try:
            self.stream.start()
        except Exception:
            self.cancel()
            raise

    def cancel(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()
        self.pcm.clear()

    def release(self):
        if self.stream is None:
            return None
        try:
            self.stream.stop()
            if self.error:
                raise ValueError(self.error)
            if not self.pcm:
                raise ValueError("Запись пуста. Удерживайте клавишу во время речи.")
            return bytes(self.pcm)
        finally:
            self.cancel()


def run_voice(settings, stopped, notify):
    """Forward key edges to capture immediately, even while the model is transcribing."""
    language_tag(settings.source, auto=True)
    try:
        import sounddevice

        recognizer = LocalRecognizer.load(settings.model_dir)
    except ImportError as exc:
        raise ValueError('Установите голосовые зависимости командой python -m pip install -e ".[voice]".') from exc
    if stopped.is_set():
        return
    keys = queue.SimpleQueue()
    recordings = queue.Queue(maxsize=3)
    capture = PushToTalk(sounddevice.RawInputStream)

    def listen():
        try:
            watch_hotkey(settings.hotkey, stopped, keys.put, lambda: notify("ready", settings.hotkey))
        except Exception as exc:
            notify("error", str(exc))
        finally:
            keys.put(None)

    def recognize():
        while not stopped.is_set():
            try:
                pcm = recordings.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                notify("transcript", recognizer.recognize(pcm, settings.source))
            except Exception as exc:
                notify("error", f"Ошибка распознавания. {exc}")

    listener = threading.Thread(target=listen, daemon=True)
    asr = threading.Thread(target=recognize, daemon=True)
    listener.start()
    asr.start()
    try:
        while not stopped.is_set():
            edge = keys.get()
            if edge is None or stopped.is_set():
                break
            try:
                if edge:
                    capture.press()
                else:
                    pcm = capture.release()
                    if pcm is not None:
                        recordings.put_nowait(pcm)
            except queue.Full:
                notify("error", "Распознавание ещё занято. Повторите последнюю запись.")
            except Exception as exc:
                notify("error", f"Ошибка записи. {exc}")
    finally:
        stopped.set()
        capture.cancel()
        listener.join()
        asr.join()
