# CLAUDE.md: 6 Eksen Robot Kol

UR tarzı, sıfırdan tasarlanan, 3D baskı robot kol. Mekanik CAD ve kontrol elektroniği paralel ilerliyor.

## Çalışma kuralları

- Türkçe, kısa ve net cevap ver.
- Parametreleri doğrudan kullanılabilir ver (modül, diş sayısı, pin, komponent değeri).
- "Açık konular" bölümündeki değerleri doğrulanmış kabul etme.
- "Öneri" etiketli bilgiler henüz onaylanmadı.

## Prototip 1 kapsamı

İlk prototip yalnızca J1–J3 (NEMA17 + TMC2209). Servolar (J4, J5, gripper) kapsam dışı. Firmware ve HMI 3 eksenli.

## Yol haritası

```mermaid
flowchart LR
    A["Tasarım"] --> B["Baskı"] --> C["Elektronik"] --> D["Firmware"] --> E["Kalibrasyon"]
```

## Mekanik

| Özellik | Değer |
|---|---|
| Tam açık kol boyu | 450 mm |
| Eksen sayısı (hedef) | 6 |
| Gövde | Silindirik eklem muhafazaları, boru linkler, delikli taban |
| CAD | SolidWorks (ayrı parçalar + Mate), Fusion 360, CadQuery |
| Redüktör | Baskı sikloidal, [MakerWorld 2965474](https://makerworld.com/en/models/2965474), 15:1 low profile, NEMA17 |
| Redüktör pimi | M4x14 (M4x16 yerine) |
| Yağlama | Dikiş makinesi yağı |
| Eklem toplam oranı | 38.4:1 |
| Omuz | ~44:1 değerlendiriliyor |

### Eklem yerleşimi

Servoların eklemlere dağılımı **öneri**.

```mermaid
flowchart BT
    T["Taban: ESP32, güç, sürücüler"] --> J1["J1 Taban dönüşü<br/>NEMA17"]
    J1 --> J2["J2 Omuz<br/>NEMA17"]
    J2 --> J3["J3 Dirsek<br/>NEMA17"]
    J3 --> J4["J4 Bilek 1<br/>MG996R"]
    J4 --> J5["J5 Bilek 2<br/>MG996R"]
    J5 --> G["Gripper<br/>MG90S"]
```

### Dişli parametreleri (SolidWorks Toolbox)

| Parametre | Değer |
|---|---|
| Modül | 1.5 |
| Basınç açısı | 20° |
| Yüz genişliği | 9–10 mm |
| Pinyon / ana dişli (taban) | 14 / 45 diş |
| Rulman | 6902 (15 x 28 x 7 mm) |
| Merkez mesafesi kısıtı | ~39 mm (bkz. Açık konular) |

## Elektronik

| Parça | Adet / Not |
|---|---|
| ESP32 | 1 |
| NEMA17 17HS4401 | 3 (elde) |
| TMC2209 | Alındı; STEP/DIR modu, UART yok (TMC2208 yedek plandı) |
| MG996R | 2 |
| MG90S | 1 |
| Güç kaynağı | 24 V 5 A |
| Buck | XL4016 |
| Decoupling kapasitörleri | Değerler seçilecek |
| MOSFET / güç elemanları | Seçim aşamasında |
| Enkoder (AS5600) | Kullanılmayacak |
| Limit switch | İlk baskıda yok |

### Sistem şeması

```mermaid
flowchart LR
    PC["Kontrol paneli"] -- "Kablo / USB" --> ESP["ESP32"]
    JOY["Joystick<br/>(değerlendiriliyor)"] -.-> ESP
    PSU["24V 5A"] --> DRV["3x TMC2209"]
    PSU --> BUCK["XL4016<br/>5-6V"]
    BUCK --> SRV["2x MG996R + 1x MG90S"]
    BUCK --> ESP
    ESP -- "STEP / DIR / EN" --> DRV
    DRV --> MOT["3x 17HS4401"]
    ESP -- "PWM 50 Hz" --> SRV
```

### Pin haritası (ÖNERİ, ESP32 DevKit)

| Sinyal | GPIO |
|---|---|
| J1 STEP / DIR | 25 / 26 |
| J2 STEP / DIR | 27 / 14 |
| J3 STEP / DIR | 32 / 33 |
| Sürücü EN (ortak, aktif LOW) | 13 |
| Servo J4 / J5 / Gripper | 18 / 19 / 21 |
| Joystick X / Y / SW | 34 / 35 / 23 |

### Adım hesabı (200 adım/tur, 38.4:1)

| Mikroadım | MS1 / MS2 | Adım/derece |
|---|---|---|
| 1/8 | GND / GND | 170.667 |
| 1/16 | VIO / VIO | 341.333 |

### Güç notları (öneri)

- Her TMC2209 VM girişine en az 100 µF / 35 V kapasitör.
- Tüm GND'ler ortak.
- Motor kablosunu enerji altındayken söküp takma.
- MG996R kalkış akımı yüksek; servo hattını ESP32 beslemesinden ayrı filtrele.

## Firmware ve arayüz

- Ters kinematik fonksiyonu ESP32 üzerinde çalışacak (tasarım bittikten sonra).
- Panel: joystick kontrolü, nokta kaydetme, pick-and-place. Bağlantı kabloyla, Wi-Fi yok.
- Nokta tipleri: `1 = tut`, `2 = ara nokta`, `3 = bırak`.
- Enkoder ve limit switch olmadığı için açılışta elle jog ile homing gerekir. Dişli sistemi elle çevrilemiyor.

```mermaid
flowchart TD
    A["Açılış"] --> B["Joystick ile homing"]
    B --> C["Jog"]
    C --> D["Nokta kaydet (1/2/3)"]
    D --> C
    C --> E["Programı çalıştır"]
    E --> F["IK, sonra STEP + PWM"]
    F --> C
```

## Açık konular

1. **Merkez mesafesi:** m1.5 ile 14/45 diş 44.25 mm eder, 39 mm değil. 39 mm için toplam diş 52 olmalı.
2. **Oran:** 38.4:1, 15:1 sikloidal + 2.56:1 ek kademe mi? Taban 45/14 = 3.21:1 bununla uyuşmuyor.
3. **Eksen sayısı:** 3 NEMA17 + 3 servodan biri gripper ise kol 5 eksen + gripper olur.
4. **Omuz torku:** 17HS4401 yeterliliği belirsiz; link kütleleri ve yük gerekli.
5. **Link boyları:** Toplam 450 mm biliniyor, tek tek uzunluklar yok.

## Eski plan (geçersiz)

4x MG996R + 3x MG90S ile tam servo tahrik.
