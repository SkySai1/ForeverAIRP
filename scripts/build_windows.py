"""Freeze the Windows application and verify it before publishing the EXE."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile


def configure_tk_libraries(base, tcl_version, tk_version):
    # Windows venvs can lose the path to the base interpreter's Tcl/Tk scripts.
    for variable, folder, script in (
        ("TCL_LIBRARY", f"tcl{tcl_version}", "init.tcl"),
        ("TK_LIBRARY", f"tk{tk_version}", "tk.tcl"),
    ):
        directory = base / "tcl" / folder
        if (directory / script).is_file():
            os.environ[variable] = str(directory)


def check_build_tk():
    try:
        import _tkinter
        import tkinter as tk
        from tkinter import ttk

        configure_tk_libraries(Path(sys.base_prefix), _tkinter.TCL_VERSION, _tkinter.TK_VERSION)
        root = tk.Tk()
        try:
            root.withdraw()
            ttk.Notebook(root)
        finally:
            root.destroy()
        from PyInstaller.utils.hooks.tcl_tk import tcltk_info
        if not tcltk_info.available:
            raise RuntimeError("PyInstaller could not locate Tcl/Tk in its build subprocess.")
    except Exception as exc:
        raise SystemExit(
            f"Cannot build the ForeverAIRP GUI with {sys.executable}.\n"
            f"Install or repair Tcl/Tk in the base Python installation ({sys.base_prefix}). "
            f"In the Windows Python installer, enable 'tcl/tk and IDLE'.\n{exc}"
        ) from exc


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
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(executable.parent.parent / "pyinstaller-cache")
    from PyInstaller.__main__ import run

    check_build_tk()
    run(sys.argv[2:])
    verify_executable(executable)
