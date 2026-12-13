@echo off
setlocal
pushd "%~dp0"
chcp 65001 >nul
set "mode="
if /i "%~1"=="--auto" set "mode=--auto"
if not exist ".venv\Scripts\python.exe" goto launcher
".venv\Scripts\python.exe" -B -X utf8 -c "import sys;sys.exit(0 if sys.version_info >= (3,12) else 1)" >nul 2>&1
if errorlevel 1 goto launcher
".venv\Scripts\python.exe" -B -X utf8 reproduce.py --demo %mode%
goto finish
:launcher
py -B -X utf8 -c "import sys;sys.exit(0 if sys.version_info >= (3,12) else 1)" >nul 2>&1
if errorlevel 1 goto direct
py -B -X utf8 reproduce.py --demo %mode%
goto finish
:direct
python -B -X utf8 -c "import sys;sys.exit(0 if sys.version_info >= (3,12) else 1)" >nul 2>&1
if errorlevel 1 goto missing
python -B -X utf8 reproduce.py --demo %mode%
goto finish
:missing
echo Install Python 3.12 or later, then extract the entire ZIP before starting.
set "ec=1"
goto done
:finish
set "ec=%errorlevel%"
if not "%ec%"=="0" echo Check the error above and the README before retrying.
:done
popd
if not defined mode pause
exit /b %ec%
