@echo off
cd /d "%~dp0"
python -m venv scraping-engine\.venv || exit /b 1
scraping-engine\.venv\Scripts\python.exe -m pip install -r scraping-engine\requirements.txt || exit /b 1
cd frontend
call npm install || exit /b 1
call npm run build || exit /b 1
cd ..\backend
call npm install || exit /b 1
echo Setup complete. Run start.bat.
