# MERIS

Windows masaüstü yapay zeka asistanı. Tauri 2 kabuğu + yerel FastAPI/SQLite çekirdeği; veriler cihazda kalır.

## Veri Konumu

- Uygulama verileri: `%LOCALAPPDATA%\com.ramadan.jarvis`
- Kurulum: `%LOCALAPPDATA%\MERIS`

## Geliştirme

- Backend: `backend/` (FastAPI + SQLite)
- Arayüz: `frontend/` (React + Vite)
- Masaüstü kabuğu: `desktop/` (Tauri 2 + PyInstaller çekirdeği)
- Windows derlemesi: `desktop/scripts/build-windows.ps1`

## Otomatik Güncelleme

Uygulama, imzalı güncelleme paketlerini GitHub Releases üzerinden denetler (`plugins.updater` → `latest.json`).

## İndir

MERIS için resmi indirme merkezi: [MERIS Releases](https://github.com/ramadanseftali111-ship-it/MERIS/releases/latest)

<p>
  <a href="https://github.com/ramadanseftali111-ship-it/MERIS/releases/latest/download/MERIS-Windows-x64-Setup.exe">
    <img src="docs/assets/download/windows.svg" alt="Windows x64 - İndir" width="320" />
  </a>
</p>

<p>
  <img src="docs/assets/download/macos-apple-silicon.svg" alt="macOS Apple Silicon - Yakında" width="320" />
</p>

<p>
  <img src="docs/assets/download/macos-intel.svg" alt="macOS Intel - Yakında" width="320" />
</p>

<p>
  <img src="docs/assets/download/linux-deb.svg" alt="Debian (.deb) - Yakında" width="320" />
</p>

<p>
  <img src="docs/assets/download/linux-appimage.svg" alt="Linux AppImage - Yakında" width="320" />
</p>

> Windows dışındaki platformlar için gerçek kurulum dosyaları yayınlandığında bu butonlar aktif edilecektir. Sahte indirme bağlantısı kullanılmaz.

- Sürüm notları ve tüm dosyalar: [MERIS Releases](https://github.com/ramadanseftali111-ship-it/MERIS/releases)
- Windows güncelleme/kurulum dosyası (sabit adres): `MERIS-Windows-x64-Setup.exe`
- Doğrulama: yayınlanan `SHA256SUMS.txt` ve `.sig` dosyaları
