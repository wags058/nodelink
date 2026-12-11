"""Application artwork and Windows taskbar identity."""

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QIcon

ASSETS = Path(__file__).with_name("assets")


@lru_cache(maxsize=1)
def app_icon():
    return QIcon(str(ASSETS / "nodelink.ico"))


def set_taskbar_identity():
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    try:
        setter = ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
        setter.argtypes = (wintypes.LPCWSTR,)
        setter.restype = ctypes.c_long
        setter("NodeLink.Desktop")
    except (OSError, AttributeError):
        pass
