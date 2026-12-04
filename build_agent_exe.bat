@echo off
REM Builds dist\poe-agent.exe so friends do not need Python installed.
cd /d "%~dp0"
REM Use the "py" launcher (Python install manager) if present, else "python".
set PY=python
where py >nul 2>nul && set PY=py
%PY% -m pip install -q -r requirements.txt pyinstaller
%PY% -m PyInstaller --onefile --name poe-agent --add-data "zones.json;." --add-data "endgame.json;." --add-data "mechanics.json;." --add-data "zones_poe2.json;." --add-data "endgame_poe2.json;." --add-data "mechanics_poe2.json;." agent.py
pause
