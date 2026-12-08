@echo off
setlocal
cd /d "%~dp0"
set PORT=8765
set URL=http://127.0.0.1:%PORT%

rem Se o servidor ja estiver rodando, apenas abre o site.
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 %URL%/api/system | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  start "" "%URL%"
  exit /b 0
)

if not exist "backend\.venv\Scripts\python.exe" call setup.bat || exit /b 1
if not exist "frontend\dist\index.html" call setup.bat || exit /b 1

echo TRACK ROOM em %URL%  (feche esta janela para encerrar)
rem Abre o navegador assim que o servidor responder.
if not defined TRACKROOM_NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 120;$i++){ try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%URL%/api/system' | Out-Null; Start-Process '%URL%'; break } catch { Start-Sleep 1 } }"
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port %PORT%
