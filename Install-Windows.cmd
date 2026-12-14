@echo off
setlocal
set "entry=setup_q2.py"
if "%~1"=="" set "entry=windows_setup.py"
python -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul
if errorlevel 1 goto launcher
python "%~dp0desktop\%entry%" %*
goto done
:launcher
py -3 "%~dp0desktop\%entry%" %*
:done
set "rc=%errorlevel%"
if "%~1"=="" if not "%rc%"=="0" pause
exit /b %rc%
