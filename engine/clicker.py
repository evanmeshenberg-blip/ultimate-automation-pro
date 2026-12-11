"""Auto-clicker engine. No tkinter here: the UI listens through callbacks.

on_count(total_clicks, cps)  – called at most every 50 ms while clicking,
                               and once when clicking stops.
on_state(text)               – "RUNNING", "IDLE", "LIMIT REACHED",
                               "NO POINT SET" or "Error: …".
"""
import random
import threading
import time
from collections import deque

from pynput import keyboard

from engine.input import precise_sleep, set_cursor, winclick
from log import log, log_error

MODES = ("Cursor", "Fixed point", "Point list")

EXTRA_KEYS = {
    "Space":   keyboard.Key.space,
    "Shift":   keyboard.Key.shift,
    "Control": keyboard.Key.ctrl,
    "Enter":   keyboard.Key.enter,
}

_REPORT_EVERY = 0.05    # seconds between on_count calls
_RESYNC_AFTER = 0.05    # if this far behind schedule, stop trying to catch up


class Clicker:
    def __init__(self, on_count=None, on_state=None):
        self.on_count = on_count or (lambda clicks, cps: None)
        self.on_state = on_state or (lambda text: None)

        # settings (plain values, safe to read from the click thread)
        self.interval    = 0.001
        self.limit       = 0          # 0 = unlimited
        self.button      = "Left"
        self.extra_key   = "None"
        self.random_pct  = 0          # 0–50: delay = interval * (1 ± pct%)
        self.mode        = "Cursor"
        self.fixed_point = None       # (x, y)
        self.points      = []         # [(x, y), …] for "Point list"

        self.running      = False
        self.total_clicks = 0
        self.cps          = 0
        self._cps_times   = deque()   # only touched by the click thread
        self._wake        = threading.Event()
        self._kb          = keyboard.Controller()
        self._blocked_logged = False

        threading.Thread(target=self._loop, daemon=True, name="clicker").start()

    # ── control ─────────────────────────────────────────────────────────────
    def configure(self, **settings):
        for k, v in settings.items():
            if not hasattr(self, k) or k.startswith("_"):
                raise AttributeError(f"Unknown clicker setting {k!r}")
            setattr(self, k, v)

    def can_start(self):
        if self.mode == "Fixed point" and not self.fixed_point:
            return False
        if self.mode == "Point list" and not self.points:
            return False
        return True

    def start(self):
        if self.running:
            return True
        if not self.can_start():
            self.on_state("NO POINT SET")
            return False
        self.running = True
        self._wake.set()
        self.on_state("RUNNING")
        return True

    def stop(self, state="IDLE"):
        if self.running:
            self.running = False
            self._wake.set()
            self.on_state(state)

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def reset(self):
        self.total_clicks = 0
        self.cps = 0
        self.on_count(0, 0)

    def next_delay(self):
        p = self.random_pct / 100.0
        if p <= 0:
            return self.interval
        return max(0.0, self.interval * (1 + random.uniform(-p, p)))

    # ── click thread ────────────────────────────────────────────────────────
    def _loop(self):
        next_t = None
        idx = 0
        last_report = 0.0
        not_running = lambda: not self.running
        while True:
            if not self.running:
                if next_t is not None:            # just stopped
                    next_t = None
                    self._cps_times.clear()
                    self.cps = 0
                    self.on_count(self.total_clicks, 0)
                self._wake.wait(0.1)
                self._wake.clear()
                continue
            try:
                if next_t is None:                # just started
                    next_t = time.perf_counter()
                    idx = 0

                if self.mode == "Fixed point" and self.fixed_point:
                    set_cursor(*self.fixed_point)
                elif self.mode == "Point list" and self.points:
                    pts = self.points
                    set_cursor(*pts[idx % len(pts)])
                    idx += 1

                if not winclick(self.button) and not self._blocked_logged:
                    self._blocked_logged = True
                    log("SendInput rejected a click (target window may be elevated)")

                if self.extra_key != "None":
                    target = EXTRA_KEYS.get(self.extra_key, self.extra_key)
                    self._kb.press(target)
                    self._kb.release(target)

                self.total_clicks += 1
                now = time.perf_counter()
                self._cps_times.append(now)
                while self._cps_times and now - self._cps_times[0] > 1.0:
                    self._cps_times.popleft()
                self.cps = len(self._cps_times)

                if 0 < self.limit <= self.total_clicks:
                    self.running = False
                    self.on_count(self.total_clicks, self.cps)
                    self.on_state("LIMIT REACHED")
                    continue

                if now - last_report >= _REPORT_EVERY:
                    last_report = now
                    self.on_count(self.total_clicks, self.cps)

                next_t += self.next_delay()
                if time.perf_counter() - next_t > _RESYNC_AFTER:
                    next_t = time.perf_counter()
                precise_sleep(next_t, cancel=not_running)
            except Exception as e:
                log_error("clicker loop error")
                self.on_state(f"Error: {e}")
                time.sleep(0.5)
