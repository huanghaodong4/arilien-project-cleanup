@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
echo Back up and upgrade official v1.0.0, v1.0.1 or v1.0.2. Custom settings are kept.
choice /C YN /D N /T 30 /M "Upgrade Arilien now?"
if errorlevel 2 exit /b 0
where.exe py.exe >nul 2>nul
if errorlevel 1 goto python
py.exe -3 -I -B -S -X utf8 "%~dp0setup.py" upgrade
goto finished
:python
python.exe -I -B -S -X utf8 "%~dp0setup.py" upgrade
:finished
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Stopped. Check the message above and Python 3.12+.
pause
exit /b %RESULT%
