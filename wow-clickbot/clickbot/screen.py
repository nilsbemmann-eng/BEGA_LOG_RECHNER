"""Screen-Capture. ``Screen`` ist ein Protokoll, damit Tests Fakes nutzen koennen."""
from __future__ import annotations

import sys
from typing import Optional, Protocol

import numpy as np

Region = tuple[int, int, int, int]  # left, top, width, height (absolute Bildschirmpixel)


class Screen(Protocol):
    def grab(self, region: Optional[Region] = None) -> np.ndarray:
        """BGR-Bild. ``region`` ist absolut; None = Standard-Region der Instanz."""
        ...

    @property
    def origin(self) -> tuple[int, int]:
        """Absolute Position der linken oberen Ecke des Standard-Bildes."""
        ...


def window_rect(title_part: str) -> Optional[Region]:
    """Client-Bereich eines Fensters (nur Windows). None, wenn nicht gefunden."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if title_part.lower() in buf.value.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        return None
    hwnd = found[0]
    rc = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, rc.right - rc.left, rc.bottom - rc.top)


def list_windows() -> list[tuple[int, str]]:
    """Sichtbare Fenster mit Titel: [(pid, titel)] (nur Windows, sonst leer)."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    out: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                out.append((int(pid.value), buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return out


def window_pid(title_part: str) -> Optional[int]:
    """PID des Prozesses, dem das erste Fenster mit ``title_part`` im Titel gehoert."""
    for pid, title in list_windows():
        if title_part.lower() in title.lower():
            return pid
    return None


class MssScreen:
    """Capture via ``mss``. Region = festes Rechteck, Fenstertitel oder Monitor."""

    def __init__(self, region: Optional[Region] = None, window_title: Optional[str] = None,
                 monitor: int = 1):
        import mss

        self._sct = mss.mss()
        self._monitor = monitor
        self._region = region
        self._title = window_title

    def _default(self) -> dict:
        if self._title:
            r = window_rect(self._title)
            if r:
                return {"left": r[0], "top": r[1], "width": r[2], "height": r[3]}
        if self._region:
            l, t, w, h = self._region
            return {"left": l, "top": t, "width": w, "height": h}
        return dict(self._sct.monitors[self._monitor])

    @property
    def origin(self) -> tuple[int, int]:
        d = self._default()
        return (d["left"], d["top"])

    def grab(self, region: Optional[Region] = None) -> np.ndarray:
        if region is None:
            box = self._default()
        else:
            box = {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
        shot = np.asarray(self._sct.grab(box))  # BGRA
        return np.ascontiguousarray(shot[:, :, :3])
