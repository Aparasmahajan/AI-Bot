"""The watchdog (Phase 5, crash recovery): "Start MWB.cmd" runs this small process, which starts the core and starts
it again if it crashes. It imports almost nothing, so it holds only a few MB, and it never touches your data.

What the core's exit code means:
  0   you quit MWB (or another MWB was already running): the watchdog ends too;
  3   the core asks to be started again, for example after you saved new settings: at once;
  any other code is a crash: started again after 2 s, at most 3 times in 10 minutes. After a fourth crash the
  watchdog stops and says so, so a broken setup can't loop forever.

  .venv\\Scripts\\pythonw.exe -m mwb.watchdog [--after PID]     (--after: wait for that process to end first)
  .venv/bin/python -m mwb.watchdog                              (Linux: ./start-mwb.sh)

On Linux the core runs in a process group of its own, and once it has ended the watchdog ends whatever is left in
that group (a speech engine, a local model): the Windows job object does the same there."""
import ctypes, datetime, os, shutil, signal, subprocess, sys, time
from pathlib import Path

RESTART = 3
CRASHES, WINDOW_S = 3, 600
WINDOWS = sys.platform == 'win32'
if WINDOWS:
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    LOG = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'MWB' / 'logs' / 'watchdog.log'
else:
    LOG = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'MWB' / 'logs' / 'watchdog.log'
_LOCK = None


def note(text):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {text}\n')
    except OSError:
        pass


def wait_for(pid, timeout_s=30):
    if not WINDOWS:
        end = time.monotonic() + timeout_s
        while os.path.exists(f'/proc/{pid}') and time.monotonic() < end:
            time.sleep(0.2)
        return
    h = kernel32.OpenProcess(0x00100000, False, pid)            # SYNCHRONIZE
    if h:
        kernel32.WaitForSingleObject(h, int(timeout_s * 1000))
        kernel32.CloseHandle(h)


def already_running():
    """True if a watchdog is already looking after MWB; otherwise this one takes the place."""
    global _LOCK
    if WINDOWS:
        kernel32.CreateMutexW(None, False, 'Local\\MWB.watchdog')
        return ctypes.get_last_error() == 183
    import fcntl
    base = Path(os.environ.get('XDG_RUNTIME_DIR') or Path.home() / '.cache')
    base.mkdir(parents=True, exist_ok=True)
    _LOCK = open(base / 'MWB.watchdog.lock', 'a+')
    try:
        fcntl.flock(_LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    return False


def tell(text):
    """A message you see even with MWB stopped: a message box on Windows, a desktop notification on Linux."""
    if WINDOWS:
        ctypes.windll.user32.MessageBoxW(None, text, 'MWB', 0x30)
        return
    exe = shutil.which('notify-send')
    if exe:
        subprocess.Popen([exe, '-a', 'MWB', '-u', 'critical', 'MWB', text], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def end_leftovers(pid):
    """Linux: end what is left in the core's process group after it has gone (never our own group)."""
    if WINDOWS or not isinstance(pid, int) or pid <= 0 or pid == os.getpgrp():
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if '--after' in argv:
        wait_for(int(argv[argv.index('--after') + 1]))
    if already_running():                                       # a watchdog is already looking after MWB
        return 0
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, MWB_WATCHDOG='1')
    crashes = []
    while True:
        core = subprocess.Popen([sys.executable, '-m', 'mwb'], cwd=str(root), env=env,
                                **({} if WINDOWS else {'start_new_session': True}))
        code = core.wait()
        end_leftovers(getattr(core, 'pid', 0))
        if code == 0:
            return 0
        if code == RESTART:
            note('restart asked for by the core')
            continue
        now = time.monotonic()
        crashes = [t for t in crashes if now - t < WINDOW_S] + [now]
        how = f'ended by signal {-code}' if code < 0 else f'exit code {code & 0xFFFFFFFF:#x}'
        note(f'the core stopped unexpectedly ({how}); crash {len(crashes)} in 10 minutes')
        if len(crashes) > CRASHES:
            note('not starting it again')
            tell('MWB stopped unexpectedly 4 times in 10 minutes, so it was not started again.\n\nThe log folder, '
                 f'{LOG.parent}, has the details. Start MWB again when you are ready.')
            return 1
        time.sleep(2)


if __name__ == '__main__':
    sys.exit(main())
