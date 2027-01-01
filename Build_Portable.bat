@echo off
setlocal enabledelayedexpansion
echo ============================================================
echo   Metadata Cleaner - Windows x64 Portable Builder
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build_portable.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Portable build failed. Check messages above.
    exit /b 1
)

echo.
echo [OK] Build, smoke test, and ZIP packaging completed.
echo Output located in: %~dp0release\
pause
