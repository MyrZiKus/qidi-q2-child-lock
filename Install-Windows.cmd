@echo off
setlocal
python -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul
if errorlevel 1 goto launcher
python "%~dp0desktop\setup_q2.py" %*
goto done
:launcher
py -3 "%~dp0desktop\setup_q2.py" %*
:done
set "rc=%errorlevel%"
if "%~1"=="" pause
exit /b %rc%
