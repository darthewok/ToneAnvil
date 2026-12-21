@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

if exist "local.env" (
    for /f "usebackq tokens=1,* delims==" %%A in ("local.env") do (
        if not "%%A"=="" set "%%A=%%B"
    )
)

if not exist "tmp" mkdir "tmp"
if not exist "data" mkdir "data"
if not exist "exports" mkdir "exports"
if not exist "tmp\ace_songs" mkdir "tmp\ace_songs"

echo [ToneAnvil] Checking for existing backend instance...
if not exist "tmp\toneanvil.pid" goto check_port_4210
set /p OLD_PID=<tmp\toneanvil.pid
if not "!OLD_PID!"=="" taskkill /PID !OLD_PID! /T /F >nul 2>&1
del /f /q "tmp\toneanvil.pid" >nul 2>&1

:check_port_4210
powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 4210 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }"

:check_venv
if exist "backend\.venv\Scripts\python.exe" goto check_ui
echo [ToneAnvil] ERROR: Python virtual environment not found at backend\.venv\Scripts\python.exe
exit /b 1

:check_ui
if exist "frontend\dist\index.html" goto check_ace
if not exist "frontend\node_modules" goto check_ace
echo [ToneAnvil] Building frontend UI...
call npm --prefix frontend run build
if errorlevel 1 exit /b 1

:check_ace
echo [ToneAnvil] Checking ACE Music V1 Flash service on http://127.0.0.1:23765 ...
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:23765/api/health; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
    echo [ToneAnvil] ACE Music V1 Flash is already running.
    goto start_backend
)

if "%TONEANVIL_ACE_REPO%"=="" (
    set "ACE_DIR=%~dp0..\ACE-Music-V1-Flash-main"
) else (
    set "ACE_DIR=%TONEANVIL_ACE_REPO%"
)
set "ACE_EXE=%ACE_DIR%\target\release\acemusic.exe"
if not exist "%ACE_EXE%" (
    echo [ToneAnvil] NOTE: acemusic.exe not found yet. UI will show ACE Flash offline until installed.
    goto start_backend
)

echo [ToneAnvil] Starting ACE Music V1 Flash service...
set "ACEMUSIC_AUTO_CONFIG=0"
set "ACEMUSIC_COMPILE=0"
set "ACEMUSIC_PYTHON=%ACE_DIR%\.venv\Scripts\python.exe"
powershell -NoProfile -Command "$env:ACEMUSIC_AUTO_CONFIG='0'; $env:ACEMUSIC_COMPILE='0'; $env:ACEMUSIC_PYTHON='%ACE_DIR%\.venv\Scripts\python.exe'; $models = '%ACE_DIR%\models'; $outDir = '%~dp0tmp\ace_songs'; $flags = '--backend pytorch --lm-backend nanovllm --bits 4'; $argStr = if (Test-Path $models) { 'service start ' + $flags + ' --models \"' + $models + '\" --out \"' + $outDir + '\"' } else { 'service start ' + $flags + ' --out \"' + $outDir + '\"' }; $p = Start-Process -FilePath '%ACE_EXE%' -ArgumentList $argStr -WorkingDirectory '%ACE_DIR%' -WindowStyle Minimized -RedirectStandardOutput '%~dp0tmp\acemusic.log' -RedirectStandardError '%~dp0tmp\acemusic.err.log' -PassThru; Set-Content -Path '%~dp0tmp\acemusic.pid' -Value $p.Id"

:start_backend
echo [ToneAnvil] Starting FastAPI server on http://127.0.0.1:4210 ...
powershell -NoProfile -Command "$p = Start-Process -FilePath '%~dp0backend\.venv\Scripts\python.exe' -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 4210' -WorkingDirectory '%~dp0backend' -WindowStyle Minimized -RedirectStandardOutput '%~dp0tmp\toneanvil.log' -RedirectStandardError '%~dp0tmp\toneanvil.err.log' -PassThru; Set-Content -Path '%~dp0tmp\toneanvil.pid' -Value $p.Id"

set ATTEMPTS=0
:wait_loop
set /a ATTEMPTS+=1
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 http://127.0.0.1:4210/api/ping; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 goto ready
if %ATTEMPTS% GEQ 30 goto timeout
ping -n 2 127.0.0.1 >nul
goto wait_loop

:ready
echo [ToneAnvil] Ready at http://127.0.0.1:4210
if not "%TONEANVIL_NO_BROWSER%"=="1" start "" "http://127.0.0.1:4210"
exit /b 0

:timeout
echo [ToneAnvil] Timed out waiting for http://127.0.0.1:4210/api/ping
echo Check logs: %~dp0tmp\toneanvil.log and %~dp0tmp\toneanvil.err.log
exit /b 1
