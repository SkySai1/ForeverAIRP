"""Install the multilingual CTranslate2 Whisper small model in the assistant's cache."""

import hashlib
from concurrent.futures import CancelledError
from http.client import HTTPException
from pathlib import Path
from ssl import SSLError
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError

from .i18n import tr
from .network import open_url

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
MODEL_URL = f"https://huggingface.co/Systran/faster-whisper-small/resolve/{REVISION}"
# Exact byte lengths and SHA-256 digests of the files at this revision.
MODEL_FILES = {
    "config.json": (2_370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    "tokenizer.json": (2_203_239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    "vocabulary.txt": (459_861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    "model.bin": (483_546_902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
}
CHUNK_SIZE = 256 * 1024


def _check_cancelled(cancelled):
    if cancelled.is_set():
        raise CancelledError()


def _matches(path, size, checksum):
    try:
        if path.stat().st_size != size:
            return False
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == checksum
    except FileNotFoundError:
        return False


def _fetch_file(path, size, checksum, cancelled, progress):
    _check_cancelled(cancelled)
    temporary = None
    try:
        with open_url(f"{MODEL_URL}/{path.name}", timeout=20) as response:
            with NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as output:
                temporary = Path(output.name)
                digest = hashlib.sha256()
                received = 0
                while True:
                    _check_cancelled(cancelled)
                    chunk = response.read1(CHUNK_SIZE)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > size:
                        raise ValueError(tr("File {0} is larger than expected.", path.name))
                    output.write(chunk)
                    digest.update(chunk)
                    progress(received)
        if received != size or digest.hexdigest() != checksum:
            raise ValueError(tr("File {0} failed verification. Download it again.", path.name))
        _check_cancelled(cancelled)
        temporary.replace(path)
    except HTTPError as exc:
        exc.close()
        raise ValueError(tr("Hugging Face returned HTTP {0} for {1}. Try the download again.", exc.code, path.name)) from exc
    except (URLError, HTTPException, TimeoutError, ConnectionError, SSLError) as exc:
        raise ValueError(tr("Could not download {0} from Hugging Face. Check your connection and proxy settings.", path.name)) from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def download_asr_model(directory, cancelled, progress):
    """Return a verified local model directory. Progress is an integer percentage."""
    destination = Path(directory) / "models" / f"faster-whisper-small-{REVISION[:8]}"
    total = sum(size for size, _ in MODEL_FILES.values())
    completed = 0
    last_percent = -1

    def report(current_bytes):
        nonlocal last_percent
        percent = min(99, (completed + current_bytes) * 100 // total)
        if percent != last_percent:
            last_percent = percent
            progress(percent)

    _check_cancelled(cancelled)
    try:
        destination.mkdir(parents=True, exist_ok=True)
        report(0)
        for name, (size, checksum) in MODEL_FILES.items():
            _check_cancelled(cancelled)
            path = destination / name
            if not _matches(path, size, checksum):
                _fetch_file(path, size, checksum, cancelled, report)
            completed += size
            report(0)
    except OSError as exc:
        raise ValueError(tr("Could not save the model to {0}. Check free space and folder permissions.", destination)) from exc
    _check_cancelled(cancelled)
    progress(100)
    return destination
