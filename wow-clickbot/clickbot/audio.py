"""Sound-basierte Biss-Erkennung: System-Ausgabe (Loopback) mitschneiden und auf
den Splash-Sound (ploetzlicher Pegelanstieg im Frequenzband) reagieren.

Windows: WASAPI-Loopback ueber ``soundcard``. Es wird der gesamte Systemton
mitgehoert, daher Musik/Ambiente im Spiel leise und Soundeffekte laut stellen.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Optional, Protocol

import numpy as np


def band_level_db(block: np.ndarray, samplerate: int, lo: float = 800.0, hi: float = 6000.0) -> float:
    """Pegel (dBFS, Mean-Square) eines Blocks im Band ``lo..hi`` Hz. Block: (n,) oder (n, ch)."""
    x = block.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    n = len(x)
    if n < 8:
        return -120.0
    w = np.hanning(n)
    spec = np.fft.rfft(x * w)
    freqs = np.fft.rfftfreq(n, 1.0 / samplerate)
    mask = (freqs >= lo) & (freqs <= hi)
    ms = 2.0 * float(np.sum(np.abs(spec[mask]) ** 2)) / (n * float(np.sum(w * w)))
    return 10.0 * np.log10(ms + 1e-12)


class SoundBiteDetector:
    """Biss = Pegel liegt ``rise_db`` ueber dem Grundpegel (und ueber ``min_db``)
    in ``frames`` Bloecken hintereinander. Die ersten ``calib_blocks`` Bloecke
    legen den Grundpegel fest (Mittelwert in dB)."""

    def __init__(self, rise_db: float = 10.0, min_db: float = -50.0, frames: int = 2,
                 calib_blocks: int = 24):
        self.rise_db, self.min_db, self.frames = rise_db, min_db, frames
        self._n = calib_blocks
        self._calib: list[float] = []
        self._base = -120.0
        self._streak = 0
        self.last_level = -120.0

    @property
    def calibrated(self) -> bool:
        return len(self._calib) >= self._n

    @property
    def threshold_db(self) -> float:
        return max(self.min_db, self._base + self.rise_db)

    def update(self, level_db: float) -> bool:
        self.last_level = level_db
        if not self.calibrated:
            self._calib.append(level_db)
            if self.calibrated:
                self._base = float(np.mean(self._calib))
            return False
        if level_db > self.threshold_db:
            self._streak += 1
        else:
            self._streak = 0
            self._base = 0.98 * self._base + 0.02 * level_db
        return self._streak >= self.frames


class AudioSource(Protocol):
    samplerate: int

    def read(self) -> np.ndarray: ...
    def close(self) -> None: ...


class LoopbackSource:
    """WASAPI-Loopback des Standard-Lautsprechers (oder ``device`` per Namensteil)."""

    def __init__(self, device: Optional[str] = None, samplerate: int = 48000, block: int = 1024):
        import soundcard as sc

        spk = None
        if device:
            spk = next((s for s in sc.all_speakers() if device.lower() in s.name.lower()), None)
            if spk is None:
                raise RuntimeError(f"Audio-Geraet '{device}' nicht gefunden: "
                                   f"{[s.name for s in sc.all_speakers()]}")
        spk = spk or sc.default_speaker()
        mic = sc.get_microphone(spk.name, include_loopback=True)
        self.name = spk.name
        self.samplerate, self._block = samplerate, block
        self._ctx = mic.recorder(samplerate=samplerate, channels=2, blocksize=block)
        self._rec = self._ctx.__enter__()

    def read(self) -> np.ndarray:
        return self._rec.record(numframes=self._block)

    def close(self) -> None:
        try:
            self._ctx.__exit__(None, None, None)
        except Exception:
            pass


def list_output_devices() -> list[str]:
    import soundcard as sc
    return [s.name for s in sc.all_speakers()]


class AudioMonitor:
    """Hintergrund-Thread: liest Bloecke, speichert deren Band-Pegel (dB).

    ``drain()`` liefert die seit dem letzten Aufruf neuen Pegel, ``clear()`` verwirft alte.
    ``process_block`` ist auch direkt aufrufbar (Tests).
    """

    def __init__(self, source_factory: Optional[Callable[[], AudioSource]] = None,
                 band: tuple[float, float] = (800.0, 6000.0), max_keep: int = 2000):
        self._factory = source_factory
        self.band = band
        self._levels: deque[float] = deque(maxlen=max_keep)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.error: Optional[BaseException] = None

    def process_block(self, block: np.ndarray, samplerate: int) -> float:
        lvl = band_level_db(block, samplerate, *self.band)
        with self._lock:
            self._levels.append(lvl)
        return lvl

    def _run(self) -> None:
        src = None
        try:
            src = self._factory()  # im Thread erzeugen (COM/WASAPI ist thread-gebunden)
            self._ready.set()
            while not self._stop.is_set():
                self.process_block(src.read(), src.samplerate)
        except BaseException as e:  # noqa: BLE001
            self.error = e
        finally:
            self._ready.set()
            if src is not None:
                src.close()

    def start(self, timeout: float = 5.0) -> None:
        if self._factory is None:
            raise RuntimeError("keine Audioquelle konfiguriert")
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="audio-monitor")
        self._thread.start()
        self._ready.wait(timeout)
        if self.error:
            raise RuntimeError(f"Audio-Loopback konnte nicht gestartet werden: {self.error}")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def clear(self) -> None:
        with self._lock:
            self._levels.clear()

    def drain(self) -> list[float]:
        with self._lock:
            out = list(self._levels)
            self._levels.clear()
        return out


def make_loopback_monitor(device: Optional[str], band: tuple[float, float]) -> AudioMonitor:
    return AudioMonitor(lambda: LoopbackSource(device), band)


def live_meter(device: Optional[str], band: tuple[float, float], rise_db: float, min_db: float,
               seconds: float, frames: int = 2) -> None:
    """Konsolen-Pegelanzeige zum Einstellen von rise_db/min_db/band."""
    mon = make_loopback_monitor(device, band)
    mon.start()
    det = SoundBiteDetector(rise_db, min_db, frames)
    end = time.monotonic() + seconds
    print(f"Pegel im Band {band[0]:.0f}-{band[1]:.0f} Hz. Wirf die Angel aus und warte auf den Biss. "
          "'<<< BISS' = wuerde ausloesen.")
    try:
        while time.monotonic() < end:
            for lvl in mon.drain():
                hit = det.update(lvl)
                if not det.calibrated:
                    continue
                bar = "#" * max(0, int((lvl + 90) / 2))
                print(f"{lvl:6.1f} dB (Schwelle {det.threshold_db:6.1f}) {bar}"
                      f"{'  <<< BISS' if hit else ''}")
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        mon.stop()
