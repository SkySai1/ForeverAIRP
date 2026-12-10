import re
import tempfile
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from string import Formatter
from tkinter import ttk
from unittest.mock import patch

from foreverairp.gui import App
from foreverairp.i18n import LANGUAGES, catalog, set_language, tr
from foreverairp.intake import parse_chat
from foreverairp.settings import Settings
from foreverairp.wire import Request
from support import ADDON, ROOT, Game, MemoryClipboard


MANUALS = {lang: ROOT / ("README.md" if lang == "en" else f"docs/README.{lang}.md") for lang in LANGUAGES}


class ManualTests(unittest.TestCase):
    def test_every_header_links_to_the_other_four_manuals_and_itself(self):
        for path in MANUALS.values():
            header = path.read_text(encoding="utf-8").splitlines()[2]
            targets = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", header)
            self.assertEqual({name: (path.parent / destination).resolve() for name, destination in targets},
                             {LANGUAGES[lang]: file for lang, file in MANUALS.items()})

    def test_root_manual_and_contributor_guide_are_in_english(self):
        self.assertIn("## Installation", MANUALS["en"].read_text(encoding="utf-8"))
        guide = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("## Component boundaries", guide)
        self.assertIn("at least five independent behavioural tests", guide)

    def test_each_manual_contains_working_windows_entry_points(self):
        for path in MANUALS.values():
            manual = path.read_text(encoding="utf-8")
            for entry in ("ForeverAIRP.toc", "dist\\ForeverAIRP.exe", ".\\build-exe.ps1", "-m foreverairp"):
                self.assertIn(entry, manual, path)

    def test_readers_can_find_the_named_delivery_states_in_their_interface(self):
        self.addCleanup(set_language, "en")
        for language, path in MANUALS.items():
            set_language(language)
            content = path.read_text(encoding="utf-8")
            for label in ("Ready for game", "Loading", "Translating", "Delivered"):
                self.assertIn(tr(label), content, path)

    def test_every_manual_covers_manual_recovery_and_both_exchange_versions(self):
        for path in MANUALS.values():
            manual = path.read_text(encoding="utf-8")
            for token in ("FARP2;Q,", "FARP2;R,", "/fairp legacyimport", "/fairp journal", "/chatlog"):
                self.assertIn(token, manual, path)


class AddonLocaleTests(unittest.TestCase):
    def game(self, locale):
        return Game(before_load=f'function GetLocale() return "{locale}" end')

    def test_text_locale_selects_real_panel_labels_and_region_variants(self):
        for locale, language, title in (("enGB", "en", "Chat translation"), ("ruRU", "ru", "Перевод чата"),
                                        ("deDE", "de", "Chatübersetzung"), ("frFR", "fr", "Traduction du chat"),
                                        ("esMX", "es", "Traducción del chat"), ("esES", "es", "Traducción del chat")):
            with self.subTest(locale=locale):
                game = self.game(locale)
                self.assertEqual((game.addon.locale, game.panel.titleLabel.text), (language, title))

    def test_unknown_locale_and_clients_without_GetLocale_fall_back_to_english(self):
        for game in (self.game("koKR"), Game(before_load="GetLocale = nil")):
            self.assertEqual(game.panel.titleLabel.text, "Chat translation")
            self.assertEqual(game.addon.L("Future label"), "Future label")

    def test_translated_buttons_keep_operation_ids_and_player_text(self):
        for locale, action in (("deDE", "RP-Antwort"), ("frFR", "Répondre RP"), ("esMX", "Responder rol")):
            game = self.game(locale)
            game.capture("Sprechen? Привет! 100%", "Élan")
            game.pen()
            game.click(game.panel, action)
            query = Request.parse(game.technical.text)
            self.assertEqual((query.operation, query.original, query.author), ("reply_rp", "Sprechen? Привет! 100%", "Élan"))

    def test_translated_compose_mode_emits_a_standalone_draft(self):
        game = self.game("frFR")
        game.command("")
        game.click(game.panel, "Mon message")
        game.source.edit(game.source, "Salut, Éloïse !")
        game.click(game.panel, "Traduire RP")
        query = Request.parse(game.technical.text)
        self.assertEqual((query.operation, query.body), ("draft_rp", "Salut, Éloïse !"))

    def test_minimap_tooltip_and_settings_follow_game_language(self):
        game = self.game("deDE")
        game.g.dispatch("PLAYER_LOGIN")
        game.g.ForeverAIRPMinimapButton.fire(game.g.ForeverAIRPMinimapButton, "OnEnter")
        self.assertIn("Rechtsklick", game.g.GameTooltip.text.splitlines()[2])
        game.command("settings")
        self.assertIn("Einstellungen", game.g.ForeverAIRPSettings.titleLabel.text)

    def test_addon_catalogues_cover_literal_messages_and_preserve_format_fields(self):
        keys = set()
        for lua in ADDON.glob("*.lua"):
            keys.update(re.findall(r'\bL\("((?:\\.|[^"\\])*)"\)', lua.read_text(encoding="utf-8")))
        for language in ("ru", "de", "fr", "es"):
            messages = dict(self.game(language).addon.messages.items())
            expected = {key.replace("\\n", "\n") for key in keys}
            self.assertEqual(messages.keys(), expected)
            for key, value in messages.items():
                self.assertEqual(re.findall(r"%[sd]", key), re.findall(r"%[sd]", value), (language, key))


class DesktopLocaleTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, "en")

    def launch(self, directory):
        root = tk.Tk()
        root.withdraw()
        app = App(root, directory, clipboard=MemoryClipboard())
        root.update_idletasks()
        self.addCleanup(app.close)
        return app

    def test_windows_language_or_english_fallback(self):
        for system, expected in (("fr", "En attente"), ("uk", "Waiting")):
            with patch("foreverairp.i18n.system_language", return_value=system):
                set_language("auto")
                self.assertEqual(tr("Waiting"), expected)

    def test_preferences_survive_restart_and_translation_languages_are_independent(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            with patch("foreverairp.i18n.system_language", return_value="ru"):
                first = self.launch(directory)
                tabs = next(w for w in first.root.winfo_children() if isinstance(w, ttk.Notebook))
                options = first.root.nametowidget(tabs.tabs()[2])
                picker = next(w for w in options.winfo_children()
                              if isinstance(w, ttk.Combobox) and "Español" in w.cget("values"))
                picker.set("Español")
                picker.event_generate("<<ComboboxSelected>>")
                first.values["target"].set("ja")
                first.values["draft_target"].set("fr")
                first.save()
                self.assertIn("Перезапустите", first.status.get())
                first.close()
                again = self.launch(directory)
                tabs = next(w for w in again.root.winfo_children() if isinstance(w, ttk.Notebook))
                self.assertEqual(tabs.tab(0, "text"), "Chat y mensajes")
                self.assertEqual((again.settings().target, again.settings().draft_target), ("ja", "fr"))

    def test_older_settings_without_ui_preference_follow_windows(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "settings.json")
            path.write_text('{"target":"it","rp_prompt":"Exact words"}')
            settings = Settings.load(path)
            self.assertEqual((settings.ui_language, settings.target, settings.rp_prompt), ("auto", "it", "Exact words"))

    def test_initial_rp_instruction_matches_the_interface_and_saved_user_text_survives(self):
        set_language("fr")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "settings.json")
            initial = Settings.load(path)
            self.assertIn("Azeroth", initial.rp_prompt)
            self.assertIn("voyageur", initial.rp_prompt)
            replace(initial, rp_prompt="100% à ma façon").save(path)
            set_language("de")
            self.assertEqual(Settings.load(path).rp_prompt, "100% à ma façon")

    def test_settings_validation_reports_errors_in_the_selected_language(self):
        set_language("de")
        with self.assertRaisesRegex(ValueError, "Oberflächensprache"):
            replace(Settings(), ui_language="xx").validate()
        self.assertEqual(tr("Saved profile {0}.", "Русский"), "Profil Русский gespeichert.")

    def test_all_desktop_catalogues_contain_the_same_keys_and_format_fields(self):
        base = catalog("ru")
        for language in ("ru", "fr", "de", "es"):
            messages = catalog(language)
            self.assertEqual(base.keys(), messages.keys())
            for key, value in messages.items():
                fields = lambda message: sorted(f for _, f, _, _ in Formatter().parse(message) if f is not None)
                self.assertTrue(value.strip(), (language, key))
                self.assertEqual(fields(key), fields(value), (language, key))

    def test_localized_game_log_preserves_names_text_and_channel_ids(self):
        for entry, channel in (("Véra dit : Привет", "SAY"), ("Véra flüstert Euch: Привет", "WHISPER"),
                               ("Véra te susurra: Привет", "WHISPER"), ("[Gilde] Véra: Привет", "GUILD"),
                               ("[Hermandad] Véra: Привет", "GUILD")):
            row = parse_chat(entry, "one")
            self.assertEqual((row.author, row.text, row.channel), ("Véra", "Привет", channel))
