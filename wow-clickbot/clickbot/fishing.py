"""Angel-Bot: werfen, Bobber per Bild finden, Biss per Bildaenderung erkennen, looten."""
from __future__ import annotations

import random
import time
from collections import deque
from typing import Callable, Optional

import cv2
import numpy as np

from . import humanize
from .audio import AudioFrame, SoundBiteDetector, SplashMatcher, SplashPattern
from .config import Fishing, General
from .hotkeys import Control
from .inputs import Mouse
from .matcher import Match, find_template, load_template
from .screen import Screen


class BiteDetector:
    """Erkennt einen Biss als ploetzlichen Sprung der Bildaenderung rund um den Bobber.

    Die ersten ``calib_frames`` Frames bestimmen das Grundrauschen (Wellen, sanftes
    Wippen). Danach loest ein Biss aus, wenn die mittlere Differenz zum Vorframe
    ``max(min_delta, rauschen * factor)`` an ``frames`` Frames in Folge ueberschreitet.
    """

    def __init__(self, factor: float = 4.0, min_delta: float = 6.0, frames: int = 2,
                 calib_frames: int = 12):
        self.factor, self.min_delta, self.frames = factor, min_delta, frames
        self._calib_n = calib_frames
        self._prev: Optional[np.ndarray] = None
        self._calib: list[float] = []
        self._noise = 0.0
        self._streak = 0
        self.last_diff = 0.0

    @property
    def threshold(self) -> float:
        return max(self.min_delta, self._noise * self.factor)

    def update(self, frame: np.ndarray) -> bool:
        g = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        g = cv2.GaussianBlur(g, (3, 3), 0).astype(np.float32)
        prev, self._prev = self._prev, g
        if prev is None or prev.shape != g.shape:
            return False
        diff = float(np.mean(np.abs(g - prev)))
        self.last_diff = diff
        if len(self._calib) < self._calib_n:
            self._calib.append(diff)
            if len(self._calib) == self._calib_n:
                self._noise = float(np.mean(self._calib))
            return False
        if diff > self.threshold:
            self._streak += 1
        else:
            self._streak = 0
            self._noise = 0.98 * self._noise + 0.02 * diff  # langsam nachfuehren
        return self._streak >= self.frames


class FishingBot:
    def __init__(self, cfg: Fishing, gen: General, screen: Screen, mouse: Mouse, ctrl: Control,
                 log: Callable[[str], None] = print,
                 sleep: Callable[[float, Optional[Callable[[], bool]]], None] = humanize.sleep,
                 audio=None, pattern: Optional[SplashPattern] = None):
        self.cfg, self.gen, self.screen, self.mouse, self.ctrl = cfg, gen, screen, mouse, ctrl
        self.audio = audio  # Objekt mit clear() und drain() -> list[float] (dB-Pegel)
        self.pattern = pattern
        if (cfg.use_sound or cfg.use_pattern) and audio is None:
            log("[fishing] use_sound/use_pattern=true, aber keine Audioquelle - Sound wird ignoriert")
        elif cfg.use_pattern and pattern is None:
            log("[fishing] use_pattern=true, aber kein Muster geladen - Muster wird ignoriert")
        self.log, self._sleep = log, sleep
        if cfg.loot_action not in ("click", "key"):
            raise ValueError("loot_action muss 'click' oder 'key' sein")
        if not cfg.track_bobber:
            if cfg.loot_action == "click":
                raise ValueError("track_bobber=false braucht loot_action: key (ohne Bobber-Position "
                                 "gibt es nichts zum Anklicken)")
            if not (cfg.use_sound or (cfg.use_pattern and pattern is not None)):
                raise ValueError("track_bobber=false braucht use_sound oder use_pattern (mit Muster), "
                                 "sonst gibt es keine Biss-Erkennung")
            if audio is None:
                raise ValueError("track_bobber=false braucht eine Audioquelle (Loopback)")
        self.template = load_template(cfg.bobber_template) if cfg.track_bobber else None
        self.stats = {"casts": 0, "bites": 0, "no_bobber": 0, "timeouts": 0}

    def _audio_frames(self) -> list[AudioFrame]:
        if hasattr(self.audio, "drain_frames"):
            return self.audio.drain_frames()
        return [AudioFrame(l) for l in self.audio.drain()]

    def _wait(self, seconds: float) -> None:
        self._sleep(seconds, lambda: self.ctrl.stopped)

    # -- Schritte ---------------------------------------------------------
    def cast(self) -> None:
        self.mouse.press(self.cfg.cast_key)
        self.stats["casts"] += 1
        self._wait(humanize.rand(self.cfg.cast_wait))

    def find_bobber(self) -> Optional[Match]:
        deadline = time.monotonic() + self.cfg.find_timeout
        while time.monotonic() < deadline and not self.ctrl.stopped:
            frame = self.screen.grab()
            img, off = frame, (0, 0)
            if self.cfg.search_region:
                l, t, w, h = self.cfg.search_region
                img, off = frame[t:t + h, l:l + w], (l, t)
            m = find_template(img, self.template, self.cfg.threshold, self.gen.scales)
            if m:
                return Match(m.x + off[0], m.y + off[1], m.w, m.h, m.score, m.scale)
            self._wait(0.15)
        return None

    def watch_for_bite(self, m: Optional[Match]) -> Optional[tuple[int, int]]:
        """Blockiert bis Biss/Timeout. Gibt (abs_x, abs_y) zum Klicken zurueck oder None.
        Ohne Bobber (``m is None``) nur Sound/Muster; die Position ist dann (0, 0)."""
        c = self.cfg
        cx = cy = 0
        box = None
        if m is not None:
            ox, oy = self.screen.origin
            cx, cy = ox + m.x, oy + m.y
            pad = c.watch_padding
            box = (cx - m.w // 2 - pad, cy - m.h // 2 - pad, m.w + 2 * pad, m.h + 2 * pad)
        self._wait(c.settle_time)
        det = BiteDetector(c.motion_factor, c.motion_min_delta, c.motion_frames)
        snd = pat = None
        if self.audio is not None and (c.use_sound or (c.use_pattern and self.pattern)):
            self.audio.clear()  # Wurf-Platscher und Alt-Pegel verwerfen
            if c.use_sound:
                snd = SoundBiteDetector(c.sound_rise_db, c.sound_min_db, c.sound_frames)
            if c.use_pattern and self.pattern:
                pat = SplashMatcher(self.pattern, c.pattern_threshold, c.pattern_min_db,
                                    c.pattern_rel_db)
        lost = 0
        end = time.monotonic() + c.bite_timeout
        while time.monotonic() < end and not self.ctrl.stopped:
            self.ctrl.wait_if_paused()
            if snd is not None or pat is not None:
                for fr in self._audio_frames():
                    if snd is not None and snd.update(fr.level):
                        self.log(f"[fishing] Biss (Sound {snd.last_level:.1f} dB > "
                                 f"{snd.threshold_db:.1f} dB)")
                        return cx, cy
                    if pat is not None and fr.feat is not None and pat.update(fr.level, fr.feat):
                        self.log(f"[fishing] Biss (Splash-Muster, Score {pat.last_score:.2f})")
                        return cx, cy
            if box is None:  # nur Ton
                self._wait(c.poll_interval)
                continue
            frame = self.screen.grab(box)
            if c.use_motion and det.update(frame):
                self.log(f"[fishing] Biss (Bewegung diff={det.last_diff:.1f} > {det.threshold:.1f})")
                return cx, cy
            if c.use_template_loss:
                found = find_template(frame, self.template, c.threshold * 0.85,
                                      self.gen.scales) is not None
                lost = 0 if found else lost + 1
                if lost >= c.loss_frames:
                    self.log("[fishing] Biss (Bobber verschwunden)")
                    return cx, cy
            self._wait(c.poll_interval)
        return None

    def loot(self, x: int, y: int) -> None:
        c = self.cfg
        self._wait(humanize.rand(c.loot_react))
        if c.loot_action == "key":
            self.mouse.press(c.loot_key)
            self._wait(humanize.rand(c.loot_wait))
            return
        tx, ty = humanize.jitter_point(x, y, c.jitter)
        self.mouse.move_to(tx, ty, self.gen.humanlike_moves)
        self._wait(humanize.rand((0.05, 0.15)))
        self.mouse.click(c.loot_button, c.loot_shift)
        self._wait(humanize.rand(c.loot_wait))

    # -- Hauptschleife ----------------------------------------------------
    def run(self) -> dict:
        c = self.cfg
        started = time.monotonic()
        next_rest = random.randint(*c.rest_every) if c.rest_every else None
        while not self.ctrl.stopped:
            self.ctrl.wait_if_paused()
            if c.max_casts and self.stats["casts"] >= c.max_casts:
                self.log("[fishing] max_casts erreicht")
                break
            if self.gen.max_minutes and time.monotonic() - started > self.gen.max_minutes * 60:
                self.log("[fishing] max_minutes erreicht")
                break
            self.cast()
            m = None
            if c.track_bobber:
                m = self.find_bobber()
                if not m:
                    self.stats["no_bobber"] += 1
                    self.log("[fishing] Bobber nicht gefunden - werfe neu")
                    continue
                self.log(f"[fishing] Bobber @({m.x},{m.y}) score={m.score:.2f} scale={m.scale}")
            pos = self.watch_for_bite(m)
            if pos is None:
                if not self.ctrl.stopped:
                    self.stats["timeouts"] += 1
                    self.log("[fishing] Timeout ohne Biss")
                continue
            self.stats["bites"] += 1
            self.loot(*pos)
            self.log(f"[fishing] Stats: {self.stats}")
            if next_rest is not None and self.stats["casts"] >= next_rest:
                pause = humanize.rand(c.rest_for)
                self.log(f"[fishing] kurze Pause {pause:.0f}s")
                self._wait(pause)
                next_rest = self.stats["casts"] + random.randint(*c.rest_every)
        return self.stats
