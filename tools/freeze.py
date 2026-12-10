"""Initialize the build interpreter's Tcl/Tk before PyInstaller runs its hooks."""

import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import _tkinter
from PyInstaller.__main__ import run


def configure_tk():
    # In a Windows venv Tcl 8 can miss the script libraries of the base Python.
    # Tcl/Tk 9 builds with embedded scripts can use their normal discovery.
    library = Path(sys.base_prefix) / "tcl"
    for name, version, script in (("tcl", _tkinter.TCL_VERSION, "init.tcl"),
                                  ("tk", _tkinter.TK_VERSION, "tk.tcl")):
        directory = library / (name + version)
        if (directory / script).is_file():
            os.environ[name.upper() + "_LIBRARY"] = str(directory)
    try:
        root = tk.Tk()
        root.withdraw()
        ttk.Notebook(root)
        os.environ["TK_LIBRARY"] = str(root.tk.getvar("tk_library"))
        root.destroy()
    except tk.TclError as exc:
        raise SystemExit(f"Could not initialize Tcl/Tk in {sys.base_prefix}. "
                         f"Install or repair Tcl/Tk for this Python.\n{exc}") from exc


if __name__ == "__main__":
    configure_tk()
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(Path(__file__).resolve().parents[1] / "build" / "pyinstaller-cache")
    run(sys.argv[1:])
