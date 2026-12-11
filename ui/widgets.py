"""Reusable widgets: Card, VisualCircle, PulseLabel, MiniPill, ask_fields."""
import tkinter as tk

from engine.input import clamp_to_screen, get_real_cursor
from ui.theme import (BG, BORDER, CARD, CARD_HDR, ENTRY_BG, GOLD, GOLD_LT,
                      HOVER, MUTED, TEXT, lbl, make_btn, make_entry)


class VisualCircle(tk.Toplevel):
    """Borderless overlay that follows the cursor during a countdown."""

    def __init__(self, master=None):
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-transparentcolor", "black")
        self.config(bg="black")
        self.canvas = tk.Canvas(self, width=52, height=52,
                                bg="black", highlightthickness=0)
        self.canvas.pack()
        self._ring = self.canvas.create_oval(2, 2, 50, 50, outline=GOLD, width=3)
        self._label = self.canvas.create_text(26, 26, text="3",
                                              fill=GOLD, font=("Impact", 18))

    def show(self, n):
        rx, ry = get_real_cursor()
        self.geometry(f"+{rx - 26}+{ry - 26}")
        self.canvas.itemconfig(self._label, text=str(n))
        self.lift()


class Card(tk.Frame):
    """Bordered card with a tinted header strip."""

    def __init__(self, parent, title, accent=GOLD, **kw):
        super().__init__(parent, bg=BORDER, **kw)          # 1-px border colour
        body = tk.Frame(self, bg=CARD)
        body.pack(fill="both", expand=True, padx=1, pady=1)

        hdr = tk.Frame(body, bg=CARD_HDR)
        hdr.pack(fill="x")
        tk.Frame(hdr, bg=accent, width=3).pack(side="left", fill="y")
        tk.Label(hdr, text=title, bg=CARD_HDR, fg=accent,
                 font=("Segoe UI", 8, "bold")).pack(side="left", padx=8, pady=5)

        tk.Frame(body, height=1, bg=BORDER).pack(fill="x")  # separator
        self._inner = tk.Frame(body, bg=CARD)
        self._inner.pack(fill="both", expand=True, padx=12, pady=8)

    @property
    def inner(self):
        return self._inner


class PulseLabel(tk.Label):
    """Label whose text colour blinks between two colours."""

    def __init__(self, parent, on_color, off_color, interval=550, **kw):
        super().__init__(parent, **kw)
        self._on = on_color
        self._off = off_color
        self._interval = interval
        self._state = 0
        self._job = None

    def set_colors(self, on_color, off_color):
        self._on, self._off = on_color, off_color

    def start_pulse(self):
        if not self._job:
            self._tick()

    def stop_pulse(self, fg=None):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if fg:
            self.config(fg=fg)

    def _tick(self):
        self.config(fg=self._on if self._state % 2 == 0 else self._off)
        self._state += 1
        self._job = self.after(self._interval, self._tick)


class MiniPill(tk.Toplevel):
    """Small always-on-top, draggable status pill.

    get_status() -> (dot_colour, text). Double-click calls on_restore();
    dragging ends with on_moved(x, y).
    """

    def __init__(self, master, get_status, on_restore, on_moved, pos=None):
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.config(bg=GOLD_LT)                         # 1-px outline
        self._get_status = get_status
        self._on_moved = on_moved
        self._drag = None

        body = tk.Frame(self, bg=CARD)
        body.pack(padx=1, pady=1)
        self._dot = tk.Label(body, text="●", bg=CARD, fg=MUTED,
                             font=("Segoe UI", 11))
        self._dot.pack(side="left", padx=(10, 4), pady=3)
        self._text = tk.Label(body, text="", bg=CARD, fg=TEXT,
                              font=("Consolas", 10, "bold"))
        self._text.pack(side="left", padx=(0, 12), pady=3)

        for w in (self, body, self._dot, self._text):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)
            w.bind("<ButtonRelease-1>", self._end_drag)
            w.bind("<Double-Button-1>", lambda e: on_restore())
            w.configure(cursor="fleur")

        self.update_idletasks()
        try:
            x, y = clamp_to_screen(pos[0], pos[1])
        except (TypeError, ValueError, IndexError):
            x, y = self.winfo_screenwidth() // 2 - 80, 40
        self.geometry(f"+{x}+{y}")
        self._job = None
        self._tick()

    def _start_drag(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _do_drag(self, e):
        if self._drag:
            self.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _end_drag(self, e):
        if self._drag:
            self._drag = None
            self._on_moved(self.winfo_x(), self.winfo_y())

    def _tick(self):
        try:
            color, text = self._get_status()
            self._dot.config(fg=color)
            self._text.config(text=text)
        except tk.TclError:
            return
        self._job = self.after(120, self._tick)

    def destroy(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        super().destroy()


def ask_fields(master, title, fields, ok_text="OK"):
    """Small modal form. fields = [(label, initial_text), …].
    Returns the list of entered strings, or None if cancelled."""
    top = tk.Toplevel(master)
    top.title(title)
    top.configure(bg=BG)
    top.resizable(False, False)
    top.attributes("-topmost", True)
    top.transient(master)

    result = {"values": None}
    body = tk.Frame(top, bg=BG)
    body.pack(padx=14, pady=(12, 6))
    entries = []
    for r, (label, initial) in enumerate(fields):
        lbl(body, label, fg=MUTED).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
        e = make_entry(body, width=18, fg=GOLD_LT)
        e.insert(0, "" if initial is None else str(initial))
        e.grid(row=r, column=1, pady=3)
        entries.append(e)

    def ok(_=None):
        result["values"] = [e.get() for e in entries]
        top.destroy()

    btns = tk.Frame(top, bg=BG)
    btns.pack(fill="x", padx=14, pady=(4, 12))
    make_btn(btns, ok_text, ok, fg=GOLD, bg=HOVER, font_size=9,
             pady=3, width=8).pack(side="right")
    make_btn(btns, "Cancel", top.destroy, fg=MUTED, bg=ENTRY_BG, font_size=9,
             pady=3, width=8).pack(side="right", padx=(0, 6))

    top.bind("<Return>", ok)
    top.bind("<Escape>", lambda e: top.destroy())
    top.update_idletasks()
    mx = master.winfo_rootx() + (master.winfo_width() - top.winfo_reqwidth()) // 2
    my = master.winfo_rooty() + 80
    top.geometry(f"+{max(0, mx)}+{max(0, my)}")
    if entries:
        entries[0].focus_set()
        entries[0].select_range(0, "end")
    top.grab_set()
    master.wait_window(top)
    return result["values"]
