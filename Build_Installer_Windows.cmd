@echo off
setlocal
cd /d "%~dp0"
py -3.11 "%~dp0tools\build_windows.py" --installer-only %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Build stopped. Review the error above.
pause
exit /b %RESULT%
