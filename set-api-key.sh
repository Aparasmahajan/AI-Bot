#!/bin/sh
# Opens the window that checks your Groq key and keeps it in the desktop keyring (never in a file).
# Linux counterpart of "Set API key.cmd"; the tray menu opens the same window.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || { echo "Run tools/setup_linux.sh first." >&2; exit 1; }
exec .venv/bin/python -m mwb.ui.api_key
