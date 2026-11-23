@echo off
setlocal
if "%~1"=="" goto run
if "%~1"=="-h" goto run
if "%~1"=="--help" goto run

echo ********* Wait for device connect ...
adb wait-for-device
if errorlevel 1 goto adb_failed
echo [OK] ADB device connected.

:run
python "%~dp0..\script\base\open.py" -d %*
exit /b %errorlevel%

:adb_failed
set "adb_exit_code=%errorlevel%"
echo [ERROR] ADB wait-for-device failed with exit code %adb_exit_code%. 1>&2
exit /b %adb_exit_code%
