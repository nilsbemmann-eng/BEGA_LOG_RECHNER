@echo off
rem WoW ClickBot - Doppelklick-Starter (ruft start.ps1 auf)
rem   start.bat           -> Menue
rem   start.bat run       -> Bot direkt starten
rem   start.bat record    -> Splash-Muster aufnehmen
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
set RC=%ERRORLEVEL%
if not "%RC%"=="0" (
  echo.
  echo Fehler ^(Code %RC%^).
)
pause
exit /b %RC%
