@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Zero-install launcher: Windows PowerShell ships with Windows.
where powershell >nul 2>&1
if errorlevel 1 (
  echo Windows PowerShell not found. Please use Windows 7 or newer.
  pause
  exit /b 1
)

rem Usage: double-click. Other args are passed to serve.ps1, e.g. -Port 9000 -NoOpen.
rem        The standard folder is selected in the browser after the page opens.
if "%~1"=="" goto RUN
if exist "%~1\" (
  powershell -NoProfile -Sta -ExecutionPolicy Bypass -File "%~dp0serve.ps1" -Port 8765 -DataRoot "%~1"
  goto DONE
)
:RUN
powershell -NoProfile -Sta -ExecutionPolicy Bypass -File "%~dp0serve.ps1" -Port 8765 %*
:DONE
pause
