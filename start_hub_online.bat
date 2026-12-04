@echo off
cd /d "%~dp0"
REM Online mode: players on other networks join with the link this window prints.
REM For that link, this PC needs cloudflared (free, from Cloudflare), installed once with:
REM     winget install Cloudflare.cloudflared
REM Without it, only this network can join (or give an address: --public-url URL).
REM Use the "py" launcher (Python install manager) if present, else "python".
set PY=python
where py >nul 2>nul && set PY=py
%PY% -m pip install -q -r requirements.txt
%PY% hub.py --online %*
pause
