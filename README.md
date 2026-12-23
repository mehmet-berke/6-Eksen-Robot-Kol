# 6 Eksen Robot Kol

Sıfırdan tasarlanan, 3D baskı masaüstü robot kol: mekanik, elektronik, ESP32 firmware ve Windows kontrol yazılımı.

> **Durum:** Prototip 1 (J1–J3); bilek modülü (J4–J6) yazılımda hazır. Yazılım ve elektronik tasarımı hazır, **gerçek donanımda henüz denenmedi**.

| Bölüm | Sürüm / durum |
|---|---|
| Windows HMI | v1.20.0: kaldığı yerden devam, I/O kartı, Operatör/Mühendis rolü, manuelde uç ≤250 mm/s, Olaylar süzgeci ve CSV, ayar yedeği ve bütünlüğü, seçili adım düzenlenirken 3B önizleme anlık, **6 eksen kinematik ve bilek modülü (J5/J6) 3B ikizde**, 30 hareketli öğe ve sarı-siyah şeritli yeni E-STOP, jog, MoveJ, MoveL (S-curve), blendli program, çalışma hacmi, kayıt oynatma ve analiz, çarpışma önizlemesi, kalibrasyon sihirbazı, 3B görünüm, numaralı hata kodları, firmware yükleme, kendini güncelleme (özel depo anahtarı, kapanışta kurulum), **profesyonel tasarım sistemi (WCAG AA)**, J4 bilek ve sade gripper modeli, **gerçek tasarımla, pürüzsüz yüzeyli, ekran kartıyla akıcı 3B ikiz**, animasyonlu çubuklar ve butonlar |
| Firmware (ESP32) | fw0.18: dijital giriş sorgusu (`IO`), 3 step eksen, bilek modülü J5/J6 servoları (`esp32dev-6eksen` profili), kalkış/duruşta S eğrili rampa, J4 bilek servosu (GPIO23) ve gripper (GPIO32) (ayrı profil), akım test yazılımı (boşta sürücü bırakma), yörünge yürütme, E-STOP, limit ve sürücü hata izleme, güç kesintisi sonrası son poz; arayüzle uçtan uca test edildi |
| Elektronik | Blok diyagramı, malzeme listesi ve bağlantı tablosu hazır. [Kontrol kartı PCB'si](electronics/robot-kart/README.md) v0.4 çizildi (KiCad 10; [malzeme ve linkler](electronics/robot-kart/MALZEME.md), [lehimleme](electronics/robot-kart/LEHIMLEME.md)): üretilmedi, **firmware'e TMC2209 UART kodu eklenmeli** |
| Mekanik | J1–J3 tasarımı son onay bekliyor; 38.4:1 redüktör |

## Bağlantı

![Prototip 1 blok diyagramı](electronics/blok_diyagrami.svg)

## Arayüz animasyonları

Önce / sonra (HMI v1.11.9 → v1.15.0):

![Kontrol sayfası önce / sonra](docs/gorseller/animasyonlar/kontrol-once-sonra.png)

![Çubuklar ve anahtar önce / sonra](docs/gorseller/animasyonlar/cubuklar-once-sonra.png)

![Basma dalgası ve akan çubuklar](docs/gorseller/animasyonlar/animasyon-once-sonra.gif)

![Hareketli öğeler](docs/gorseller/animasyonlar/hareketli-ogeler.gif)

![E-STOP önce / sonra](docs/gorseller/animasyonlar/estop-once-sonra.png)

## Hızlı başlangıç

**Robot olmadan dene (Windows):** [Python 3.10+](https://www.python.org/downloads/) kur, repoyu ZIP olarak indirip çıkar, `hmi/run_hmi.bat` dosyasına çift tıkla. Port listesinden **MOCK** seçip **Bağlan**.

**Tek dosya exe üret:** `hmi/build_exe.bat`

**Kurulumu indir (önerilen):** [Releases](https://github.com/mehmet-berke/6-Eksen-Robot-Kol/releases) sayfasından `RobotHMI-Setup-<sürüm>.exe`. Bir kez kurduktan sonra uygulama kendini günceller: depodaki her değişiklik yayına çıkar, program açılışta ve 5 dakikada bir kontrol eder, paketi doğrulayıp onayınızla sessizce kurar (ayarlar ve programlar korunur).

**Kurulum paketi üret:** [Inno Setup 6](https://jrsoftware.org/isdl.php) kurup `hmi/build_installer.bat` çift tıkla. Çıktı: `hmi/installer/Output/RobotHMI-Setup-<sürüm>.exe` (yöneticilik sormaz, Başlat menüsüne normal ve MOCK kısayolu koyar).

**Firmware yükle:** [PlatformIO](https://platformio.org/) ile

```bash
cd firmware
pio run -t upload                        # varsayılan: E-STOP butonu bağlı değil
pio run -e esp32dev-estop -t upload      # fiziksel E-STOP butonu bağlandıktan sonra
```

Robotu ilk kez çalıştırmadan önce [bağlantı tablosunu](CLAUDE.md#bağlantı-tablosu-prototip-1-öneri), [ilk enerji verme sırasını](CLAUDE.md#ilk-enerji-verme-sırası-adım-adım) ve plandaki test sırasını izle. Aynı kılavuz uygulama içinde **F1** ile açılır; ölçümler için **Kalibrasyon** sayfası (Ctrl+6) adım adım eşlik eder.

## Ayrıntılar

Her şey [CLAUDE.md](CLAUDE.md) dosyasında:

- [Kaldığımız yer](CLAUDE.md#kaldığımız-yer-22-aralık-2026)
- [Yapılanlar](CLAUDE.md#yapılanlar)
- [Yapılacaklar planı](CLAUDE.md#yapılacaklar-planı)
- [Malzeme listesi](CLAUDE.md#malzeme-listesi-bom-prototip-1-öneri)
- [Kalibrasyon sihirbazı](CLAUDE.md#kalibrasyon-sihirbazı-kalibrasyon-sayfası-ctrl6)
- [Sürüm notları](CLAUDE.md#sürüm-notları)
