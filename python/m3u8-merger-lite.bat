@echo off
setlocal
call "%~dp0m3u8-merger.bat" --light %*
set "app_exit=%errorlevel%"
pause
exit /b %app_exit%
