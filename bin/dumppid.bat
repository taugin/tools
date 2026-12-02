@echo off
setlocal
set "originalCodePage="
for /F "tokens=2 delims=:" %%i in ('chcp') do set "originalCodePage=%%i"
chcp 65001 >nul
echo [Logging...] 执行脚本参数 : [%*]
echo [Logging...] 等待设备连接 : [...]
adb wait-for-device || goto failure
echo [Logging...] 设备连接成功 : [OK]
rem 获取顶层应用
set "PACKAGE_NAME="
for /F "tokens=1,2 delims=/" %%i in ('powershell.exe -NoProfile -File "%~dp0top-activity.ps1"') do (
    set "PACKAGE_NAME=%%i"
)
if not defined PACKAGE_NAME (
    >&2 echo [Logging...] 前台识别失败 : [...]
    goto failure
)

set "PS_LINE="
for /F "tokens=1 delims=" %%i in ('adb shell ps -A ^| findstr /l /e /c:" %PACKAGE_NAME%"') do (set "PS_LINE=%%i")
rem echo PS_LINE=%PS_LINE%

rem 获取用户ID
set "USER_ID="
for /F "tokens=1 delims= " %%i in ("%PS_LINE%") do (set USER_ID=%%i)
if not defined USER_ID (
    >&2 echo [Logging...] 应用尚未运行 : [%PACKAGE_NAME%]
    goto failure
)
rem echo USER_ID=%USER_ID%

echo [Logging...] 应用进程用户 : [%USER_ID%] [%PACKAGE_NAME%]
echo.

:start
echo [Logging...] 当前采样时间 : [%date% %time%]
adb wait-for-device || goto failure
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
call :restore_code_page
exit /b 0

:failure
call :restore_code_page
exit /b 1

:restore_code_page
if defined originalCodePage chcp %originalCodePage% >nul
exit /b
