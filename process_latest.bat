@echo off
rem Builds the final transcript for the most recent session folder.
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
    echo Not set up yet. Run setup.bat first.
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
for /f "delims=" %%d in ('dir /b /ad /o-n sessions') do (
    python process.py "sessions\%%d" %*
    goto done
)
echo No sessions found.
:done
pause
