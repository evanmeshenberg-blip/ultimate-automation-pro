"""Macro editor pop-up: list, delete, retime, move, insert waits."""
import tkinter as tk
from tkinter import messagebox, ttk

from engine import macro
from ui.theme import BG, ENTRY_BG, GOLD, HOVER, MUTED, RED, lbl, make_btn
from ui.widgets import ask_fields


class MacroEditor(tk.Toplevel):
    """Edits a copy of the events; on_save(events) is called on Save."""

    def __init__(self, master, events, on_save):
        super().__init__(master)
        self.title("Macro Editor")
        self.configure(bg=BG)
        self.attributes("-topmost", True)
        self.transient(master)
        self.minsize(460, 320)
        self._on_save = on_save
        self.events = list(events)
        self._dirty = False

        top = tk.Frame(self, bg=BG)
        top.pack(fill="both", expand=True, padx=12, pady=(12, 6))

        cols = ("n", "type", "where", "time")
        self.tree = ttk.Treeview(top, columns=cols, show="headings",
                                 selectmode="extended", style="AP.Treeview",
                                 height=16)
        for col, text, w, anchor in (("n", "#", 50, "e"),
                                     ("type", "Type", 120, "w"),
                                     ("where", "X, Y  /  Key", 170, "w"),
                                     ("time", "Time (s)", 80, "e")):
            self.tree.heading(col, text=text, anchor=anchor)
            self.tree.column(col, width=w, anchor=anchor, stretch=(col == "where"))
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview,
                           style="AP.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<Double-Button-1>", lambda e: self._edit())
        self.tree.bind("<Delete>", lambda e: self._delete())

        side = tk.Frame(top, bg=BG)
        side.pack(side="left", fill="y", padx=(10, 0))
        for text, cmd, fg in (("Delete",        self._delete,      RED),
                              ("Edit…",         self._edit,        GOLD),
                              ("Insert wait…",  self._insert_wait, GOLD),
                              ("▲  Up",         lambda: self._move(-1), GOLD),
                              ("▼  Down",       lambda: self._move(1),  GOLD)):
            make_btn(side, text, cmd, fg=fg, bg=HOVER, font_size=8, pady=3,
                     width=12).pack(fill="x", pady=(0, 5))

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill="x", padx=12, pady=(0, 12))
        self.info = lbl(bottom, "", fg=MUTED, size=8)
        self.info.pack(side="left")
        make_btn(bottom, "Save", self._save, fg=GOLD, bg=HOVER, bold=True,
                 font_size=9, pady=3, width=9).pack(side="right")
        make_btn(bottom, "Cancel", self._cancel, fg=MUTED, bg=ENTRY_BG,
                 font_size=9, pady=3, width=9).pack(side="right", padx=(0, 6))

        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda e: self._cancel())
        self._refresh()

    # ── helpers ─────────────────────────────────────────────────────────────
    def _refresh(self, select=()):
        self.tree.delete(*self.tree.get_children())
        for i, ev in enumerate(self.events):
            kind, where = macro.describe(ev)
            self.tree.insert("", "end", iid=str(i),
                             values=(i + 1, kind, where, f"{ev[-1]:.3f}"))
        sel = [str(i) for i in select if 0 <= i < len(self.events)]
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        self.info.config(text=f"{len(self.events)} events · "
                              f"{macro.duration(self.events):.2f} s"
                              + ("   (unsaved)" if self._dirty else ""))

    def _selected(self):
        return sorted(int(i) for i in self.tree.selection())

    def _one_selected(self, what):
        sel = self._selected()
        if len(sel) != 1:
            messagebox.showinfo("Macro Editor", f"Select one event to {what}.",
                                parent=self)
            return None
        return sel[0]

    def _changed(self, events, select=()):
        self.events = events
        self._dirty = True
        self._refresh(select)

    # ── actions ─────────────────────────────────────────────────────────────
    def _delete(self):
        sel = self._selected()
        if sel:
            self._changed(macro.delete_events(self.events, sel),
                          select=[min(sel[0], len(self.events) - len(sel) - 1)])

    def _edit(self):
        i = self._one_selected("edit")
        if i is None:
            return
        ev = self.events[i]
        is_mouse = ev[0] in macro.MOUSE_TYPES
        fields = [("Time (s)", f"{ev[-1]:.3f}")]
        if is_mouse:
            fields += [("X", ev[1]), ("Y", ev[2])]
        vals = ask_fields(self, f"Edit event {i + 1}", fields, ok_text="Apply")
        if vals is None:
            return
        try:
            t = float(vals[0])
            if t < 0:
                raise ValueError
            events = self.events
            if is_mouse:
                events = macro.set_event_pos(events, i, int(vals[1]), int(vals[2]))
            events, i = macro.set_event_time(events, i, t)
        except ValueError:
            messagebox.showerror("Macro Editor",
                                 "Time must be a number ≥ 0 and X/Y whole numbers.",
                                 parent=self)
            return
        self._changed(events, select=[i])

    def _insert_wait(self):
        sel = self._selected()
        if not sel:
            messagebox.showinfo("Macro Editor",
                                "Select the event the wait should come before.",
                                parent=self)
            return
        vals = ask_fields(self, "Insert wait", [("Wait (s)", "0.5")], ok_text="Insert")
        if vals is None:
            return
        try:
            secs = float(vals[0])
            if secs <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Macro Editor", "Wait must be a number > 0.",
                                 parent=self)
            return
        self._changed(macro.insert_wait(self.events, sel[0], secs), select=sel)

    def _move(self, direction):
        i = self._one_selected("move")
        if i is None:
            return
        events, j = macro.move_event(self.events, i, direction)
        if j != i:
            self._changed(events, select=[j])

    def _save(self):
        self._on_save(list(self.events))
        self.destroy()

    def _cancel(self):
        if self._dirty and not messagebox.askyesno(
                "Macro Editor", "Discard your changes?", parent=self):
            return
        self.destroy()
