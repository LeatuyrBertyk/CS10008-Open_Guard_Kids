@echo off
chcp 65001 >nul
REM ==========================================
REM Bật / tắt lọc DNS của OGK trên mọi card mạng đang kết nối.
REM   scripts\set_dns.bat on    -> DNS = 127.0.0.1 (DNS proxy của agent)
REM   scripts\set_dns.bat off   -> trả về DNS tự động (DHCP)
REM
REM Trước khi đổi, agent tự đọc DNS gốc của hệ thống làm upstream
REM (KHÔNG chuyển truy vấn tới dịch vụ bên thứ ba).
REM ==========================================

net session >nul 2>&1
if errorlevel 1 (
    echo [LỖI] Cần quyền Administrator
    if /i not "%2"=="nopause" pause
    exit /b 1
)

set "MODE=%1"
if "%MODE%"=="" set "MODE=on"

if /i "%MODE%"=="on" (
    REM Lưu DNS gốc để agent dùng làm upstream
    powershell -NoProfile -Command "$s=(Get-DnsClientServerAddress -AddressFamily IPv4 | ?{ $_.ServerAddresses -and $_.ServerAddresses[0] -ne '127.0.0.1' } | select -First 1).ServerAddresses; if($s){ [Environment]::SetEnvironmentVariable('OGK_DNS_UPSTREAM',$s[0],'Machine'); 'Upstream: '+$s[0] }"
    powershell -NoProfile -Command "Get-NetAdapter | ?{ $_.Status -eq 'Up' } | %%{ Set-DnsClientServerAddress -InterfaceIndex $_.ifIndex -ServerAddresses ('127.0.0.1','::1'); 'DNS -> 127.0.0.1 : '+$_.Name }"
) else (
    powershell -NoProfile -Command "Get-NetAdapter | ?{ $_.Status -eq 'Up' } | %%{ Set-DnsClientServerAddress -InterfaceIndex $_.ifIndex -ResetServerAddresses; 'DNS -> DHCP : '+$_.Name }"
)
ipconfig /flushdns >nul
echo Xong.
if /i not "%2"=="nopause" pause
