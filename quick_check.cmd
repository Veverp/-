@echo off
cd /d "%~dp0"
if not exist .venv-ml\Scripts\python.exe (
  echo First run start_ml.cmd to install TensorFlow.
  pause
  exit /b 1
)
echo Testing training, saving and loading on synthetic data...
.venv-ml\Scripts\python.exe -X utf8 -m gestures.smoke_test
if errorlevel 1 (
  echo FAILED. Copy the error from this window.
  pause
  exit /b 1
)
echo PASS. Technical pipeline works. RSL accuracy is not measured by this test.
pause
