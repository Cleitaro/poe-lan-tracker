@echo off
cd /d "%~dp0"
REM Use the "py" launcher (Python install manager) if present, else "python".
set PY=python
where py >nul 2>nul && set PY=py
%PY% -m pip install -q -r requirements.txt
%PY% agent.py %*
pause
