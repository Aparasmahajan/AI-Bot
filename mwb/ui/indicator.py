"""The on-screen indicator (design §13.3): a small layered window with per-pixel transparency, 48 px above the
taskbar on the screen you're working on. It never takes the keyboard focus, so your text still lands in your app.
Clicks pass straight through the pill; while a result panel is open (§8.3) the panel takes clicks for its buttons,
still without taking the focus, so Insert and Replace paste into the app you were in.

The window itself is the platform's: indicator_win32.py (a layered window) or indicator_x11.py (an ARGB
override-redirect window). It redraws only when something changes: 30 frames a second while listening or working, 60 for the short moments the
pill grows, shrinks or fades, and not at all when idle. The drawing surface is kept between frames.

Create it, and call tick(), on the thread that runs the message loop; mouse messages arrive on that thread too.
set_state(), set_level(), set_words() and result() may be called from any thread: they only store values, which the
next tick draws."""
import logging, math, sys, threading, time

from mwb.ui import art

log = logging.getLogger('mwb.indicator')
FRAME_S, FAST_S = 1 / 30, 1 / 60
PANEL_S = 0.08                  # streaming text redraws at most this often
EASE_S, LEVEL_UP_S, LEVEL_DOWN_S = 0.05, 0.035, 0.14        # time constants: pill size, voice bars rising, falling
DONE_S = 1.2                    # the green tick shows this long
SIZES = {'small': 1.0, 'medium': 1.25, 'large': 1.5}
DONE_LABELS = {'Copy': 'Copied', 'Insert': 'Inserted', 'Replace': 'Replaced'}   # buttons that finish the panel

def _ease(cur, target, dt, tau):
    """Move cur toward target as a critically damped spring would: fast at first, settling softly."""
    d = target - cur
    return target if abs(d) < 0.01 * max(1.0, abs(target)) else cur + d * (1 - math.exp(-dt / tau))


class ResultPanel:
    """A result shown in the indicator's place: title, streaming text and buttons. Use it from any thread."""

    def __init__(self, indicator, title, note):
        self.indicator, self.title, self.note = indicator, title, note
        self.open, self.busy = True, True
        self.text = ''
        self.buttons = []
        self.scroll, self.follow = 0, True          # follow: keep the newest line in view while text streams in

    def _changed(self):
        self.indicator._panel_changed(self)

    def append(self, piece):
        if piece == '\x00restart':          # the router fell back to the local model: start again
            self.text = ''
            self.note = 'The API did not answer; the local model is writing instead.'
        else:
            self.text += piece
        self._changed()

    def set_text(self, text):
        self.text, self.busy = text, False
        self._changed()

    def set_note(self, note):
        self.note = note
        self._changed()

    def set_buttons(self, buttons):
        """[(label, fn)]; the last one is the main button. fn runs on the message-loop thread: hand real work on."""
        self.buttons, self.busy = list(buttons), False
        self._changed()

    def close(self):
        self.open = False
        self._changed()


class Indicator:
    def __init__(self, cfg):
        c = cfg['indicator']
        self.visible = bool(c['show'])
        self.always = c['visible'] == 'always'
        self.size = SIZES.get(c['size'], 1.0)
        self.skin = c.get('skin', 'capsule') if c.get('skin') in art.SKINS else 'capsule'
        self.opacity = round(255 * min(1.0, max(0.4, float(c['opacity']))))
        self.live_words = bool(c['live_words'])
        self.hide_fullscreen = bool(c['hide_in_fullscreen'])
        self.lock = threading.Lock()
        self.state, self.level, self.words, self.label = 'idle', 0.0, '', ''
        self.paused = False
        self.recording = False
        self.state_since = time.monotonic()
        self.dirty = True
        self.last_frame = self.last_tick = 0.0
        self.last_place = 0.0
        self.shown = False
        self.fullscreen = False
        self.monitor, self.work, self.dpi = None, None, 96
        self.pill_size = None                   # (w, h) now, easing toward the state's size
        self.shown_level = 0.0
        self.panel = None                       # the ResultPanel on screen, or fading out
        self.panel_img, self.panel_regions, self.panel_max = None, [], 0
        self.panel_alpha, self.panel_dirty, self.last_panel = 0.0, False, 0.0
        self.regions = []                       # clickable boxes in window pixels
        self.hover, self.pressed = None, None
        self.click_through = True
        if sys.platform == 'win32':
            from mwb.ui.indicator_win32 import Window
        else:
            from mwb.ui.indicator_x11 import Window
        self.win = Window(self)                 # the platform's window: drawing, placing and the mouse

    # ---- from any thread -------------------------------------------------------------------------------------

    def set_state(self, state, label=''):
        with self.lock:
            if state != self.state or label != self.label:
                self.state, self.label, self.state_since, self.dirty = state, label, time.monotonic(), True
                if state in ('idle', 'listening'):
                    self.words = ''
                if state != 'listening':
                    self.level = 0.0

    def set_level(self, level):
        self.level = level              # read by the animation only; no lock needed for one float

    def set_words(self, words):
        with self.lock:
            self.words, self.dirty = words, True

    def set_recording(self, on):
        with self.lock:
            self.recording, self.dirty = on, True

    def set_paused(self, paused):
        with self.lock:
            self.paused, self.dirty = paused, True

    def toggle(self):
        self.visible = not self.visible
        self.dirty = True
        return self.visible

    def result(self, title, note=''):
        """A result panel above the pill whose text streams in; it replaces any panel already open."""
        panel = ResultPanel(self, title, note)
        with self.lock:
            if self.panel is not None:
                self.panel.open = False
            self.panel, self.panel_dirty, self.dirty = panel, True, True
        return panel

    @property
    def panel_open(self):
        p = self.panel
        return p is not None and p.open

    def close_panel(self):
        p = self.panel
        if p is not None:
            p.close()

    def _panel_changed(self, panel):
        if panel is self.panel:
            self.panel_dirty = self.dirty = True

    # ---- on the message-loop thread --------------------------------------------------------------------------

    def tick(self, now):
        dt, self.last_tick = min(0.1, now - self.last_tick), now
        self.win.pump()                         # Linux: the mouse events that arrived since the last tick
        with self.lock:
            state, words, label = self.state, self.words, self.label
            if state == 'done' and now - self.state_since > DONE_S:
                self.state, state, self.label, label, self.dirty = 'idle', 'idle', '', '', True
            shown_state = 'paused' if self.paused and state == 'idle' else state
            animating = shown_state in ('listening', 'working', 'loading')
            dirty, self.dirty = self.dirty, False
            panel = self.panel if self.panel is not None and self.panel.open else None
        want_pill = self.visible and (self.always or shown_state != 'idle' or self.recording)
        want = want_pill or panel is not None or self.panel_alpha > 0
        if want and (now - self.last_place > 1.0 or self.work is None):     # once a second: which screen, full screen?
            self.last_place = now
            self.fullscreen = self.hide_fullscreen and self._fullscreen_in_front()
            dirty |= self._follow_monitor()
        if not want or (self.fullscreen and panel is None):     # a result you asked for shows even over full screen
            if self.shown:
                self.win.hide()
                self.shown = False
            self.pill_size, self.panel_alpha, self.panel_img = None, 0.0, None
            self._set_click_through(True)
            return

        moving = False
        target = art.size_of(shown_state, label, self.skin)
        if self.pill_size is None:
            self.pill_size = target
        elif self.pill_size != target:
            self.pill_size = tuple(_ease(c, t, dt, EASE_S) for c, t in zip(self.pill_size, target))
            moving = True
        aim = self.level if shown_state == 'listening' else 0.0
        self.shown_level = _ease(self.shown_level, aim, dt, LEVEL_UP_S if aim > self.shown_level else LEVEL_DOWN_S)

        scale = self.dpi / 96
        if panel is not None and (self.panel_dirty or self.panel_img is None) and now - self.last_panel >= PANEL_S:
            self._draw_panel(panel, scale)
            self.last_panel, dirty = now, True
        alpha_aim = 1.0 if panel is not None else 0.0
        if self.panel_alpha != alpha_aim:
            self.panel_alpha = _ease(self.panel_alpha, alpha_aim, dt, EASE_S)
            if self.panel_alpha < 0.02 and alpha_aim == 0:
                self.panel_alpha, self.panel_img = 0.0, None
                with self.lock:
                    if self.panel is not None and not self.panel.open:
                        self.panel = None
            moving = True
        self._set_click_through(panel is None)

        frame = FAST_S if moving else FRAME_S
        if not (dirty or not self.shown or ((animating or moving) and now - self.last_frame >= frame)):
            return
        self.last_frame = now
        layers, gaps = [], []
        if self.panel_img is not None:
            img = self.panel_img
            if self.panel_alpha < 1:
                img = img.copy()
                img.putalpha(img.getchannel('A').point(lambda v, a=self.panel_alpha: round(v * a)))
            layers.append(('panel', img))
            gaps.append(round((4 + 10 * (1 - self.panel_alpha)) * scale))  # it rises as it fades in, sinks as it goes
        if want_pill:
            pill_scale = self.size * scale
            pill = art.capsule(shown_state, pill_scale, self.shown_level, now, self.pill_size, label, self.skin)
            if self.recording:
                pill = art.with_ring(pill, pill_scale)
            if self.live_words and words and shown_state in ('listening', 'working'):
                layers.append(('words', art.words_box(words, pill_scale)))
                gaps.append(round(4 * pill_scale))
            layers.append(('pill', pill))
        if not layers:
            return
        img, corners = art.stack([i for _, i in layers], gaps)
        self.regions = []
        if layers[0][0] == 'panel' and panel is not None:
            ox, oy = corners[0]
            self.regions = [(key, (x0 + ox, y0 + oy, x1 + ox, y1 + oy)) for key, (x0, y0, x1, y1) in
                            self.panel_regions]
        self._blit(img, 255 if self.panel_img is not None else self.opacity)

    def _draw_panel(self, panel, scale):
        self.panel_dirty = False
        scroll = 10 ** 6 if panel.follow else panel.scroll
        self.panel_img, self.panel_regions, self.panel_max = art.panel(
            panel.title, panel.note, panel.text, tuple(b[0] for b in panel.buttons), self.hover, scroll, scale,
            panel.busy)
        if panel.follow:
            panel.scroll = self.panel_max

    # ---- the mouse, while a panel is open --------------------------------------------------------------------

    def _set_click_through(self, on):
        if on == self.click_through:
            return
        self.click_through = on
        self.win.set_click_through(on)
        if on:
            self.hover = self.pressed = None

    def _hit(self, x, y):
        for key, (x0, y0, x1, y1) in self.regions:
            if x0 <= x < x1 and y0 <= y < y1:
                return key
        return None

    # the window calls these, on the message-loop thread, with window pixels

    def _mouse_move(self, x, y):
        self._set_hover(self._hit(x, y))

    def _mouse_down(self, x, y):
        self.pressed = self._hit(x, y)

    def _mouse_up(self, x, y):
        hit = self._hit(x, y)
        if hit is not None and hit == self.pressed:
            self._click(hit)
        self.pressed = None

    def _mouse_leave(self):
        self._set_hover(None)

    def _set_hover(self, hit):
        if hit != self.hover:
            self.hover = hit
            self.win.set_cursor(hit is not None)
            self.panel_dirty, self.last_panel = True, 0.0

    def _scroll(self, lines):
        p = self.panel
        if p is None or not p.open or not self.panel_max:
            return
        p.scroll = min(self.panel_max, max(0, round(p.scroll + lines)))
        p.follow = p.scroll >= self.panel_max and p.busy
        self.panel_dirty, self.last_panel = True, 0.0

    def _click(self, hit):
        p = self.panel
        if p is None or not p.open:
            return
        if hit[0] == 'close':
            p.close()
            return
        if hit[1] >= len(p.buttons):
            return
        label, fn = p.buttons[hit[1]]
        done = DONE_LABELS.get(label.split()[0])
        if done:
            p.close()                               # Copy, Insert, Replace finish it; Open… keeps it open
        try:
            fn()
        except Exception:
            log.exception('panel button failed')
            return
        if done:
            self.set_state('done', done)

    # ---- placing and painting --------------------------------------------------------------------------------

    def _follow_monitor(self):
        changed = self.win.follow_monitor()
        self.monitor, self.work, self.dpi = self.win.monitor, self.win.work, self.win.dpi
        return changed

    def _fullscreen_in_front(self):
        return self.win.fullscreen_in_front()

    def _blit(self, img, opacity):
        w, h = img.size
        left, top, right, bottom = self.work
        x = (left + right - w) // 2
        y = bottom - round(48 * self.dpi / 96) - h
        self.win.show(img, opacity, x, y)
        self.shown = True

    def close(self):
        if self.win is not None:
            self.win.close()
            self.win = None
