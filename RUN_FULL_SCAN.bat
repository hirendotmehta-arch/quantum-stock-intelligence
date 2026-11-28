@echo off
cd /d "%~dp0"
call .venv\Scripts\activate
python scan.py --refresh-universe --workers 3
pause
