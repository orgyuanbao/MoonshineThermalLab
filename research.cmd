@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
if exist "_runtime\python.exe" (
    "_runtime\python.exe" -B -E -s -X utf8 research_agent.py %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -E -s -X utf8 research_agent.py %*
) else (
    python -B -X utf8 research_agent.py %*
)
if errorlevel 1 (
    echo ThermalAgent could not finish. See docs\multilab.md and docs\discovery.md.
    if "%~1"=="" pause
    exit /b 1
)
exit /b 0
