@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
where.exe py.exe >nul 2>nul
if errorlevel 1 goto python
py.exe -3 -I -B -S -X utf8 "%~dp0arilien-project-cleanup\scripts\run.py" project recommend --ask
goto finished
:python
python.exe -I -B -S -X utf8 "%~dp0arilien-project-cleanup\scripts\run.py" project recommend --ask
:finished
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Stopped. Check the message above and Python 3.12+.
pause
exit /b %RESULT%
