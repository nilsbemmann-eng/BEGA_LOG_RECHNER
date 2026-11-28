"""Generischer Klicker: sucht Bilder auf dem Schirm und klickt darauf."""
from __future__ import annotations

import time
from typing import Callable, Optional

from . import humanize
from .config import Clicker, General
from .hotkeys import Control
from .inputs import Mouse
from .matcher import find_template, load_template
from .screen import Screen


def run_clicker(cfg: Clicker, gen: General, screen: Screen, mouse: Mouse, ctrl: Control,
                log: Callable[[str], None] = print,
                sleep: Callable[[float, Optional[Callable[[], bool]]], None] = humanize.sleep) -> int:
    templates = {t.name: load_template(t.template) for t in cfg.targets}
    last_click: dict[str, float] = {}
    clicks = 0
    started = time.monotonic()
    while not ctrl.stopped:
        ctrl.wait_if_paused()
        if gen.max_minutes and time.monotonic() - started > gen.max_minutes * 60:
            log("[clicker] max_minutes erreicht")
            break
        frame = screen.grab()
        ox, oy = screen.origin
        for t in cfg.targets:
            if time.monotonic() < last_click.get(t.name, 0):
                continue
            img, off = frame, (0, 0)
            if t.search_region:
                l, tp, w, h = t.search_region
                img, off = frame[tp:tp + h, l:l + w], (l, tp)
            m = find_template(img, templates[t.name], t.threshold, gen.scales)
            if not m:
                continue
            x, y = humanize.jitter_point(ox + off[0] + m.x, oy + off[1] + m.y, t.jitter)
            mouse.move_to(x, y, gen.humanlike_moves)
            sleep(humanize.rand((0.05, 0.15)), lambda: ctrl.stopped)
            mouse.click(t.button, t.shift)
            clicks += 1
            last_click[t.name] = time.monotonic() + humanize.rand(t.cooldown)
            log(f"[clicker] {t.name} @({x},{y}) score={m.score:.2f}  (#{clicks})")
            if cfg.max_clicks and clicks >= cfg.max_clicks:
                return clicks
        sleep(humanize.rand(cfg.poll_interval), lambda: ctrl.stopped)
    return clicks
