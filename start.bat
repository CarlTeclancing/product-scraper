@echo off
cd /d "%~dp0"
start "Ferox Engine" cmd /k "cd scraping-engine && .venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000"
cd backend
call npm start
