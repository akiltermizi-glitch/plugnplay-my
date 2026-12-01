@echo off
echo Membina Plugnplay.MY.exe (Portable Windows)...
taskkill /IM Plugnplay.MY.exe /F >nul 2>&1
taskkill /IM CekGameHDD.exe /F >nul 2>&1
ping -n 2 127.0.0.1 >nul
if not exist ".venv\Scripts\pyinstaller.exe" (
    echo [RALAT] PyInstaller tidak dijumpai dalam .venv!
    exit /b 1
)
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --noconsole ^
  --name Plugnplay.MY ^
  --icon "assets\app.ico" ^
  --version-file "version_info.txt" ^
  --add-data "web;web" ^
  --add-data "data;data" ^
  --add-data "config.json;." ^
  app.py
if %ERRORLEVEL% NEQ 0 (
    echo [RALAT] Gagal membina exe.
    exit /b %ERRORLEVEL%
)
if exist "dist\CekGameHDD.exe" del /f /q "dist\CekGameHDD.exe" >nul 2>&1
echo [SIAP] Fail portable ada di: dist\Plugnplay.MY.exe
