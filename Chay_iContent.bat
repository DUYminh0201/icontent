@echo off
chcp 65001 >nul
title iContent Studio (Chạy trực tiếp từ mã nguồn)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

echo ===================================================================
echo   Đang khởi động iContent Studio trực tiếp từ mã nguồn...
echo   Địa chỉ web: http://127.0.0.1:8765
echo ===================================================================
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m icontent ui %*
) else if exist "runtime\python.exe" (
    "runtime\python.exe" -m icontent ui %*
) else (
    python -m icontent ui %*
)

if errorlevel 1 (
    echo.
    echo ===================================================================
    echo   [LỖI] Ứng dụng đã dừng với mã lỗi %errorlevel%.
    echo   Xem thông báo lỗi phía trên để biết chi tiết.
    echo ===================================================================
    pause
)
