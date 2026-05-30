@echo off
:: ============================================================
:: build_watchdog.bat — Nuitka standalone compilation for service_watchdog.py
:: Output: service_watchdog.dist\service_watchdog.exe
:: ============================================================

echo [*] Starting Nuitka compilation for service_watchdog.py ...

python -m nuitka ^
    --standalone ^
    --windows-disable-console ^
    --windows-icon-from-ico=omniguard.ico ^
    --include-package=win32serviceutil ^
    --include-package=win32service ^
    --include-package=win32event ^
    --include-package=servicemanager ^
    --output-filename=service_watchdog.exe ^
    service_watchdog.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Nuitka compilation FAILED with exit code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)

echo [+] Nuitka compilation SUCCESSFUL.
echo [+] Output is in service_watchdog.dist\
pause
