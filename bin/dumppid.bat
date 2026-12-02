@echo off
setlocal
echo [Logging...] ARGS : [%*]
echo [Logging...] Wait for device connected...
adb wait-for-device
rem 获取顶层应用
set "PACKAGE_NAME="
for /F "tokens=1,2 delims=/" %%i in ('powershell.exe -NoProfile -File "%~dp0top-activity.ps1"') do (
    set "PACKAGE_NAME=%%i"
)
if not defined PACKAGE_NAME (
    >&2 echo [Logging...] Cannot determine the foreground activity.
    exit /b 1
)

set "PS_LINE="
for /F "tokens=1 delims=" %%i in ('adb shell ps -A ^| findstr /l /e /c:" %PACKAGE_NAME%"') do (set "PS_LINE=%%i")
rem echo PS_LINE=%PS_LINE%

rem 获取用户ID
set "USER_ID="
for /F "tokens=1 delims= " %%i in ("%PS_LINE%") do (set USER_ID=%%i)
if not defined USER_ID (
    >&2 echo [Logging...] No process found for [%PACKAGE_NAME%].
    exit /b 1
)
rem echo USER_ID=%USER_ID%

echo [Logging...] %USER_ID%      %PACKAGE_NAME%
echo.

:start
echo [Logging...]  %date% %time%
adb wait-for-device
adb shell ps -A | findstr "%USER_ID%"
rem if not "%ERRORLEVEL%" == "0" (
rem echo [Logging...]  Can not get content, exit...
rem goto end
rem )
echo.
rem choice /t 1 /d y /n >nul
ping localhost -n 2 > nul
if "%1" == "loop" (goto start)
:end