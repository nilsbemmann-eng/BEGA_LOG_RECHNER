"""YAML-Konfiguration -> Dataclasses (mit Defaults)."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Optional

import yaml


@dataclass
class General:
    backend: str = "pyautogui"            # oder "pydirectinput"
    window_title: Optional[str] = None    # z.B. "World of Warcraft" (nur Windows)
    region: Optional[list[int]] = None    # [left, top, w, h]; sonst ganzer Monitor
    monitor: int = 1
    pause_key: str = "<f9>"
    stop_key: str = "<f10>"
    scales: list[float] = field(default_factory=lambda: [1.0])
    humanlike_moves: bool = True
    max_minutes: Optional[float] = None


@dataclass
class Target:
    name: str = "target"
    template: str = ""
    threshold: float = 0.85
    button: str = "left"
    shift: bool = False
    jitter: int = 3                       # Pixel Zufallsversatz beim Klick
    cooldown: list[float] = field(default_factory=lambda: [1.0, 2.0])
    search_region: Optional[list[int]] = None  # relativ zum Capture-Bild


@dataclass
class Clicker:
    targets: list[Target] = field(default_factory=list)
    poll_interval: list[float] = field(default_factory=lambda: [0.3, 0.6])
    max_clicks: Optional[int] = None


@dataclass
class Fishing:
    cast_key: str = "1"
    bobber_template: str = "templates/bobber.png"
    track_bobber: bool = True             # false = kein Bobber-Bild, Biss nur per Sound/Muster
    threshold: float = 0.65
    search_region: Optional[list[int]] = None
    cast_wait: list[float] = field(default_factory=lambda: [2.0, 3.0])
    find_timeout: float = 6.0
    bite_timeout: float = 25.0            # WoW-Angeln dauert max. ~20-30 s
    settle_time: float = 1.0              # Bobber erst beruhigen lassen
    poll_interval: float = 0.03
    watch_padding: int = 12
    # Biss-Erkennung
    use_motion: bool = True               # Pixel-Aenderung rund um den Bobber
    motion_factor: float = 4.0            # x Grundrauschen
    motion_min_delta: float = 6.0         # absolute Mindest-Aenderung (0..255)
    motion_frames: int = 2                # so viele Frames hintereinander
    use_template_loss: bool = True        # Bobber verschwindet = Biss
    loss_frames: int = 4
    # Sound-Erkennung (Splash) per WASAPI-Loopback; wirkt zusaetzlich (ODER-Verknuepfung)
    use_sound: bool = False
    audio_device: Optional[str] = None    # Namensteil des Ausgabegeraets; None = Standard
    sound_band: list[float] = field(default_factory=lambda: [800.0, 6000.0])
    sound_rise_db: float = 10.0           # dB ueber Grundpegel
    sound_min_db: float = -50.0           # absolute Mindestlautstaerke (dBFS)
    sound_frames: int = 2                 # Bloecke (~21 ms) in Folge
    audio_samplerate: int = 48000
    audio_source: str = "system"          # "system" = ganzer Systemton, "process" = nur der WoW-Prozess
    audio_process: Optional[str] = None   # Programmname fuer audio_source: process, z.B. "Wow.exe"
                                          # (sonst wird general.window_title verwendet)
    # Mustererkennung: aufgenommenen Splash wiedererkennen (siehe `record-splash`)
    use_pattern: bool = False
    pattern_file: str = "sounds/splash.wav"
    pattern_threshold: float = 0.75       # gewichtete Korrelation 0..1; hoeher = strenger (record-splash empfiehlt einen Wert)
    pattern_min_db: float = -70.0         # absolute Untergrenze (nur gegen digitale Stille)
    pattern_rel_db: float = 25.0          # Fenster muss mind. (Muster-Peak - X) dB laut sein
    pattern_band: list[float] = field(default_factory=lambda: [300.0, 10000.0])
    pattern_bands: int = 20
    pattern_fraction: float = 0.7         # nur den Anfang des Musters nutzen = schnellere Reaktion
    # Looten/Einholen
    loot_action: str = "click"            # "click" = Rechtsklick auf Bobber, "key" = Taste (z.B. Angelhelper)
    loot_key: str = "space"
    loot_button: str = "right"
    loot_shift: bool = False
    loot_react: list[float] = field(default_factory=lambda: [0.25, 0.6])
    loot_wait: list[float] = field(default_factory=lambda: [1.0, 1.8])
    jitter: int = 2
    rest_every: list[int] = field(default_factory=lambda: [40, 80])   # alle N Wuerfe kurze Pause
    rest_for: list[float] = field(default_factory=lambda: [5.0, 20.0])
    max_casts: Optional[int] = None


@dataclass
class Config:
    mode: str = "fishing"                 # "fishing" | "clicker"
    general: General = field(default_factory=General)
    clicker: Clicker = field(default_factory=Clicker)
    fishing: Fishing = field(default_factory=Fishing)


def _build(cls, data: dict[str, Any]):
    kwargs = {}
    known = {f.name: f for f in fields(cls)}
    for k, v in (data or {}).items():
        if k not in known:
            raise ValueError(f"Unbekannte Option '{k}' in {cls.__name__}")
        if k == "targets":
            v = [_build(Target, x) for x in v]
        elif is_dataclass(getattr(cls(), k, None)):
            v = _build(type(getattr(cls(), k)), v)
        kwargs[k] = v
    return cls(**kwargs)


def load_config(path: str | Path) -> Config:
    p = Path(path)
    cfg = _build(Config, yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    # Template-Pfade relativ zur Config-Datei aufloesen
    base = p.parent
    fp = Path(cfg.fishing.bobber_template)
    if not fp.is_absolute():
        cfg.fishing.bobber_template = str((base / fp).resolve())
    pf = Path(cfg.fishing.pattern_file)
    if not pf.is_absolute():
        cfg.fishing.pattern_file = str((base / pf).resolve())
    for t in cfg.clicker.targets:
        tp = Path(t.template)
        if not tp.is_absolute():
            t.template = str((base / tp).resolve())
    return cfg
