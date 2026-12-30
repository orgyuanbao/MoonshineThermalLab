@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "RUN=python"
if exist ".venv\Scripts\python.exe" set "RUN=.venv\Scripts\python.exe"
if exist "_runtime\python.exe" set "RUN=_runtime\python.exe"
echo Running ThermalAgent tests...
"%RUN%" -B -X utf8 test_thermal.py
if errorlevel 1 goto failure
echo Checking decisions and certificates...
"%RUN%" -B -X utf8 audit.py
if errorlevel 1 goto failure
echo All checks passed.
if /i not "%~1"=="--batch" pause
exit /b 0
:failure
echo Check failed. See the diagnostic above.
if /i not "%~1"=="--batch" pause
exit /b 1
