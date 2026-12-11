"""Entry point for Automation Pro."""
# DPI awareness must be set before any window exists.
import ctypes

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import tkinter as tk

from engine.input import timer_begin, timer_end
from log import log_error
from ui.app import UltimateAutomationPro


def main():
    timer_begin()                     # 1 ms timer resolution while running
    try:
        root = tk.Tk()
        UltimateAutomationPro(root)
        root.mainloop()
    except Exception:
        log_error("Fatal error")
        raise
    finally:
        timer_end()


if __name__ == "__main__":
    main()
