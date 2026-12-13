"""Domain: eklem tanımları ve zamanlama sabitleri.

Limit/hız/ivme değerleri firmware/src/config.h ile aynı olmalı; tests/test_firmware_sim.py bunu denetler.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

APP_NAME = "Robot Kol HMI"
APP_VERSION = "1.9.0"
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
    Joint("J1", "Taban", -170.0, 170.0, 30.0, 60.0),
    Joint("J2", "Omuz", -90.0, 90.0, 15.0, 30.0),
    Joint("J3", "Dirsek", -135.0, 135.0, 20.0, 40.0),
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
TLM_PERIOD_MS = 20           # 50 Hz telemetri
TLM_STALE_S = 0.5            # bu süre telemetri gelmezse durum bilinmiyor sayılır
UI_FPS = 30
RING_CAPACITY = 50 * 30      # 30 sn @ 50 Hz
TX_QUEUE_LIMIT = 64
LINEAR_MAX_MM_S = 100.0      # MoveL TCP hızı, %100 çarpanda
XYZ_JOG_MAX_MM_S = 60.0      # XYZ jog TCP hızı, %100 çarpanda
TRAJ_DT_MS = 50              # MoveL nokta aralığı
ACC_RISE_S = 0.15            # S-curve: ivmenin tam değere çıkma süresi (jerk sınırı = ivme / bu süre)
BLEND_MAX_FRAC = 0.45        # köşe yuvarlatma yarıçapı, komşu doğru parçasının en çok bu kadarı
BLEND_DEFAULT_MM = 0.0       # program adımı varsayılanı (0 = köşede tam dur)
TRAJ_MAX_POINTS = 1200       # firmware TRAJ_MAX ile aynı
DEFAULT_SPEED_PCT = 25       # açılışta güvenli hız
SPEED_MIN_PCT, SPEED_MAX_PCT = 10, 100

# Gripper (fw0.11): firmware/src/config.h GRIPPER_* ile aynı olmalı (tests/test_gripper.py denetler)
GRIPPER_SPEED_PCT_S = 100.0      # firmware hız sınırı: tam strok 1 sn
GRIPPER_CLOSED_US = 1000         # varsayılan servo darbesi (kapalı / açık); Ayarlar > Gripper'dan değişir
GRIPPER_OPEN_US = 2000
GRIPPER_US_MIN, GRIPPER_US_MAX, GRIPPER_US_MIN_SPAN = 500, 2500, 200
GRIPPER_TOL_PCT = 1.0            # program adımı: telemetri hedefe bu kadar yakınsa varıldı
GRIPPER_SETTLE_S = 0.3           # firmware hedefe vardıktan sonra servo mekaniğinin yetişme payı
GRIPPER_STEP_S = 100.0 / GRIPPER_SPEED_PCT_S + GRIPPER_SETTLE_S   # süre tahmini (en kötü: tam strok)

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
