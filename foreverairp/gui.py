"""Tk desktop companion. Workers post results into a queue owned by the Tk thread."""

import queue
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields, replace
from pathlib import Path
from tkinter import filedialog, ttk

from .asr_model import download_asr_model
from .clipboard import ClipboardBusy, ClipboardRequests, WindowsClipboard
from .context import ContextStore, Profile
from .intake import ChatLog, Inbox
from .plan import PlanSession
from .providers import ChatGPTPlan, CompatibleServer
from .service import Translator
from .settings import HOTKEYS, Settings, data_dir
from .voice import run_voice
from .windows import play_cue, read_secret, server_key_path, speak_translation, write_secret
from .wire import MAX_ROWS, REPLY_OPERATIONS, Result, pack, unpack


OPERATION_LABELS = {"translate": "Перевод", "translate_reply": "Перевод ответа",
                    "explain": "Объяснение", "suggest": "Варианты ответа",
                    "reply": "Перевод и ответ", "reply_rp": "Перевод и ответ RP",
                    "draft": "Своя реплика", "voice": "Голосовая реплика"}


class App:
    def __init__(self, root, directory, *, clipboard=None):
        self.root = root
        self.directory = Path(directory)
        self.settings_path = self.directory / "settings.json"
        self.status = tk.StringVar(root)
        try:
            settings = Settings.load(self.settings_path)
        except (ValueError, OSError) as exc:
            settings = Settings()
            self.status.set(f"Не удалось загрузить настройки. {exc}")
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
        for tab, name in ((work, "Чат и реплики"), (connection, "Подключение"), (options, "Языки и ввод"),
                          (profile, "Память персонажа")):
            tabs.add(tab, text=name)
        self._work_tab(work)
        self._connection_tab(connection)
        self._options_tab(options)
        self._profile_tab(profile)
        footer = ttk.Frame(root, padding=(12, 0, 12, 8))
        footer.pack(fill="x")
        self._button(footer, "Сохранить настройки", self.save).pack(side="right")
        ttk.Label(footer, textvariable=self.status, wraplength=530).pack(side="left", fill="x", expand=True)
        self.values["base_url"].trace_add("write", lambda *_: self._action(self._load_key))
        self._action(self._load_key)
        if not self.status.get():
            self.status.set("В игре нажмите карандаш у реплики, выберите действие и нажмите Ctrl+C.")
        self.poll_id = root.after(40, self._drain)
        self.clipboard_id = root.after(200, self._poll_clipboard)
        root.protocol("WM_DELETE_WINDOW", self.close)
        if settings.provider == "chatgpt" and (self.directory / "chatgpt.bin").exists():
            self._action(self._open_plan)

    def _action(self, callback):
        try:
            callback()
        except Exception as exc:
            self.status.set(str(exc) or "Не удалось выполнить действие.")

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
        ttk.Label(tab, text="Входящий чат").grid(row=0, sticky="w")
        self.incoming = self._table(tab, 1, [("Канал", 110), ("Автор", 130), ("Реплика", 430)])
        bar = ttk.Frame(tab)
        bar.grid(row=2, sticky="w", pady=5)
        self._button(bar, "Принять пакет FARP1", self.paste).pack(side="left")
        self._button(bar, "Перевести", self.translate).pack(side="left", padx=5)
        ttk.Label(tab, text="Своя реплика").grid(row=3, sticky="w", pady=(8, 0))
        self.editor = tk.Text(tab, height=3, width=60, wrap="word", undo=True)
        self.editor.grid(row=4, sticky="ew")
        bar = ttk.Frame(tab)
        bar.grid(row=5, sticky="w", pady=5)
        self._button(bar, "Перевести для игры", self.draft).pack(side="left")
        self._button(bar, "Оставить оригинал", lambda: self.draft(original=True)).pack(side="left", padx=5)
        self.voice_button = self._button(bar, "Включить микрофон", self.toggle_voice)
        self.voice_button.pack(side="left", padx=5)
        ttk.Label(tab, text="Готово для игры").grid(row=6, sticky="w", pady=(8, 0))
        self.outgoing = self._table(tab, 7, [("Тип", 90), ("Канал", 95), ("Автор", 110), ("Текст", 375)])
        self._button(tab, "Скопировать выбранное для игры", self.copy).grid(row=8, sticky="w", pady=5)

    def _connection_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Radiobutton(tab, text="Совместимый HTTP-сервер", variable=self.values["provider"],
                        value="server").grid(row=0, columnspan=2, sticky="w")
        self._entry(tab, 1, "Базовый URL", "base_url")
        ttk.Label(tab, text="Ключ сервера").grid(row=2, column=0, sticky="w")
        ttk.Entry(tab, textvariable=self.key, show="*").grid(row=2, column=1, sticky="ew")
        ttk.Label(tab, text="Модель сервера").grid(row=3, column=0, sticky="w")
        self.server_picker = ttk.Combobox(tab, textvariable=self.values["server_model"])
        self.server_picker.grid(row=3, column=1, sticky="ew", pady=4)
        self._button(tab, "Получить модели сервера", lambda: self.load_models("server")).grid(row=4, column=1, sticky="w")
        ttk.Separator(tab).grid(row=5, columnspan=2, sticky="ew", pady=16)
        ttk.Radiobutton(tab, text="Использовать план ChatGPT", variable=self.values["provider"],
                        value="chatgpt", command=lambda: self._action(self._open_plan)).grid(row=6, columnspan=2, sticky="w")
        ttk.Label(tab, text="Аккаунт ChatGPT").grid(row=7, column=0, sticky="w")
        self.account_picker = ttk.Combobox(tab, state="readonly", textvariable=self.account)
        self.account_picker.grid(row=7, column=1, sticky="ew", pady=4)
        self.account_picker.bind("<<ComboboxSelected>>", lambda _: self._action(self._select_account))
        bar = ttk.Frame(tab)
        bar.grid(row=8, column=1, sticky="w", pady=6)
        self._button(bar, "Войти с ChatGPT", self.sign_in).pack(side="left")
        self._button(bar, "Добавить аккаунт", lambda: self.sign_in(new=True)).pack(side="left", padx=5)
        ttk.Label(tab, text="Модель аккаунта").grid(row=9, column=0, sticky="w")
        self.plan_picker = ttk.Combobox(tab, state="readonly")
        self.plan_picker.grid(row=9, column=1, sticky="ew", pady=4)
        self.plan_picker.bind("<<ComboboxSelected>>", lambda _: self._choose_plan_model())
        self._button(tab, "Получить модели аккаунта", lambda: self.load_models("chatgpt")).grid(row=10, column=1, sticky="w")

    def _options_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        self._entry(tab, 0, "Исходный язык (auto, ru, en…)", "source")
        self._entry(tab, 1, "Язык перевода чата", "target")
        self._entry(tab, 2, "Язык RP-реплики", "draft_target")
        ttk.Checkbutton(tab, text="Стилизовать свою реплику с помощью модели",
                        variable=self.values["rp"]).grid(row=3, columnspan=2, sticky="w")
        self._entry(tab, 4, "Инструкция RP", "rp_prompt")
        ttk.Separator(tab).grid(row=5, columnspan=3, sticky="ew", pady=12)
        self._entry(tab, 6, "Папка модели faster-whisper", "model_dir")
        self._button(tab, "Обзор…", lambda: self._browse("model_dir")).grid(row=6, column=2, padx=4)
        downloads = ttk.Frame(tab)
        downloads.grid(row=7, column=1, columnspan=2, sticky="w", pady=(0, 6))
        self.download_button = self._button(downloads, "Скачать Whisper small (486 МБ)", self.download_model)
        self.download_button.grid(row=0, column=0)
        self.download_progress = tk.StringVar(self.root)
        ttk.Label(downloads, textvariable=self.download_progress).grid(row=0, column=1, padx=6)
        self.cancel_download_button = self._button(downloads, "Отменить", self.cancel_download)
        self.cancel_download_button.grid(row=0, column=2)
        self.cancel_download_button.grid_remove()
        ttk.Label(tab, text="Клавиша для записи").grid(row=8, column=0, sticky="w")
        ttk.Combobox(tab, values=HOTKEYS, state="readonly", textvariable=self.values["hotkey"],
                     width=7).grid(row=8, column=1, sticky="w")
        ttk.Separator(tab).grid(row=9, columnspan=3, sticky="ew", pady=12)
        self._entry(tab, 10, "Журнал WoWChatLog.txt", "log_path")
        self._button(tab, "Обзор…", lambda: self._browse("log_path")).grid(row=10, column=2, padx=4)
        self.log_button = self._button(tab, "Читать новые строки", self.toggle_log)
        self.log_button.grid(row=11, column=1, sticky="w")
        ttk.Checkbutton(tab, text="Озвучивать входящие переводы голосом Windows",
                        variable=self.values["speak_translations"]).grid(row=12, columnspan=3, sticky="w", pady=6)

    def _profile_tab(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Label(tab, text="Персонаж").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.profile_name = ttk.Combobox(tab, postcommand=lambda: self._action(self._list_profiles))
        self.profile_name.grid(row=0, column=1, sticky="ew")
        self.profile_name.bind("<<ComboboxSelected>>", lambda _: self._action(self._load_profile))
        self._button(tab, "Открыть", self._load_profile).grid(row=0, column=2, padx=4)
        self.profile_fields = {}
        labels = (("biography", "История персонажа"), ("style", "Манера речи"),
                  ("lore", "Сведения о мире"), ("glossary", "Глоссарий"))
        for i, (key, label) in enumerate(labels, 1):
            ttk.Label(tab, text=label).grid(row=i, column=0, sticky="nw", pady=5)
            editor = tk.Text(tab, width=46, height=3, wrap="word", undo=True)
            editor.grid(row=i, column=1, columnspan=2, sticky="nsew", pady=4)
            tab.rowconfigure(i, weight=1)
            self.profile_fields[key] = editor
        self._button(tab, "Сохранить профиль", self._save_profile).grid(row=5, column=1, sticky="w", pady=4)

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
            self.status.set(f"Профиль {profile.character} сохранён.")

        self._run("Сохранение профиля…", lambda: self.memory.save_profile(profile), saved)

    def _browse(self, name):
        path = (filedialog.askdirectory(parent=self.root) if name == "model_dir"
                else filedialog.askopenfilename(parent=self.root, filetypes=[("Журнал чата", "*.txt"), ("Все файлы", "*")]))
        if path:
            self.values[name].set(path)

    def cancel_download(self):
        if self.download_stop is not None:
            self.download_stop.set()
            self.cancel_download_button.state(["disabled"])
            self.download_progress.set("Отмена…")

    def download_model(self):
        if self.download_stop is not None:
            return
        previous = self.values["model_dir"].get()
        stopped = self.download_stop = threading.Event()
        self.download_button.state(["disabled"])
        self.cancel_download_button.state(["!disabled"])
        self.cancel_download_button.grid()
        self.download_progress.set("Подготовка…")

        def show_progress(percent):
            if not stopped.is_set():
                self.download_progress.set(f"{percent} %")

        def finished(path, error):
            self.download_stop = None
            self.download_button.state(["!disabled"])
            self.cancel_download_button.grid_remove()
            self.download_progress.set("")
            if stopped.is_set():
                self.status.set("Скачивание модели отменено.")
            elif error:
                self.status.set(f"Не удалось скачать модель. {error}")
            elif self.values["model_dir"].get() != previous:
                self.status.set(f"Whisper small готова в {path}. В настройках выбрана другая папка.")
            else:
                self.values["model_dir"].set(str(path))
                try:
                    saved = Settings.load(self.settings_path)
                    replace(saved, model_dir=str(path)).save(self.settings_path)
                except (ValueError, OSError) as exc:
                    self.status.set(f"Модель выбрана для этого сеанса. Не удалось сохранить путь. {exc}")
                    return
                if self.voice_stop is None:
                    self.status.set("Whisper small готова. Можно включить микрофон.")
                else:
                    self.status.set("Whisper small готова. Для смены модели выключите и снова включите микрофон.")

        def worker():
            try:
                path = download_asr_model(self.directory, stopped, lambda percent: self._post(show_progress, percent))
            except Exception as exc:
                self._post(finished, None, str(exc) or "Повторите скачивание.")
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
        self.status.set("Настройки сохранены.")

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
            self.status.set("Дождитесь завершения текущего запроса.")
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
                self._post(finish, failure or self.status.set, f"Не удалось выполнить запрос. {exc}")
            else:
                self._post(finish, success, result)

        threading.Thread(target=worker, daemon=True).start()

    def _poll_clipboard(self):
        try:
            if self.exchange.poll():
                self.sounds.submit(play_cue, "received")
        except ClipboardBusy:
            pass
        except Exception as exc:
            self.status.set(f"Ошибка чтения запроса. {exc}")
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
            if placed:
                self.status.set("Результат в буфере. Нажмите Ctrl+V в окне перевода игры.")
            else:
                self.status.set("Буфер изменился. Результат сохранён в «Готово для игры».")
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
        self.exchange.active = self.delivery = self.recorded = None
        self.awaiting_voice = False
        self._take_voice_binding()
        self.status.set(f"{message} Для повтора скопируйте запрос ещё раз.")

    def _process_request(self, request, words=None):
        settings, key = self.settings(), self.key.get()
        plan_ready = bool(self.plan_models)

        def generate(profile, history):
            settings.validate_connection()
            if settings.provider == "chatgpt" and not plan_ready:
                raise ValueError("Получите список моделей аккаунта во вкладке подключения.")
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
                    self._request_failed("Микрофон отключается.")
                    return
                self.awaiting_voice = True
                self.voice_binding.put(request.id)
                if self.voice_stop is None:
                    self.toggle_voice()
                else:
                    self.status.set("Запрос принят. Удерживайте клавишу микрофона и продиктуйте реплику.")
                return
            self.delivery = result, fresh
            key = "R-" + result.id
            if key not in self.outputs:
                self.outputs[key] = result
                self.outgoing.insert("", "end", iid=key, values=(OPERATION_LABELS[result.operation],
                                     request.channel, request.author, " / ".join(result.texts)))
            self.outgoing.selection_set(key)
            self.outgoing.see(key)

        self._run(f"{OPERATION_LABELS[request.operation]} · {request.character}…", work, ready, self._request_failed)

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
            self._post(self.status.set, f"Перевод сохранён. Не удалось озвучить его. {exc}")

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
                self.status.set(f"Выполнен вход в ChatGPT — {label}.")

        self._run("Завершите вход в браузере.",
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
            self.status.set(f"Доступно моделей — {len(models)}." if models else "Провайдер вернул пустой список моделей.")

        self._run("Загрузка моделей…", lambda: self._provider(settings, key).models(), loaded)

    def accept(self, records):
        added = self.inbox.add(records)
        for row in added:
            self.incoming.insert("", "end", iid=row.id, values=(row.channel, row.author, row.text))
        return added

    def paste(self):
        try:
            packet = self.root.clipboard_get()
        except tk.TclError:
            raise ValueError("Скопируйте пакет из поля экспорта аддона.") from None
        rows = unpack(packet)
        added = self.accept(rows)
        self.incoming.selection_set([row.id for row in rows])
        self.incoming.see(rows[-1].id)
        self.status.set(f"Добавлено реплик — {len(added)}.")

    def _add_output(self, row):
        key = row.kind + "-" + row.id
        if key not in self.outputs:
            self.outputs[key] = row
            kind = "Перевод" if row.kind == "T" else "Реплика"
            self.outgoing.insert("", "end", iid=key, values=(kind, row.channel, row.author, row.text))
            if row.kind == "T":
                self._queue_speech(row.text)
        self.outgoing.selection_set(key)
        self.outgoing.see(key)

    def _translator_settings(self):
        settings = self.settings()
        settings.validate_connection()
        if settings.provider == "chatgpt" and not self.plan_models:
            raise ValueError("Получите список моделей аккаунта во вкладке подключения.")
        return settings, self.key.get()

    def translate(self):
        selected = self.incoming.selection()
        if not selected:
            selected = [k for k in self.inbox.records if "T-" + k not in self.outputs][:MAX_ROWS]
        if not 1 <= len(selected) <= MAX_ROWS:
            raise ValueError(f"Выберите от 1 до {MAX_ROWS} входящих реплик.")
        rows = [self.inbox.records[k] for k in selected if "T-" + k not in self.outputs]
        output_keys = ["T-" + k for k in selected]

        def ready(_):
            self.outgoing.selection_set(output_keys)
            self.status.set("Переводы готовы к копированию.")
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

        self._run("Идёт перевод…", work, ready)

    def draft(self, *, original=False):
        text = self.editor.get("1.0", "end-1c")
        source = self.transcript[1] if self.transcript and self.transcript[0] == text else None
        settings, key = (replace(self.settings(), rp=False), "") if original else self._translator_settings()

        def work():
            provider = None if original else self._provider(settings, key)
            return Translator(provider, settings).draft(text, source, translate=not original)

        def ready(row):
            self._add_output(row)
            self.status.set("Реплика готова к копированию.")

        self._run("Подготовка реплики…", work, ready)

    def copy(self):
        rows = [self.outputs[key] for key in self.outgoing.selection()]
        if any(isinstance(row, Result) for row in rows):
            if len(rows) != 1:
                raise ValueError("Выберите один результат запроса из игры.")
            packet = rows[0].packet()
            command = "/fairp import"
        else:
            packet = pack(rows)
            command = "/fairp legacyimport"
        self.root.clipboard_clear()
        self.root.clipboard_append(packet)
        self.status.set(f"Скопировано результатов — {len(rows)}. Откройте {command} в игре.")

    def toggle_log(self):
        if self.log_stop:
            self.log_stop.set()
            self.log_stop = None
            self.log_button.configure(text="Читать новые строки")
            self.status.set("Чтение журнала остановлено.")
            return
        path = self.values["log_path"].get()
        if not path.strip():
            raise ValueError("Выберите файл WoWChatLog.txt.")
        stopped = self.log_stop = threading.Event()
        self.log_button.configure(text="Остановить чтение")
        self.status.set("Открытие журнала чата…")

        def ready():
            if self.log_stop is stopped:
                self.status.set("Ожидание новых строк журнала чата.")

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
                self._post(failed, f"Не удалось прочитать журнал. {exc}")

        threading.Thread(target=follow, daemon=True).start()

    def toggle_voice(self):
        if self.voice_stop:
            self.voice_stop.set()
            self.voice_button.configure(state="disabled")
            self.status.set("Отключение микрофона…")
            return
        settings = self.settings()
        stopped = self.voice_stop = threading.Event()
        self.voice_button.configure(text="Отключить микрофон")
        self.status.set("Загрузка локальной модели речи…")
        last_error = ""

        def receive(kind, value):
            nonlocal last_error
            if kind == "finished":
                self.voice_stop = None
                self.voice_button.configure(text="Включить микрофон", state="normal")
                if self.awaiting_voice:
                    self._request_failed(last_error or "Запись остановлена.")
                if self.status.get() == "Отключение микрофона…":
                    self.status.set("Микрофон отключён.")
            elif kind == "error":
                last_error = value
                self.status.set(value)
            elif not stopped.is_set():
                if kind == "ready":
                    self.status.set(f"Для записи удерживайте {value}.")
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
                    self.status.set(f"Речь распознана ({language}). Проверьте свою реплику.")

        def notify(kind, value):
            if kind == "press":
                return self._take_voice_binding()
            self._post(receive, kind, value)

        def listen():
            try:
                run_voice(settings, stopped, notify)
            except Exception as exc:
                notify("error", f"Не удалось включить микрофон. {exc}")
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


def main():
    root = tk.Tk()
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        root.iconbitmap(default=sys.executable)
    else:
        icon = tk.PhotoImage(master=root, file=Path(__file__).with_name("assets") / "ForeverAIRP.png")
        root.iconphoto(True, icon)
    App(root, data_dir())
    root.mainloop()
