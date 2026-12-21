@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
if not exist ".env" copy ".env.example" ".env" >nul
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto error
echo Setup complete. Double-click Start.bat. For local general AI, use Install-OpenJarvis.bat.
pause
exit /b 0
:error
echo Setup failed. Check the error above, Python 3.11 x64 and your internet connection.
pause
exit /b 1
