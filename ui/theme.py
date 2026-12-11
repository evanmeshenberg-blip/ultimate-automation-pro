"""Palette, ttk styles and small widget factories."""
import tkinter as tk
from tkinter import ttk

# ── Palette ──────────────────────────────────────────────────────────────────
BG       = "#0e0800"   # very dark warm black
CARD     = "#180d00"   # dark brown
CARD_HDR = "#201100"   # slightly lighter for card header
BORDER   = "#3d2500"   # brown border
GOLD     = "#c8921e"   # rich warm gold
GOLD_LT  = "#e8b030"   # brighter gold for highlights / active
GOLD_DIM = "#6b4e10"   # dim gold for pulse off-state
RED      = "#e03535"   # danger
RED_BG   = "#1e0606"   # dark red background
RED_HOV  = "#2d0a0a"   # red hover
TEXT     = "#f0ddb5"   # warm cream
MUTED    = "#8a6832"   # muted warm gold-brown
ENTRY_BG = "#0a0500"   # near-black for inputs
HOVER    = "#2a1600"   # general hover state


def setup_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("AP.TCombobox",
                    fieldbackground=ENTRY_BG, background=CARD,
                    foreground=GOLD_LT, selectbackground=ENTRY_BG,
                    selectforeground=GOLD_LT, arrowcolor=MUTED,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.map("AP.TCombobox",
              fieldbackground=[("readonly", ENTRY_BG)],
              foreground=[("readonly", GOLD_LT)])
    # dropdown list colours
    root.option_add("*TCombobox*Listbox.background", ENTRY_BG)
    root.option_add("*TCombobox*Listbox.foreground", GOLD_LT)
    root.option_add("*TCombobox*Listbox.selectBackground", BORDER)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    style.configure("AP.Treeview", background=ENTRY_BG, fieldbackground=ENTRY_BG,
                    foreground=TEXT, bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, rowheight=20, font=("Consolas", 9))
    style.map("AP.Treeview", background=[("selected", BORDER)],
              foreground=[("selected", GOLD_LT)])
    style.configure("AP.Treeview.Heading", background=CARD_HDR, foreground=GOLD,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    relief="flat", font=("Segoe UI", 8, "bold"))
    style.map("AP.Treeview.Heading", background=[("active", HOVER)])
    style.configure("AP.Vertical.TScrollbar", background=CARD, troughcolor=ENTRY_BG,
                    bordercolor=BORDER, arrowcolor=MUTED, lightcolor=CARD,
                    darkcolor=CARD)
    return style


def make_btn(parent, text, command, fg=GOLD, bg=HOVER, hov=None,
             width=None, font_size=9, bold=False, pady=4):
    if hov is None:
        hov = BORDER
    weight = "bold" if bold else "normal"
    kw = dict(text=text, command=command,
              bg=bg, fg=fg, activebackground=hov, activeforeground=fg,
              relief="flat", font=("Segoe UI", font_size, weight),
              cursor="hand2", bd=0, pady=pady,
              highlightthickness=1, highlightbackground=BORDER,
              highlightcolor=fg)
    if width:
        kw["width"] = width
    btn = tk.Button(parent, **kw)
    # Read colours at event time so later .config(bg=…) changes stick.
    btn._base_bg = bg
    btn.bind("<Enter>", lambda e: btn.config(bg=hov, highlightbackground=btn.cget("fg")))
    btn.bind("<Leave>", lambda e: btn.config(bg=btn._base_bg, highlightbackground=BORDER))
    return btn


def restyle_btn(btn, text=None, fg=None, bg=None, hov=None, border=BORDER):
    """Change a make_btn button's look (keeps hover working)."""
    kw = {}
    if text is not None:
        kw["text"] = text
    if fg is not None:
        kw.update(fg=fg, activeforeground=fg, highlightcolor=fg)
    if bg is not None:
        btn._base_bg = bg
        kw["bg"] = bg
    if hov is not None:
        kw["activebackground"] = hov
        btn.bind("<Enter>", lambda e: btn.config(bg=hov, highlightbackground=btn.cget("fg")))
    kw["highlightbackground"] = border
    btn.config(**kw)


def make_entry(parent, width=10, fg=GOLD, vcmd=None):
    kw = dict(width=width, justify="center",
              bg=ENTRY_BG, fg=fg, insertbackground=fg,
              relief="flat",
              highlightthickness=1, highlightbackground=BORDER,
              highlightcolor=fg, font=("Consolas", 10))
    if vcmd:
        kw["validate"] = "key"
        kw["validatecommand"] = vcmd
    return tk.Entry(parent, **kw)


def make_combo(parent, var, values, width=10):
    return ttk.Combobox(parent, textvariable=var, values=list(values),
                        state="readonly", width=width, style="AP.TCombobox")


def make_check(parent, text, var, command=None):
    return tk.Checkbutton(parent, text=text, variable=var, command=command,
                          bg=parent.cget("bg"), fg=MUTED, selectcolor=ENTRY_BG,
                          activebackground=parent.cget("bg"), activeforeground=GOLD,
                          font=("Segoe UI", 8), cursor="hand2")


def lbl(parent, text, fg=MUTED, size=9, bold=False):
    return tk.Label(parent, text=text, fg=fg, bg=parent.cget("bg"),
                    font=("Segoe UI", size, "bold" if bold else "normal"))
