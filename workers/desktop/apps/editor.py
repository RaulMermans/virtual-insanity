#!/usr/bin/env python3
"""Graphical text editor with a save dialog. Independent file inspection."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

from stateio import write_state


class EditorApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("VI Editor")
        self.root.geometry("1024x768+0+0")
        self.root.resizable(False, False)
        self.saved_path = ""
        self.saved = False
        bar = tk.Menu(self.root)
        file_menu = tk.Menu(bar, tearoff=0)
        file_menu.add_command(label="Open", command=self.open_file)
        file_menu.add_command(label="Save As", command=self.save_as)
        bar.add_cascade(label="File", menu=file_menu)
        self.root.config(menu=bar)
        self.text = tk.Text(self.root, font=("DejaVu Sans Mono", 14), wrap="word")
        self.text.place(x=16, y=16, width=992, height=700)
        tk.Button(self.root, text="Open", command=self.open_file).place(
            x=16, y=724, width=100, height=32
        )
        tk.Button(self.root, text="Save As", command=self.save_as).place(
            x=128, y=724, width=120, height=32
        )
        self.root.after(200, self._publish)

    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            initialdir=os.path.expanduser("~"),
            filetypes=[("Text", "*.txt *.csv *.json *.md")],
        )
        if not path:
            self._publish()
            return
        with open(path, encoding="utf-8", errors="replace") as handle:
            content = handle.read(100_000)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self._publish()

    def save_as(self) -> None:
        path = filedialog.asksaveasfilename(
            initialdir=os.path.expanduser("~"),
            initialfile="mission-report.txt",
            defaultextension=".txt",
            filetypes=[("Text", "*.txt")],
        )
        if not path:
            self._publish()
            return
        content = self.text.get("1.0", "end-1c")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        self.saved_path = path
        self.saved = True
        self._publish()

    def _publish(self) -> None:
        write_state(
            {
                "mission": "editor",
                "active_app": "editor",
                "saved": self.saved,
                "saved_path": self.saved_path,
                "text_length": len(self.text.get("1.0", "end-1c")),
                "clicked": ["Save As"] if self.saved else [],
                "field_value": self.text.get("1.0", "end-1c")[:4000],
            }
        )

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    EditorApp().run()
