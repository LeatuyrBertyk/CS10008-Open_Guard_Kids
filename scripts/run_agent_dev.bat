@echo off
chcp 65001 >nul
REM ==========================================
REM OGK Agent - chế độ dev (lõi + biểu tượng khay trong 1 tiến trình)
REM ==========================================

echo ============================================================
echo  OGK Parental Control - Agent (DEV mode)
echo ============================================================
echo.

call conda activate computer_network 2>nul
if errorlevel 1 (
    echo [LỖI] Không tìm thấy conda environment 'computer_network'
    pause
    exit /b 1
)

cd /d "%~dp0.."

REM Đã ghép đôi = có credentials.bin (token lưu DPAPI)
if exist "agent\credentials.bin" goto run
echo [INFO] Máy chưa được ghép đôi. Tạo mã trên dashboard (trang của trẻ).
set "code="
set /p "code=Nhập mã ghép đôi (Enter để thoát): "
if "%code%"=="" exit /b 1
python -m agent.enroll --code %code%
if errorlevel 1 (
    pause
    exit /b 1
)

:run
python -m agent.main --dev
pause
