"""Win32 mouse input (SendInput), cursor helpers, precise timing, failsafe."""
import ctypes
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    winmm = ctypes.WinDLL("winmm")
except OSError:          # pragma: no cover
    winmm = None

# ── Win32 constants ──────────────────────────────────────────────────────────
INPUT_MOUSE            = 0
MOUSEEVENTF_MOVE       = 0x0001
MOUSEEVENTF_LEFTDOWN   = 0x0002
MOUSEEVENTF_LEFTUP     = 0x0004
MOUSEEVENTF_RIGHTDOWN  = 0x0008
MOUSEEVENTF_RIGHTUP    = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP   = 0x0040
MOUSEEVENTF_WHEEL      = 0x0800
MOUSEEVENTF_HWHEEL     = 0x1000
MOUSEEVENTF_ABSOLUTE   = 0x8000
WHEEL_DELTA            = 120

SM_XVIRTUALSCREEN  = 76
SM_YVIRTUALSCREEN  = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

_BUTTON_FLAGS = {
    "left":   (MOUSEEVENTF_LEFTDOWN,   MOUSEEVENTF_LEFTUP),
    "right":  (MOUSEEVENTF_RIGHTDOWN,  MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}

# ── SendInput structures ─────────────────────────────────────────────────────
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx",          wintypes.LONG),
                ("dy",          wintypes.LONG),
                ("mouseData",   wintypes.DWORD),
                ("dwFlags",     wintypes.DWORD),
                ("time",        wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk",         wintypes.WORD),
                ("wScan",       wintypes.WORD),
                ("dwFlags",     wintypes.DWORD),
                ("time",        wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg",    wintypes.DWORD),
                ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
user32.GetSystemMetrics.restype = ctypes.c_int


def send_mouse(flags, data=0):
    """Send one mouse event via SendInput. Returns True if Windows accepted it
    (False usually means UIPI blocked it, e.g. the target runs as admin)."""
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(0, 0, int(data) & 0xFFFFFFFF, flags, 0, 0)
    return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1


def button_flags(btn_name):
    """(down, up) flags for "Left"/"Right"/"Middle" or pynput's "Button.left"."""
    name = str(btn_name).lower()
    for key, flags in _BUTTON_FLAGS.items():
        if key in name:
            return flags
    return _BUTTON_FLAGS["left"]


def winclick(btn_name):
    """Click (down + up) the given button at the current cursor position."""
    down, up = button_flags(btn_name)
    ok = send_mouse(down)
    return send_mouse(up) and ok


def scroll(dx=0, dy=0):
    """Scroll by pynput-style notches (1 = one wheel click)."""
    if dy:
        send_mouse(MOUSEEVENTF_WHEEL, int(dy * WHEEL_DELTA))
    if dx:
        send_mouse(MOUSEEVENTF_HWHEEL, int(dx * WHEEL_DELTA))


# ── cursor / screen ──────────────────────────────────────────────────────────

def get_real_cursor():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def set_cursor(x, y):
    user32.SetCursorPos(int(x), int(y))


def virtual_screen():
    """(x, y, width, height) of the whole virtual desktop (all monitors)."""
    gsm = user32.GetSystemMetrics
    return (gsm(SM_XVIRTUALSCREEN), gsm(SM_YVIRTUALSCREEN),
            gsm(SM_CXVIRTUALSCREEN), gsm(SM_CYVIRTUALSCREEN))


def clamp_to_screen(x, y, vs=None):
    vx, vy, vw, vh = vs or virtual_screen()
    return (max(vx, min(vx + vw - 1, int(x))),
            max(vy, min(vy + vh - 1, int(y))))


# ── timing ───────────────────────────────────────────────────────────────────

_SPIN_WINDOW = 0.002     # last 2 ms are spun on perf_counter()
_MAX_CHUNK   = 0.05      # long sleeps are chunked so cancel() is checked often


def precise_sleep(until, cancel=None):
    """Sleep until time.perf_counter() >= until.

    Sleeps normally while more than 2 ms remain, then spins. If cancel is
    given it is checked regularly; returns False if it returned True first.
    """
    while True:
        if cancel is not None and cancel():
            return False
        remaining = until - time.perf_counter()
        if remaining <= 0:
            return True
        if remaining > _SPIN_WINDOW:
            time.sleep(min(remaining - _SPIN_WINDOW, _MAX_CHUNK))
        else:
            time.sleep(0)        # yield, but keep spinning


def timer_begin():
    """Ask Windows for 1 ms timer resolution (pair with timer_end)."""
    try:
        winmm.timeBeginPeriod(1)
    except Exception:
        pass


def timer_end():
    try:
        winmm.timeEndPeriod(1)
    except Exception:
        pass


# ── failsafe ─────────────────────────────────────────────────────────────────

def at_failsafe_corner():
    """True if the cursor is in the top-left corner of the virtual screen."""
    x, y = get_real_cursor()
    vx, vy, _, _ = virtual_screen()
    return x <= vx and y <= vy


class Failsafe:
    """Background thread: while is_active() is true, calls on_trigger() once
    when the cursor is pushed into the top-left corner of the virtual screen."""

    def __init__(self, is_active, on_trigger, interval=0.02):
        self._is_active = is_active
        self._on_trigger = on_trigger
        self._interval = interval
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="failsafe")

    def start(self):
        self._thread.start()
        return self

    def _run(self):
        while True:
            try:
                if self._is_active() and at_failsafe_corner():
                    self._on_trigger()
                    # wait until it's no longer active so it fires once
                    while self._is_active():
                        time.sleep(self._interval)
            except Exception:
                pass
            time.sleep(self._interval)
