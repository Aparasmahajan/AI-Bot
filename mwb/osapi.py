"""The operating system, for the rest of MWB: winapi.py on Windows, linuxapi.py on Linux (an X11 session).
Both offer the same names: key state, shortcuts, the clipboard, the window in front, memory, child processes,
the Recycle Bin or Trash, and opening files."""
import sys

IS_WINDOWS = sys.platform == 'win32'

if IS_WINDOWS:
    from mwb.winapi import *            # noqa: F401,F403
    from mwb.winapi import user32       # noqa: F401
else:
    from mwb.linuxapi import *          # noqa: F401,F403
