@echo off
setlocal
py -3 -m pip install opencc-python-reimplemented==0.1.7
if errorlevel 1 (
  echo OpenCC installation failed. Check Python and internet access.
  pause
  exit /b 1
)
echo OpenCC installed successfully.
pause
