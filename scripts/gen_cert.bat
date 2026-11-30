@echo off
chcp 65001 >nul
REM ==========================================
REM Tạo chứng chỉ TLS tự ký (HTTPS) + in SHA-256 để agent chốt chứng chỉ.
REM   scripts\gen_cert.bat                    (localhost + IP LAN tự dò)
REM   scripts\gen_cert.bat --host 192.168.1.10
REM ==========================================
call conda activate computer_network 2>nul
cd /d "%~dp0.."
python scripts\gen_cert.py %*
pause
