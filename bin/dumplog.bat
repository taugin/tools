@echo off
setlocal
set "originalCodePage="
for /F "tokens=2 delims=:" %%i in ('chcp') do set "originalCodePage=%%i"
chcp 65001 >nul
if /i "%~1"=="--follow-top" goto follow_top
set "PACKAGE_NAME=%~1"
if defined PACKAGE_NAME goto monitor
for /F "tokens=1,2 delims=/" %%i in ('powershell.exe -NoProfile -File "%~dp0top-activity.ps1"') do (
    set "PACKAGE_NAME=%%i"
)
if not defined PACKAGE_NAME (
    >&2 echo [Logging...] 前台识别失败 : [...]
    call :restore_code_page
    exit /b 1
)

:monitor
call :restore_code_page
powershell.exe -NoProfile -File "%~dp0dumplog.ps1" "%PACKAGE_NAME%"
exit /b %ERRORLEVEL%

:follow_top
call :restore_code_page
powershell.exe -NoProfile -File "%~dp0dumplog.ps1" -FollowTop
exit /b %ERRORLEVEL%

:restore_code_page
if defined originalCodePage chcp %originalCodePage% >nul
exit /b
