# Firmware (ESP32)

PlatformIO, Arduino framework. Kütüphaneler: FastAccelStepper (donanım darbe üretimi), ESP32Servo.

> **Durum:** İskelet. Henüz derlenmedi ve donanımda test edilmedi. Pin haritası ve limitler **öneri**, `src/config.h` içinde.

## Derleme ve yükleme

```bash
cd firmware
pio run -t upload
pio device monitor        # 115200
```

## Davranış

- Açılışta sürücüler kapalı (EN = HIGH), durum `NEEDS_HOME`.
- Enkoder ve limit switch olmadığı için homing elle yapılır: `EN 1` → joystick veya `JOG` ile eklemleri sıfır poza getir → `ZERO`.
- `ZERO` öncesi soft limit ve `MOVEJ` devre dışıdır (konum bilinmiyor).
- Joystick: Y ekseni seçili eklemi sürer, buton eklemi seçer (J1 → J6 döngüsü). Joystick bırakılınca 150 ms içinde durur.
- Jog "dead-man" mantığındadır: her `JOG` komutu bir TTL (varsayılan 150 ms, en fazla 300 ms) verir, yenilenmezse eklem durur.
- Heartbeat: ilk `HB` alındıktan sonra 600 ms sinyal gelmezse `FAULT_COMM`, kontrollü duruş (tork tutulur).
- `ESTOP` anında durdurur, alarm kilitlidir. `CLEAR` olmadan hareket komutları reddedilir.
- Servolar 60 °/s hızla yumuşatılır (akım sıçramasını azaltmak için). Açılışta servolar 90°'ye gider.

## Seri komutlar (satır sonu `\n`)

| Komut | Açıklama |
|---|---|
| `HB` | Heartbeat (yanıt yok), 200 ms'de bir gönder |
| `ESTOP` | Acil durdur, kilitler |
| `STOP` | Kontrollü dur |
| `CLEAR` | Kilitli alarmı temizle |
| `EN 0/1` | Sürücüleri kapat/aç |
| `ZERO` | Mevcut step eklem konumunu 0° yap, homing tamam |
| `SPEED p` | Hız çarpanı %10–%100 |
| `JOG j v [ttl]` | j = 1..6, v = -1..1 (hız oranı), ttl ms (yanıt yok) |
| `MOVEJ a1 a2 a3 [a4 a5 g]` | Derece cinsinden eklem hedefi, J1–J3 aynı anda varır |
| `SERVO k açı` | k = 4, 5, 6 (J4, J5, Gripper) |
| `STAT` | Durum satırı |
| `TLM ms` | Periyodik telemetri (0 = kapalı), biçim: `T,ms,durum,j1,j2,j3,s4,s5,g` |

Yanıtlar: `OK <komut>` veya `ERR <sebep>` (`LATCHED`, `NOT_HOMED`, `DISABLED`, `SOFT_LIMIT`, `SERVO_LIMIT`, `JOINT`, `ARGS`, `UNKNOWN`). Alarmlar `ALARM ...` satırıdır.

## Adım hesabı

200 adım/tur × 16 mikroadım × 38.4 / 360 = **341.333 adım/derece** (J1–J3).

## Yapılacaklar

- [ ] Derleme ve ilk donanım testi (önce motorsuz, sonra tek eksen).
- [ ] TMC2209 Vref ayarı, dönüş yönleri (`DIR_INVERT`).
- [ ] Gerçek eklem limitleri ve hız/ivme değerleri.
- [ ] HMI protokolü (`hmi/CLAUDE.md`) ile uyum: şu an satır tabanlı ASCII, binary ICD sonra.
- [ ] Ters kinematik (tasarım bittikten sonra).
- [ ] Donanım E-Stop butonu bağlanınca `HW_ESTOP_ENABLED = true`.
