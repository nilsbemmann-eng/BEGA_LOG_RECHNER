<#
  WoW ClickBot - Starter
  Aufruf:  .\start.ps1            (Menue)
           .\start.ps1 run        (Bot direkt starten)
           .\start.ps1 record     (Splash-Muster aufnehmen)
  Aktionen: menu | run | record | check | test | audio | procs | install
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("menu", "run", "record", "check", "test", "audio", "procs", "install")]
    [string]$Action = "menu",
    [string]$Config = "config.yaml"
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$VenvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Invoke-SystemPython {
    param([string[]]$PyArgs)
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 @PyArgs }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { & python @PyArgs }
    else { throw "Python nicht gefunden. Bitte Python 3.10+ von python.org installieren (Haken bei 'Add python.exe to PATH')." }
}

function Ensure-Env {
    param([switch]$Force)
    if (-not (Test-Path $VenvPy)) {
        Write-Host "Erstelle virtuelle Umgebung (.venv) ..." -ForegroundColor Cyan
        Invoke-SystemPython @("-m", "venv", ".venv")
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPy)) { throw "venv konnte nicht erstellt werden." }
    }
    $hash = (Get-FileHash "requirements.txt" -Algorithm SHA256).Hash
    $stamp = Join-Path $PSScriptRoot ".venv\.requirements.sha256"
    $current = if (Test-Path $stamp) { (Get-Content $stamp -Raw).Trim() } else { "" }
    if ($Force -or $current -ne $hash) {
        Write-Host "Installiere Pakete (einmalig, kann etwas dauern) ..." -ForegroundColor Cyan
        & $VenvPy -m pip install --upgrade pip -q
        & $VenvPy -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw "Paketinstallation fehlgeschlagen." }
        Set-Content -Path $stamp -Value $hash
    }
}

function Ensure-Config {
    if (-not (Test-Path $Config)) {
        Copy-Item "config.angelhelper.example.yaml" $Config
        Write-Host "config.yaml wurde aus config.angelhelper.example.yaml erstellt (Angelhelper, Space, nur Ton)." -ForegroundColor Yellow
        Write-Host "Anpassen mit einem Editor, z.B.: notepad $Config" -ForegroundColor Yellow
    }
}

function Get-PatternFile {
    $txt = Get-Content $Config -Raw
    $m = [regex]::Match($txt, '(?m)^\s*pattern_file:\s*(\S+)')
    if ($m.Success) { return $m.Groups[1].Value }
    return "sounds/splash.wav"
}

function Test-PatternRequiredButMissing {
    $txt = Get-Content $Config -Raw
    if ($txt -match '(?m)^\s*use_pattern:\s*true') {
        return -not (Test-Path (Get-PatternFile))
    }
    return $false
}

function Invoke-Bot {
    param([string[]]$BotArgs)
    & $VenvPy -m clickbot -c $Config @BotArgs
    if ($LASTEXITCODE -ne 0) { Write-Host "Beendet mit Code $LASTEXITCODE" -ForegroundColor Red }
}

function Start-Recording {
    Write-Host ""
    Write-Host "Splash-Muster aufnehmen:" -ForegroundColor Cyan
    Write-Host " - WoW: Soundeffekte laut, Musik/Ambiente aus, andere Programme (Discord, Browser) stumm."
    Write-Host " - Die Aufnahme startet in 3 s. Dann SOFORT die Angel auswerfen und auf den Biss warten."
    Write-Host " - NICHT looten/einholen, bis 'fertig' erscheint (30 s)."
    Read-Host "ENTER zum Starten"
    Invoke-Bot @("record-splash", "--seconds", "30")
}

function Start-Bot {
    Ensure-Config
    if (Test-PatternRequiredButMissing) {
        Write-Host "Das Splash-Muster fehlt: $(Get-PatternFile)" -ForegroundColor Yellow
        $a = Read-Host "Jetzt aufnehmen? (j/n)"
        if ($a -match '^[jJyY]') { Start-Recording } else { return }
        if (Test-PatternRequiredButMissing) { Write-Host "Kein Muster vorhanden - abgebrochen." -ForegroundColor Red; return }
    }
    Write-Host ""
    Write-Host "Start in 5 s - jetzt ins WoW-Fenster wechseln!" -ForegroundColor Green
    Write-Host "F9 = Pause/Weiter, F10 = Stop, Maus in die linke obere Ecke = Notaus" -ForegroundColor Green
    Write-Host "Hinweis: Laeuft WoW als Administrator, dieses Fenster auch als Administrator starten." -ForegroundColor DarkYellow
    Invoke-Bot @("run")
}

function Show-Menu {
    while ($true) {
        Write-Host ""
        Write-Host "=== WoW ClickBot ===" -ForegroundColor Cyan
        Write-Host " 1  Bot starten"
        Write-Host " 2  Splash-Muster aufnehmen"
        Write-Host " 3  Muster gegen Aufnahme pruefen (sounds/splash.raw.wav)"
        Write-Host " 4  Muster live testen (Scores)"
        Write-Host " 5  Audio-Pegel live anzeigen"
        Write-Host " 6  Pakete neu installieren / aktualisieren"
        Write-Host " 7  WoW-Fenster/Prozess anzeigen (fuer audio_source: process)"
        Write-Host " 0  Beenden"
        $c = Read-Host "Auswahl"
        switch ($c) {
            "1" { Start-Bot }
            "2" { Ensure-Config; Start-Recording }
            "3" { Ensure-Config; Invoke-Bot @("pattern-test", "--wav", "sounds/splash.raw.wav") }
            "4" { Ensure-Config; Invoke-Bot @("pattern-test") }
            "5" { Ensure-Config; Invoke-Bot @("audio-test") }
            "6" { Ensure-Env -Force }
            "7" { Ensure-Config; Invoke-Bot @("audio-procs") }
            "0" { return }
            default { Write-Host "Ungueltige Auswahl." -ForegroundColor Red }
        }
    }
}

try {
    Ensure-Env -Force:($Action -eq "install")
    switch ($Action) {
        "menu"    { Show-Menu }
        "run"     { Start-Bot }
        "record"  { Ensure-Config; Start-Recording }
        "check"   { Ensure-Config; Invoke-Bot @("pattern-test", "--wav", "sounds/splash.raw.wav") }
        "test"    { Ensure-Config; Invoke-Bot @("pattern-test") }
        "audio"   { Ensure-Config; Invoke-Bot @("audio-test") }
        "procs"   { Ensure-Config; Invoke-Bot @("audio-procs") }
        "install" { Write-Host "Installation fertig." -ForegroundColor Green }
    }
}
catch {
    Write-Host ""
    Write-Host "FEHLER: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
