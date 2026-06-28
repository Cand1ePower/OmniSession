@echo off
setlocal EnableExtensions

set "ROOT=%~dp0"
cd /d "%ROOT%"

for /f %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$used=@{}; Get-NetTCPConnection -ErrorAction SilentlyContinue | ForEach-Object { $used[[int]$_.LocalPort]=$true }; for($p=8077; $p -lt 8177; $p++){ if(-not $used.ContainsKey($p)){ Write-Output $p; break } }"') do set "BACKEND_PORT=%%P"
if not defined BACKEND_PORT (
  echo Could not find a free backend port between 8077 and 8176.
  pause
  exit /b 1
)

for /f %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$exclude=[int]$env:BACKEND_PORT; $used=@{}; Get-NetTCPConnection -ErrorAction SilentlyContinue | ForEach-Object { $used[[int]$_.LocalPort]=$true }; for($p=8078; $p -lt 8178; $p++){ if($p -ne $exclude -and -not $used.ContainsKey($p)){ Write-Output $p; break } }"') do set "DESKTOP_PORT=%%P"
if not defined DESKTOP_PORT (
  echo Could not find a free desktop port between 8078 and 8177.
  pause
  exit /b 1
)

set "API_BASE=http://127.0.0.1:%BACKEND_PORT%/api"
set "APP_URL=http://127.0.0.1:%DESKTOP_PORT%"

if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo Python virtual environment was not found at .venv\Scripts\python.exe.
  echo Create it first:
  echo   python -m venv .venv
  echo   .\.venv\Scripts\python -m pip install -r backend\requirements.txt
  pause
  exit /b 1
)

if not exist "%ROOT%desktop\node_modules" (
  echo Installing desktop dependencies...
  pushd "%ROOT%desktop"
  call npm install
  if errorlevel 1 (
    popd
    pause
    exit /b 1
  )
  popd
)

echo Starting AI Conversation Memory
echo Backend: %API_BASE%
echo Desktop: %APP_URL%

if not exist "%ROOT%.playwright-cli" mkdir "%ROOT%.playwright-cli"

set "BACKEND_CMD=%ROOT%.playwright-cli\run-backend-%BACKEND_PORT%.cmd"
set "DESKTOP_CMD=%ROOT%.playwright-cli\run-desktop-%DESKTOP_PORT%.cmd"
set "ELECTRON_CMD=%ROOT%.playwright-cli\run-electron-%DESKTOP_PORT%.cmd"
set "BACKEND_LOG=%ROOT%.playwright-cli\backend-%BACKEND_PORT%.log"
set "DESKTOP_LOG=%ROOT%.playwright-cli\desktop-%DESKTOP_PORT%.log"
set "ELECTRON_LOG=%ROOT%.playwright-cli\electron-%DESKTOP_PORT%.log"

> "%BACKEND_CMD%" echo @echo off
>> "%BACKEND_CMD%" echo cd /d "%ROOT%"
>> "%BACKEND_CMD%" echo .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port %BACKEND_PORT% ^> "%BACKEND_LOG%" 2^>^&1

> "%DESKTOP_CMD%" echo @echo off
>> "%DESKTOP_CMD%" echo cd /d "%ROOT%desktop"
>> "%DESKTOP_CMD%" echo set "VITE_API_BASE=%API_BASE%"
>> "%DESKTOP_CMD%" echo npm run dev -- --host 127.0.0.1 --port %DESKTOP_PORT% --strictPort ^> "%DESKTOP_LOG%" 2^>^&1

> "%ELECTRON_CMD%" echo @echo off
>> "%ELECTRON_CMD%" echo cd /d "%ROOT%desktop"
>> "%ELECTRON_CMD%" echo set "VITE_API_BASE=%API_BASE%"
>> "%ELECTRON_CMD%" echo set "VITE_DEV_SERVER_URL=%APP_URL%"
>> "%ELECTRON_CMD%" echo npx --no-install electron . ^> "%ELECTRON_LOG%" 2^>^&1

powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'call ""%BACKEND_CMD%""' -WindowStyle Hidden"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$health='%API_BASE%/health'; $delete='%API_BASE%/conversations/delete'; for($i=0; $i -lt 60; $i++){ try { Invoke-RestMethod -Uri $health -TimeoutSec 1 | Out-Null; try { Invoke-WebRequest -Uri $delete -Method POST -ContentType 'application/json' -Body '{\"conversation_ids\":[]}' -UseBasicParsing -TimeoutSec 1 | Out-Null } catch { if($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 400){ exit 0 } }; Start-Sleep -Milliseconds 500 } catch { Start-Sleep -Milliseconds 500 } }; exit 1"
if errorlevel 1 (
  echo Backend did not become ready in time or does not expose the current API.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'call ""%DESKTOP_CMD%""' -WindowStyle Hidden"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$url='%APP_URL%'; for($i=0; $i -lt 60; $i++){ try { Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1 | Out-Null; exit 0 } catch { Start-Sleep -Milliseconds 500 } }; exit 1"
if errorlevel 1 (
  echo Desktop dev server did not become ready in time.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'call ""%ELECTRON_CMD%""' -WindowStyle Hidden"

echo AI Conversation Memory is starting.
echo Logs are in %ROOT%.playwright-cli
exit /b 0
