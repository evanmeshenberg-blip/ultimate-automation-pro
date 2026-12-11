"""Paths, app-level config (config.json) and profiles (profiles/<name>.json).

config.json only holds app-level values (last_profile, mini_pos). Every
clicker / macro setting lives in a profile, together with its macro.
"""
import json
import os
import re
import sys

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE     = os.path.join(BASE_DIR, "config.json")
PROFILES_DIR    = os.path.join(BASE_DIR, "profiles")
DEFAULT_PROFILE = "Default"

CLICK_MODES   = ("Cursor", "Fixed point", "Point list")
HOTKEY_MODES  = ("Toggle", "Hold")
MAX_RANDOM_PCT = 50

DEFAULT_SETTINGS = {
    "click_interval":   "0.001",
    "click_limit":      "0",
    "click_button":     "Left",
    "secondary_key":    "None",
    "random_pct":       0,
    "click_mode":       "Cursor",
    "fixed_point":      None,
    "click_points":     [],
    "clicker_key":      None,
    "clicker_key_mode": "Toggle",
    "macro_key":        None,
    "playback_speed":   1.0,
    "loop":             False,
    "loop_count":       0,
}
# Keys that older versions stored directly in config.json
_LEGACY_KEYS = set(DEFAULT_SETTINGS) | {"randomize"}


# ── JSON helpers ─────────────────────────────────────────────────────────────

def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


# ── config.json ──────────────────────────────────────────────────────────────

def load():
    """Return config.json as a dict ({} if missing or unreadable)."""
    try:
        data = _read_json(CONFIG_FILE)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data):
    _write_json(CONFIG_FILE, data)


def update(**values):
    data = load()
    data.update(values)
    save(data)


# ── settings ─────────────────────────────────────────────────────────────────

def _point(p):
    try:
        return [int(p[0]), int(p[1])]
    except (TypeError, ValueError, IndexError):
        return None


def normalize_settings(raw):
    """Fill in defaults, fix types and migrate old keys (randomize → random_pct)."""
    s = dict(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return s
    for k in DEFAULT_SETTINGS:
        if k in raw:
            s[k] = raw[k]
    if "random_pct" not in raw and raw.get("randomize"):
        s["random_pct"] = 10

    s["click_interval"] = str(s["click_interval"] if s["click_interval"] is not None else "0.001")
    s["click_limit"]    = str(s["click_limit"] if s["click_limit"] is not None else "0")
    if s["click_button"] not in ("Left", "Right", "Middle"):
        s["click_button"] = "Left"
    try:
        s["random_pct"] = max(0, min(MAX_RANDOM_PCT, int(s["random_pct"])))
    except (TypeError, ValueError):
        s["random_pct"] = 0
    if s["click_mode"] not in CLICK_MODES:
        s["click_mode"] = "Cursor"
    if s["clicker_key_mode"] not in HOTKEY_MODES:
        s["clicker_key_mode"] = "Toggle"
    s["fixed_point"]  = _point(s["fixed_point"]) if s["fixed_point"] else None
    s["click_points"] = [p for p in map(_point, s["click_points"] or []) if p]
    try:
        s["playback_speed"] = max(0.1, min(10.0, float(s["playback_speed"])))
    except (TypeError, ValueError):
        s["playback_speed"] = 1.0
    s["loop"] = bool(s["loop"])
    try:
        s["loop_count"] = max(0, int(s["loop_count"]))
    except (TypeError, ValueError):
        s["loop_count"] = 0
    for k in ("clicker_key", "macro_key"):
        if not isinstance(s[k], str) or s[k] in ("", "None"):
            s[k] = None
    return s


# ── profiles ─────────────────────────────────────────────────────────────────

_NAME_RE = re.compile(r"^[\w][\w \-]{0,39}$")
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL",
                   *(f"COM{i}" for i in range(1, 10)),
                   *(f"LPT{i}" for i in range(1, 10))}


def valid_profile_name(name):
    return (bool(_NAME_RE.match(name)) and name == name.strip()
            and name.upper() not in _RESERVED_NAMES)


def profile_path(name):
    return os.path.join(PROFILES_DIR, name + ".json")


def list_profiles():
    try:
        names = [f[:-5] for f in os.listdir(PROFILES_DIR)
                 if f.lower().endswith(".json")]
    except OSError:
        return []
    return sorted(names, key=str.lower)


def find_profile(name):
    """Existing profile whose name matches case-insensitively, else None."""
    for n in list_profiles():
        if n.lower() == name.lower():
            return n
    return None


def load_profile(name):
    """Return (settings, macro_data). macro_data is the raw v2 dict or None."""
    data = _read_json(profile_path(name))
    if not isinstance(data, dict):
        raise ValueError(f"Profile {name!r} is not a JSON object")
    return normalize_settings(data.get("settings")), data.get("macro")


def save_profile(name, settings, macro_data=None):
    os.makedirs(PROFILES_DIR, exist_ok=True)
    _write_json(profile_path(name), {
        "version":  1,
        "settings": normalize_settings(settings),
        "macro":    macro_data,
    })


def delete_profile(name):
    os.remove(profile_path(name))


def init_profiles():
    """Create profiles/ (migrating old config.json settings into "Default" on
    first run), strip legacy keys from config.json, and return the profile
    to open."""
    os.makedirs(PROFILES_DIR, exist_ok=True)
    cfg = load()
    names = list_profiles()
    if not names:
        save_profile(DEFAULT_PROFILE, normalize_settings(cfg))
        names = [DEFAULT_PROFILE]

    last = cfg.get("last_profile")
    if last not in names:
        last = DEFAULT_PROFILE if DEFAULT_PROFILE in names else names[0]

    new_cfg = {k: v for k, v in cfg.items() if k not in _LEGACY_KEYS}
    new_cfg["last_profile"] = last
    if new_cfg != cfg:
        save(new_cfg)
    return last
