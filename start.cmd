@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
echo Loading ThermalAgent...
if exist "_runtime\python.exe" (
    "_runtime\python.exe" -B -E -s -X utf8 desktop.py %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -E -s -X utf8 desktop.py %*
) else (
    python -B -X utf8 desktop.py %*
)
if errorlevel 1 (
    echo Unable to start. Follow the Windows instructions in README.md.
    if /i not "%~1"=="--self-test" pause
    exit /b 1
)
exit /b 0
