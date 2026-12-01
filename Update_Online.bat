@echo off
cd /d "%~dp0"
echo Mengemaskini laman web & katalog online Plugnplay.MY ke GitHub...
".venv\Scripts\python.exe" tools\publish_online.py
if %ERRORLEVEL% NEQ 0 (
    echo [RALAT] Gagal kemaskini ke GitHub. Semak sambungan internet atau login GitHub.
    pause
    exit /b %ERRORLEVEL%
)
echo [SIAP] Laman web dan katalog online .exe sudah dikemaskini!
pause
