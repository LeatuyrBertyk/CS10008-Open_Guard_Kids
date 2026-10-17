@echo off
REM ==========================================
REM Cài đặt OGK Agent như Windows Service
REM ==========================================
REM Yêu cầu: chạy với quyền Administrator
REM ==========================================
REM Yêu cầu 2.2: Service chạy LocalSystem + Service Recovery Options
REM ==========================================

echo ============================================================
echo  Cài đặt OGK Agent như Windows Service
echo ============================================================
echo.

net session >nul 2>&1
if errorlevel 1 (
    echo [LỖI] Script này cần chạy với quyền Administrator
    echo        Click phải vào file ^> Run as administrator
    pause
    exit /b 1
)

call conda activate computer_network 2>nul
if errorlevel 1 (
    echo [LỖI] Không tìm thấy conda environment 'computer_network'
    pause
    exit /b 1
)

cd /d "%~dp0.."

echo [1/5] Dừng service nếu đang chạy...
sc stop OGKAgent >nul 2>&1

echo [2/5] Cài đặt service (LocalSystem)...
python -m agent.service install
if errorlevel 1 (
    echo [LỖI] Cài đặt thất bại
    pause
    exit /b 1
)

echo [3/5] Đặt service chạy với quyền LocalSystem...
sc config OGKAgent obj= "LocalSystem" password= ""
if errorlevel 1 (
    echo [CẢNH BÁO] Không đặt được LocalSystem. Có thể service vẫn OK.
)

echo [4/5] Cấu hình Service Recovery Options (tự restart khi crash)...
REM Yêu cầu 2.2: "khởi động lại bằng Service Recovery Options của SCM"
REM actions: restart=1, run command=2
sc failure OGKAgent reset= 60 actions= restart/5000/restart/10000/restart/30000
if errorlevel 1 (
    echo [CẢNH BÁO] Không set được Service Recovery. Thử: sc failure OGKAgent ...
)

echo [5/5] Khởi động service...
sc start OGKAgent
if errorlevel 1 (
    echo [CẢNH BÁO] Service chưa start được. Thử: sc start OGKAgent
)

echo.
echo ============================================================
echo  HOÀN TẤT
echo ============================================================
echo  Service đã được cài. Xem trong Services (services.msc)
echo  Tên service: OGKAgent
echo  Quyền: LocalSystem
echo  Recovery: Tự restart sau 5s/10s/30s nếu crash
echo.
echo  Để gỡ bỏ: chạy scripts\uninstall_service.bat
echo ============================================================
pause
