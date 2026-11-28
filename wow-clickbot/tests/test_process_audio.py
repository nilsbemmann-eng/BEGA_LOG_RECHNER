"""Ton nur vom WoW-Prozess (proc-tap), ohne Windows durch Fake-Tap getestet."""
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from clickbot.audio import (FRAME, AudioMonitor, ProcessSource, SplashMatcher, find_pids_by_name,
                            make_source_factory, resolve_pid)
from clickbot.config import load_config
from tests.test_pattern import SR, pattern, splash, stream  # noqa: F401  (pattern = Fixture)


class FakeTap:
    """Wie proctap.ProcTap: on_data(pcm_bytes, frames) aus eigenem Thread, unregelmaessige Chunks."""

    def __init__(self, data=None, fmt=None, chunk=480, fail_start=False):
        self.data, self.fmt, self.chunk, self.fail = data, fmt, chunk, fail_start
        self.calls, self._cb = [], None

    def __call__(self, pid, on_data=None):          # dient als tap_factory
        self.pid, self._cb = pid, on_data
        return self

    def get_format(self):
        return self.fmt

    def start(self):
        if self.fail:
            raise OSError("kein Audio-Stream")
        self.calls.append("start")
        if self.data is not None:
            threading.Thread(target=self._feed, daemon=True).start()

    def _feed(self):
        d = self.data
        for i in range(0, len(d), self.chunk):
            c = d[i:i + self.chunk]
            self._cb(c.tobytes(), len(c))
            time.sleep(0.0005)

    def stop(self):
        self.calls.append("stop")

    def close(self):
        self.calls.append("close")


def stereo(mono):
    return np.stack([mono, mono * 0.5], axis=1).astype(np.float32)


def test_blocks_have_correct_size_and_content():
    data = stereo(np.linspace(-0.8, 0.8, FRAME * 3, dtype=np.float32))
    src = ProcessSource(4242, tap_factory=FakeTap(data))
    blocks = [src.read() for _ in range(3)]
    assert all(b.shape == (FRAME, 2) for b in blocks)
    np.testing.assert_allclose(np.concatenate(blocks), data, atol=1e-6)   # lueckenlos, richtige Reihenfolge
    assert src.samplerate == 48000


def test_int16_format_and_samplerate_from_get_format():
    pcm = (np.stack([np.full(FRAME, 16384), np.full(FRAME, -16384)], axis=1)).astype("<i2")
    tap = FakeTap(pcm, fmt={"format": "int16", "sample_rate": 44100, "channels": 2})
    src = ProcessSource(1, tap_factory=tap)
    b = src.read()
    assert src.samplerate == 44100
    np.testing.assert_allclose(b[:, 0], 0.5, atol=1e-4)
    np.testing.assert_allclose(b[:, 1], -0.5, atol=1e-4)


def test_silent_process_yields_silence_in_realtime():
    src = ProcessSource(1, tap_factory=FakeTap(None))          # sendet nie Daten
    t0 = time.monotonic()
    blocks = [src.read() for _ in range(6)]
    dt = time.monotonic() - t0
    assert all(b.shape == (FRAME, 2) and not b.any() for b in blocks)
    assert dt >= 0.15 + 5 * FRAME / 48000 * 0.8                  # Zeitachse laeuft weiter


def test_close_and_start_failure():
    tap = FakeTap(None)
    ProcessSource(1, tap_factory=tap).close()
    assert tap.calls == ["start", "stop", "close"]
    with pytest.raises(RuntimeError, match="konnte nicht gestartet"):
        ProcessSource(7, tap_factory=FakeTap(None, fail_start=True))


def test_missing_proctap_gives_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "proctap", None)           # Import schlaegt fehl
    with pytest.raises(RuntimeError, match="pip install proc-tap"):
        ProcessSource(1)


def fake_runner(stdout):
    return lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=stdout, stderr="")


def test_find_pids_parses_tasklist_csv():
    out = '"Wow.exe","1234","Console","1","612,340 K"\n"Wow.exe","5678","Console","1","500,000 K"\n'
    assert find_pids_by_name("Wow.exe", fake_runner(out)) == [1234, 5678]
    assert find_pids_by_name("wow.exe", fake_runner(out)) == [1234, 5678]            # case-insensitive
    assert find_pids_by_name("Wow.exe", fake_runner(
        "INFO: Keine Tasks laufen mit den angegebenen Kriterien.\n")) == []
    assert find_pids_by_name("Wow.exe", fake_runner('"Other.exe","9","Console","1","1 K"\n')) == []


def test_resolve_pid_name_then_window_then_error(monkeypatch):
    import clickbot.audio as audio
    import clickbot.screen as screen
    monkeypatch.setattr(audio, "find_pids_by_name", lambda exe, *a, **k: [321] if exe == "Wow.exe" else [])
    monkeypatch.setattr(screen, "window_pid", lambda t: 654 if t == "World of Warcraft" else None)
    assert resolve_pid("Wow.exe", "World of Warcraft") == 321      # Name hat Vorrang
    assert resolve_pid("Anders.exe", "World of Warcraft") == 654   # sonst Fenstertitel
    assert resolve_pid(None, "World of Warcraft") == 654
    with pytest.raises(RuntimeError, match="audio-procs"):
        resolve_pid("Anders.exe", "Nope")
    with pytest.raises(RuntimeError, match="audio_source: system"):
        resolve_pid(None, None)


def test_factory_kinds(monkeypatch):
    assert callable(make_source_factory("system"))
    with pytest.raises(ValueError, match="system"):
        make_source_factory("kaputt")
    import clickbot.audio as audio
    monkeypatch.setattr(audio, "resolve_pid", lambda p, w: 99)
    seen = {}

    class Stub:
        def __init__(self, pid):
            seen["pid"] = pid

    monkeypatch.setattr(audio, "ProcessSource", Stub)
    make_source_factory("process", process="Wow.exe", window_title="X")()
    assert seen["pid"] == 99


def test_monitor_plus_matcher_detects_splash_from_process_stream(pattern):
    mono = stream(splash(seed=11), lead=1.0, tail=1.0)
    tap = FakeTap(stereo(mono), chunk=700)
    mon = AudioMonitor(lambda: ProcessSource(5, tap_factory=tap), band=(800.0, 6000.0),
                       feature_edges=pattern.edges)
    mon.start()
    m, hit, deadline = SplashMatcher(pattern, 0.75), False, time.monotonic() + 8
    try:
        while not hit and time.monotonic() < deadline:
            for fr in mon.drain_frames():
                hit = hit or m.update(fr.level, fr.feat)
            time.sleep(0.01)
    finally:
        mon.stop()
    assert hit, f"best score {m.last_score:.2f}"


def test_config_audio_source_fields(tmp_path):
    (tmp_path / "c.yaml").write_text("fishing:\n  audio_source: process\n  audio_process: Wow.exe\n")
    f = load_config(tmp_path / "c.yaml").fishing
    assert (f.audio_source, f.audio_process) == ("process", "Wow.exe")
