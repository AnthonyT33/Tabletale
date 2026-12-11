@echo off
rem One-time install. Safe to run again if something fails partway.
cd /d "%~dp0"

set PY=
py -3.11 --version >nul 2>&1 && set PY=py -3.11
if not defined PY py -3.12 --version >nul 2>&1 && set PY=py -3.12
if not defined PY (
    echo Python 3.11 or 3.12 not found.
    echo Install 64-bit Python 3.11 from python.org ^(tick "Add to PATH"^), then run setup.bat again.
    pause
    exit /b 1
)
echo Using %PY%

if not exist .venv\Scripts\activate.bat %PY% -m venv .venv || goto fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu126 || goto fail
pip install -r requirements.txt || goto fail

echo.
python -c "import torch; print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NOT FOUND (will be slow on CPU)')"
echo.
python record.py --list-devices
echo.
echo Setup complete. Next: copy config.toml to config.local.toml and add your Hugging Face token (README steps 4-5), then run record.bat.
pause
exit /b 0

:fail
echo.
echo Setup failed. Copy the error above and send it to Claude.
pause
exit /b 1
