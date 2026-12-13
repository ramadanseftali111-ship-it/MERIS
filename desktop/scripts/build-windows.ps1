# Builds the Windows installer: RAMADAN JARVIS_<version>_x64-setup.exe
# Requirements on the build PC: Node 22 + Corepack, Python 3.11, Rust (rustup), internet for the first run.
# Usage (PowerShell, repo root):  powershell -ExecutionPolicy Bypass -File desktop\scripts\build-windows.ps1
param()
$ErrorActionPreference = "Stop"

function Clear-InstallerOutput([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Installer yolu dosya degil: $Path" }
        Remove-Item -LiteralPath $Path -Force
    }
}

function Clear-InstallerDirectory([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        if (-not (Test-Path -LiteralPath $Path -PathType Container)) { throw "NSIS cikti yolu klasor degil: $Path" }
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
}

function Get-FreshInstaller([string]$Path, [datetime]$StartedAt) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Tauri installer uretmedi: $Path" }
    $item = Get-Item -LiteralPath $Path
    if ($item.Length -le 0 -or $item.LastWriteTimeUtc -lt $StartedAt.AddSeconds(-2)) {
        throw "Installer bos veya bu build tarafindan uretilmemis: $Path"
    }
    return $item
}

if ($env:OS -ne "Windows_NT") { throw "Bu script yalnızca Windows'ta çalıştırılmalıdır." }

$Root  = (Resolve-Path "$PSScriptRoot\..\..").Path
$Desk  = Join-Path $Root "desktop"
$Build = Join-Path $Desk "build"

foreach ($tool in "python", "node", "corepack", "cargo") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Gerekli araç bulunamadı: $tool" }
}
$NodeVersion = (node --version).TrimStart("v")
$NodeMajor = [int]($NodeVersion.Split(".")[0])
if ($NodeMajor -lt 22) { throw "Node.js 22 veya üzeri gerekir; bulunan: $(node --version)" }

Write-Host "== 0/4 temizlik" -ForegroundColor Cyan
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force "$Build\core", "$Build\frontend" | Out-Null

Write-Host "== 1/4 holografik arayüz (frontend) derleniyor" -ForegroundColor Cyan
Push-Location (Join-Path $Root "frontend")
corepack prepare yarn@4.0.2 --activate; if ($LASTEXITCODE) { throw "Yarn hazırlanamadı" }
corepack yarn install --immutable; if ($LASTEXITCODE) { throw "yarn install başarısız" }
corepack yarn build; if ($LASTEXITCODE) { throw "frontend derlemesi başarısız" }
Pop-Location
Copy-Item -Recurse "$Root\frontend\dist\*" "$Build\frontend\"
if (-not (Test-Path "$Build\frontend\index.html")) { throw "frontend dist/index.html bulunamadı" }

Write-Host "== 2/4 JARVIS çekirdeği (Python) paketleniyor" -ForegroundColor Cyan
python -m venv "$Build\venv"
if ($LASTEXITCODE) { throw "Python sanal ortamı oluşturulamadı" }
& "$Build\venv\Scripts\python.exe" -m pip install --upgrade pip | Out-Null
if ($LASTEXITCODE) { throw "pip güncellenemedi" }
& "$Build\venv\Scripts\python.exe" -m pip install -r "$Desk\core\requirements-desktop.txt" "pyinstaller>=6.10,<7"
if ($LASTEXITCODE) { throw "Python bağımlılıkları kurulamadı" }
& "$Build\venv\Scripts\pyinstaller.exe" --noconfirm --distpath "$Build\pyi-dist" --workpath "$Build\pyi-work" "$Desk\core\jarvis-core.spec"
if ($LASTEXITCODE) { throw "PyInstaller başarısız" }
Copy-Item -Recurse "$Build\pyi-dist\jarvis-core\*" "$Build\core\"
if (-not (Test-Path "$Build\core\jarvis-core.exe")) { throw "PyInstaller jarvis-core.exe üretmedi" }

Write-Host "== 3/4 SQLite ve yerel dosya verisi hazır" -ForegroundColor Cyan
Write-Host "== 4/4 Windows kurulum dosyası (Tauri) oluşturuluyor" -ForegroundColor Cyan
Push-Location $Desk
corepack prepare yarn@4.0.2 --activate; if ($LASTEXITCODE) { throw "Yarn hazırlanamadı" }
corepack yarn install --immutable; if ($LASTEXITCODE) { throw "Tauri CLI kurulamadı" }
$TauriConfig = Get-Content -Raw (Join-Path $Desk "src-tauri\tauri.conf.json") | ConvertFrom-Json
$NsisDir = Join-Path $Desk "src-tauri\target\release\bundle\nsis"
$InstallerPath = Join-Path $NsisDir "$($TauriConfig.productName)_$($TauriConfig.version)_x64-setup.exe"
$BuildStartedAt = [datetime]::UtcNow
Clear-InstallerDirectory $NsisDir
corepack yarn tauri build; if ($LASTEXITCODE) { throw "Tauri derlemesi başarısız" }
Pop-Location

$Installer = Get-FreshInstaller $InstallerPath $BuildStartedAt
Write-Host "EXE: $Build\core\jarvis-core.exe" -ForegroundColor Green
Write-Host "Installer: $($Installer.FullName)" -ForegroundColor Green
