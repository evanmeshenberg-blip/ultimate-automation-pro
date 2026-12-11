"""Macro recording, playback, file format and editing helpers.

Event tuples (time is always the last element, seconds from start):
    ('m_move',   x, y, t)
    ('m_click',  x, y, button, pressed, t)
    ('m_scroll', x, y, dx, dy, t)
    ('k_down' | 'k_up', key, t)

File format v2: {"version": 2, "origin": [x, y] | null, "events": [...]}.
Old files are a plain list of events; their origin is the first mouse event.
"""
import json
import threading
import time

from pynput import keyboard

from engine.hotkeys import key_from_str, key_label
from engine.input import (button_flags, clamp_to_screen, get_real_cursor,
                          precise_sleep, scroll, send_mouse, set_cursor,
                          virtual_screen)
from log import log_error

FORMAT_VERSION    = 2
MOVE_THRESHOLD_PX = 4
EVENT_TYPES = {"m_move": 4, "m_click": 6, "m_scroll": 6, "k_down": 3, "k_up": 3}
MOUSE_TYPES = ("m_move", "m_click", "m_scroll")


# ── file format ──────────────────────────────────────────────────────────────

def _check_event(ev):
    if not isinstance(ev, (list, tuple)) or not ev:
        raise ValueError(f"Bad macro event: {ev!r}")
    n = EVENT_TYPES.get(ev[0])
    if n is None or len(ev) != n or not isinstance(ev[-1], (int, float)):
        raise ValueError(f"Bad macro event: {ev!r}")
    return tuple(ev)


def first_mouse_pos(events):
    for ev in events:
        if ev[0] in MOUSE_TYPES:
            return (int(ev[1]), int(ev[2]))
    return None


def to_data(events, origin):
    return {"version": FORMAT_VERSION,
            "origin":  [int(origin[0]), int(origin[1])] if origin else None,
            "events":  [list(e) for e in events]}


def from_data(data):
    """Parse a v2 dict or an old plain list. Returns (events, origin)."""
    if isinstance(data, list):
        events = [_check_event(e) for e in data]
        return events, first_mouse_pos(events)
    if isinstance(data, dict):
        events = [_check_event(e) for e in data.get("events") or []]
        o = data.get("origin")
        try:
            origin = (int(o[0]), int(o[1])) if o else None
        except (TypeError, ValueError, IndexError):
            origin = None
        return events, origin
    raise ValueError("Not a macro file")


def load_macro(path):
    with open(path, "r", encoding="utf-8") as f:
        return from_data(json.load(f))


def save_macro(path, events, origin):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(to_data(events, origin), f, indent=2)


def summary(events):
    clicks  = sum(1 for e in events if e[0] == "m_click" and e[4])
    keys    = sum(1 for e in events if e[0] == "k_down")
    moves   = sum(1 for e in events if e[0] == "m_move")
    scrolls = sum(1 for e in events if e[0] == "m_scroll")
    return f"Clicks: {clicks}   Keys: {keys}   Moves: {moves}   Scrolls: {scrolls}"


def duration(events):
    return events[-1][-1] if events else 0.0


# ── editing helpers (all return new lists; inputs are never modified) ────────

def with_time(ev, t):
    return tuple(ev[:-1]) + (max(0.0, float(t)),)


def describe(ev):
    """(type, where) strings for display."""
    kind = ev[0]
    if kind == "m_move":
        return "Move", f"{ev[1]}, {ev[2]}"
    if kind == "m_click":
        btn = str(ev[3]).replace("Button.", "").capitalize()
        return f"{btn} {'down' if ev[4] else 'up'}", f"{ev[1]}, {ev[2]}"
    if kind == "m_scroll":
        return "Scroll", f"{ev[1]}, {ev[2]}  ({ev[3]:+}, {ev[4]:+})"
    if kind in ("k_down", "k_up"):
        return f"Key {'down' if kind == 'k_down' else 'up'}", key_label(ev[1])
    return kind, ""


def delete_events(events, indices):
    drop = set(indices)
    return [e for i, e in enumerate(events) if i not in drop]


def set_event_time(events, i, t):
    """Change event i's time, keep the list sorted by time.
    Returns (events, new index of that event)."""
    out = list(events)
    moved = with_time(out[i], t)
    out[i] = moved
    order = sorted(range(len(out)), key=lambda k: out[k][-1])   # stable
    return [out[k] for k in order], order.index(i)


def set_event_pos(events, i, x, y):
    if events[i][0] not in MOUSE_TYPES:
        raise ValueError("Only mouse events have a position")
    out = list(events)
    ev = list(out[i])
    ev[1], ev[2] = int(x), int(y)
    out[i] = tuple(ev)
    return out


def insert_wait(events, i, seconds):
    """Delay event i and everything after it by seconds."""
    return [with_time(e, e[-1] + seconds) if k >= i else e
            for k, e in enumerate(events)]


def move_event(events, i, direction):
    """Swap event i with its neighbour (direction -1 = up, +1 = down). The two
    events also swap times so the timeline stays in order. Returns
    (events, new index)."""
    j = i + direction
    if not 0 <= i < len(events) or not 0 <= j < len(events):
        return list(events), i
    out = list(events)
    a, b = out[i], out[j]
    out[i], out[j] = with_time(b, a[-1]), with_time(a, b[-1])
    return out, j


# ── recorder ─────────────────────────────────────────────────────────────────

class Recorder:
    """Raw-event sink for HotkeyManager. Only records while .recording."""

    def __init__(self):
        self.recording = False
        self.events = []
        self.origin = None
        self._t0 = 0.0
        self._last_move = (0, 0)

    def start(self):
        self.events = []
        self.origin = get_real_cursor()
        self._last_move = self.origin
        self._t0 = time.perf_counter()
        self.recording = True

    def stop(self):
        self.recording = False
        return list(self.events), self.origin

    def _t(self):
        return time.perf_counter() - self._t0

    def key_down(self, key_str):
        if self.recording:
            self.events.append(("k_down", key_str, self._t()))

    def key_up(self, key_str):
        if self.recording:
            self.events.append(("k_up", key_str, self._t()))

    def move(self):
        if not self.recording:
            return
        rx, ry = get_real_cursor()
        lx, ly = self._last_move
        if abs(rx - lx) >= MOVE_THRESHOLD_PX or abs(ry - ly) >= MOVE_THRESHOLD_PX:
            self.events.append(("m_move", rx, ry, self._t()))
            self._last_move = (rx, ry)

    def click(self, button, pressed):
        if self.recording:
            rx, ry = get_real_cursor()
            self.events.append(("m_click", rx, ry, button, bool(pressed), self._t()))

    def scroll(self, dx, dy):
        if self.recording:
            rx, ry = get_real_cursor()
            self.events.append(("m_scroll", rx, ry, dx, dy, self._t()))


# ── player ───────────────────────────────────────────────────────────────────

class Player:
    """Plays events on a background thread.

    on_loop(i, total) – start of loop i (1-based); total 0 = forever.
    on_finish(stopped) – stopped is True if stop() ended it early.
    speed / loop / loop_count are read at the start of every loop, so they
    can be changed while playing.
    """

    def __init__(self, on_loop=None, on_finish=None):
        self.on_loop = on_loop or (lambda i, total: None)
        self.on_finish = on_finish or (lambda stopped: None)
        self.speed = 1.0
        self.loop = False
        self.loop_count = 0          # 0 = forever (when loop is on)
        self.playing = False
        self.loop_index = 0
        self._thread = None
        self._kb = keyboard.Controller()

    def play(self, events, origin):
        if self.playing or not events:
            return False
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(1.0)
        self.playing = True
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="macro-player",
                                        args=(list(events), origin))
        self._thread.start()
        return True

    def stop(self):
        self.playing = False

    def _run(self, events, origin):
        vs = virtual_screen()
        if origin is None:
            ox = oy = 0
        else:
            cx, cy = get_real_cursor()
            ox, oy = cx - origin[0], cy - origin[1]

        held_keys, held_buttons = set(), set()
        cancel = lambda: not self.playing
        stopped = False
        self.loop_index = 0
        try:
            while True:
                self.loop_index += 1
                total = self.loop_count if self.loop else 1
                self.on_loop(self.loop_index, total)
                speed = max(0.01, float(self.speed))
                t0 = time.perf_counter()
                for ev in events:
                    if not precise_sleep(t0 + ev[-1] / speed, cancel):
                        stopped = True
                        break
                    self._do(ev, ox, oy, vs, held_keys, held_buttons)
                if stopped or not self.playing:
                    stopped = True
                    break
                if not self.loop or (self.loop_count and self.loop_index >= self.loop_count):
                    break
        except Exception:
            log_error("macro playback error")
        finally:
            self._release_all(held_keys, held_buttons)
            self.playing = False
            self.on_finish(stopped)

    def _do(self, ev, ox, oy, vs, held_keys, held_buttons):
        kind = ev[0]
        if kind in MOUSE_TYPES:
            set_cursor(*clamp_to_screen(int(ev[1]) + ox, int(ev[2]) + oy, vs))
            if kind == "m_click":
                down, up = button_flags(ev[3])
                if ev[4]:
                    send_mouse(down)
                    held_buttons.add(ev[3])
                else:
                    send_mouse(up)
                    held_buttons.discard(ev[3])
            elif kind == "m_scroll":
                scroll(ev[3], ev[4])
        elif kind in ("k_down", "k_up"):
            key = key_from_str(ev[1])
            if key is None:
                return
            try:
                if kind == "k_down":
                    self._kb.press(key)
                    held_keys.add(ev[1])
                else:
                    self._kb.release(key)
                    held_keys.discard(ev[1])
            except Exception:
                pass

    def _release_all(self, held_keys, held_buttons):
        """Don't leave keys or buttons stuck down if playback stops mid-press."""
        for k in held_keys:
            try:
                self._kb.release(key_from_str(k))
            except Exception:
                pass
        for b in held_buttons:
            send_mouse(button_flags(b)[1])
