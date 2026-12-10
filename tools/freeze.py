"""Initialize the build interpreter's Tcl/Tk before PyInstaller runs its hooks."""

import os
import sys
from pathlib import Path


def configure_tk_libraries(base, tcl_version, tk_version):
    # In a Windows venv Tcl 8 can miss the script libraries of the base Python.
    # Tcl/Tk 9 builds with embedded scripts can use their normal discovery.
    for name, version, script in (("tcl", tcl_version, "init.tcl"), ("tk", tk_version, "tk.tcl")):
        directory = base / "tcl" / (name + version)
        if (directory / script).is_file():
            os.environ[name.upper() + "_LIBRARY"] = str(directory)


def configure_tk():
    try:
        import _tkinter
        import tkinter as tk
        from tkinter import ttk

        configure_tk_libraries(Path(sys.base_prefix), _tkinter.TCL_VERSION, _tkinter.TK_VERSION)
        root = tk.Tk()
        try:
            root.withdraw()
            ttk.Notebook(root)
            os.environ["TK_LIBRARY"] = str(root.tk.getvar("tk_library"))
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


if __name__ == "__main__":
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(Path(__file__).resolve().parents[1] / "build" / "pyinstaller-cache")
    configure_tk()
    from PyInstaller.__main__ import run

    run(sys.argv[1:])
