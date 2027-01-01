"""Plays the operator inside the test container: clicks in GNOME's dialog and uses the mouse.

It uses the throwaway compositor's own input interface, which the driver never does.

    stand_in.py share | view | cancel | stop | touch
"""

import os
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, Gio, GLib  # noqa: E402

REMOTE, CAST = "org.gnome.Mutter.RemoteDesktop", "org.gnome.Mutter.ScreenCast"
SCALE = float(os.environ["VI_SCALE"])
ORIGIN = (317, 172)  # Where GNOME centers its dialog on a display of 1280x800 units.
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(name, method, arguments, path, interface=None):
    return bus.call_sync(
        name, path, interface or name, method, arguments, None, 0, 8000, None
    ).unpack()


def rest(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


class Hand:
    def __init__(self):
        root = "/org/gnome/Mutter/"
        self.path = call(REMOTE, "CreateSession", None, root + "RemoteDesktop")[0]
        about = GLib.Variant("(ss)", (REMOTE + ".Session", "SessionId"))
        number = call(REMOTE, "Get", about, self.path, "org.freedesktop.DBus.Properties")[0]
        options = {"remote-desktop-session-id": GLib.Variant("s", number)}
        cast = call(CAST, "CreateSession", GLib.Variant("(a{sv})", (options,)), root + "ScreenCast")
        name = "org.gnome.Mutter.DisplayConfig"
        monitor = call(name, "GetCurrentState", None, root + "DisplayConfig")[1][0][0][0]
        record = GLib.Variant("(sa{sv})", (monitor, {}))
        self.stream = call(CAST, "RecordMonitor", record, cast[0], CAST + ".Session")[0]
        self.send("Start")
        rest(0.5)
        for step in range(6):  # The first events of a new device are lost.
            self.move(700 + 20 * step, 520)

    def send(self, method, signature=None, *arguments):
        body = None if signature is None else GLib.Variant(signature, arguments)
        call(REMOTE, method, body, self.path, REMOTE + ".Session")

    def move(self, x, y):
        self.send("NotifyPointerMotionAbsolute", "(sdd)", self.stream, x * SCALE, y * SCALE)
        rest(0.1)

    def click(self, x, y):
        self.move(x, y)
        for down in (True, False):
            self.send("NotifyPointerButton", "(ib)", 272, down)
            rest(0.05)
        rest(0.3)


def dialog(name, role):
    """A control of the consent dialog, or None."""

    def walk(node, depth=0):
        if node is None or depth > 25:
            return None
        if node.get_name() == name and node.get_role_name() == role:
            return node
        for index in range(node.get_child_count()):
            found = walk(node.get_child_at_index(index), depth + 1)
            if found is not None:
                return found
        return None

    desktop = Atspi.get_desktop(0)
    desktop.clear_cache()
    for number in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(number)
        if app is not None and "portal" in (app.get_name() or "").lower():
            app.clear_cache()
            try:
                if (found := walk(app)) is not None:
                    return found
            except GLib.Error:
                pass
    return None


def press(hand, name, role, done, x=None):
    for _ in range(10):
        node = dialog(name, role)
        if done(node):
            return
        if node is not None:
            box = node.get_extents(Atspi.CoordType.WINDOW)
            middle = ORIGIN[0] + box.x + box.width / 2
            hand.click(x or middle, ORIGIN[1] + box.y + box.height / 2)
        rest(0.3)
    sys.exit(f"the dialog did not react to {name}")


def has(node, *states):
    return node is not None and any(node.get_state_set().contains(state) for state in states)


what = sys.argv[1]
hand = Hand()
state = Atspi.StateType
if what in {"share", "view"}:
    press(hand, "Form", "list item", lambda _: has(dialog("Share", "button"), state.SENSITIVE))
    if what == "share":
        switch = "Allow Remote Interaction"
        press(hand, switch, "switch", lambda node: has(node, state.CHECKED, state.PRESSED), 896)
    press(hand, "Share", "button", lambda node: node is None)
elif what == "cancel":
    while dialog("Cancel", "button") is None:
        rest(0.1)
    press(hand, "Cancel", "button", lambda node: node is None)
elif what == "stop":
    hand.click(1200, 16)  # The sharing indicator in the top bar.
elif what == "touch":
    hand.move(800, 600)
hand.send("Stop")
