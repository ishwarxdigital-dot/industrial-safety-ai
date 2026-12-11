@echo off
REM One-time setup on Windows. Double-click it, or run it in PowerShell.
REM Uses a SHORT venv path (C:\sv) because torch fails on long Windows paths.
setlocal
set VENV=C:\sv
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install Python 3.12 from the Microsoft Store, then run this again.
  pause & exit /b 1
)
if not exist "%VENV%\Scripts\python.exe" (
  echo Creating virtual environment in %VENV% ...
  python -m venv %VENV%
)
echo Installing packages (this takes a few minutes the first time) ...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env : open it in Notepad and paste your GEMINI_API_KEY.
)
echo.
echo Setup finished. Next: edit the COM port inside start_all.bat, then double-click start_all.bat
pause
