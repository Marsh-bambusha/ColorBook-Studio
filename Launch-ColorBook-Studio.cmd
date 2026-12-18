@echo off
setlocal
cd /d "%~dp0"
if not defined COLORBOOK_PYTHON if exist "%~dp0ColorBook Studio.exe" (
  start "" "%~dp0ColorBook Studio.exe"
  exit /b
)
if defined COLORBOOK_PYTHON (
  "%COLORBOOK_PYTHON%" -m studio
) else if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m studio
) else (
  echo Install the source environment using README.md, or use the portable Windows build.
  pause
  exit /b 1
)
if errorlevel 1 pause
