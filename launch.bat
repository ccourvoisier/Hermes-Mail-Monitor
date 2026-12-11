@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Lancez install.bat avant de demarrer le widget.
  pause
  exit /b 1
)
start "Hermes Mail Monitor" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0monitor.py" %*
