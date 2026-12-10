import io
import struct
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build-exe.ps1"
EXE = ROOT / "dist" / "ForeverAIRP.exe"


@unittest.skipUnless(sys.platform == "win32", "Windows build script")
class BuildScriptTests(unittest.TestCase):
    def run_with_icon(self, directory, icon):
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-IconPath", icon],
            cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30,
        )

    def test_missing_icon_stops_before_build(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_with_icon(directory, "missing.png")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Icon file not found", result.stdout)

    def test_relative_icon_is_checked_in_callers_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "my icon.jpg").touch()
            result = self.run_with_icon(directory, "my icon.jpg")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"PNG or ICO", result.stdout)


@unittest.skipUnless(sys.platform == "win32" and EXE.is_file(), "Build the Windows EXE first")
class StandaloneStartupTests(unittest.TestCase):
    def test_copied_exe_opens_and_closes_without_python_or_tcl_on_path(self):
        from tools.check_exe import check_exe

        check_exe(EXE)


@unittest.skipUnless(sys.platform == "win32" and EXE.is_file() and find_spec("PyInstaller"),
                     "Run with build/venv after building the EXE")
class ExecutableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyInstaller.archive.readers import CArchiveReader

        cls.archive = CArchiveReader(str(EXE))

    def test_exe_starts_as_a_windows_gui_application(self):
        import pefile

        with pefile.PE(str(EXE), fast_load=True) as pe:
            self.assertEqual(pe.OPTIONAL_HEADER.Subsystem, pefile.SUBSYSTEM_TYPE["IMAGE_SUBSYSTEM_WINDOWS_GUI"])

    def test_windows_can_load_the_embedded_icon_images(self):
        import win32api
        import win32con

        module = win32api.LoadLibraryEx(str(EXE), 0, win32con.LOAD_LIBRARY_AS_DATAFILE)
        self.addCleanup(win32api.FreeLibrary, module)
        group_id, = win32api.EnumResourceNames(module, win32con.RT_GROUP_ICON)
        group = win32api.LoadResource(module, win32con.RT_GROUP_ICON, group_id)
        reserved, kind, count = struct.unpack_from("<HHH", group)
        self.assertEqual((reserved, kind), (0, 1))
        self.assertGreater(count, 0)
        entries = list(struct.iter_unpack("<BBBBHHIH", group[6:]))
        self.assertEqual(len(entries), count)
        for *_, size, icon_id in entries:
            data = win32api.LoadResource(module, win32con.RT_ICON, icon_id)
            self.assertEqual(len(data), size)
            self.assertGreater(size, 0)

    def test_notification_sounds_are_the_project_recordings(self):
        for name in ("received.wav", "ready.wav"):
            path = Path("foreverairp", "sounds", name)
            with self.subTest(name=name):
                self.assertEqual(self.archive.extract(str(path)), (ROOT / path).read_bytes())

    def test_all_interface_languages_are_bundled(self):
        for lang in ("ru", "de", "fr", "es"):
            path = Path("foreverairp", "locales", lang + ".json")
            with self.subTest(language=lang):
                self.assertEqual(self.archive.extract(str(path)), (ROOT / path).read_bytes())

    def test_chatgpt_sign_in_includes_jwt_and_the_windows_rsa_backend(self):
        modules = self.archive.open_embedded_archive("PYZ.pyz").toc
        for module in ("foreverairp.plan", "jwt.api_jwt", "jwt.api_jwk",
                       "cryptography.hazmat.primitives.asymmetric.rsa"):
            self.assertIn(module, modules)
        bindings = Path("cryptography", "hazmat", "bindings")
        self.assertTrue(any(path.parent == bindings and path.match("_rust*.pyd")
                            for path in map(Path, self.archive.toc)))

    def test_window_icon_is_available_as_a_transparent_image(self):
        from PIL import Image

        path = Path("foreverairp", "assets", "ForeverAIRP.png")
        with Image.open(io.BytesIO(self.archive.extract(str(path)))) as icon:
            self.assertEqual(icon.size, (256, 256))
            self.assertEqual(icon.mode, "RGBA")
            self.assertEqual(icon.getchannel("A").getextrema()[0], 0)

    def test_voice_input_includes_the_native_engine_and_speech_detector(self):
        modules = self.archive.open_embedded_archive("PYZ.pyz").toc
        for module in ("sounddevice", "faster_whisper.transcribe", "onnxruntime", "ctranslate2.models"):
            self.assertIn(module, modules)
        paths = [Path(name) for name in self.archive.toc]
        self.assertIn(Path("ctranslate2", "ctranslate2.dll"), paths)
        self.assertTrue(any(path.match("*portaudio*.dll") for path in paths))
        self.assertTrue(any(path.match("faster_whisper/assets/*.onnx") for path in paths))
