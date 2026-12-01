#!/bin/sh
# Starts MWB in the background through its watchdog (mwb/watchdog.py), which starts it again if it crashes.
# It lives in the tray (the XFCE panel); a second start does nothing. Linux counterpart of "Start MWB.cmd".
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
  PY=.venv/bin/python
else
  echo "MWB's environment is missing: run tools/setup_linux.sh first (see README.md, \"Linux\")." >&2
  exit 1
fi
if [ "$XDG_SESSION_TYPE" = "wayland" ]; then
  echo "MWB needs an X11 session (XFCE is one): Wayland doesn't let apps read keys or paste for you." >&2
  exit 1
fi
nohup setsid "$PY" -m mwb.watchdog >/dev/null 2>&1 &
