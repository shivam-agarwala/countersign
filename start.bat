@echo off
rem Starts Countersign on this computer: double-click, or run start.bat
cd /d "%~dp0"
where py >nul 2>nul || (echo Install Python 3.12 or later from python.org first. & pause & exit /b 1)
where tesseract >nul 2>nul || echo Note: Tesseract is missing from PATH, so scans and photos cannot be read. Get it with: winget install UB-Mannheim.TesseractOCR
if not exist .venv (echo First start: setting up, about a minute. & py -3 -m venv .venv || (pause & exit /b 1))
.venv\Scripts\python -m pip install -q -r requirements.txt || (pause & exit /b 1)
echo Vendor portal:  http://localhost:8000
echo Team dashboard: http://localhost:8000/team   (press Ctrl+C to stop)
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --log-level warning
pause
