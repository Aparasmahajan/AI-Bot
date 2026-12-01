"""Pasting on Linux (mwb/insert.py) into a small test window of its own, never into your apps. It opens for about two
seconds and is skipped when the window manager won't bring it to the front (for example over a full-screen window).
Keys are sent only after X confirms the test window is the active one. Don't run it while you're typing.

Checks: the text arrives with Ctrl+V; your clipboard comes back afterwards; typing (xdotool) works too."""
import os, sys, time, unittest

if sys.platform == 'win32':
    raise unittest.SkipTest('Linux only; Windows has test_paste.py')

from mwb import insert, linuxapi                                       # noqa: E402

TEXT = 'MWB paste check: héllo, नमस्ते ✓'


@unittest.skipUnless(os.environ.get('DISPLAY') and linuxapi.x11 and linuxapi.xtst, 'needs an X11 session')
class PasteWindow(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.root = tk.Tk()
        self.root.title('MWB paste test')
        self.root.geometry('420x120+200+200')
        self.root.attributes('-topmost', True)
        self.box = tk.Text(self.root)
        self.box.pack(fill='both', expand=True)
        self.root.update()
        self.root.focus_force()
        self.box.focus_set()
        self.wrapper = None
        end = time.monotonic() + 2.0
        while time.monotonic() < end and not self._ours():
            self.root.update()
            time.sleep(0.05)
        if not self._ours():
            self.root.destroy()
            self.skipTest('the test window could not come to the front')

    def _ours(self):
        """Is the active window this test's own? X names Tk's wrapper, the parent of winfo_id(); wm_frame() is the
        window manager's border around it, and Tk sets no _NET_WM_PID."""
        if self.wrapper is None:
            import ctypes
            x11, d = linuxapi.x11, linuxapi.open_display()
            root, parent, kids, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
            x11.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_void_p] * 4
            if x11.XQueryTree(d, self.root.winfo_id(), ctypes.byref(root), ctypes.byref(parent), ctypes.byref(kids),
                              ctypes.byref(n)):
                if kids:
                    x11.XFree(kids)
                self.wrapper = parent.value
        return bool(self.wrapper) and linuxapi.active_window() == self.wrapper

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def _pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def _run(self, fn):
        import threading
        t = threading.Thread(target=fn)
        t.start()
        while t.is_alive():
            self.root.update()
            time.sleep(0.01)
        self._pump(0.3)

    def test_paste_and_clipboard_back(self):
        saved = linuxapi.clipboard_get()
        self.assertTrue(self._ours())                            # never send keys anywhere else
        out = {}
        self._run(lambda: out.setdefault('how', insert.insert(TEXT, restore_ms=400, app='python3')))
        self.assertEqual(out['how'], 'paste')
        self.assertEqual(self.box.get('1.0', 'end-1c'), TEXT)
        if saved is not None:
            self.assertEqual(linuxapi.clipboard_get(), saved)

    def test_typing(self):
        self.assertTrue(self._ours())
        out = {}
        self._run(lambda: out.setdefault('how', insert.insert('typed text', type_instead=['python3'],
                                                              app='python3')))
        self.assertEqual(out['how'], 'type')
        self.assertEqual(self.box.get('1.0', 'end-1c'), 'typed text')


if __name__ == '__main__':
    unittest.main()
