@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Installation terminee. Lancez demo.bat ou launch.bat.
pause
exit /b 0
:failed
echo.
echo Installation impossible. Verifiez Python, la connexion et les restrictions de votre PC.
pause
exit /b 1
