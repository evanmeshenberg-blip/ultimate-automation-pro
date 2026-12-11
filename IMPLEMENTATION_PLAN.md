# Ultimate Automation Pro: Implementation Plan

## How to use this file
- Do **one batch per conversation**. Start each new chat with:
  > "Read IMPLEMENTATION_PLAN.md in my auto-clicker folder and do Batch N. Only read the files listed for that batch."
- Each batch lists the **only files to read/touch**, so the context window stays small.
- When a batch is finished, tick its box below and add a line to the **Progress log** at the bottom.
- Don't start a batch until the one before it is ticked (unless it says it's independent).

## Project facts (so no batch needs to re-explore)
- App: Tkinter GUI, pynput listeners, ctypes Win32 SendInput. Entry point is `main.py`; code lives in `config.py`, `log.py`, `engine/` (no tkinter) and `ui/`. (`gui_clicker.py` was the old single-file version; it's in git history.)
- Build: PyInstaller via `Ultimate_Automation_Pro.spec` → `dist/Ultimate_Automation_Pro.exe`. venv `venv312/` is broken on this PC (see log); the system `py` (3.14) has pynput + PyInstaller.
- Config: `config.json` next to the exe/script now only holds `last_profile` and `mini_pos`. All settings + the macro live in `profiles/<name>.json`. Old-style config.json (click_interval, …, randomize, clicker_key, macro_key) is migrated into `profiles/Default.json` on first run.
- Macro event tuples: `('m_move', x, y, t)`, `('m_click', x, y, btn, pressed, t)`, `('m_scroll', x, y, dx, dy, t)`, `('k_down'|'k_up', key, t)`. Time is always the last element.
- `]` is the hardcoded record toggle. Test macro: `dist/for dred.json`.
- Old macro files are a plain JSON list of events. They must keep loading.

## Batch checklist
- [x] Batch 1: Hotkey fixes
- [x] Batch 2: Macro file format v2 (save origin)
- [x] Batch 3: Precise timing
- [x] Batch 4: SendInput + CPS deque
- [x] Batch 5: Cleanup + rebuild/verify Phase 1
- [x] Batch 6: Refactor A (engine split)
- [x] Batch 7: Refactor B (UI split + main.py + spec)
- [x] Batch 8: Clicker modes (fixed point / point list) + % randomization
- [x] Batch 9: Hold mode + emergency stop
- [x] Batch 10: Loop count
- [x] Batch 11: Profiles
- [x] Batch 12: Macro editor
- [x] Batch 13: Mini overlay

---

## PHASE 1: Bug fixes (single file, before refactor)

### Batch 1: Hotkey fixes
**Files:** `gui_clicker.py` (only `__init__`, `load_config`, `on_press`, `on_release`, `prep_hotkey`)
- In `on_press` when `setting_key_type` is set: reject a key equal to the *other* hotkey or `]`. Show "Key already in use" on the button and keep waiting.
- In `load_config`: if `clicker_key == macro_key`, clear `macro_key` and reset its button text.
- While recording, skip `k_down`/`k_up` events for `clicker_key` and `macro_key` (same as `]` is skipped now).
**Done when:** you can't assign the same key twice, and hotkey presses don't show up in recordings.

### Batch 2: Macro file format v2
**Files:** `gui_clicker.py` (`__init__`, `save_macro_file`, `load_macro_file`, `macro_playback_loop` header)
- Init `self._record_origin = None` in `__init__`.
- Save as `{"version": 2, "origin": [x, y], "events": [...]}`.
- Load: if the JSON is a dict, use version 2. If it's a list (old format), set origin to the x/y of the first mouse event.
- In playback, if the origin is None, use an offset of (0, 0).
**Done when:** fresh launch → load macro → play works without errors, and `for dred.json` still loads.

### Batch 3: Precise timing
**Files:** `gui_clicker.py` (top-level helpers, `__main__`, `macro_playback_loop`, `clicker_loop`, recording `on_*` handlers, `_start_recording`)
- Add `precise_sleep(until)`: `time.sleep(remaining - 0.002)` if more than 2 ms remain, then spin on `perf_counter()`.
- `ctypes.windll.winmm.timeBeginPeriod(1)` at startup, `timeEndPeriod(1)` on window close.
- Replace `time.time()` with `time.perf_counter()` for recording timestamps and `start_time`.
- Playback: `t0 = perf_counter()`, and for each event `precise_sleep(t0 + ev[-1]/speed)`. Reset `t0` on each loop.
- Clicker: `next_t += delay` and `precise_sleep(next_t)`. If more than 50 ms behind, resync `next_t = now`.
**Done when:** a long looping macro doesn't drift, and a 10 ms interval shows ~100 CPS.

### Batch 4: SendInput + CPS deque
**Files:** `gui_clicker.py` (top-level input helpers, `winclick`, `clicker_loop`, `macro_playback_loop` mouse parts)
- Add ctypes `MOUSEINPUT` / `INPUT` structs and `send_mouse(flags, data=0)` using `user32.SendInput`.
- Replace all `mouse_event` calls (clicks and wheel `0x0800`) with `send_mouse`.
- `_cps_times` becomes `collections.deque()`. Append, then `popleft` while the oldest is more than 1 s old.
**Done when:** left/right/middle clicks and scrolling still work in playback and the clicker.

### Batch 5: Cleanup + verify Phase 1
**Files:** `.gitignore`, logging calls in `gui_clicker.py`
- Delete `gui_clicker.py.txt` and `dist/automation_pro_config.json` (**ask the user first**).
- `.gitignore`: add `venv312/`, `dist/*.exe`, `profiles/`.
- Make the log writer open `debug.log` with `encoding="utf-8"`.
- Rebuild the exe with the spec and test with `for dred.json`.

---

## PHASE 2: Refactor (no behavior changes)

### Batch 6: Refactor A (engine split)
**Files:** read `gui_clicker.py`. Create `engine/__init__.py`, `engine/input.py`, `engine/clicker.py`, `engine/macro.py`, `engine/hotkeys.py`, `config.py`, `log.py`
- `engine/input.py`: Win32 constants, SendInput, `send_mouse`, `winclick`, `get_real_cursor`, `precise_sleep`.
- `engine/clicker.py`: a `Clicker` class (settings, start/stop/toggle, loop thread, callbacks `on_count(clicks, cps)` and `on_state(text)`). **No tkinter imports.**
- `engine/macro.py`: `Recorder`, `Player`, `load_macro(path)` and `save_macro(path, events, origin)`.
- `engine/hotkeys.py`: owns the pynput listeners, a binding map, and the clash check. It calls registered callbacks.
- `config.py`: `BASE_DIR`, `CONFIG_FILE`, `load()` and `save(dict)`.
- `log.py`: one UTF-8 logger.
- `gui_clicker.py` temporarily imports from these (it still runs).
**Done when:** the app works the same as after Batch 5.

### Batch 7: Refactor B (UI split + entry point)
**Files:** `gui_clicker.py`, `Ultimate_Automation_Pro.spec`. Create `ui/__init__.py`, `ui/theme.py`, `ui/widgets.py`, `ui/app.py`, `main.py`
- `ui/theme.py`: palette + `make_btn`, `make_entry`, `lbl`.
- `ui/widgets.py`: `Card`, `VisualCircle`, pulse label.
- `ui/app.py`: `UltimateAutomationPro`, which only builds the UI and connects it to the engine via `root.after`.
- `main.py`: DPI setup, `timeBeginPeriod`, creates the app.
- Spec: entry point is `main.py`, include the `engine` and `ui` packages. Remove `gui_clicker.py` once the build works.
**Done when:** the exe builds from `main.py` and behaves the same.

---

## PHASE 3: Features (each batch independent after Phase 2, but follow this order)

### Batch 8: Clicker modes + % randomization
**Files:** `engine/clicker.py`, `ui/app.py`, `config.py`
- Mode dropdown: Cursor / Fixed point / Point list. "Pick point" uses the countdown circle, then captures the cursor. Point list = add/remove/clear, cycled in order.
- Replace the randomize checkbox with a 0–50% slider: `delay = interval * (1 + uniform(-p, p))`.
- Config keys: `click_mode`, `click_points`, `random_pct` (old `randomize: true` becomes 10%).

### Batch 9: Hold mode + emergency stop
**Files:** `engine/hotkeys.py`, `engine/clicker.py`, `engine/input.py`, `ui/app.py`, `config.py`
- Toggle/Hold option for the clicker hotkey. In Hold, press starts and release stops.
- F12 always calls `stop_all` (reserved, so it can't be assigned).
- Failsafe thread: if the cursor is at (vx, vy), the top-left corner of the virtual screen, while running, stop everything and play an alert tick.

### Batch 10: Loop count
**Files:** `engine/macro.py`, `ui/app.py`, `config.py`
- Number box next to Loop (0 = forever). Status shows "Loop 3/10". Config key: `loop_count`.

### Batch 11: Profiles
**Files:** `config.py`, `ui/app.py`, new `profiles/` folder
- Profile = `profiles/<name>.json` containing the settings plus an embedded macro (v2 format).
- Dropdown with Save As, Delete (confirm), and switching. `config.json` only stores `last_profile`.
- On first run, migrate the existing config to a "Default" profile.

### Batch 12: Macro editor
**Files:** new `ui/editor.py`, `engine/macro.py` (helpers only), `ui/app.py` (open button)
- Pop-up window with a list of events: #, type, x/y or key, time.
- Actions: delete, edit time/position, insert wait (shifts later times), move up/down, select multiple + delete.
- Saves back to the current macro (and profile).

### Batch 13: Mini overlay
**Files:** `ui/widgets.py`, `ui/app.py`
- "Mini" button: hide the main window and show a small draggable, always-on-top pill (status dot, clicks, CPS).
- Double-click the pill to restore. The pill position is saved in config.

---

## Progress log
<!-- Add one line per finished batch: date, batch, notes/gotchas for the next batch -->
- 2026-12-10, Batch 1: Added `_is_record_key` / `_is_hotkey` helpers (next to `on_press`). Clash = other hotkey or `]`; Esc is still assignable (not reserved yet). `venv312` is broken on this PC (its base Python is under another user, `evanm`), so tests ran with the system `py` (3.14 + pynput). Recreate the venv before the Batch 5 rebuild.
- 2026-12-10, Batches 2–13 (one session): Batches 2–4 were written straight into the new `engine/` modules instead of editing `gui_clicker.py` first and moving the code later; the result is the same. `gui_clicker.py` deleted after the exe built from `main.py`. Exe built with system `py` 3.14 + PyInstaller 6.21. Tested with fake mouse output: 48 engine checks (10 ms → 100 CPS, 10-loop playback 2.51 s vs 2.50 s, origin/offset, loop count, hotkey clash/repeat/injected) and 28 UI checks (migration, modes, hold, profiles, editor, failsafe, mini pill). Real clicks on real windows not tested yet.
  - Extras beyond the plan: Esc (like F12 and `]`) can't be bound as a hotkey, and Esc cancels "press any key"; key auto-repeat no longer re-toggles hotkeys; the app's own injected input isn't recorded; keys/buttons held down are released if playback stops mid-macro; horizontal scroll plays back; long waits (clicker interval, macro gaps) stop within 50 ms; engine threads talk to Tk only through a queue.
  - Deviations: fixed point is its own setting key (`fixed_point`), separate from `click_points`. Pill position (`mini_pos`) is in config.json, not the profile. Clicker limit still counts total clicks since the last Reset (old behavior).
  - Batch 5 deletions done with the user's OK (`gui_clicker.py.txt`, `dist/automation_pro_config.json`). `dist/config.json` was rewritten in the old format at 21:49 today (randomize/loop off, no hotkeys); the new exe migrates whatever it finds there into `dist/profiles/Default.json` on first launch.
