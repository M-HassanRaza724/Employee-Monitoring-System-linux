@echo off
:: ============================================================
:: build_ui.bat — Nuitka standalone compilation for notifier_ui.py
:: Output: notifier_ui.dist\notifier_ui.exe
:: ============================================================

echo [*] Starting Nuitka compilation for notifier_ui.py ...

python -m nuitka ^
    --standalone ^
    --windows-disable-console ^
    --windows-icon-from-ico=omniguard.ico ^
    --include-data-files=omniguard.ico=omniguard.ico ^
    --include-package=pystray ^
    --include-package=PIL ^
    --output-filename=notifier_ui.exe ^
    notifier_ui.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Nuitka compilation FAILED with exit code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo [OK] Compilation succeeded.
echo [*] Verifying output binary ...

if exist "notifier_ui.dist\notifier_ui.exe" (
    echo [OK] Target confirmed: notifier_ui.dist\notifier_ui.exe
) else (
    echo [ERROR] Binary NOT found at expected path: notifier_ui.dist\notifier_ui.exe
    exit /b 1
)

echo [DONE] Build complete.
