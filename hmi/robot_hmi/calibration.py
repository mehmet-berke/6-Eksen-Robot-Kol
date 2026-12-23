"""Kalibrasyon matematiği (saf numpy; UI ve donanım bağımlılığı yok).

Dört ölçüm desteklenir:
  1. Redüktör oranı  : komut açısı / açıölçerle ölçülen çıkış açısı
  2. Eklem sınırı    : mekanik sınıra yaklaşıp kaydedilen açıdan güvenlik payı çıkarılır
  3. l3 ve yanal ofset: tek pozdan doğrudan ölçü
  4. Çok noktalı uyum : bilinen eklem açılarında ölçülen TCP noktalarına Gauss-Newton ile
                        h1 / l2 / l3 / lateral oturtulur (artık karesi en küçük)

Bu modül hiçbir dosyaya yazmaz; sonuçları `CalibrationResult` olarak döndürür, yazma kararı
çağırana (sihirbaz) aittir. `GEAR_RATIO` ve eklem limitleri koda gömülü olduğu için sihirbaz
onları `robot_config.json`'a değil kalibrasyon raporuna yazar.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .config import JOINTS, N_JOINTS
from .kinematics import KinematicModel

LIMIT_MARGIN_DEG = 5.0      # mekanik sınırdan içeride kalınacak pay
RATIO_WARN_PCT = 2.0        # bu yüzdeden büyük sapma bildirilir
FIT_PARAMS = ("h1", "l2", "l3", "lateral")


# ============================================================ 1. redüktör oranı

@dataclass(frozen=True)
class RatioResult:
    joint: str
    assumed: float          # firmware/HMI'da varsayılan oran
    measured: float         # ölçümden çıkan gerçek oran
    error_pct: float        # (measured - assumed) / assumed * 100
    ok: bool                # sapma RATIO_WARN_PCT içinde mi
    note: str

    @property
    def correction(self) -> float:
        """Varsayılan oranla komut verildiğinde çıkışın komuta bölünmesi gereken kat sayı."""
        return self.measured / self.assumed


def ratio_from_turn(commanded_deg: float, measured_deg: float, assumed_ratio: float,
                    joint: str = "J?") -> RatioResult:
    """Komut `commanded_deg`, açıölçerle okunan çıkış `measured_deg`.

    Çıkış komuttan az döndüyse gerçek oran varsayılandan büyüktür:
        gerçek = varsayılan * komut / ölçülen
    """
    if not (math.isfinite(commanded_deg) and math.isfinite(measured_deg)):
        raise ValueError("açılar sayı olmalı")
    if abs(commanded_deg) < 1e-6:
        raise ValueError("komut açısı 0 olamaz")
    if abs(measured_deg) < 1e-6:
        raise ValueError("ölçülen açı 0: eksen dönmedi, bağlantıyı ve sürücüyü kontrol edin")
    if (commanded_deg > 0) != (measured_deg > 0):
        return RatioResult(joint, assumed_ratio, assumed_ratio, 0.0, False,
                           "Yön ters: DIR_INVERT ayarlanmalı, oran bu ölçümden çıkarılamaz")
    measured = assumed_ratio * abs(commanded_deg) / abs(measured_deg)
    err = (measured - assumed_ratio) / assumed_ratio * 100.0
    ok = abs(err) <= RATIO_WARN_PCT
    if ok:
        note = "Varsayılan oran ölçümle uyumlu"
    elif abs(err) > 50:
        note = ("Sapma çok büyük: mikroadım (1/16), dişli kademesi veya ölçüm açısı yanlış olabilir; "
                "ölçümü tekrarlayın")
    else:
        note = "Sapma payın dışında: oranı firmware ve HMI'da güncellemek gerekir"
    return RatioResult(joint, assumed_ratio, measured, err, ok, note)


# ============================================================== 2. eklem sınırı

@dataclass(frozen=True)
class LimitResult:
    joint: str
    reached_min: Optional[float]
    reached_max: Optional[float]
    safe_min: Optional[float]
    safe_max: Optional[float]
    margin: float
    note: str

    @property
    def complete(self) -> bool:
        return self.safe_min is not None and self.safe_max is not None


def limits_from_probe(reached_min: Optional[float], reached_max: Optional[float], joint: str = "J?",
                      margin: float = LIMIT_MARGIN_DEG) -> LimitResult:
    """Mekanik sınırda kaydedilen açılardan yazılım limitini çıkarır (sınırdan `margin` içeride)."""
    for v in (reached_min, reached_max):
        if v is not None and not math.isfinite(v):
            raise ValueError("sınır açısı sayı olmalı")
    if reached_min is not None and reached_max is not None and reached_min >= reached_max:
        raise ValueError("alt sınır üst sınırdan küçük olmalı")
    lo = None if reached_min is None else reached_min + margin
    hi = None if reached_max is None else reached_max - margin
    notes = []
    if lo is not None and hi is not None:
        if lo >= hi:
            raise ValueError(f"aralık güvenlik payından küçük: {reached_min:.1f}…{reached_max:.1f}°")
        notes.append(f"Kullanılabilir aralık {hi - lo:.1f}°")
    if lo is None or hi is None:
        notes.append("Tek yön ölçüldü, diğeri eksik")
    return LimitResult(joint, reached_min, reached_max, lo, hi, margin, "; ".join(notes))


def limit_delta(res: LimitResult, joint_index: int) -> str:
    """Ölçülen limitin koddaki değerden farkını okunur biçimde verir."""
    j = JOINTS[joint_index]
    parts = []
    if res.safe_min is not None:
        parts.append(f"alt {j.min_deg:+.1f}° → {res.safe_min:+.1f}° ({res.safe_min - j.min_deg:+.1f}°)")
    if res.safe_max is not None:
        parts.append(f"üst {j.max_deg:+.1f}° → {res.safe_max:+.1f}° ({res.safe_max - j.max_deg:+.1f}°)")
    return ", ".join(parts)


# ===================================================== 3. l3 ve yanal ofset, tek poz

def l3_from_upright(tcp_height_mm: float, model: KinematicModel) -> float:
    """Kol dik duruşta (0/0/0): TCP yüksekliği = h1 + l2 + (J3 -> TCP, ön kol boyunca)  →  l3 = z - h1 - l2 - bilek.

    `tcp_height_mm` zeminden değil, tabanın oturduğu yüzeyden ölçülür (modelde h1 oradan başlar). Bilek ve takımın
    ön kol boyunca katkısı (J4 servo üstünden TCP'ye, anlık J4/J5 açısıyla) çıkarılır: l3 = J3 -> J4 servo üstü.
    """
    if not math.isfinite(tcp_height_mm):
        raise ValueError("yükseklik sayı olmalı")
    l3 = tcp_height_mm - model.h1 - model.l2 - _wrist_axial(model)
    if l3 <= 0:
        raise ValueError(f"l3 pozitif çıkmadı ({l3:.1f} mm): h1={model.h1:.0f}, l2={model.l2:.0f} doğru mu?")
    return l3


def l3_from_folded(reach_mm: float, model: KinematicModel) -> float:
    """J3 = 90° iken (ön kol yatay) uç, taban ekseninden `reach_mm` kadar uzaktadır.

    Yatay uzaklık = sqrt((a1 + l3 + bilek)² + (lateral + bilek yanal)²) olduğundan yanal ofset, omuz ofseti ve
    bileğin katkısı çıkarılır (bilek modülü: J6 ekseni J4 ekseninden kaçık, bkz. kinematics).
    """
    if not math.isfinite(reach_mm) or reach_mm <= 0:
        raise ValueError("uzaklık pozitif olmalı")
    lat = model.lateral_eff
    r2 = reach_mm ** 2 - lat ** 2
    if r2 <= 0:
        raise ValueError("ölçülen uzaklık yanal ofsetten küçük: ölçümü veya ofseti kontrol edin")
    l3 = math.sqrt(r2) - model.a1 - _wrist_axial(model)
    if l3 <= 0:
        raise ValueError(f"l3 pozitif çıkmadı ({l3:.1f} mm): ölçümü ve a1 ofsetini kontrol edin")
    return l3


def _wrist_axial(model: KinematicModel) -> float:
    """Bileğin ve takımın ön kol boyunca katkısı (J4 servo üstünden TCP'ye), anlık bilek açılarıyla."""
    return float(model.tool_vector()[2] - model.l3)


def lateral_from_upright(side_offset_mm: float, model: Optional[KinematicModel] = None) -> float:
    """Kol dik ve J1 = 0 iken ucun taban ekseninden yana kaçıklığı; bileğin yanal katkısı çıkarılınca yanal ofset.

    İşaret: kol ileri (+X) bakarken sola kaçıklık artı.
    """
    if not math.isfinite(side_offset_mm):
        raise ValueError("ofset sayı olmalı")
    if abs(side_offset_mm) > 300:
        raise ValueError("yanal ofset ±300 mm dışında: ölçü birimini (mm) kontrol edin")
    if model is not None:
        return side_offset_mm - float(model.tool_vector()[1])
    return side_offset_mm


# ================================================== 4. çok noktalı Gauss-Newton uyumu

@dataclass
class Sample:
    """Bilinen eklem açılarında (motor derecesi) ölçülen gerçek TCP noktası."""
    joints_deg: Tuple[float, float, float]
    xyz_mm: Tuple[float, float, float]
    label: str = ""

    def as_dict(self) -> dict:
        return {"joints_deg": list(self.joints_deg), "xyz_mm": list(self.xyz_mm), "label": self.label}

    @classmethod
    def from_dict(cls, d: dict) -> "Sample":
        j = [float(v) for v in d["joints_deg"]]
        p = [float(v) for v in d["xyz_mm"]]
        if len(j) != N_JOINTS or len(p) != 3:
            raise ValueError("örnek 3 eklem açısı ve 3 koordinat içermeli")
        return cls(tuple(j), tuple(p), str(d.get("label", "")))


@dataclass
class FitResult:
    model: KinematicModel
    params: Tuple[str, ...]
    before_rms: float
    after_rms: float
    after_max: float
    residuals: List[float] = field(default_factory=list)
    iterations: int = 0
    note: str = ""

    @property
    def improved(self) -> bool:
        return self.after_rms < self.before_rms - 1e-9


def _predict(model: KinematicModel, samples: Sequence[Sample]) -> np.ndarray:
    return np.array([model.fk(list(s.joints_deg)).tcp for s in samples], dtype=float)


def residuals(model: KinematicModel, samples: Sequence[Sample]) -> np.ndarray:
    """Her örnek için (ölçülen - model) vektörü, düzleştirilmiş."""
    meas = np.array([s.xyz_mm for s in samples], dtype=float)
    return (meas - _predict(model, samples)).reshape(-1)


def rms(model: KinematicModel, samples: Sequence[Sample]) -> float:
    if not samples:
        return 0.0
    r = residuals(model, samples).reshape(len(samples), 3)
    return float(np.sqrt(np.mean(np.sum(r ** 2, axis=1))))


def point_errors(model: KinematicModel, samples: Sequence[Sample]) -> List[float]:
    r = residuals(model, samples).reshape(len(samples), 3)
    return [float(v) for v in np.linalg.norm(r, axis=1)]


def fit_model(model: KinematicModel, samples: Sequence[Sample],
              params: Sequence[str] = FIT_PARAMS, iterations: int = 30,
              step: float = 1e-3) -> FitResult:
    """Ölçülen noktalara `params` alanlarını Gauss-Newton ile oturtur (sayısal Jacobian).

    Kinematik bu parametrelerde neredeyse doğrusal olduğu için birkaç tur yeter; her turda
    artık karesi artarsa adım yarılanır (sönümleme).
    """
    bad = [p for p in params if p not in FIT_PARAMS]
    if bad:
        raise ValueError(f"uyum dışı parametre: {', '.join(bad)}")
    if not params:
        raise ValueError("en az bir parametre seçilmeli")
    n_eq = 3 * len(samples)
    if n_eq < len(params):
        raise ValueError(f"{len(params)} parametre için en az {math.ceil(len(params) / 3)} nokta gerekir "
                         f"({len(samples)} verildi)")
    before = rms(model, samples)
    cur = model
    best_rms, iters = before, 0
    for _ in range(iterations):
        r = residuals(cur, samples)
        J = np.zeros((n_eq, len(params)))
        for c, p in enumerate(params):
            h = max(abs(getattr(cur, p)) * step, 1e-4)
            J[:, c] = (residuals(replace(cur, **{p: getattr(cur, p) + h}), samples) - r) / h
        try:
            delta = np.linalg.lstsq(J, -r, rcond=None)[0]
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(delta)):
            break
        scale = 1.0
        for _ in range(8):
            trial = {p: float(getattr(cur, p) + scale * delta[c]) for c, p in enumerate(params)}
            if all(math.isfinite(v) for v in trial.values()) and _valid(trial):
                cand = replace(cur, **trial)
                cand_rms = rms(cand, samples)
                if cand_rms < best_rms - 1e-9:
                    cur, best_rms = cand, cand_rms
                    break
            scale *= 0.5
        else:
            break
        iters += 1
        if float(np.max(np.abs(scale * delta))) < 1e-4:
            break
    errs = point_errors(cur, samples)
    note = ("Uyum iyileşmedi: ölçümler zaten modelle uyumlu ya da tutarsız"
            if best_rms >= before - 1e-9 else
            f"Hata {before:.2f} mm → {best_rms:.2f} mm (RMS)")
    return FitResult(cur, tuple(params), before, best_rms, max(errs) if errs else 0.0, errs, iters, note)


def _valid(trial: Dict[str, float]) -> bool:
    """Gauss-Newton adımının fiziksel sınırların içinde kalması."""
    for key, (lo, hi) in (("h1", (1, 2000)), ("l2", (1, 2000)), ("l3", (1, 2000)),
                          ("lateral", (-300, 300))):
        if key in trial and not (lo <= trial[key] <= hi):
            return False
    return True


# ====================================================================== toplu sonuç

@dataclass
class CalibrationResult:
    """Sihirbazın topladığı her şey: dosyaya yazılacak sözlük ve rapor bu veriden üretilir."""
    ratios: Dict[str, RatioResult] = field(default_factory=dict)
    limits: Dict[str, LimitResult] = field(default_factory=dict)
    lengths: Dict[str, float] = field(default_factory=dict)      # l3, lateral, h1, l2
    samples: List[Sample] = field(default_factory=list)
    fit: Optional[FitResult] = None
    fit_before: Optional[KinematicModel] = None    # uyumdan önceki model (rapor karşılaştırması)
    notes: List[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.ratios or self.limits or self.lengths or self.samples)

    def as_dict(self) -> dict:
        d: dict = {"schema_version": 1}
        if self.ratios:
            d["gear_ratios"] = {k: {"assumed": v.assumed, "measured": round(v.measured, 4),
                                    "error_pct": round(v.error_pct, 3), "ok": v.ok, "note": v.note}
                                for k, v in self.ratios.items()}
        if self.limits:
            d["joint_limits"] = {k: {"reached_min": v.reached_min, "reached_max": v.reached_max,
                                     "safe_min": v.safe_min, "safe_max": v.safe_max, "margin": v.margin}
                                 for k, v in self.limits.items()}
        if self.lengths:
            d["lengths_mm"] = {k: round(v, 3) for k, v in self.lengths.items()}
        if self.samples:
            d["samples"] = [s.as_dict() for s in self.samples]
        if self.fit:
            d["fit"] = {"params": list(self.fit.params), "before_rms_mm": round(self.fit.before_rms, 3),
                        "after_rms_mm": round(self.fit.after_rms, 3),
                        "after_max_mm": round(self.fit.after_max, 3),
                        "iterations": self.fit.iterations,
                        "model": self.fit.model.to_dict()}
        if self.notes:
            d["notes"] = list(self.notes)
        return d
