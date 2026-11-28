import cv2
import numpy as np
import pytest

from clickbot.clicker import run_clicker
from clickbot.config import Clicker, Fishing, General, Target, load_config
from clickbot.fishing import BiteDetector, FishingBot
from clickbot.hotkeys import Control
from clickbot.matcher import find_template

W, H = 800, 600
rng = np.random.default_rng(1)
BG = rng.integers(40, 90, (H, W, 3), dtype=np.uint8)
BOBBER = rng.integers(0, 255, (32, 24, 3), dtype=np.uint8)


def scene(bobber_at=None, splash=False, noise_seed=0):
    img = BG.copy()
    if bobber_at:
        x, y = bobber_at
        img[y - 16:y + 16, x - 12:x + 12] = BOBBER
        if splash:
            r = np.random.default_rng(noise_seed)
            img[y - 30:y + 30, x - 30:x + 30] = r.integers(0, 255, (60, 60, 3), dtype=np.uint8)
    # leichtes Sensorrauschen
    n = np.random.default_rng(noise_seed + 99).integers(-2, 3, img.shape)
    return np.clip(img.astype(int) + n, 0, 255).astype(np.uint8)


class FakeMouse:
    def __init__(self):
        self.events = []
        self.pos = (0, 0)

    def position(self):
        return self.pos

    def move_to(self, x, y, humanlike=True):
        self.pos = (x, y)
        self.events.append(("move", x, y))

    def click(self, button="left", shift=False):
        self.events.append(("click", button, shift, self.pos))

    def press(self, key):
        self.events.append(("press", key))


class FakeScreen:
    origin = (0, 0)

    def __init__(self, frames_fn):
        self.fn = frames_fn
        self.n = 0

    def grab(self, region=None):
        self.n += 1
        full = self.fn(self.n, region is not None)
        if region is None:
            return full
        l, t, w, h = region
        return full[t:t + h, l:l + w]


def nosleep(s, stop=None):
    pass


def test_find_template_exact_and_scaled():
    s = scene((400, 300))
    m = find_template(s, BOBBER, 0.8)
    assert m and abs(m.x - 400) <= 1 and abs(m.y - 300) <= 1 and m.score > 0.9
    small = cv2.resize(s, None, fx=0.9, fy=0.9)
    m2 = find_template(small, BOBBER, 0.5, scales=[0.8, 0.9, 1.0])
    assert m2 and m2.scale == 0.9 and m2.score > 0.7
    assert find_template(BG, BOBBER, 0.8) is None


def test_bite_detector_quiet_then_spike():
    det = BiteDetector(factor=4, min_delta=6, frames=2, calib_frames=10)
    for i in range(40):
        assert not det.update(scene((400, 300), noise_seed=i)[270:330, 370:430]), i
    hits = [det.update(scene((400, 300), splash=True, noise_seed=100 + i)[270:330, 370:430])
            for i in range(3)]
    assert any(hits)


def make_bot(tmp_path, frames_fn, **fcfg):
    tp = tmp_path / "bobber.png"
    cv2.imwrite(str(tp), BOBBER)
    cfg = Fishing(bobber_template=str(tp), cast_wait=[0, 0], loot_react=[0, 0], loot_wait=[0, 0],
                  settle_time=0, rest_every=[1000, 1000], max_casts=1, **fcfg)
    mouse, ctrl = FakeMouse(), Control()
    bot = FishingBot(cfg, General(), FakeScreen(frames_fn), mouse, ctrl,
                     log=lambda *_: None, sleep=nosleep)
    return bot, mouse


def test_fishing_cycle_clicks_bobber_on_bite(tmp_path):
    state = {"watch": 0}

    def frames(n, is_box):
        if is_box:
            state["watch"] += 1
        return scene((400, 300), splash=state["watch"] > 20, noise_seed=n)

    bot, mouse = make_bot(tmp_path, frames)
    stats = bot.run()
    assert stats["bites"] == 1 and stats["casts"] == 1
    assert ("press", "1") in mouse.events
    clicks = [e for e in mouse.events if e[0] == "click"]
    assert len(clicks) == 1
    _, button, shift, (x, y) = clicks[0]
    assert button == "right" and abs(x - 400) <= 3 and abs(y - 300) <= 3


def test_fishing_no_bobber_recasts(tmp_path):
    bot, mouse = make_bot(tmp_path, lambda n, b: scene(None, noise_seed=n), find_timeout=0.05)
    stats = bot.run()
    assert stats["no_bobber"] == 1 and stats["bites"] == 0
    assert not [e for e in mouse.events if e[0] == "click"]


def test_clicker_clicks_target_with_cooldown(tmp_path):
    tp = tmp_path / "btn.png"
    cv2.imwrite(str(tp), BOBBER)
    cfg = Clicker(targets=[Target(name="btn", template=str(tp), threshold=0.8, jitter=0,
                                  cooldown=[0, 0])], poll_interval=[0, 0], max_clicks=2)
    mouse = FakeMouse()
    n = run_clicker(cfg, General(), FakeScreen(lambda n, b: scene((200, 150), noise_seed=n)),
                    mouse, Control(), log=lambda *_: None, sleep=nosleep)
    assert n == 2
    assert [e for e in mouse.events if e[0] == "click"][0][3] == pytest.approx((200, 150), abs=1)


def test_config_loads_and_resolves_paths(tmp_path):
    (tmp_path / "c.yaml").write_text(
        "mode: fishing\nfishing:\n  cast_key: '2'\n  bobber_template: t/b.png\n"
        "clicker:\n  targets:\n    - {name: a, template: t/a.png}\n")
    cfg = load_config(tmp_path / "c.yaml")
    assert cfg.fishing.cast_key == "2"
    assert cfg.fishing.bobber_template == str((tmp_path / "t/b.png").resolve())
    assert cfg.clicker.targets[0].threshold == 0.85
    (tmp_path / "bad.yaml").write_text("fishing:\n  nope: 1\n")
    with pytest.raises(ValueError):
        load_config(tmp_path / "bad.yaml")
