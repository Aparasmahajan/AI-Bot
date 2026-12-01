"""The indicator's window on Linux (X11; see indicator.py), through Xlib with ctypes.

An override-redirect window: the window manager doesn't manage it, so it has no frame or taskbar entry and is never
given the keyboard focus, even when clicked. With a compositor running (XFCE's is on by default) it has a 32-bit ARGB
visual, so the pill has the same soft per-pixel edges as on Windows; without one, an X Shape mask cuts it out.
Clicks pass straight through while it shows only the pill (an empty input shape, XFixes); while a result panel is open
the panel takes clicks for its buttons, still without taking the focus, so Insert and Replace paste into your app."""
import ctypes, logging

from mwb import linuxapi as lx

log = logging.getLogger('mwb.indicator')
c_void_p, c_ulong, c_long, c_int, c_uint = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long, ctypes.c_int, ctypes.c_uint
x11 = lx.x11
xext = lx._lib('libXext.so.6')

ButtonPress, ButtonRelease, MotionNotify, LeaveNotify, Expose = 4, 5, 6, 8, 12
ButtonPressMask, ButtonReleaseMask, LeaveWindowMask, PointerMotionMask, ExposureMask = 4, 8, 32, 64, 0x8000
CWBackPixel, CWBorderPixel, CWOverrideRedirect, CWEventMask, CWColormap = 2, 8, 512, 2048, 8192
ZPixmap, TrueColor, InputOutput, AllocNone = 2, 4, 1, 0
ShapeBounding, ShapeInput, ShapeSet = 0, 2, 0
XC_left_ptr, XC_hand2 = 68, 60
PropModeReplace, XA_ATOM, XA_CARDINAL, XA_STRING = 0, 4, 6, 31


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [('background_pixmap', c_ulong), ('background_pixel', c_ulong), ('border_pixmap', c_ulong),
                ('border_pixel', c_ulong), ('bit_gravity', c_int), ('win_gravity', c_int), ('backing_store', c_int),
                ('backing_planes', c_ulong), ('backing_pixel', c_ulong), ('save_under', c_int),
                ('event_mask', c_long), ('do_not_propagate_mask', c_long), ('override_redirect', c_int),
                ('colormap', c_ulong), ('cursor', c_ulong)]


class XVisualInfo(ctypes.Structure):
    _fields_ = [('visual', c_void_p), ('visualid', c_ulong), ('screen', c_int), ('depth', c_int), ('class', c_int),
                ('red_mask', c_ulong), ('green_mask', c_ulong), ('blue_mask', c_ulong), ('colormap_size', c_int),
                ('bits_per_rgb', c_int)]


class XButtonEvent(ctypes.Structure):
    _fields_ = [('type', c_int), ('serial', c_ulong), ('send_event', c_int), ('display', c_void_p),
                ('window', c_ulong), ('root', c_ulong), ('subwindow', c_ulong), ('time', c_ulong), ('x', c_int),
                ('y', c_int), ('x_root', c_int), ('y_root', c_int), ('state', c_uint), ('button', c_uint),
                ('same_screen', c_int)]


class XEvent(ctypes.Union):
    _fields_ = [('type', c_int), ('xbutton', XButtonEvent), ('pad', c_long * 24)]


if x11:
    x11.XDefaultScreen.argtypes = [c_void_p]
    x11.XDefaultVisual.restype = c_void_p
    x11.XDefaultVisual.argtypes = [c_void_p, c_int]
    x11.XDefaultDepth.argtypes = [c_void_p, c_int]
    x11.XMatchVisualInfo.argtypes = [c_void_p, c_int, c_int, c_int, ctypes.POINTER(XVisualInfo)]
    x11.XCreateColormap.restype = c_ulong
    x11.XCreateColormap.argtypes = [c_void_p, c_ulong, c_void_p, c_int]
    x11.XCreateWindow.restype = c_ulong
    x11.XCreateWindow.argtypes = [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint, c_uint, c_int, c_uint, c_void_p,
                                  c_ulong, ctypes.POINTER(XSetWindowAttributes)]
    x11.XCreateGC.restype = c_void_p
    x11.XCreateGC.argtypes = [c_void_p, c_ulong, c_ulong, c_void_p]
    x11.XFreeGC.argtypes = [c_void_p, c_void_p]
    x11.XCreateImage.restype = c_void_p
    x11.XCreateImage.argtypes = [c_void_p, c_void_p, c_uint, c_int, c_int, c_void_p, c_uint, c_uint, c_int, c_int]
    x11.XPutImage.argtypes = [c_void_p, c_ulong, c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint, c_uint]
    x11.XMoveResizeWindow.argtypes = [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint]
    x11.XMapRaised.argtypes = x11.XUnmapWindow.argtypes = x11.XRaiseWindow.argtypes = [c_void_p, c_ulong]
    x11.XDestroyWindow.argtypes = [c_void_p, c_ulong]
    x11.XCloseDisplay.argtypes = [c_void_p]
    x11.XChangeProperty.argtypes = [c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int]
    x11.XCreateFontCursor.restype = c_ulong
    x11.XCreateFontCursor.argtypes = [c_void_p, c_uint]
    x11.XDefineCursor.argtypes = [c_void_p, c_ulong, c_ulong]
    x11.XCreateBitmapFromData.restype = c_ulong
    x11.XCreateBitmapFromData.argtypes = [c_void_p, c_ulong, ctypes.c_char_p, c_uint, c_uint]
    x11.XFreePixmap.argtypes = [c_void_p, c_ulong]
if lx.xfixes:
    lx.xfixes.XFixesCreateRegion.restype = c_ulong
    lx.xfixes.XFixesCreateRegion.argtypes = [c_void_p, c_void_p, c_int]
    lx.xfixes.XFixesSetWindowShapeRegion.argtypes = [c_void_p, c_ulong, c_int, c_int, c_int, c_ulong]
    lx.xfixes.XFixesDestroyRegion.argtypes = [c_void_p, c_ulong]
if xext:
    xext.XShapeCombineMask.argtypes = [c_void_p, c_ulong, c_int, c_int, c_int, c_ulong, c_int]

_REVERSE = bytes(int(f'{i:08b}'[::-1], 2) for i in range(256))     # X bitmaps are least significant bit first


class Window:
    def __init__(self, ind):
        self.ind = ind
        self.shown = False
        self.monitor, self.work, self.dpi = None, None, 96
        self.size, self.pos = None, None
        self.frame = None                           # the last picture, to draw again when X asks (Expose)
        self.d = d = lx.open_display()
        screen = x11.XDefaultScreen(d)
        self.root = x11.XDefaultRootWindow(d)
        self.argb = bool(x11.XGetSelectionOwner(d, lx.atom(f'_NET_WM_CM_S{screen}', d)))    # a compositor runs
        vi = XVisualInfo()
        attrs = XSetWindowAttributes()
        attrs.override_redirect = True
        attrs.background_pixel = attrs.border_pixel = 0
        attrs.event_mask = ButtonPressMask | ButtonReleaseMask | PointerMotionMask | LeaveWindowMask | ExposureMask
        mask = CWBackPixel | CWBorderPixel | CWOverrideRedirect | CWEventMask
        if self.argb and x11.XMatchVisualInfo(d, screen, 32, TrueColor, ctypes.byref(vi)):
            visual, depth = vi.visual, 32
            attrs.colormap = x11.XCreateColormap(d, self.root, visual, AllocNone)
            mask |= CWColormap
        else:
            self.argb = False
            visual, depth = x11.XDefaultVisual(d, screen), x11.XDefaultDepth(d, screen)
        self.visual, self.depth = visual, depth
        self.win = x11.XCreateWindow(d, self.root, 0, 0, 1, 1, 0, depth, InputOutput, visual, mask,
                                     ctypes.byref(attrs))
        self.gc = x11.XCreateGC(d, self.win, 0, None)
        self._set_atoms('_NET_WM_WINDOW_TYPE', ['_NET_WM_WINDOW_TYPE_NOTIFICATION'])
        self._set_atoms('_NET_WM_STATE', ['_NET_WM_STATE_ABOVE', '_NET_WM_STATE_SKIP_TASKBAR',
                                          '_NET_WM_STATE_SKIP_PAGER'])
        name = b'MWB indicator'
        x11.XChangeProperty(d, self.win, lx.atom('WM_NAME', d), XA_STRING, 8, PropModeReplace, name, len(name))
        cls = b'mwb-indicator\0MWB\0'
        x11.XChangeProperty(d, self.win, lx.atom('WM_CLASS', d), XA_STRING, 8, PropModeReplace, cls, len(cls))
        self.arrow = x11.XCreateFontCursor(d, XC_left_ptr)
        self.hand = x11.XCreateFontCursor(d, XC_hand2)
        self.click_through = None
        self.set_click_through(True)
        x11.XFlush(d)
        log.info('indicator window: %s', 'ARGB with a compositor' if self.argb else 'shaped, no compositor')

    def _set_atoms(self, prop, names):
        vals = (c_ulong * len(names))(*[lx.atom(n, self.d) for n in names])
        x11.XChangeProperty(self.d, self.win, lx.atom(prop, self.d), XA_ATOM, 32, PropModeReplace, vals, len(names))

    # ---- events ------------------------------------------------------------------------------------------------

    def pump(self):
        ev = XEvent()
        exposed = False
        while x11.XPending(self.d):
            x11.XNextEvent(self.d, ctypes.byref(ev))
            b = ev.xbutton
            if ev.type == Expose:
                exposed = True
            elif ev.type == MotionNotify:
                self.ind._mouse_move(b.x, b.y)
            elif ev.type == ButtonPress:
                if b.button == 1:
                    self.ind._mouse_down(b.x, b.y)
                elif b.button in (4, 5):                     # the wheel: up, down
                    self.ind._scroll(-3 if b.button == 4 else 3)
            elif ev.type == ButtonRelease and b.button == 1:
                self.ind._mouse_up(b.x, b.y)
            elif ev.type == LeaveNotify:
                self.ind._mouse_leave()
        if exposed and self.shown:                  # X keeps no copy of the window: put the last picture back
            self._put()

    def set_click_through(self, on):
        if on == self.click_through or not lx.xfixes:
            return
        self.click_through = on
        if on:                                      # an empty input shape: every click goes to the window below
            region = lx.xfixes.XFixesCreateRegion(self.d, None, 0)
            lx.xfixes.XFixesSetWindowShapeRegion(self.d, self.win, ShapeInput, 0, 0, region)
            lx.xfixes.XFixesDestroyRegion(self.d, region)
        else:
            lx.xfixes.XFixesSetWindowShapeRegion(self.d, self.win, ShapeInput, 0, 0, 0)    # the whole window
        x11.XFlush(self.d)

    def set_cursor(self, hand):
        x11.XDefineCursor(self.d, self.win, self.hand if hand else self.arrow)
        x11.XFlush(self.d)

    # ---- placing ----------------------------------------------------------------------------------------------

    def follow_monitor(self):
        """The screen of the window you're working in. Also keeps the indicator above other windows."""
        try:
            mon = lx.monitor_of()
            work, dpi = lx.work_area(mon), lx.dpi()
        except OSError:
            return False
        if self.shown:
            x11.XRaiseWindow(self.d, self.win)
            x11.XFlush(self.d)
        if mon == self.monitor and work == self.work and dpi == self.dpi:
            return False
        self.monitor, self.work, self.dpi = mon, work, dpi
        return True

    def fullscreen_in_front(self):
        try:
            return lx.is_fullscreen(lx.active_window())
        except OSError:
            return False

    # ---- painting ---------------------------------------------------------------------------------------------

    def show(self, img, opacity, x, y):
        w, h = img.size
        if opacity < 255:
            img = img.copy()
            img.putalpha(img.getchannel('A').point(lambda v, o=opacity: v * o // 255))
        if (w, h) != self.size or (x, y) != self.pos:
            x11.XMoveResizeWindow(self.d, self.win, x, y, w, h)
            self.size, self.pos = (w, h), (x, y)
            if not self.argb:
                self._shape(img)
        elif not self.argb:
            self._shape(img)
        data = img.tobytes('raw', 'BGRa' if self.argb else 'BGRX')     # premultiplied, as compositors want it
        self.frame = (data, w, h)
        if not self.shown:                          # map first: X drops what is drawn into an unmapped window
            x11.XMapRaised(self.d, self.win)
            self.shown = True
        self._put()

    def _put(self):
        data, w, h = self.frame
        buf = ctypes.create_string_buffer(data, len(data))
        image = x11.XCreateImage(self.d, self.visual, self.depth, ZPixmap, 0, buf, w, h, 32, w * 4)
        if image:
            x11.XPutImage(self.d, self.win, self.gc, image, 0, 0, 0, 0, w, h)
            x11.XFree(image)                        # the structure only: the pixels are Python's
        x11.XFlush(self.d)

    def _shape(self, img):
        """No compositor: show only the pixels that are at least half opaque."""
        if not xext:
            return
        w, h = img.size
        bits = img.getchannel('A').point(lambda v: 255 if v >= 128 else 0).convert('1').tobytes()
        pix = x11.XCreateBitmapFromData(self.d, self.win, bits.translate(_REVERSE), w, h)
        xext.XShapeCombineMask(self.d, self.win, ShapeBounding, 0, 0, pix, ShapeSet)
        x11.XFreePixmap(self.d, pix)

    def hide(self):
        x11.XUnmapWindow(self.d, self.win)
        x11.XFlush(self.d)
        self.shown = False

    def close(self):
        if self.d:
            x11.XFreeGC(self.d, self.gc)
            x11.XDestroyWindow(self.d, self.win)
            x11.XCloseDisplay(self.d)
            self.d = None
