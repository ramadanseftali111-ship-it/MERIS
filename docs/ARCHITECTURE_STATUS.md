# Mimari Durum Raporu — Düzeltilmiş

- **Tarih:** 2026-12-14
- **İnceleme tabanı:** `main@a4a48c3`
- **Durum:** Bilgilendirme. Yeni geliştirme aşaması başlatılmadı.
- **Kapsam:** Yalnızca daha önce üretilen belgelerdeki yanlış mimari kararların
  düzeltilmesi. Üretim kodu, workflow dosyaları ve veritabanı değiştirilmedi;
  commit veya push yapılmadı.

---

## 1. Sahip tarafından verilen mimari kararlar

Aşağıdaki maddeler proje sahibinin kararlarıdır ve bu belgedeki diğer tüm
ifadelerin üzerindedir:

1. **RAMADAN J.A.R.V.I.S. bağımsız çalışan bir Windows masaüstü
   uygulamasıdır.**
2. **Web-first ve web GA kapsam dışıdır.** Web yayını bir teslimat hedefi veya
   ön koşul değildir.
3. **PostgreSQL geçişi yapılmayacaktır.** Veri katmanı yerel **SQLite** olarak
   kalır.
4. **65 veya 66 modül hedefi yoktur.** Modül sayısı bir mimari şart, hedef veya
   değişiklik kapısı değildir.
5. **Tauri ve Electron arasında karar verilmemiştir.** Bu belge yalnızca iki
   yığının mevcut durumunu raporlar; hiçbirini ürün kabuğu olarak seçmez.
6. **Mevcut Windows EXE/Setup hedefi korunur.**

> Bu kararlar, Aşama 1'de üretilen web-first ADR'sini (`docs/ADR-010-web-first.md`,
> artık kaldırıldı) ve modül-koruma taban çizgisini geçersiz kılar. Modül
> envanteri artık yalnızca bilgilendirme amaçlıdır.

---

## 2. Mevcut uygulama durumu

Ürün, bağımsız çalışan bir Windows masaüstü uygulamasıdır. Depoda bu ürün
için iki ayrı kabuk yığını bulunmaktadır; hangisinin desteklenen ürün kabuğu
olacağı **açıktır**.

| Alan | Tauri 2 yığını | Electron yığını |
|---|---|---|
| Sürüm | `0.3.0` (`desktop/src-tauri/tauri.conf.json`) | `1.0.1` (`desktop/electron/package.json:4`) |
| Çalışma modeli | Yerel `jarvis-core` + SQLite, `127.0.0.1` (`desktop/core/jarvis_core.py:165-171`) | İnce istemci; uzak sunucuya bağlanır (`desktop/electron/main.js:47`) |
| Varsayılan sunucu | Yerel çekirdek | Emergent preview adresi (`desktop/electron/package.json:11`) |
| Veri | `%LOCALAPPDATA%\com.ramadan.jarvis\db\jarvis.sqlite3` | Sunucu tarafı veri; yerelde yalnızca yapılandırma/oturum |
| Build | `desktop/scripts/build-windows.ps1`, NSIS | `desktop/electron/scripts/build-win.sh`, CI'da build yok |
| CI | `.github/workflows/desktop-windows.yml` | Elektron installer için workflow yok |
| Yayın artefaktı | GitHub release `sqlite-v0.3.0-build.78` → `RAMADAN.JARVIS_0.3.0_x64-setup.exe` | `desktop/electron/releases/1.0.0` ve `1.0.1` depoda; GitHub release asset'i değil |

**Durum gözlemleri (karar değil):**

- Electron yığınının mevcut uzak sunucu modeli, tek başına yerel SQLite şartını
  karşılamaz. Bu bir uyum boşluğu kaydıdır; kabuk seçimi değildir.
- `desktop-v1.0.6` ve `desktop-v1.0.7` release etiketleri Tauri installer'ını
  taşır; sürüm adları ile artefakt aynı ürünü tarif etmez.
- `backend/routers/desktop_release.py:24-25` Electron manifestini tüm
  istemcilere sunar; Tauri çekirdeği de aynı endpoint'i çalıştırır.
- `memory/SPEC.md` Electron'u "shipped" olarak anlatırken en yeni release
  artefaktı Tauri installer'ıdır. Çelişki kaydedilmiştir, çözülmemiştir.

Ayrıntılı bilgi: `docs/adr/0001-desktop-shell-status.md`.

---

## 3. Modül envanteri — hedef değil, gözlem

`backend/lib`, `backend/lib/hub`, `backend/routers` ve `backend/models`
altında `main@a4a48c3` itibarıyla **66 dosya** gözlenmiştir:

| Katman | Gözlenen dosya |
|---|---:|
| `backend/lib/*.py` | 28 |
| `backend/lib/hub/*.py` | 7 |
| `backend/routers/*.py` | 23 |
| `backend/models/*.py` | 8 |
| **Toplam** | **66** |

Bu sayı bir hedef, kota veya mimari gereklilik değildir. Hiçbir modül
silinmedi veya yeniden adlandırılmadı. Envanter yalnızca gezinme ve test
kapsamı incelemesi için tutulur:

- `scripts/inventory_modules.py` — salt-okunur AST taraması; `--write` ile
  anlık görüntü üretir.
- `docs/modules.json` — makine-okunur gözlem.
- `docs/MODULES.md` — insan-okunur tablo.

Aşama 1'de eklenen `backend/tests/test_module_inventory.py` (modül sayısını ve
public sembolleri koruma kapısı) **kaldırılmıştır**; modül sayısı artık bir
değişiklik şartı değildir.

---

## 4. CI durumu

İki workflow kırmızıdır. Kök nedenler kayıtlıdır; düzeltme uygulanmamıştır.

| Workflow | HEAD | Başarısız adım | Kök neden |
|---|---|---|---|
| Windows SQLite Smoke Test (`49095900189`) | `a4a48c3` | `5 — Run SQLite runtime and schema unittest suites` | Workflow bağımlılık kurmuyor; test deseni FastAPI kullanan `test_sqlite_security_integration.py` dosyasını da seçiyor. |
| Windows masaüstü kurulum dosyası (`49095965293`) | `a4a48c3` | `10 — Build installer` | `desktop/core/requirements-desktop.txt:2` içindeki `emergentintegrations==0.2.2` public PyPI'da yok; `desktop/scripts/build-windows.ps1:61-62` burada duruyor. |

Kanıt ve düzeltme seçenekleri: `docs/audit/CI_FAILURE_2026-12-13.md`.
Düzeltmeler proje sahibinin onayını bekler.

---

## 5. Düzeltilen belgeler

| Belge | Yapılan düzeltme |
|---|---|
| `docs/ADR-010-web-first.md` | **Kaldırıldı.** Web-first/web GA kapsam dışıdır. |
| `backend/tests/test_module_inventory.py` | **Kaldırıldı.** Modül sayısı koruma kapısı değildir. |
| `scripts/inventory_modules.py` | Modül-koruma/`--check` mantığı çıkarıldı; yalnızca bilgilendirme amaçlı `--write` kaldı. |
| `docs/MODULES.md` | "Koruma taban çizgisi" ve 65/66 tartışması kaldırıldı; gözlem dili kullanıldı. |
| `docs/modules.json` | `expected_module_count` ve koruma notu kaldırıldı; betikle yeniden üretildi. |
| `docs/FEATURE_MODULE_MATRIX.md` | "Koruma sözleşmesi" ve modül sayısı şartı kaldırıldı; bilgilendirme matrisi yapıldı. |
| `docs/adr/0001-desktop-shell-status.md` | Ürün bağlamı eklendi; web-first/Stage 2 ifadeleri çıkarıldı; kabuk kararı açık bırakıldı. |
| `docs/audit/CI_FAILURE_2026-12-13.md` | Değişen dosya listesi ve "Stage 2" ifadesi düzeltildi. |

---

## 6. Açık kararlar (onay bekliyor)

1. **Smoke testi düzeltmesi:** test seçimini iki SQLite unit dosyasıyla
   sınırlamak veya bağımlılık kuran ayrı bir iş eklemek.
2. **`emergentintegrations` bağımlılığı:** private index mi, isteğe bağlı
   bağımlılık mı, doğrudan sağlayıcı çağrısı mı?
3. **Masaüstü kabuğu:** Tauri mi, Electron mu? Bu belge karar vermez.

Bu kararlar onaylanmadan yeni geliştirme aşamasına geçilmeyecektir.

---

## 7. Değişmeyenler

- Üretim kodu (backend, frontend, desktop) değişmedi.
- `.github/workflows/*` değişmedi.
- `desktop/scripts/build-windows.ps1`, `desktop/core/jarvis-core.spec` ve
  `desktop/core/requirements-desktop.txt` değişmedi.
- Proje veritabanına dokunulmadı.
- Commit veya push yapılmadı.
- Windows EXE/Setup hedefi korunur.
