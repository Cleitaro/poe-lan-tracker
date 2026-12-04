@echo off
REM Opens the tracker ports in Windows Firewall, for the local network only.
REM   TCP 8765 = dashboard + agents -> hub     UDP 8766 = hub auto-discovery beacon
REM Run it once on every PC (hub and players). It asks for administrator rights.
net session >nul 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
netsh advfirewall firewall delete rule name="PoE LAN Tracker (TCP 8765)" >nul 2>&1
netsh advfirewall firewall delete rule name="PoE LAN Tracker (UDP 8766)" >nul 2>&1
netsh advfirewall firewall add rule name="PoE LAN Tracker (TCP 8765)" dir=in action=allow protocol=TCP localport=8765 remoteip=localsubnet profile=any
netsh advfirewall firewall add rule name="PoE LAN Tracker (UDP 8766)" dir=in action=allow protocol=UDP localport=8766 remoteip=localsubnet profile=any
echo.
echo Firewall rules added. Other PCs on your network can now reach this one.
echo (To remove them later: Windows Defender Firewall ^> Advanced settings ^> Inbound rules.)
pause
