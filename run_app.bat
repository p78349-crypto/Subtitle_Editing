@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

set "RT_PY=%~dp0runtime\python\python.exe"
if exist "%RT_PY%" (
    "%RT_PY%" "%~dp0app.py" %*
) else (
    python "%~dp0app.py" %*
)
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%
