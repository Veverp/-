@echo off
cd /d "%~dp0"
if not exist .venv-ml\Scripts\python.exe (
  echo First run start_ml.cmd
  pause
  exit /b 1
)
.venv-ml\Scripts\python.exe -X utf8 -m gestures.train --data data --output gestures/model
pause
