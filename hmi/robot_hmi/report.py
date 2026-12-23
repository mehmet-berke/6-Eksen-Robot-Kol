"""Markdown rapor üretimi: olay geçmişi ve kalibrasyon sonucu.

Rapor, kullanıcının yardım isterken gönderebileceği tek dosyadır: sürüm, bağlantı durumu,
kinematik model, olay geçmişi ve (varsa) kalibrasyon ölçümleri. Saf metin üretir; dosyaya
yazma `kinematics.atomic_write_text` ile yapılır.
"""
from __future__ import annotations

import os
import platform
import sys
import time
from typing import Dict, Iterable, List, Optional, Sequence

from .calibration import CalibrationResult, limit_delta
from .config import APP_NAME, VERSION, GEAR_RATIO, JOINTS, STEPS_PER_DEG, data_dir
from .kinematics import KinematicModel, atomic_write_text

LEVEL_TR = {"info": "Bilgi", "ok": "Tamam", "warn": "Uyarı", "error": "Hata"}
UNVERIFIED = ("Bu değerler henüz gerçek donanımda doğrulanmadı: pin haritası, eklem limitleri "
              "ve hızları, redüktör oranı, `l3` ve yanal ofset.")


def _ts(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def _escape(text: str) -> str:
    """Tablo hücresinde satır sonu ve dikey çizgi raporu bozmasın."""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def events_table(events: Iterable, limit: int = 500) -> List[str]:
    rows = list(events)[-limit:]
    if not rows:
        return ["Olay kaydı yok."]
    out = ["| Saat | Tür | Mesaj |", "|---|---|---|"]
    out += [f"| {_ts(e.ts)} | {LEVEL_TR.get(e.level, e.level)} | {_escape(e.text)} |" for e in rows]
    return out


def model_table(model: KinematicModel) -> List[str]:
    out = ["| Parametre | Değer |", "|---|---|"]
    for key, text in (("h1", "Taban → omuz (J2)"), ("a1", "Omuz yatay ofseti"),
                      ("lateral", "Yanal ofset"), ("l2", "Üst kol J2 → J3"),
                      ("l3", "Ön kol J3 → J4 servo üstü"), ("floor_z", "Zemin"), ("clearance", "Zemin payı")):
        out.append(f"| {text} (`{key}`) | {getattr(model, key):.1f} mm |")
    for j, m in zip(JOINTS, model.maps):
        out.append(f"| {j.key} yön / ofset | {'+' if m.sign > 0 else '−'} / {m.offset_deg:+.2f}° |")
    out.append(f"| Home pozu | {', '.join(f'{a:+.2f}°' for a in model.home)} |")
    return out


def calibration_section(cal: CalibrationResult) -> List[str]:
    out: List[str] = []
    if cal.ratios:
        out += ["### Redüktör oranı", "",
                "| Eklem | Varsayılan | Ölçülen | Sapma | Durum |", "|---|---|---|---|---|"]
        for key, r in cal.ratios.items():
            out.append(f"| {key} | {r.assumed:g}:1 | {r.measured:.3f}:1 | {r.error_pct:+.2f}% "
                       f"| {'uyumlu' if r.ok else _escape(r.note)} |")
        if any(not r.ok for r in cal.ratios.values()):
            out += ["", "Sapmalı eksenler için `firmware/src/config.h` içindeki `GEAR_RATIO` ve "
                        "`hmi/robot_hmi/config.py` içindeki `GEAR_RATIO` elle güncellenmeli "
                        "(ikisi aynı olmalı, test denetler)."]
        out.append("")
    if cal.limits:
        out += ["### Eklem limitleri", "",
                "| Eklem | Mekanik sınır | Yazılım limiti (pay düşülmüş) | Koddaki değere göre |",
                "|---|---|---|---|"]
        for i, j in enumerate(JOINTS):
            r = cal.limits.get(j.key)
            if not r:
                continue
            mech = (f"{r.reached_min:+.1f}° … {r.reached_max:+.1f}°"
                    if r.complete else "tek yön ölçüldü")
            soft = (f"{r.safe_min:+.1f}° … {r.safe_max:+.1f}°" if r.complete
                    else f"{r.safe_min if r.safe_min is not None else r.safe_max:+.1f}°")
            out.append(f"| {j.key} {j.name} | {mech} | {soft} | {_escape(limit_delta(r, i)) or '—'} |")
        out += ["", "Limitler koda gömülü: `firmware/src/config.h` (`MIN_DEG` / `MAX_DEG`) ve "
                    "`hmi/robot_hmi/config.py` (`JOINTS`) birlikte güncellenir.", ""]
    if cal.lengths:
        names = {"l3": "Ön kol J3 → J4 servo üstü", "lateral": "Yanal ofset", "h1": "Taban → omuz", "l2": "Üst kol"}
        out += ["### Ölçülen uzunluklar", "", "| Parametre | Değer |", "|---|---|"]
        out += [f"| {names.get(k, k)} (`{k}`) | {v:.1f} mm |" for k, v in cal.lengths.items()]
        out += ["", "Bu değerler `robot_config.json`'a yazıldı (Ayarlar sayfasından da değiştirilebilir).", ""]
    if cal.samples:
        out += ["### Ölçülen noktalar", "",
                "| # | J1 | J2 | J3 | Ölçülen X | Y | Z |", "|---|---|---|---|---|---|---|"]
        for i, s in enumerate(cal.samples, 1):
            j = " | ".join(f"{a:+.2f}" for a in s.joints_deg)
            p = " | ".join(f"{a:+.1f}" for a in s.xyz_mm)
            out.append(f"| {i}{(' ' + _escape(s.label)) if s.label else ''} | {j} | {p} |")
        out.append("")
    if cal.fit:
        f = cal.fit
        out += ["### Çok noktalı uyum", "",
                f"Oturtulan parametreler: {', '.join(f'`{p}`' for p in f.params)}  ",
                f"Hata (RMS): {f.before_rms:.2f} mm → **{f.after_rms:.2f} mm**, "
                f"en büyük tek nokta hatası {f.after_max:.2f} mm, {f.iterations} tur.  ",
                f"{_escape(f.note)}", "",
                "| Parametre | Önce | Sonra |", "|---|---|---|"]
        if cal.fit_before is not None:
            out += [f"| `{p}` | {getattr(cal.fit_before, p):.2f} mm | {getattr(f.model, p):.2f} mm |"
                    for p in f.params]
        else:
            out += [f"| `{p}` | — | {getattr(f.model, p):.2f} mm |" for p in f.params]
        out.append("")
    if cal.notes:
        out += ["### Notlar", ""] + [f"- {_escape(n)}" for n in cal.notes] + [""]
    return out or ["Kalibrasyon ölçümü yok."]


def build_report(model: KinematicModel, events: Sequence = (), snapshot=None,
                 cal: Optional[CalibrationResult] = None, title: str = "Robot Kol HMI raporu",
                 extra: Optional[Dict[str, str]] = None) -> str:
    """Tek dosyalık Markdown rapor."""
    now = time.time()
    lines = [f"# {title}", "",
             f"Oluşturulma: {_ts(now)}  ", f"{APP_NAME} v{VERSION}  ",
             f"Python {sys.version.split()[0]} · {platform.system()} {platform.release()}  ",
             f"Veri klasörü: `{data_dir()}`", "",
             f"> {UNVERIFIED}", ""]
    lines += ["## Bağlantı ve durum", ""]
    if snapshot is None:
        lines += ["Bağlantı bilgisi yok.", ""]
    else:
        rows = [("Port", snapshot.port or "—"), ("Bağlı", "evet" if snapshot.connected else "hayır"),
                ("Durum", snapshot.fsm), ("Motorlar", "açık" if snapshot.enabled else "kapalı"),
                ("Referans", "var" if snapshot.homed else "yok"),
                ("Eklem açıları", ", ".join(f"{a:+.2f}°" for a in snapshot.angles)),
                ("Hız çarpanı", f"%{snapshot.speed_pct}"),
                ("Telemetri", f"{snapshot.tlm_hz:.1f} Hz" + (" (eski)" if snapshot.tlm_stale else "")),
                ("Aktif alarm", ", ".join(_escape(a.text) for a in snapshot.alarms) or "yok")]
        lines += ["| Alan | Değer |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows] + [""]
    lines += ["## Tahrik (koddan)", "", "| Alan | Değer |", "|---|---|",
              f"| Redüktör oranı | {GEAR_RATIO:g}:1 |",
              f"| Adım / derece | {STEPS_PER_DEG:.3f} (200 adım, 1/16 mikroadım) |"]
    lines += [f"| {j.key} {j.name} | {j.min_deg:+.0f}…{j.max_deg:+.0f}°, "
              f"{j.max_vel:g} °/s, {j.max_acc:g} °/s² |" for j in JOINTS] + [""]
    lines += ["## Kinematik model", ""] + model_table(model) + [""]
    if cal is not None and not cal.empty:
        lines += ["## Kalibrasyon", ""] + calibration_section(cal)
    if extra:
        lines += ["## Ek bilgi", "", "| Alan | Değer |", "|---|---|"]
        lines += [f"| {_escape(k)} | {_escape(v)} |" for k, v in extra.items()] + [""]
    lines += ["## Olay geçmişi", ""] + events_table(events) + [""]
    return "\n".join(lines).rstrip() + "\n"


def report_dir() -> str:
    return os.path.join(data_dir(), "reports")


def default_report_path(prefix: str = "rapor") -> str:
    return os.path.join(report_dir(), f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.md")


def save_report(text: str, path: Optional[str] = None, prefix: str = "rapor") -> str:
    path = path or default_report_path(prefix)
    atomic_write_text(path, text)
    return path
