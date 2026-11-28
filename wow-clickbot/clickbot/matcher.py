"""Template-Matching mit OpenCV (optional mehrskaliert)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import cv2
import numpy as np


@dataclass(frozen=True)
class Match:
    x: int          # Mittelpunkt, relativ zum durchsuchten Bild
    y: int
    w: int          # Groesse des (ggf. skalierten) Templates
    h: int
    score: float    # 0..1, hoeher = besser
    scale: float

    @property
    def box(self) -> tuple[int, int, int, int]:
        """(left, top, width, height)"""
        return (self.x - self.w // 2, self.y - self.h // 2, self.w, self.h)


def load_template(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Template nicht lesbar: {path}")
    return img


def _gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def find_template(
    haystack: np.ndarray,
    template: np.ndarray,
    threshold: float = 0.8,
    scales: Sequence[float] = (1.0,),
) -> Optional[Match]:
    """Bestes Match ueber alle Skalen oder None, wenn unter ``threshold``."""
    hay = _gray(haystack)
    tpl0 = _gray(template)
    best: Optional[Match] = None
    for s in scales:
        tpl = tpl0 if s == 1.0 else cv2.resize(
            tpl0, None, fx=s, fy=s,
            interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR,
        )
        th, tw = tpl.shape[:2]
        if th < 4 or tw < 4 or th > hay.shape[0] or tw > hay.shape[1]:
            continue
        res = cv2.matchTemplate(hay, tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if best is None or score > best.score:
            best = Match(loc[0] + tw // 2, loc[1] + th // 2, tw, th, float(score), s)
    if best is not None and best.score >= threshold:
        return best
    return None
