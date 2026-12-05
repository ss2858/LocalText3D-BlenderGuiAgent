@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title LocalText3D GUI Agent
if defined LOCALAPPDATA (
  if not exist "%LOCALAPPDATA%\localtext3d" mkdir "%LOCALAPPDATA%\localtext3d" >nul 2>&1
  > "%LOCALAPPDATA%\localtext3d\project_root.txt" echo %CD%
)
if not exist ".venv-agent\Scripts\python.exe" (
  if exist "Setup GUI Agent.bat" (
    echo GUI Agent environment not found. Installing it now...
    set "LOCALTEXT3D_NO_PAUSE=1"
    call "%~dp0Setup GUI Agent.bat"
    set "LOCALTEXT3D_NO_PAUSE="
    if errorlevel 1 goto :missing
  )
)
if not exist ".venv-agent\Scripts\python.exe" goto :missing

echo GUI Agent sidecar on http://127.0.0.1:8766 on this computer only. Do not port-forward it.
echo Leave this window open.
".venv-agent\Scripts\python.exe" -m agent serve %*
set "EC=%ERRORLEVEL%"
if not "%EC%"=="0" (
  echo.
  echo Agent exited with error code %EC%. Read the messages above.
  pause
)
exit /b %EC%

:missing
echo Missing .venv-agent. Run "Setup GUI Agent.bat" first.
pause
exit /b 1
