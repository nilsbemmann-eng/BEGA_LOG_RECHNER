"""Zufall/Menschlichkeit: variable Wartezeiten, geschwungene Mausbahnen."""
from __future__ import annotations

import math
import random
import time
from typing import Callable, Sequence, Union

Range = Union[float, Sequence[float]]


def rand(r: Range) -> float:
    """Zahl oder [min, max] -> Zufallswert."""
    if isinstance(r, (int, float)):
        return float(r)
    lo, hi = r
    return random.uniform(lo, hi)


def jitter_point(x: int, y: int, radius: int) -> tuple[int, int]:
    if radius <= 0:
        return x, y
    a = random.uniform(0, 2 * math.pi)
    d = radius * math.sqrt(random.random())
    return int(round(x + d * math.cos(a))), int(round(y + d * math.sin(a)))


def bezier_path(start: tuple[float, float], end: tuple[float, float],
                steps: int | None = None) -> list[tuple[int, int]]:
    """Quadratische Bezier-Kurve mit zufaelligem Kontrollpunkt, ease-in-out."""
    (x0, y0), (x1, y1) = start, end
    dist = math.hypot(x1 - x0, y1 - y0)
    if steps is None:
        steps = max(8, min(60, int(dist / 12)))
    off = dist * random.uniform(0.05, 0.2) * random.choice((-1, 1))
    cx = (x0 + x1) / 2 - (y1 - y0) / max(dist, 1) * off
    cy = (y0 + y1) / 2 + (x1 - x0) / max(dist, 1) * off
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)  # smoothstep
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
        pts.append((int(round(x)), int(round(y))))
    return pts


def sleep(seconds: float, should_stop: Callable[[], bool] | None = None) -> None:
    """Unterbrechbares Sleep (reagiert auf Stop-Hotkey)."""
    end = time.monotonic() + max(0.0, seconds)
    while True:
        if should_stop and should_stop():
            return
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.05, left))
