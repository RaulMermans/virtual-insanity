#!/usr/bin/env python3
"""A form with known contents for the isolated host-driver tests.

It writes two files. The tree is what an accessibility service would say. The journal is what
the app itself received, and only tests read it, so the driver cannot grade its own work.
"""

import json
import os
import tkinter as tk

SCALE = float(os.environ.get("VI_SCALE", "1"))
JOURNAL: list = []


def px(value):
    return round(value * SCALE)


def write(path, data):
    with open(path + ".new", "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(path + ".new", path)


root = tk.Tk()
root.title("Form")
root.geometry(f"{px(800)}x{px(600)}+0+0")
root.configure(bg="#202020")
FONT = ("DejaVu Sans", -px(16))
status = tk.StringVar(value="idle")
values = {"name": tk.StringVar(), "city": tk.StringVar(value="Rome")}
widgets = {}


def place(node_id, role, label, widget, x, y, w, h):
    widget.place(x=px(x), y=px(y), width=px(w), height=px(h))
    widgets[node_id] = (role, label, widget)


def record(name, event=None):
    at = None if event is None else [event.x_root, event.y_root]
    JOURNAL.append({"event": name, "at": at})
    publish(again=False)


def press(name):
    status.set(name.lower() + " pressed")


for row, (key, label) in enumerate({"name": "Name", "city": "City"}.items()):
    entry = tk.Entry(root, textvariable=values[key], font=FONT)
    place(key, "textbox", label, entry, 200, 60 + 60 * row, 300, 36)
for column, label in enumerate(("Save", "Cancel")):
    button = tk.Button(root, text=label, font=FONT, bg=("#2f9e44", "#c92a2a")[column])
    button.configure(command=lambda name=label: press(name))
    place(label.lower(), "button", label, button, 200 + 160 * column, 200, 120, 40)
place(
    "tiny",
    "button",
    "Mark",
    tk.Button(root, bg="#1c7ed6", command=lambda: press("Mark")),
    700,
    60,
    14,
    14,
)
place("status", "text", "Status", tk.Label(root, textvariable=status, font=FONT), 200, 280, 300, 30)
root.bind_all("<Button-1>", lambda event: record(f"click {event.widget}", event), add="+")
root.bind_all("<Key>", lambda event: record(f"key {event.keysym}"), add="+")

vault = tk.Toplevel(root)
vault.title("Vault")
vault.geometry(f"{px(300)}x{px(200)}+{px(900)}+{px(100)}")
vault.configure(bg="#ff00ff")


def box(widget):
    return [widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()]


def publish(again=True):
    names = {".": "Form", str(vault): "Vault"}
    order = [names[str(item)] for item in root.tk.splitlist(root.tk.call("wm", "stackorder", "."))]
    focus = root.focus_get()
    write(
        "/tmp/vi-tree.json",
        {
            "windows": [
                {"title": name, "bounds": box(root if name == "Form" else vault)}
                for name in reversed(order)
            ],
            "nodes": [
                {
                    "id": node_id,
                    "role": role,
                    "label": label,
                    "value": widget.get()
                    if role == "textbox"
                    else status.get()
                    if node_id == "status"
                    else None,
                    "bounds": box(widget),
                    "focused": widget is focus,
                }
                for node_id, (role, label, widget) in widgets.items()
            ],
        },
    )
    write(
        "/tmp/vi-journal.json",
        {
            "events": JOURNAL,
            "status": status.get(),
            "values": {key: value.get() for key, value in values.items()},
        },
    )
    if again:
        root.after(60, publish)


root.after(200, root.lift)
root.after(300, publish)
root.mainloop()
