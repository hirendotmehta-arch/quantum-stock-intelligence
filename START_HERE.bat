@echo off
title Quantum Stock Intelligence
cd /d "%~dp0"
if not exist .venv (
  echo First run: creating virtual environment and installing packages...
  py -m venv .venv || python -m venv .venv
  call .venv\Scripts\activate
  python -m pip install --upgrade pip
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate
)
echo.
echo Your PC's Wi-Fi address (use it on your phone as http://ADDRESS:5055):
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo    %%a
echo.
start "" http://127.0.0.1:5055
python app.py
pause
