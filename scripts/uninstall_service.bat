@echo off
chcp 65001 >nul
REM ==========================================
REM Gỡ bỏ OGK Agent (service + khay + DNS). Gỡ được hoàn toàn — không có
REM cơ chế chống gỡ (spec: cấm kỹ thuật chống gỡ kiểu mã độc).
REM ==========================================

net session >nul 2>&1
if errorlevel 1 (
    echo [LỖI] Cần quyền Administrator
    pause
    exit /b 1
)

call conda activate computer_network 2>nul
cd /d "%~dp0.."

echo Trả DNS về tự động (DHCP)...
call "%~dp0set_dns.bat" off nopause

echo Dừng và gỡ service...
python -m agent.service stop
python -m agent.service remove
taskkill /f /fi "WINDOWTITLE eq OGK*" >nul 2>&1
reg delete "HKLM\Software\Microsoft\Windows\CurrentVersion\Run" /v OGKTray /f >nul 2>&1
reg delete "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v OGK_AGENT_DATA_DIR /f >nul 2>&1
REM Trả quyền thư mục mã nguồn về mặc định (install_service.bat đã khóa quyền ghi)
icacls "%CD%" /reset /T /Q >nul 2>&1

set /p WIPE="Xóa luôn dữ liệu trong %ProgramData%\OGK? (y/N): "
if /i "%WIPE%"=="y" rmdir /s /q "%ProgramData%\OGK"

echo.
echo Đã gỡ xong. Nhớ gỡ thiết bị trên dashboard để thu hồi token.
pause
