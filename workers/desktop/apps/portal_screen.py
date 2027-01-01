#!/usr/bin/env python3
"""Shares one window through the GNOME portals, and sends input to it. Runs on the system Python.

Nothing starts before the operator picks a window and allows control in GNOME's own dialog. No
permission is stored, so every start asks again. Input is checked here, event by event: it stops
as soon as the operator touches the mouse or keyboard, or ends the sharing.

One JSON request per line. The answer is a line with its status and size, then the data.
"""

import base64
import io
import json
import sys
import time

import gi
from a11y_roles import MAX_NODES, ROLES

gi.require_version("Atspi", "2.0")
gi.require_version("Gst", "1.0")
from gi.repository import Atspi, Gio, GLib, Gst  # noqa: E402
from PIL import Image  # noqa: E402

PORTAL, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
REMOTE, CAST = "org.freedesktop.portal.RemoteDesktop", "org.freedesktop.portal.ScreenCast"
IDLE = "org.gnome.Mutter.IdleMonitor"
WINDOW, KEYBOARD_AND_POINTER = 2, 3
SHIFT, CONTROL = 0xFFE1, 0xFFE3
KEYS = {
    "Return": 0xFF0D,
    "Tab": 0xFF09,
    "Escape": 0xFF1B,
    "BackSpace": 0xFF08,
    "Delete": 0xFFFF,
    "Up": 0xFF52,
    "Down": 0xFF54,
    "Left": 0xFF51,
    "Right": 0xFF53,
    "Home": 0xFF50,
    "End": 0xFF57,
    "space": 0x20,
}
CHORDS = {
    "next_tab": (CONTROL, 0xFF09),
    "previous_tab": (CONTROL, SHIFT, 0xFF09),
    "close_tab": (CONTROL, ord("w")),
}
# The compositor counts whole milliseconds and hears our input a little after we send it.
IDLE_MARGIN_MS = 60


class Stopped(Exception):
    """Its text is the status of the answer."""


class Shared:
    def __init__(self):
        Gst.init(None)
        Atspi.init()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.handle = self.node = self.sink = self.frame = self.pipe = None
        self.size, self.app, self.closed, self.sent, self.count = (0, 0), "", False, None, 0

    # --- D-Bus -------------------------------------------------------------------------

    def spin(self, seconds):
        end, context = time.monotonic() + seconds, GLib.MainContext.default()
        while True:
            while context.iteration(False):
                pass
            if time.monotonic() >= end:
                return
            time.sleep(0.002)

    def call(self, interface, method, arguments=None, path=PATH, name=PORTAL):
        return self.bus.call_sync(name, path, interface, method, arguments, None, 0, 8000, None)

    def request(self, interface, method, signature, *arguments, wait=10.0, **options):
        """One portal request. Its answer arrives as a signal, after the operator if need be."""

        self.count += 1
        token, answers = f"vi{self.count}", []
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        where = f"{PATH}/request/{sender}/{token}"
        heard = self.bus.signal_subscribe(
            PORTAL,
            "org.freedesktop.portal.Request",
            "Response",
            where,
            None,
            0,
            lambda *signal: answers.append(signal[5].unpack()),
        )
        options["handle_token"] = GLib.Variant("s", token)
        self.call(interface, method, GLib.Variant(signature, (*arguments, options)))
        end = time.monotonic() + wait
        while not answers and time.monotonic() < end:
            self.spin(0.02)
        self.bus.signal_unsubscribe(heard)
        if not answers or answers[0][0] != 0:
            raise Stopped("refused")
        return answers[0][1]

    def start(self, app, wait):
        self.app = app
        made = self.request(
            REMOTE, "CreateSession", "(a{sv})", session_handle_token=GLib.Variant("s", "vi")
        )
        self.handle = made["session_handle"]
        self.bus.signal_subscribe(
            PORTAL,
            "org.freedesktop.portal.Session",
            "Closed",
            self.handle,
            None,
            0,
            lambda *_: setattr(self, "closed", True),
        )
        number = GLib.Variant("u", KEYBOARD_AND_POINTER)
        self.request(REMOTE, "SelectDevices", "(oa{sv})", self.handle, types=number)
        kind, one = GLib.Variant("u", WINDOW), GLib.Variant("b", False)
        self.request(CAST, "SelectSources", "(oa{sv})", self.handle, types=kind, multiple=one)
        given = self.request(REMOTE, "Start", "(osa{sv})", self.handle, "", wait=wait)
        self.node, about = given["streams"][0]
        self.size = about["size"]
        reply, files = self.bus.call_with_unix_fd_list_sync(
            PORTAL,
            PATH,
            CAST,
            "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.handle, {})),
            None,
            0,
            5000,
            None,
            None,
        )
        source = f"pipewiresrc fd={files.get(reply.unpack()[0])} path={self.node} always-copy=true"
        self.pipe = Gst.parse_launch(
            f"{source} ! videoconvert ! video/x-raw,format=RGB ! "
            "appsink name=sink max-buffers=1 drop=true sync=false"
        )
        self.pipe.set_state(Gst.State.PLAYING)
        self.sink = self.pipe.get_by_name("sink")
        control = given.get("devices", 0) == KEYBOARD_AND_POINTER
        if control:
            # The first event of each new device is accepted and lost. Lose harmless ones.
            middle = (self.size[0] / 2, self.size[1] / 2)
            for step in range(2):
                self.motion(middle[0] + step, middle[1])
            self.press(SHIFT)
        return {"control": control, "size": list(self.size)}

    def close(self):
        if self.handle and not self.closed:
            self.call("org.freedesktop.portal.Session", "Close", None, self.handle)
        if self.pipe:
            self.pipe.set_state(Gst.State.NULL)

    # --- input -------------------------------------------------------------------------

    def takeover(self):
        """Whether anyone but us used a mouse or keyboard since our last input."""

        if self.sent is None:
            return False
        ours = (time.monotonic() - self.sent) * 1000
        path = "/org/gnome/Mutter/IdleMonitor/Core"
        return self.call(IDLE, "GetIdletime", None, path, IDLE).unpack()[0] + IDLE_MARGIN_MS < ours

    def notify(self, method, signature, *arguments):
        self.spin(0)
        if self.closed:
            raise Stopped("revoked")
        if self.takeover():
            raise Stopped("takeover")
        try:
            self.call(REMOTE, method, GLib.Variant(signature, (self.handle, {}, *arguments)))
        except GLib.Error as exc:
            raise Stopped("revoked") from exc
        self.sent = time.monotonic()

    def motion(self, x, y):
        self.notify("NotifyPointerMotionAbsolute", "(oa{sv}udd)", self.node, x, y)
        self.spin(0.05)

    def press(self, *keys):
        down = []
        try:
            for key in keys:
                self.notify("NotifyKeyboardKeysym", "(oa{sv}iu)", key, 1)
                down.append(key)
        finally:
            # Always let go, even if the operator stepped in: a held key would change their typing.
            for key in reversed(down):
                arguments = GLib.Variant("(oa{sv}iu)", (self.handle, {}, key, 0))
                try:
                    self.call(REMOTE, "NotifyKeyboardKeysym", arguments)
                    self.sent = time.monotonic()
                except GLib.Error:
                    pass  # The sharing ended, which lets go of everything.

    def act(self, request):
        kind = request["kind"]
        if kind == "click":
            self.motion(*request["point"])
            self.notify("NotifyPointerButton", "(oa{sv}iu)", 272, 1)
            self.notify("NotifyPointerButton", "(oa{sv}iu)", 272, 0)
        elif kind == "clear":
            self.press(CONTROL, KEYS["End"])
            self.press(CONTROL, SHIFT, KEYS["Home"])
        elif kind == "text":
            for letter in request["text"]:
                code = ord(letter)
                known = KEYS["Return"] if letter == "\n" else code
                self.press(known if code < 256 else 0x1000000 + code)
        elif kind == "key":
            self.press(*CHORDS.get(request["key"], (KEYS.get(request["key"]),)))
        elif kind == "scroll":
            for _ in range(request["amount"]):
                step = -1 if request["direction"] == "up" else 1
                self.notify("NotifyPointerAxisDiscrete", "(oa{sv}ui)", 0, step)
        return {}

    # --- reading -----------------------------------------------------------------------

    def picture(self):
        """The newest frame. A window that does not change sends none, so the last one is kept."""

        wait = 200 if self.frame is not None else 5000
        while (sample := self.sink.emit("try-pull-sample", wait * Gst.MSECOND)) is not None:
            shape = sample.get_caps().get_structure(0)
            width, height = shape.get_value("width"), shape.get_value("height")
            _, data = sample.get_buffer().map(Gst.MapFlags.READ)
            row = (width * 3 + 3) // 4 * 4
            self.frame = Image.frombytes(
                "RGB", (width, height), bytes(data.data), "raw", "RGB", row
            )
            sample.get_buffer().unmap(data)
            wait = 0
        if self.frame is None:
            raise Stopped("no_picture")
        return self.frame

    def top(self):
        """The accessible window of the named application, if there is exactly one."""

        desktop, found = Atspi.get_desktop(0), []
        desktop.clear_cache()
        for number in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(number)
            if app is None or app.get_name() != self.app:
                continue
            app.clear_cache()
            found += [app.get_child_at_index(index) for index in range(app.get_child_count())]
        return found[0] if len(found) == 1 else None

    def see(self):
        self.spin(0)
        if self.closed:
            raise Stopped("revoked")
        picture = self.picture()
        scale = picture.width / self.size[0]  # Not the display scale: 2 on a display at 150%.
        box = picture.getbbox()
        if box is None:
            raise Stopped("no_picture")
        left, top, right, bottom = (value / scale for value in box)
        window = self.top()
        nodes, active = [], False
        if window is not None:
            outer = window.get_extents(Atspi.CoordType.WINDOW)
            active = window.get_state_set().contains(Atspi.StateType.ACTIVE)
            # The portal does not say which window was picked. Another size means another window.
            wide, high = abs(outer.width - (right - left)), abs(outer.height - (bottom - top))
            if max(wide, high) <= 3:
                origin = (left - outer.x, top - outer.y)
                self.walk(window, origin, (left, top, right, bottom), "0", nodes)
        out = io.BytesIO()
        picture.save(out, "PNG", compress_level=1)
        return {
            "bounds": [round(left), round(top), round(right - left), round(bottom - top)],
            "matched": bool(nodes),
            "active": active,
            "nodes": nodes,
            "image": base64.b64encode(out.getvalue()).decode(),
        }

    def walk(self, node, origin, edge, path, rows):
        states = node.get_state_set()
        if len(rows) >= MAX_NODES or not states.contains(Atspi.StateType.SHOWING):
            return
        role, label = ROLES.get(node.get_role_name()), (node.get_name() or "").strip()
        if role and not (role == "text" and not label):
            box = node.get_extents(Atspi.CoordType.WINDOW)
            x, y = box.x + origin[0], box.y + origin[1]
            middle = (x + box.width / 2, y + box.height / 2)
            inside = edge[0] <= middle[0] < edge[2] and edge[1] <= middle[1] < edge[3]
            usable = box.width > 1 and box.height > 1 and inside
            value = None
            content = node.get_text_iface() if role == "textbox" else None
            if content is not None:
                count = min(Atspi.Text.get_character_count(content), 500)
                value = Atspi.Text.get_text(content, 0, count)
            rows.append(
                {
                    "id": path,
                    "role": role,
                    "label": label or (node.get_description() or "").strip(),
                    "value": value,
                    "bounds": [round(x), round(y), box.width, box.height] if usable else None,
                    "enabled": states.contains(Atspi.StateType.SENSITIVE),
                    "focused": states.contains(Atspi.StateType.FOCUSED),
                }
            )
        for index in range(min(node.get_child_count(), 100)):
            child = node.get_child_at_index(index)
            if child is not None:
                self.walk(child, origin, edge, f"{path}.{index}", rows)


def main():
    shared = Shared()
    for line in sys.stdin:
        request = json.loads(line)
        status, data = "ok", {}
        try:
            if request["do"] == "start":
                data = shared.start(request["app"], request["wait"])
            elif request["do"] == "see":
                data = shared.see()
            elif request["do"] == "takeover":
                shared.spin(0)
                data = {"used": shared.closed or shared.takeover()}
                if data["used"]:
                    shared.sent = time.monotonic()
            else:
                data = shared.act(request)
        except Stopped as exc:
            status = str(exc)
        except GLib.Error:
            status = "failed"
        body = json.dumps(data).encode()
        sys.stdout.buffer.write(f"{status} {len(body)}\n".encode() + body)
        sys.stdout.buffer.flush()
    shared.close()


main()
