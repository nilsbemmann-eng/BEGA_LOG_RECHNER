"""Maus/Tastatur. ``Mouse`` ist ein Protokoll (Fake in Tests)."""
from __future__ import annotations

import sys
import time
from typing import Protocol

from . import humanize


class Mouse(Protocol):
    def position(self) -> tuple[int, int]: ...
    def move_to(self, x: int, y: int, humanlike: bool = True) -> None: ...
    def click(self, button: str = "left", shift: bool = False) -> None: ...
    def press(self, key: str) -> None: ...


def _make_dpi_aware() -> None:
    # Ohne das stimmen Klick-Koordinaten bei Windows-Skalierung (125%/150%) nicht.
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class PyAutoGuiInput:
    """backend = "pyautogui" (Standard) oder "pydirectinput" (Fallback fuer manche Spiele)."""

    def __init__(self, backend: str = "pyautogui", humanlike_moves: bool = True):
        _make_dpi_aware()
        if backend == "pydirectinput":
            import pydirectinput as pag
        else:
            import pyautogui as pag
        pag.PAUSE = 0
        if hasattr(pag, "FAILSAFE"):
            pag.FAILSAFE = True  # Maus in obere linke Ecke = Notaus
        self._pag = pag
        self._humanlike = humanlike_moves

    def position(self) -> tuple[int, int]:
        p = self._pag.position()
        return int(p[0]), int(p[1])

    def move_to(self, x: int, y: int, humanlike: bool = True) -> None:
        if humanlike and self._humanlike:
            for px, py in humanize.bezier_path(self.position(), (x, y)):
                self._pag.moveTo(px, py)
                time.sleep(humanize.rand((0.004, 0.012)))
        self._pag.moveTo(x, y)

    def click(self, button: str = "left", shift: bool = False) -> None:
        if shift:
            self._pag.keyDown("shift")
            time.sleep(humanize.rand((0.03, 0.08)))
        try:
            self._pag.mouseDown(button=button)
            time.sleep(humanize.rand((0.04, 0.11)))
            self._pag.mouseUp(button=button)
        finally:
            if shift:
                time.sleep(humanize.rand((0.03, 0.08)))
                self._pag.keyUp("shift")

    def press(self, key: str) -> None:
        self._pag.keyDown(key)
        time.sleep(humanize.rand((0.04, 0.12)))
        self._pag.keyUp(key)
