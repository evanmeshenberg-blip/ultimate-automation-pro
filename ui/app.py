"""Main window: builds the UI and connects it to the engine.

Engine threads never touch Tk. They post callables with self._ui(), and the
Tk main loop runs them (drained every 15 ms).
"""
import os
import queue
import threading
import tkinter as tk
import winsound
from tkinter import filedialog, messagebox

import config
from engine import macro
from engine.clicker import EXTRA_KEYS, MODES, Clicker
from engine.hotkeys import HotkeyManager, key_from_str, key_label
from engine.input import Failsafe, get_real_cursor
from log import log, log_error
from ui.editor import MacroEditor
from ui.theme import (BG, BORDER, CARD, ENTRY_BG, GOLD, GOLD_DIM, GOLD_LT,
                      HOVER, MUTED, RED, RED_BG, RED_HOV, TEXT, lbl,
                      make_btn, make_check, make_combo, make_entry,
                      restyle_btn, setup_styles)
from ui.widgets import Card, MiniPill, PulseLabel, VisualCircle, ask_fields

HOTKEY_DEFAULT_TEXT = "SET HOTKEY  (optional)"
HOTKEY_PREFIX = {"clicker": "CLICKER", "macro": "PLAY"}


def _to_float(s, default):
    try:
        return float(s) if s and s != "." else default
    except ValueError:
        return default


def _to_int(s, default=0):
    s = str(s)
    return int(s) if s.isdigit() else default


class UltimateAutomationPro:
    def __init__(self, root):
        self.root = root
        root.title("Automation Pro")
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        ico = os.path.join(config.BASE_DIR, "icon.ico")
        if os.path.exists(ico):
            try:
                root.iconbitmap(ico)
            except tk.TclError:
                pass

        self._queue = queue.SimpleQueue()
        self._loading = False            # applying settings: don't autosave
        self._save_job = None
        self._countdown_job = None
        self._cd_circle = None
        self._editor = None
        self._failsafe_tripped = False
        self._hold_mode = False
        self.is_waiting = False          # a 3-2-1 countdown is running
        self.profile = None
        self.macro_events = []
        self.macro_origin = None
        self.fixed_point = None
        self.click_points = []
        self.pill = None

        # ── engine ──────────────────────────────────────────────────────────
        self.hotkeys = HotkeyManager()
        self.recorder = macro.Recorder()
        self.clicker = Clicker(
            on_count=lambda c, cps: self._ui(lambda: self._render_count(c, cps)),
            on_state=lambda text: self._ui(lambda: self._render_clicker(text)))
        self.player = macro.Player(
            on_loop=lambda i, n: self._ui(lambda: self._render_loop(i, n)),
            on_finish=lambda stopped: self._ui(lambda: self._render_play_finished(stopped)))

        # ── tk variables ────────────────────────────────────────────────────
        self.click_btn_var   = tk.StringVar(value="Left")
        self.extra_key_var   = tk.StringVar(value="None")
        self.mode_var        = tk.StringVar(value="Cursor")
        self.hotkey_mode_var = tk.StringVar(value="Toggle")
        self.random_var      = tk.IntVar(value=0)
        self.speed_var       = tk.DoubleVar(value=1.0)
        self.loop_var        = tk.BooleanVar(value=False)
        self.profile_var     = tk.StringVar(value="")

        self.vcmd     = (root.register(self._validate_float), "%P")
        self.vcmd_int = (root.register(self._validate_int), "%P")

        setup_styles(root)
        self._build_ui()

        for var in (self.click_btn_var, self.extra_key_var, self.hotkey_mode_var):
            var.trace_add("write", self._setting_changed)
        self.mode_var.trace_add("write", self._mode_changed)

        # ── hotkeys ─────────────────────────────────────────────────────────
        self.hotkeys.set_raw_handler(self.recorder)
        self.hotkeys.on("clicker", press=self._clicker_key_down,
                        release=self._clicker_key_up)
        self.hotkeys.on("macro", press=lambda: self._ui(self.toggle_macro_play))
        self.hotkeys.on("record", press=lambda: self._ui(self.toggle_record))
        self.hotkeys.on("stop", press=self._emergency_stop)

        try:
            name = config.init_profiles()
        except Exception:
            log_error("Profile setup failed")
            name = config.DEFAULT_PROFILE
        self._open_profile(name)

        root.bind_all("<Button-1>", self._drop_focus, add="+")
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.hotkeys.start()
        Failsafe(self._engines_active, self._failsafe_trip).start()
        self._drain_queue()
        log("App started, profile %r", self.profile)

    # ══════════════════════════════════════════════════════════ THREADING ══

    def _ui(self, fn):
        """Run fn on the Tk thread (safe to call from any thread)."""
        self._queue.put(fn)

    def _drain_queue(self):
        for _ in range(200):
            try:
                fn = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log_error("UI callback failed")
        self.root.after(15, self._drain_queue)

    # ══════════════════════════════════════════════════════════ BUILD UI ══

    def _row(self, parent, pady=3):
        f = tk.Frame(parent, bg=parent.cget("bg"))
        f.pack(fill="x", pady=pady)
        return f

    def _build_ui(self):
        root = self.root
        P = dict(padx=14, pady=5)

        # ── title ───────────────────────────────────────────────────────────
        title_f = tk.Frame(root, bg=BG)
        title_f.pack(fill="x", padx=14, pady=(14, 6))
        tk.Label(title_f, text="AUTOMATION", font=("Georgia", 22, "bold"),
                 bg=BG, fg=GOLD).pack(side="left")
        tk.Label(title_f, text=" PRO", font=("Georgia", 22),
                 bg=BG, fg=TEXT).pack(side="left")
        make_btn(title_f, "▭ Mini", self.enter_mini, fg=MUTED, bg=BG,
                 hov=HOVER, font_size=8, pady=1).pack(side="right", anchor="center")

        tk.Frame(root, height=1, bg=BORDER).pack(fill="x", padx=14, pady=(0, 8))

        # ── profile bar ─────────────────────────────────────────────────────
        r = tk.Frame(root, bg=BG)
        r.pack(fill="x", padx=14, pady=(0, 8))
        lbl(r, "Profile:").pack(side="left")
        self.profile_combo = make_combo(r, self.profile_var, [], width=16)
        self.profile_combo.pack(side="left", padx=8)
        self.profile_combo.bind("<<ComboboxSelected>>", self._profile_selected)
        make_btn(r, "Delete", self._profile_delete, fg=RED, bg=BG, hov=RED_HOV,
                 font_size=8, pady=1).pack(side="right")
        make_btn(r, "Save As…", self._profile_save_as, fg=GOLD, bg=BG, hov=HOVER,
                 font_size=8, pady=1).pack(side="right", padx=(0, 6))

        # ── stop all ────────────────────────────────────────────────────────
        make_btn(root, "⏹   STOP ALL  [ESC / F12]", self.stop_all,
                 fg=RED, bg=RED_BG, hov=RED_HOV, bold=True, font_size=9,
                 pady=6).pack(fill="x", padx=14, pady=(0, 8))

        self._build_clicker_card(root, P)
        self._build_macro_card(root, P)

        # ── footer ──────────────────────────────────────────────────────────
        tk.Frame(root, height=1, bg=BORDER).pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(root, text="ESC / F12 = stop all   ·   ] = toggle recording\n"
                            "Failsafe: push the cursor into the top-left corner",
                 font=("Segoe UI", 7), bg=BG, fg=MUTED, justify="center"
                 ).pack(pady=(4, 10))

    def _build_clicker_card(self, root, P):
        cc = Card(root, "⚡  HIGH-SPEED CLICKER", accent=GOLD)
        cc.pack(fill="x", **P)
        ci = cc.inner

        # interval
        r = self._row(ci)
        lbl(r, "Interval (s):").pack(side="left")
        self.delay_entry = make_entry(r, width=9, fg=GOLD_LT, vcmd=self.vcmd)
        self.delay_entry.insert(0, "0.001")
        self.delay_entry.pack(side="left", padx=8)
        self.delay_entry.bind("<KeyRelease>", self._setting_changed)

        # random %
        r = self._row(ci)
        lbl(r, "Random:").pack(side="left")
        tk.Scale(r, from_=0, to=config.MAX_RANDOM_PCT, orient="horizontal",
                 variable=self.random_var, showvalue=0, length=130,
                 bg=GOLD, troughcolor=BORDER, activebackground=GOLD_LT,
                 highlightthickness=0, bd=0, sliderrelief="flat",
                 sliderlength=14, width=10,
                 command=lambda v: self._setting_changed()
                 ).pack(side="left", padx=8)
        self.random_lbl = lbl(r, "±0%", fg=GOLD_LT)
        self.random_lbl.pack(side="left")

        # mouse button + click limit
        r = self._row(ci)
        lbl(r, "Button:").pack(side="left")
        make_combo(r, self.click_btn_var, ["Left", "Right", "Middle"],
                   width=7).pack(side="left", padx=8)
        lbl(r, "Limit:").pack(side="left")
        self.limit_entry = make_entry(r, width=6, fg=GOLD_LT, vcmd=self.vcmd_int)
        self.limit_entry.insert(0, "0")
        self.limit_entry.pack(side="left", padx=6)
        self.limit_entry.bind("<KeyRelease>", self._setting_changed)
        lbl(r, "(0=∞)", size=8).pack(side="left")

        # extra key
        r = self._row(ci)
        lbl(r, "Extra key:").pack(side="left")
        make_combo(r, self.extra_key_var,
                   ["None", *EXTRA_KEYS, "w", "a", "s", "d"],
                   width=10).pack(side="left", padx=8)

        # click mode
        r = self._row(ci)
        lbl(r, "Mode:").pack(side="left")
        make_combo(r, self.mode_var, MODES, width=11).pack(side="left", padx=8)

        self.mode_frame = tk.Frame(ci, bg=CARD)
        self.mode_frame.pack(fill="x")

        self.fixed_frame = tk.Frame(self.mode_frame, bg=CARD)
        make_btn(self.fixed_frame, "⌖  Pick point", self._pick_fixed_point,
                 fg=GOLD, bg=HOVER, font_size=8, pady=2).pack(side="left")
        self.fixed_lbl = lbl(self.fixed_frame, "not set", fg=GOLD_LT)
        self.fixed_lbl.pack(side="left", padx=10)

        self.list_frame = tk.Frame(self.mode_frame, bg=CARD)
        self.points_box = tk.Listbox(
            self.list_frame, height=4, width=20, bg=ENTRY_BG, fg=GOLD_LT,
            selectbackground=BORDER, selectforeground=TEXT, relief="flat",
            highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=GOLD, font=("Consolas", 9), activestyle="none")
        self.points_box.pack(side="left")
        pb = tk.Frame(self.list_frame, bg=CARD)
        pb.pack(side="left", fill="y", padx=(8, 0))
        for text, cmd, fg in (("+ Add point", self._add_list_point, GOLD),
                              ("Remove",      self._remove_list_point, MUTED),
                              ("Clear",       self._clear_list_points, RED)):
            make_btn(pb, text, cmd, fg=fg, bg=HOVER, font_size=8,
                     pady=1).pack(fill="x", pady=(0, 3))

        # start / stop
        self.clicker_toggle_btn = make_btn(
            ci, "▶   START CLICKING", self.toggle_clicker,
            fg=GOLD, bg=HOVER, hov=BORDER, bold=True, font_size=10, pady=7)
        self.clicker_toggle_btn.pack(fill="x", pady=(6, 2))

        # hotkey + toggle/hold + reset
        r = self._row(ci, pady=3)
        self.click_hotkey_btn = make_btn(
            r, HOTKEY_DEFAULT_TEXT, lambda: self.prep_hotkey("clicker"),
            fg=MUTED, bg=CARD, hov=HOVER, font_size=8, pady=2)
        self.click_hotkey_btn.pack(side="left")
        make_combo(r, self.hotkey_mode_var, config.HOTKEY_MODES,
                   width=7).pack(side="left", padx=6)
        make_btn(r, "Reset", self.reset_clicks, fg=MUTED, bg=CARD,
                 hov=HOVER, font_size=8, pady=2).pack(side="right")

        # stats
        r = self._row(ci, pady=2)
        self.click_count_lbl = tk.Label(r, text="Clicks: 0",
                                        font=("Consolas", 14, "bold"),
                                        bg=CARD, fg=GOLD_LT)
        self.click_count_lbl.pack(side="left")
        self.cps_lbl = tk.Label(r, text="   0 CPS", font=("Consolas", 10),
                                bg=CARD, fg=MUTED)
        self.cps_lbl.pack(side="left")

        self.clicker_dot = PulseLabel(ci, on_color=GOLD_LT, off_color=GOLD_DIM,
                                      text="●  IDLE", font=("Segoe UI", 8),
                                      bg=CARD, fg=MUTED)
        self.clicker_dot.pack(anchor="w", pady=(2, 0))

    def _build_macro_card(self, root, P):
        mc = Card(root, "🎬  MACRO ENGINE", accent=GOLD)
        mc.pack(fill="x", **P)
        mi = mc.inner

        self.rec_btn = make_btn(
            mi, "⬤   START RECORDING", self.toggle_record,
            fg=GOLD, bg=HOVER, hov=BORDER, bold=True, font_size=10, pady=7)
        self.rec_btn.pack(fill="x", pady=(0, 4))

        self.play_btn = make_btn(
            mi, "▶   PLAY MACRO", self.toggle_macro_play,
            fg=GOLD, bg=HOVER, hov=BORDER, bold=True, font_size=10, pady=7)
        self.play_btn.pack(fill="x", pady=(0, 8))

        # hotkey + speed
        r = self._row(mi)
        self.macro_hotkey_btn = make_btn(
            r, HOTKEY_DEFAULT_TEXT, lambda: self.prep_hotkey("macro"),
            fg=MUTED, bg=CARD, hov=HOVER, font_size=8, pady=2)
        self.macro_hotkey_btn.pack(side="left")
        lbl(r, "Speed:").pack(side="left", padx=(12, 4))
        self.speed_spin = tk.Spinbox(
            r, from_=0.1, to=10.0, increment=0.1, format="%.1f",
            textvariable=self.speed_var, command=self._setting_changed,
            width=5, justify="center",
            bg=ENTRY_BG, fg=GOLD_LT, relief="flat",
            insertbackground=GOLD_LT, buttonbackground=HOVER,
            highlightthickness=1, highlightbackground=BORDER,
            font=("Consolas", 10), validate="key", validatecommand=self.vcmd)
        self.speed_spin.pack(side="left", padx=4)
        self.speed_spin.bind("<KeyRelease>", self._setting_changed)

        # loop + count
        r = self._row(mi)
        make_check(r, "Loop", self.loop_var,
                   command=self._setting_changed).pack(side="left")
        self.loop_count_entry = make_entry(r, width=5, fg=GOLD_LT, vcmd=self.vcmd_int)
        self.loop_count_entry.insert(0, "0")
        self.loop_count_entry.pack(side="left", padx=(6, 4))
        self.loop_count_entry.bind("<KeyRelease>", self._setting_changed)
        lbl(r, "times  (0=∞)", size=8).pack(side="left")

        # file ops
        r = self._row(mi, pady=4)
        for txt, cmd, fg in (("Save Macro", self.save_macro_file, GOLD),
                             ("Load Macro", self.load_macro_file, GOLD),
                             ("Edit",       self.open_editor,     GOLD),
                             ("Clear",      self.clear_macro,     RED)):
            make_btn(r, txt, cmd, fg=fg, bg=HOVER, hov=BORDER,
                     font_size=8, pady=3).pack(side="left", padx=(0, 6))

        self.macro_status = PulseLabel(mi, on_color=GOLD_LT, off_color=GOLD_DIM,
                                       text="No macro loaded",
                                       font=("Segoe UI", 9, "bold"),
                                       bg=CARD, fg=MUTED)
        self.macro_status.pack(anchor="w", pady=(4, 1))
        self.macro_detail = tk.Label(mi, text="", font=("Segoe UI", 8),
                                     bg=CARD, fg=MUTED)
        self.macro_detail.pack(anchor="w")

    # ══════════════════════════════════════════════════════════ SETTINGS ══

    def _validate_float(self, P):
        if P == "":
            return True
        parts = P.split(".")
        if len(parts) > 2:
            return False
        return all(p == "" or p.isdigit() for p in parts)

    def _validate_int(self, P):
        return P == "" or P.isdigit()

    def _speed_value(self):
        try:
            return max(0.1, min(10.0, float(self.speed_spin.get())))
        except (ValueError, tk.TclError):
            return 1.0

    def _settings_from_ui(self):
        return {
            "click_interval":   self.delay_entry.get(),
            "click_limit":      self.limit_entry.get(),
            "click_button":     self.click_btn_var.get(),
            "secondary_key":    self.extra_key_var.get(),
            "random_pct":       int(self.random_var.get()),
            "click_mode":       self.mode_var.get(),
            "fixed_point":      list(self.fixed_point) if self.fixed_point else None,
            "click_points":     [list(p) for p in self.click_points],
            "clicker_key":      self.hotkeys.binding("clicker"),
            "clicker_key_mode": self.hotkey_mode_var.get(),
            "macro_key":        self.hotkeys.binding("macro"),
            "playback_speed":   self._speed_value(),
            "loop":             bool(self.loop_var.get()),
            "loop_count":       _to_int(self.loop_count_entry.get()),
        }

    def _push_engine(self):
        s = self._settings_from_ui()
        self.clicker.configure(
            interval=_to_float(s["click_interval"], 0.001),
            limit=_to_int(s["click_limit"]),
            button=s["click_button"],
            extra_key=s["secondary_key"],
            random_pct=s["random_pct"],
            mode=s["click_mode"],
            fixed_point=tuple(self.fixed_point) if self.fixed_point else None,
            points=[tuple(p) for p in self.click_points])
        self.player.speed = s["playback_speed"]
        self.player.loop = s["loop"]
        self.player.loop_count = s["loop_count"]
        self._hold_mode = s["clicker_key_mode"] == "Hold"
        self.random_lbl.config(text=f"±{s['random_pct']}%")

    def _setting_changed(self, *_):
        if self._loading:
            return
        self._push_engine()
        self._schedule_save()

    def _mode_changed(self, *_):
        self._show_mode_rows()
        self._setting_changed()

    def _show_mode_rows(self):
        self.fixed_frame.pack_forget()
        self.list_frame.pack_forget()
        mode = self.mode_var.get()
        if mode == "Fixed point":
            self.fixed_frame.pack(fill="x", pady=3)
        elif mode == "Point list":
            self.list_frame.pack(fill="x", pady=3)

    def _apply_settings(self, s):
        """Put a normalized settings dict into the UI and the engine."""
        self._loading = True
        try:
            for entry, value in ((self.delay_entry, s["click_interval"]),
                                 (self.limit_entry, s["click_limit"]),
                                 (self.loop_count_entry, str(s["loop_count"]))):
                entry.delete(0, tk.END)
                entry.insert(0, value)
            self.click_btn_var.set(s["click_button"])
            self.extra_key_var.set(s["secondary_key"])
            self.random_var.set(s["random_pct"])
            self.mode_var.set(s["click_mode"])
            self.hotkey_mode_var.set(s["clicker_key_mode"])
            self.speed_var.set(s["playback_speed"])
            self.loop_var.set(s["loop"])
            self.fixed_point = tuple(s["fixed_point"]) if s["fixed_point"] else None
            self.click_points = [tuple(p) for p in s["click_points"]]

            # Hotkeys. Clicker first, so if both use the same key the
            # macro one is dropped. Reserved keys are dropped too.
            self.hotkeys.cancel_capture()
            self.hotkeys.bind("clicker", None)
            self.hotkeys.bind("macro", None)
            for name in ("clicker", "macro"):
                k = s[f"{name}_key"]
                if k and key_from_str(k) is not None and not self.hotkeys.clash(name, k):
                    self.hotkeys.bind(name, k)
            self._render_hotkey_btn("clicker")
            self._render_hotkey_btn("macro")
            self._render_points()
            self._show_mode_rows()
        finally:
            self._loading = False
        self._push_engine()

    def _drop_focus(self, e):
        """Click anywhere in the main window that isn't an input → unfocus."""
        w = e.widget
        if isinstance(w, (tk.Entry, tk.Spinbox, tk.Listbox)) or not hasattr(w, "winfo_toplevel"):
            return
        try:
            if w.winfo_toplevel() is self.root:
                self.root.focus_set()
        except (tk.TclError, KeyError):
            pass

    # ══════════════════════════════════════════════════════════ PROFILES ══

    def _refresh_profiles(self):
        self.profile_combo["values"] = config.list_profiles()
        self.profile_var.set(self.profile or "")

    def _open_profile(self, name):
        try:
            settings, mdata = config.load_profile(name)
        except FileNotFoundError:
            settings, mdata = config.normalize_settings({}), None
            try:
                config.save_profile(name, settings)
            except OSError:
                log_error("Could not create profile %r", name)
        except Exception:
            log_error("Could not read profile %r", name)
            settings, mdata = config.normalize_settings({}), None
        try:
            events, origin = macro.from_data(mdata) if mdata else ([], None)
        except ValueError:
            log_error("Bad macro in profile %r", name)
            events, origin = [], None

        self._cancel_save()
        self.profile = name
        self._apply_settings(settings)
        self.macro_events, self.macro_origin = events, origin
        self._render_macro_info(f"Loaded {len(events)} events" if events else "No macro loaded")
        try:
            config.update(last_profile=name)
        except OSError:
            log_error("Could not write config.json")
        self._refresh_profiles()

    def _profile_selected(self, _=None):
        name = self.profile_var.get()
        if name == self.profile:
            return
        self.stop_all()
        self._flush_save()
        self._open_profile(name)

    def _profile_save_as(self):
        vals = ask_fields(self.root, "Save profile as", [("Profile name", "")],
                          ok_text="Save")
        if not vals:
            return
        name = vals[0].strip()
        if not config.valid_profile_name(name):
            messagebox.showerror(
                "Save profile",
                "Use up to 40 letters, numbers, spaces, - or _, "
                "starting with a letter or number.", parent=self.root)
            return
        existing = config.find_profile(name)
        if existing and existing != self.profile:
            if not messagebox.askyesno("Save profile",
                                       f"Profile '{existing}' already exists. Overwrite it?",
                                       parent=self.root):
                return
            name = existing
        self._flush_save()
        self.profile = name
        self._save_profile_now()
        try:
            config.update(last_profile=name)
        except OSError:
            log_error("Could not write config.json")
        self._refresh_profiles()

    def _profile_delete(self):
        names = config.list_profiles()
        if len(names) <= 1:
            messagebox.showinfo("Delete profile", "You can't delete the only profile.",
                                parent=self.root)
            return
        if not messagebox.askyesno("Delete profile",
                                   f"Delete profile '{self.profile}'?\n"
                                   "Its settings and macro will be gone for good.",
                                   parent=self.root):
            return
        self.stop_all()
        self._cancel_save()
        try:
            config.delete_profile(self.profile)
        except OSError as ex:
            messagebox.showerror("Delete profile", f"Couldn't delete it: {ex}",
                                 parent=self.root)
            return
        remaining = config.list_profiles()
        self.profile = None
        self._open_profile(config.DEFAULT_PROFILE if config.DEFAULT_PROFILE in remaining
                           else remaining[0])

    def _schedule_save(self):
        self._cancel_save()
        self._save_job = self.root.after(400, self._save_profile_now)

    def _cancel_save(self):
        if self._save_job:
            self.root.after_cancel(self._save_job)
            self._save_job = None

    def _flush_save(self):
        if self._save_job:
            self._cancel_save()
            self._save_profile_now()

    def _save_profile_now(self):
        self._save_job = None
        if not self.profile:
            return
        try:
            mdata = (macro.to_data(self.macro_events, self.macro_origin)
                     if self.macro_events else None)
            config.save_profile(self.profile, self._settings_from_ui(), mdata)
        except Exception:
            log_error("Saving profile %r failed", self.profile)

    # ══════════════════════════════════════════════════════════ HELPERS ══

    def play_tick(self, freq, ms=80):
        threading.Thread(target=lambda: winsound.Beep(freq, ms), daemon=True).start()

    def _alert(self):
        def beeps():
            winsound.Beep(900, 90)
            winsound.Beep(450, 200)
        threading.Thread(target=beeps, daemon=True).start()

    def _engines_active(self):
        return self.clicker.running or self.player.playing

    def stop_all(self):
        self.clicker.stop()
        self.player.stop()
        self._cancel_countdown()
        if self.recorder.recording:
            self._finish_recording()
        elif not self.player.playing:
            self.macro_status.stop_pulse(fg=MUTED)
            if not self._failsafe_tripped:
                self.macro_status.config(text="Stopped")

    def _emergency_stop(self):
        """Esc / F12, from the listener thread: stop engines now, UI later."""
        self.clicker.stop()
        self.player.stop()
        self._ui(self.stop_all)

    def _failsafe_trip(self):
        """From the failsafe thread."""
        self._failsafe_tripped = True
        self.clicker.stop("FAILSAFE")
        self.player.stop()
        log("Failsafe tripped")

        def ui():
            self.stop_all()
            self.macro_status.stop_pulse(fg=RED)
            self.macro_status.config(text="FAILSAFE: cursor hit the top-left corner")
            self._alert()
        self._ui(ui)

    # ── countdown (shared by recording and point picking) ──────────────────
    def _countdown(self, n, on_done, show):
        if n == 3 or self._cd_circle is None:
            self.is_waiting = True
            if self._cd_circle is None:
                self._cd_circle = VisualCircle(self.root)
        self._cd_circle.show(n)
        show(n)
        self.play_tick(1000)
        if n > 1:
            self._countdown_job = self.root.after(
                1000, lambda: self._countdown(n - 1, on_done, show))
        else:
            self._countdown_job = self.root.after(1000, lambda: self._end_countdown(on_done))

    def _end_countdown(self, on_done):
        self._countdown_job = None
        if self._cd_circle is not None:
            self._cd_circle.destroy()
            self._cd_circle = None
        self.is_waiting = False
        on_done()

    def _cancel_countdown(self):
        if self._countdown_job:
            self.root.after_cancel(self._countdown_job)
            self._countdown_job = None
        if self._cd_circle is not None:
            self._cd_circle.destroy()
            self._cd_circle = None
        if self.is_waiting:
            self.is_waiting = False
            self.rec_btn.config(state="normal")
            self._render_clicker("IDLE")

    # ══════════════════════════════════════════════════════════ CLICKER ══

    def toggle_clicker(self):
        self.clicker.toggle()

    def reset_clicks(self):
        self.clicker.reset()

    def _clicker_key_down(self):          # listener thread
        if self._hold_mode:
            self.clicker.start()
        else:
            self.clicker.toggle()

    def _clicker_key_up(self):            # listener thread
        if self._hold_mode:
            self.clicker.stop()

    def _render_count(self, clicks, cps):
        self.click_count_lbl.config(text=f"Clicks: {clicks}")
        self.cps_lbl.config(text=f"   {cps} CPS")

    def _render_clicker(self, text):
        if self.clicker.running:
            self._failsafe_tripped = False
            restyle_btn(self.clicker_toggle_btn, text="⏹   STOP CLICKING",
                        fg=RED, bg=RED_BG, hov=RED_HOV, border=RED)
            self.clicker_dot.config(text="●  RUNNING")
            self.clicker_dot.start_pulse()
            return
        restyle_btn(self.clicker_toggle_btn, text="▶   START CLICKING",
                    fg=GOLD, bg=HOVER, hov=BORDER)
        bad = text.startswith("Error") or text in ("NO POINT SET", "FAILSAFE")
        if text == "NO POINT SET":
            text = "NO POINT SET: pick one first"
        self.clicker_dot.stop_pulse(fg=RED if bad else MUTED)
        self.clicker_dot.config(text=f"●  {text}")

    # ── click points ───────────────────────────────────────────────────────
    def _render_points(self):
        fp = self.fixed_point
        self.fixed_lbl.config(text=f"{fp[0]}, {fp[1]}" if fp else "not set")
        self.points_box.delete(0, tk.END)
        for i, (x, y) in enumerate(self.click_points, 1):
            self.points_box.insert(tk.END, f"{i:>2}.  {x}, {y}")

    def _pick(self, on_point):
        if self.is_waiting:
            return
        self._countdown(3, lambda: on_point(get_real_cursor()),
                        lambda n: self.clicker_dot.config(
                            text=f"●  Move the cursor to the spot… {n}", fg=GOLD))

    def _pick_fixed_point(self):
        def done(p):
            self.fixed_point = p
            self._points_changed(f"POINT SET: {p[0]}, {p[1]}")
        self._pick(done)

    def _add_list_point(self):
        def done(p):
            self.click_points.append(p)
            self._points_changed(f"POINT {len(self.click_points)} ADDED: {p[0]}, {p[1]}")
        self._pick(done)

    def _remove_list_point(self):
        sel = self.points_box.curselection()
        if sel:
            del self.click_points[sel[0]]
            self._points_changed("POINT REMOVED")
            if self.click_points:
                self.points_box.selection_set(min(sel[0], len(self.click_points) - 1))

    def _clear_list_points(self):
        if self.click_points:
            self.click_points = []
            self._points_changed("POINTS CLEARED")

    def _points_changed(self, msg):
        self._render_points()
        self._setting_changed()
        self.play_tick(1500)
        if not self.clicker.running:
            self._render_clicker(msg)

    # ══════════════════════════════════════════════════════════ HOTKEYS ══

    def _hotkey_btn(self, name):
        return self.click_hotkey_btn if name == "clicker" else self.macro_hotkey_btn

    def _render_hotkey_btn(self, name):
        btn = self._hotkey_btn(name)
        k = self.hotkeys.binding(name)
        if k:
            restyle_btn(btn, text=f"{HOTKEY_PREFIX[name]}: {key_label(k)}",
                        fg=GOLD, bg=HOVER)
        else:
            restyle_btn(btn, text=HOTKEY_DEFAULT_TEXT, fg=MUTED, bg=CARD)

    def prep_hotkey(self, kind):
        prev = self.hotkeys.capturing
        if prev:
            self.hotkeys.cancel_capture()
            self._render_hotkey_btn(prev)
            if prev == kind:          # clicking the same button again cancels
                return
        restyle_btn(self._hotkey_btn(kind), text="PRESS ANY KEY…  (ESC = cancel)",
                    fg=TEXT, bg=BORDER, border=GOLD)
        self.hotkeys.capture(
            kind,
            on_done=lambda key: self._ui(lambda: self._hotkey_done(kind)),
            on_reject=lambda key, why: self._ui(
                lambda: self._hotkey_rejected(kind, key, why)))

    def _hotkey_done(self, kind):
        self._render_hotkey_btn(kind)
        self._setting_changed()

    def _hotkey_rejected(self, kind, key, why):
        if why == "cancel":
            self._render_hotkey_btn(kind)
            return
        msg = "RESERVED KEY" if why == "reserved" else "KEY ALREADY IN USE"
        self._hotkey_btn(kind).config(text=f"{key_label(key)}: {msg}")

    # ══════════════════════════════════════════════════════════ RECORDING ══

    def toggle_record(self):
        if self.is_waiting:
            return
        if self.recorder.recording:
            self._finish_recording()
            return
        self.rec_btn.config(state="disabled")
        self._countdown(3, self._start_recording,
                        lambda n: self.macro_status.config(text=f"Starting in {n}…", fg=GOLD))

    def _start_recording(self):
        self.recorder.start()
        restyle_btn(self.rec_btn, text="⏹   STOP RECORDING", fg=RED, bg=RED_BG,
                    hov=RED_HOV, border=RED)
        self.rec_btn.config(state="normal")
        self.macro_status.config(text="● RECORDING")
        self.macro_status.set_colors(RED, RED_BG)
        self.macro_status.start_pulse()
        self.play_tick(1500)

    def _finish_recording(self):
        events, origin = self.recorder.stop()
        restyle_btn(self.rec_btn, text="⬤   START RECORDING", fg=GOLD, bg=HOVER,
                    hov=BORDER)
        self.rec_btn.config(state="normal")
        self._set_macro(events, origin, f"Recorded {len(events)} events")
        self.play_tick(800)

    # ══════════════════════════════════════════════════════════ MACRO ══

    def _render_macro_info(self, status, fg=None):
        self.macro_status.stop_pulse(fg=fg or (GOLD if self.macro_events else MUTED))
        self.macro_status.config(text=status)
        self.macro_detail.config(text=macro.summary(self.macro_events)
                                 if self.macro_events else "")

    def _set_macro(self, events, origin, status):
        self.macro_events = list(events)
        self.macro_origin = origin
        self._render_macro_info(status)
        self._schedule_save()

    def toggle_macro_play(self):
        if self.recorder.recording or self.is_waiting:
            return
        if self.player.playing:
            self.player.stop()
            return
        if not self.macro_events:
            self.macro_status.config(text="No macro to play: record one first", fg=RED)
            return
        self._push_engine()
        self._failsafe_tripped = False
        if self.player.play(self.macro_events, self.macro_origin):
            restyle_btn(self.play_btn, text="⏹   STOP MACRO", fg=RED, bg=RED_BG,
                        hov=RED_HOV, border=RED)
            self.macro_status.stop_pulse()
            self.macro_status.set_colors(GOLD_LT, GOLD_DIM)
            self.macro_status.config(text="▶ Playing…", fg=GOLD_LT)
            self.macro_status.start_pulse()

    def _render_loop(self, i, total):
        if not self.player.playing:
            return
        if self.player.loop:
            self.macro_status.config(
                text=f"▶ Playing…   Loop {i}/{total if total else '∞'}")

    def _render_play_finished(self, stopped):
        if self.player.playing:            # a new run already started
            return
        restyle_btn(self.play_btn, text="▶   PLAY MACRO", fg=GOLD, bg=HOVER, hov=BORDER)
        if self._failsafe_tripped:
            self.macro_status.stop_pulse(fg=RED)
            self.macro_status.config(text="FAILSAFE: cursor hit the top-left corner")
        else:
            self.macro_status.stop_pulse(fg=MUTED)
            self.macro_status.config(text="Stopped" if stopped else "Finished")

    def save_macro_file(self):
        if not self.macro_events:
            self.macro_status.config(text="Nothing to save yet", fg=RED)
            return
        p = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".json",
            filetypes=[("JSON macro", "*.json"), ("All files", "*.*")])
        if not p:
            return
        try:
            macro.save_macro(p, self.macro_events, self.macro_origin)
            self.macro_status.config(text="Saved ✓", fg=GOLD)
        except Exception as ex:
            log_error("Saving macro failed")
            self.macro_status.config(text=f"Save error: {ex}", fg=RED)

    def load_macro_file(self):
        p = filedialog.askopenfilename(
            parent=self.root,
            filetypes=[("JSON macro", "*.json"), ("All files", "*.*")])
        if not p:
            return
        try:
            events, origin = macro.load_macro(p)
        except Exception as ex:
            log_error("Loading macro failed")
            self.macro_status.config(text=f"Load error: {ex}", fg=RED)
            return
        self._set_macro(events, origin, f"Loaded {len(events)} events")

    def clear_macro(self):
        if self.player.playing:
            self.player.stop()
        self._set_macro([], None, "No macro loaded")

    def open_editor(self):
        if self.recorder.recording or self.player.playing or self.is_waiting:
            self.macro_status.config(text="Stop playback/recording before editing", fg=RED)
            return
        if not self.macro_events:
            self.macro_status.config(text="No macro to edit", fg=RED)
            return
        if self._editor is not None and self._editor.winfo_exists():
            self._editor.lift()
            return
        self._editor = MacroEditor(
            self.root, self.macro_events,
            on_save=lambda ev: self._set_macro(ev, self.macro_origin,
                                               f"Edited: {len(ev)} events"))

    # ══════════════════════════════════════════════════════════ MINI ══

    def enter_mini(self):
        if self.pill is not None:
            return
        pos = config.load().get("mini_pos")
        self.root.withdraw()
        self.pill = MiniPill(self.root, self._pill_status, self.exit_mini,
                             self._pill_moved, pos)

    def exit_mini(self):
        if self.pill is None:
            return
        self.pill.destroy()
        self.pill = None
        self.root.deiconify()
        self.root.lift()

    def _pill_moved(self, x, y):
        try:
            config.update(mini_pos=[x, y])
        except OSError:
            log_error("Could not save pill position")

    def _pill_status(self):
        c = self.clicker
        text = f"{c.total_clicks:,} clicks · {c.cps} CPS"
        if self.recorder.recording:
            return RED, "REC  " + text
        if self.is_waiting:
            return GOLD, text
        if c.running:
            return GOLD_LT, text
        if self.player.playing:
            loop = (f" {self.player.loop_index}/{self.player.loop_count or '∞'}"
                    if self.player.loop else "")
            return GOLD, f"▶{loop}  " + text
        return MUTED, text

    # ══════════════════════════════════════════════════════════ CLOSE ══

    def _on_close(self):
        self.clicker.stop()
        self.player.stop()
        if self.player._thread is not None:
            self.player._thread.join(0.5)      # lets it release held keys
        self._flush_save()
        self.hotkeys.stop()
        log("App closed")
        self.root.destroy()
