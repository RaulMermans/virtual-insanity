#!/bin/sh
set -eu
export DISPLAY=:99
export HOME=/home/viworker
export XDG_RUNTIME_DIR=/tmp/runtime
mkdir -p /tmp/.X11-unix /tmp/runtime /home/viworker
Xvfb :99 -screen 0 1024x768x24 -nolisten tcp -ac >/tmp/xvfb.log 2>&1 &
sleep 0.4
openbox >/tmp/openbox.log 2>&1 &
sleep 0.2
OLDIFS=$IFS
IFS=,
for app in ${VI_APPS:-fixture}; do
  case "$app" in
    fixture) python3 /opt/vi/fixture.py >/tmp/fixture.log 2>&1 & ;;
    editor) python3 /opt/vi/editor.py >/tmp/editor.log 2>&1 & ;;
    galculator) galculator >/tmp/galculator.log 2>&1 & ;;
    mousepad) mousepad >/tmp/mousepad.log 2>&1 & ;;
  esac
done
IFS=$OLDIFS
exec sleep infinity
