# ============================================================
# OGK - build bo cai cho may cua tre (danh cho nhom phat trien)
#
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Python C:\...\python.exe
#
# Ket qua:
#   dist\OGK\                    OGK.exe + OGK-GhepDoi.exe (PyInstaller, onedir)
#   dist\OGK-Setup-<ver>.exe     bo cai (neu co Inno Setup 6.3+)
#
# Can: conda env computer_network (pywin32, pystray, pillow, dnslib, psutil...),
#      PyInstaller (script tu cai neu thieu), Inno Setup 6.3+ (winget install JRSoftware.InnoSetup).
# Script KHONG cai OGK len may nay; chi build.
# ============================================================
param(
    [string]$Python = "",
    [switch]$SkipInstaller
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# ---- 1. Python cua env computer_network ----
if (-not $Python) {
    if ($env:CONDA_PREFIX -and (Test-Path "$env:CONDA_PREFIX\python.exe")) {
        $Python = "$env:CONDA_PREFIX\python.exe"
    } else {
        $Python = "$env:USERPROFILE\miniconda3\envs\computer_network\python.exe"
    }
}
if (-not (Test-Path $Python)) { throw "Khong thay python: $Python (dung -Python <duong dan>)" }
$EnvDir = Split-Path -Parent $Python
# DLL (Tcl/Tk, OpenSSL, sqlite...) phai lay tu CHINH env nay, khong lay tu Miniconda base tren PATH
$env:PATH = "$EnvDir\Library\bin;$EnvDir;$EnvDir\Scripts;$env:PATH"
$env:PYTHONIOENCODING = "utf-8"
Write-Host "Python: $Python"

& $Python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Cai PyInstaller..."
    & $Python -m pip install "pyinstaller>=6.21"
    if ($LASTEXITCODE -ne 0) { throw "Khong cai duoc PyInstaller" }
}
$Version = (& $Python -c "from shared.version import VERSION; print(VERSION)").Trim()
Write-Host "Phien ban: $Version"

# ---- 2. Tai nguyen (bieu tuong, dieu kien su dung, ogk.iss co BOM) ----
& $Python packaging\prepare_build.py
if ($LASTEXITCODE -ne 0) { throw "prepare_build.py loi" }

# ---- 3. PyInstaller ----
& $Python -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller packaging\ogk.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller loi" }

# ---- 4. Tu kiem tra ban build (thu muc du lieu tam -> khong tao C:\ProgramData\OGK) ----
$Report = "$Root\build\selftest.txt"
$env:OGK_AGENT_DATA_DIR = "$Root\build\selftest-data"
$p = Start-Process -FilePath "$Root\dist\OGK\OGK.exe" -ArgumentList "--selftest", "`"$Report`"" -Wait -PassThru
Remove-Item Env:\OGK_AGENT_DATA_DIR
Get-Content $Report -Encoding UTF8
if ($p.ExitCode -ne 0) { throw "Tu kiem tra ban build THAT BAI (xem $Report)" }

# ---- 5. Inno Setup ----
if ($SkipInstaller) { Write-Host "Bo qua buoc tao bo cai (-SkipInstaller)."; exit 0 }
$candidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
$Iscc = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $Iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $Iscc = $cmd.Source }
}
if (-not $Iscc) {
    Write-Warning "Chua co Inno Setup 6. Cai: winget install JRSoftware.InnoSetup  (hoac tai tu jrsoftware.org), roi chay lai."
    Write-Host "Da co ban chay duoc trong dist\OGK (chua dong goi thanh Setup.exe)."
    exit 0
}
$Pack = "$Root\build\packaging"
& $Iscc /Qp "/DAppVersion=$Version" "/DSrcDir=$Root\dist\OGK" "/DOutDir=$Root\dist" `
    "/DIconFile=$Pack\ogk.ico" "/DLicenseFile=$Pack\DIEU_KHOAN.txt" "$Pack\ogk.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup loi" }
$Setup = "$Root\dist\OGK-Setup-$Version.exe"
Write-Host ""
Write-Host "XONG: $Setup  ($([math]::Round((Get-Item $Setup).Length / 1MB, 1)) MB)"
Write-Host "Kiem tra tren may ao / may thu - KHONG cai len may dang dung de code (bo cai doi DNS, cai service)."
