"""Windows-only bits: starting Pip with Windows. Uses the current user's Run key only
(no admin rights, easy to see and remove in Task Manager > Startup apps)."""
import os
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "PipCottage"


def can_autostart():
    return os.name == "nt" and getattr(sys, "frozen", False)


def set_autostart(on: bool):
    if not can_autostart():
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
    return True
