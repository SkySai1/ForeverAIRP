import sys
from multiprocessing import freeze_support
from pathlib import Path


def check_startup(report):
    """Exercise the packaged GUI in the build's temporary profile."""
    import traceback

    try:
        from foreverairp.gui import create_app

        app = create_app(report.parent / "profile", visible=False)
        try:
            app.root.update_idletasks()
            bundle = Path(sys._MEIPASS).resolve()
            for variable in ("tcl_library", "tk_library"):
                library = str(app.root.tk.getvar(variable))
                # Tcl/Tk 9 on Windows can read its scripts directly from the DLL.
                if not library.startswith("//zipfs:/") and not Path(library).resolve().is_relative_to(bundle):
                    raise RuntimeError(f"{variable} was loaded from outside the executable: {library}")
        finally:
            app.close()
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        return 1
    report.write_text("ok", encoding="utf-8")
    return 0


if __name__ == "__main__":
    freeze_support()
    if len(sys.argv) == 3 and sys.argv[1] == "--check-startup":
        sys.exit(check_startup(Path(sys.argv[2])))
    from foreverairp.gui import main

    main()
