"""Start a copy of the one-file Windows build with only Windows on PATH."""

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import win32api
import win32con
import win32event
import win32gui
import win32job
import win32process


def wait_for_window(process, job, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if win32event.WaitForSingleObject(process, 100) == win32event.WAIT_OBJECT_0:
            raise RuntimeError(f"Exited before opening the window (code {win32process.GetExitCodeProcess(process)}).")
        # A one-file executable opens its window in a child of the bootloader.
        pids = win32job.QueryInformationJobObject(job, win32job.JobObjectBasicProcessIdList)
        windows = []

        def collect(hwnd, _):
            if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
                windows.append(hwnd)

        win32gui.EnumWindows(collect, None)
        for hwnd in windows:
            kind = win32gui.GetClassName(hwnd)
            title = win32gui.GetWindowText(hwnd)
            if kind == "#32770":
                details = []
                win32gui.EnumChildWindows(hwnd, lambda child, _: details.append(win32gui.GetWindowText(child)), None)
                raise RuntimeError(" ".join(filter(None, [title, *details])))
            if kind == "TkTopLevel" and title == "ForeverAIRP":
                return hwnd
    raise TimeoutError("ForeverAIRP did not open its Tk window.")


def check_exe(source):
    with tempfile.TemporaryDirectory(prefix="ForeverAIRP-") as directory:
        exe = shutil.copyfile(source, Path(directory) / "ForeverAIRP.exe")
        windows = Path(os.environ["SystemRoot"])
        env = dict(SystemRoot=str(windows), WINDIR=str(windows), PATH=str(windows / "System32"),
                   TEMP=directory, TMP=directory, LOCALAPPDATA=directory, APPDATA=directory, USERPROFILE=directory)
        startup = win32process.STARTUPINFO()
        startup.dwFlags = win32con.STARTF_USESHOWWINDOW
        startup.wShowWindow = win32con.SW_HIDE
        job = win32job.CreateJobObject(None, "")
        process, thread, _, _ = win32process.CreateProcess(
            str(exe), None, None, None, False, win32con.CREATE_SUSPENDED, env, directory, startup,
        )
        try:
            try:
                win32job.AssignProcessToJobObject(job, process)
            except Exception:
                win32api.TerminateProcess(process, 1)
                raise
            win32process.ResumeThread(thread)
            window = wait_for_window(process, job)
            win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
            if win32event.WaitForSingleObject(process, 15_000) != win32event.WAIT_OBJECT_0:
                raise TimeoutError("ForeverAIRP did not close its Tk window.")
            if code := win32process.GetExitCodeProcess(process):
                raise RuntimeError(f"ForeverAIRP exited with code {code}.")
        finally:
            win32job.TerminateJobObject(job, 1)
            win32event.WaitForSingleObject(process, 5000)
            thread.Close()
            process.Close()
            job.Close()


if __name__ == "__main__":
    check_exe(sys.argv[1])
    print("Standalone ForeverAIRP window opened and closed successfully.")
