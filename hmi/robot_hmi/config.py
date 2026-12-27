"""Domain: eklem tanımları ve zamanlama sabitleri.

Limit/hız/ivme değerleri firmware/src/config.h ile aynı olmalı; tests/test_firmware_sim.py bunu denetler.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

APP_NAME = "Robot Kol HMI"
APP_VERSION = "1.20.0"
# CI derlemesinde tam sürüm (ör. "1.9.0.12"); boşsa APP_VERSION kullanılır.
BUILD_VERSION = ""
# Ekranda gösterilen ve güncelleme karşılaştırmasında kullanılan TEK sürüm. Her yer bunu okur;
# APP_VERSION yalnızca taban (kurulum betiği ve version_info.txt bununla denetlenir).
VERSION = BUILD_VERSION or APP_VERSION


@dataclass(frozen=True)
class Joint:
    key: str
    name: str
    min_deg: float
    max_deg: float
    max_vel: float      # deg/s, %100 hızda
    max_acc: float      # deg/s^2


# ÖNERİ değerleri: gerçek mekanik aralıklarla güncellenecek
JOINTS = (
    Joint("J1", "Taban", -170.0, 170.0, 30.0, 30.0),
    Joint("J2", "Omuz", -90.0, 90.0, 15.0, 15.0),
    Joint("J3", "Dirsek", -135.0, 135.0, 20.0, 20.0),
)
N_JOINTS = len(JOINTS)

# Redüktör: MakerWorld 95265 "Robot Actuators", büyük boy (20 hatveli helisel dişli), 38.4:1
GEAR_RATIO = 38.4
STEPS_PER_DEG = 200 * 16 * GEAR_RATIO / 360.0

BAUD = 115200
HB_PERIOD_S = 0.200          # PC -> MCU heartbeat
HB_TIMEOUT_S = 1.500         # MCU tarafı
JOG_PERIOD_S = 0.075         # basılı tutulan butonda JOG tick aralığı (50-100 ms)
JOG_TTL_MS = 150
J4_JOG_TTL_MS = 300           # J4 servo jog: arayüz bir an takılınca bilek durup yeniden kalkmasın (firmware üst sınırı 300)
TLM_PERIOD_MS = 20           # 50 Hz telemetri
IO_POLL_S = 0.2              # fw0.18 dijital girişler: IO sorgusu aralığı (I/O sayfası)
# firmware/src/config.h IO_IN_PINS ile aynı sıra (tests/test_io.py denetler): (GPIO, not)
IO_INPUTS = ((35, "boş giriş"), (36, "kart v0.4'te Limit 1"), (39, "boş giriş"))
TLM_STALE_S = 0.5            # bu süre telemetri gelmezse durum bilinmiyor sayılır
UI_FPS = 30
RING_CAPACITY = 50 * 30      # 30 sn @ 50 Hz
TX_QUEUE_LIMIT = 64
LINEAR_MAX_MM_S = 100.0      # MoveL TCP hızı, %100 çarpanda
XYZ_JOG_MAX_MM_S = 60.0      # XYZ jog TCP hızı, %100 çarpanda
MANUAL_TCP_MAX_MM_S = 250.0  # Manuel modda azaltılmış hız: uç (TCP) en çok bu kadar (ISO 10218-1); speedcap.py
TRAJ_DT_MS = 50              # MoveL nokta aralığı
ACC_RISE_S = 0.15            # S-curve: ivmenin tam değere çıkma süresi (jerk sınırı = ivme / bu süre)


def ramp_stop_deg(v: float, a: float, rise_s: float = ACC_RISE_S) -> float:
    """Firmware rampasıyla (fw0.14, kalkış/duruşta S eğrisi) v hızından durana dek kat edilen yol.

    Duruşun son rise_s saniyesinde ivme doğrusal sıfıra iner: s_h = a·T²/6, geçiş hızı v_h = a·T/2.
    """
    v, a = abs(v), max(a, 1e-9)
    if rise_s <= 0:
        return v * v / (2 * a)
    vh, sh = a * rise_s / 2, a * rise_s ** 2 / 6
    if v >= vh:
        return sh + (v * v - vh * vh) / (2 * a)
    t = (2 * rise_s * v / a) ** 0.5
    return a * t ** 3 / (6 * rise_s)
BLEND_MAX_FRAC = 0.45        # köşe yuvarlatma yarıçapı, komşu doğru parçasının en çok bu kadarı
BLEND_DEFAULT_MM = 0.0       # program adımı varsayılanı (0 = köşede tam dur)
TRAJ_MAX_POINTS = 1200       # firmware TRAJ_MAX ile aynı
DEFAULT_SPEED_PCT = 25       # açılışta güvenli hız
SPEED_MIN_PCT, SPEED_MAX_PCT = 10, 100

# Gripper (fw0.11): firmware/src/config.h GRIPPER_* ile aynı olmalı (tests/test_gripper.py denetler)
# Mekanizma: MG90S, kremayer-pinyon. Açılar Arduino Servo.attach(pin, 500, 2400) eşlemesiyle ölçüldü.
GRIPPER_SERVO_US_0DEG, GRIPPER_SERVO_US_180DEG = 500.0, 2400.0
GRIPPER_OPEN_DEG = 40            # tam açık (Berke, Leonardo testi)
GRIPPER_CLOSED_DEG = 175         # tam kapalı; ölçülen 180°'de mekanizma dayanıp servoyu zorlar


def grip_deg_to_us(deg: float) -> int:
    """Servo açısı (0..180) -> darbe µs; firmware gripperDegToUs ile aynı yuvarlama."""
    return int(GRIPPER_SERVO_US_0DEG + deg * (GRIPPER_SERVO_US_180DEG - GRIPPER_SERVO_US_0DEG) / 180.0 + 0.5)


def grip_us_to_deg(us: float) -> float:
    return (us - GRIPPER_SERVO_US_0DEG) * 180.0 / (GRIPPER_SERVO_US_180DEG - GRIPPER_SERVO_US_0DEG)


def grip_pct_to_deg(pct: float, closed_deg: float = GRIPPER_CLOSED_DEG, open_deg: float = GRIPPER_OPEN_DEG) -> float:
    """Açıklık % (0 kapalı, 100 açık) -> servo açısı."""
    return closed_deg + (open_deg - closed_deg) * pct / 100.0


GRIPPER_CLOSED_US = grip_deg_to_us(GRIPPER_CLOSED_DEG)   # 2347
GRIPPER_OPEN_US = grip_deg_to_us(GRIPPER_OPEN_DEG)       # 922
GRIPPER_US_MIN, GRIPPER_US_MAX, GRIPPER_US_MIN_SPAN = 500, 2400, 200
GRIPPER_SPEED_PCT_S = 400.0      # firmware hız sınırı: tam strok 0.25 sn (fw0.15; eskisi 100, servo kesik gidiyordu)
GRIPPER_SLOW_ZONE_PCT = 20.0     # yalnız yavaş istenen kapanışta (GRIP p v, v < tam hız) son %20 kala ...
GRIPPER_SLOW_PCT_S = 25.0        # ... bu hıza düşer: temas yavaş, nesne ezilmez
GRIPPER_SPEED_MIN_PCT_S = 5.0    # GRIP p v: v aralığı 5..GRIPPER_SPEED_PCT_S
GRIPPER_TOUCH_PCT_S = 30.0       # Kontrol > Gripper "Tut": basılıyken bu hızla kapanır, bırakınca durur (15 servoda kesikti)
GRIPPER_TOUCH_LEAD_PCT = 5.0     # "Tut" her tikte hedefi yalnız bu kadar öne alır: arayüz takılırsa
                                 # gripper en fazla ~%5 (0.3 sn) daha kapanıp kendiliğinden durur (dead-man)
GRIPPER_TOL_PCT = 1.0            # program adımı: telemetri hedefe bu kadar yakınsa varıldı
GRIPPER_SETTLE_S = 0.3           # firmware hedefe vardıktan sonra servo mekaniğinin yetişme payı
# Program adımı eskisi gibi ölçülü kapanır (nesne ezilmesin): 100 %/s, son %20 25 %/s. Elle Aç/Kapat tam hızda.
GRIPPER_PROGRAM_PCT_S = 100.0
# süre tahmini (program adımı, en kötü: tam kapanış, son %20 yavaş)
GRIPPER_STEP_S = ((100.0 - GRIPPER_SLOW_ZONE_PCT) / GRIPPER_PROGRAM_PCT_S + GRIPPER_SLOW_ZONE_PCT / GRIPPER_SLOW_PCT_S
                  + GRIPPER_SETTLE_S)

# J4 bilek servosu (fw0.12, MG996R, GPIO23): firmware/src/config.h J4_* ile aynı olmalı (tests/test_j4.py denetler)
# Montaj (Montaj1.STEP): J4 ön kol eksenine paralel döner (roll). Mekanik sınır verilmedi: varsayılan ±90°,
# Ayarlar > J4 kartından daraltılabilir.
J4_MIN_DEG, J4_MAX_DEG = -90.0, 90.0
J4_US_CENTER_DEFAULT = 1500
J4_US_PER_DEG = 2000.0 / 180.0
J4_CENTER_MIN, J4_CENTER_MAX = 1200, 1800
J4_SPAN_MIN_DEG = 10.0
J4_MAX_VEL_DEG_S = 180.0         # %100 hız çarpanında (fw0.15; 60 servoda kesikti)
J4_VEL_MIN_DEG_S = 1.0
# Takım geometrisi (3B görünüm). J4 mil ucu J3 ekseninden 256.5 mm (Montaj1.STEP). Gripper ölçüleri Berke'den
# (16 Ara): taban 50 (çene yönü) x 32 (kalınlık) x 42 (J4 ekseni boyunca), iki çene 35 boy x 15 en x 5 kalınlık.
# Modelin kendisi (MakerWorld, paylaşıma kapalı lisans) repoya girmez; burada yalnız sade kutular çizilir.
J4_FLANGE_FROM_J3_MM = 256.5
J4_HOUSING_MM = (65.0, 42.0)          # J4 yuvası: dış çap, boy (123123.STEP sınır kutusu 65 x 65 x 42)
GRIPPER_BASE_MM = (50.0, 32.0, 42.0)  # genişlik (çene yönü), kalınlık, boy
GRIPPER_JAW_MM = (5.0, 15.0, 35.0)    # kalınlık (çene yönü), en, boy
GRIPPER_MAX_GAP_MM = 40.0             # tam açıkta çeneler arası (tahmin: taban - 2 çene)
TOOL_LEN_MM = GRIPPER_BASE_MM[2] + GRIPPER_JAW_MM[2]   # J4 mil ucundan çene uçlarına (TCP) 77 mm
J4_TOL_DEG = 1.0                 # program adımı: telemetri hedefe bu kadar yakınsa varıldı

# Bilek modülü v3.1 (22 Ara 2026, /robot-kol/bilek-modulu/v3.1): J5 (eğilme) ve J6 (dönme) MG996R servoları.
# Ölçüler J4 servo çerçevesinde (orijin J4 mili ekseninde, J4 servo gövde üstünde; z ön kol boyunca dışarı;
# x servo uzun ekseni = kol düzlemine dik, y = z × x). Firmware: J5_*/J6_* (firmware/src/config.h), tests/test_wrist.py.
J4_TOP_FROM_J3_MM = 251.1             # J3 ekseninden J4 servo gövde üstüne, ön kol boyunca (Montaj1.STEP 22 Ara: 251.06)
J4_HORN_FROM_TOP_MM = round(J4_FLANGE_FROM_J3_MM - J4_TOP_FROM_J3_MM, 2)   # 5.4: bileksiz kolda gripper J4 korna yüzünde
WRIST_J5_HEIGHT_MM = 41.0             # J5 ekseni J4 servo üstünden (J5 ekseni J4 eksenini keser)
WRIST_J6_OFFSET_MM = 66.25            # J6 ekseni J5 ekseni boyunca J4 ekseninden yana kaçık (J6 J5'i keser)
WRIST_FLANGE_MM = 80.75               # flanş yüzü J4 servo üstünden (v3.1, rulmansız; v4 rulmanlı 85.75)
WRIST_FLANGE_V4_MM = 85.75
J5_MIN_DEG, J5_MAX_DEG = -90.0, 90.0  # bilek modülü J5'te ±180° çarpmıyor; sınır servonun 180°'si
J6_MIN_DEG, J6_MAX_DEG = -90.0, 90.0
J4_SETTLE_S = 0.3

LATCHED_STATES = ("ESTOP", "FAULT_COMM", "FAULT_DRV")
MOTION_STATES = ("MOVING", "JOGGING")


def data_dir() -> str:
    """Kullanıcı verisi: %APPDATA%\\RobotHMI (testlerde ROBOT_HMI_DATA ile değiştirilir)."""
    base = os.environ.get("ROBOT_HMI_DATA")
    if not base:
        root = os.environ.get("APPDATA") or os.path.expanduser("~/.local/share")
        base = os.path.join(root, "RobotHMI")
    os.makedirs(base, exist_ok=True)
    return base
