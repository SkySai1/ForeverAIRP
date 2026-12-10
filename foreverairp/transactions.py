"""The in-session clipboard transaction list and its inspectable, copyable packets."""

import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime
from tkinter import ttk

from .i18n import tr


STEPS = ("waiting", "loading", "translating", "delivered")
# Symbol, accessible label, colour and position on the clipboard path.
STATES = {
    "waiting": ("○", "Waiting", "#555b63", 0), "loading": ("↓", "Loading", "#865100", 1),
    "queued": ("◷", "Queued", "#865100", 1), "voice": ("◷", "Waiting for voice", "#865100", 1),
    "translating": ("◆", "Translating", "#17579a", 2), "ready": ("◇", "Ready to copy", "#17579a", 3),
    "publishing": ("↑", "Writing to clipboard", "#17579a", 3),
    "manual": ("◇", "Clipboard changed", "#865100", 3), "failed": ("×", "Failed", "#a02825", 0),
    "delivered": ("✓", "Delivered", "#24713a", 3),
}


def status_text(state):
    icon, label, _, _ = STATES[state]
    return f"{icon}  {tr(label)}"


@dataclass
class Transaction:
    key: str
    operation: str
    author: str = ""
    original: str = ""
    request: str = ""
    result: str = ""
    summary: str = ""
    error: str = ""
    channel: str = ""
    events: list[tuple[datetime, str]] = field(default_factory=list)

    @property
    def state(self):
        return self.events[-1][1]


class Transactions:
    def __init__(self, tree, bar, copy_packet):
        self.tree = tree
        self.rows = {}
        self.copy_packet = copy_packet
        self.dialog = self.detail_key = None
        self.steps = []
        for state in STEPS:
            label = ttk.Label(bar, text=status_text(state))
            label.pack(side="left", padx=(0, 14))
            self.steps.append(label)
        for state, (_, _, color, _) in STATES.items():
            tree.tag_configure(state, foreground=color)
        tree.bind("<Double-1>", self._double_click)
        tree.bind("<Return>", lambda _: self.open_selected())
        tree.bind("<<TreeviewSelect>>", self._selection)
        self.progress("waiting")

    def progress(self, state, row=None):
        reached = {0}
        events = row.events if row else ()
        current = STATES[state][3]
        for _, event in events:
            if event == "loading":
                reached = {0}
            if event in STEPS:
                reached.add(STATES[event][3])
        if state == "failed" and len(events) > 1:
            current = STATES[events[-2][1]][3]
        for i, (step, label) in enumerate(zip(STEPS, self.steps)):
            icon, name, color, _ = STATES[step]
            if i == current:
                icon, active_name, color, _ = STATES[state]
                if state != "failed":
                    name = active_name
            elif i in reached:
                icon = "✓"
            else:
                color = "#74777c"
                if step == "delivered":
                    icon = "○"
            label.configure(text=f"{icon}  {tr(name)}", foreground=color,
                            font="TkHeadingFont" if i == current else "TkDefaultFont")

    def _selection(self, _):
        selected = self.tree.selection()
        if len(selected) == 1 and selected[0] in self.rows:
            row = self.rows[selected[0]]
            self.progress(row.state, row)

    def open_selected(self):
        selection = self.tree.selection()
        if selection:
            self.open(selection[0])

    def update(self, row, state, *, stamp=None, error=""):
        self.rows[row.key] = row
        if not row.events or row.state != state:
            row.events.append((stamp or datetime.now(), state))
        row.error = error
        values = (row.events[0][0].strftime("%H:%M:%S"), status_text(state), tr(row.operation),
                  row.author, row.summary or row.original)
        if self.tree.exists(row.key):
            self.tree.item(row.key, values=values, tags=(state,))
        else:
            self.tree.insert("", "end", iid=row.key, values=values, tags=(state,))
        self.progress(state, row)
        if self.detail_key == row.key:
            self._refresh_detail(row)

    def _double_click(self, event):
        if self.tree.identify_region(event.x, event.y) in {"cell", "tree"}:
            self.open(self.tree.identify_row(event.y))

    def open(self, key):
        if key not in self.rows:
            return
        self.detail_key = key
        if self.dialog is None:
            self.dialog = tk.Toplevel(self.tree)
            self.dialog.title(tr("Transaction details"))
            self.dialog.transient(self.tree.winfo_toplevel())
            self.dialog.protocol("WM_DELETE_WINDOW", self.close)
            self.dialog.bind("<Escape>", lambda _: self.close())
            body = ttk.Frame(self.dialog, padding=12)
            body.pack(fill="both", expand=True)
            self.heading = ttk.Label(body, wraplength=560)
            self.heading.pack(anchor="w")
            self.details = tk.Text(body, width=74, height=19, wrap="word")
            scroll = ttk.Scrollbar(body, command=self.details.yview)
            self.details.configure(yscrollcommand=scroll.set)
            controls = ttk.Frame(body)
            controls.pack(side="bottom", fill="x", pady=(8, 0))
            self.copy_buttons = {}
            for name, label in (("request", "Copy request packet"), ("result", "Copy result packet")):
                button = ttk.Button(controls, text=tr(label), command=lambda n=name: self.copy_packet(self.detail_key, n))
                button.pack(side="left", padx=(0, 6))
                self.copy_buttons[name] = button
            scroll.pack(side="right", fill="y")
            self.details.pack(fill="both", expand=True)
        self._refresh_detail(self.rows[key])
        self.dialog.lift()

    def _refresh_detail(self, row):
        self.heading.configure(text=f"{row.key}   ·   {tr(row.operation)}   ·   {status_text(row.state)}",
                               foreground=STATES[row.state][2])
        parts = [f"{when:%H:%M:%S}  {status_text(state)}" for when, state in row.events]
        if row.error:
            parts.append(row.error)
        for label, value in (("Author", row.author), ("Channel", row.channel),
                             ("Original message", row.original), ("Result", row.summary),
                             ("Request packet", row.request), ("Result packet", row.result)):
            if value:
                parts.extend(("", tr(label), value))
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(parts))
        self.details.configure(state="disabled")
        for name, button in self.copy_buttons.items():
            button.configure(state="normal" if getattr(row, name) else "disabled")

    def close(self):
        if self.dialog is not None:
            self.dialog.destroy()
        self.dialog = self.detail_key = None
