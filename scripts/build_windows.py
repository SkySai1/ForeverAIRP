"""Freeze the Windows application and verify it before publishing the EXE."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile


def verify_executable(executable):
    executable = executable.resolve()
    with tempfile.TemporaryDirectory(prefix="ForeverAIRP-startup-") as directory:
        report = Path(directory, "startup.txt")
        env = os.environ.copy()
        for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH"):
            env.pop(key, None)
        system = Path(os.environ["SystemRoot"], "System32")
        env.update(PATH=str(system), TEMP=directory, TMP=directory, LOCALAPPDATA=directory,
                   PYINSTALLER_RESET_ENVIRONMENT="1")
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        with subprocess.Popen([str(executable), "--check-startup", str(report)], cwd=directory,
                              env=env, startupinfo=startup) as process:
            try:
                status = process.wait(timeout=90)
            except subprocess.TimeoutExpired as exc:
                # A windowed bootloader error dialog can block both onefile processes.
                subprocess.run([str(system / "taskkill.exe"), "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, check=True)
                raise RuntimeError("The packaged GUI did not finish its startup check within 90 seconds.") from exc
        message = report.read_text(encoding="utf-8") if report.exists() else "No startup report was produced."
        if status != 0 or message != "ok":
            raise RuntimeError(f"Packaged GUI startup failed (exit {status}).\n{message}")


if __name__ == "__main__":
    executable = Path(sys.argv[1])
    freezer = Path(__file__).resolve().parents[1] / "tools" / "freeze.py"
    subprocess.run([sys.executable, "-I", str(freezer), *sys.argv[2:]], check=True)
    verify_executable(executable)
