# WoW ClickBot (bildbasiert)

Bot für WoW Forever, der **nichts in den Spielprozess injiziert und keinen Speicher liest**.
Er macht nur, was ein Mensch auch tut: Bildschirm ansehen, ein Bild wiedererkennen,
Maus/Tastatur bedienen.

- `screen.py` – Screenshot (mss), optional nur das WoW-Fenster
- `matcher.py` – OpenCV-Template-Matching, mehrskaliert
- `fishing.py` – Angel-Bot (werfen → Bobber finden → Biss erkennen → Rechtsklick)
- `clicker.py` – generischer Klicker: „wenn Bild X sichtbar, klicke darauf“
- `audio.py` – Loopback-Aufnahme + Splash-Erkennung (Pegelanstieg im Frequenzband)
- `humanize.py` – Zufallsverzögerungen, geschwungene Mausbahnen, Klick-Jitter

> **Hinweis:** Auch ohne Injection verbieten die meisten Server Botting in den Regeln.
> Nutzung auf eigene Verantwortung – prüfe die Regeln deines Servers.

## Installation (Windows, Python 3.10+)

```bash
cd wow-clickbot
pip install -r requirements.txt
copy config.example.yaml config.yaml
```

WoW im **Fenstermodus oder rahmenlosen Fenster** laufen lassen (Vollbild-exklusiv lässt sich
oft nicht per mss abgreifen). UI-Skalierung und Auflösung nach dem Template-Erstellen nicht mehr ändern.

## Einrichtung Angeln

1. Im Spiel Angel auf Aktionsleiste Slot 1 legen (oder `cast_key` anpassen), Auto-Loot an.
2. Wurf machen und Screenshot ziehen, solange der Bobber schwimmt:
   ```bash
   python -m clickbot snap -o templates/shot.png --delay 8
   ```
   (Delay nutzen: Angel werfen und warten, bis der Screenshot kommt.)
3. Bobber ausschneiden (Rechteck ziehen, Enter):
   ```bash
   python -m clickbot crop templates/shot.png -o templates/bobber.png
   ```
   Nur den Bobber nehmen, möglichst wenig Wasser drumherum.
4. Threshold testen – Wurf machen und:
   ```bash
   python -m clickbot test templates/bobber.png --threshold 0.65 --delay 8
   ```
   Schreibt `debug_match.png` mit grünem Rahmen. Bei Treffern ca. 0.8+ und Fehlalarmen
   deutlich darunter den `threshold` in der Config dazwischen setzen.
5. Starten, dann innerhalb von 5 s ins Spiel wechseln:
   ```bash
   python -m clickbot run
   ```

**Hotkeys:** `F9` Pause/Weiter, `F10` Stop. Zusätzlich Notaus: Maus in die obere linke Bildschirmecke.

### Wie die Biss-Erkennung funktioniert

Rund um den Bobber wird ein kleiner Bildausschnitt ca. 30×/s verglichen. Die ersten Frames
messen das Grundrauschen (Wellen, Wippen). Ein Biss (Eintauchen + Spritzer) erzeugt einen
plötzlichen Sprung der Pixeländerung → Klick. Zusätzlich gilt „Bobber verschwindet“ als Biss.
Zu viele Fehlklicks → `motion_factor` erhöhen; Bisse werden verpasst → senken.

### Sound-Erkennung (optional, robuster bei Wetter/Partikeln)

Mit `use_sound: true` hört der Bot per WASAPI-Loopback den Systemton mit (Windows,
`pip install soundcard`). Pro ~21-ms-Block wird der Pegel im Band `sound_band`
(Standard 800–6000 Hz) berechnet. Der Splash beim Biss ist ein plötzlicher Anstieg um
`sound_rise_db` über dem Grundpegel, den der Bot nach dem Wurf selbst misst
(der Wurf-Platscher wird bewusst verworfen). Sound und Bildänderung wirken per ODER:
Wer nur Sound will, setzt `use_motion: false` und `use_template_loss: false`.

Einrichten:

1. In WoW Soundeffekte laut, Musik und Ambiente aus oder leise. Andere Programme
   (Discord, Browser) stumm, denn es wird *alles* mitgehört, was auf dem Gerät ausgegeben wird.
2. `python -m clickbot audio-devices` – zeigt die Ausgabegeräte; bei Bedarf Namensteil in `audio_device`.
3. `python -m clickbot audio-test` – Wurf machen und zuschauen: Das Tool zeigt Live-Pegel,
   Schwelle und markiert `<<< BISS`. Kommt beim echten Biss keine Markierung, `sound_rise_db`
   senken (z. B. 6) oder `sound_band` anpassen. Löst es ohne Biss aus, `sound_rise_db` oder
   `sound_min_db` erhöhen.

## Generischer Klicker

`mode: clicker` in der Config, Ziele unter `clicker.targets` (Template, Threshold, Maustaste,
Cooldown, optionale `search_region`). Der Bot klickt jedes sichtbare Ziel mit Zufallsversatz.

## Tests

```bash
pip install pytest
python -m pytest tests
```

Die Tests laufen ohne Spiel und Display mit synthetischen Bildern (Matching, Biss-Erkennung,
kompletter Angelzyklus mit Fake-Maus).

## Grenzen / Hinweise

- Nur auf Windows gegen echtes WoW erprobbar; hier getestet ist die Logik mit synthetischen Bildern.
- Funktioniert eine Taste/ein Klick im Spiel nicht: `backend: pydirectinput` (und `pip install pydirectinput`).
- Windows-Skalierung wird per DPI-Awareness berücksichtigt; bei Mehrmonitor-Setups `monitor` bzw. `window_title` setzen.
- Spiel muss im Vordergrund sein; während der Bot läuft Maus nicht benutzen.
