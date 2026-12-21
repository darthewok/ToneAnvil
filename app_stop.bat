@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo [ToneAnvil] Requesting clean ACE Music V1 Flash shutdown...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Method Post -TimeoutSec 3 http://127.0.0.1:23765/api/shutdown | Out-Null; Write-Host 'ACE Flash shutdown requested.' } catch { Write-Host 'ACE Flash was not running.' }"

if not exist "tmp\toneanvil.pid" goto stop_by_port
set /p SM_PID=<tmp\toneanvil.pid
if "!SM_PID!"=="" goto cleanup_pid
taskkill /PID !SM_PID! /T /F >nul 2>&1
if not errorlevel 1 echo [ToneAnvil] Stopped ToneAnvil server PID !SM_PID!.

:cleanup_pid
del /f /q "tmp\toneanvil.pid" >nul 2>&1
goto check_port_fallback

:stop_by_port
echo [ToneAnvil] No toneanvil.pid found; checking port 4210...

:check_port_fallback
powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 4210 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }"

if not exist "tmp\acemusic.pid" goto kill_ace_exe
ping -n 2 127.0.0.1 >nul
set /p ACE_PID=<tmp\acemusic.pid
if not "!ACE_PID!"=="" taskkill /PID !ACE_PID! /T /F >nul 2>&1
del /f /q "tmp\acemusic.pid" >nul 2>&1

:kill_ace_exe
taskkill /IM acemusic.exe /F >nul 2>&1
echo [ToneAnvil] Clean shutdown complete.
exit /b 0
