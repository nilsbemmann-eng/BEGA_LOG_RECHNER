"""Hilfswerkzeuge: Screenshot, Template ausschneiden, Match testen."""
from __future__ import annotations

import time
from pathlib import Path

import cv2

from .config import Config
from .matcher import find_template, load_template
from .screen import MssScreen


def make_screen(cfg: Config) -> MssScreen:
    g = cfg.general
    return MssScreen(tuple(g.region) if g.region else None, g.window_title, g.monitor)


def snap(cfg: Config, out: str, delay: float) -> None:
    print(f"Screenshot in {delay:.0f}s - wechsle jetzt ins Spiel ...")
    time.sleep(delay)
    img = make_screen(cfg).grab()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(out, img)
    print(f"gespeichert: {out} ({img.shape[1]}x{img.shape[0]})")


def crop(src: str, out: str) -> None:
    img = cv2.imread(src)
    if img is None:
        raise FileNotFoundError(src)
    print("Rechteck um das Objekt ziehen, ENTER/SPACE = ok, C = abbrechen")
    x, y, w, h = cv2.selectROI("Template auswaehlen", img, showCrosshair=False)
    cv2.destroyAllWindows()
    if w == 0 or h == 0:
        print("abgebrochen")
        return
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(out, img[y:y + h, x:x + w])
    print(f"Template gespeichert: {out} ({w}x{h})")


def test_match(cfg: Config, template: str, threshold: float, delay: float,
               image: str | None = None, out: str = "debug_match.png") -> None:
    """Zeigt Score + schreibt Debug-Bild mit markiertem Treffer (zum Threshold-Tuning)."""
    if image:
        frame = cv2.imread(image)
    else:
        print(f"Capture in {delay:.0f}s ...")
        time.sleep(delay)
        frame = make_screen(cfg).grab()
    tpl = load_template(template)
    m = find_template(frame, tpl, 0.0, cfg.general.scales)
    if m is None:
        print("kein Vergleich moeglich (Template groesser als Bild?)")
        return
    ok = m.score >= threshold
    print(f"bester Score {m.score:.3f} bei ({m.x},{m.y}) scale={m.scale} -> "
          f"{'TREFFER' if ok else 'unter Threshold'} ({threshold})")
    l, t, w, h = m.box
    cv2.rectangle(frame, (l, t), (l + w, t + h), (0, 255, 0) if ok else (0, 0, 255), 2)
    cv2.imwrite(out, frame)
    print(f"Debug-Bild: {out}")
