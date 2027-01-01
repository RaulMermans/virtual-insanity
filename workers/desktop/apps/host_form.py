#!/usr/bin/env python3
"""A form with known contents for the isolated host-driver tests, in GTK 3 or GTK 4.

It keeps a journal of what the application itself received. Only tests read that file, so the
driver cannot grade its own work.

    host_form.py <3|4> <title>      the form
    host_form.py vault              a window that policy may exclude
"""

import json
import os
import sys

import gi

KIND = sys.argv[1]
MAJOR = "3" if KIND == "vault" else KIND
gi.require_version("Gtk", f"{MAJOR}.0")
gi.require_version("Gdk", f"{MAJOR}.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

TITLE = "Vault" if KIND == "vault" else sys.argv[2]
LAYOUT = float(os.environ.get("VI_LAYOUT", "1"))
PATH = f"/tmp/vi-journal-{TITLE}.json"
STYLE = """
.mark, .vault { border: none; box-shadow: none; padding: 0; min-width: 0; min-height: 0; }
.mark { background: #1c7ed6; }
.vault { background: #ff00ff; }
"""
journal = {"events": [], "status": "idle", "values": {}}


def px(value):
    return round(value * LAYOUT)


def save():
    with open(PATH + ".new", "w", encoding="utf-8") as handle:
        json.dump(journal, handle)
    os.replace(PATH + ".new", PATH)


def style(widget, name):
    widget.get_style_context().add_class(name)


def name_it(widget, label):
    if MAJOR == "3":
        widget.get_accessible().set_name(label)
    else:
        widget.update_property([Gtk.AccessibleProperty.LABEL], [label])


def form(window):
    fixed = Gtk.Fixed()
    status = Gtk.Label(label="idle")

    def press(label):
        journal["events"].append(label)
        journal["status"] = label.lower() + " pressed"
        status.set_text(journal["status"])
        save()

    def changed(entry, key):
        journal["values"][key] = entry.get_text()
        save()

    def put(widget, x, y, w, h):
        widget.set_size_request(px(w), px(h))
        fixed.put(widget, px(x), px(y))

    for row, (key, label, text) in enumerate(
        (("name", "Name", ""), ("city", "City", "Rome"), ("secret", "Password", "demo"))
    ):
        entry = Gtk.Entry()
        entry.set_text(text)
        entry.set_visibility(key != "secret")
        name_it(entry, label)
        journal["values"][key] = text
        entry.connect("changed", changed, key)
        put(entry, 200, 60 + 60 * row, 300, 36)
    for column, label in enumerate(("Save", "Cancel")):
        button = Gtk.Button(label=label)
        button.connect("clicked", lambda _, label=label: press(label))
        put(button, 200 + 160 * column, 260, 120, 40)
    mark = Gtk.Button()
    style(mark, "mark")
    name_it(mark, "Mark")
    mark.connect("clicked", lambda _: press("Mark"))
    put(mark, 560, 60, 14, 14)
    put(status, 200, 340, 300, 30)
    return fixed


def build(app):
    window = Gtk.ApplicationWindow(application=app)
    window.set_title(TITLE)
    sheet = Gtk.CssProvider()
    if MAJOR == "3":
        sheet.load_from_data(STYLE.encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), sheet, 800)
    else:
        sheet.load_from_data(STYLE, -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), sheet, 800)
    if KIND == "vault":
        window.set_default_size(px(300), px(200))
        style(window, "vault")
    else:
        window.set_default_size(px(620), px(420))
        inside = form(window)
        if MAJOR == "3":
            window.add(inside)
        else:
            window.set_child(inside)
    window.show_all() if MAJOR == "3" else window.present()
    save()


# The window class that other programs see as the application's name.
GLib.set_prgname(TITLE)
if MAJOR == "3":
    Gdk.set_program_class(TITLE)
application = Gtk.Application(application_id=f"org.vi.{TITLE}")
application.connect("activate", build)
application.run([])
