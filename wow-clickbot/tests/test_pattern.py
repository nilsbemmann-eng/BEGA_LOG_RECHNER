import cv2
import numpy as np
import pytest

from clickbot.audio import (FRAME, AudioMonitor, SplashMatcher, SplashPattern, band_level_db,
                            band_energies_db, diagnose_wav, find_event, read_wav, recommend_threshold,
                            scan_wav, write_wav)
from clickbot.config import Fishing, General, load_config
from clickbot.fishing import FishingBot
from clickbot.hotkeys import Control
from tests.test_core import BOBBER, FakeMouse, FakeScreen, nosleep, scene

SR = 48000
BAND = (800.0, 6000.0)


def _t(sec):
    return np.arange(int(sec * SR)) / SR


def splash(seed=1, sec=0.5, amp=0.25):
    """Rauschen mit Hochpass-Tilt, schnellem Attack, exponentiellem Abklingen + Chirp."""
    r = np.random.default_rng(seed)
    t = _t(sec)
    noise = np.diff(r.normal(0, 1, len(t) + 1))
    env = np.minimum(t / 0.01, 1) * np.exp(-t / 0.12)
    chirp = np.sin(2 * np.pi * (2000 * t + 3000 * t * t))
    return (amp * env * (0.6 * noise / noise.std() + 0.8 * chirp)).astype(np.float32)


def flat_burst(seed=2, sec=0.5, amp=0.25):          # gleiche Lautstaerke, Rauschen, KEIN Abklingen
    r = np.random.default_rng(seed)
    return (amp * r.normal(0, 1, int(sec * SR)) / 3).astype(np.float32)


def lowpass_decay(seed=3, sec=0.5, amp=0.25):       # dunkel + Abklingen (z.B. Donner/Wasserrauschen)
    r = np.random.default_rng(seed)
    x = np.convolve(r.normal(0, 1, int(sec * SR)), np.ones(40) / 40, mode="same")
    return (amp * np.exp(-_t(sec) / 0.12) * x / x.std() / 3).astype(np.float32)


def steady_tone(sec=0.5, amp=0.25):
    return (amp * np.sin(2 * np.pi * 1000 * _t(sec))).astype(np.float32)


def stream(sound=None, lead=2.0, tail=1.5, offset=0, gain=1.0, ambient=0.003, seed=7):
    r = np.random.default_rng(seed)
    n_lead, n_tail = int(lead * SR) + offset, int(tail * SR)
    parts = [r.normal(0, ambient, n_lead)]
    if sound is not None:
        parts.append(sound * gain + r.normal(0, ambient, len(sound)))
    parts.append(r.normal(0, ambient, n_tail))
    return np.concatenate(parts).astype(np.float32)


@pytest.fixture(scope="module")
def pattern():
    # Referenz mit kurzem Vorlauf, wie ihn record-splash mitschneidet
    ref = np.concatenate([np.zeros(2400, np.float32), splash(seed=1)])
    return SplashPattern.from_samples(ref, SR, fraction=1.0)


def score_stream(pattern, audio, thr=0.8, min_db=-45.0):
    """Gibt (maximaler Score, erster Treffer-Blockindex oder None) zurueck."""
    m = SplashMatcher(pattern, thr, min_db)
    best, first = 0.0, None
    for i in range(len(audio) // FRAME):
        b = audio[i * FRAME:(i + 1) * FRAME]
        hit = m.update(band_level_db(b, SR, *BAND), band_energies_db(b, SR, pattern.edges))
        best = max(best, m.last_score if m.last_score else 0)
        if hit and first is None:
            first = i
    return best, first


@pytest.mark.parametrize("offset", [0, 300, 700])
@pytest.mark.parametrize("gain", [1.0, 0.4, 0.15])
def test_pattern_found_at_any_offset_and_volume(pattern, offset, gain):
    best, first = score_stream(pattern, stream(splash(seed=11), offset=offset, gain=gain))
    assert first is not None, f"score {best:.2f}"
    assert best > 0.85


@pytest.mark.parametrize("name,sound", [("flat", flat_burst()), ("lowpass", lowpass_decay()),
                                        ("tone", steady_tone())])
def test_other_sounds_rejected(pattern, name, sound):
    best, first = score_stream(pattern, stream(sound, offset=123))
    assert first is None, f"{name}: score {best:.2f}"


def test_ambient_only_rejected(pattern):
    best, first = score_stream(pattern, stream(None, lead=6, tail=0))
    assert first is None and best < 0.6


def test_min_db_gate(pattern):
    # sehr leiser Splash: Muster passt, aber unter pattern_min_db -> kein Treffer
    best, first = score_stream(pattern, stream(splash(seed=11), gain=0.002, ambient=0.00002),
                               min_db=-45)
    assert first is None


def test_fraction_triggers_earlier(pattern):
    full = score_stream(pattern, stream(splash(seed=11)))[1]
    short = SplashPattern.from_samples(np.concatenate([np.zeros(2400, np.float32), splash(seed=1)]),
                                       SR, fraction=0.5)
    early = score_stream(short, stream(splash(seed=11)))[1]
    assert early is not None and early < full


def test_wav_roundtrip_scan_and_resample(tmp_path, pattern):
    x = stream(splash(seed=5), lead=3, tail=2)
    write_wav(tmp_path / "raw.wav", x, SR)
    y, sr = read_wav(tmp_path / "raw.wav")
    assert sr == SR and len(y) == len(x) and np.max(np.abs(x - y)) < 1e-3
    hits = scan_wav(tmp_path / "raw.wav", pattern, BAND, 0.8, -45)
    assert len(hits) == 1 and 3.0 < hits[0][0] < 4.0
    z, sr2 = read_wav(tmp_path / "raw.wav", 24000)
    assert sr2 == 24000 and abs(len(z) - len(x) / 2) <= 1
    # Muster direkt aus WAV
    write_wav(tmp_path / "ref.wav", splash(seed=1), SR)
    assert SplashPattern.from_wav(tmp_path / "ref.wav", SR).frames >= 10


def test_find_event_skips_cast_splash():
    lv = [-70.0] * 100
    lv[10:14] = [-30, -25, -28, -40]          # Wurf-Platscher (soll ignoriert werden)
    lv[60:66] = [-60, -35, -20, -22, -30, -50]  # Biss
    onset, peak, snr = find_event(lv, skip_blocks=30)
    assert peak == 62 and onset == 61 and snr > 40


def test_pattern_too_short_rejected():
    with pytest.raises(ValueError):
        SplashPattern.from_samples(np.zeros(2000, np.float32), SR)


class StreamAudio:
    """Spielt einen Audiostream ueber einen echten AudioMonitor ab (pro drain ~6 Bloecke)."""

    def __init__(self, audio, pattern):
        self.mon = AudioMonitor(band=BAND, feature_edges=pattern.edges)
        self.audio, self.i, self.cleared = audio, 0, 0

    def clear(self):
        self.cleared += 1
        self.mon.clear()

    def drain_frames(self):
        for _ in range(6):
            b = self.audio[self.i * FRAME:(self.i + 1) * FRAME]
            self.i += 1
            if len(b) == FRAME:
                self.mon.process_block(b, SR)
        return self.mon.drain_frames()


def fishing_cfg(tmp_path, **kw):
    cv2.imwrite(str(tmp_path / "b.png"), BOBBER)
    return Fishing(bobber_template=str(tmp_path / "b.png"), cast_wait=[0, 0], loot_react=[0, 0],
                   loot_wait=[0, 0], settle_time=0, rest_every=[1000, 1000], max_casts=1,
                   use_motion=False, use_template_loss=False, **kw)


def test_fishing_bites_on_pattern_not_on_loud_decoy(tmp_path, pattern):
    # erst lauter Dummy (Ton), dann echter Splash -> Klick erst beim Splash
    decoy = stream(steady_tone(), lead=1.0, tail=0.3)
    real = stream(splash(seed=11), lead=0.5, tail=1.5)
    audio = np.concatenate([decoy, real])
    # use_sound ist AUS, nur Muster
    cfg = fishing_cfg(tmp_path, use_pattern=True, pattern_threshold=0.8)
    logs, mouse = [], FakeMouse()
    sa = StreamAudio(audio, pattern)
    bot = FishingBot(cfg, General(), FakeScreen(lambda n, b: scene((400, 300), noise_seed=1)),
                     mouse, Control(), log=logs.append, sleep=nosleep, audio=sa, pattern=pattern)
    stats = bot.run()
    assert stats["bites"] == 1 and sa.cleared == 1
    assert any("Splash-Muster" in l for l in logs)
    # Treffer darf nicht schon im Dummy-Teil liegen
    assert sa.i * FRAME > len(decoy)


def test_pattern_without_pattern_object_warns(tmp_path):
    logs = []
    FishingBot(fishing_cfg(tmp_path, use_pattern=True), General(),
               FakeScreen(lambda n, b: scene(None)), FakeMouse(), Control(),
               log=logs.append, sleep=nosleep, audio=AudioMonitor())
    assert any("kein Muster" in l for l in logs)


def test_config_resolves_pattern_path(tmp_path):
    (tmp_path / "c.yaml").write_text("fishing:\n  use_pattern: true\n  pattern_file: s/x.wav\n")
    cfg = load_config(tmp_path / "c.yaml")
    assert cfg.fishing.use_pattern and cfg.fishing.pattern_file == str((tmp_path / "s/x.wav").resolve())


def test_record_splash_end_to_end(tmp_path, monkeypatch, capsys):
    import clickbot.audio as audio
    cast = splash(seed=21, amp=0.5)                       # lauter Wurf-Platscher bei 1 s (wird ignoriert)
    bite = splash(seed=22)
    rec = np.random.default_rng(5).normal(0, 0.003, 20 * SR).astype(np.float32)
    rec[1 * SR:1 * SR + len(cast)] += cast
    rec[12 * SR + 500:12 * SR + 500 + len(bite)] += bite   # Biss bei ~12 s
    monkeypatch.setattr(audio, "record_loopback", lambda *a, **k: np.stack([rec, rec], axis=1))
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    out = tmp_path / "sounds" / "splash.wav"
    audio.record_splash(None, BAND, str(out), seconds=20, skip=6.0, pre=0.05, length=0.5)
    assert out.exists() and (tmp_path / "sounds" / "splash.raw.wav").exists()
    clip, sr = read_wav(out)
    assert 0.5 < len(clip) / sr < 0.6
    printed = capsys.readouterr().out
    assert "WARNUNG" not in printed and "Empfehlung pattern_threshold" in printed
    pat = SplashPattern.from_wav(out, SR, fraction=0.7)
    hits = scan_wav(tmp_path / "sounds" / "splash.raw.wav", pat, BAND, 0.8, -45)
    assert any(11.9 < t < 13.2 for t, _ in hits)


# --- Robustheit gegen Musik/Umgebung, relatives Pegel-Tor, Diagnose ---------------------------

def music_bg(sec=4.0, noise=0.003, seed=0):
    t = _t(sec)
    m = 0.05 * (np.sin(2 * np.pi * 440 * t) + np.sin(2 * np.pi * 880 * t) + 0.6 * np.sin(2 * np.pi * 1320 * t))
    return (m + np.random.default_rng(seed).normal(0, noise, len(t))).astype(np.float32)


def mixed(sound, bg, gain=0.4, off=2 * SR + 300):
    a = bg.copy()
    if sound is not None:
        a[off:off + len(sound)] += sound * gain
    return a


@pytest.mark.parametrize("noise", [0.003, 0.02])
def test_detects_splash_over_music_and_noise(pattern, noise):
    bg = music_bg(noise=noise)
    best, first = score_stream(pattern, mixed(splash(seed=11), bg), thr=0.75)
    assert first is not None and best > 0.8, f"score {best:.2f}"


@pytest.mark.parametrize("sound", [None, "flat", "tone"])
def test_music_alone_or_other_sound_over_music_rejected(pattern, sound):
    snd = {None: None, "flat": flat_burst(), "tone": steady_tone()}[sound]
    best, first = score_stream(pattern, mixed(snd, music_bg(noise=0.02)), thr=0.75)
    assert first is None, f"score {best:.2f}"


def test_relative_gate_depends_on_pattern_peak(pattern):
    quiet = mixed(splash(seed=11), np.random.default_rng(1).normal(0, 1e-5, 4 * SR).astype(np.float32),
                  gain=0.03)
    blocked = SplashMatcher(pattern, 0.75, -70.0, rel_db=10.0)
    allowed = SplashMatcher(pattern, 0.75, -70.0, rel_db=40.0)
    assert blocked.gate_db == pytest.approx(pattern.peak_db - 10)

    def run(m):
        hit = False
        for i in range(len(quiet) // FRAME):
            b = quiet[i * FRAME:(i + 1) * FRAME]
            hit |= bool(m.update(band_level_db(b, SR, *BAND), band_energies_db(b, SR, pattern.edges)))
        return hit, m.last_score

    assert run(blocked)[0] is False
    assert run(allowed)[0] is True


def test_diagnose_reports_ok_low_score_and_gate(tmp_path, pattern):
    bg = music_bg(noise=0.01)
    write_wav(tmp_path / "ok.wav", mixed(splash(seed=11), bg), SR)
    ok = "\n".join(diagnose_wav(tmp_path / "ok.wav", pattern, BAND, 0.75, -70.0, 25.0))
    assert "TREFFER" in ok and "OK: das Muster wird erkannt" in ok

    strict = "\n".join(diagnose_wav(tmp_path / "ok.wav", pattern, BAND, 0.999, -70.0, 25.0))
    assert "Bestes Match nur" in strict and "pattern_threshold" in strict

    write_wav(tmp_path / "quiet.wav", mixed(splash(seed=11), np.zeros(4 * SR, np.float32) + 1e-5, gain=0.03), SR)
    gated = "\n".join(diagnose_wav(tmp_path / "quiet.wav", pattern, BAND, 0.75, -70.0, 10.0))
    assert "pattern_rel_db" in gated and "unter dem Tor" in gated


def test_recommend_threshold_bounds():
    assert recommend_threshold(np.array([0.3, 0.45]), 0.98) == 0.6
    assert recommend_threshold(np.array([0.7]), 0.98) == 0.8     # gedeckelt
    assert recommend_threshold(np.array([]), 0.9) == 0.55 or 0.55 <= recommend_threshold(np.array([]), 0.9) <= 0.8
