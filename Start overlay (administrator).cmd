@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Python environment not found. Follow the installation instructions in the README.
    pause
    exit /b 1
)
powershell.exe -NoProfile -Command "$ErrorActionPreference = 'Stop'; Start-Process -FilePath (Resolve-Path -LiteralPath '.\.venv\Scripts\python.exe').Path -WorkingDirectory (Get-Location).Path -ArgumentList '-m origin_stick --overlay' -Verb RunAs -WindowStyle Hidden"
if errorlevel 1 (
    echo Could not start the overlay.
    pause
    exit /b 1
)
popd
