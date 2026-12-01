"""The selected text in any app (design §9.2, §9.4, §9.5): wait until the shortcut's keys are up, press Ctrl+C,
read the clipboard, and put your own clipboard back. Nothing is selected: ''."""
import time

from mwb import osapi


def copy_selection(timeout=0.8):
    app = osapi.foreground_app()[1]
    if not osapi.wait_keys_up(timeout=5.0):
        return ''
    saved = osapi.clipboard_get()
    before = osapi.clipboard_seq()
    osapi.send_copy(app)                            # Ctrl+C; Ctrl+Shift+C in a Linux terminal
    end = time.monotonic() + timeout
    while osapi.clipboard_seq() == before and time.monotonic() < end:
        time.sleep(0.02)
    if osapi.clipboard_seq() == before:
        return ''                                   # nothing was selected, so nothing was copied
    text = osapi.clipboard_get() or ''
    if saved is not None:
        osapi.clipboard_set(saved)
    return text
