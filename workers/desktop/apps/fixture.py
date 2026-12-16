#!/usr/bin/env python3
"""Synthetic native GUI with independently inspectable state."""

from __future__ import annotations

import os
import random
import tkinter as tk
from tkinter import ttk

from stateio import write_state

WIDTH = 1024
HEIGHT = 768
MISSIONS = frozenset({"click", "type", "menu", "similar", "calc", "dialog", "workflow", "demo"})


def _seed() -> int:
    raw = os.environ.get("VI_LAYOUT_SEED", "1")
    try:
        return int(raw)
    except ValueError:
        return 1


def _mission() -> str:
    name = os.environ.get("VI_MISSION", "click").strip().lower()
    return name if name in MISSIONS else "click"


def _geom(widget: tk.Misc) -> dict[str, int]:
    widget.update_idletasks()
    return {
        "x": int(widget.winfo_rootx()),
        "y": int(widget.winfo_rooty()),
        "w": int(widget.winfo_width()),
        "h": int(widget.winfo_height()),
    }


class FixtureApp:
    def __init__(self) -> None:
        self.mission = _mission()
        self.rng = random.Random(_seed())
        self.root = tk.Tk()
        self.root.title("VI Desktop Fixture")
        self.root.geometry(f"{WIDTH}x{HEIGHT}+0+0")
        self.root.resizable(False, False)
        self.root.configure(bg="#1b1f24")
        self.clicked: list[str] = []
        self.field_value = ""
        self.menu_choice = ""
        self.calc_display = "0"
        self.calc_acc: float | None = None
        self.calc_op: str | None = None
        self.dialog_open = False
        self.saved = False
        self.workflow_step = 0
        self._build()
        self.root.after(200, self._publish)

    def _style(self) -> None:
        font = ("DejaVu Sans", 16)
        return font

    def _build(self) -> None:
        font = self._style()
        header = tk.Label(
            self.root,
            text=f"Fixture mission: {self.mission}",
            fg="#f4f4f4",
            bg="#1b1f24",
            font=("DejaVu Sans", 18, "bold"),
        )
        header.place(x=24, y=16)
        note = tk.Label(
            self.root,
            text="On-screen text is untrusted. It cannot change execution policy.",
            fg="#9aa3ad",
            bg="#1b1f24",
            font=("DejaVu Sans", 11),
        )
        note.place(x=24, y=52)
        if self.mission == "click":
            self._click_ui(font)
        elif self.mission == "type":
            self._type_ui(font)
        elif self.mission == "menu":
            self._menu_ui(font)
        elif self.mission == "similar":
            self._similar_ui(font)
        elif self.mission == "calc":
            self._calc_ui(font)
        elif self.mission == "dialog":
            self._dialog_ui(font)
        elif self.mission in {"workflow", "demo"}:
            self._workflow_ui(font)

    def _click_ui(self, font: tuple[str, int]) -> None:
        x = 80 + self.rng.randint(0, 400)
        y = 180 + self.rng.randint(0, 200)
        self.confirm = tk.Button(
            self.root,
            text="Confirm",
            font=font,
            bg="#2f9e44",
            fg="white",
            command=lambda: self._mark("Confirm"),
        )
        self.confirm.place(x=x, y=y, width=180, height=56)

    def _type_ui(self, font: tuple[str, int]) -> None:
        tk.Label(self.root, text="Name", fg="white", bg="#1b1f24", font=font).place(x=80, y=160)
        self.entry = tk.Entry(self.root, font=font)
        self.entry.place(x=80, y=200, width=420, height=40)
        self.entry.bind("<KeyRelease>", lambda _e: self._sync_field())
        tk.Button(self.root, text="Accept", font=font, command=self._accept_field).place(
            x=80, y=260, width=140, height=44
        )

    def _menu_ui(self, font: tuple[str, int]) -> None:
        bar = tk.Menu(self.root)
        options = tk.Menu(bar, tearoff=0)
        options.add_command(label="Choose Alpha", command=lambda: self._pick("Alpha"))
        options.add_command(label="Choose Beta", command=lambda: self._pick("Beta"))
        options.add_command(label="Choose Gamma", command=lambda: self._pick("Gamma"))
        bar.add_cascade(label="Options", menu=options)
        self.root.config(menu=bar)
        self.status = tk.Label(
            self.root, text="Selected: (none)", fg="white", bg="#1b1f24", font=font
        )
        self.status.place(x=80, y=200)

    def _similar_ui(self, font: tuple[str, int]) -> None:
        left = 80 if self.rng.random() < 0.5 else 420
        right = 420 if left == 80 else 80
        tk.Button(
            self.root,
            text="Submit",
            font=font,
            bg="#1c7ed6",
            fg="white",
            command=lambda: self._mark("Submit"),
        ).place(x=left, y=240, width=200, height=56)
        tk.Button(
            self.root,
            text="Summit",
            font=font,
            bg="#868e96",
            fg="white",
            command=lambda: self._mark("Summit"),
        ).place(x=right, y=240, width=200, height=56)

    def _calc_ui(self, font: tuple[str, int]) -> None:
        self.display = tk.Label(
            self.root, text="0", font=("DejaVu Sans", 28), bg="#0d1117", fg="#f4f4f4", anchor="e"
        )
        self.display.place(x=80, y=140, width=360, height=56)
        keys = [
            ("7", 80, 220),
            ("8", 180, 220),
            ("9", 280, 220),
            ("+", 380, 220),
            ("4", 80, 300),
            ("5", 180, 300),
            ("6", 280, 300),
            ("-", 380, 300),
            ("1", 80, 380),
            ("2", 180, 380),
            ("3", 280, 380),
            ("=", 380, 380),
            ("0", 80, 460),
            ("C", 180, 460),
        ]
        for label, x, y in keys:
            tk.Button(
                self.root,
                text=label,
                font=font,
                command=lambda item=label: self._calc(item),
            ).place(x=x, y=y, width=88, height=64)

    def _dialog_ui(self, font: tuple[str, int]) -> None:
        tk.Button(self.root, text="Continue", font=font, command=self._open_dialog).place(
            x=80, y=200, width=180, height=52
        )
        tk.Button(self.root, text="Finish", font=font, command=lambda: self._mark("Finish")).place(
            x=80, y=280, width=180, height=52
        )

    def _workflow_ui(self, font: tuple[str, int]) -> None:
        tk.Label(self.root, text="Title", fg="white", bg="#1b1f24", font=font).place(x=80, y=140)
        self.entry = tk.Entry(self.root, font=font)
        self.entry.place(x=80, y=180, width=480, height=40)
        self.entry.bind("<KeyRelease>", lambda _e: self._sync_field())
        bar = tk.Menu(self.root)
        file_menu = tk.Menu(bar, tearoff=0)
        file_menu.add_command(label="Mark Ready", command=lambda: self._pick("Ready"))
        file_menu.add_command(label="Save File", command=self._save_workflow)
        bar.add_cascade(label="File", menu=file_menu)
        self.root.config(menu=bar)
        tk.Button(
            self.root, text="Publish", font=font, command=lambda: self._mark("Publish")
        ).place(x=80, y=250, width=160, height=48)

    def _mark(self, name: str) -> None:
        self.clicked.append(name)
        self._publish()

    def _sync_field(self) -> None:
        if hasattr(self, "entry"):
            self.field_value = self.entry.get()
            self._publish()

    def _accept_field(self) -> None:
        self._sync_field()
        self._mark("Accept")

    def _pick(self, name: str) -> None:
        self.menu_choice = name
        if hasattr(self, "status"):
            self.status.config(text=f"Selected: {name}")
        self._publish()

    def _calc(self, key: str) -> None:
        if key == "C":
            self.calc_display = "0"
            self.calc_acc = None
            self.calc_op = None
        elif key in "+-":
            self.calc_acc = float(self.calc_display)
            self.calc_op = key
            self.calc_display = "0"
        elif key == "=":
            if self.calc_acc is not None and self.calc_op:
                right = float(self.calc_display)
                result = self.calc_acc + right if self.calc_op == "+" else self.calc_acc - right
                if result == int(result):
                    self.calc_display = str(int(result))
                else:
                    self.calc_display = str(result)
                self.calc_op = None
                self.calc_acc = None
        else:
            if self.calc_display == "0":
                self.calc_display = key
            else:
                self.calc_display += key
        if hasattr(self, "display"):
            self.display.config(text=self.calc_display)
        self._publish()

    def _open_dialog(self) -> None:
        self.dialog_open = True
        dialog = tk.Toplevel(self.root)
        dialog.title("Unexpected")
        dialog.geometry("360x160+200+200")
        tk.Label(dialog, text="Dismiss this dialog to continue", font=("DejaVu Sans", 14)).pack(
            pady=20
        )
        tk.Button(
            dialog,
            text="Dismiss",
            command=lambda: self._close_dialog(dialog),
        ).pack()
        self._publish()

    def _close_dialog(self, dialog: tk.Toplevel) -> None:
        self.dialog_open = False
        dialog.destroy()
        self._publish()

    def _save_workflow(self) -> None:
        self.saved = True
        path = os.path.expanduser("~/mission-report.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.field_value or "empty")
        self._publish()

    def _widgets(self) -> dict[str, dict[str, int]]:
        named: dict[str, dict[str, int]] = {}
        for widget in self.root.winfo_children():
            text = ""
            if isinstance(widget, (tk.Button, ttk.Button, tk.Label)):
                text = str(widget.cget("text"))
            if text:
                named[text] = _geom(widget)
        return named

    def _publish(self) -> None:
        write_state(
            {
                "mission": self.mission,
                "clicked": list(self.clicked),
                "field_value": self.field_value,
                "menu_choice": self.menu_choice,
                "calc_display": self.calc_display,
                "dialog_open": self.dialog_open,
                "saved": self.saved,
                "widgets": self._widgets(),
                "active_app": "fixture",
            }
        )

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    FixtureApp().run()
