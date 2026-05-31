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
    service_watchdog.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] PyInstaller compilation FAILED with exit code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo [+] PyInstaller compilation SUCCESSFUL.
echo [+] Output is in dist\service_watchdog\
