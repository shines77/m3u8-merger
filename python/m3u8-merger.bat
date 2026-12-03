@echo off
setlocal
set "app_dir=%~dp0"
set "app_python=%~dp0.venv\Scripts\python.exe"
if not exist "%app_python%" (
    python -m venv "%app_dir%.venv"
    if errorlevel 1 goto setup_failed
)
"%app_python%" -c "import tkinterdnd2" >nul 2>&1
if errorlevel 1 (
    "%app_python%" -m pip install -r "%app_dir%requirements.txt"
    if errorlevel 1 goto setup_failed
)
"%app_python%" "%app_dir%src\app.pyw" %*
exit /b %errorlevel%

:setup_failed
echo Could not prepare the Python environment. Check Python, pip and the network, then retry.
exit /b 1
