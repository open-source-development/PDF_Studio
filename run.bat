@echo off
rem Convenience wrapper for Windows.
rem
rem Prefers the "py" launcher (ships with python.org installers), then falls
rem back to "python" from the Microsoft Store alias or a custom install.

setlocal
set "LAUNCHER=%~dp0launcher.py"

where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%LAUNCHER%" %*
    exit /b %errorlevel%
)

where python >nul 2>nul
if not errorlevel 1 (
    python "%LAUNCHER%" %*
    exit /b %errorlevel%
)

echo PDF Studio: Python 3.11+ was not found on this system.
echo Install it from https://www.python.org/downloads/ and run this script again.
exit /b 1
