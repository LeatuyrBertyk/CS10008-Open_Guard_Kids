@echo off
chcp 65001 >nul
REM ==========================================
REM Cài đặt OGK Agent như Windows Service (chạy với quyền Administrator)
REM ==========================================
REM - Thư mục dữ liệu C:\ProgramData\OGK: ACL chỉ SYSTEM/Administrators đọc-ghi
REM   (credentials.bin, cache, luật đã ký). Người dùng thường chỉ ĐỌC được
REM   local_token.txt để biểu tượng khay nói chuyện với service.
REM - Service hiện công khai trong services.msc (KHÔNG ẩn — spec F5).
REM - Biểu tượng khay tự chạy khi đăng nhập (HKLM\...\Run). Nếu khay không
REM   hiện được trong 3 phút, service tự dừng và báo phụ huynh.
REM ==========================================

net session >nul 2>&1
if errorlevel 1 (
    echo [LỖI] Cần chạy với quyền Administrator ^(chuột phải ^> Run as administrator^)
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
set "ROOT=%CD%"
set "DATA=%ProgramData%\OGK"
for /f "delims=" %%P in ('python -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%P"

echo [1/7] Dừng service cũ nếu đang chạy...
sc stop OGKAgent >nul 2>&1

echo [2/7] Tạo thư mục dữ liệu %DATA% ...
if not exist "%DATA%" mkdir "%DATA%"
REM Chuyển dữ liệu ghép đôi từ chế độ dev (nếu có)
for %%F in (config.json credentials.bin local_cache.db) do (
    if exist "agent\%%F" if not exist "%DATA%\%%F" copy /y "agent\%%F" "%DATA%\%%F" >nul
)
REM Token cục bộ cho Tray (tạo trước để đặt quyền đọc cho Users)
if not exist "%DATA%\local_token.txt" (
    python -c "import secrets;open(r'%DATA%\local_token.txt','w').write(secrets.token_urlsafe(32))"
)

echo [3/7] Đặt quyền truy cập (ACL)...
icacls "%DATA%" /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(RX)" >nul
icacls "%DATA%\local_token.txt" /grant "*S-1-5-32-545:R" >nul
if errorlevel 1 echo [CẢNH BÁO] Không đặt được ACL — kiểm tra: icacls "%DATA%"
REM Mã nguồn agent được service chạy dưới quyền SYSTEM: tài khoản thường (của trẻ)
REM chỉ được ĐỌC/CHẠY, không được sửa (nếu không, sửa mã = vô hiệu hóa agent).
REM Người cài (phụ huynh) giữ toàn quyền để còn cập nhật mã.
icacls "%ROOT%" /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "%USERDOMAIN%\%USERNAME%:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX" /T /Q >nul
if errorlevel 1 echo [CẢNH BÁO] Không khóa được quyền ghi thư mục mã nguồn %ROOT%
echo     Lưu ý: cài Python/conda và thư mục mã bằng TÀI KHOẢN PHỤ HUYNH (con không ghi được vào đó).

echo [4/7] Biến môi trường OGK_AGENT_DATA_DIR=%DATA% (toàn máy)...
setx /M OGK_AGENT_DATA_DIR "%DATA%" >nul

echo [5/7] Cài service OGKAgent (LocalSystem, tự khởi động, tự restart khi lỗi)...
python -m agent.service --startup auto install
if errorlevel 1 (
    echo [LỖI] Cài đặt thất bại ^(cần pywin32: pip install pywin32^)
    pause
    exit /b 1
)
reg add "HKLM\SYSTEM\CurrentControlSet\Services\OGKAgent" /v Environment /t REG_MULTI_SZ /d "OGK_AGENT_DATA_DIR=%DATA%" /f >nul
sc failure OGKAgent reset= 60 actions= restart/5000/restart/10000/restart/30000 >nul
sc failureflag OGKAgent 1 >nul

echo [6/7] Biểu tượng khay tự chạy khi đăng nhập (mọi người dùng)...
REM -I (chế độ cô lập): bỏ qua PYTHONPATH/PYTHONSTARTUP của người dùng. Service chỉ
REM nhận báo cáo hoạt động từ khay chạy ĐÚNG dòng lệnh này (agent/tray_identity.py).
reg add "HKLM\Software\Microsoft\Windows\CurrentVersion\Run" /v OGKTray /t REG_SZ /d "\"%PYW%\" -I \"%ROOT%\agent\main.py\" --tray" /f >nul

echo [7/7] Khởi động service + biểu tượng khay...
sc start OGKAgent
start "" "%PYW%" -I "%ROOT%\agent\main.py" --tray

echo.
echo ============================================================
echo  HOÀN TẤT. Service: OGKAgent (xem trong services.msc)
echo  Dữ liệu: %DATA%
echo  Nếu máy chưa ghép đôi:  python -m agent.enroll --code ^<MÃ^>
echo  Bật lọc DNS (chặn web):  scripts\set_dns.bat on
echo  Gỡ bỏ:                   scripts\uninstall_service.bat
echo ============================================================
pause
