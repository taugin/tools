@echo off
setlocal
if /i "%~1"=="--follow-top" goto follow_top
set "PACKAGE_NAME=%~1"
if defined PACKAGE_NAME goto monitor
for /F "tokens=1,2 delims=/" %%i in ('powershell.exe -NoProfile -File "%~dp0top-activity.ps1"') do (
    set "PACKAGE_NAME=%%i"
)
if not defined PACKAGE_NAME (
    >&2 echo [Logging...] Cannot determine the foreground activity.
    exit /b 1
)

:monitor
powershell.exe -NoProfile -File "%~dp0dumplog.ps1" "%PACKAGE_NAME%"
exit /b %ERRORLEVEL%

:follow_top
powershell.exe -NoProfile -File "%~dp0dumplog.ps1" -FollowTop
exit /b %ERRORLEVEL%
