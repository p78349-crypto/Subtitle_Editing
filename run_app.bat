@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

set "RT_PY=%~dp0runtime\python\python.exe"
if not exist "%RT_PY%" (
    echo Bundled Python runtime is missing: "%RT_PY%"
    echo Build the standalone package before launching this app.
    pause
    exit /b 1
)

"%RT_PY%" "%~dp0app.py" %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%
