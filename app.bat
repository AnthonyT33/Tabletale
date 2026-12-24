@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
    echo Not set up yet. Run setup.bat first.
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
python -m app
pause
