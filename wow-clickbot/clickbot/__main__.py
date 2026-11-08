from __future__ import annotations

import argparse
import sys
import time

from .config import load_config


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="clickbot", description="Bildbasierter ClickBot (kein Injecten)")
    p.add_argument("-c", "--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Bot starten (mode aus Config)")
    r.add_argument("--delay", type=float, default=5, help="Sekunden bis Start (zum Wechseln ins Spiel)")

    s = sub.add_parser("snap", help="Screenshot aufnehmen")
    s.add_argument("-o", "--out", default="templates/screenshot.png")
    s.add_argument("--delay", type=float, default=5)

    c = sub.add_parser("crop", help="Template aus Screenshot ausschneiden")
    c.add_argument("src")
    c.add_argument("-o", "--out", required=True)

    t = sub.add_parser("test", help="Template-Match testen / Threshold finden")
    t.add_argument("template")
    t.add_argument("--threshold", type=float, default=0.8)
    t.add_argument("--delay", type=float, default=5)
    t.add_argument("--image", help="statt Live-Screenshot ein Bild verwenden")
    t.add_argument("--out", default="debug_match.png")

    sub.add_parser("audio-devices", help="Ausgabegeraete auflisten (fuer audio_device)")

    m = sub.add_parser("audio-test", help="Live-Pegelanzeige zum Einstellen der Sound-Erkennung")
    m.add_argument("--seconds", type=float, default=60)

    a = p.parse_args(argv)
    cfg = load_config(a.config)

    if a.cmd == "snap":
        from .tools import snap
        snap(cfg, a.out, a.delay)
    elif a.cmd == "audio-devices":
        from .audio import list_output_devices
        for n in list_output_devices():
            print(n)
    elif a.cmd == "audio-test":
        from .audio import live_meter
        f = cfg.fishing
        live_meter(f.audio_device, tuple(f.sound_band), f.sound_rise_db, f.sound_min_db,
                   a.seconds, f.sound_frames)
    elif a.cmd == "crop":
        from .tools import crop
        crop(a.src, a.out)
    elif a.cmd == "test":
        from .tools import test_match
        test_match(cfg, a.template, a.threshold, a.delay, a.image, a.out)
    elif a.cmd == "run":
        from .clicker import run_clicker
        from .fishing import FishingBot
        from .hotkeys import Control, install_hotkeys
        from .inputs import PyAutoGuiInput
        from .tools import make_screen

        ctrl = Control()
        install_hotkeys(ctrl, cfg.general.pause_key, cfg.general.stop_key)
        screen = make_screen(cfg)
        mouse = PyAutoGuiInput(cfg.general.backend, cfg.general.humanlike_moves)
        audio = None
        if cfg.mode == "fishing" and cfg.fishing.use_sound:
            from .audio import make_loopback_monitor
            audio = make_loopback_monitor(cfg.fishing.audio_device, tuple(cfg.fishing.sound_band))
            audio.start()
            print("[bot] Sound-Erkennung aktiv")
        print(f"Start in {a.delay:.0f}s (Modus: {cfg.mode}) - wechsle ins Spiel!")
        time.sleep(a.delay)
        try:
            if cfg.mode == "fishing":
                print(FishingBot(cfg.fishing, cfg.general, screen, mouse, ctrl, audio=audio).run())
            elif cfg.mode == "clicker":
                print("Klicks:", run_clicker(cfg.clicker, cfg.general, screen, mouse, ctrl))
            else:
                print(f"Unbekannter mode: {cfg.mode}", file=sys.stderr)
                return 2
        except KeyboardInterrupt:
            pass
        finally:
            if audio is not None:
                audio.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
