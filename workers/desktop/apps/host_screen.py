#!/usr/bin/env python3
"""Reads the isolated display: windows from the X server, controls from the accessibility bus.

No application cooperates with this file. Everything is in pixels.
"""

import io
import json
import sys

from a11y_roles import MAX_NODES, ROLES
from Xlib import X, display, error
from Xlib.ext import screensaver


class Screen:
    def __init__(self):
        self.display = display.Display()
        self.root = self.display.screen().root

    def _get(self, window, name):
        found = window.get_full_property(self.display.intern_atom(name), X.AnyPropertyType)
        return None if found is None else found.value

    def _describe(self, window, managed):
        shape = window.get_geometry()
        at = self.root.translate_coords(window, 0, 0)
        client = [at.x, at.y, shape.width, shape.height]
        left, right, top, bottom = list(self._get(window, "_NET_FRAME_EXTENTS") or [0, 0, 0, 0])
        outer = [client[0] - left, client[1] - top]
        outer += [client[2] + left + right, client[3] + top + bottom]
        title, names = self._get(window, "_NET_WM_NAME"), window.get_wm_class()
        pid = self._get(window, "_NET_WM_PID")
        return {
            "id": hex(window.id),
            "app": names[1] if names else "",
            "title": title.decode("utf-8", "replace") if isinstance(title, bytes) else "",
            "pid": int(pid[0]) if pid else None,
            "bounds": outer,
            "client": client,
            "shadow": list(self._get(window, "_GTK_FRAME_EXTENTS") or [0, 0, 0, 0]),
            "managed": managed,
        }

    def windows(self):
        """Front to back. Menus and other windows the window manager does not list come too."""

        listed = list(self._get(self.root, "_NET_CLIENT_LIST_STACKING") or [])
        found = [(item, True) for item in listed]
        for child in self.root.query_tree().children:
            seen = child.get_attributes()
            if seen.override_redirect and seen.win_class == X.InputOutput:
                found.append((child.id, False))
        rows = []
        for number, managed in found:
            window = self.display.create_resource_object("window", number)
            try:
                if window.get_attributes().map_state != X.IsViewable:
                    continue
                row = self._describe(window, managed)
                if min(row["bounds"][2:]) > 1:  # Helper windows of one pixel show nothing.
                    rows.append(row)
            except error.XError:
                continue  # Closed while it was being read.
        owners = {row["pid"]: row["app"] for row in rows if row["managed"] and row["pid"]}
        for row in rows:
            row["app"] = row["app"] or owners.get(row["pid"], "unknown")
        active = self._get(self.root, "_NET_ACTIVE_WINDOW")
        pointer = self.root.query_pointer()
        return {
            "windows": rows[::-1],
            "active": hex(active[0]) if active else None,
            "size": [self.root.get_geometry().width, self.root.get_geometry().height],
            "pointer": [pointer.root_x, pointer.root_y],
            "idle_ms": screensaver.query_info(self.root).idle,
        }

    def shot(self, hidden):
        from PIL import Image, ImageDraw

        size = self.root.get_geometry()
        raw = self.root.get_image(0, 0, size.width, size.height, X.ZPixmap, 0xFFFFFFFF)
        area = (size.width, size.height)
        picture = Image.frombytes("RGB", area, raw.data, "raw", "BGRX")
        if hidden:
            # Back to front, so only what an excluded window really shows is blacked out.
            mask = Image.new("1", area, 0)
            pen = ImageDraw.Draw(mask)
            for row in reversed(self.windows()["windows"]):
                left, top, width, height = row["bounds"]
                box = (left, top, left + width - 1, top + height - 1)
                pen.rectangle(box, fill=int(row["id"] in hidden))
            picture.paste((0, 0, 0), (0, 0), mask)
        out = io.BytesIO()
        picture.save(out, "PNG", compress_level=1)
        return out.getvalue()


def place(frame, window):
    """(scale, dx, dy) from a toolkit's own window positions to pixels, or None.

    The screen positions a toolkit reports are never used: GTK 4 answers 0,0 for every control.
    The origin comes from the X server, and the two must agree on the size of the window.
    """

    left, top, width, height = window["client"]
    near, far, over, under = window["shadow"]
    inner = [left + near, top + over, width - near - far, height - over - under]
    for box in (window["client"], inner, window["bounds"]):
        if frame.width <= 0 or frame.height <= 0:
            return None
        scale = round(box[2] / frame.width * 4) / 4
        same = [
            abs(frame.width * scale - box[2]) <= 2 * max(scale, 1),
            abs(frame.height * scale - box[3]) <= 2 * max(scale, 1),
        ]
        if scale >= 1 and all(same):
            return scale, box[0] - frame.x * scale, box[1] - frame.y * scale
    return None


def title(window):
    return {
        "id": f"{window['id']}:title",
        "window": window["id"],
        "app": window["app"],
        "role": "text",
        "label": window["title"],
        "value": None,
        "bounds": [0, 0, 1, 1],
        "usable": False,
        "enabled": True,
        "focused": False,
    }


def tree(screen, skipped):
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    Atspi.init()
    shown = screen.windows()["windows"]
    windows = [row for row in shown if row["managed"]]
    popups = [row for row in shown if not row["managed"] and row["id"] not in skipped]
    rows = []

    def popup(window, box, scale):
        """The open menu that holds this item, or None if it is not certain which one.

        The service lists an open menu inside the main window, but gives positions inside the
        menu, which is a window of its own. Every item is as wide as its menu.
        """

        found = []
        for row in popups:
            width, height = row["client"][2:]
            wide = abs(box.width * scale - width) <= 2 * scale
            if row["pid"] == window["pid"] and wide and (box.y + box.height) * scale <= height:
                found.append(row)
        return found[0] if len(found) == 1 else None

    def visit(node, window, where, path, in_menu=False):
        if len(rows) >= MAX_NODES:
            return
        states = node.get_state_set()
        if not states.contains(Atspi.StateType.SHOWING):
            return
        role = ROLES.get(node.get_role_name())
        label = (node.get_name() or "").strip()
        if role and not (role == "text" and not label):
            bounds, usable, owner = [0, 0, 1, 1], False, window
            if where is not None:
                box = node.get_extents(Atspi.CoordType.WINDOW)
                scale, dx, dy = where
                if in_menu:
                    owner = popup(window, box, scale)
                    dx, dy = owner["client"][:2] if owner else (0, 0)
                left, top = round(box.x * scale + dx), round(box.y * scale + dy)
                width, height = round(box.width * scale), round(box.height * scale)
                middle = (left + width // 2, top + height // 2)
                x, y, w, h = owner["client"] if owner else (0, 0, 0, 0)
                inside = x <= middle[0] < x + w and y <= middle[1] < y + h
                usable = width > 1 and height > 1 and inside
                if usable:
                    bounds = [left, top, width, height]
            value = None
            if role == "textbox":
                content = node.get_text_iface()
                if content is not None:
                    count = min(Atspi.Text.get_character_count(content), 500)
                    value = Atspi.Text.get_text(content, 0, count)
            rows.append(
                {
                    "id": f"{window['id']}:{path}",
                    "window": (owner or window)["id"],
                    "app": window["app"],
                    "role": role,
                    "label": label
                    or (node.get_description() or "").strip()
                    or ("Text area" if role == "textbox" else ""),
                    "value": value,
                    "bounds": bounds,
                    "usable": usable,
                    "enabled": states.contains(Atspi.StateType.SENSITIVE),
                    "focused": states.contains(Atspi.StateType.FOCUSED),
                }
            )
        for index in range(min(node.get_child_count(), 100)):
            child = node.get_child_at_index(index)
            if child is not None:
                visit(child, window, where, f"{path}.{index}", node.get_role_name() == "menu")

    desktop = Atspi.get_desktop(0)
    # Nothing here listens for changes, so a cached value could be an old one. Switching the
    # cache off instead makes the first request hang.
    desktop.clear_cache()
    for number in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(number)
            app.clear_cache()
            for index in range(app.get_child_count()):
                frame = app.get_child_at_index(index)
                mine = [row for row in windows if row["pid"] == frame.get_process_id()]
                same = [row for row in mine if row["title"] == frame.get_name()]
                # Two windows that look the same cannot be told apart, so neither is offered.
                if len(same) != 1 or same[0]["id"] in skipped:
                    continue
                # The title tells an unsaved document from a saved one.
                rows.append(title(same[0]))
                size = frame.get_extents(Atspi.CoordType.WINDOW)
                visit(frame, same[0], place(size, same[0]), str(index))
        except (GLib.Error, AttributeError):
            continue  # The application closed or does not answer.
    return rows


def main():
    """One JSON request per line. The answer is a line with its status and size, then the data."""

    screen = Screen()
    for line in sys.stdin:
        request = json.loads(line)
        status = "ok"
        if request["do"] == "windows":
            data = json.dumps(screen.windows()).encode()
        elif request["do"] == "tree":
            data = json.dumps(tree(screen, set(request["skip"]))).encode()
        else:
            data = screen.shot(set(request["hide"]))
            # The caller chose what to hide from this list. If it changed, the picture is unsafe.
            if screen.windows()["windows"] != request["seen"]:
                status, data = "changed", b""
        sys.stdout.buffer.write(f"{status} {len(data)}\n".encode() + data)
        sys.stdout.buffer.flush()


main()
