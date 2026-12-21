@echo off
setlocal
cd /d "%~dp0"
if not exist .venv-ml\Scripts\python.exe py -3 -m venv .venv-ml
if errorlevel 1 goto failed
.venv-ml\Scripts\python.exe -c "import fastapi,uvicorn,numpy,ijson" 2>nul
if errorlevel 1 .venv-ml\Scripts\python.exe -m pip install -r requirements.txt "numpy>=1.26,<3" "ijson>=3.3,<4"
if errorlevel 1 goto failed
.venv-ml\Scripts\python.exe -m gestures.download_assets
if errorlevel 1 goto failed
set "BRIDGE_GESTURE_MODEL=motion"
set "OPENBLAS_NUM_THREADS=2"
echo Open http://localhost:8012/lab
.venv-ml\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8012 --workers 1
if not errorlevel 1 exit /b 0
:failed
pause
exit /b 1
