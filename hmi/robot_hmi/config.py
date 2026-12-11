"""Domain: eklem tanımları ve zamanlama sabitleri (firmware/src/config.h ile aynı tutulmalı)."""
from dataclasses import dataclass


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

BAUD = 115200
HB_PERIOD_S = 0.200          # PC -> MCU heartbeat
HB_TIMEOUT_S = 0.600         # MCU tarafı
JOG_PERIOD_S = 0.075         # basılı tutulan butonda JOG tick aralığı (50-100 ms)
JOG_TTL_MS = 150
TLM_PERIOD_MS = 20           # 50 Hz telemetri
UI_FPS = 30                  # arayüz yenileme
RING_CAPACITY = 50 * 30      # 30 sn @ 50 Hz
TX_QUEUE_LIMIT = 64

LATCHED_STATES = ("ESTOP", "FAULT_COMM")
