# 6 Eksen Robot Kol

UR tarzı, sıfırdan tasarlanan, 3D baskı 6 eksenli robot kol. Mekanik CAD, kontrol elektroniği, firmware ve Windows kontrol arayüzü paralel ilerliyor.

> **Durum:** Tasarım aşaması. Bazı değerler henüz doğrulanmadı, bkz. [Açık konular](#açık-konular).

## Prototip 1 kapsamı

İlk prototip **yalnızca J1–J3** (3x NEMA17 + 3x TMC2209). Servolar (J4, J5, gripper) bu aşamada yok. Firmware ve HMI buna göre 3 eksenli.

## Özet

| Özellik | Değer |
|---|---|
| Tam açık kol boyu | 450 mm |
| Eksen sayısı (hedef) | 6 |
| Redüktör | Baskı sikloidal, 15:1 low profile, NEMA17 ([MakerWorld 2965474](https://makerworld.com/en/models/2965474)) |
| Eklem toplam oranı | 38.4:1 |
| Kontrolcü | ESP32 |
| Sürücü | 3x TMC2209 (STEP/DIR modu) |
| Motorlar | 3x NEMA17 17HS4401, 2x MG996R, 1x MG90S |
| Güç | 24 V 5 A, XL4016 buck |
| CAD | SolidWorks, Fusion 360, CadQuery |

## Yol haritası

```mermaid
flowchart LR
    A["Tasarım"] --> B["Baskı"] --> C["Elektronik"] --> D["Firmware"] --> E["Kalibrasyon"]
```

## Sistem şeması

```mermaid
flowchart LR
    PC["Kontrol paneli / HMI"] -- "Kablo / USB" --> ESP["ESP32"]
    JOY["Joystick<br/>(değerlendiriliyor)"] -.-> ESP
    PSU["24V 5A"] --> DRV["3x TMC2209"]
    PSU --> BUCK["XL4016<br/>5-6V"]
    BUCK --> SRV["2x MG996R + 1x MG90S"]
    BUCK --> ESP
    ESP -- "STEP / DIR / EN" --> DRV
    DRV --> MOT["3x 17HS4401"]
    ESP -- "PWM 50 Hz" --> SRV
```

## Repo yapısı

| Klasör | İçerik |
|---|---|
| [`CLAUDE.md`](CLAUDE.md) | Donanım/mekanik proje bağlamı ve çalışma kuralları |
| [`hmi/`](hmi) | Windows HMI (Python/PySide6). Çalıştırma: [`hmi/README.md`](hmi/README.md), spesifikasyon: [`hmi/CLAUDE.md`](hmi/CLAUDE.md) |
| [`mechanical/`](mechanical) | CAD dosyaları, STL, dişli parametreleri |
| [`electronics/`](electronics) | Şema, pin haritası, BOM |
| [`firmware/`](firmware) | ESP32 firmware (IK, STEP/PWM üretimi) |
| [`docs/`](docs) | Notlar, kararlar, açık konu takibi |

## Mekanik

- Silindirik eklem muhafazaları, boru linkler, delikli taban.
- Redüktör pimi: M4x14. Yağlama: dikiş makinesi yağı.
- Taban dişli (SolidWorks Toolbox): modül 1.5, basınç açısı 20°, yüz 9–10 mm, pinyon/ana dişli 14/45, rulman 6902 (15x28x7 mm).

## Elektronik

- Pin haritası **öneri** aşamasında (ESP32 DevKit): J1 STEP/DIR 25/26, J2 27/14, J3 32/33, EN 13, joystick Y/SW 35/23, E-Stop girişi 4 (servo pinleri prototip 1'de yok). Ayrıntı: [`firmware/src/config.h`](firmware/src/config.h).
- Adım/derece (200 adım/tur, 38.4:1): 1/8 mikroadım = 170.667, 1/16 = 341.333.
- Her TMC2209 VM girişine en az 100 µF / 35 V kapasitör, ortak GND, servo hattı ESP32 beslemesinden ayrı filtrelenir.
- Enkoder (AS5600) kullanılmayacak, ilk baskıda limit switch yok. Açılışta joystick ile elle homing gerekir.

## Firmware ve arayüz

- Firmware iskeleti hazır (derlenmedi): [`firmware/`](firmware). Seri komutlar, jog dead-man, heartbeat, E-Stop.
- Ters kinematik ESP32 üzerinde çalışacak (tasarım bittikten sonra).
- Nokta tipleri: `1 = tut`, `2 = ara nokta`, `3 = bırak`.
- Bağlantı kabloyla, Wi-Fi yok.
- Windows HMI: jog, MoveJ, **ters kinematik (XYZ)** ve **motorlarla 1:1 hareket eden 3B dijital ikiz**. Çalıştırma: [`hmi/README.md`](hmi/README.md).
- Kinematik varsayımları (STEP'ten): taban→omuz 163 mm, J2→J3 246 mm, J3→TCP ~190 mm (öneri). Gerçek STL giydirme: [`hmi/robot_hmi/assets/meshes/README.md`](hmi/robot_hmi/assets/meshes/README.md).

## Açık konular

1. **Merkez mesafesi:** m1.5 ile 14/45 diş 44.25 mm eder, hedef 39 mm değil. 39 mm için toplam diş 52 olmalı.
2. **Oran:** Kullanılan redüktör [MakerWorld 95265](https://makerworld.com/tr/models/95265-robot-actuators) (compound planetary, 38.4:1) görünüyor. Redüktör satırı ve taban 14/45 dişli kararı güncellenmeli.
3. **Eksen sayısı:** 3 NEMA17 + 3 servodan biri gripper ise kol 5 eksen + gripper olur.
4. **Omuz torku:** 17HS4401 yeterliliği belirsiz; link kütleleri ve yük gerekli.
5. **Link boyları:** Toplam 450 mm biliniyor, tek tek uzunluklar yok.
6. **HMI ve donanım uyumsuzluğu:** HMI spesifikasyonu limit switch (I/O bitmask), hardware E-Stop ve 6 motorlu yapı varsayıyor. Mevcut donanımda limit switch/enkoder yok ve 3 step motor + 3 servo var. HMI protokolü bu donanıma göre uyarlanmalı.

## Lisans

Henüz belirlenmedi.
