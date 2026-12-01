"""The indicator's window on Windows (see indicator.py): a layered window with per-pixel transparency that never
takes the keyboard focus. Clicks pass straight through it, except while a result panel is open."""
import ctypes, ctypes.wintypes as wt, logging

from mwb.winapi import user32

log = logging.getLogger('mwb.indicator')
gdi32 = ctypes.WinDLL('gdi32')
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_NOACTIVATE = \
    0x80000, 0x20, 0x80, 0x8, 0x08000000
GWL_EXSTYLE = -20
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
ULW_ALPHA, AC_SRC_ALPHA = 0x2, 0x1
WM_SETCURSOR, WM_MOUSEACTIVATE, WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEWHEEL, WM_MOUSELEAVE = \
    0x20, 0x21, 0x200, 0x201, 0x202, 0x20A, 0x2A3
MA_NOACTIVATE, TME_LEAVE, IDC_ARROW, IDC_HAND = 3, 0x2, 32512, 32649
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.MonitorFromWindow.restype = wt.HANDLE
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.c_void_p]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetShellWindow.restype = wt.HWND
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
                                       ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.c_void_p, wt.DWORD]
user32.GetWindowLongW.restype = wt.LONG
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, wt.LONG]
user32.LoadCursorW.restype = wt.HANDLE
user32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
user32.SetCursor.argtypes = [wt.HANDLE]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE,
                                   wt.DWORD]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [('cbSize', wt.UINT), ('style', wt.UINT), ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int),
                ('cbWndExtra', ctypes.c_int), ('hInstance', wt.HINSTANCE), ('hIcon', wt.HICON),
                ('hCursor', wt.HANDLE), ('hbrBackground', wt.HBRUSH), ('lpszMenuName', wt.LPCWSTR),
                ('lpszClassName', wt.LPCWSTR), ('hIconSm', wt.HICON)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wt.DWORD), ('rcMonitor', wt.RECT), ('rcWork', wt.RECT), ('dwFlags', wt.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG), ('biPlanes', wt.WORD),
                ('biBitCount', wt.WORD), ('biCompression', wt.DWORD), ('biSizeImage', wt.DWORD),
                ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG), ('biClrUsed', wt.DWORD),
                ('biClrImportant', wt.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte), ('SourceConstantAlpha', ctypes.c_ubyte),
                ('AlphaFormat', ctypes.c_ubyte)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [('cbSize', wt.DWORD), ('dwFlags', wt.DWORD), ('hwndTrack', wt.HWND), ('dwHoverTime', wt.DWORD)]


def _monitor_dpi(hmon):
    try:
        x, y = wt.UINT(), wt.UINT()
        ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(x), ctypes.byref(y))
        return x.value or 96
    except (AttributeError, OSError):
        return 96


_windows = {}                   # hwnd -> Indicator, for the window procedure


def _wndproc(h, m, w, l):
    ind = _windows.get(h)
    if ind is not None:
        try:
            r = ind._on_message(m, w, l)
        except Exception:
            log.exception('indicator message failed')
            r = None
        if r is not None:
            return r
    return user32.DefWindowProcW(h, m, w, l)


_proc = WNDPROC(_wndproc)


class Window:
    def __init__(self, ind):
        self.ind = ind
        self.shown = False
        self.tracking = False
        self.monitor, self.work, self.dpi = None, None, 96
        self.surface = None                     # (w, h, memory DC, bitmap, bits, old object), kept between frames
        self.arrow = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        self.hand = user32.LoadCursorW(None, ctypes.c_void_p(IDC_HAND))
        self.hwnd = self._create()
        _windows[self.hwnd] = self

    def _create(self):
        hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = _proc
        wc.hInstance = hinst
        wc.hCursor = self.arrow
        wc.lpszClassName = 'MWB.Indicator'
        user32.RegisterClassExW(ctypes.byref(wc))
        return user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_TOPMOST |
                                      WS_EX_NOACTIVATE, 'MWB.Indicator', 'MWB indicator', WS_POPUP,
                                      0, 0, 1, 1, None, None, hinst, None)

    def pump(self):
        pass                                    # mouse messages arrive through the core's message loop

    def hide(self):
        user32.ShowWindow(self.hwnd, SW_HIDE)
        self.shown = False

    def set_click_through(self, on):
        ex = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex | WS_EX_TRANSPARENT if on else ex & ~WS_EX_TRANSPARENT)

    def set_cursor(self, hand):
        pass                                    # WM_SETCURSOR picks it from the indicator's hover

    def _on_message(self, m, w, l):
        ind = self.ind
        if m == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE                    # a click never takes the focus from your app
        if m == WM_SETCURSOR:
            user32.SetCursor(self.hand if ind.hover else self.arrow)
            return 1
        if m in (WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP):
            x, y = ctypes.c_short(l & 0xFFFF).value, ctypes.c_short((l >> 16) & 0xFFFF).value
            if m == WM_MOUSEMOVE:
                if not self.tracking:
                    t = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, self.hwnd, 0)
                    self.tracking = bool(user32.TrackMouseEvent(ctypes.byref(t)))
                ind._mouse_move(x, y)
            elif m == WM_LBUTTONDOWN:
                ind._mouse_down(x, y)
            else:
                ind._mouse_up(x, y)
            return 0
        if m == WM_MOUSELEAVE:
            self.tracking = False
            ind._mouse_leave()
            return 0
        if m == WM_MOUSEWHEEL:
            ind._scroll(-ctypes.c_short((w >> 16) & 0xFFFF).value / 120 * 3)
            return 0
        return None

    def follow_monitor(self):
        hmon = user32.MonitorFromWindow(user32.GetForegroundWindow(), 2)       # MONITOR_DEFAULTTONEAREST
        if hmon == self.monitor and self.work is not None:
            return False
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        r = mi.rcWork
        self.monitor, self.work, self.dpi = hmon, (r.left, r.top, r.right, r.bottom), _monitor_dpi(hmon)
        return True

    def fullscreen_in_front(self):
        fg = user32.GetForegroundWindow()
        if not fg or fg == user32.GetShellWindow():
            return False
        r = wt.RECT()
        user32.GetWindowRect(fg, ctypes.byref(r))
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        user32.GetMonitorInfoW(user32.MonitorFromWindow(fg, 2), ctypes.byref(mi))
        m = mi.rcMonitor
        cls = ctypes.create_unicode_buffer(64)
        ctypes.windll.user32.GetClassNameW(fg, cls, 64)
        if cls.value in ('Progman', 'WorkerW'):         # the desktop itself
            return False
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom

    def _surface(self, w, h):
        """A memory DC with a 32-bit bitmap of this size, made again only when the size changes."""
        if self.surface and self.surface[:2] == (w, h):
            return self.surface
        self._free_surface()
        mem = gdi32.CreateCompatibleDC(None)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        hbm = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        self.surface = (w, h, mem, hbm, bits, gdi32.SelectObject(mem, hbm))
        return self.surface

    def _free_surface(self):
        if self.surface:
            _, _, mem, hbm, _, old = self.surface
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(hbm)
            gdi32.DeleteDC(mem)
            self.surface = None

    def show(self, img, opacity, x, y):
        w, h = img.size
        data = img.tobytes('raw', 'BGRa')               # premultiplied alpha, as Windows wants it
        _, _, mem, _, bits, _ = self._surface(w, h)
        ctypes.memmove(bits, data, len(data))
        screen = user32.GetDC(None)
        try:
            blend = BLENDFUNCTION(0, 0, opacity, AC_SRC_ALPHA)
            user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(w, h)),
                                       mem, ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
        finally:
            user32.ReleaseDC(None, screen)
        if not self.shown:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
            self.shown = True

    def close(self):
        if self.hwnd:
            _windows.pop(self.hwnd, None)
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
        self._free_surface()
