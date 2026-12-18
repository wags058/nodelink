"""Theme-aware native Windows frame styling with a portable fallback."""

import sys
from functools import lru_cache

from PySide6.QtGui import QGuiApplication, QPalette

# Windows 11 DWM attributes; native caption controls and sizing remain OS-owned.
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
DWMWCP_ROUND = 2
DWMWA_COLOR_NONE = 0xFFFFFFFE


@lru_cache(maxsize=1)
def _set_window_attribute():
    import ctypes
    from ctypes import wintypes

    function = ctypes.WinDLL("dwmapi", use_last_error=True).DwmSetWindowAttribute
    function.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    function.restype = ctypes.c_long
    return function


def _color_ref(color):
    return color.red() | (color.green() << 8) | (color.blue() << 16)


def apply_native_window_style(window):
    app = QGuiApplication.instance()
    if sys.platform != "win32" or app is None or app.platformName() != "windows":
        return False

    import ctypes

    try:
        setter = _set_window_attribute()
        palette = window.palette()
        values = (
            (DWMWA_USE_IMMERSIVE_DARK_MODE, int(app.property("nodelinkTheme") == "dark")),
            (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND),
            (DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE),
            (DWMWA_CAPTION_COLOR, _color_ref(palette.color(QPalette.ColorRole.Window))),
            (DWMWA_TEXT_COLOR, _color_ref(palette.color(QPalette.ColorRole.WindowText))),
        )
        applied = []
        for attribute, value in values:
            encoded = ctypes.c_uint32(value)
            result = setter(
                int(window.winId()), attribute, ctypes.byref(encoded), ctypes.sizeof(encoded)
            )
            applied.append(result == 0)
        return all(applied)
    except (OSError, AttributeError):
        # Older systems can retain their normal frame without blocking the app.
        return False
