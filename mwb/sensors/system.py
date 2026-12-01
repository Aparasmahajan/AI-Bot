"""Power and CPU state for the scheduler (design §8.5): meeting transcription runs live only on mains power, and
backs off when the CPU stays above 80 % for 30 s."""
import ctypes, sys, time
from pathlib import Path

WINDOWS = sys.platform == 'win32'
if WINDOWS:
    import ctypes.wintypes as wt
    from mwb.winapi import kernel32
else:
    wt = None


def _linux_power():
    """(on mains, battery percent or None) from /sys/class/power_supply."""
    mains, pct, has_battery = False, None, False
    for d in Path('/sys/class/power_supply').glob('*'):
        try:
            kind = (d / 'type').read_text().strip()
            if kind == 'Mains':
                mains = mains or (d / 'online').read_text().strip() == '1'
            elif kind == 'Battery':
                present = d / 'present'
                if present.exists() and present.read_text().strip() == '0':
                    continue
                has_battery = True
                if pct is None and (d / 'capacity').exists():
                    pct = int((d / 'capacity').read_text().strip())
        except (OSError, ValueError):
            continue
    return (mains, pct) if has_battery else (True, None)     # no battery at all: a desktop, always on mains


class _SPS(ctypes.Structure):
    _fields_ = [('ACLineStatus', ctypes.c_ubyte), ('BatteryFlag', ctypes.c_ubyte),
                ('BatteryLifePercent', ctypes.c_ubyte), ('SystemStatusFlag', ctypes.c_ubyte),
                ('BatteryLifeTime', ctypes.c_uint32), ('BatteryFullLifeTime', ctypes.c_uint32)]


def on_mains():
    if not WINDOWS:
        return _linux_power()[0]
    s = _SPS()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return s.ACLineStatus == 1 or s.BatteryFlag == 128         # 128: no battery at all


def _times():
    if not WINDOWS:                                 # /proc/stat: idle (+ iowait) and the total, in clock ticks
        with open('/proc/stat') as f:
            v = [int(x) for x in f.readline().split()[1:]]
        return v[3] + (v[4] if len(v) > 4 else 0), sum(v[:8])
    idle, k, u = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
    kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(k), ctypes.byref(u))
    v = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime
    return v(idle), v(k) + v(u)                     # kernel time includes idle time


class CpuWatch:
    """sample() now and then; busy() is True once the CPU has stayed above `limit` % for `for_s` seconds."""

    def __init__(self, limit=80, for_s=30):
        self.limit, self.for_s = limit, for_s
        self.prev = _times()
        self.load = 0.0
        self.high_since = None

    def sample(self):
        idle, total = _times()
        di, dt = idle - self.prev[0], total - self.prev[1]
        self.prev = (idle, total)
        if dt > 0:
            self.load = 100.0 * (1 - di / dt)
        now = time.monotonic()
        if self.load > self.limit:
            self.high_since = self.high_since or now
        else:
            self.high_since = None
        return self.load

    def busy(self):
        return self.high_since is not None and time.monotonic() - self.high_since >= self.for_s


def battery():
    """(on mains power, battery percent or None when there is no battery or Windows doesn't know)."""
    if not WINDOWS:
        return _linux_power()
    s = _SPS()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    mains = s.ACLineStatus == 1 or s.BatteryFlag == 128
    return mains, (None if s.BatteryFlag == 128 or s.BatteryLifePercent == 255 else s.BatteryLifePercent)
