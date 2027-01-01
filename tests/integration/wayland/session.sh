#!/bin/sh
# A GNOME session without a screen. VI_SIZE and VI_SCALE choose its display.
set -eu
mkdir -p "$XDG_RUNTIME_DIR" "$HOME" /run/dbus /tmp/.X11-unix
chmod 700 "$XDG_RUNTIME_DIR"
dbus-daemon --session --address=unix:path=/run/dbus/system_bus_socket --fork
dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --fork
python3 -m dbusmock --system --template logind >/dev/null 2>&1 &
until gdbus call --system -d org.freedesktop.login1 -o /org/freedesktop/login1 \
    -m org.freedesktop.DBus.Mock.AddSession c1 seat0 0 root true >/dev/null 2>&1; do sleep 0.1; done
pipewire >/dev/null 2>&1 &
sleep 0.3
wireplumber >/dev/null 2>&1 &
XDG_SESSION_ID=c1 WAYLAND_DISPLAY='' gnome-shell --headless --wayland --no-x11 \
    --virtual-monitor "$VI_SIZE" ${VI_SECOND:+--virtual-monitor "$VI_SECOND"} >/tmp/shell.log 2>&1 &
until gdctl show >/dev/null 2>&1; do sleep 0.2; done
sleep 2
/usr/libexec/xdg-desktop-portal-gnome >/dev/null 2>&1 &
sleep 1
/usr/libexec/xdg-desktop-portal >/dev/null 2>&1 &
sleep 1
[ "$VI_SCALE" = 1 ] || gdctl set --logical-monitor --primary --monitor Meta-0 --scale "$VI_SCALE"
gdbus call --session -d org.a11y.Bus -o /org/a11y/bus -m org.freedesktop.DBus.Properties.Set \
    org.a11y.Status IsEnabled '<true>' >/dev/null
GDK_BACKEND=wayland python3 /w/apps/host_form.py 4 Form >/dev/null 2>&1 &
until [ -s /tmp/vi-journal-Form.json ]; do sleep 0.1; done
sleep 1
touch /tmp/ready
exec sleep infinity
