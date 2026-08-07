@echo off
echo Killing existing Python processes...
taskkill /F /IM python.exe 2>nul
timeout /t 2 /nobreak >nul
echo Starting API server...
cd /d %~dp0packages\api
call .venv\Scripts\activate
set PYTHONPATH=src
python -m uvicorn api.main:app --port 8000 --reload
