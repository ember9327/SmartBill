#!/bin/sh
# Runs the Tkinter app on a virtual screen and shares it in the browser
set -e
: "${VNC_PASSWORD:?Set VNC_PASSWORD}"
export DISPLAY=:99
Xvfb :99 -screen 0 1366x768x24 -nolisten tcp &
sleep 3
openbox &
x11vnc -storepasswd "$VNC_PASSWORD" /tmp/vncpass
x11vnc -display :99 -rfbauth /tmp/vncpass -rfbport 5900 -localhost -forever -shared -quiet -bg
(while true; do python main.py || true; sleep 3; done) &
exec websockify --web /usr/share/novnc "${PORT:-10000}" localhost:5900
