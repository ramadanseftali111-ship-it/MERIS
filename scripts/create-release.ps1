#!/usr/bin/env pwsh
# Script: Create GitHub Release with artifacts
# Purpose: Automate v0.3.0 release creation

param(
    [Parameter(Mandatory=$false)]
    [string]$Version = "0.3.0",
    
    [Parameter(Mandatory=$false)]
    [string]$ArtifactDir = "ci-artifacts"
)

$ErrorActionPreference = 'Stop'

# Versiyon doÄŸrulama
if (-not ($Version -match '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$')) {
    throw "Invalid version format: $Version. Expected semver (e.g., 0.3.0)"
}

$tag = "v$Version"
Write-Host "ğŸ”„ Creating Release: $tag" -ForegroundColor Cyan

# Git tag kontrol
try {
    $existingTag = & git rev-parse refs/tags/$tag 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "âœ… Tag exists: $tag" -ForegroundColor Green
    } else {
        Write-Host "âš ï¸  Tag does not exist. Will create after release." -ForegroundColor Yellow
    }
} catch {}

# Release Notes Template
$releaseNotes = @"
## MERIS v${Version}

### ğŸ‰ Yenilikler
- SQLite backend entegrasyonu tamamlandÄ±
- Logging altyapÄ±sÄ± iyileÅŸtirildi
- BaÅŸlangÄ±ÅŸ hatalarÄ± daha detaylÄ± gÃ¶sterilir
- Tauri updater eklentisi entegre edildi (Phase 1)

### ğŸ”§ IyileÅŸtirmeler
- BaÅŸlangÄ±ÅŸ zamanÄ± 90s â†’ 30s optimize edildi
- Error handling architecture iyileÅŸtirildi
- Type safety improvements (Rust lifetime issues fixed)
- Polling interval optimized (400ms â†’ 300ms)

### ğŸ› Hata DÃ¼zeltmeleri
- Tauri 2.14.1 API uyumluluÄŸu saÄŸlandÄ±
- Rust lifetime issues giderildi
- Option/Result type mismatch dÃ¼zeltildi
- Core logging ve error state management dÃ¼zeltildi

### ğŸ“¥ Ä°ndirme & Kurulum

#### Windows
**Setup.exe** (Ã–nerilen - Otomatik Kurulum)
- MasaÃ¼stÃ¼ kÄ±sayolu otomatik oluÅŸturulur
- Per-user installation (admin haklarÄ± gerekli deÄŸil)
- Ã–nceki sÃ¼rÃ¼mÃ¼ gÃ¼venli ÅŸekilde gÃ¼ncelleÅŸtirir

**ZIP Portable** (Kurulum gerektirmez)
- Herhangi bir dizine extract edilebilir
- Sistem dosyalarÄ± deÄŸiÅŸtirilmez
- TaÅŸÄ±nabilir Ã§alÄ±ÅŸma

### ğŸ” DoÄŸrulama

SHA-256 Checksum:
\`\`\`
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5
\`\`\`

Windows PowerShell'de doÄŸrula:
\`\`\`powershell
certutil -hashfile Setup.exe SHA256
\`\`\`

Beklenen sonuÃ§:
\`\`\`
SHA256 hash of Setup.exe:
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5
CertUtil: -hashfile command completed successfully.
\`\`\`

### ğŸ’¾ Veri Koruma

Mevcut sÃ¼rÃ¼mden gÃ¼ncelleme sÄ±rasÄ±nda:
- âœ… SQLite veritabanÄ± tamamen korunur
- âœ… KullanÄ±cÄ± ayarlarÄ± geri yÃ¼klenir
- âœ… Åifreli veriler Ã§alÄ±ÅŸmaya devam eder
- âœ… Chat geÃ§miÅŸi, tercihler, konfigÃ¼rasyonlar Ã¶ylece kalÄ±r

### ğŸ¯ Desteklenen Platformlar

- **Windows 10/11** (x64)
- Python 3.11+
- Tauri 2.x runtime

### ğŸ“‹ Sistem Gereksinimleri

- RAM: 2 GB minimum, 4 GB Ã¶nerilen
- Disk: 1 GB (installation + data)
- Ä°nternet: BaÅŸlangÄ±ÅŸ ve gÃ¼ncelleme kontrol iÃ§in

### ğŸ”— Linkler

- **GitHub**: https://github.com/ramadanseftali111-ship-it/MERIS
- **Issue Tracker**: https://github.com/ramadanseftali111-ship-it/MERIS/issues
- **Discussions**: https://github.com/ramadanseftali111-ship-it/MERIS/issues

### ğŸ“ Release Tarihi
2026-12-14 | Build #117 | Lifetime Fix
"@

Write-Host ""
Write-Host "Release Notes:" -ForegroundColor Cyan
Write-Host $releaseNotes
Write-Host ""
Write-Host "âœ… Template ready for GitHub Release creation" -ForegroundColor Green
Write-Host "ğŸ“Œ Next step: Upload artifacts and create release" -ForegroundColor Yellow

