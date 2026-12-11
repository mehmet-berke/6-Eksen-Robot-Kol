# Robot Kol HMI (Prototip 1: J1–J3)

Windows masaüstü kontrol arayüzü. Python 3.10+ ve PySide6. Mimari ve güvenlik kuralları: [`CLAUDE.md`](CLAUDE.md).

## Çalıştırma (Windows)

1. [Python 3.10+](https://www.python.org/downloads/) kur (kurulumda **"Add python.exe to PATH"** işaretli olsun).
2. `hmi/run_hmi.bat` dosyasına çift tıkla. İlk çalıştırmada sanal ortam ve bağımlılıklar otomatik kurulur.
3. Donanım olmadan denemek için üst bardaki port listesinden **MOCK** seçip **Bağlan**. Ya da `run_hmi.bat --mock`.

Elle: `cd hmi && python -m venv .venv && .venv\Scripts\pip install -r requirements.txt && .venv\Scripts\python -m robot_hmi`

## Tek dosya .exe oluşturma (Windows)

Kaynak kurmadan çalışan tek bir `RobotHMI.exe` istersen:

1. `hmi/build_exe.bat` dosyasına çift tıkla.
2. Betik sanal ortamı, bağımlılıkları ve PyInstaller'ı kurar, sonra exe'yi derler (birkaç dakika sürer, ~90 MB).
3. Biter bitmez `dist` klasörü açılır. **`dist\RobotHMI.exe`** çift tıkla ve kullan; Python kurulu olmayan Windows'ta da çalışır.

Not: exe yalnızca Windows'ta Windows için derlenir; hazır exe repoda tutulmaz (her derlemede yeniden üretilir).

## Gerçek robota bağlanma

1. ESP32'ye `firmware/` yüklü olmalı (115200 baud).
2. Port listesinden ESP32'nin COM portunu seç, **Bağlan**.
3. **Motorlar** düğmesiyle sürücüleri aç.
4. Homing: kolu jog düğmeleriyle (veya firmware'deki joystick ile) sıfır pozisyona getir, **ZERO**'ya bas.
5. Sonra **MoveJ** ile açı hedefi ver.

## Arayüz

| Bölüm | İşlev |
|---|---|
| Üst bar | Port, bağlantı, FSM durumu, telemetri Hz, hız çarpanı (%10–100), **E-STOP** |
| Eklem Jog | J1–J3 basılı-tut butonları, açı göstergesi, limit çubuğu |
| Kontrol | Motor aç/kapa, ZERO, STOP, CLEAR FAULT |
| Eklem Hedefi | MoveJ, SafetyValidator engel sebebini gösterir |
| 3B Dijital İkiz | Robotun gerçek link ölçüleriyle 3B modeli, motorlarla 1:1, hedef önizleme (ghost), TCP izi; fare ile döndür/yakınlaş |
| Kartezyen hedef | X,Y,Z gir → ters kinematik → MoveJ; dirsek yukarı/aşağı |
| Canlı grafik | Son 10 sn eklem açıları (ayrı sekme) |
| Alarmlar | Kilitli alarmlar, CLEAR FAULT'a kadar hareket bloke |
| Seri konsol | Ham trafik ve komut girişi (hareket komutları Safety Gate'ten geçer) |
| Simülasyon menüsü | MOCK'ta heartbeat düşürme ve kablo çekme (fault injection) |

## Güvenlik davranışları

- **E-STOP:** `Esc` her zaman, `Space` metin girişi dışında. Görev durdurma → TX kuyruğu temizleme → 3x `ESTOP` (P0).
- **Dead-man jog:** Buton basılıyken 75 ms'de bir `JOG` (TTL 150 ms). Buton bırakılınca, pencere odağı kaybolunca veya limit/alarm olunca `STOP`.
- **Heartbeat:** 200 ms'de bir `HB`. Firmware 600 ms alamazsa `FAULT_COMM` (kontrollü duruş, tork tutulur).
- **Kilitli alarm:** `ESTOP`, `FAULT_COMM`, bağlantı kopması. `CLEAR FAULT` olmadan hareket yok.
- **Kablo kopması:** Algılanır, alarm verilir, port listesi 2 sn'de bir yenilenir, yeniden bağlanabilirsin.
- Yakalanmayan hatalar `%APPDATA%\RobotHMI\logs\hmi.log` dosyasına yazılır ve acil duruş denenir.

## Kinematik ve 3B ikiz

- **Model:** 3R eklemli kol (`kinematics.py`, saf numpy). İleri kinematik (FK) ve
  analitik ters kinematik (IK, dirsek yukarı/aşağı, mevcut açıya en yakın çözüm).
- **Parametreler:** `assets/robot_config.json` — `h1` (taban→omuz), `l2` (J2→J3),
  `l3` (J3→TCP) ve eklem yön/ofset eşleştirmesi. Varsayılanlar STEP'ten alındı,
  `l3` ve ZERO duruşu tasarım kesinleşince güncellenecek (**öneri**).
- **3B ikiz:** `viewer3d.py` — OpenGL'siz yazılımsal çizim (her Windows'ta çalışır).
  Telemetriyi okur, FK ile kolu kurar, motorlarla 1:1 hareket eder.
- **Gerçek STL'yi giydirme:** `assets/meshes/README.md`.
- IK, gönderilmeden önce `SafetyValidator`'dan geçer (limit/enable/homing).

## Katmanlar

```
robot_hmi/
  config.py       Domain: eklem limitleri, zamanlamalar
  kinematics.py   FK / analitik IK (3R), robot_config yükleme
  protocol.py     ASCII protokol (ileride binary ICD + CRC16)
  safety.py       SafetyValidator (soft limit, kilit, enable)
  store.py        RobotStateStore (immutable snapshot), RingBuffer, LogBuffer
  transport.py    ITransport, SerialTransport, MockRobotTransport
  controller.py   I/O worker thread, öncelikli TX kuyruğu, heartbeat, alarm
  ui/             PySide6 arayüz + scene3d/viewer3d (yazılımsal 3B)
  assets/         robot_config.json, meshes/
tests/            pytest (protokol, kuyruk, mock FSM, safety, uçtan uca)
```

## Testler

`run_tests.bat` veya `python -m pytest -q tests`

## Kapsam dışı (sonraki fazlar)

Binary ICD/CRC16, Teach & Playback, CSV oturum kaydı, gerçek STL giydirme, installer, MoveL (düz çizgi). Servo/gripper prototip 1'de yok.
