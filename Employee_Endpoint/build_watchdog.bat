@echo off
:: ============================================================
:: build_watchdog.bat — PyInstaller compilation for service_watchdog.py
:: Output: service_watchdog.dist\service_watchdog.exe
:: ============================================================

echo [*] Starting PyInstaller compilation for service_watchdog.py ...

.\venv\Scripts\pyinstaller.exe ^
    --noconfirm ^
    --onedir ^
    --windowed ^
    --hidden-import win32timezone ^
    --hidden-import win32serviceutil ^
    --hidden-import win32service ^
    --hidden-import win32event ^
    --hidden-import servicemanager ^
    --name service_watchdog ^
    --distpath . ^
    --workpath build_watchdog ^
    service_watchdog.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] PyInstaller compilation FAILED with exit code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)

:: Give Windows Defender 3 seconds to release its file lock before renaming
powershell -command "Start-Sleep -Seconds 3"
if exist service_watchdog.dist rmdir /s /q service_watchdog.dist
ren service_watchdog service_watchdog.dist

echo [+] PyInstaller compilation SUCCESSFUL.
echo [+] Output is in service_watchdog.dist\
pause
