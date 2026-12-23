"""Hata kodu kataloğu: cihaz ve arayüz alarmlarının numaralı kodu, Türkçe sebebi ve çözümü.

Tek kaynak: arayüzün her yerinde (alarm bandı, Olaylar sayfası, günlük) aynı metin kullanılır.
Kod grupları:  E1xx güvenlik · E2xx hareket/limit · E3xx haberleşme · E4xx sürücü/motor · E5xx arayüz
Uyarılar (kilitlemez) W ile başlar.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class Fault:
    code: str          # E201
    key: str           # cihazın gönderdiği kod (ALARM/WARN satırındaki)
    level: str         # error | warn
    title: str         # kısa başlık
    cause: str         # neden oldu
    remedy: str        # ne yapmalı

    @property
    def priority(self) -> str:
        """Öncelik: kritik (kilitler, CLEAR FAULT ister) · uyarı (kilitlemez) · bilgi."""
        return PRIORITY.get(self.level, "bilgi")


# Öncelik adları ve sırası (alarm listesi kritik olanı üstte gösterir)
PRIORITY = {"error": "kritik", "warn": "uyarı", "info": "bilgi"}
PRIORITY_ORDER = ("kritik", "uyarı", "bilgi")
PRIORITY_UPPER = {"kritik": "KRİTİK", "uyarı": "UYARI", "bilgi": "BİLGİ"}   # str.upper() Türkçe İ'yi bilmez


_LIST = (
    # --- güvenlik -------------------------------------------------------
    Fault("E101", "ESTOP", "error", "Acil durdurma etkin",
          "Yazılım veya fiziksel E-STOP tetiklendi; hareket anında kesildi.",
          "Tehlikeyi giderin, butonu bırakın, CLEAR FAULT'a basın, motorları açın ve yeniden home alın."),
    Fault("W101", "POWER_LOSS", "warn", "Enerji hareket sırasında kesilmiş",
          "Cihaz son kapanışında duruyor değildi: saklı poz güvenilmez, kol kaymış olabilir.",
          "Kolu gözle kontrol edin, istediğiniz poza getirip 'Burayı home yap' ile referansı yeniden alın."),
    # --- hareket / limit ------------------------------------------------
    Fault("E201", "SOFT_LIMIT_TRIP", "error", "Yazılım limiti aşıldı",
          "Eklem limitin ötesine geçti: adım kaybı, elle zorlama veya yanlış referans.",
          "CLEAR FAULT, motorları açın, eklemi aralığa geri jog'layın ve home alın. Yinelerse Vref'i artırın "
          "veya hızı düşürün."),
    Fault("W201", "HOME_LOST", "warn", "Referans kayboldu",
          "Tork kesildi veya rampasız duruş oldu: konum artık güvenilmez.",
          "Kolu bilinen poza getirip yeniden home alın."),
    Fault("W202", "LIMIT_NEAR", "warn", "Limit yakın: yavaşlatıldı",
          "Eklem yazılım limitinin son derecelerinde; hız kendiliğinden kısıldı.",
          "Ters yöne jog yapın. Gerçek mekanik aralık farklıysa limitleri Ayarlar'dan güncelleyin."),
    # --- haberleşme -----------------------------------------------------
    Fault("E301", "FAULT_COMM_TIMEOUT", "error", "Haberleşme zaman aşımı",
          "Cihaz 600 ms heartbeat alamadı ve kontrollü duruş yaptı (tork korunur).",
          "USB kablosunu ve portu kontrol edin, yeniden bağlanıp CLEAR FAULT'a basın."),
    Fault("E302", "LINK_LOST", "error", "Bağlantı koptu",
          "Seri port kapandı: kablo çekildi veya cihaz yeniden başladı.",
          "Kabloyu takıp Bağlan'a basın, CLEAR FAULT'tan sonra home alın."),
    Fault("E303", "DEVICE_RESET", "error", "Cihaz yeniden başladı",
          "ESP32 reset oldu (brown-out, reset butonu, USB kesintisi): referans kayboldu.",
          "CLEAR FAULT, motorları açın, home alın. Yinelerse besleme ve USB kablosunu kontrol edin."),
    # --- sürücü / motor -------------------------------------------------
    Fault("E401", "STEPPER_INIT", "error", "Step sürücü başlatılamadı",
          "Firmware adım üreticisini kuramadı (pin çakışması veya donanım hatası).",
          "Cihazı yeniden başlatın; sürmesi hâlinde pin haritasını ve firmware sürümünü kontrol edin."),
    Fault("E402", "DRIVER_FAULT", "error", "Sürücü arıza bildirdi (DIAG)",
          "TMC2209 aşırı sıcaklık, kısa devre veya açık bobin bildirdi; sürücüler kapatıldı.",
          "Motor kablosunu ve bobin çiftlerini kontrol edin, sürücü soğumasını bekleyin, Vref'i düşürün."),
    Fault("E403", "MOTION_TIMEOUT", "error", "Hareket zamanında bitmedi",
          "Eklem beklenen sürede hedefe varamadı: motor sıkıştı, bobin kopuk veya sürücü enerjisiz.",
          "24 V'u, motor fişini ve mekanik takılmayı kontrol edin; sonra CLEAR FAULT ve home."),
    Fault("E404", "STEP_MISMATCH", "error", "Hedefe varılamadı (adım kaybı)",
          "Hareket bitti ama konum hedeften saptı: adım kaybı veya sürücü komutu yutuldu.",
          "Hızı/ivmeyi düşürün veya Vref'i artırın (en fazla 1.2 A RMS), ardından home alın."),
    # --- arayüz ---------------------------------------------------------
    Fault("E501", "HMI_FAULT", "error", "Arayüz iç hatası",
          "Beklenmeyen bir hata oluştu; güvenlik için acil duruş gönderildi.",
          "Olaylar sayfasındaki satırı ve logs\\hmi.log dosyasını saklayın, arayüzü yeniden başlatın."),
)

BY_KEY: Dict[str, Fault] = {f.key: f for f in _LIST}
BY_CODE: Dict[str, Fault] = {f.code: f for f in _LIST}


def lookup(key: str) -> Optional[Fault]:
    return BY_KEY.get(key.split(" ", 1)[0].upper())


def describe(key: str, detail: str = "") -> str:
    """Alarm bandı ve olay satırı metni: 'E201 · J2 yazılım limiti aşıldı' gibi."""
    f = lookup(key)
    d = detail.strip()
    if f is None:
        return f"{key} {d}".strip()
    return f"{f.code} · {f.title}" + (f" ({d})" if d else "")


def all_faults() -> tuple:
    """Katalogdaki her kod, kod sırasıyla (Olaylar > Alarm kodları tablosu)."""
    return tuple(sorted(_LIST, key=lambda f: (f.code[0] != "E", f.code)))


def priority(key: str) -> str:
    """Bilinmeyen kod kritik sayılır: cihazdan gelen tanımsız alarm da kilitler."""
    f = lookup(key)
    return f.priority if f else "kritik"


def explain(key: str, detail: str = "") -> dict:
    """Alarm kartının üç satırı: ne oldu / neden olabilir / ne yapmalı (+ kod ve öncelik)."""
    f = lookup(key)
    d = detail.strip()
    if f is None:
        return {"code": key.split(" ", 1)[0].upper(), "priority": "kritik",
                "what": f"{key} {d}".strip(), "cause": "Katalogda olmayan bir cihaz kodu.",
                "remedy": "Olaylar sayfasındaki seri konsolu ve Markdown raporu saklayın; CLEAR FAULT deneyin."}
    return {"code": f.code, "priority": f.priority, "what": f.title + (f" ({d})" if d else ""),
            "cause": f.cause, "remedy": f.remedy}


def remedy(key: str) -> str:
    f = lookup(key)
    return f.remedy if f else ""


def cause(key: str) -> str:
    f = lookup(key)
    return f.cause if f else ""
