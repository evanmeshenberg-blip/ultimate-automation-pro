"""Global keyboard/mouse listeners, hotkey bindings and the clash check.

HotkeyManager owns the pynput listeners. Keys bound to a name ("clicker",
"macro") fire that name's callbacks; reserved keys fire "stop" or "record".
Every other event goes to the raw handler (the macro Recorder), so hotkeys
never show up in recordings.

Keys are stored as strings: "Key.f6", "'a'", or "<96>" (virtual-key code).
"""
import threading

from pynput import keyboard, mouse

from log import log_error

# Reserved keys: key id → action. They can't be bound to anything else.
RESERVED = {
    "Key.esc": "stop",
    "Key.f12": "stop",
    "']'":     "record",
}


# ── key <-> string helpers ───────────────────────────────────────────────────

def key_to_str(key):
    """Stable string for a pynput key (compatible with old config/macro files)."""
    if isinstance(key, keyboard.Key):
        return str(key)
    char = getattr(key, "char", None)
    vk = getattr(key, "vk", None)
    if char and char.isprintable():
        return repr(char)
    if vk is not None:
        return f"<{vk}>"
    return str(key)


def key_from_str(s):
    """Inverse of key_to_str. Returns a pynput Key/KeyCode, or None."""
    if not s or s == "None":
        return None
    s = str(s)
    if s.startswith("Key."):
        return getattr(keyboard.Key, s[4:], None)
    if s.startswith("<") and s.endswith(">") and s[1:-1].isdigit():
        return keyboard.KeyCode.from_vk(int(s[1:-1]))
    if len(s) >= 3 and s[0] == s[-1] and s[0] in "'\"":
        s = s[1:-1]
    if len(s) == 1:
        return keyboard.KeyCode.from_char(s)
    return None


def key_id(key):
    """Comparison id: key_to_str, with letters lower-cased."""
    s = key if isinstance(key, str) else key_to_str(key)
    if len(s) == 3 and s[0] == s[-1] and s[0] in "'\"":
        return f"'{s[1].lower()}'"
    return s


def key_label(key):
    """Short display name, e.g. F6, A, SPACE, VK96."""
    if key is None:
        return ""
    s = key if isinstance(key, str) else key_to_str(key)
    if s.startswith("Key."):
        return s[4:].upper()
    if s.startswith("<") and s.endswith(">"):
        return "VK" + s[1:-1]
    if len(s) >= 3 and s[0] == s[-1] and s[0] in "'\"":
        return s[1:-1].upper()
    return s.upper()


# ── manager ──────────────────────────────────────────────────────────────────

class HotkeyManager:
    def __init__(self):
        self._bindings = {}      # name -> key string (key_to_str form) or None
        self._handlers = {}      # name -> (press_cb, release_cb)
        self._raw = None         # Recorder-like: key_down/key_up/move/click/scroll
        self._capture = None     # (name, on_done, on_reject)
        self._down = set()       # key ids held right now (to drop auto-repeat)
        self._swallow = set()    # key ids whose next release is ignored
        self._lock = threading.Lock()
        self._listeners = []

    # ── bindings ────────────────────────────────────────────────────────────
    def on(self, name, press=None, release=None):
        self._handlers[name] = (press, release)

    def set_raw_handler(self, handler):
        self._raw = handler

    def binding(self, name):
        return self._bindings.get(name)

    def bind(self, name, key):
        """Bind name to a key (pynput key, key string, or None to clear)."""
        if key is None or key == "None":
            self._bindings[name] = None
        else:
            self._bindings[name] = key if isinstance(key, str) else key_to_str(key)

    def clash(self, name, key):
        """Why key can't be bound to name: "reserved", the other binding's
        name, or None if it's free."""
        kid = key_id(key)
        if kid in RESERVED:
            return "reserved"
        for other, bound in self._bindings.items():
            if other != name and bound and key_id(bound) == kid:
                return other
        return None

    def is_hotkey(self, key):
        kid = key_id(key)
        return kid in RESERVED or any(
            b and key_id(b) == kid for b in self._bindings.values())

    # ── capture ("press any key…") ──────────────────────────────────────────
    @property
    def capturing(self):
        return self._capture[0] if self._capture else None

    def capture(self, name, on_done, on_reject):
        """Bind the next key press to name. on_done(key) on success.
        on_reject(key, why): why is "cancel" (Esc), "reserved" or the name
        of the binding that already uses the key; capture keeps waiting
        unless why is "cancel"."""
        with self._lock:
            self._capture = (name, on_done, on_reject)

    def cancel_capture(self):
        with self._lock:
            self._capture = None

    # ── listeners ───────────────────────────────────────────────────────────
    def start(self):
        kl = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        ml = mouse.Listener(on_move=self._on_move, on_click=self._on_click,
                            on_scroll=self._on_scroll)
        kl.daemon = ml.daemon = True
        kl.start()
        ml.start()
        self._listeners = [kl, ml]

    def stop(self):
        for listener in self._listeners:
            listener.stop()

    def _fire(self, name, pressed):
        cbs = self._handlers.get(name)
        cb = cbs and cbs[0 if pressed else 1]
        if cb:
            cb()

    def _bound_names(self, kid):
        return [n for n, b in self._bindings.items() if b and key_id(b) == kid]

    # Every callback is wrapped: an exception would kill the pynput listener.
    def _on_press(self, key, injected=False):
        try:
            kid = key_id(key)
            repeat = kid in self._down
            self._down.add(kid)

            with self._lock:
                cap = self._capture
                if cap and not repeat:
                    name, on_done, on_reject = cap
                    self._swallow.add(kid)
                    if kid == "Key.esc":
                        self._capture = None
                        why = "cancel"
                    else:
                        why = self.clash(name, kid)
                        if not why:
                            self._capture = None
                            self._bindings[name] = key_to_str(key)
            if cap:
                if not repeat:
                    (on_reject(key, why) if why else on_done(key))
                return

            action = RESERVED.get(kid)
            if action:
                if not repeat:
                    self._fire(action, True)
                return

            names = self._bound_names(kid)
            if names:
                if not repeat:
                    for n in names:
                        self._fire(n, True)
                return

            if self._raw is not None and not injected:
                self._raw.key_down(key_to_str(key))
        except Exception:
            log_error("hotkey press handler failed")

    def _on_release(self, key, injected=False):
        try:
            kid = key_id(key)
            self._down.discard(kid)
            if kid in self._swallow:
                self._swallow.discard(kid)
                return
            if kid in RESERVED:
                return
            names = self._bound_names(kid)
            if names:
                for n in names:
                    self._fire(n, False)
                return
            if self._raw is not None and not injected:
                self._raw.key_up(key_to_str(key))
        except Exception:
            log_error("hotkey release handler failed")

    def _on_move(self, x, y, injected=False):
        try:
            if self._raw is not None and not injected:
                self._raw.move()
        except Exception:
            log_error("mouse move handler failed")

    def _on_click(self, x, y, button, pressed, injected=False):
        try:
            if self._raw is not None and not injected:
                self._raw.click(str(button), pressed)
        except Exception:
            log_error("mouse click handler failed")

    def _on_scroll(self, x, y, dx, dy, injected=False):
        try:
            if self._raw is not None and not injected:
                self._raw.scroll(dx, dy)
        except Exception:
            log_error("mouse scroll handler failed")
