@echo off
echo [*] Copying React Build (dist) to Backend folder...

if exist "frontend" rmdir /s /q "frontend"
mkdir "frontend"

xcopy /E /I /Y "..\Admin_Frontend\dist\*" "frontend\"

echo.
echo [*] Starting Nuitka compilation for Admin Server ...

:: Remove old build if exists
if exist "main.dist" rmdir /s /q "main.dist"
if exist "main.build" rmdir /s /q "main.build"

nuitka --standalone ^
--include-data-dir="frontend=frontend" ^
--include-data-file="config.ini=config.ini" ^
--output-filename=OmniGuard_Server.exe ^
main.py

if %ERRORLEVEL% neq 0 (
    echo [ERROR] Nuitka compilation FAILED with exit code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo [+] Nuitka compilation SUCCESSFUL.
echo [+] Output is in main.dist\
echo [+] To deploy, rename main.dist to "OmniGuard_Admin" and distribute it!
pause
