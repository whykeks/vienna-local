@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
py -3.12 -m venv .venv
if errorlevel 1 goto python_missing
:dependencies
if exist ".venv\vienna-ready.txt" goto serve
".venv\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
type nul > ".venv\vienna-ready.txt"
:serve
".venv\Scripts\python.exe" server.py
if errorlevel 1 goto failed
exit /b 0
:python_missing
echo Install Python 3.12 x64 from python.org with Python Launcher enabled.
pause
exit /b 1
:failed
echo Setup or service failed. Read the message above.
pause
exit /b 1
