# ============================================================
# OGK - build bo cai (danh cho nhom phat trien)
#
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1                 # ca hai
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target child   # may cua tre
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target parent  # may bo me
#   ... -Python C:\...\python.exe   ... -SkipInstaller
#
# Ket qua:
#   dist\OGK\                           OGK.exe + OGK-GhepDoi.exe (may cua tre, onedir)
#   dist\OGK-Setup-<ver>.exe            bo cai may cua tre
#   dist\OGK-PhuHuynh\                  OGK-PhuHuynh.exe (may chu + khay cua bo me, onedir)
#   dist\OGK-PhuHuynh-Setup-<ver>.exe   bo cai may bo me
#
# Can: conda env computer_network (pywin32, pystray, pillow, dnslib, psutil, fastapi, uvicorn...),
#      PyInstaller (script tu cai neu thieu), Inno Setup 6.3+ (winget install JRSoftware.InnoSetup).
# Script KHONG cai OGK len may nay; chi build.
# ============================================================
param(
    [string]$Python = "",
    [ValidateSet("all", "child", "parent")]
    [string]$Target = "all",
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
Write-Host "Phien ban: $Version  |  Target: $Target"

# ---- 2. Tai nguyen (bieu tuong, dieu kien su dung, *.iss co BOM) ----
& $Python packaging\prepare_build.py
if ($LASTEXITCODE -ne 0) { throw "prepare_build.py loi" }
$Pack = "$Root\build\packaging"

# ---- Inno Setup ----
$Iscc = $null
if (-not $SkipInstaller) {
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
        Write-Warning "Chua co Inno Setup 6. Cai: winget install JRSoftware.InnoSetup (hoac tai tu jrsoftware.org). Chi tao ban chay duoc trong dist\."
    }
}

function Invoke-SelfTest([string]$Exe, [string]$Report, [string]$EnvName) {
    # Thu muc du lieu tam -> khong tao du lieu that (ProgramData\OGK / LOCALAPPDATA\OGK-PhuHuynh)
    Set-Item "Env:\$EnvName" "$Root\build\selftest-data"
    $p = Start-Process -FilePath $Exe -ArgumentList "--selftest", "`"$Report`"" -Wait -PassThru
    Remove-Item "Env:\$EnvName"
    Get-Content $Report -Encoding UTF8
    if ($p.ExitCode -ne 0) { throw "Tu kiem tra ban build THAT BAI (xem $Report)" }
}

$Built = @()

# ---- 3a. May cua tre ----
if ($Target -in @("all", "child")) {
    & $Python -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller packaging\ogk.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller loi (OGK)" }
    Invoke-SelfTest "$Root\dist\OGK\OGK.exe" "$Root\build\selftest.txt" "OGK_AGENT_DATA_DIR"
    if ($Iscc) {
        & $Iscc /Qp "/DAppVersion=$Version" "/DSrcDir=$Root\dist\OGK" "/DOutDir=$Root\dist" `
            "/DIconFile=$Pack\ogk.ico" "/DLicenseFile=$Pack\DIEU_KHOAN.txt" "$Pack\ogk.iss"
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup loi (OGK)" }
        $Built += "$Root\dist\OGK-Setup-$Version.exe"
    }
}

# ---- 3b. May bo me ----
if ($Target -in @("all", "parent")) {
    & $Python -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller-parent packaging\ogk_parent.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller loi (OGK-PhuHuynh)" }
    Invoke-SelfTest "$Root\dist\OGK-PhuHuynh\OGK-PhuHuynh.exe" "$Root\build\selftest-parent.txt" "OGK_PARENT_DATA_DIR"
    if ($Iscc) {
        & $Iscc /Qp "/DAppVersion=$Version" "/DSrcDir=$Root\dist\OGK-PhuHuynh" "/DOutDir=$Root\dist" `
            "/DIconFile=$Pack\ogk_parent.ico" "$Pack\ogk_parent.iss"
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup loi (OGK-PhuHuynh)" }
        $Built += "$Root\dist\OGK-PhuHuynh-Setup-$Version.exe"
    }
}

Write-Host ""
foreach ($s in $Built) {
    Write-Host "XONG: $s  ($([math]::Round((Get-Item $s).Length / 1MB, 1)) MB)"
}
if ($Target -in @("all", "child")) {
    Write-Host "OGK-Setup: kiem tra tren may ao / may thu - KHONG cai len may dang dung de code (bo cai doi DNS, cai service)."
}
if ($Target -in @("all", "parent")) {
    Write-Host "OGK-PhuHuynh-Setup: cai tren may cua bo me (can quyen admin de mo cong 8000 tren tuong lua). Tat server dev o cong 8000 truoc."
}
