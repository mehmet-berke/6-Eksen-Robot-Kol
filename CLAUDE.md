# CLAUDE.md: 6 Eksen Robot Kol

UR tarzı, sıfırdan tasarlanan, 3D baskı robot kol. Mekanik CAD, kontrol elektroniği, firmware ve Windows HMI paralel ilerliyor.

> **Bu dosya projenin tek dokümanıdır.** Başka `.md` veya README açılmaz; her bilgi buraya yazılır.
> **Durum:** Tasarım aşaması. Firmware derlenmedi ve donanımda denenmedi. HMI Linux'ta test edildi (pytest 21/21), gerçek Windows ve gerçek robot testi yapılmadı.

## Çalışma kuralları

- Türkçe, kısa ve net cevap ver.
- Parametreleri doğrudan kullanılabilir ver (modül, diş sayısı, pin, komponent değeri).
- "Açık konular" bölümündeki değerleri doğrulanmış kabul etme.
- "Öneri" etiketli bilgiler henüz onaylanmadı.
- Mekanik bölümü kullanıcı "tasarım bitti" diyene kadar değişmez. O zaman STEP yeniden yüklenir ve eksenler, link boyları, kütle ve tork yeniden doğrulanır.
- Kullanıcıya ekran görüntüsü gönderme; gerçek uygulamayı ver. Testleri sen yap, kullanıcı yalnızca kurup kullanır.
- Yeni doküman dosyası açma; bu dosyayı güncelle.

## Prototip 1 kapsamı

İlk prototip yalnızca J1–J3 (NEMA17 + TMC2209). Servolar (J4, J5, gripper) kapsam dışı. Firmware ve HMI 3 eksenli.

## Repo yapısı

| Yol | İçerik |
|---|---|
| `CLAUDE.md` | Tüm dokümantasyon (bu dosya) |
| `mechanical/` | CAD dosyaları. `Robot Kol Github Claude.zip` = montaj STEP (zip) |
| `electronics/` | Şema, BOM (henüz boş) |
| `firmware/` | ESP32 PlatformIO projesi (`src/config.h`, `src/main.cpp`, `platformio.ini`) |
| `hmi/` | Windows HMI (Python/PySide6): `robot_hmi/`, `tests/`, `run_hmi.bat`, `run_tests.bat`, `build_exe.bat`, `RobotHMI.spec`, `requirements.txt` |

## Yol haritası

```mermaid
flowchart LR
    A["Tasarım"] --> B["Baskı"] --> C["Elektronik"] --> D["Firmware"] --> E["Kalibrasyon"]
```

| Alan | Durum |
|---|---|
| Mekanik J1–J3 tasarımı | Hazır (kullanıcı), bitiş onayı bekleniyor |
| Firmware iskeleti (J1–J3) | Yazıldı, derlenmedi |
| HMI: jog, MoveJ, güvenlik, MOCK, ters kinematik, 3B ikiz | Yazıldı, Linux'ta test edildi |
| Windows exe | `hmi/build_exe.bat` ile kullanıcı derler |
| Elektronik şema / BOM | Yapılmadı |
| Gerçek donanım testi, homing, kalibrasyon | Yapılmadı |

## Mekanik

| Özellik | Değer |
|---|---|
| Tam açık kol boyu | 450 mm |
| Eksen sayısı (hedef) | 6 |
| Gövde | Silindirik eklem muhafazaları, boru linkler, delikli taban |
| CAD | SolidWorks (ayrı parçalar + Mate), Fusion 360, CadQuery |
| Redüktör | [MakerWorld 95265 "robot-actuators"](https://makerworld.com/tr/models/95265-robot-actuators), compound planetary, 38.4:1, NEMA17 |
| Redüktör pimi | M4x14 (M4x16 yerine) |
| Yağlama | Dikiş makinesi yağı |
| Eklem toplam oranı | 38.4:1 (redüktörün kendi oranı) |
| Omuz | ~44:1 değerlendiriliyor |

Eski redüktör notu (MakerWorld 2965474, sikloidal 15:1) geçersiz; 95265 kullanılıyor.

### Eklem yerleşimi

Servoların eklemlere dağılımı **öneri** ve prototip 1 dışında.

```mermaid
flowchart BT
    T["Taban: ESP32, güç, sürücüler"] --> J1["J1 Taban dönüşü<br/>NEMA17"]
    J1 --> J2["J2 Omuz<br/>NEMA17"]
    J2 --> J3["J3 Dirsek<br/>NEMA17"]
    J3 -.-> J4["J4 Bilek 1<br/>MG996R (sonra)"]
    J4 -.-> J5["J5 Bilek 2<br/>MG996R (sonra)"]
    J5 -.-> G["Gripper<br/>MG90S (sonra)"]
```

### Dişli parametreleri (SolidWorks Toolbox)

| Parametre | Değer |
|---|---|
| Modül | 1.5 |
| Basınç açısı | 20° |
| Yüz genişliği | 9–10 mm |
| Pinyon / ana dişli (taban) | 14 / 45 diş |
| Rulman | 6902 (15 x 28 x 7 mm) |
| Merkez mesafesi kısıtı | ~39 mm (bkz. Açık konular 1) |

### STEP analizi (montaj dosyası, tasarım bitince yeniden doğrulanacak)

- 133 parça, hacim 1,963,939 mm³ (SolidWorks ile eşleşti). SolidWorks kütlesi 2472 g, ancak bazı parçalar tam dolu ve çark/motor ağırlıkları gerçeği yansıtmıyor; kütle verisi güvenilmez.
- Eksenler: J1 dikey (X −58, Y 10). J2 X ekseni (Y 12.6, Z 162.8). J3 X ekseni (Y −200.3, Z 285.4).
- Taban→omuz 163 mm, J2→J3 ≈ 246 mm (yanal ofset ~50 mm var).
- Tork tahmini (varsayımlar: J3 motoru 280 g, bilek+gripper 188 g @150 mm, yük 200 g @250 mm, ~%50 dolgu): J2 ≈ 3.4 N·m, J3 ≈ 0.86 N·m. 17HS4401 pratik kullanılabilir ~5–8 N·m kabul edilirse J2 payı 1.2–2.3×, yani sınırda.
- Öneri: omuzdaki iki 348 cm³ link parçasını içi boş yap, J3 motorunu omuza yaklaştır, yükü düşür.

## Elektronik

| Parça | Adet / Not |
|---|---|
| ESP32 | 1 |
| NEMA17 17HS4401 | 3 (elde) |
| TMC2209 | Alındı; STEP/DIR modu, UART yok (TMC2208 yedek plandı) |
| Güç kaynağı | 24 V 5 A |
| Buck | XL4016 (servolar ve ESP32 için 5–6 V) |
| Decoupling kapasitörleri | Değerler seçilecek |
| MOSFET / güç elemanları | Seçim aşamasında |
| MG996R x2, MG90S x1 | Alındı/planlı, **prototip 1 dışı** |
| Enkoder (AS5600) | Kullanılmayacak |
| Limit switch | İlk baskıda yok |

### Sistem şeması (prototip 1)

```mermaid
flowchart LR
    PC["HMI (Windows)"] -- "USB seri 115200" --> ESP["ESP32"]
    JOY["Joystick<br/>(değerlendiriliyor)"] -.-> ESP
    PSU["24V 5A"] --> DRV["3x TMC2209"]
    PSU --> BUCK["XL4016"]
    BUCK --> ESP
    ESP -- "STEP / DIR / EN" --> DRV
    DRV --> MOT["3x 17HS4401"]
```

### Pin haritası (ÖNERİ, ESP32 DevKit; kaynak: `firmware/src/config.h`)

| Sinyal | GPIO |
|---|---|
| J1 STEP / DIR | 25 / 26 |
| J2 STEP / DIR | 27 / 14 |
| J3 STEP / DIR | 32 / 33 |
| Sürücü EN (ortak, aktif LOW) | 13 |
| Joystick Y / SW | 35 / 23 |
| Donanım E-Stop (NC → GND, INPUT_PULLUP) | 4 (şimdilik kapalı) |

Sonraki prototip için öneri: Servo J4 / J5 / Gripper = 18 / 19 / 21, Joystick X = 34.

### Adım hesabı (200 adım/tur, 38.4:1)

| Mikroadım | MS1 / MS2 | Adım/derece |
|---|---|---|
| 1/8 | GND / GND | 170.667 |
| 1/16 (firmware'de kullanılan) | VIO / VIO | 341.333 |

### Güç notları (öneri)

- Her TMC2209 VM girişine en az 100 µF / 35 V kapasitör.
- Tüm GND'ler ortak.
- Motor kablosunu enerji altındayken söküp takma.
- MG996R kalkış akımı yüksek; servo hattını ESP32 beslemesinden ayrı filtrele (servolar eklenince).

## Firmware (ESP32)

PlatformIO, Arduino framework, FastAccelStepper. **Durum: iskelet, derlenmedi, donanımda test edilmedi.** Pinler ve limitler öneri.

```bash
cd firmware
pio run -t upload
pio device monitor        # 115200
```

### Davranış

- Açılışta sürücüler kapalı (EN = HIGH), durum `NEEDS_HOME`. Durumlar: `NEEDS_HOME / READY / MOVING / FAULT_COMM / ESTOP`.
- Enkoder ve limit switch olmadığı için homing elle: `EN 1` → joystick veya `JOG` ile sıfır poza getir → `ZERO`. Dişli sistemi elle çevrilemiyor.
- `ZERO` öncesi soft limit ve `MOVEJ` devre dışı (konum bilinmiyor).
- Joystick: Y ekseni seçili eklemi sürer, buton eklemi seçer (J1 → J3 döngüsü). Bırakılınca 150 ms içinde durur.
- Jog dead-man: her `JOG` bir TTL verir (varsayılan 150 ms, en fazla 300 ms), yenilenmezse durur.
- Heartbeat: ilk `HB`'den sonra 600 ms sinyal gelmezse `FAULT_COMM`, kontrollü duruş (tork tutulur).
- `ESTOP` anında durdurur, alarm kilitli. `CLEAR` olmadan hareket reddedilir.
- Limitler (öneri): J1 ±170°, J2 ±90°, J3 ±135°. Azami hız 30/15/20 °/s, ivme 60/30/40 °/s².

### Seri komutlar (satır sonu `\n`)

| Komut | Açıklama |
|---|---|
| `HB` | Heartbeat (yanıt yok), 200 ms'de bir |
| `ESTOP` | Acil durdur, kilitler |
| `STOP` | Kontrollü dur |
| `CLEAR` | Kilitli alarmı temizle |
| `EN 0/1` | Sürücüleri kapat/aç |
| `ZERO` | Mevcut konumu 0° yap, homing tamam |
| `SPEED p` | Hız çarpanı %10–%100 |
| `JOG j v [ttl]` | j = 1..3, v = -1..1, ttl ms (yanıt yok) |
| `MOVEJ a1 a2 a3` | Derece hedefi, J1–J3 aynı anda varır |
| `STAT` | Durum satırı |
| `TLM ms` | Periyodik telemetri (0 = kapalı): `T,ms,durum,j1,j2,j3,en,homed` |

Yanıtlar: `OK <komut>` veya `ERR <sebep>` (`LATCHED`, `NOT_HOMED`, `DISABLED`, `SOFT_LIMIT`, `JOINT`, `ARGS`, `UNKNOWN`). Alarmlar `ALARM ...` satırı.

### Firmware yapılacaklar

- [ ] Derleme ve ilk donanım testi (önce motorsuz, sonra tek eksen).
- [ ] TMC2209 Vref ayarı, dönüş yönleri (`DIR_INVERT`).
- [ ] Gerçek eklem limitleri ve hız/ivme değerleri.
- [ ] Binary ICD/CRC16 (şu an satır tabanlı ASCII).
- [ ] Ters kinematik ESP32'de (tasarım bittikten sonra; şimdilik IK HMI'da).
- [ ] Donanım E-Stop butonu bağlanınca `HW_ESTOP_ENABLED = true`.
- [ ] Panel: nokta kaydetme, pick-and-place. Nokta tipleri: `1 = tut`, `2 = ara nokta`, `3 = bırak`. Bağlantı kabloyla, Wi-Fi yok.

```mermaid
flowchart TD
    A["Açılış"] --> B["Joystick ile homing"]
    B --> C["Jog"]
    C --> D["Nokta kaydet (1/2/3)"]
    D --> C
    C --> E["Programı çalıştır"]
    E --> F["IK, sonra STEP"]
    F --> C
```

## Windows HMI (prototip 1: J1–J3)

Python 3.10+, PySide6, pyqtgraph, pyserial, numpy. Mimari ve güvenlik kuralları: aşağıdaki "HMI spesifikasyonu".

### Çalıştırma (Windows)

1. [Python 3.10+](https://www.python.org/downloads/) kur ("Add python.exe to PATH" işaretli).
2. Repoyu **ZIP olarak tamamen** indir, `hmi` klasöründeki `run_hmi.bat` dosyasına çift tıkla (tek başına indirilen .bat çalışmaz). İlk çalıştırmada sanal ortam ve bağımlılıklar kurulur.
3. Donanımsız deneme: port listesinden **MOCK** seç, **Bağlan**. Ya da `run_hmi.bat --mock`.

Elle: `cd hmi && python -m venv .venv && .venv\Scripts\pip install -r requirements.txt && .venv\Scripts\python -m robot_hmi`

### Tek dosya .exe (Windows)

`hmi/build_exe.bat` çift tıkla. Sanal ortam, bağımlılıklar ve PyInstaller kurulur, `dist\RobotHMI.exe` üretilir (birkaç dakika, ~90 MB, Python gerektirmez). Exe yalnızca Windows'ta derlenir ve repoda tutulmaz.

### Gerçek robota bağlanma

1. ESP32'de `firmware/` yüklü olmalı (115200 baud).
2. Port listesinden ESP32'nin COM portunu seç, **Bağlan**.
3. **Motorlar** ile sürücüleri aç.
4. Homing: jog ile (veya joystick ile) sıfır poza getir, **ZERO**.
5. **MoveJ** veya Kartezyen hedef ile hareket ver. İlk denemeyi düşük hız çarpanıyla yap (simülasyonda J1 %100 hızda jog bırakılınca ~7° kayıyor, yavaşlayarak duruyor).

### Arayüz

| Bölüm | İşlev |
|---|---|
| Üst bar | Port, bağlantı, durum LED'leri, FSM durumu, telemetri Hz, hız çarpanı (%10–100), **E-STOP** |
| Eklem Jog | J1–J3 basılı-tut butonları, açı, limit çubuğu |
| Kontrol | Motor aç/kapa, ZERO, STOP, CLEAR FAULT |
| Eklem Hedefi | MoveJ, SafetyValidator engel sebebini gösterir |
| Kartezyen Hedef | X,Y,Z → ters kinematik → MoveJ; dirsek yukarı/aşağı/en yakın; ghost önizleme |
| 3B Dijital İkiz | Motorlarla 1:1 hareket, ghost, TCP izi, TCP ekseni; fare ile döndür/yakınlaş/kaydır |
| Açı Grafiği | Son 10 sn eklem açıları |
| Alarmlar | Kilitli alarmlar, CLEAR FAULT'a kadar hareket bloke |
| Seri konsol | Ham trafik, komut girişi (hareket komutları Safety Gate'ten geçer) |
| Simülasyon menüsü | MOCK'ta heartbeat düşürme, kablo çekme |

### Güvenlik davranışları (uygulanan)

- **E-STOP:** `Esc` her zaman, `Space` metin girişi dışında. Görev durdur → TX kuyruğu temizle → 3x `ESTOP` (P0).
- **Dead-man jog:** Basılıyken 75 ms'de bir `JOG` (TTL 150 ms). Bırakınca, odak kaybında, limit/alarmda `STOP`.
- **Heartbeat:** 200 ms'de bir `HB`; firmware 600 ms alamazsa `FAULT_COMM`.
- **Kilitli alarm:** `ESTOP`, `FAULT_COMM`, bağlantı kopması. `CLEAR FAULT` olmadan hareket yok.
- **Kablo kopması:** Algılanır, alarm verilir, port listesi 2 sn'de bir yenilenir.
- Yakalanmayan hatalar `%APPDATA%\RobotHMI\logs\hmi.log` dosyasına yazılır ve acil duruş denenir.

### Kinematik ve 3B ikiz

- Model: 3R kol (`kinematics.py`, saf numpy). FK ve analitik IK (dirsek yukarı/aşağı, mevcut açıya en yakın). z yukarı, q2 dikeyden ölçülür.
- Parametreler `hmi/robot_hmi/assets/robot_config.json`: `h1` 163 (taban→omuz), `a1` 0, `l2` 246 (J2→J3), `l3` 190 (J3→TCP, **öneri**), eklem başına `sign` / `offset_deg` (şu an 1 / 0). Başlangıç değerleri STEP'ten.
- IK sonucu gönderilmeden önce `SafetyValidator`'dan geçer (limit, enable, homing).
- 3B ikiz OpenGL'siz, Qt çizicisiyle yazılımsal çizilir (sürücü derdi yok), 60 FPS, yumuşatmalı.
- Doğru örtüşme için kullanıcıdan gereken: J3→TCP gerçek mesafesi, ZERO pozunda kolun duruşu, J2/J3 + yönü, gerçek eklem limitleri.

### Gerçek tasarımı 3B ikize giydirme (STL; henüz devrede değil)

Şu an ikiz parametrik. SolidWorks parçalarını giydirmek için tasarım ve ZERO duruşu kesinleşince:

1. Tasarımı **ZERO pozunda** sabitle.
2. Her hareketli segmenti ayrı STL, **mm** biriminde, taban ekseni orijinde olacak şekilde dışa aktar: `base.stl` (sabit taban), `link1.stl` (J1 ile dönen gövde), `link2.stl` (J2 ile dönen üst kol), `link3.stl` (J3 ile dönen ön kol).
3. Dosyaları `hmi/robot_hmi/assets/meshes/` içine koy. Parça çoksa STL'yi ~%20'ye indirgemek (decimate) akıcılığı korur.
4. `robot_config.json` değerleri birlikte güncellenir. STL yükleyici (`scene3d.load_stl`) var, overlay henüz yok.

### Katmanlar

```
hmi/robot_hmi/
  config.py       Domain: eklem limitleri, zamanlamalar
  kinematics.py   FK / analitik IK (3R), robot_config yükleme
  protocol.py     ASCII protokol (ileride binary ICD + CRC16)
  safety.py       SafetyValidator (soft limit, kilit, enable)
  store.py        RobotStateStore (immutable snapshot), RingBuffer, LogBuffer
  transport.py    ITransport, SerialTransport, MockRobotTransport
  controller.py   I/O worker thread, öncelikli TX kuyruğu, heartbeat, alarm
  ui/             PySide6 arayüz, scene3d/viewer3d (yazılımsal 3B)
  assets/         robot_config.json, meshes/
hmi/tests/        pytest: protokol, kuyruk, mock FSM, safety, IK, 3B (21 test)
```

Testler: `hmi/run_tests.bat` veya `cd hmi && python -m pytest -q tests`.

### HMI kapsam dışı / sonraki fazlar

Binary ICD/CRC16, MoveL, Teach & Playback ve nokta kaydı (1/2/3), CSV oturum kaydı, gerçek STL giydirme, installer, soak test. Servo/gripper prototip 1'de yok.

## Açık konular

1. **Merkez mesafesi:** m1.5 ile 14/45 diş 44.25 mm eder, hedef 39 mm değil. 39 mm için toplam diş 52 olmalı.
2. **Oran:** 38.4:1, 95265 redüktörünün oranı. Taban 14/45 (3.21:1) ek kademe ise J1 toplam oranı farklıdır ve firmware'deki 341.333 adım/derece J1 için yanlış olur. Netleştirilmeli.
3. **Eksen sayısı:** 3 NEMA17 + 3 servodan biri gripper ise kol 5 eksen + gripper olur.
4. **Omuz torku:** J2 payı sınırda (yukarıdaki tahmin varsayımlara bağlı). Gerçek link kütleleri ve yük gerekli.
5. **Link boyları:** STEP'ten 163 / 246 mm; J3→TCP 190 mm öneri. Toplam 450 mm biliniyor.
6. **HMI ve donanım uyumsuzluğu:** HMI spesifikasyonu limit switch bitmask, donanım E-Stop ve 6 motorlu yapı varsayıyor. Mevcut donanımda limit switch/enkoder yok, prototip 1'de 3 step motor var. Protokol bu donanıma göre uyarlanacak.
7. **Kütle verisi:** SolidWorks kütlesi güvenilmez (dolu parçalar, gerçek olmayan çark/motor). Tasarım bitince gerçek dolgu ve motor kütleleriyle yeniden alınmalı.

## Eski plan (geçersiz)

4x MG996R + 3x MG90S ile tam servo tahrik.

## Lisans

Henüz belirlenmedi.

---

## HMI spesifikasyonu (kullanıcı tanımı)

Aşağıdaki bölüm HMI için bağlayıcı mimari ve güvenlik spesifikasyonudur. **Prototip 1 sapmaları:** haberleşme şimdilik satır tabanlı ASCII (binary ICD sonraki faz), limit switch/enkoder/hardware E-Stop bitleri yok, eksen sayısı 3, gripper yok. Güvenlik kuralları (E-Stop, Heartbeat, Dead-Man, Safety Gate, Latched Alarm) aynen geçerli.

Bu bölüm, Windows tabanlı Robot Kol Kontrol Arayüzü (HMI) projesinin mimari kurallarını, haberleşme standartlarını, güvenlik zorunluluklarını ve aşamalı iş planını tanımlar. Tüm kod geliştirme, refactoring ve test süreçlerinde bu belgedeki prensiplere kesin olarak uyulmalıdır.

---

### 1. Proje Özeti ve Amaç

Bu proje, çok eksenli bir robot kolu Windows üzerinden güvenli şekilde kontrol etmek, gerçek zamanlı telemetri verilerini izlemek, kinematik hesaplamalarla Kartezyen hareket sağlamak, görev (Teach & Playback) yürütmek ve 3D dijital ikiz ile simülasyon yapmak için geliştirilen masaüstü uygulamasıdır.

**Temel Tasarım Felsefesi:**
* **Güvenlik Öncelikli (Safety-First):** E-Stop, Heartbeat, Soft Limits ve Dead-Man Switch mekanizmaları opsiyonel değil, çekirdek gereksinimdir.
* **Deterministik ve Donmayan Arayüz:** I/O, kinematik ve disk işlemleri UI thread'inden tamamen izoledir.
* **Donanım Bağımsızlık:** Tüm haberleşme `ITransport` soyutlaması üzerinden yürür; gerçek donanım olmadan `MockRobotTransport` ile tam simülasyon (Dry-Run) yapılabilir.

---

### 2. Mimari ve Thread Topolojisi (KATI KURALLAR)

Uygulama **Katmanlı Mimari (Layered Architecture)** ve **Strict Thread Isolation** prensibiyle yapılandırılır:

1. **Presentation Layer (UI Thread):**
   * Yalnızca `RobotStateStore` üzerindeki immutable snapshot'ları render eder ve kullanıcı aksiyonlarını komut olarak iletir.
   * **YASAK:** Seri port okuma/yazma, IK iterasyonları, dosya I/O veya `sleep()` çağrıları UI thread'inde kesinlikle yapılmaz.
   * **Görsel Kural:** Nötr koyu gri/antrasit endüstriyel tema kullanılır. Parlak kırmızı, sarı ve yeşil yalnızca alarmlar, acil durumlar ve aktif donanım uyarıları için ayrılır.
2. **Application Layer (Orchestration & Task Engine):**
   * Görev yürütücü (`TaskExecutionEngine`), durum makinesi (FSM), komut doğrulama (`SafetyValidator`) ve global E-Stop kesme hattını yönetir.
3. **Domain Layer (Pure Math & Models):**
   * İleri/Ters Kinematik (FK/IK), yörünge planlayıcı (`MoveJ`, `MoveL`), DH parametreleri ve veri modelleri.
   * Saf (pure) fonksiyonlardan oluşur; UI veya donanım kütüphanelerine bağımlılığı yoktur.
4. **Infrastructure Layer (Worker Threads):**
   * `ITransport` implementasyonları (`SerialTransport`, `UdpTransport`, `MockRobotTransport`), sabit bellekli `RingBuffer`, konfigürasyon/proje persistence ve asenkron loglayıcı.

---

### 3. Zorunlu Güvenlik ve HMI Kuralları

Kod üretirken aşağıdaki mekanizmalar **asla** bypass edilmemelidir:

* **Global E-Stop:** Her ekranda sabit, `Space`/`ESC` global event filter'ına bağlıdır. Tetiklendiğinde: (1) Task Runner durdurulur, (2) TX kuyruğu temizlenir (flush), (3) `P0` öncelikli `CMD_ESTOP` art arda gönderilir.
* **Heartbeat / Watchdog:** PC her `200 ms`'de bir `CMD_HEARTBEAT` gönderir. MCU `600 ms` sinyal almazsa `FAULT_COMM_TIMEOUT` durumuna geçip kontrollü duruş/fren uygular.
* **Dead-Man Switch (Hold-to-Jog):** Manuel sürüşte "sonsuza kadar dön" komutu gönderilmez. Buton basılı kaldıkça her `50–100 ms`'de `CMD_JOG_TICK(axis, vel, ttl_ms=150)` gönderilir. `MouseRelease`, `KeyRelease` veya `WindowFocusOut` anında `CMD_STOP` basılır.
* **Speed Override (%10–%100):** Tüm hareket komutlarının hız ve ivme parametreleri global hız çarpanıyla ölçeklenir.
* **Safety Gate:** `ITransport`'a inen her hareket komutu önce `SafetyValidator` filtresinden (Soft Limits, Reachability, Singularity) geçer.
* **Latched Alarms:** `CRITICAL` alarmlar sebep ortadan kalksa bile kilitli kalır; kullanıcı `CMD_CLEAR_FAULT` tetiklemeden yeni hareket komutları bloke edilir.

---

### 4. Haberleşme Protokolü (ICD) Özeti

Yüksek hızlı (50–100 Hz) telemetri ve deterministik komut akışı için binary çerçeveleme kullanılır:

```text
[SOF: 2B (0xAA 0x55)] [VER: 1B] [TYPE: 1B] [SEQ: 2B] [LEN: 1B] [PAYLOAD: 0..N B] [CRC16-CCITT: 2B]
```

* **Öncelikli TX Kuyruğu:** `P0: ESTOP/STOP` > `P1: HEARTBEAT/ACK` > `P2: JOG/OVERRIDE` > `P3: MOVE/CONFIG`. Kuyruk dolarsa yalnızca eski `JOG` paketleri düşürülür (drop-oldest).
* **Komut Tipleri:** `CMD_ESTOP (0x01)`, `CMD_STOP (0x02)`, `CMD_ENABLE (0x03)`, `CMD_HOME (0x04)`, `CMD_JOG (0x10)`, `CMD_MOVE_J (0x11)`, `CMD_MOVE_L (0x12)`, `CMD_GRIPPER (0x20)`, `CMD_HEARTBEAT (0x30)`, `TLM_STATE (0x80)`, `ACK_NACK (0x90)`.
* **MCU FSM:** `BOOT -> IDLE -> HOMING -> READY -> MOVING -> PAUSED -> SLEEP -> FAULT / ESTOP`.
* **I/O Bitmask (`uint16_t`):** `Bit 0..5`: Limit Switchler, `Bit 6`: Motor Enable, `Bit 7`: Hardware E-Stop, `Bit 8..9`: End-Effector, `Bit 10..15`: Driver Fault/Overtemp.
* **MCU Kuralı:** RX alımı ISR/DMA + ring buffer + non-blocking state-machine parser ile yapılır (`delay()` ve bloklayıcı seri okuma yasaktır).

---

### 5. Veri, Kinematik ve Dosya Standartları

* **Telemetri & Grafik:** Veri alımı 50–100 Hz'de sabit boyutlu `RingBuffer`'a yazılır; UI grafikleri ayrı timer ile sabit `20–30 FPS`'de snapshot okuyarak çizilir.
* **Kinematik:**
  * Parametrik DH modeli (`robot_config.json`, şema doğrulamalı).
  * Dahili oryantasyon temsili **Quaternion** (Gimbal Lock önleme); UI'da Euler RPY gösterimi.
  * IK çözücü: Analitik (mümkünse) veya **Damped Least Squares (DLS)**; `q_init` her zaman mevcut eklem açılarıdır.
  * `MoveL` için LERP + SLERP örneklemesi, her ara noktada IK residual (< 0.5 mm) ve Jacobian tekillik/hız sıçraması kontrolü.
* **Görev Dosyaları & Persistence:**
  * Versiyonlu JSON şeması (`schema_version`, `steps`: `MOVE_J`, `MOVE_L`, `GRIPPER`, `WAIT`).
  * Dosya kayıtları **Atomic File Save** (`.tmp` -> `fsync` -> `replace`) ile yapılır.
  * Telemetri `.csv`/`.jsonl` kayıtları ayrı bounded queue üzerinden asenkron diske yazılır.

---

### 6. Geliştirme Yol Haritası (WBS)

Geliştirme 6 bağımsız fazda ilerler. Bir fazın **Tamamlanma Kriteri (DoD)** sağlanmadan sonraki faza geçilmez.

#### Faz 1: Sistem Mimarisi, ICD ve Haberleşme Katmanı
* **WP 1.1:** Binary/JSON ICD tanımı, CRC16 doğrulama, `SEQ`/`ACK`/`NACK` ve Heartbeat protokolü.
* **WP 1.2:** MCU tarafı non-blocking parser, deterministik step/PWM döngüsü ve periyodik telemetri yayını.
* **WP 1.3:** `ITransport` arayüzü ve fault-injection destekli `MockRobotTransport` simülatörü.
* **DoD:** PC ile MCU (veya Mock) arasında kayıpsız çift yönlü komut/telemetri akışı ve CRC/timeout testlerinin geçmesi.

#### Faz 2: Çekirdek Masaüstü Uygulaması (MVP) ve Manuel Kontrol
* **WP 2.1:** MVVM/Store yapısı, koyu endüstriyel tema, sabit üst bar (Port, FSM Durumu, Speed Override, Global E-Stop).
* **WP 2.2:** Asenkron I/O worker, öncelikli TX kuyruğu, otomatik COM tarama ve kablo kopma (hot-plug) yönetimi.
* **WP 2.3:** Dead-Man Switch tabanlı Joint Jog paneli, sıralı Homing sekansı, Motor Enable/Sleep ve Gripper kontrolü.
* **DoD:** Tüm eksenlerin arayüzden güvenle sürülmesi, focus kaybında jog'un durması ve <50 ms E-Stop tepkisi.

#### Faz 3: Telemetri Pipeline, Tanılama ve Koruma Katmanı
* **WP 3.1:** Sabit bellekli `RingBuffer` ve 20–30 FPS canlı grafikler (açı, hız, hata, akım/sıcaklık).
* **WP 3.2:** I/O bitmask LED göstergeleri, latched alarm merkezi, alarm katalogu ve seri konsol.
* **WP 3.3:** Şema doğrulamalı `robot_config.json`, `SafetyValidator` (Soft Limits) ve asenkron CSV oturum kaydı.
* **DoD:** 50 Hz telemetri altında sıfır UI donması, soft-limit engellemesi ve temiz CSV dışa aktarımı.

#### Faz 4: Kinematik Motor ve Yörünge Planlayıcı
* **WP 4.1:** Parametrik DH matrisi ve `JointMapper` (step <-> radyan dönüşümü).
* **WP 4.2:** FK, DLS tabanlı IK çözücü, zaman senkronlu `MoveJ` ve LERP/SLERP tabanlı `MoveL`.
* **WP 4.3:** Reachability (IK residual), Jacobian tekillik ve eklem hız sıçraması kontrolleri.
* **DoD:** 1000 rastgele konfigürasyonda FK/IK round-trip testlerinin geçmesi ve Kartezyen hedeflere güvenli hareket.

#### Faz 5: Öğretme (Teach & Playback) ve Görev Yürütme Motoru
* **WP 5.1:** Tiplenmiş görev şeması (AST) ve Waypoint/Program editörü.
* **WP 5.2:** `TaskExecutionEngine` (`STEP`, `SINGLE`, `LOOP`, `PAUSE`, `RESUME`) ve adım bazlı execution timeout.
* **WP 5.3:** Atomic Save/Load proje yönetimi ve Command Pattern tabanlı Undo/Redo yığını.
* **DoD:** Çok adımlı bir senaryonun kaydedilip, yüklenip Step ve Auto modlarda sorunsuz yürütülmesi.

#### Faz 6: 3D Dijital İkiz, Dry-Run Simülasyonu ve Dağıtım
* **WP 6.1:** Optimize edilmiş STL parçalarıyla hiyerarşik Scene Graph (`Base -> J1..J6 -> TCP`), TCP Triad, Ghost Preview ve Trajectory Ribbon.
* **WP 6.2:** `MockRobotTransport` üzerinden 1x–5x hızında Dry-Run önizleme modu.
* **WP 6.3:** Soak test (8–12 saat bellek sızıntısı testi), rolling crash logs (`%APPDATA%\RobotHMI\logs\`) ve Windows installer (`.exe` / `.msi`).
* **DoD:** Canlı 3D takip, uzun süreli kararlılık testlerinin geçmesi ve bağımsız Windows kurulum paketinin üretilmesi.

---

### 7. Test ve Kod Kalitesi Beklentileri

* **Unit Testler:** FK/IK doğruluğu, CRC16, paket bölünme/birleştirme (fragmentation/reassembly), `SafetyValidator` sınır durumları ve görev şeması serileştirme.
* **Entegrasyon & Stres Testleri:** 100 Hz Mock telemetri altında RAM/handle kararlılığı, hareket ortasında bağlantı koparma ve E-Stop gecikme ölçümü.
* **Hata Yönetimi:** Yakalanmayan tüm exception'lar global hook ile loglanmalı ve mümkünse donanıma acil duruş komutu denenmelidir.
