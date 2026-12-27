"""Kullanıcı rolleri (fark analizi #7): Operatör ve Mühendis, Mühendis PIN'le.

Operatör: bağlanır, referans alır, jog yapar, program çalıştırır, alarm temizler.
Mühendis: ayrıca kinematik / takım / hareket ayarlarını kaydeder, kalibrasyonu ayara yazar, home pozunu
değiştirir, firmware yükler, yedekten geri yükler, seri konsoldan ham komut gönderir, I/O zorlar.

Uygulama her açılışta Operatör başlar. Otomatik moda geçince ve 10 dakika hiç dokunulmazsa
Mühendis kendiliğinden Operatör'e döner. PIN düz saklanmaz: PBKDF2-SHA256 (tuzlu) özeti hmi.ini'de.
Bu bir kullanım kilidi, siber güvenlik önlemi değil: veri klasörüne erişen PIN'i silebilir.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from typing import Optional

OPERATOR, ENGINEER = "OPERATOR", "ENGINEER"
ROLE_TEXT = {OPERATOR: "OPERATÖR", ENGINEER: "MÜHENDİS"}
START_ROLE = OPERATOR              # açılış rolü (testler conftest'te Mühendis yapar)
PIN_PREF = "auth/pin"              # hmi.ini anahtarı (yedeğe girmez)
PIN_MIN, PIN_MAX = 4, 8
ENGINEER_IDLE_S = 600              # bu kadar dokunulmazsa Operatör'e dön
PBKDF2_ROUNDS = 120_000
SAFE_CONSOLE = ("ESTOP", "STOP", "STAT", "CLEAR")   # Operatör'ün seri konsoldan gönderebildikleri


def needs_engineer(action: str) -> str:
    return f"Mühendis yetkisi gerekir: {action}"


def pin_problem(pin: str) -> str:
    """PIN kuralı: 4–8 rakam. Uygunsa boş metin."""
    if not pin.isdigit() or not (PIN_MIN <= len(pin) <= PIN_MAX):
        return f"PIN {PIN_MIN}–{PIN_MAX} rakam olmalı"
    if len(set(pin)) == 1:
        return "PIN tek rakamın tekrarı olamaz (ör. 0000)"
    return ""


def hash_pin(pin: str, salt: Optional[bytes] = None, rounds: int = PBKDF2_ROUNDS) -> str:
    salt = salt if salt is not None else os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${dk.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, rounds, salt, want = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), int(rounds))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(dk.hex(), want)
