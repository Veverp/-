@echo off
cd /d "%~dp0"
if not exist .venv-ml\Scripts\python.exe py -3 -m venv .venv-ml
.venv-ml\Scripts\python.exe -m pip install -r requirements-ml.txt
if errorlevel 1 (
  pause
  exit /b 1
)
echo Open http://localhost:8001/lab
.venv-ml\Scripts\python.exe -m gestures.download_assets
if errorlevel 1 (
  pause
  exit /b 1
)
.venv-ml\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8001 --workers 1
pause
