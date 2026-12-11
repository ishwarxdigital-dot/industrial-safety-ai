@echo off
REM Starts the whole system: window 1 = sensors + camera, window 2 = dashboard.
REM Edit the three lines below if needed.
set PORT=COM6
set CAMERA_FLAG=
REM   CAMERA_FLAG=            -> use the webcam (YOLO)
REM   CAMERA_FLAG=--no-camera -> sensors only
set VENV=C:\sv

cd /d "%~dp0"
set PY=python
if exist "%VENV%\Scripts\python.exe" set PY=%VENV%\Scripts\python.exe

echo Close Arduino IDE / Serial Monitor first: only one program can use %PORT%.
start "SafetyAI sensors" cmd /k ""%PY%" run_live.py --port %PORT% --alarm %CAMERA_FLAG%"
timeout /t 3 >nul
start "SafetyAI dashboard" cmd /k ""%PY%" live_dashboard.py"
