"""Sound-basierte Biss-Erkennung: System-Ausgabe (Loopback) mitschneiden und auf
den Splash-Sound (ploetzlicher Pegelanstieg im Frequenzband) reagieren.

Windows: WASAPI-Loopback ueber ``soundcard``. Es wird der gesamte Systemton
mitgehoert, daher Musik/Ambiente im Spiel leise und Soundeffekte laut stellen.
"""
from __future__ import annotations

import threading
import time
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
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


# ---------------------------------------------------------------------------
# Mustererkennung: aufgenommenen Splash als Spektrogramm-Muster wiedererkennen
# ---------------------------------------------------------------------------

def make_edges(lo: float, hi: float, n_bands: int) -> np.ndarray:
    return np.geomspace(lo, hi, n_bands + 1)


def band_energies_db(block: np.ndarray, samplerate: int, edges: np.ndarray) -> np.ndarray:
    """Energie (dB) je log-Frequenzband zwischen ``edges`` fuer einen Block."""
    x = block.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    n = len(x)
    w = np.hanning(n)
    power = np.abs(np.fft.rfft(x * w)) ** 2
    idx = np.searchsorted(np.fft.rfftfreq(n, 1.0 / samplerate), edges)
    norm = 2.0 / (n * float(np.sum(w * w)))
    out = np.empty(len(edges) - 1)
    for i in range(len(out)):
        a, b = idx[i], max(idx[i + 1], idx[i] + 1)  # mind. ein Bin je Band
        out[i] = 10.0 * np.log10(float(np.sum(power[a:b])) * norm + 1e-12)
    return out


def write_wav(path: str | Path, samples: np.ndarray, samplerate: int) -> None:
    x = np.clip(np.asarray(samples, dtype=np.float64), -1.0, 1.0)
    ch = 1 if x.ndim == 1 else x.shape[1]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(ch)
        f.setsampwidth(2)
        f.setframerate(samplerate)
        f.writeframes((x * 32767).astype("<i2").tobytes())


def read_wav(path: str | Path, target_sr: Optional[int] = None) -> tuple[np.ndarray, int]:
    """16-bit-PCM-WAV -> (mono float32, samplerate); optional lineares Resampling."""
    with wave.open(str(path), "rb") as f:
        if f.getsampwidth() != 2:
            raise ValueError("Nur 16-bit-PCM-WAV wird unterstuetzt")
        sr, ch = f.getframerate(), f.getnchannels()
        raw = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
    x = raw.reshape(-1, ch).mean(axis=1).astype(np.float32) / 32768.0
    if target_sr and target_sr != sr:
        n_new = int(round(len(x) * target_sr / sr))
        x = np.interp(np.linspace(0, len(x) - 1, n_new), np.arange(len(x)), x).astype(np.float32)
        sr = target_sr
    return x, sr


@dataclass
class SplashPattern:
    """Referenz-Spektrogramm (mehrere Phasenlagen, weil Live-Bloecke nicht zum Onset ausgerichtet sind)."""
    refs: list[np.ndarray]        # je (T, B), z-normalisiert
    edges: np.ndarray
    samplerate: int

    @property
    def frames(self) -> int:
        return self.refs[0].shape[0]

    @classmethod
    def from_samples(cls, samples: np.ndarray, samplerate: int, band: tuple[float, float] = (300.0, 10000.0),
                     n_bands: int = 20, fraction: float = 1.0, phases: int = 4) -> "SplashPattern":
        edges = make_edges(band[0], min(band[1], samplerate / 2 - 1), n_bands)
        raw = []
        for p in range(phases):
            off = p * FRAME // phases
            n = (len(samples) - off) // FRAME
            if n < 4:
                raise ValueError("Referenz zu kurz (mind. ~4 Bloecke = 0.1 s)")
            raw.append(np.stack([band_energies_db(samples[off + i * FRAME: off + (i + 1) * FRAME],
                                                  samplerate, edges) for i in range(n)]))
        t = max(4, int(min(r.shape[0] for r in raw) * fraction))
        return cls([_znorm(r[:t]) for r in raw], edges, samplerate)

    @classmethod
    def from_wav(cls, path: str | Path, samplerate: int = 48000, **kw) -> "SplashPattern":
        x, sr = read_wav(path, samplerate)
        return cls.from_samples(x, sr, **kw)


DYN_RANGE_DB = 40.0  # alles weiter als das unter dem Maximum ist Grundrauschen -> abschneiden


def _znorm(m: np.ndarray) -> np.ndarray:
    """Dynamik nach unten begrenzen (Grundrauschen/digitale Stille egal), dann z-normalisieren."""
    m = np.maximum(m, float(m.max()) - DYN_RANGE_DB)
    sd = float(m.std())
    return (m - m.mean()) / sd if sd > 1e-9 else np.zeros_like(m)


class SplashMatcher:
    """Vergleicht die letzten T Bloecke per Korrelation mit dem Referenz-Spektrogramm.

    Lautstaerke-unabhaengig (z-Normalisierung), reagiert auf Klangfarbe *und* zeitlichen
    Verlauf. Zusaetzlich muss das Fenster mindestens ``min_db`` laut sein.
    """

    def __init__(self, pattern: SplashPattern, threshold: float = 0.8, min_db: float = -45.0):
        self.p, self.threshold, self.min_db = pattern, threshold, min_db
        t = pattern.frames
        self._feats: deque[np.ndarray] = deque(maxlen=t)
        self._levels: deque[float] = deque(maxlen=t)
        self.last_score = 0.0

    def update(self, level_db: float, feat: np.ndarray) -> bool:
        self._feats.append(feat)
        self._levels.append(level_db)
        if len(self._feats) < self.p.frames:
            self.last_score = 0.0
            return False
        win = _znorm(np.stack(self._feats))
        self.last_score = max(float(np.mean(win * r)) for r in self.p.refs)
        return self.last_score >= self.threshold and max(self._levels) >= self.min_db


def scan_wav(path: str | Path, pattern: SplashPattern, band: tuple[float, float],
             threshold: float, min_db: float) -> list[tuple[float, float]]:
    """Offline-Test: (Zeit_s, Score) aller Treffer in einer Aufnahme (je ein Treffer pro Ereignis)."""
    x, sr = read_wav(path, pattern.samplerate)
    m = SplashMatcher(pattern, threshold, min_db)
    hits, last = [], -10.0
    for i in range(len(x) // FRAME):
        b = x[i * FRAME:(i + 1) * FRAME]
        if m.update(band_level_db(b, sr, *band), band_energies_db(b, sr, pattern.edges)):
            t = (i + 1) * FRAME / sr
            if t - last > 2.0:
                hits.append((t, m.last_score))
                last = t
    return hits


def find_event(levels: list[float], skip_blocks: int = 0) -> tuple[int, int, float]:
    """Lautestes Ereignis nach ``skip_blocks``: (Onset-Block, Peak-Block, Abstand zum Median in dB)."""
    lv = np.asarray(levels, dtype=np.float64)
    if len(lv) <= skip_blocks + 1:
        raise ValueError("Aufnahme zu kurz")
    med = float(np.median(lv))
    peak = skip_blocks + int(np.argmax(lv[skip_blocks:]))
    thr = med + 0.4 * (lv[peak] - med)
    onset = peak
    while onset > skip_blocks and lv[onset - 1] > thr:
        onset -= 1
    return onset, peak, float(lv[peak] - med)


def record_loopback(device: Optional[str], seconds: float, samplerate: int = 48000) -> np.ndarray:
    src = LoopbackSource(device, samplerate)
    try:
        chunks = [src.read() for _ in range(int(seconds * samplerate / FRAME))]
    finally:
        src.close()
    return np.concatenate(chunks, axis=0)


def record_splash(device: Optional[str], band: tuple[float, float], out: str, seconds: float = 30,
                  skip: float = 6.0, pre: float = 0.05, length: float = 0.5, samplerate: int = 48000,
                  keep_raw: bool = True) -> None:
    """Nimmt auf, waehrend du angelst, und schneidet das lauteste Ereignis nach ``skip`` s aus."""
    print(f"Aufnahme startet in 3 s und dauert {seconds:.0f} s. Dann sofort die Angel auswerfen und auf den "
          f"Biss warten (NICHT looten/klicken, Wurf-Platscher in den ersten {skip:.0f} s wird ignoriert).")
    time.sleep(3)
    print("REC ...")
    audio = record_loopback(device, seconds, samplerate)
    print("fertig.")
    mono = audio.mean(axis=1) if audio.ndim > 1 else audio
    if keep_raw:
        raw = str(Path(out).with_suffix(".raw.wav"))
        write_wav(raw, mono, samplerate)
        print(f"Rohaufnahme: {raw}")
    n = len(mono) // FRAME
    levels = [band_level_db(mono[i * FRAME:(i + 1) * FRAME], samplerate, *band) for i in range(n)]
    onset, peak, snr = find_event(levels, int(skip * samplerate / FRAME))
    t0 = max(0, onset * FRAME - int(pre * samplerate))
    clip = mono[t0: t0 + int((pre + length) * samplerate)]
    write_wav(out, clip, samplerate)
    print(f"Ereignis bei {onset * FRAME / samplerate:.1f} s (Peak {levels[peak]:.1f} dB, "
          f"{snr:.1f} dB ueber Median). Muster gespeichert: {out} ({len(clip) / samplerate:.2f} s)")
    if snr < 12:
        print("WARNUNG: Ereignis hebt sich kaum ab - Musik/Ambiente leiser stellen und erneut aufnehmen.")


def pattern_meter(device: Optional[str], band: tuple[float, float], pattern: SplashPattern,
                  threshold: float, min_db: float, seconds: float, samplerate: int = 48000) -> None:
    """Live-Anzeige der Korrelation zum Einstellen von pattern_threshold/pattern_min_db."""
    mon = make_loopback_monitor(device, band, pattern.edges, samplerate)
    mon.start()
    m = SplashMatcher(pattern, threshold, min_db)
    end, best, beat = time.monotonic() + seconds, 0.0, time.monotonic()
    print(f"Muster: {pattern.frames} Bloecke ({pattern.frames * FRAME / samplerate:.2f} s). "
          f"Zeige Treffer ab Score 0.4; '<<< BISS' = wuerde ausloesen (Schwelle {threshold}).")
    try:
        while time.monotonic() < end:
            for fr in mon.drain_frames():
                hit = m.update(fr.level, fr.feat)
                best = max(best, m.last_score)
                if m.last_score >= 0.4 or hit:
                    print(f"score {m.last_score:5.2f}  pegel {fr.level:6.1f} dB{'  <<< BISS' if hit else ''}")
            if time.monotonic() - beat > 5:
                print(f"... hoere zu (bester Score bisher {best:.2f})")
                beat = time.monotonic()
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        mon.stop()


FRAME = 1024  # Blockgroesse fuer Live-Aufnahme UND Referenzanalyse (muss identisch sein)


@dataclass(frozen=True)
class AudioFrame:
    level: float                          # Pegel im ``sound_band`` (dBFS)
    feat: Optional[np.ndarray] = None     # Log-Bandenergien (dB) fuer die Mustererkennung


class AudioSource(Protocol):
    samplerate: int

    def read(self) -> np.ndarray: ...
    def close(self) -> None: ...


class LoopbackSource:
    """WASAPI-Loopback des Standard-Lautsprechers (oder ``device`` per Namensteil)."""

    def __init__(self, device: Optional[str] = None, samplerate: int = 48000, block: int = FRAME):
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
                 band: tuple[float, float] = (800.0, 6000.0), max_keep: int = 2000,
                 feature_edges: Optional[np.ndarray] = None):
        self._factory = source_factory
        self.band = band
        self.feature_edges = feature_edges
        self._levels: deque[AudioFrame] = deque(maxlen=max_keep)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.error: Optional[BaseException] = None

    def process_block(self, block: np.ndarray, samplerate: int) -> float:
        lvl = band_level_db(block, samplerate, *self.band)
        feat = (band_energies_db(block, samplerate, self.feature_edges)
                if self.feature_edges is not None else None)
        with self._lock:
            self._levels.append(AudioFrame(lvl, feat))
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

    def drain_frames(self) -> list[AudioFrame]:
        with self._lock:
            out = list(self._levels)
            self._levels.clear()
        return out

    def drain(self) -> list[float]:
        return [f.level for f in self.drain_frames()]


def make_loopback_monitor(device: Optional[str], band: tuple[float, float],
                          feature_edges: Optional[np.ndarray] = None,
                          samplerate: int = 48000) -> AudioMonitor:
    return AudioMonitor(lambda: LoopbackSource(device, samplerate), band,
                        feature_edges=feature_edges)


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
