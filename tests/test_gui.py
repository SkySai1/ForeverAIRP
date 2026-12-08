import json
import threading
from unittest.mock import Mock, patch

from foreverairp.settings import Settings
from foreverairp.wire import pack, unpack
from support import GuiCase, incoming


class GuiTests(GuiCase):
    def test_paste_selects_input_in_order_and_replay_does_not_duplicate(self):
        rows = [incoming(), incoming("two", "2")]
        with patch.object(self.root, "clipboard_get", return_value=pack(rows)):
            self.app.paste()
            self.app.paste()
        self.assertEqual(self.app.incoming.get_children(), ("one", "2"))
        self.assertEqual(self.app.incoming.selection(), ("one", "2"))
        self.assertIn("0", self.app.status.get())

    def test_invalid_clipboard_error_is_visible_and_inbox_is_preserved(self):
        self.app.accept([incoming()])
        with patch.object(self.root, "clipboard_get", return_value="not a packet"):
            self.app._action(self.app.paste)
        self.assertIn("пакет", self.app.status.get())
        self.assertEqual(self.app.incoming.get_children(), ("one",))

    def test_draft_is_available_offline_and_can_be_copied_twice(self):
        self.app.values["base_url"].set("")
        self.app.editor.insert("1.0", "В путь!")
        self.app.draft(original=True)
        self.finish_job()
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.app.copy()
            self.app.copy()
        first, second = [call.args[0] for call in put.call_args_list]
        self.assertEqual(first, second)
        row, = unpack(first, ("D",))
        self.assertEqual((row.text, self.app.editor.get("1.0", "end-1c")), ("В путь!", "В путь!"))

    def test_translation_keeps_partial_success_and_retries_only_missing_row(self):
        self.app.values["server_model"].set("m")
        self.app.accept([incoming("one", "1"), incoming("two", "2")])
        self.app.incoming.selection_set(("1", "2"))
        answer = json.dumps({"language": "en", "text": "готово"})
        provider = Mock()
        provider.complete.side_effect = [answer, ValueError("HTTP 429"), answer]
        with patch.object(self.app, "_provider", return_value=provider):
            self.app.translate()
            self.finish_job()
            self.assertIn("429", self.app.status.get())
            self.assertEqual(self.app.outgoing.get_children(), ("T-1",))
            self.app.translate()
            self.finish_job()
            self.app.translate()
        self.assertEqual([call.args[-1] for call in provider.complete.call_args_list], ["one", "two", "two"])
        self.assertEqual(self.app.outgoing.selection(), ("T-1", "T-2"))

    def test_manual_outgoing_translation_uses_target_even_with_style_disabled(self):
        self.app.values["server_model"].set("local")
        self.app.values["draft_target"].set("fr")
        self.app.editor.insert("1.0", "До завтра.")
        provider = Mock()
        provider.complete.return_value = json.dumps({"language": "ru", "text": "À demain."})
        with patch.object(self.app, "_provider", return_value=provider):
            self.app.draft()
            self.finish_job()
        self.assertIn("into fr", provider.complete.call_args.args[1])
        row, = self.app.outputs.values()
        self.assertEqual((row.text, row.language), ("À demain.", "fr"))

    def test_blocking_model_catalog_runs_off_tk_and_prevents_overlapping_jobs(self):
        release, started = threading.Event(), threading.Event()
        owner_thread = threading.get_ident()
        worker_threads = []

        def models():
            worker_threads.append(threading.get_ident())
            started.set()
            release.wait(2)
            return [("local-1", "local-1")]

        with patch.object(self.app, "_provider", return_value=Mock(models=models)):
            self.app.load_models("server")
            self.assertTrue(started.wait(1))
            self.app.load_models("server")
            self.assertIn("Дождитесь", self.app.status.get())
            self.assertEqual(self.app.server_picker.get(), "")
            release.set()
            self.finish_job()
        self.assertEqual(len(worker_threads), 1)
        self.assertNotEqual(worker_threads[0], owner_thread)
        self.assertEqual(self.app.server_picker.get(), "local-1")

    def test_switch_account_refreshes_catalog_and_preserves_independent_server_model(self):
        self.app.values["server_model"].set("server-model")
        self.app.values["plan_model"].set("old-slug")
        self.app.plan = Mock(active="new-id")
        self.app.plan.accounts.return_value = [("new-id", "new-account")]
        self.app.plan.sign_in.return_value = "new-account"
        provider = Mock()
        provider.models.return_value = [("new-slug", "New Model")]
        with patch.object(self.app, "_provider", return_value=provider):
            self.app.sign_in(new=True)
            self.finish_job()
        self.assertEqual(self.app.settings().plan_model, "new-slug")
        self.assertEqual(self.app.plan_picker.get(), "New Model (new-slug)")
        self.assertEqual(self.app.account.get(), "new-account")
        self.assertEqual(self.app.settings().server_model, "server-model")

    def test_empty_account_catalog_clears_previous_choice(self):
        self.app.values["plan_model"].set("stale")
        self.app.plan = Mock(active="id")
        self.app.plan.accounts.return_value = [("id", "account")]
        with patch.object(self.app, "_provider", return_value=Mock(models=lambda: [])):
            self.app.load_models("chatgpt")
            self.finish_job()
        self.assertEqual((self.app.settings().plan_model, self.app.plan_picker.get()), ("", ""))
        self.assertIn("пустой", self.app.status.get())

    def test_selecting_saved_account_loads_its_models_without_reauthorization(self):
        session = Mock(active="first")
        session.accounts.return_value = [("first", "Account A"), ("second", "Account B")]
        session.select.side_effect = lambda client: setattr(session, "active", client)
        self.app.plan = session
        self.app._show_accounts()
        self.app.account_picker.current(1)
        provider = Mock()
        provider.models.side_effect = lambda: [("m-" + session.active, "My model")]
        with patch.object(self.app, "_provider", return_value=provider):
            self.app.account_picker.event_generate("<<ComboboxSelected>>")
            self.root.update()
            self.finish_job()
        self.assertEqual(self.app.account.get(), "Account B")
        self.assertEqual(self.app.settings().plan_model, "m-second")
        session.sign_in.assert_not_called()

    def test_key_is_scoped_to_url_and_not_written_to_settings(self):
        self.app.key.set("first-only")
        with patch("foreverairp.gui.write_secret") as store:
            self.app.save()
        self.assertEqual(store.call_args.args[1], b"first-only")
        self.app.values["base_url"].set("https://another.example/v1")
        self.assertEqual(self.app.key.get(), "")
        self.assertNotIn("first-only", self.app.settings_path.read_text(encoding="utf-8"))
        self.assertEqual(Settings.load(self.app.settings_path).base_url, Settings().base_url)

    def test_transcription_updates_editable_text_and_stopped_session_discards_late_audio(self):
        received = threading.Event()

        def voice(settings, stopped, notify):
            notify("transcript", ("Привет", "ru"))
            received.set()
            stopped.wait(2)
            notify("transcript", ("поздно", "ru"))

        with patch("foreverairp.gui.run_voice", side_effect=voice):
            self.app.toggle_voice()
            self.assertTrue(received.wait(1))
            self.wait_for(lambda: self.app.editor.get("1.0", "end-1c") == "Привет")
            self.app.toggle_voice()
            self.wait_for(lambda: self.app.voice_stop is None)
        self.assertEqual(self.app.editor.get("1.0", "end-1c"), "Привет")
        self.app.draft(original=True)
        self.finish_job()
        self.assertEqual(next(iter(self.app.outputs.values())).language, "ru")

    def test_save_error_keeps_previously_saved_settings(self):
        self.app.save()
        self.app.values["target"].set("auto")
        self.app._action(self.app.save)
        self.assertIn("язык", self.app.status.get())
        self.assertEqual(Settings.load(self.app.settings_path).target, "ru")

    def test_copy_over_limit_preserves_clipboard_and_selected_results(self):
        from support import draft

        for i in range(9):
            self.app._add_output(draft(str(i), str(i)))
        self.app.outgoing.selection_set(self.app.outgoing.get_children())
        with patch.object(self.root, "clipboard_clear") as clear:
            self.app._action(self.app.copy)
        clear.assert_not_called()
        self.assertIn("8", self.app.status.get())
        self.assertEqual(len(self.app.outputs), 9)
