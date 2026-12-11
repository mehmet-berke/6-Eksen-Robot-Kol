# CLAUDE.md — Robot Kol Windows HMI & Kontrol Uygulaması

Bu dosya, Windows tabanlı Robot Kol Kontrol Arayüzü (HMI) projesinin mimari kurallarını, haberleşme standartlarını, güvenlik zorunluluklarını ve aşamalı iş planını tanımlar. Tüm kod geliştirme, refactoring ve test süreçlerinde bu belgedeki prensiplere kesin olarak uyulmalıdır.

---

## 1. Proje Özeti ve Amaç

Bu proje, çok eksenli bir robot kolu Windows üzerinden güvenli şekilde kontrol etmek, gerçek zamanlı telemetri verilerini izlemek, kinematik hesaplamalarla Kartezyen hareket sağlamak, görev (Teach & Playback) yürütmek ve 3D dijital ikiz ile simülasyon yapmak için geliştirilen masaüstü uygulamasıdır.

**Temel Tasarım Felsefesi:**
* **Güvenlik Öncelikli (Safety-First):** E-Stop, Heartbeat, Soft Limits ve Dead-Man Switch mekanizmaları opsiyonel değil, çekirdek gereksinimdir.
* **Deterministik ve Donmayan Arayüz:** I/O, kinematik ve disk işlemleri UI thread'inden tamamen izoledir.
* **Donanım Bağımsızlık:** Tüm haberleşme `ITransport` soyutlaması üzerinden yürür; gerçek donanım olmadan `MockRobotTransport` ile tam simülasyon (Dry-Run) yapılabilir.

---

## 2. Mimari ve Thread Topolojisi (KATI KURALLAR)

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

## 3. Zorunlu Güvenlik ve HMI Kuralları

Kod üretirken aşağıdaki mekanizmalar **asla** bypass edilmemelidir:

* **Global E-Stop:** Her ekranda sabit, `Space`/`ESC` global event filter'ına bağlıdır. Tetiklendiğinde: (1) Task Runner durdurulur, (2) TX kuyruğu temizlenir (flush), (3) `P0` öncelikli `CMD_ESTOP` art arda gönderilir.
* **Heartbeat / Watchdog:** PC her `200 ms`'de bir `CMD_HEARTBEAT` gönderir. MCU `600 ms` sinyal almazsa `FAULT_COMM_TIMEOUT` durumuna geçip kontrollü duruş/fren uygular.
* **Dead-Man Switch (Hold-to-Jog):** Manuel sürüşte "sonsuza kadar dön" komutu gönderilmez. Buton basılı kaldıkça her `50–100 ms`'de `CMD_JOG_TICK(axis, vel, ttl_ms=150)` gönderilir. `MouseRelease`, `KeyRelease` veya `WindowFocusOut` anında `CMD_STOP` basılır.
* **Speed Override (%10–%100):** Tüm hareket komutlarının hız ve ivme parametreleri global hız çarpanıyla ölçeklenir.
* **Safety Gate:** `ITransport`'a inen her hareket komutu önce `SafetyValidator` filtresinden (Soft Limits, Reachability, Singularity) geçer.
* **Latched Alarms:** `CRITICAL` alarmlar sebep ortadan kalksa bile kilitli kalır; kullanıcı `CMD_CLEAR_FAULT` tetiklemeden yeni hareket komutları bloke edilir.

---

## 4. Haberleşme Protokolü (ICD) Özeti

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

## 5. Veri, Kinematik ve Dosya Standartları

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

## 6. Geliştirme Yol Haritası (WBS)

Geliştirme 6 bağımsız fazda ilerler. Bir fazın **Tamamlanma Kriteri (DoD)** sağlanmadan sonraki faza geçilmez.

### Faz 1: Sistem Mimarisi, ICD ve Haberleşme Katmanı
* **WP 1.1:** Binary/JSON ICD tanımı, CRC16 doğrulama, `SEQ`/`ACK`/`NACK` ve Heartbeat protokolü.
* **WP 1.2:** MCU tarafı non-blocking parser, deterministik step/PWM döngüsü ve periyodik telemetri yayını.
* **WP 1.3:** `ITransport` arayüzü ve fault-injection destekli `MockRobotTransport` simülatörü.
* **DoD:** PC ile MCU (veya Mock) arasında kayıpsız çift yönlü komut/telemetri akışı ve CRC/timeout testlerinin geçmesi.

### Faz 2: Çekirdek Masaüstü Uygulaması (MVP) ve Manuel Kontrol
* **WP 2.1:** MVVM/Store yapısı, koyu endüstriyel tema, sabit üst bar (Port, FSM Durumu, Speed Override, Global E-Stop).
* **WP 2.2:** Asenkron I/O worker, öncelikli TX kuyruğu, otomatik COM tarama ve kablo kopma (hot-plug) yönetimi.
* **WP 2.3:** Dead-Man Switch tabanlı Joint Jog paneli, sıralı Homing sekansı, Motor Enable/Sleep ve Gripper kontrolü.
* **DoD:** Tüm eksenlerin arayüzden güvenle sürülmesi, focus kaybında jog'un durması ve <50 ms E-Stop tepkisi.

### Faz 3: Telemetri Pipeline, Tanılama ve Koruma Katmanı
* **WP 3.1:** Sabit bellekli `RingBuffer` ve 20–30 FPS canlı grafikler (açı, hız, hata, akım/sıcaklık).
* **WP 3.2:** I/O bitmask LED göstergeleri, latched alarm merkezi, alarm katalogu ve seri konsol.
* **WP 3.3:** Şema doğrulamalı `robot_config.json`, `SafetyValidator` (Soft Limits) ve asenkron CSV oturum kaydı.
* **DoD:** 50 Hz telemetri altında sıfır UI donması, soft-limit engellemesi ve temiz CSV dışa aktarımı.

### Faz 4: Kinematik Motor ve Yörünge Planlayıcı
* **WP 4.1:** Parametrik DH matrisi ve `JointMapper` (step <-> radyan dönüşümü).
* **WP 4.2:** FK, DLS tabanlı IK çözücü, zaman senkronlu `MoveJ` ve LERP/SLERP tabanlı `MoveL`.
* **WP 4.3:** Reachability (IK residual), Jacobian tekillik ve eklem hız sıçraması kontrolleri.
* **DoD:** 1000 rastgele konfigürasyonda FK/IK round-trip testlerinin geçmesi ve Kartezyen hedeflere güvenli hareket.

### Faz 5: Öğretme (Teach & Playback) ve Görev Yürütme Motoru
* **WP 5.1:** Tiplenmiş görev şeması (AST) ve Waypoint/Program editörü.
* **WP 5.2:** `TaskExecutionEngine` (`STEP`, `SINGLE`, `LOOP`, `PAUSE`, `RESUME`) ve adım bazlı execution timeout.
* **WP 5.3:** Atomic Save/Load proje yönetimi ve Command Pattern tabanlı Undo/Redo yığını.
* **DoD:** Çok adımlı bir senaryonun kaydedilip, yüklenip Step ve Auto modlarda sorunsuz yürütülmesi.

### Faz 6: 3D Dijital İkiz, Dry-Run Simülasyonu ve Dağıtım
* **WP 6.1:** Optimize edilmiş STL parçalarıyla hiyerarşik Scene Graph (`Base -> J1..J6 -> TCP`), TCP Triad, Ghost Preview ve Trajectory Ribbon.
* **WP 6.2:** `MockRobotTransport` üzerinden 1x–5x hızında Dry-Run önizleme modu.
* **WP 6.3:** Soak test (8–12 saat bellek sızıntısı testi), rolling crash logs (`%APPDATA%\RobotHMI\logs\`) ve Windows installer (`.exe` / `.msi`).
* **DoD:** Canlı 3D takip, uzun süreli kararlılık testlerinin geçmesi ve bağımsız Windows kurulum paketinin üretilmesi.

---

## 7. Test ve Kod Kalitesi Beklentileri

* **Unit Testler:** FK/IK doğruluğu, CRC16, paket bölünme/birleştirme (fragmentation/reassembly), `SafetyValidator` sınır durumları ve görev şeması serileştirme.
* **Entegrasyon & Stres Testleri:** 100 Hz Mock telemetri altında RAM/handle kararlılığı, hareket ortasında bağlantı koparma ve E-Stop gecikme ölçümü.
* **Hata Yönetimi:** Yakalanmayan tüm exception'lar global hook ile loglanmalı ve mümkünse donanıma acil duruş komutu denenmelidir.