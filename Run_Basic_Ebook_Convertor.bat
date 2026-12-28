@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.10+ was not found. Install it from python.org and enable PATH.
  pause
  exit /b 1
)
py -3 Basic_Ebook_Convertor.py
if errorlevel 1 pause
