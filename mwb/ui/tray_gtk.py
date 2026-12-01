"""The tray icon and its menu on Linux (design §13.2), with GTK 3 from the system's PyGObject: an AppIndicator
(StatusNotifier, which XFCE's panel shows) or, failing that, a classic tray icon. It has the same menu as the
Windows tray (tray.py). GTK runs its own loop on its own thread; menu clicks are handed to the core's loop through
`post`, so all real work happens in one place. Notifications go through notify-send."""
import logging, threading

from mwb import config, osapi
from mwb.ui import art
from mwb.ui.tray import STATUS

log = logging.getLogger('mwb.tray')


class Tray:
    def __init__(self, post, actions, hotkey_names):
        """post(fn) runs fn on the core's loop; actions maps menu ids to functions; hotkey_names for the labels."""
        self.post, self.actions, self.keys = post, actions, hotkey_names
        self.state, self.detail = 'idle', ''
        self.paused = False
        self.indicator_on = True
        self.recording = False
        self.effort = lambda: 'effort'          # the core puts the governor's status line here
        self.folder = config.LOCAL / 'icons'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.icons = {}
        for s in ('idle', 'listening', 'working', 'paused', 'loading', 'failed'):
            for r in (False, True):
                name = f'mwb-{s}{"-rec" if r else ""}'
                art.tray_icon(s, 64, r).save(self.folder / f'{name}.png')
                self.icons[s, r] = name
        self.ready = threading.Event()
        self.thread = None
        self.Gtk = self.GLib = None
        self.ind = self.status_icon = None
        self.items = {}
        self.updating = False

    # ---- the GTK thread ----------------------------------------------------------------------------------------

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True, name='tray')
        self.thread.start()
        self.ready.wait(10)

    def _run(self):
        try:
            import gi
            gi.require_version('Gtk', '3.0')
            from gi.repository import GLib, Gtk
        except (ImportError, ValueError) as e:
            log.warning('no tray icon: GTK 3 for Python (python3-gi) is missing (%s)', e)
            self.ready.set()
            return
        self.Gtk, self.GLib = Gtk, GLib
        Gtk.init(None)
        menu = self._menu()
        try:
            gi.require_version('AyatanaAppIndicator3', '0.1')
            from gi.repository import AyatanaAppIndicator3 as AI
            self.ind = AI.Indicator.new('mwb', self.icons['idle', False], AI.IndicatorCategory.APPLICATION_STATUS)
            self.ind.set_icon_theme_path(str(self.folder))
            self.ind.set_title('MWB')
            self.ind.set_menu(menu)
            self.ind.set_secondary_activate_target(self.items['today'])     # a middle click opens the Today page
            self.ind.set_status(AI.IndicatorStatus.ACTIVE)
        except (ImportError, ValueError):
            self.status_icon = Gtk.StatusIcon.new_from_file(str(self.folder / f'{self.icons["idle", False]}.png'))
            self.status_icon.connect('activate', lambda *_: self.post(self.actions['today']))
            self.status_icon.connect('popup-menu', lambda icon, button, t: menu.popup(None, None, None, None,
                                                                                        button, t))
        self._refresh()
        self.ready.set()
        Gtk.main()

    def _item(self, menu, key, label='', action=None, check=False, enabled=True):
        Gtk = self.Gtk
        item = Gtk.CheckMenuItem(label=label) if check else Gtk.MenuItem(label=label)
        item.set_sensitive(enabled)
        if action:
            item.connect('activate', lambda *_: None if self.updating else self.post(self.actions[action]))
        menu.append(item)
        if key:
            self.items[key] = item
        return item

    def _menu(self):
        Gtk, k = self.Gtk, self.keys
        m = Gtk.Menu()
        sep = lambda: m.append(Gtk.SeparatorMenuItem())
        self._item(m, 'status', enabled=False)
        sep()
        self._item(m, None, f'Talk: double-tap Caps Lock, or hold {k.get("dictate") or "(no shortcut)"}',
                   enabled=False)
        self._item(m, None, 'Copy last dictation', 'copy_last')
        sep()
        self._item(m, 'meeting', action='meeting')
        self._item(m, 'today', f'Today page: meetings and transcripts ({k.get("today") or "no shortcut"})', 'today')
        self._item(m, None, 'Import a transcript…', 'import')
        self._item(m, None, f"Write today's journal now ({k.get('journal') or 'no shortcut'})", 'journal')
        self._item(m, None, 'Journal folder', 'journal_folder')
        sep()
        self._item(m, 'indicator', 'Show indicator (double-tap Alt)', 'toggle_indicator', check=True)
        self._item(m, 'pause', f'Pause ({k.get("pause") or "no shortcut"})', 'toggle_pause', check=True)
        sep()
        self._item(m, 'effort', action='setup')
        self._item(m, None, 'Settings…', 'settings_window')
        self._item(m, None, 'Set API key…', 'api_key')
        self._item(m, None, 'Settings file', 'settings')
        self._item(m, None, 'Log folder', 'logs')
        self._item(m, None, 'Restart MWB', 'restart')
        sep()
        self._item(m, None, f'Quit MWB ({k.get("quit") or "no shortcut"})', 'quit')
        m.show_all()
        return m

    def _refresh(self):
        """On the GTK thread: the labels, ticks and icon from the current state."""
        k, it = self.keys, self.items
        self.updating = True
        try:
            it['status'].set_label(f'MWB: {self._status()}')
            it['meeting'].set_label(f'Stop recording ({k.get("meeting") or "no shortcut"})' if self.recording
                                    else f'Record this call ({k.get("meeting") or "no shortcut"})')
            it['indicator'].set_active(self.indicator_on)
            it['pause'].set_active(self.paused)
            try:
                it['effort'].set_label(f'Performance: {self.effort()}…')
            except Exception:
                it['effort'].set_label('Performance…')
        finally:
            self.updating = False
        shown = 'paused' if self.paused else ('idle' if self.state == 'done' else self.state)
        name = self.icons.get((shown, self.recording), self.icons['idle', self.recording])
        if self.ind is not None:
            self.ind.set_icon_full(name, self._title())
        elif self.status_icon is not None:
            self.status_icon.set_from_file(str(self.folder / f'{name}.png'))
            self.status_icon.set_tooltip_text(self._title())
        return False

    def _later(self, fn):
        if self.GLib is not None:
            self.GLib.idle_add(fn)

    # ---- from any thread ---------------------------------------------------------------------------------------

    def _status(self):
        s = 'Paused' if self.paused else STATUS.get(self.state, self.state.capitalize())
        s = f'{s}. Recording a call' if self.recording else s
        return f'{s}. {self.detail}' if self.detail else s

    def _title(self):
        return f'MWB: {self._status()}'[:127]

    def set_state(self, state, detail=None):
        self.state = state
        if detail is not None:
            self.detail = detail
        self._later(self._refresh)

    def set_recording(self, on):
        self.recording = on
        self.set_state(self.state)

    def set_paused(self, paused):
        self.paused = paused
        self.set_state(self.state)

    def notify(self, message):
        try:
            osapi.notify('MWB', message, self.folder / f'{self.icons["idle", False]}.png')
        except Exception:
            pass

    def stop(self):
        if self.Gtk is not None:
            self.GLib.idle_add(self.Gtk.main_quit)
