"""The Linux (X11) counterparts of winapi.py, with the same names, through ctypes and a few standard tools: Xlib for
key state and the windows, XTest for key presses, XFixes for the clipboard's change count, xclip for the clipboard
itself, xdotool for typing text, gio for the Trash. No keyboard hook here either: MWB reads the state of a few keys
(XQueryKeymap) and grabs only its own shortcuts (XGrabKey), so it never sees what you type.

X11 only: under Wayland the same calls are refused by design. Use an X11 session (XFCE is one)."""
import ctypes, fcntl, logging, os, re, shutil, signal, subprocess, threading, time, weakref
from pathlib import Path

log = logging.getLogger('mwb.linux')

# The same virtual-key numbers as Windows, so the rest of MWB (and its settings) doesn't change.
VK_SHIFT, VK_CONTROL, VK_MENU, VK_CAPITAL, VK_ESCAPE, VK_SPACE = 0x10, 0x11, 0x12, 0x14, 0x1B, 0x20
VK_LWIN, VK_RWIN, VK_TAB, VK_V, VK_RETURN = 0x5B, 0x5C, 0x09, 0x56, 0x0D
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
CAPS_TOGGLES_ON_PRESS = False   # X turns Caps Lock on at key-down but off only at key-up: read it while the key is up

_KEYSYMS = {VK_SHIFT: ('Shift_L', 'Shift_R'), VK_CONTROL: ('Control_L', 'Control_R'),
            VK_MENU: ('Alt_L', 'Alt_R', 'Meta_L', 'Meta_R'), VK_CAPITAL: ('Caps_Lock',), VK_ESCAPE: ('Escape',),
            VK_SPACE: ('space',), VK_LWIN: ('Super_L',), VK_RWIN: ('Super_R',), VK_TAB: ('Tab',),
            VK_RETURN: ('Return',)}
_XMOD = {MOD_ALT: 0x8, MOD_CONTROL: 0x4, MOD_SHIFT: 0x1, MOD_WIN: 0x40}    # Mod1, Control, Shift, Mod4
LOCK_MASK, NUMLOCK_MASK = 0x2, 0x10
KeyPress, KeyRelease = 2, 3

# Terminals paste with Ctrl+Shift+V and copy with Ctrl+Shift+C: Ctrl+C there would stop the running program.
TERMINALS = {'xfce4-terminal', 'gnome-terminal-server', 'gnome-terminal', 'konsole', 'qterminal', 'xterm', 'uxterm',
             'kitty', 'alacritty', 'terminator', 'tilix', 'wezterm-gui', 'foot', 'urxvt', 'lxterminal', 'mate-terminal',
             'terminology', 'sakura', 'guake', 'tilda', 'st', 'ptyxis', 'kgx', 'ghostty'}

c_void_p, c_ulong, c_long, c_int, c_uint = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long, ctypes.c_int, ctypes.c_uint


def _lib(name):
    try:
        return ctypes.CDLL(name)
    except OSError:
        return None


x11 = _lib('libX11.so.6')
xtst = _lib('libXtst.so.6')
xfixes = _lib('libXfixes.so.3')
xss = _lib('libXss.so.1')
xinerama = _lib('libXinerama.so.1')


class XKeyEvent(ctypes.Structure):
    _fields_ = [('type', c_int), ('serial', c_ulong), ('send_event', c_int), ('display', c_void_p),
                ('window', c_ulong), ('root', c_ulong), ('subwindow', c_ulong), ('time', c_ulong), ('x', c_int),
                ('y', c_int), ('x_root', c_int), ('y_root', c_int), ('state', c_uint), ('keycode', c_uint),
                ('same_screen', c_int)]


class XEvent(ctypes.Union):
    _fields_ = [('type', c_int), ('xkey', XKeyEvent), ('pad', c_long * 24)]


class XErrorEvent(ctypes.Structure):
    _fields_ = [('type', c_int), ('display', c_void_p), ('resourceid', c_ulong), ('serial', c_ulong),
                ('error_code', ctypes.c_ubyte), ('request_code', ctypes.c_ubyte), ('minor_code', ctypes.c_ubyte)]


class XkbStateRec(ctypes.Structure):
    _fields_ = [('group', ctypes.c_ubyte), ('locked_group', ctypes.c_ubyte), ('base_group', ctypes.c_ushort),
                ('latched_group', ctypes.c_ushort), ('mods', ctypes.c_ubyte), ('base_mods', ctypes.c_ubyte),
                ('latched_mods', ctypes.c_ubyte), ('locked_mods', ctypes.c_ubyte), ('compat_state', ctypes.c_ubyte),
                ('grab_mods', ctypes.c_ubyte), ('compat_grab_mods', ctypes.c_ubyte), ('lookup_mods', ctypes.c_ubyte),
                ('compat_lookup_mods', ctypes.c_ubyte), ('ptr_buttons', ctypes.c_ushort)]


class XScreenSaverInfo(ctypes.Structure):
    _fields_ = [('window', c_ulong), ('state', c_int), ('kind', c_int), ('til_or_since', c_ulong),
                ('idle', c_ulong), ('eventMask', c_ulong)]


class XineramaScreenInfo(ctypes.Structure):
    _fields_ = [('screen_number', c_int), ('x_org', ctypes.c_short), ('y_org', ctypes.c_short),
                ('width', ctypes.c_short), ('height', ctypes.c_short)]


ERROR_HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, ctypes.POINTER(XErrorEvent))

if x11:
    x11.XOpenDisplay.restype = c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = c_ulong
    x11.XDefaultRootWindow.argtypes = [c_void_p]
    x11.XInternAtom.restype = c_ulong
    x11.XInternAtom.argtypes = [c_void_p, ctypes.c_char_p, c_int]
    x11.XGetWindowProperty.argtypes = [c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong,
                                       ctypes.POINTER(c_ulong), ctypes.POINTER(c_int), ctypes.POINTER(c_ulong),
                                       ctypes.POINTER(c_ulong), ctypes.POINTER(c_void_p)]
    x11.XFree.argtypes = [c_void_p]
    x11.XQueryKeymap.argtypes = [c_void_p, ctypes.c_char * 32]
    x11.XStringToKeysym.restype = c_ulong
    x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
    x11.XKeysymToKeycode.restype = ctypes.c_ubyte
    x11.XKeysymToKeycode.argtypes = [c_void_p, c_ulong]
    x11.XFlush.argtypes = [c_void_p]
    x11.XSync.argtypes = [c_void_p, c_int]
    x11.XPending.argtypes = [c_void_p]
    x11.XNextEvent.argtypes = [c_void_p, c_void_p]           # any event union: the indicator has its own
    x11.XGrabKey.argtypes = [c_void_p, c_int, c_uint, c_ulong, c_int, c_int, c_int]
    x11.XUngrabKey.argtypes = [c_void_p, c_int, c_uint, c_ulong]
    x11.XSetErrorHandler.restype = c_void_p
    x11.XSetErrorHandler.argtypes = [c_void_p]
    x11.XkbGetState.argtypes = [c_void_p, c_uint, ctypes.POINTER(XkbStateRec)]
    x11.XkbSetDetectableAutoRepeat.argtypes = [c_void_p, c_int, c_void_p]
    x11.XGetSelectionOwner.restype = c_ulong
    x11.XGetSelectionOwner.argtypes = [c_void_p, c_ulong]
    x11.XTranslateCoordinates.argtypes = [c_void_p, c_ulong, c_ulong, c_int, c_int, ctypes.POINTER(c_int),
                                          ctypes.POINTER(c_int), ctypes.POINTER(c_ulong)]
    x11.XGetGeometry.argtypes = [c_void_p, c_ulong, ctypes.POINTER(c_ulong), ctypes.POINTER(c_int),
                                 ctypes.POINTER(c_int), ctypes.POINTER(c_uint), ctypes.POINTER(c_uint),
                                 ctypes.POINTER(c_uint), ctypes.POINTER(c_uint)]
    x11.XResourceManagerString.restype = ctypes.c_char_p
    x11.XResourceManagerString.argtypes = [c_void_p]
    x11.XDisplayWidth.argtypes = x11.XDisplayHeight.argtypes = [c_void_p, c_int]
    x11.XDefaultScreen.argtypes = [c_void_p]
if xtst:
    xtst.XTestFakeKeyEvent.argtypes = [c_void_p, c_uint, c_int, c_ulong]
if xfixes:
    xfixes.XFixesQueryExtension.argtypes = [c_void_p, ctypes.POINTER(c_int), ctypes.POINTER(c_int)]
    xfixes.XFixesSelectSelectionInput.argtypes = [c_void_p, c_ulong, c_ulong, c_ulong]
if xss:
    xss.XScreenSaverQueryInfo.argtypes = [c_void_p, c_ulong, ctypes.POINTER(XScreenSaverInfo)]
if xinerama:
    xinerama.XineramaIsActive.argtypes = [c_void_p]
    xinerama.XineramaQueryScreens.restype = ctypes.POINTER(XineramaScreenInfo)
    xinerama.XineramaQueryScreens.argtypes = [c_void_p, ctypes.POINTER(c_int)]


def init_threads():
    """Call first thing in the core, before any window opens: Tk, GTK and MWB's own calls share Xlib."""
    if x11:
        x11.XInitThreads()


def open_display():
    if not x11:
        raise OSError('libX11 is not installed')
    if not os.environ.get('DISPLAY'):
        raise OSError('no X display: MWB on Linux needs an X11 session')
    d = x11.XOpenDisplay(None)
    if not d:
        raise OSError('the X display could not be opened')
    return d


# One connection for queries from any thread (key state, windows, the clipboard's change count), under a lock.
_qlock = threading.RLock()
_q = None
_atoms = {}
_keycodes = {}


def _disp():
    global _q
    if _q is None:
        _q = open_display()
    return _q


def atom(name, d=None):
    d = d or _disp()
    key = (d, name)
    if key not in _atoms:
        _atoms[key] = x11.XInternAtom(d, name.encode(), False)
    return _atoms[key]


def get_property(win, name, d=None, kind=0):
    """(bytes, format, items) of a window property, or None. format 32 comes as C longs, as Xlib returns it."""
    d = d or _disp()
    t, fmt, n, after, data = c_ulong(), c_int(), c_ulong(), c_ulong(), c_void_p()
    if x11.XGetWindowProperty(d, win, atom(name, d), 0, 1 << 16, False, kind, ctypes.byref(t), ctypes.byref(fmt),
                              ctypes.byref(n), ctypes.byref(after), ctypes.byref(data)) != 0 or not data.value:
        return None
    try:
        size = {8: 1, 16: ctypes.sizeof(ctypes.c_short), 32: ctypes.sizeof(c_long)}.get(fmt.value, 1)
        return ctypes.string_at(data.value, n.value * size), fmt.value, n.value
    finally:
        x11.XFree(data)


def get_longs(win, name, d=None):
    p = get_property(win, name, d)
    if not p or p[1] != 32:
        return []
    return list((c_ulong * p[2]).from_buffer_copy(p[0]))


def keycodes(vk, d=None):
    d = d or _disp()
    key = (d, vk)
    if key not in _keycodes:
        names = _KEYSYMS.get(vk) or ((chr(vk).lower(),) if 0x30 <= vk <= 0x5A else ())
        codes = [x11.XKeysymToKeycode(d, x11.XStringToKeysym(n.encode())) for n in names]
        _keycodes[key] = [c for c in codes if c]
    return _keycodes[key]


# ---- keys ------------------------------------------------------------------------------------------------------

_last_keymap = (-1.0, b'')


def _keymap():
    """All keys' up/down bits. One read serves every check in the same 15 ms tick: each read wakes the X server."""
    global _last_keymap
    with _qlock:
        now = time.monotonic()
        if now - _last_keymap[0] < 0.003:
            return _last_keymap[1]
        keys = (ctypes.c_char * 32)()
        x11.XQueryKeymap(_disp(), keys)
        _last_keymap = (now, keys.raw)
    return keys.raw


def key_state(vk):
    """(down now, pressed since the last check). X has no "pressed since" bit; at a 15 ms check it isn't needed."""
    keys = _keymap()
    return any(keys[c // 8] & (1 << (c % 8)) for c in keycodes(vk)), False


def down(vk):
    return key_state(vk)[0]


def caps_on():
    s = XkbStateRec()
    with _qlock:
        x11.XkbGetState(_disp(), 0x100, ctypes.byref(s))             # XkbUseCoreKbd
    return bool(s.locked_mods & LOCK_MASK)


def modifiers_down():
    keys = _keymap()
    return any(keys[c // 8] & (1 << (c % 8)) for vk in (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN, VK_CAPITAL,
                                                         VK_SPACE) for c in keycodes(vk))


def wait_keys_up(timeout=3.0):
    """Wait until Ctrl, Alt, Shift, Super, Caps Lock and Space are all up, so a paste never arrives as Ctrl+Alt+V."""
    end = time.monotonic() + timeout
    while modifiers_down() and time.monotonic() < end:
        time.sleep(0.015)
    return not modifiers_down()


def send_keys(*strokes):
    """strokes: (vk, up) pairs, sent through XTest in one go."""
    if not xtst:
        raise OSError('libXtst is not installed')
    with _qlock:
        d = _disp()
        for vk, up in strokes:
            codes = keycodes(vk, d)
            if codes:
                xtst.XTestFakeKeyEvent(d, codes[0], not up, 0)
        x11.XFlush(d)
    return len(strokes)


def _combo(app, letter):
    shift = app.lower() in TERMINALS
    keys = [(VK_CONTROL, False)] + ([(VK_SHIFT, False)] if shift else []) + [(letter, False), (letter, True)]
    return keys + ([(VK_SHIFT, True)] if shift else []) + [(VK_CONTROL, True)]


def send_paste(app=''):
    send_keys(*_combo(app, VK_V))


def send_copy(app=''):
    send_keys(*_combo(app, 0x43))


def type_text(text):
    """Type text as key events, for apps that block paste. xdotool handles any character; newlines become Enter.
    The text goes to it on stdin, never on its command line, where other programs could read it."""
    exe = shutil.which('xdotool')
    if not exe:
        log.warning('xdotool is not installed; nothing typed')
        return
    subprocess.run([exe, 'type', '--clearmodifiers', '--delay', '4', '--file', '-'],
                   input=text.replace('\r\n', '\n').encode('utf-8'), stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=60 + len(text) / 50)


# ---- global shortcuts ------------------------------------------------------------------------------------------

class _Grabs:
    """XGrabKey on the root window, on a connection of its own, read by the core's loop (hotkey_events)."""

    def __init__(self):
        self.d = open_display()
        self.root = x11.XDefaultRootWindow(self.d)
        x11.XkbSetDetectableAutoRepeat(self.d, True, None)          # holding a key repeats presses, not releases
        self.grabs = {}             # id -> (keycode, X modifiers)
        self.held = set()           # keycodes down now, so a held shortcut fires once (like MOD_NOREPEAT)
        self.failed = False

    def _variants(self, mods):
        return [mods | extra for extra in (0, LOCK_MASK, NUMLOCK_MASK, LOCK_MASK | NUMLOCK_MASK)]

    def grab(self, hid, mods, vk):
        codes = keycodes(vk, self.d)
        if not codes:
            return False
        xm = 0
        for flag, mask in _XMOD.items():
            if mods & flag:
                xm |= mask
        self.failed = False

        def on_error(d, e):
            self.failed = True              # BadAccess: another program has this shortcut
            return 0
        handler = ERROR_HANDLER(on_error)
        with _qlock:
            old = x11.XSetErrorHandler(ctypes.cast(handler, c_void_p))
            try:
                for m in self._variants(xm):
                    x11.XGrabKey(self.d, codes[0], m, self.root, False, 1, 1)      # GrabModeAsync
                x11.XSync(self.d, False)
            finally:
                x11.XSetErrorHandler(old)
        if self.failed:
            for m in self._variants(xm):
                x11.XUngrabKey(self.d, codes[0], m, self.root)
            x11.XSync(self.d, False)
            return False
        self.grabs[hid] = (codes[0], xm)
        return True

    def ungrab(self, hid):
        g = self.grabs.pop(hid, None)
        if g:
            for m in self._variants(g[1]):
                x11.XUngrabKey(self.d, g[0], m, self.root)
            x11.XFlush(self.d)

    def events(self):
        out = []
        ev = XEvent()
        while x11.XPending(self.d):
            x11.XNextEvent(self.d, ctypes.byref(ev))
            k = ev.xkey
            if ev.type == KeyRelease:
                self.held.discard(k.keycode)
            elif ev.type == KeyPress:
                if k.keycode in self.held:
                    continue
                self.held.add(k.keycode)
                state = k.state & 0xFF & ~(LOCK_MASK | NUMLOCK_MASK)
                out += [hid for hid, (kc, xm) in self.grabs.items() if kc == k.keycode and xm == state]
        return out


_grabs = None


def register_hotkey(hid, mods, vk):
    global _grabs
    try:
        _grabs = _grabs or _Grabs()
    except OSError as e:
        log.warning('shortcuts unavailable: %s', e)
        return False
    return _grabs.grab(hid, mods, vk)


def unregister_hotkey(hid):
    if _grabs:
        _grabs.ungrab(hid)


def hotkey_events():
    """The ids of the shortcuts pressed since the last call. The core calls this every tick."""
    return _grabs.events() if _grabs else []


# ---- clipboard -------------------------------------------------------------------------------------------------

_TEXT = ('UTF8_STRING', 'text/plain;charset=utf-8', 'STRING', 'TEXT', 'text/plain')
_seq = {'n': 0, 'base': None}


def _xclip(*args, data=None, timeout=2):
    exe = shutil.which('xclip')
    if not exe:
        return None
    try:
        if data is not None:            # xclip stays behind to serve the text: its own session, so it outlives MWB
            return subprocess.run([exe, '-selection', 'clipboard', *args], input=data, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=timeout, start_new_session=True)
        return subprocess.run([exe, '-selection', 'clipboard', *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def clipboard_get():
    """The clipboard's text; '' when empty; None when it holds something else (an image, files) or can't be read."""
    t = _xclip('-o', '-t', 'TARGETS')
    if t is None:
        return None
    if t.returncode != 0:
        return ''                                   # nobody owns the clipboard: empty
    targets = t.stdout.decode('utf-8', 'replace').split()
    kind = next((k for k in _TEXT if k in targets), None)
    if kind is None:
        return None if targets else ''
    r = _xclip('-o', '-t', kind)
    if r is None or r.returncode != 0:
        return None
    return r.stdout.decode('utf-8' if kind != 'STRING' else 'latin-1', 'replace')


def clipboard_set(text, private=False):
    """Put text on the clipboard. Waits until X has seen the new owner, so clipboard_seq() already counts it.
    private has no X equivalent: a clipboard manager, if you run one, may keep the text."""
    before = clipboard_seq()
    r = _xclip('-i', data=(text or '').encode('utf-8'))
    if r is None or r.returncode != 0:
        return False
    end = time.monotonic() + 0.5
    while clipboard_seq() == before and time.monotonic() < end:
        time.sleep(0.01)
    return True


def clipboard_seq():
    """A number that changes whenever any program takes the clipboard (XFixes), like Windows' sequence number."""
    if not xfixes:
        return 0
    with _qlock:
        d = _disp()
        if _seq['base'] is None:
            ev_base, err_base = c_int(), c_int()
            if not xfixes.XFixesQueryExtension(d, ctypes.byref(ev_base), ctypes.byref(err_base)):
                _seq['base'] = -1
                return 0
            _seq['base'] = ev_base.value
            xfixes.XFixesSelectSelectionInput(d, x11.XDefaultRootWindow(d), atom('CLIPBOARD', d), 1)
            x11.XSync(d, False)
        if _seq['base'] < 0:
            return 0
        x11.XSync(d, False)
        ev = XEvent()
        while x11.XPending(d):
            x11.XNextEvent(d, ctypes.byref(ev))
            if ev.type == _seq['base']:             # XFixesSelectionNotify
                _seq['n'] += 1
        return _seq['n']


# ---- windows and processes -------------------------------------------------------------------------------------

def _pid_name(pid):
    try:
        return os.path.basename(os.readlink(f'/proc/{pid}/exe')).replace(' (deleted)', '')
    except OSError:
        try:
            return Path(f'/proc/{pid}/comm').read_text().strip()
        except OSError:
            return ''


def active_window():
    with _qlock:
        d = _disp()
        w = get_longs(x11.XDefaultRootWindow(d), '_NET_ACTIVE_WINDOW', d)
    return w[0] if w else 0


def window_pid(win):
    with _qlock:
        p = get_longs(win, '_NET_WM_PID') if win else []
    return p[0] if p else 0


def foreground_app():
    """(window, program name such as 'code') of the window in front. The title is not read: it can hold private text."""
    try:
        win = active_window()
    except OSError:
        return 0, ''
    pid = window_pid(win)
    return win, (_pid_name(pid) if pid else '')


def window_title(win):
    if not win:
        return ''
    with _qlock:
        p = get_property(win, '_NET_WM_NAME', kind=atom('UTF8_STRING'))
        if p:
            return p[0].decode('utf-8', 'replace')
        p = get_property(win, 'WM_NAME')
    return p[0].decode('latin-1', 'replace') if p else ''


def window_titles(exe_names):
    """Titles of the windows of every process with one of these program names."""
    wanted = {e.lower() for e in exe_names}
    titles, names = [], {}
    try:
        with _qlock:
            wins = get_longs(x11.XDefaultRootWindow(_disp()), '_NET_CLIENT_LIST')
    except OSError:
        return []
    for w in wins:
        pid = window_pid(w)
        if pid not in names:
            names[pid] = _pid_name(pid).lower() if pid else ''
        if names[pid] in wanted:
            t = window_title(w)
            if t:
                titles.append(t)
    return titles


def window_rect(win):
    """(left, top, right, bottom) of a window on the screen, or None."""
    if not win:
        return None
    with _qlock:
        d = _disp()
        root, x, y, w, h, b, depth = c_ulong(), c_int(), c_int(), c_uint(), c_uint(), c_uint(), c_uint()
        if not x11.XGetGeometry(d, win, ctypes.byref(root), ctypes.byref(x), ctypes.byref(y), ctypes.byref(w),
                                ctypes.byref(h), ctypes.byref(b), ctypes.byref(depth)):
            return None
        rx, ry, child = c_int(), c_int(), c_ulong()
        x11.XTranslateCoordinates(d, win, root.value, 0, 0, ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(child))
    return rx.value, ry.value, rx.value + w.value, ry.value + h.value


def is_fullscreen(win):
    if not win:
        return False
    with _qlock:
        states = get_longs(win, '_NET_WM_STATE')
        return atom('_NET_WM_STATE_FULLSCREEN') in states


def monitors():
    """[(left, top, right, bottom)] of each screen."""
    with _qlock:
        d = _disp()
        if xinerama and xinerama.XineramaIsActive(d):
            n = c_int()
            p = xinerama.XineramaQueryScreens(d, ctypes.byref(n))
            if p:
                try:
                    return [(p[i].x_org, p[i].y_org, p[i].x_org + p[i].width, p[i].y_org + p[i].height)
                            for i in range(n.value)]
                finally:
                    x11.XFree(p)
        s = x11.XDefaultScreen(d)
        return [(0, 0, x11.XDisplayWidth(d, s), x11.XDisplayHeight(d, s))]


def monitor_of(win=None):
    """The screen holding the middle of the window (the one in front by default)."""
    mons = monitors()
    r = window_rect(win if win is not None else active_window())
    if r:
        cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        for m in mons:
            if m[0] <= cx < m[2] and m[1] <= cy < m[3]:
                return m
    return mons[0]


def work_area(monitor=None):
    """(left, top, right, bottom) of the screen's area not covered by panels."""
    m = monitor or monitor_of()
    with _qlock:
        wa = get_longs(x11.XDefaultRootWindow(_disp()), '_NET_WORKAREA')
    if len(wa) >= 4:
        l, t, r, b = max(m[0], wa[0]), max(m[1], wa[1]), min(m[2], wa[0] + wa[2]), min(m[3], wa[1] + wa[3])
        if r > l and b > t:
            return l, t, r, b
    return m


def dpi():
    with _qlock:
        s = x11.XResourceManagerString(_disp())
    m = re.search(rb'Xft\.dpi:\s*([\d.]+)', s or b'')
    return round(float(m.group(1))) if m else 96


def idle_seconds():
    """Seconds since the last key or mouse input (the X screen saver extension)."""
    if not xss:
        return 0.0
    info = XScreenSaverInfo()
    try:
        with _qlock:
            d = _disp()
            if not xss.XScreenSaverQueryInfo(d, x11.XDefaultRootWindow(d), ctypes.byref(info)):
                return 0.0
    except OSError:
        return 0.0
    return info.idle / 1000


def _meminfo():
    out = {}
    with open('/proc/meminfo') as f:
        for line in f:
            k, v = line.split(':', 1)
            out[k] = int(v.split()[0]) * 1024
    return out


def free_gb():
    return _meminfo()['MemAvailable'] / 2 ** 30


def total_gb():
    return _meminfo()['MemTotal'] / 2 ** 30


def process_mb(pid=None):
    """(resident, private) in MB of this process or of the process id given."""
    vals = {}
    try:
        with open(f'/proc/{pid or "self"}/status') as f:
            for line in f:
                k, _, v = line.partition(':')
                if k in ('VmRSS', 'RssAnon', 'VmSwap'):
                    vals[k] = int(v.split()[0]) / 1024
    except OSError:
        return 0, 0
    return round(vals.get('VmRSS', 0)), round(vals.get('RssAnon', 0) + vals.get('VmSwap', 0))


_LOCKS = {}


def single_instance(name='Local\\MWB.core'):
    """Hold a lock file for the life of the process; False if another MWB already holds it."""
    base = Path(os.environ.get('XDG_RUNTIME_DIR') or Path.home() / '.cache')
    path = base / (name.rsplit('\\', 1)[-1] + '.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, 'a+')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _LOCKS[name] = f
    return True


def dpi_aware():
    pass                        # X11 has no per-process DPI mode; dpi() reads the desktop's setting


# ---- child processes end with the core ---------------------------------------------------------------------------

_children = weakref.WeakSet()


def spawn_flags(low=False):
    """Extra subprocess.Popen arguments: on Windows these hide the console window; nothing is needed here."""
    return {}


def end_with_me(proc, low=False):
    """Remember a child so it is ended when the core exits. After a crash, the watchdog ends the core's whole process
    group, so a speech engine can never be left holding a gigabyte. low: run it at a lower priority."""
    _children.add(proc)
    if low:
        try:
            os.setpriority(os.PRIO_PROCESS, proc.pid, 10)
        except OSError:
            pass
    return True


def end_children():
    for p in list(_children):
        if p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass


import atexit                                                           # noqa: E402
atexit.register(end_children)


def detached(args, **kw):
    """Start a program that is not MWB's to end (a browser, an editor, a window of MWB's own): its own session."""
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, **kw)


def open_path(target):
    """Open a file, folder or web address with the desktop's choice of program."""
    detached(['xdg-open', str(target)])


def notify(title, message, icon=None):
    exe = shutil.which('notify-send')
    if exe:
        detached([exe, '-a', 'MWB'] + (['-i', str(icon)] if icon else []) + [title, message[:300]])


# ---- the Trash ---------------------------------------------------------------------------------------------------

def recycle(path):
    """Move a file or folder to the Trash, so it can be restored. True if it went."""
    path = Path(path)
    if not path.exists():
        return False
    gio = shutil.which('gio')
    if gio:
        try:
            if subprocess.run([gio, 'trash', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=20).returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    import datetime, urllib.parse                                       # the freedesktop.org Trash, by hand
    trash = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'Trash'
    (trash / 'files').mkdir(parents=True, exist_ok=True)
    (trash / 'info').mkdir(parents=True, exist_ok=True)
    name, n = path.name, 1
    while (trash / 'files' / name).exists() or (trash / 'info' / f'{name}.trashinfo').exists():
        n += 1
        name = f'{path.stem} {n}{path.suffix}'
    (trash / 'info' / f'{name}.trashinfo').write_text(
        f'[Trash Info]\nPath={urllib.parse.quote(str(path.resolve()))}\n'
        f'DeletionDate={datetime.datetime.now():%Y-%m-%dT%H:%M:%S}\n', encoding='utf-8')
    try:
        shutil.move(str(path), str(trash / 'files' / name))
    except OSError:
        (trash / 'info' / f'{name}.trashinfo').unlink(missing_ok=True)
        return False
    return True


def kill_group(pid):
    """End whatever is left of a process group (the core's children, after the core itself has gone)."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
