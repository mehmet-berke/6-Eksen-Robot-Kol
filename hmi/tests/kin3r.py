"""Eski 3R testleri için kol modeli: bilek ve takım yok, TCP = J3 + l3 (ön kol boyunca).

HMI 1.12.0'da l3'ün anlamı değişti (J3 -> J4 servo üstü) ve bilek modülü varsayılan oldu. Bu testler 3R
matematiğini (analitik IK, MoveL, çalışma hacmi, kalibrasyon) sabit sayılarla sınar; bilekli model test_wrist.py'de.
"""
from robot_hmi.kinematics import KinematicModel, WristGeometry

BARE = WristGeometry(enabled=False, horn=0.0, tool=0.0)


def KM(**kw) -> KinematicModel:
    kw.setdefault("wrist", BARE)
    kw.setdefault("l3", 333.5)
    return KinematicModel(**kw)
