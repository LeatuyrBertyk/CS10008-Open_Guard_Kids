@echo off
chcp 65001 >nul
REM ==========================================
REM OGK - Cửa sổ ghép đôi máy của trẻ (dành cho phụ huynh)
REM Thay cho dòng lệnh: python -m agent.enroll --code MÃ
REM ==========================================

call conda activate computer_network 2>nul
if errorlevel 1 (
    echo [LỖI] Không tìm thấy conda environment 'computer_network'
    pause
    exit /b 1
)

cd /d "%~dp0.."
start "" pythonw -m agent.enroll_gui
