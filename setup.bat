@echo off
setlocal
cd /d "%~dp0"
echo === TRACK ROOM: instalacao ===

where uv >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe" (
    set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
  ) else (
    echo Instalando uv ^(gerenciador de Python^)...
    winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements --silent
    for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\astral-sh.uv_*") do set "PATH=%%D;%PATH%"
  )
)
for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\astral-sh.uv_*") do set "PATH=%%D;%PATH%"

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js nao encontrado. Instale em https://nodejs.org e rode novamente.
  pause & exit /b 1
)

rem Python fica dentro da pasta do projeto (.python) e os pacotes sao copiados para backend\.venv:
rem assim nada depende de pastas do AppData que alguns apps (ex.: apps MSIX) redirecionam para
rem uma copia privada, o que fazia o atalho da area de trabalho nao encontrar o Python.
set "UV_PYTHON_INSTALL_DIR=%~dp0.python"
set "UV_LINK_MODE=copy"

echo [1/3] Dependencias Python ^(PyTorch CUDA, Demucs, Librosa^)...
pushd backend
uv python install 3.11 || goto :fail
uv sync || goto :fail
echo [2/3] Baixando modelos de separacao...
.venv\Scripts\python -m app.download_models || goto :fail
popd

echo [3/3] Compilando a interface...
pushd frontend
call npm install --no-fund --no-audit || goto :fail
call npm run build || goto :fail
popd

echo.
echo Instalacao concluida. Use start.bat para abrir o TRACK ROOM.
exit /b 0

:fail
echo.
echo ERRO durante a instalacao. Veja as mensagens acima.
pause
exit /b 1
