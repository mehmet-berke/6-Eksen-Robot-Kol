"""Çarpışma denetimi ve program önizlemesi (saf numpy; UI'dan ve donanımdan bağımsız).

İki tür çarpışma denetlenir:

1. **Yasak bölge (keep-out) kutuları** — kullanıcının tanımladığı eksen hizalı kutular
   (`robot_config.json` içinde `obstacles`; varsayılan boş). Kol üç kapsül olarak modellenir
   (taban kolonu, üst kol, ön kol) ve kutuya en yakın mesafe kapsül yarıçapından küçükse çarpışma.
2. **Kendi kendine çarpışma** — ön kolun taban kolonuna girmesi. Dirsek ve omuz komşu
   olduğu için üst kol–taban çifti denetlenmez (her zaman temas hâlindedir).

Kol kalınlıkları (`LINK_RADIUS_MM`, `BASE_RADIUS_MM`) **yazılım tercihidir**, ölçüm değil:
tasarım bitince gerçek gövde ölçüleriyle güncellenmeli. Kutuya girmeden önce `margin` kadar pay bırakılır.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, NamedTuple, Optional, Sequence

import numpy as np

from .config import GRIPPER_STEP_S
from .kinematics import KinematicModel
from .program import MOVE_TYPES
from .trajectory import plan_cartesian, plan_joint

LINK_RADIUS_MM = 30.0        # üst kol / ön kol kapsül yarıçapı (öneri: eklem muhafazası çapının yarısı)
BASE_RADIUS_MM = 55.0        # taban kolonu yarıçapı (öneri)
SELF_MARGIN_MM = 5.0         # ön kol ile taban kolonu arasında bırakılacak pay
PREVIEW_MAX_POINTS = 4000    # önizleme yolunun üst sınırı (bellek ve çizim maliyeti sabit kalsın)


@dataclass(frozen=True)
class Box:
    """Eksen hizalı yasak bölge (mm, taban koordinatında; z = 0 taban alt yüzü)."""
    name: str
    lo: tuple          # (x, y, z) en küçük köşe
    hi: tuple          # (x, y, z) en büyük köşe
    margin: float = 10.0

    def to_dict(self) -> dict:
        return dict(name=self.name, lo=list(self.lo), hi=list(self.hi), margin=self.margin)

    @classmethod
    def from_dict(cls, d: dict) -> "Box":
        lo = tuple(float(v) for v in d.get("lo", ()))
        hi = tuple(float(v) for v in d.get("hi", ()))
        if len(lo) != 3 or len(hi) != 3:
            raise ValueError("obstacles: lo ve hi üç sayı içermeli")
        if any(not math.isfinite(v) for v in lo + hi):
            raise ValueError("obstacles: sayılar sonlu olmalı")
        if any(h < l for l, h in zip(lo, hi)):
            raise ValueError("obstacles: hi değerleri lo'dan küçük olamaz")
        m = float(d.get("margin", 10.0))
        if not (math.isfinite(m) and 0.0 <= m <= 200.0):
            raise ValueError("obstacles: margin 0..200 olmalı")
        name = str(d.get("name", "")).strip()[:40] or "Yasak bölge"
        return cls(name, lo, hi, m)

    def center(self) -> np.ndarray:
        return (np.array(self.lo, float) + np.array(self.hi, float)) / 2.0

    def size(self) -> np.ndarray:
        return np.array(self.hi, float) - np.array(self.lo, float)


def boxes_from_config(items: Sequence) -> tuple:
    """`robot_config.json` -> Box demeti. Hatalı tanımda ValueError."""
    out = []
    for it in items or ():
        out.append(it if isinstance(it, Box) else Box.from_dict(it))
    if len(out) > 16:
        raise ValueError("obstacles: en çok 16 yasak bölge")
    return tuple(out)


# ---- geometri -----------------------------------------------------------
def _seg_box_distance(a: np.ndarray, b: np.ndarray, lo: np.ndarray, hi: np.ndarray,
                      samples: int = 24) -> float:
    """[a,b] doğru parçası ile kutu arasındaki en küçük uzaklık (örnekleme ile, mm).

    Örnekleme yeterli: kutu kenarı en küçük adımdan (parça boyu / samples) büyük olduğu sürece
    kaçırılan temas kalmaz; kapsül yarıçapı da pay bırakır.
    """
    t = np.linspace(0.0, 1.0, samples)[:, None]
    p = a + (b - a) * t                                   # (samples,3)
    d = np.maximum(np.maximum(lo - p, p - hi), 0.0)       # kutuya dışardan uzaklık bileşenleri
    return float(np.min(np.linalg.norm(d, axis=1)))


def _seg_seg_distance(p1: np.ndarray, q1: np.ndarray, p2: np.ndarray, q2: np.ndarray) -> float:
    """İki doğru parçası arasındaki en küçük uzaklık (mm)."""
    d1, d2 = q1 - p1, q2 - p2
    r = p1 - p2
    a, e, f = float(d1 @ d1), float(d2 @ d2), float(d2 @ r)
    eps = 1e-9
    if a <= eps and e <= eps:
        return float(np.linalg.norm(r))
    if a <= eps:
        s, t = 0.0, min(max(f / e, 0.0), 1.0)
    else:
        c = float(d1 @ r)
        if e <= eps:
            t, s = 0.0, min(max(-c / a, 0.0), 1.0)
        else:
            b = float(d1 @ d2)
            den = a * e - b * b
            s = min(max((b * f - c * e) / den, 0.0), 1.0) if den > eps else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t, s = 0.0, min(max(-c / a, 0.0), 1.0)
            elif t > 1.0:
                t, s = 1.0, min(max((b - c) / a, 0.0), 1.0)
    return float(np.linalg.norm((p1 + d1 * s) - (p2 + d2 * t)))


def links(model: KinematicModel, deg: Sequence[float]) -> List[tuple]:
    """Kolun kapsül parçaları: [(ad, uç1, uç2, yarıçap)]."""
    f = model.fk(deg)
    base_top = np.array([0.0, 0.0, model.h1])
    return [("taban kolonu", np.array([0.0, 0.0, 0.0]), base_top, BASE_RADIUS_MM),
            ("üst kol", f.shoulder, f.elbow, LINK_RADIUS_MM),
            ("ön kol", f.elbow, f.tcp, LINK_RADIUS_MM)]


def check_pose(model: KinematicModel, deg: Sequence[float], obstacles: Sequence[Box] = (),
               self_check: bool = True) -> str:
    """Poz çarpışıyorsa sebebi, temizse "" döner."""
    segs = links(model, deg)
    for box in obstacles:
        lo, hi = np.array(box.lo, float), np.array(box.hi, float)
        for name, a, b, rad in segs:
            if name == "taban kolonu":
                continue                      # taban sabit: kullanıcı kutuyu tabana koyduysa iş yapmaz
            if _seg_box_distance(a, b, lo, hi) < rad + box.margin:
                return f"{name} yasak bölgeye giriyor ({box.name})"
    if self_check:
        _, base_a, base_b, base_r = segs[0]
        for name, a, b, rad in segs[2:]:
            if _seg_seg_distance(a, b, base_a, base_b) < base_r + rad + SELF_MARGIN_MM:
                return f"{name} taban kolonuna çarpıyor"
    return ""


def check_path(model: KinematicModel, points_deg: np.ndarray, obstacles: Sequence[Box] = (),
               self_check: bool = True, stride: int = 1) -> Optional[tuple]:
    """Yol boyunca ilk çarpışma: (indeks, sebep) veya None."""
    pts = np.asarray(points_deg, float).reshape(-1, 3)
    for i in range(0, len(pts), max(1, stride)):
        why = check_pose(model, pts[i], obstacles, self_check)
        if why:
            return i, why
    return None


# ---- program önizlemesi -------------------------------------------------
class PreviewIssue(NamedTuple):
    index: int            # program adımı sırası (0'dan)
    level: str            # 'error' | 'warn'
    text: str


class Preview(NamedTuple):
    points: np.ndarray            # (N,3) eklem açıları (derece), yolun tamamı
    tcp: np.ndarray               # (N,3) uç konumu (mm)
    starts: tuple                 # her adımın yol üzerindeki başlangıç indeksi
    dt_ms: int                    # noktalar arası süre
    duration: float               # sn
    issues: tuple                 # PreviewIssue demeti
    hits: tuple                   # çarpışan nokta indeksleri

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)

    @property
    def n(self) -> int:
        return len(self.points)


def program_preview(model: KinematicModel, steps: Sequence, start_angles: Sequence[float],
                    speed_pct: int = 100, obstacles: Sequence[Box] = (),
                    self_check: bool = True) -> Preview:
    """Programı kuru kuruya planla: tam yol, çarpışmalar ve süre. Hiçbir komut gönderilmez.

    `workspace.check_program` ile aynı zincirleme kuralını kullanır (blendli ardışık aynı tip
    adımlar tek yörünge), ama ek olarak noktaların tamamını ve çarpışma denetimini döndürür.
    """
    issues: List[PreviewIssue] = []
    chunks: List[np.ndarray] = []
    starts: List[int] = []
    cur = list(start_angles)
    dt_ms = 0
    total = 0.0
    j4 = None                                          # J4 başta bilinmiyor
    i, n = 0, len(steps)
    count = 0
    while i < n:
        st = steps[i]
        starts.append(count)
        try:
            st.validate()
        except ValueError as e:
            issues.append(PreviewIssue(i, "error", str(e)))
            i += 1
            continue
        if st.type == "WAIT":
            total += st.seconds
            i += 1
            continue
        if st.type == "GRIPPER":
            total += GRIPPER_STEP_S                    # en kötü durum: tam strok + oturma payı
            i += 1
            continue
        if st.type == "J4":                            # uç J4 ekseninde: yol değişmez, yalnız süre
            from .program import j4_step_time
            total += j4_step_time(j4, st.j4, speed_pct)
            j4 = st.j4
            i += 1
            continue
        if st.type not in MOVE_TYPES:
            i += 1
            continue
        end = i
        while end + 1 < n and steps[end].blend > 0 and steps[end + 1].type == steps[end].type:
            end += 1
        chain = list(steps[i:end + 1])
        targets = [list(s.angles) for s in chain]
        blends = [s.blend for s in chain[:-1]] + [0.0]
        if st.type == "MOVE_L":
            plan = plan_cartesian(model, cur, [model.tcp(t) for t in targets], speed_pct, blends)
        else:
            plan = plan_joint(model, cur, targets, speed_pct, blends)
        if not plan.ok:
            label = chain[0].name or st.type
            issues.append(PreviewIssue(i, "error", f"{label}: {plan.reason}"))
        elif plan.points is not None and len(plan.points):
            pts = np.asarray(plan.points, float)
            chunks.append(pts)
            count += len(pts)
            dt_ms = plan.dt_ms
            total += plan.duration
        cur = targets[-1]
        i = end + 1

    if chunks:
        points = np.concatenate(chunks, axis=0)
        if len(points) > PREVIEW_MAX_POINTS:
            step = math.ceil(len(points) / PREVIEW_MAX_POINTS)
            points = points[::step]
            starts = [s // step for s in starts]
    else:
        points = np.zeros((0, 3))
    tcp = model.fk_many(points)[1] if len(points) else np.zeros((0, 3))

    hits: List[int] = []
    if len(points):
        for k in range(len(points)):
            if check_pose(model, points[k], obstacles, self_check):
                hits.append(k)
    if hits:
        why = check_pose(model, points[hits[0]], obstacles, self_check)
        step_i = max((s for s in range(len(starts)) if starts[s] <= hits[0]), default=0)
        issues.append(PreviewIssue(step_i, "error", f"Çarpışma: {why}"))
    return Preview(points=points, tcp=tcp, starts=tuple(starts), dt_ms=dt_ms or 50,
                   duration=total, issues=tuple(issues), hits=tuple(hits))
