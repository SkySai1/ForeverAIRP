"""Tk desktop companion. Workers post results into a queue owned by the Tk thread."""

import queue
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields, replace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from .asr_model import download_asr_model
from .clipboard import ClipboardBusy, ClipboardRequests, WindowsClipboard
from .context import ContextStore, Profile
from .intake import ChatLog, Inbox
from .i18n import LANGUAGES, set_language, tr
from .plan import PlanSession
from .providers import ChatGPTPlan, CompatibleServer
from .service import Translator
from .settings import HOTKEYS, Settings, data_dir
from .voice import run_voice
from .transactions import Transaction, Transactions
from .windows import play_cue, read_secret, server_key_path, speak_translation, write_secret
from .wire import MAX_ROWS, REPLY_OPERATIONS, Request, Result, pack, unpack


OPERATION_LABELS = {"translate": "Translation", "translate_reply": "Reply translation",
                    "explain": "Explanation", "suggest": "Reply options",
                    "reply": "Translation and reply", "reply_rp": "Translation and RP reply",
                    "draft": "My message", "draft_rp": "My RP message", "voice": "Voice message"}


class App:
    def __init__(self, root, directory, *, clipboard=None):
        self.root = root
        self.directory = Path(directory)
        self.settings_path = self.directory / "settings.json"
        self.status = tk.StringVar(root)
        set_language("auto")
        try:
            settings = Settings.load(self.settings_path)
        except (ValueError, OSError) as exc:
            settings = Settings()
            self.status.set(tr("Could not load settings. {0}", exc))
        self.startup_language = settings.ui_language
        set_language(settings.ui_language)
        self.values = {}
        for field in fields(settings):
            var = tk.BooleanVar if isinstance(field.default, bool) else tk.StringVar
            self.values[field.name] = var(root, value=getattr(settings, field.name))
        self.key = tk.StringVar(root)
        self.key_url = None
        self.saved_key = ""
        self.account = tk.StringVar(root)
        self.account_ids = []
        self.plan = None
        self.plan_models = []
        self.inbox = Inbox()
        self.outputs = {}
        self.messages = queue.SimpleQueue()
        self.busy = False
        self.closing = threading.Event()
        self.download_stop = None
        self.voice_stop = None
        self.log_stop = None
        self.transcript = None
        self.memory = ContextStore(self.directory)
        self.exchange = ClipboardRequests(clipboard if clipboard is not None else WindowsClipboard(root.winfo_id()))
        self.delivery = None
        self.voice_binding = queue.SimpleQueue()
        self.awaiting_voice = False
        self.recorded = None
        self.speaker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ForeverAIRP-SAPI")
        self.sounds = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ForeverAIRP-sounds")
        self.speech_stop = threading.Event()
        self.values["speak_translations"].trace_add("write", self._speech_changed)

        root.title("ForeverAIRP")
        root.minsize(720, 550)
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=8, pady=8)
        work, connection, options, profile = [ttk.Frame(tabs, padding=10) for _ in range(4)]
        for tab, name in ((work, tr("Chat and messages")), (connection, tr("Connection")), (options, tr("Languages and input")),
                          (profile, tr("Character memory"))):
            tabs.add(tab, text=name)
        self._work_tab(work)
        self._connection_tab(connection)
        self._options_tab(options)
        self._profile_tab(profile)
        footer = ttk.Frame(root, padding=(12, 0, 12, 8))
        footer.pack(fill="x")
        self._button(footer, tr("Save settings"), self.save).pack(side="right")
        ttk.Label(footer, textvariable=self.status, wraplength=530).pack(side="left", fill="x", expand=True)
        self.values["base_url"].trace_add("write", lambda *_: self._action(self._load_key))
        self._action(self._load_key)
        if not self.status.get():
            self.status.set(tr("In game, click the pencil beside a message, choose an action and press Ctrl+C."))
        self.poll_id = root.after(40, self._drain)
        self.clipboard_id = root.after(200, self._poll_clipboard)
        root.protocol("WM_DELETE_WINDOW", self.close)
        if settings.provider == "chatgpt" and (self.directory / "chatgpt.bin").exists():
            self._action(self._open_plan)

    def _action(self, callback):
        try:
            callback()
        except Exception as exc:
            self.status.set(str(exc) or tr("Could not complete the action."))

    def _button(self, parent, label, action):
        return ttk.Button(parent, text=label, command=lambda: self._action(action))

    def _entry(self, parent, row, label, name, **options):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=4)
        entry = ttk.Entry(parent, textvariable=self.values[name], **options)
        entry.grid(row=row, column=1, sticky="ew", pady=4)
        return entry

    def _table(self, parent, row, columns):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        parent.rowconfigure(row, weight=1)
        tree = ttk.Treeview(frame, columns=[name for name, _ in columns], show="headings", height=5)
        for i, (name, width) in enumerate(columns):
            tree.heading(name, text=name)
            tree.column(name, width=width, stretch=i == len(columns) - 1)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        return tree

    def _work_tab(self, tab):
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, text=tr("Incoming chat")).grid(row=0, sticky="w")
        self.incoming = self._table(tab, 1, [(tr("Channel"), 110), (tr("Author"), 130), (tr("Message"), 430)])
        bar = ttk.Frame(tab)
        bar.grid(row=2, sticky="w", pady=5)
        self._button(bar, tr("Import FARP1 packet"), self.paste).pack(side="left")
        self._button(bar, tr("Translate"), self.translate).pack(side="left", padx=5)
        ttk.Label(tab, text=tr("My message")).grid(row=3, sticky="w", pady=(8, 0))
        self.editor = tk.Text(tab, height=3, width=60, wrap="word", undo=True)
        self.editor.grid(row=4, sticky="ew")
        bar = ttk.Frame(tab)
        bar.grid(row=5, sticky="w", pady=5)
        self._button(bar, tr("Translate for the game"), self.draft).pack(side="left")
        self._button(bar, tr("Keep original"), lambda: self.draft(original=True)).pack(side="left", padx=5)
        self.voice_button = self._button(bar, tr("Enable microphone"), self.toggle_voice)
        self.voice_button.pack(side="left", padx=5)
        ttk.Label(tab, text=tr("Ready for game")).grid(row=6, sticky="w", pady=(8, 0))
        progress = ttk.Frame(tab)
        progress.grid(row=7, sticky="w", pady=(2, 4))
        self.outgoing = self._table(tab, 8, [(tr("Time"), 70), (tr("Status"), 157), (tr("Type"), 114),
                                             (tr("Author"), 100), (tr("Text"), 240)])
        self.transactions = Transactions(self.outgoing, progress, lambda k, n: self._action(lambda: self._copy_packet(k, n)))
        controls = ttk.Frame(tab)
        controls.grid(row=9, sticky="w", pady=5)
        self._button(controls, tr("Copy selection for the game"), self.copy).pack(side="left")
        self._button(controls, tr("Transaction details"), self.transactions.open_selected).pack(side="left", padx=6)

    def _connection_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Radiobutton(tab, text=tr("Compatible HTTP server"), variable=self.values["provider"],
                        value="server").grid(row=0, columnspan=2, sticky="w")
        self._entry(tab, 1, tr("Base URL"), "base_url")
        ttk.Label(tab, text=tr("Server key")).grid(row=2, column=0, sticky="w")
        ttk.Entry(tab, textvariable=self.key, show="*").grid(row=2, column=1, sticky="ew")
        ttk.Label(tab, text=tr("Server model")).grid(row=3, column=0, sticky="w")
        self.server_picker = ttk.Combobox(tab, textvariable=self.values["server_model"])
        self.server_picker.grid(row=3, column=1, sticky="ew", pady=4)
        self._button(tab, tr("List server models"), lambda: self.load_models("server")).grid(row=4, column=1, sticky="w")
        ttk.Separator(tab).grid(row=5, columnspan=2, sticky="ew", pady=16)
        ttk.Radiobutton(tab, text=tr("Use ChatGPT plan"), variable=self.values["provider"],
                        value="chatgpt", command=lambda: self._action(self._open_plan)).grid(row=6, columnspan=2, sticky="w")
        ttk.Label(tab, text=tr("ChatGPT account")).grid(row=7, column=0, sticky="w")
        self.account_picker = ttk.Combobox(tab, state="readonly", textvariable=self.account)
        self.account_picker.grid(row=7, column=1, sticky="ew", pady=4)
        self.account_picker.bind("<<ComboboxSelected>>", lambda _: self._action(self._select_account))
        bar = ttk.Frame(tab)
        bar.grid(row=8, column=1, sticky="w", pady=6)
        self._button(bar, tr("Sign in with ChatGPT"), self.sign_in).pack(side="left")
        self._button(bar, tr("Add account"), lambda: self.sign_in(new=True)).pack(side="left", padx=5)
        ttk.Label(tab, text=tr("Account model")).grid(row=9, column=0, sticky="w")
        self.plan_picker = ttk.Combobox(tab, state="readonly")
        self.plan_picker.grid(row=9, column=1, sticky="ew", pady=4)
        self.plan_picker.bind("<<ComboboxSelected>>", lambda _: self._choose_plan_model())
        self._button(tab, tr("List account models"), lambda: self.load_models("chatgpt")).grid(row=10, column=1, sticky="w")

    def _options_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Label(tab, text=tr("Interface language (after restart)")).grid(row=13, column=0, sticky="w", pady=4)
        choices = ["auto", *LANGUAGES]
        picker = ttk.Combobox(tab, state="readonly", values=[tr("Automatic (Windows)"), *LANGUAGES.values()])
        picker.current(choices.index(self.values["ui_language"].get()))
        picker.grid(row=13, column=1, sticky="ew")
        picker.bind("<<ComboboxSelected>>", lambda _: self.values["ui_language"].set(choices[picker.current()]))
        self._entry(tab, 0, tr("Source language (auto, ru, en…)"), "source")
        self._entry(tab, 1, tr("Chat translation language"), "target")
        self._entry(tab, 2, tr("RP message language"), "draft_target")
        ttk.Checkbutton(tab, text=tr("Use the model to style my message"),
                        variable=self.values["rp"]).grid(row=3, columnspan=2, sticky="w")
        self._entry(tab, 4, tr("RP instruction"), "rp_prompt")
        ttk.Separator(tab).grid(row=5, columnspan=3, sticky="ew", pady=12)
        self._entry(tab, 6, tr("faster-whisper model folder"), "model_dir")
        self._button(tab, tr("Browse…"), lambda: self._browse("model_dir")).grid(row=6, column=2, padx=4)
        downloads = ttk.Frame(tab)
        downloads.grid(row=7, column=1, columnspan=2, sticky="w", pady=(0, 6))
        self.download_button = self._button(downloads, tr("Download Whisper small (486 MB)"), self.download_model)
        self.download_button.grid(row=0, column=0)
        self.download_progress = tk.StringVar(self.root)
        ttk.Label(downloads, textvariable=self.download_progress).grid(row=0, column=1, padx=6)
        self.cancel_download_button = self._button(downloads, tr("Cancel"), self.cancel_download)
        self.cancel_download_button.grid(row=0, column=2)
        self.cancel_download_button.grid_remove()
        ttk.Label(tab, text=tr("Recording hotkey")).grid(row=8, column=0, sticky="w")
        ttk.Combobox(tab, values=HOTKEYS, state="readonly", textvariable=self.values["hotkey"],
                     width=7).grid(row=8, column=1, sticky="w")
        ttk.Separator(tab).grid(row=9, columnspan=3, sticky="ew", pady=12)
        self._entry(tab, 10, tr("WoWChatLog.txt chat log"), "log_path")
        self._button(tab, tr("Browse…"), lambda: self._browse("log_path")).grid(row=10, column=2, padx=4)
        self.log_button = self._button(tab, tr("Read new lines"), self.toggle_log)
        self.log_button.grid(row=11, column=1, sticky="w")
        ttk.Checkbutton(tab, text=tr("Read incoming translations aloud with Windows"),
                        variable=self.values["speak_translations"]).grid(row=12, columnspan=3, sticky="w", pady=6)

    def _profile_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Label(tab, text=tr("Character")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.profile_name = ttk.Combobox(tab, postcommand=lambda: self._action(self._list_profiles))
        self.profile_name.grid(row=0, column=1, sticky="ew")
        self.profile_name.bind("<<ComboboxSelected>>", lambda _: self._action(self._load_profile))
        self._button(tab, tr("Open"), self._load_profile).grid(row=0, column=2, padx=4)
        self.profile_fields = {}
        labels = (("biography", tr("Character background")), ("style", tr("Speaking style")),
                  ("lore", tr("World lore")), ("glossary", tr("Glossary")))
        for i, (key, label) in enumerate(labels, 1):
            ttk.Label(tab, text=label).grid(row=i, column=0, sticky="nw", pady=5)
            editor = tk.Text(tab, width=46, height=3, wrap="word", undo=True)
            editor.grid(row=i, column=1, columnspan=2, sticky="nsew", pady=4)
            tab.rowconfigure(i, weight=1)
            self.profile_fields[key] = editor
        self._button(tab, tr("Save profile"), self._save_profile).grid(row=5, column=1, sticky="w", pady=4)

    def _list_profiles(self):
        self.profile_name.configure(values=self.memory.characters())

    def _load_profile(self):
        profile = self.memory.profile(self.profile_name.get().strip())
        for key, editor in self.profile_fields.items():
            editor.delete("1.0", "end")
            editor.insert("1.0", getattr(profile, key))

    def _save_profile(self):
        profile = Profile(self.profile_name.get().strip(),
                          **{k: e.get("1.0", "end-1c") for k, e in self.profile_fields.items()})

        def saved(_):
            self._list_profiles()
            self.status.set(tr("Saved profile {0}.", profile.character))

        self._run(tr("Saving profile…"), lambda: self.memory.save_profile(profile), saved)

    def _browse(self, name):
        path = (filedialog.askdirectory(parent=self.root) if name == "model_dir"
                else filedialog.askopenfilename(parent=self.root, filetypes=[(tr("Chat log"), "*.txt"), (tr("All files"), "*")]))
        if path:
            self.values[name].set(path)

    def cancel_download(self):
        if self.download_stop is not None:
            self.download_stop.set()
            self.cancel_download_button.state(["disabled"])
            self.download_progress.set(tr("Cancelling…"))

    def download_model(self):
        if self.download_stop is not None:
            return
        previous = self.values["model_dir"].get()
        stopped = self.download_stop = threading.Event()
        self.download_button.state(["disabled"])
        self.cancel_download_button.state(["!disabled"])
        self.cancel_download_button.grid()
        self.download_progress.set(tr("Preparing…"))

        def show_progress(percent):
            if not stopped.is_set():
                self.download_progress.set(f"{percent} %")

        def finished(path, error):
            self.download_stop = None
            self.download_button.state(["!disabled"])
            self.cancel_download_button.grid_remove()
            self.download_progress.set("")
            if stopped.is_set():
                self.status.set(tr("Model download cancelled."))
            elif error:
                self.status.set(tr("Could not download the model. {0}", error))
            elif self.values["model_dir"].get() != previous:
                self.status.set(tr("Whisper small is ready in {0}. A different folder is selected in settings.", path))
            else:
                self.values["model_dir"].set(str(path))
                try:
                    saved = Settings.load(self.settings_path)
                    replace(saved, model_dir=str(path)).save(self.settings_path)
                except (ValueError, OSError) as exc:
                    self.status.set(tr("The model is selected for this session. Could not save the path. {0}", exc))
                    return
                if self.voice_stop is None:
                    self.status.set(tr("Whisper small is ready. You can enable the microphone."))
                else:
                    self.status.set(tr("Whisper small is ready. Restart the microphone to switch models."))

        def worker():
            try:
                path = download_asr_model(self.directory, stopped, lambda percent: self._post(show_progress, percent))
            except Exception as exc:
                self._post(finished, None, str(exc) or tr("Try the download again."))
            else:
                self._post(finished, path, None)

        # Allow cleanup of the partial file after the window closes.
        threading.Thread(target=worker, daemon=False).start()

    def _load_key(self):
        url = self.values["base_url"].get().rstrip("/")
        if url != self.key_url:
            self.key_url = url
            self.saved_key = ""
            self.key.set("")
            self.saved_key = read_secret(server_key_path(self.directory, url)).decode("utf-8")
            self.key.set(self.saved_key)

    def settings(self):
        return Settings(**{name: var.get() for name, var in self.values.items()})

    def save(self):
        settings = self.settings().validate()
        if settings.provider == "server" and self.key.get() != self.saved_key:
            path = server_key_path(self.directory, settings.base_url)
            if self.key.get():
                write_secret(path, self.key.get().encode("utf-8"))
            else:
                path.unlink(missing_ok=True)
            self.saved_key = self.key.get()
        settings.save(self.settings_path)
        self.status.set(tr("Restart the assistant to use the selected language.") if settings.ui_language != self.startup_language
                        else tr("Settings saved."))

    def _post(self, callback, *args):
        if not self.closing.is_set():
            self.messages.put((callback, args))

    def _drain(self):
        for _ in range(100):
            try:
                callback, args = self.messages.get_nowait()
            except queue.Empty:
                break
            try:
                callback(*args)
            except Exception as exc:
                self.status.set(str(exc))
        self.poll_id = self.root.after(40, self._drain)

    def _run(self, status, work, success, failure=None):
        if self.busy:
            self.status.set(tr("Wait for the current request to finish."))
            return
        self.busy = True
        self.account_picker.configure(state="disabled")
        self.status.set(status)

        def finish(callback, value):
            self.busy = False
            self.account_picker.configure(state="readonly")
            callback(value)

        def worker():
            try:
                result = work()
            except Exception as exc:
                self._post(finish, failure or self.status.set, tr("Request failed. {0}", exc))
            else:
                self._post(finish, success, result)

        threading.Thread(target=worker, daemon=True).start()

    def _poll_clipboard(self):
        try:
            packet = self.exchange.read_new()
            if packet is not None:
                self.transactions.progress("loading")
                stamp = datetime.now()
                self.clipboard_id = self.root.after_idle(lambda: self._accept_packet(packet, stamp))
                return
        except ClipboardBusy:
            pass
        except Exception as exc:
            self.status.set(tr("Could not read the request. {0}", exc))
        self._finish_poll()

    def _accept_packet(self, packet, stamp):
        try:
            request = Request.parse(packet)
            key = "R-" + request.id
            row = self.transactions.rows.get(key)
            if row and Request.parse(row.request) != request:
                raise ValueError(tr("This request ID already belongs to different metadata."))
            if self.exchange.enqueue(request, packet):
                if row is None:
                    row = Transaction(key, OPERATION_LABELS[request.operation], request.author or request.character,
                                      request.body or request.original, channel=request.channel)
                row.request = packet
                self.transactions.update(row, "loading", stamp=stamp)
                self.transactions.update(row, "queued")
                self.sounds.submit(play_cue, "received")
            elif row:
                row.request = packet
                self.transactions.progress(row.state, row)
        except ValueError as exc:
            row = Transaction(f"Q-{self.exchange.sequence}", "Invalid request", request=packet)
            self.transactions.update(row, "loading", stamp=stamp)
            self.transactions.update(row, "failed", error=str(exc))
            self.status.set(tr("Could not read the request. {0}", exc))
        self._finish_poll()

    def _finish_poll(self):
        try:
            self._advance_requests()
        except ClipboardBusy:
            pass  # The matching result stays pending until the next poll.
        except Exception as exc:
            self._request_failed(str(exc))
        self.clipboard_id = self.root.after(200, self._poll_clipboard)

    def _advance_requests(self):
        if self.delivery is not None:
            result, fresh = self.delivery
            placed = self.exchange.publish(result)
            self.delivery = None
            row = self.transactions.rows["R-" + result.id]
            if placed or row.state == "delivered":
                self.transactions.update(row, "delivered")
                self.status.set(tr("Result copied. Press Ctrl+V in the in-game translation window."))
            else:
                self.transactions.update(row, "manual")
                self.status.set(tr("Clipboard changed. The result is saved in Ready for game."))
            self.sounds.submit(play_cue, "ready")
            if fresh and (result.operation == "translate" or result.operation in REPLY_OPERATIONS):
                self._queue_speech(result.texts[0])
        if self.busy:
            return
        if self.recorded is not None:
            words, self.recorded = self.recorded, None
            self._process_request(self.exchange.active.request, words)
            return
        job = self.exchange.take()
        if job is not None:
            self._process_request(job.request)

    def _take_voice_binding(self):
        try:
            return self.voice_binding.get_nowait()
        except queue.Empty:
            return None

    def _request_failed(self, message):
        if self.exchange.active:
            row = self.transactions.rows.get("R-" + self.exchange.active.request.id)
            if row:
                self.transactions.update(row, "failed", error=message)
        self.exchange.active = self.delivery = self.recorded = None
        self.awaiting_voice = False
        self._take_voice_binding()
        self.status.set(tr("{0} Copy the request again to retry.", message))

    def _process_request(self, request, words=None):
        settings, key = self.settings(), self.key.get()
        plan_ready = bool(self.plan_models)
        transaction = self.transactions.rows["R-" + request.id]

        def generate(profile, history):
            self._post(self.transactions.update, transaction, "translating")
            settings.validate_connection()
            if settings.provider == "chatgpt" and not plan_ready:
                raise ValueError(tr("Get the account model list on the Connection tab."))
            translator = Translator(self._provider(settings, key), settings)
            return translator.respond(request, profile, history, words)

        def work():
            if request.operation == "voice" and words is None:
                return self.memory.recall(request), False
            return self.memory.process(request, generate)

        def ready(outcome):
            result, fresh = outcome
            if result is None:
                if self.voice_stop and self.voice_stop.is_set():
                    self._request_failed(tr("Microphone is stopping."))
                    return
                self.awaiting_voice = True
                self.transactions.update(transaction, "voice")
                self.voice_binding.put(request.id)
                if self.voice_stop is None:
                    self.toggle_voice()
                else:
                    self.status.set(tr("Request received. Hold the microphone key and dictate your message."))
                return
            self.delivery = result, fresh
            key = "R-" + result.id
            self.outputs[key] = result
            transaction.result = result.packet()
            transaction.summary = " / ".join(result.texts)
            self.transactions.update(transaction, "publishing")
            self.outgoing.selection_set(key)
            self.outgoing.see(key)

        self._run(f"{tr(OPERATION_LABELS[request.operation])} · {request.character}…", work, ready, self._request_failed)

    def _speech_changed(self, *_):
        self.speech_stop.set()
        self.speech_stop = threading.Event()

    def _queue_speech(self, text):
        if self.values["speak_translations"].get():
            self.speaker.submit(self._speak, text, self.speech_stop)

    def _speak(self, text, stopped):
        try:
            speak_translation(text, stopped)
        except Exception as exc:
            self._post(self.status.set, tr("Translation saved. Could not read it aloud. {0}", exc))

    def _session(self):
        if self.plan is None:
            self.plan = PlanSession(self.directory)
        return self.plan

    def _provider(self, settings, key):
        if settings.provider == "chatgpt":
            return ChatGPTPlan(self._session())
        return CompatibleServer(settings.base_url, key)

    def _choose_plan_model(self):
        index = self.plan_picker.current()
        self.values["plan_model"].set(self.plan_models[index][0] if index >= 0 else "")

    def _show_accounts(self):
        session = self._session()
        accounts = session.accounts()
        self.account_ids = [client for client, _ in accounts]
        self.account_picker.configure(values=[label for _, label in accounts])
        if session.active in self.account_ids:
            self.account_picker.current(self.account_ids.index(session.active))

    def _open_plan(self):
        if not self.busy and (self.directory / "chatgpt.bin").exists():
            self._show_accounts()
            self.load_models()

    def _clear_plan_models(self):
        self.plan_models = []
        self.plan_picker.configure(values=())
        self.plan_picker.set("")
        self.values["plan_model"].set("")

    def _select_account(self):
        client = self.account_ids[self.account_picker.current()]
        try:
            self._session().select(client)
        finally:
            self._show_accounts()
        self._clear_plan_models()
        self.load_models("chatgpt")

    def sign_in(self, new=False):
        self.values["provider"].set("chatgpt")

        def connected(label):
            self._show_accounts()
            if new:
                self._clear_plan_models()
            if self.values["provider"].get() == "chatgpt":
                self.load_models()
            else:
                self.status.set(tr("Signed in to ChatGPT as {0}.", label))

        self._run(tr("Complete sign-in in your browser."),
                  lambda: self._session().sign_in(new=new, cancelled=self.closing), connected)

    def load_models(self, mode=None):
        if mode:
            self.values["provider"].set(mode)
        settings, key = self.settings(), self.key.get()
        settings.validate_connection()

        def loaded(models):
            if settings.provider == "chatgpt":
                self._show_accounts()
                self.plan_models = models
                self.plan_picker.configure(values=[label if label == slug else f"{label} ({slug})" for slug, label in models])
                ids = [slug for slug, _ in models]
                if ids:
                    old = self.values["plan_model"].get()
                    self.plan_picker.current(ids.index(old) if old in ids else 0)
                else:
                    self.plan_picker.set("")
                self._choose_plan_model()
            elif settings.base_url == self.values["base_url"].get():
                ids = [slug for slug, _ in models]
                self.server_picker.configure(values=ids)
                if ids and self.values["server_model"].get() not in ids:
                    self.server_picker.current(0)
            self.status.set(tr("Models available: {0}.", len(models)) if models else tr("The provider returned an empty model list."))

        self._run(tr("Loading models…"), lambda: self._provider(settings, key).models(), loaded)

    def accept(self, records):
        added = self.inbox.add(records)
        for row in added:
            self.incoming.insert("", "end", iid=row.id, values=(row.channel, row.author, row.text))
        return added

    def paste(self):
        try:
            packet = self.root.clipboard_get()
        except tk.TclError:
            raise ValueError(tr("Copy a packet from the addon's export field.")) from None
        rows = unpack(packet)
        added = self.accept(rows)
        self.incoming.selection_set([row.id for row in rows])
        self.incoming.see(rows[-1].id)
        self.status.set(tr("Messages added: {0}.", len(added)))

    def _add_output(self, row):
        key = row.kind + "-" + row.id
        if key not in self.outputs:
            self.outputs[key] = row
            kind = "Translation" if row.kind == "T" else "Message"
            source = self.inbox.records.get(row.id)
            transaction = Transaction(key, kind, row.author, original=source.text if source else "",
                                      result=pack([row]), summary=row.text, channel=row.channel)
            self.transactions.update(transaction, "ready")
            if row.kind == "T":
                self._queue_speech(row.text)
        self.outgoing.selection_set(key)
        self.outgoing.see(key)

    def _translator_settings(self):
        settings = self.settings()
        settings.validate_connection()
        if settings.provider == "chatgpt" and not self.plan_models:
            raise ValueError(tr("Get the account model list on the Connection tab."))
        return settings, self.key.get()

    def translate(self):
        selected = self.incoming.selection()
        if not selected:
            selected = [k for k in self.inbox.records if "T-" + k not in self.outputs][:MAX_ROWS]
        if not 1 <= len(selected) <= MAX_ROWS:
            raise ValueError(tr("Select between 1 and {0} incoming messages.", MAX_ROWS))
        rows = [self.inbox.records[k] for k in selected if "T-" + k not in self.outputs]
        output_keys = ["T-" + k for k in selected]

        def ready(_):
            self.outgoing.selection_set(output_keys)
            self.status.set(tr("Translations are ready to copy."))
            if rows:
                self.sounds.submit(play_cue, "ready")

        if not rows:
            ready(None)
            return
        settings, key = self._translator_settings()

        def work():
            translator = Translator(self._provider(settings, key), settings)
            for row in rows:
                if self.closing.is_set():
                    break
                self._post(self._add_output, translator.translate(row))

        self._run(tr("Translating…"), work, ready)

    def draft(self, *, original=False):
        text = self.editor.get("1.0", "end-1c")
        source = self.transcript[1] if self.transcript and self.transcript[0] == text else None
        settings, key = (replace(self.settings(), rp=False), "") if original else self._translator_settings()

        def work():
            provider = None if original else self._provider(settings, key)
            return Translator(provider, settings).draft(text, source, translate=not original)

        def ready(row):
            self._add_output(row)
            self.status.set(tr("The message is ready to copy."))

        self._run(tr("Preparing message…"), work, ready)

    def copy(self):
        keys = self.outgoing.selection()
        if not keys or any(key not in self.outputs for key in keys):
            raise ValueError(tr("Select a finished result."))
        rows = [self.outputs[key] for key in keys]
        if any(isinstance(row, Result) for row in rows):
            if len(rows) != 1:
                raise ValueError(tr("Select one result from an in-game request."))
            packet = rows[0].packet()
            command = "/fairp import"
        else:
            packet = pack(rows)
            command = "/fairp legacyimport"
        self.root.clipboard_clear()
        self.root.clipboard_append(packet)
        for key in keys:
            self.transactions.update(self.transactions.rows[key], "delivered")
        self.status.set(tr("Copied {0} result(s). Open {1} in game.", len(rows), command))

    def _copy_packet(self, key, name):
        row = self.transactions.rows[key]
        packet = getattr(row, name)
        if packet:
            self.root.clipboard_clear()
            self.root.clipboard_append(packet)
            if name == "result":
                self.transactions.update(row, "delivered")
            self.status.set(tr("Packet copied to the clipboard."))

    def toggle_log(self):
        if self.log_stop:
            self.log_stop.set()
            self.log_stop = None
            self.log_button.configure(text=tr("Read new lines"))
            self.status.set(tr("Chat log reading stopped."))
            return
        path = self.values["log_path"].get()
        if not path.strip():
            raise ValueError(tr("Select the WoWChatLog.txt file."))
        stopped = self.log_stop = threading.Event()
        self.log_button.configure(text=tr("Stop reading"))
        self.status.set(tr("Opening chat log…"))

        def ready():
            if self.log_stop is stopped:
                self.status.set(tr("Waiting for new chat log lines."))

        def failed(message):
            if self.log_stop is stopped:
                self.toggle_log()
                self.status.set(message)

        def received(rows):
            if self.log_stop is stopped:
                self.accept(rows)

        def follow():
            try:
                log = ChatLog(path)
                self._post(ready)
                while not stopped.wait(0.35):
                    rows = log.read_new()
                    if rows:
                        self._post(received, rows)
            except OSError as exc:
                self._post(failed, tr("Could not read the log. {0}", exc))

        threading.Thread(target=follow, daemon=True).start()

    def toggle_voice(self):
        if self.voice_stop:
            self.voice_stop.set()
            self.voice_button.configure(state="disabled")
            self.status.set(tr("Stopping microphone…"))
            return
        settings = self.settings()
        stopped = self.voice_stop = threading.Event()
        self.voice_button.configure(text=tr("Disable microphone"))
        self.status.set(tr("Loading local speech model…"))
        last_error = ""

        def receive(kind, value):
            nonlocal last_error
            if kind == "finished":
                self.voice_stop = None
                self.voice_button.configure(text=tr("Enable microphone"), state="normal")
                if self.awaiting_voice:
                    self._request_failed(last_error or tr("Recording stopped."))
                if self.status.get() == tr("Stopping microphone…"):
                    self.status.set(tr("Microphone disabled."))
            elif kind == "error":
                last_error = value
                self.status.set(value)
            elif not stopped.is_set():
                if kind == "ready":
                    self.status.set(tr("Hold {0} to record.", value))
                elif kind in {"voice_result", "voice_error"}:
                    ticket, payload = value
                    active = self.exchange.active
                    if self.awaiting_voice and active and active.request.id == ticket:
                        self.awaiting_voice = False
                        if kind == "voice_error":
                            self._request_failed(payload)
                        else:
                            self.recorded = payload
                elif kind == "transcript":
                    text, language = value
                    if self.editor.get("1.0", "end-1c").strip():
                        self.editor.insert("end", "\n")
                        self.transcript = None
                    else:
                        self.editor.delete("1.0", "end")
                        self.transcript = value
                    self.editor.insert("end", text)
                    self.status.set(tr("Speech recognized ({0}). Review your message.", language))

        def notify(kind, value):
            if kind == "press":
                return self._take_voice_binding()
            self._post(receive, kind, value)

        def listen():
            try:
                run_voice(settings, stopped, notify)
            except Exception as exc:
                notify("error", tr("Could not enable the microphone. {0}", exc))
            finally:
                notify("finished", None)

        threading.Thread(target=listen, daemon=True).start()

    def close(self):
        if self.closing.is_set():
            return
        self.closing.set()
        for event in (self.voice_stop, self.log_stop, self.download_stop, self.speech_stop):
            if event:
                event.set()
        self.root.after_cancel(self.poll_id)
        self.root.after_cancel(self.clipboard_id)
        self.speaker.shutdown(wait=False, cancel_futures=True)
        self.sounds.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def create_app(directory, *, visible=True):
    root = tk.Tk()
    if not visible:
        root.withdraw()
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        root.iconbitmap(default=sys.executable)
    else:
        icon = tk.PhotoImage(master=root, file=Path(__file__).with_name("assets") / "ForeverAIRP.png")
        root.iconphoto(True, icon)
    return App(root, directory)


def main():
    app = create_app(data_dir())
    app.root.mainloop()
