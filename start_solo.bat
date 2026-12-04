@echo off
cd /d "%~dp0"
REM Solo mode (playing at home, no LAN hub): runs a hub and the agent on this PC and opens
REM the leveling guide. The race data goes to solo_state.json, so it never mixes with the
REM LAN race. The guides come from the guides folder: copy it from the LAN hub to take them along.
REM Use the "py" launcher (Python install manager) if present, else "python".
set PY=python
where py >nul 2>nul && set PY=py
%PY% -m pip install -q -r requirements.txt
start "PoE tracker hub (solo)" %PY% hub.py --state solo_state.json
timeout /t 3 /nobreak >nul
start "" http://localhost:8765/guide
%PY% agent.py --solo %*
pause
