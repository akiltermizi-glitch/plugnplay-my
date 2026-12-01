@echo off
cd /d "%~dp0"
echo Membina dan memuat naik Plugnplay.MY.exe ke laman web (GitHub Releases)...
call build_exe.bat
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%
".venv\Scripts\python.exe" tools\publish_release.py
if %ERRORLEVEL% NEQ 0 (
    echo [RALAT] Gagal muat naik .exe ke GitHub Releases.
    pause
    exit /b %ERRORLEVEL%
)
echo [SIAP] Butang muat turun di laman web kini menghantar versi .exe terbaru!
pause
