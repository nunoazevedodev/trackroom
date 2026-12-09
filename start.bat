@echo off
setlocal
cd /d "%~dp0"
set PORT=8765
set URL=http://127.0.0.1:%PORT%
set LOG=%~dp0data\server.log
if not exist "data" mkdir "data"

rem Abre o navegador assim que o servidor responder (espera ate 3 minutos: com pouca RAM a partida demora).
set OPEN_WHEN_READY=for($i=0;$i -lt 180;$i++){ try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%URL%/api/system' ^| Out-Null; Start-Process '%URL%'; exit 0 } catch { Start-Sleep 1 } }; exit 1

rem 1) Servidor ja rodando: so abre o site.
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 %URL%/api/system | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  start "" "%URL%"
  exit /b 0
)

rem 2) Servidor ainda iniciando (clique duplo, ou outra janela aberta): espera ele e abre o site, sem iniciar outro.
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process | ? { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'uvicorn app.main:app' }) { exit 0 } else { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  echo O TRACK ROOM ja esta iniciando; o site abre quando ele estiver pronto.
  powershell -NoProfile -WindowStyle Hidden -Command "%OPEN_WHEN_READY%"
  exit /b 0
)

if not exist "backend\.venv\Scripts\python.exe" call setup.bat || goto :failed
if not exist "frontend\dist\index.html" call setup.bat || goto :failed

echo TRACK ROOM em %URL%
echo Deixe esta janela aberta (pode minimizar). Fechar = encerrar o TRACK ROOM.
echo Registro: %LOG%
if not defined TRACKROOM_NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "%OPEN_WHEN_READY%"
echo.>> "%LOG%"
echo ===== %date% %time% inicio =====>> "%LOG%"
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port %PORT% >> "%LOG%" 2>&1
set CODE=%errorlevel%
if "%CODE%"=="0" exit /b 0

:failed
rem O servidor parou com erro: mostra o motivo em vez de fechar a janela em silencio.
echo.
echo O TRACK ROOM parou com um erro (codigo %CODE%). Ultimas linhas do registro:
echo ------------------------------------------------------------
powershell -NoProfile -Command "Get-Content -Tail 25 '%LOG%'"
echo ------------------------------------------------------------
echo Mande esta mensagem para quem esta te ajudando. Pressione uma tecla para fechar.
pause >nul
exit /b 1
