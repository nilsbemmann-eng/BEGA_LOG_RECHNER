"""Globale Hotkeys: Pause/Resume und Stop."""
from __future__ import annotations

import threading


class Control:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._pause = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def toggle_pause(self) -> None:
        if self._pause.is_set():
            self._pause.clear()
            print("[bot] weiter")
        else:
            self._pause.set()
            print("[bot] PAUSE")

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def wait_if_paused(self) -> None:
        while self._pause.is_set() and not self._stop.is_set():
            self._stop.wait(0.1)


def install_hotkeys(ctrl: Control, pause_key: str = "<f9>", stop_key: str = "<f10>"):
    """Startet Listener (pynput). Gibt Listener oder None zurueck."""
    try:
        from pynput import keyboard
    except Exception as e:  # kein Display / nicht installiert
        print(f"[bot] Hotkeys nicht verfuegbar ({e}); Notaus: Maus in obere linke Ecke.")
        return None
    listener = keyboard.GlobalHotKeys({pause_key: ctrl.toggle_pause, stop_key: ctrl.stop})
    listener.daemon = True
    listener.start()
    print(f"[bot] Hotkeys: {pause_key} = Pause/Weiter, {stop_key} = Stop")
    return listener
