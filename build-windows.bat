@echo off
setlocal EnableExtensions

set "ROOT=%~dp0"
cd /d "%ROOT%"

if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo Missing Python virtual environment: .venv\Scripts\python.exe
  echo Run:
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

echo Building backend executable...
.\.venv\Scripts\python.exe -m pip show pyinstaller >nul 2>nul
if errorlevel 1 (
  .\.venv\Scripts\python.exe -m pip install pyinstaller
  if errorlevel 1 (
    pause
    exit /b 1
  )
)

if exist "%ROOT%release-backend" rmdir /s /q "%ROOT%release-backend"
.\.venv\Scripts\python.exe -m PyInstaller ^
  --clean ^
  --noconfirm ^
  --name aimem-backend ^
  --distpath "%ROOT%release-backend" ^
  --workpath "%ROOT%.playwright-cli\pyinstaller-work" ^
  --specpath "%ROOT%.playwright-cli" ^
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.protocols.websockets.auto ^
  --hidden-import app.main ^
  "%ROOT%backend\run_backend.py"
if errorlevel 1 (
  pause
  exit /b 1
)

echo Building desktop app...
pushd "%ROOT%desktop"
call npm run build
if errorlevel 1 (
  popd
  pause
  exit /b 1
)

call npm ls electron-builder >nul 2>nul
if errorlevel 1 (
  call npm install --save-dev electron-builder
  if errorlevel 1 (
    popd
    pause
    exit /b 1
  )
)

call npx electron-builder --win dir
if errorlevel 1 (
  popd
  pause
  exit /b 1
)
popd

echo Done. Open desktop\release\win-unpacked\AI Conversation Memory.exe
pause
