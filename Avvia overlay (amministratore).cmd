@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Ambiente Python non trovato. Completa l'installazione indicata nel README.
    pause
    exit /b 1
)
powershell.exe -NoProfile -Command "$ErrorActionPreference = 'Stop'; Start-Process -FilePath (Resolve-Path -LiteralPath '.\.venv\Scripts\python.exe').Path -WorkingDirectory (Get-Location).Path -ArgumentList '-m origin_stick --overlay' -Verb RunAs -WindowStyle Hidden"
if errorlevel 1 (
    echo Avvio dell'overlay non riuscito.
    pause
    exit /b 1
)
popd
