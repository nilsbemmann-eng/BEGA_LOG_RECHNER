"""Angelhelper-Betrieb: Space wirft aus und holt ein, kein Bobber-Bild noetig."""
import cv2
import pytest

from clickbot.config import Fishing, General, load_config
from clickbot.fishing import FishingBot
from clickbot.hotkeys import Control
from tests.test_core import BOBBER, FakeMouse, FakeScreen, nosleep, scene
from tests.test_audio import FakeAudio
from tests.test_pattern import (SR, SplashPattern, StreamAudio, np, splash, stream)


class ForbiddenScreen:
    origin = (0, 0)

    def grab(self, region=None):
        raise AssertionError("Bildschirm darf im Nur-Ton-Modus nicht gelesen werden")


def cfg_for(tmp_path, **kw):
    cv2.imwrite(str(tmp_path / "b.png"), BOBBER)
    base = dict(bobber_template=str(tmp_path / "b.png"), cast_key="space", loot_action="key",
                loot_key="space", cast_wait=[0, 0], loot_react=[0, 0], loot_wait=[0, 0],
                settle_time=0, rest_every=[1000, 1000], max_casts=1)
    base.update(kw)
    return Fishing(**base)


def only_keys(mouse):
    return [e for e in mouse.events]


def test_no_bobber_sound_only_presses_space_twice(tmp_path):
    cfg = cfg_for(tmp_path, track_bobber=False, use_sound=True, sound_frames=2)
    mouse, logs = FakeMouse(), []
    bot = FishingBot(cfg, General(), ForbiddenScreen(), mouse, Control(), log=logs.append,
                     sleep=nosleep, audio=FakeAudio())
    stats = bot.run()
    assert stats["bites"] == 1 and stats["casts"] == 1 and stats["no_bobber"] == 0
    assert only_keys(mouse) == [("press", "space"), ("press", "space")]   # werfen, einholen
    assert any("Sound" in l for l in logs)


def test_no_bobber_pattern_only(tmp_path):
    ref = np.concatenate([np.zeros(2400, np.float32), splash(seed=1)])
    pattern = SplashPattern.from_samples(ref, SR, fraction=0.7)
    cfg = cfg_for(tmp_path, track_bobber=False, use_pattern=True)
    mouse, logs = FakeMouse(), []
    audio = StreamAudio(stream(splash(seed=11), lead=1.0, tail=2.0), pattern)
    bot = FishingBot(cfg, General(), ForbiddenScreen(), mouse, Control(), log=logs.append,
                     sleep=nosleep, audio=audio, pattern=pattern)
    assert bot.run()["bites"] == 1
    assert only_keys(mouse) == [("press", "space"), ("press", "space")]
    assert any("Splash-Muster" in l for l in logs)


def test_no_bobber_timeout_recasts_with_space(tmp_path):
    class Silent:
        def clear(self): pass
        def drain(self): return [-80.0] * 4

    cfg = cfg_for(tmp_path, track_bobber=False, use_sound=True, bite_timeout=0.05, max_casts=2)
    mouse = FakeMouse()
    bot = FishingBot(cfg, General(), ForbiddenScreen(), mouse, Control(), log=lambda *_: None,
                     sleep=nosleep, audio=Silent())
    stats = bot.run()
    assert stats["timeouts"] == 2 and stats["bites"] == 0
    assert only_keys(mouse) == [("press", "space")] * 2        # nur Auswuerfe, kein Einholen


def test_key_loot_with_bobber_image_has_no_mouse_actions(tmp_path):
    state = {"w": 0}

    def frames(n, is_box):
        state["w"] += is_box
        return scene((400, 300), splash=state["w"] > 20, noise_seed=n)

    cfg = cfg_for(tmp_path)
    mouse = FakeMouse()
    stats = FishingBot(cfg, General(), FakeScreen(frames), mouse, Control(), log=lambda *_: None,
                       sleep=nosleep).run()
    assert stats["bites"] == 1
    assert only_keys(mouse) == [("press", "space"), ("press", "space")]


@pytest.mark.parametrize("kw,msg", [
    (dict(track_bobber=False, loot_action="click", use_sound=True), "loot_action"),
    (dict(track_bobber=False), "use_sound oder use_pattern"),
    (dict(track_bobber=False, use_pattern=True), "use_sound oder use_pattern"),   # Muster fehlt
    (dict(loot_action="drag"), "click' oder 'key"),
])
def test_invalid_combinations_rejected(tmp_path, kw, msg):
    with pytest.raises(ValueError, match=msg):
        FishingBot(cfg_for(tmp_path, **kw), General(), ForbiddenScreen(), FakeMouse(), Control(),
                   log=lambda *_: None, sleep=nosleep, audio=FakeAudio())


def test_no_bobber_without_audio_source_rejected(tmp_path):
    with pytest.raises(ValueError, match="Audioquelle"):
        FishingBot(cfg_for(tmp_path, track_bobber=False, use_sound=True), General(),
                   ForbiddenScreen(), FakeMouse(), Control(), log=lambda *_: None, sleep=nosleep)


def test_bobber_template_not_required_without_tracking(tmp_path):
    cfg = Fishing(bobber_template=str(tmp_path / "gibt_es_nicht.png"), track_bobber=False,
                  loot_action="key", use_sound=True)
    FishingBot(cfg, General(), ForbiddenScreen(), FakeMouse(), Control(), log=lambda *_: None,
               sleep=nosleep, audio=FakeAudio())   # darf nicht an fehlender Datei scheitern


def test_example_angelhelper_config_loads_and_is_consistent():
    cfg = load_config("config.angelhelper.example.yaml")
    f = cfg.fishing
    assert (f.cast_key, f.loot_key, f.loot_action, f.track_bobber) == ("space", "space", "key", False)
    assert f.use_pattern or f.use_sound
