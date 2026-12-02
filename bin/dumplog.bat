@echo off
setlocal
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

rem 获取进程ID
set "PID="
for /F "tokens=2 delims= " %%i in ("%PS_LINE%") do (set PID=%%i)
if not defined PID (
    >&2 echo [Logging...] No process found for [%PACKAGE_NAME%].
    exit /b 1
)
rem echo PID=%PID%

echo [Logging...] %PID%      %PACKAGE_NAME%
set logcmd=adb logcat --pid=%PID%
echo [Logging...] Log Start : [%logcmd%]
%logcmd%