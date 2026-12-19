@echo off
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin --name BananaMaker --icon "assets\icon.ico" bananamaker.py
if errorlevel 1 exit /b 1
echo.
echo Built: %~dp0dist\BananaMaker.exe
