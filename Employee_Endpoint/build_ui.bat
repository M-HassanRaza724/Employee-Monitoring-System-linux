@echo off
:: ============================================================
:: build_ui.bat — PyInstaller standalone compilation for notifier_ui.py
:: Output: notifier_ui.dist\notifier_ui.exe
:: ============================================================

echo [*] Starting PyInstaller compilation for notifier_ui.py ...

.\venv\Scripts\pyinstaller.exe ^
    --noconfirm ^
    --onedir ^
    --windowed ^
    --icon=omniguard.ico ^
    --add-data="omniguard.ico;." ^
    --name="notifier_ui" ^
    notifier_ui.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] PyInstaller compilation FAILED with exit code %ERRORLEVEL%.
    exit /b %ERRORLEVEL%
)

echo [OK] Compilation succeeded.
echo [*] Verifying output binary ...

if exist "dist\notifier_ui\notifier_ui.exe" (
    echo [OK] Target confirmed: dist\notifier_ui\notifier_ui.exe
) else (
    echo [ERROR] Binary NOT found at expected path: dist\notifier_ui\notifier_ui.exe
    exit /b 1
)

echo [DONE] Build complete.
