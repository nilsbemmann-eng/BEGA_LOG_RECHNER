# WoW ClickBot (bildbasiert)

Bot für WoW Forever, der **nichts in den Spielprozess injiziert und keinen Speicher liest**.
Er macht nur, was ein Mensch auch tut: Bildschirm ansehen, ein Bild wiedererkennen,
Maus/Tastatur bedienen.

- `screen.py` – Screenshot (mss), optional nur das WoW-Fenster
- `matcher.py` – OpenCV-Template-Matching, mehrskaliert
- `fishing.py` – Angel-Bot (werfen → Bobber finden → Biss erkennen → Rechtsklick)
- `clicker.py` – generischer Klicker: „wenn Bild X sichtbar, klicke darauf“
- `audio.py` – Loopback-Aufnahme + Splash-Erkennung (Pegelanstieg im Frequenzband)
- `sounds/` – aufgenommenes Splash-Muster (`splash.wav`)
- `humanize.py` – Zufallsverzögerungen, geschwungene Mausbahnen, Klick-Jitter

> **Hinweis:** Auch ohne Injection verbieten die meisten Server Botting in den Regeln.
> Nutzung auf eigene Verantwortung – prüfe die Regeln deines Servers.

## Schnellstart (Windows): Doppelklick

Voraussetzung: Python 3.10+ (python.org, Haken bei „Add python.exe to PATH“).

- **`start.bat`** doppelklicken: Menü (Bot starten, Muster aufnehmen/testen, Audio-Pegel). Beim
  ersten Start legt es automatisch `.venv` an, installiert die Pakete und erstellt `config.yaml`
  aus `config.angelhelper.example.yaml`.
- **`bot-starten.bat`**: startet den Bot direkt. Fehlt das Splash-Muster, fragt das Skript, ob es
  gleich aufgenommen werden soll.
- Per PowerShell: `.\start.ps1`, `.\start.ps1 run`, `.\start.ps1 record`
  (Aktionen: `menu`, `run`, `record`, `check`, `test`, `audio`, `install`).
- Läuft WoW **als Administrator**, muss auch `start.bat` als Administrator laufen (sonst
  blockiert Windows die simulierten Eingaben).

## Installation von Hand (Windows, Python 3.10+)

```bash
cd wow-clickbot
pip install -r requirements.txt
copy config.example.yaml config.yaml
```

WoW im **Fenstermodus oder rahmenlosen Fenster** laufen lassen (Vollbild-exklusiv lässt sich
oft nicht per mss abgreifen). UI-Skalierung und Auflösung nach dem Template-Erstellen nicht mehr ändern.

## Mit Angelhelper (Space = Auswerfen und Einholen), ohne Bobber-Suche

Nutzt du ein Addon/Makro, bei dem **die Leertaste auswirft und einholt**, braucht der Bot weder
Bobber-Bild noch Mausklicks. Er hört nur auf den Splash und drückt Space:

```
Space (auswerfen) → warten auf Splash (Ton) → Space (einholen) → kurze Pause → Space ...
```

1. Splash-Muster aufnehmen (Abschnitt „Splash-Muster“ unten): `python -m clickbot record-splash`
2. `copy config.angelhelper.example.yaml config.yaml`
3. `python -m clickbot pattern-test` (Wurf machen, `<<< BISS` muss beim echten Biss erscheinen)
4. `python -m clickbot run` und innerhalb von 5 s ins Spiel wechseln.

Die dafür nötigen Optionen: `track_bobber: false`, `cast_key: space`, `loot_action: key`,
`loot_key: space` und `use_pattern: true` (oder `use_sound: true`). Der Bot prüft das beim Start
und bricht mit einer klaren Meldung ab, wenn z. B. keine Biss-Erkennung aktiv ist.
Wichtig: Der Helfer muss zwischen „Auswerfen“ und „Einholen“ selbst unterscheiden. Der Bot drückt
nur Space. Zu frühes Space (Fehlauslösung) würde die Angel einholen, daher `pattern_threshold`
lieber etwas streng halten. Läuft nach dem Einholen noch eine Looten-Animation, `loot_wait` erhöhen.

## Einrichtung Angeln (klassisch mit Bobber-Bild und Rechtsklick)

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

### Splash-Muster (am robustesten)

Statt nur „irgendwas wird laut“ erkennt der Bot **deinen eigenen aufgenommenen Splash** wieder.
Aus der Aufnahme wird ein Spektrogramm (Pegel je Frequenzband über die Zeit) gebildet. Live wird
das jeweils letzte Fenster per Korrelation damit verglichen. Das ist lautstärkeunabhängig und
berücksichtigt Klangfarbe *und* zeitlichen Verlauf. Die Korrelation ist **gewichtet**: Laute
Zellen des Splashs zählen stark, leise (wo Musik oder Umgebung dominieren) kaum. Dadurch bleibt
der Splash auch vor Musik und Rauschen erkennbar (Test: Score 0,84–0,94 mit Musik/Rauschen,
andere Geräusche bleiben deutlich darunter).

1. Soundeffekte laut, Musik/Ambiente aus, andere Programme stumm.
2. Muster aufnehmen. Der Befehl startet nach 3 s, dann sofort die Angel auswerfen und auf den
   Biss warten, **nicht** looten:
   ```bash
   python -m clickbot record-splash --seconds 30
   ```
   Der Wurf-Platscher in den ersten 6 s (`--skip`) wird ignoriert. Danach schneidet das Tool das
   lauteste Ereignis aus, speichert es als `sounds/splash.wav` (siehe `pattern_file`) und die
   komplette Aufnahme als `sounds/splash.raw.wav`. Kommt die Warnung „hebt sich kaum ab“, noch
   einmal leiser Umgebung aufnehmen.
   Am Ende gibt `record-splash` einen **Selbsttest** mit Empfehlung für `pattern_threshold` aus.
3. Gegen die Rohaufnahme prüfen (kein Spiel nötig). Das ist zugleich die **Diagnose**: Der Bericht
   zeigt die besten Stellen mit Score und Pegel und sagt, ob es am Score (`pattern_threshold`)
   oder am Pegel-Tor (`pattern_rel_db`) scheitert, samt Vorschlag für den Wert:
   ```bash
   python -m clickbot pattern-test --wav sounds/splash.raw.wav
   ```
4. Live einstellen: Wurf machen, der Befehl zeigt Scores, `<<< BISS` = würde auslösen:
   ```bash
   python -m clickbot pattern-test
   ```
5. In der Config `use_pattern: true` setzen. Muster, Sound-Schwelle und Bildänderung wirken per ODER;
   für „nur Muster“ `use_motion`, `use_template_loss` und `use_sound` auf `false`.

Einstellungen: `pattern_threshold` (Standard 0.75; Fehlklicks → höher, verpasste Bisse → niedriger),
`pattern_rel_db` (Pegel-Tor: das Fenster muss mindestens *Muster-Peak minus X dB* laut sein, Standard 25;
leiser Splash wird nicht erkannt → Wert erhöhen; unabhängig von deiner Lautstärkeeinstellung),
`pattern_min_db` (absolute Untergrenze gegen digitale Stille, Standard −70), `pattern_fraction` (0.7 = Bot reagiert schon, wenn die ersten
70 % des Musters gehört wurden; kleiner = schneller, aber weniger sicher). Das Muster ist in WoW
meist immer dasselbe Sample, deshalb funktioniert es ohne Anpassung auch bei wechselnder Lautstärke.

### Nur den Ton von WoW hören (`audio_source: process`)

Standardmäßig hört der Bot den **gesamten Systemton** (`audio_source: system`). Mit
`audio_source: process` greift er nur den Ton des WoW-Prozesses ab (Windows 10 ab Version 2004 oder
Windows 11, Paket `proc-tap`, keine Adminrechte nötig). Discord, Browser und Musik anderer
Programme stören dann nicht mehr, und du musst nichts stummschalten.

- Der Prozess wird über `fishing.audio_process` (Programmname, z. B. `Wow.exe`) gefunden, sonst über
  `general.window_title` (Fenstertitel). `python -m clickbot audio-procs` listet passende Fenster mit PID.
- WoW muss laufen, bevor der Bot startet. Sonst bricht er mit einer klaren Meldung ab (kein stiller
  Rückfall auf den Systemton).
- Wichtig: Nach dem Umstellen das Muster **neu aufnehmen** (`record-splash`), weil die Aufnahme jetzt
  nur den WoW-Ton enthält. `audio-test` und `pattern-test` nutzen dieselbe Quelle.
- Schweigt WoW (kein Ton), liefert die Quelle Stille im Takt weiter, die Zeitachse bleibt korrekt.

### Splash wird nicht erkannt – Checkliste

1. `python -m clickbot pattern-test --wav sounds/splash.raw.wav` (im Menü Punkt 3) ausführen und den
   Bericht lesen: „Score zu niedrig“ → `pattern_threshold` senken (Wert aus dem Bericht);
   „unter dem Tor“ → `pattern_rel_db` erhöhen.
2. Findet schon die eigene Rohaufnahme das Muster nicht: Wurde das richtige Ereignis ausgeschnitten?
   (`record-splash` zeigt den Zeitpunkt.) Falls nicht, neu aufnehmen, nicht looten, und im Spiel
   Musik leiser stellen.
3. `python -m clickbot pattern-test` (live) zeigen, ob beim echten Biss überhaupt Scores über 0.4
   erscheinen. Bleibt es dort immer niedrig, aber die Aufnahme ist ok, stimmt das Audiogerät nicht:
   `audio-devices` / `audio_device` und `audio-test` prüfen.
4. Stören andere Programme: `audio_source: process` einstellen (siehe oben) und Muster neu aufnehmen.
5. Splash kommt mit anderem Sample/Wetter (z. B. Regen): Muster bei normalen Bedingungen neu aufnehmen.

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
