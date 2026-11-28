from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .config import load_config


def _factory(cfg):
    from .audio import make_source_factory
    f = cfg.fishing
    return make_source_factory(f.audio_source, f.audio_device, f.audio_samplerate, f.audio_process,
                               cfg.general.window_title)


def main(argv=None) -> int:
    try:
        return _main(argv)
    except RuntimeError as e:  # z.B. WoW-Prozess nicht gefunden, proc-tap fehlt
        print(f"Fehler: {e}", file=sys.stderr)
        return 2


def _main(argv=None) -> int:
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

    ap = sub.add_parser("audio-procs", help="Fenster/Prozesse auflisten (fuer audio_source: process)")
    ap.add_argument("--all", action="store_true", help="alle sichtbaren Fenster, nicht nur WoW-aehnliche")

    m = sub.add_parser("audio-test", help="Live-Pegelanzeige zum Einstellen der Sound-Erkennung")
    m.add_argument("--seconds", type=float, default=60)

    rs = sub.add_parser("record-splash", help="Splash-Muster aufnehmen (Loopback) und ausschneiden")
    rs.add_argument("-o", "--out", default=None, help="Ziel-WAV (Standard: pattern_file der Config)")
    rs.add_argument("--seconds", type=float, default=30)
    rs.add_argument("--skip", type=float, default=6, help="erste Sekunden ignorieren (Wurf-Platscher)")
    rs.add_argument("--pre", type=float, default=0.05, help="Vorlauf vor dem Onset (s)")
    rs.add_argument("--length", type=float, default=0.5, help="Laenge nach dem Onset (s)")

    pt = sub.add_parser("pattern-test", help="Muster live (oder gegen eine WAV) testen")
    pt.add_argument("--wav", help="statt Live-Loopback eine Aufnahme (z.B. *.raw.wav) pruefen")
    pt.add_argument("--seconds", type=float, default=60)

    a = p.parse_args(argv)
    cfg = load_config(a.config)

    if a.cmd == "snap":
        from .tools import snap
        snap(cfg, a.out, a.delay)
    elif a.cmd == "audio-devices":
        from .audio import list_output_devices
        for n in list_output_devices():
            print(n)
    elif a.cmd == "audio-procs":
        from .audio import find_pids_by_name
        from .screen import list_windows
        wins = list_windows()
        if not wins:
            print("Keine Fensterliste verfuegbar (nur unter Windows).")
        for pid, title in wins:
            if a.all or any(k in title.lower() for k in ("wow", "warcraft", "forever")):
                print(f"PID {pid:>6}  {title}")
        if cfg.fishing.audio_process:
            print(f"audio_process '{cfg.fishing.audio_process}': PIDs {find_pids_by_name(cfg.fishing.audio_process)}")
        print(f"audio_source = {cfg.fishing.audio_source}")
    elif a.cmd == "audio-test":
        from .audio import live_meter
        f = cfg.fishing
        live_meter(f.audio_device, tuple(f.sound_band), f.sound_rise_db, f.sound_min_db,
                   a.seconds, f.sound_frames, factory=_factory(cfg))
    elif a.cmd == "record-splash":
        from .audio import record_splash
        f = cfg.fishing
        record_splash(f.audio_device, tuple(f.sound_band), a.out or f.pattern_file, a.seconds, a.skip,
                      a.pre, a.length, f.audio_samplerate, pattern_band=tuple(f.pattern_band),
                      n_bands=f.pattern_bands, fraction=f.pattern_fraction, factory=_factory(cfg))
    elif a.cmd == "pattern-test":
        from .audio import SplashPattern, diagnose_wav, pattern_meter
        f = cfg.fishing
        pat = SplashPattern.from_wav(f.pattern_file, f.audio_samplerate, band=tuple(f.pattern_band),
                                     n_bands=f.pattern_bands, fraction=f.pattern_fraction,
                                     level_band=tuple(f.sound_band))
        if a.wav:
            print(*diagnose_wav(a.wav, pat, tuple(f.sound_band), f.pattern_threshold, f.pattern_min_db,
                                f.pattern_rel_db), sep="\n")
        else:
            pattern_meter(f.audio_device, tuple(f.sound_band), pat, f.pattern_threshold,
                          f.pattern_min_db, a.seconds, f.audio_samplerate, f.pattern_rel_db,
                          factory=_factory(cfg))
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
        audio = pattern = None
        f = cfg.fishing
        if cfg.mode == "fishing" and (f.use_sound or f.use_pattern):
            from .audio import SplashPattern, make_loopback_monitor
            if f.use_pattern:
                if not Path(f.pattern_file).exists():
                    print(f"Muster fehlt: {f.pattern_file}\nErst aufnehmen: python -m clickbot record-splash",
                          file=sys.stderr)
                    return 2
                pattern = SplashPattern.from_wav(f.pattern_file, f.audio_samplerate,
                                                 band=tuple(f.pattern_band), n_bands=f.pattern_bands,
                                                 fraction=f.pattern_fraction,
                                                 level_band=tuple(f.sound_band))
                print(f"[bot] Splash-Muster geladen ({pattern.frames} Bloecke)")
            audio = make_loopback_monitor(f.audio_device, tuple(f.sound_band),
                                          pattern.edges if pattern else None, f.audio_samplerate,
                                          factory=_factory(cfg))
            audio.start()
            print("[bot] Sound-Erkennung aktiv")
        print(f"Start in {a.delay:.0f}s (Modus: {cfg.mode}) - wechsle ins Spiel!")
        time.sleep(a.delay)
        try:
            if cfg.mode == "fishing":
                print(FishingBot(cfg.fishing, cfg.general, screen, mouse, ctrl, audio=audio,
                                 pattern=pattern).run())
            elif cfg.mode == "clicker":
                print("Klicks:", run_clicker(cfg.clicker, cfg.general, screen, mouse, ctrl))
            else:
                print(f"Unbekannter mode: {cfg.mode}", file=sys.stderr)
                return 2
        except ValueError as e:      # unzulaessige Config-Kombination
            print(f"Konfiguration: {e}", file=sys.stderr)
            return 2
        except KeyboardInterrupt:
            pass
        finally:
            if audio is not None:
                audio.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
