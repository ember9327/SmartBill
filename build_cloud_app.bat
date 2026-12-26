@echo off
rem Builds dist\SmartBill\SmartBill.exe. No .env or keys are included.
cd /d "%~dp0"
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --name SmartBill --collect-all mysql.connector --collect-data reportlab cloud_desktop.py
pause
