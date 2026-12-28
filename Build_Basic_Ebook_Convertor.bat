@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo   Basic ebook convertor - Windows Builder
echo ==========================================
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python 3.10+ from python.org and enable PATH.
  pause
  exit /b 1
)
py -3 -m pip install pyinstaller==6.22.3
if errorlevel 1 goto :failed
if exist requirements-optional.txt py -3 -m pip install -r requirements-optional.txt
if errorlevel 1 goto :failed
py -3 -m PyInstaller --noconfirm --clean --windowed --onedir --name "BasicEbookConvertor" --icon "assets\BasicEbook.ico" --add-data "repair_epub.py;." --add-data "assets\BasicEbook.png;assets" --collect-all opencc Basic_Ebook_Convertor.py
if errorlevel 1 goto :failed
echo.
echo Build complete: dist\BasicEbookConvertor\BasicEbookConvertor.exe
echo Copy the whole dist\BasicEbookConvertor folder when distributing the program.
pause
exit /b 0
:failed
echo.
echo Build failed. Check the error above.
pause
exit /b 1
