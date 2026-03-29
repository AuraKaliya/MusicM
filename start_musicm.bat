@echo off
setlocal

cd /d "%~dp0"
title MusicM Launcher

where python >nul 2>nul
if %errorlevel%==0 (
    python run.py
    goto end
)

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 run.py
    goto end
)

echo [MusicM] Python was not found.
echo Please install Python 3 and add it to PATH.
echo.
pause
exit /b 1

:end
if %errorlevel% neq 0 (
    echo.
    echo [MusicM] Launch failed. Check the console output above.
    pause
)
