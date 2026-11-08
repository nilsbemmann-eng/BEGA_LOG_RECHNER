import time

import cv2
import numpy as np
import pytest

from clickbot.audio import AudioMonitor, SoundBiteDetector, band_level_db
from clickbot.config import Fishing, General
from clickbot.fishing import FishingBot
from clickbot.hotkeys import Control
from tests.test_core import BOBBER, FakeMouse, FakeScreen, make_bot, nosleep, scene

SR = 48000


def tone(freq, amp, n=1024):
    t = np.arange(n) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_band_level_known_sine_and_out_of_band():
    assert band_level_db(tone(2000, 0.5), SR) == pytest.approx(-9.03, abs=0.6)
    assert band_level_db(tone(100, 0.5), SR) < -40          # ausserhalb 800-6000 Hz
    stereo = np.stack([tone(2000, 0.5)] * 2, axis=1)
    assert band_level_db(stereo, SR) == pytest.approx(-9.03, abs=0.6)
    assert band_level_db(np.zeros(1024, np.float32), SR) < -100


def test_sound_detector_burst_triggers_steady_does_not():
    rng = np.random.default_rng(0)
    quiet = lambda: band_level_db(rng.normal(0, 0.003, 1024), SR)
    det = SoundBiteDetector(rise_db=10, min_db=-60, frames=2, calib_blocks=20)
    assert not any(det.update(quiet()) for _ in range(80))
    burst = [band_level_db(tone(2500, 0.2) + rng.normal(0, 0.003, 1024), SR) for _ in range(3)]
    assert any(det.update(b) for b in burst)
    # dauerhaft laute Umgebung -> kein Ausloesen
    loud = SoundBiteDetector(rise_db=10, min_db=-60, frames=2, calib_blocks=20)
    assert not any(loud.update(-20 + rng.normal(0, 0.5)) for _ in range(100))


def test_min_db_blocks_tiny_spikes():
    det = SoundBiteDetector(rise_db=10, min_db=-30, frames=1, calib_blocks=5)
    for _ in range(5):
        det.update(-80)
    assert not det.update(-60)   # +20 dB, aber unter min_db
    assert det.update(-25)


def test_monitor_collects_and_drains_from_thread():
    class Src:
        samplerate = SR
        closed = False

        def read(self):
            time.sleep(0.002)
            return tone(2000, 0.3)

        def close(self):
            Src.closed = True

    mon = AudioMonitor(Src)
    mon.start()
    time.sleep(0.1)
    lv = mon.drain()
    mon.stop()
    assert len(lv) > 5 and all(-15 < x < -10 for x in lv)
    mon.drain()                 # Rest, der vor stop() noch ankam
    assert mon.drain() == [] and Src.closed


def test_monitor_start_reports_error():
    def bad():
        raise RuntimeError("kein Geraet")

    with pytest.raises(RuntimeError, match="kein Geraet"):
        AudioMonitor(bad).start()


class FakeAudio:
    """Liefert pro drain() 6 Pegel; ab dem 6. Aufruf laut (Splash)."""

    def __init__(self):
        self.calls, self.cleared = 0, 0

    def clear(self):
        self.cleared += 1

    def drain(self):
        self.calls += 1
        return [-70.0] * 6 if self.calls <= 5 else [-20.0] * 6


def test_fishing_bites_on_sound_only(tmp_path):
    audio = FakeAudio()
    cv2.imwrite(str(tmp_path / "b.png"), BOBBER)
    cfg = Fishing(bobber_template=str(tmp_path / "b.png"), cast_wait=[0, 0], loot_react=[0, 0],
                  loot_wait=[0, 0], settle_time=0, rest_every=[1000, 1000], max_casts=1,
                  use_motion=False, use_template_loss=False, use_sound=True,
                  sound_min_db=-50, sound_rise_db=10)
    cfg.sound_frames = 2
    static = scene((400, 300), noise_seed=1)          # Bild aendert sich nie
    mouse = FakeMouse()
    logs = []
    bot = FishingBot(cfg, General(), FakeScreen(lambda n, b: static), mouse, Control(),
                     log=logs.append, sleep=nosleep, audio=audio)
    stats = bot.run()
    assert stats["bites"] == 1 and audio.cleared == 1
    assert any("Sound" in l for l in logs)
    click = [e for e in mouse.events if e[0] == "click"][0]
    assert abs(click[3][0] - 400) <= 3


def test_sound_ignored_without_audio_source(tmp_path):
    cv2.imwrite(str(tmp_path / "b.png"), BOBBER)
    logs = []
    FishingBot(Fishing(bobber_template=str(tmp_path / "b.png"), use_sound=True), General(),
               FakeScreen(lambda n, b: scene(None)), FakeMouse(), Control(),
               log=logs.append, sleep=nosleep)
    assert any("ignoriert" in l for l in logs)
