"""Domain: ölçüsü ve yeri verilen nesneyi otomatik alma planı (bitirme fikir 3). Saf numpy, UI/donanım yok.

Akış: nesne (konum + ölçü) -> erişim kontrolü -> yaklaşma, tutma ve kaldırma noktaları -> ters kinematik
-> gripper açıklığı ve bilek (J4) açısı -> sıradan bir `Program` (GRIPPER, J4, MOVE_J, MOVE_L adımları).
Program önce 3B ikizde kuru kuruya oynatılır (`pick_preview`); kullanıcı onaylayınca mevcut
`ProgramRunner` ile, yani Safety Gate'ten geçerek gerçek kola gider. Bu modül hiçbir komut göndermez.

Kinematik tek yerden gelir: bütün hesap verilen `KinematicModel` üzerinden yapılır (`ik_solve`, `fk`,
`fk_many`); boylar, eklem limitleri, zemin payı bu modülde tekrar yazılmaz. Gripper ölçüleri `config.py`'den.
Model ileride yeni bilekle (J5) değişirse yalnız `tool_axis` uyarlanır: model kendi `tool_axis(deg)`
yöntemini sunuyorsa o kullanılır, yoksa takım ekseni ön kol (dirsek -> TCP) doğrultusudur.

Bugünkü 3R kolda takım ön kol boyunca uzanır, yönü ayrıca seçilemez: gripper nesneye dik inemez.
Planlayıcı bu yüzden iki dirsek duruşundan takımı en dik olanı seçer ve eğimi raporlar.

Bilek modülü (HMI 1.13.0, `model.wrist.enabled`): J6 ekseni J4'ten 66 mm kaçık olduğu için J4 uç noktasını da
taşır. Planlayıcı J4'ü ve kolu birlikte çözer (sabit nokta yinelemesi: J4 tahmini -> IK -> yeni J4) ve modelin
bir kopyasında planlanan bilek açılarıyla hesaplar. J5 ve J6 bu planda 0°'de durmalı (takım ön kol ekseninde);
J5 ile dikey iniş (`KinematicModel.ik_pose`) sonraki adım.

Koordinat: dünya, Z yukarı, taban alt yüzü z = 0. Nesne kutusu: (x, y) taban izinin merkezi, z alt yüzü.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import List, NamedTuple, Optional, Sequence

import numpy as np

from .collision import LINK_RADIUS_MM, Box, _seg_box_distance, program_preview
from .config import GRIPPER_BASE_MM, GRIPPER_JAW_MM, GRIPPER_MAX_GAP_MM, GRIPPER_STEP_S, J4_MAX_DEG, J4_MIN_DEG, J4_SETTLE_S
from .program import Program, Step
from .workspace import check_program

DIM_MIN_MM, DIM_MAX_MM = 2.0, 600.0
POS_MAX_MM = 2000.0
TILT_WARN_DEG = 30.0          # takım dikeyden bundan fazla eğikse uyarı (3R kol)
J4_WARN_DEG = 10.0            # J4 kullanılmıyorsa çene yönü nesne yüzüyle bu kadardan fazla açı yaparsa uyarı
HOLD_FRAMES_MAX = 40          # önizlemede gripper/J4 adımı en çok bu kadar kare bekletilir


@dataclass(frozen=True)
class PickObject:
    """Alınacak nesne: dikdörtgen kutu (mm, derece)."""
    x: float
    y: float
    z: float                  # alt yüz yüksekliği (0 = taban alt yüzüyle aynı düzlem)
    width: float              # nesnenin kendi X ekseni boyunca (yaw = 0 iken dünya X)
    depth: float              # kendi Y ekseni boyunca
    height: float
    yaw_deg: float = 0.0      # Z etrafında dönme
    name: str = "Nesne"

    def validate(self) -> str:
        """Sorun varsa açıklaması, yoksa ''."""
        vals = (self.x, self.y, self.z, self.width, self.depth, self.height, self.yaw_deg)
        if not all(math.isfinite(v) for v in vals):
            return "Geçersiz sayı"
        if any(abs(v) > POS_MAX_MM for v in (self.x, self.y, self.z)):
            return f"Konum ±{POS_MAX_MM:.0f} mm içinde olmalı"
        for nm, v in (("Genişlik", self.width), ("Derinlik", self.depth), ("Yükseklik", self.height)):
            if not DIM_MIN_MM <= v <= DIM_MAX_MM:
                return f"{nm} {DIM_MIN_MM:.0f}..{DIM_MAX_MM:.0f} mm olmalı"
        return ""

    @property
    def top(self) -> float:
        return self.z + self.height

    @property
    def center(self) -> np.ndarray:
        return np.array([self.x, self.y, self.z + self.height / 2.0])

    def axes(self) -> tuple:
        """Nesnenin kendi X ve Y eksenleri (dünyada, yatay birim vektör)."""
        a = math.radians(self.yaw_deg)
        return np.array([math.cos(a), math.sin(a), 0.0]), np.array([-math.sin(a), math.cos(a), 0.0])

    def corners(self) -> np.ndarray:
        """(8,3) köşeler: önce alt yüz (4), sonra üst yüz (4), aynı sırayla."""
        ex, ey = self.axes()
        hw, hd = self.width / 2.0, self.depth / 2.0
        base = np.array([self.x, self.y, self.z])
        ring = [base + ex * sx * hw + ey * sy * hd for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        lo = np.array(ring)
        hi = lo + np.array([0.0, 0.0, self.height])
        return np.vstack([lo, hi])

    def aabb(self, margin: float = 0.0) -> Box:
        """Eksen hizalı sınır kutusu (çarpışma denetimi için; dönmüş nesnede biraz büyük kalır)."""
        c = self.corners()
        return Box(self.name, tuple(c.min(axis=0)), tuple(c.max(axis=0)), margin)

    def to_dict(self) -> dict:
        return dict(name=self.name, x=self.x, y=self.y, z=self.z, width=self.width, depth=self.depth,
                    height=self.height, yaw_deg=self.yaw_deg)


@dataclass(frozen=True)
class GraspSettings:
    approach_mm: float = 60.0     # yaklaşma noktası: çene uçları nesne üst yüzünün bu kadar üstünde
    lift_mm: float = 80.0         # tuttuktan sonra kaldırma yüksekliği (tutma noktasından)
    grip_depth_mm: float = 20.0   # çene uçlarının üst yüzden aşağı inişi (çene boyundan ve nesneden kısa tutulur)
    open_margin_mm: float = 8.0   # açıklık = kavranan kenar + bu pay
    squeeze_mm: float = 1.0       # kapanış = kavranan kenar - bu kadar (servo geri bildirimsiz: ezmesin)
    approach_clear_mm: float = 5.0  # yaklaşırken kolun nesneye en az uzaklığı (kapsül yarıçapına ek)


class PickPlan(NamedTuple):
    ok: bool
    reason: str = ""                       # ok değilse neden (Türkçe, kullanıcıya)
    reachable: bool = False                # tutma noktasına erişim var mı (kırmızı uyarı bunun yokluğu)
    obj: Optional[PickObject] = None
    steps: tuple = ()                      # Program adımları
    approach: Optional[list] = None        # eklem açıları (derece)
    grasp: Optional[list] = None
    lift: Optional[list] = None
    approach_xyz: Optional[np.ndarray] = None
    grasp_xyz: Optional[np.ndarray] = None
    lift_xyz: Optional[np.ndarray] = None
    elbow: str = ""                        # 'up' | 'down'
    tilt_deg: float = 0.0                  # takım ekseninin dikeyle (aşağı) açısı
    grip_axis: str = ""                    # kavranan kenar: 'genişlik' | 'derinlik'
    grip_mm: float = 0.0                   # kavranan kenarın boyu
    open_pct: float = 100.0
    close_pct: float = 0.0
    j4_deg: float = 0.0
    warnings: tuple = ()

    def program(self, name: str = "") -> Program:
        return Program(name=name or f"{self.obj.name if self.obj else 'Nesne'} al", steps=[_copy(s) for s in self.steps])


def _wrist_on(model) -> bool:
    w = getattr(model, "wrist", None)
    return bool(w is not None and w.enabled)


def _wrist_model(model, j4: Optional[float] = None):
    """Bilekli modelde planlanan J4 ile bir kopya (canlı modelin telemetri durumuna dokunmaz)."""
    if not _wrist_on(model):
        return model
    m = replace(model)
    w = list(model.wrist_deg)
    if j4 is not None:
        w[0] = float(j4)
    m.wrist_deg = tuple(w)
    return m


def _copy(s: Step) -> Step:
    return Step(type=s.type, name=s.name, angles=list(s.angles) if s.angles else None, seconds=s.seconds,
                blend=s.blend, grip=s.grip, j4=s.j4)


# ---- kinematik uyarlayıcıları (yeni bilek gelince yalnız burası değişir) ----
def tool_axis(model, deg: Sequence[float]) -> np.ndarray:
    """Takımın uzanma yönü (birim, dünyada): gripper tabanından çene uçlarına."""
    fn = getattr(model, "tool_axis", None)
    if callable(fn):
        v = np.asarray(fn(deg), float)
    else:
        f = model.fk(deg)
        v = np.asarray(f.tcp, float) - np.asarray(f.elbow, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.array([0.0, 0.0, -1.0])


def tilt_deg(model, deg: Sequence[float]) -> float:
    """Takım ekseninin aşağı dikeyle açısı (0 = gripper tam dik aşağı bakıyor)."""
    c = float(np.clip(-tool_axis(model, deg)[2], -1.0, 1.0))
    return math.degrees(math.acos(c))


def jaw_axis(model, deg: Sequence[float], j4_deg: float) -> np.ndarray:
    """Çenelerin açılıp kapandığı yön (birim). 3B ikizdeki sade gripper ile aynı tanım:
    J4 = 0°'de çeneler kol düzlemine dik (m = u × z) açılır, J4 ön kol ekseni etrafında döndürür."""
    ext = tool_axis(model, deg)
    u = np.asarray(model.fk(deg).u, float)
    m = np.cross(u, np.array([0.0, 0.0, 1.0]))
    m = m / max(1e-9, float(np.linalg.norm(m)))
    y0 = np.cross(ext, m)
    a = math.radians(j4_deg)
    return math.cos(a) * m + math.sin(a) * y0


def j4_for_axis(model, deg: Sequence[float], g: np.ndarray) -> float:
    """Çeneleri g doğrultusunda kapatan J4 açısı (derece, -90..90; çene simetrik olduğundan ±180 aynı)."""
    ext = tool_axis(model, deg)
    u = np.asarray(model.fk(deg).u, float)
    m = np.cross(u, np.array([0.0, 0.0, 1.0]))
    m = m / max(1e-9, float(np.linalg.norm(m)))
    y0 = np.cross(ext, m)
    a = math.degrees(math.atan2(float(g @ y0), float(g @ m)))
    while a > 90.0:
        a -= 180.0
    while a <= -90.0:
        a += 180.0
    return a


def _solve(model, xyz, q_init, elbow: str):
    r = model.ik_solve(list(map(float, xyz)), list(q_init), elbow)
    return r


def _gap_to_pct(gap_mm: float, max_gap: float) -> float:
    return max(0.0, min(100.0, 100.0 * gap_mm / max_gap))


# ---- plan ----
def plan_pick(model, obj: PickObject, q_now: Sequence[float], settings: GraspSettings = GraspSettings(),
              use_j4: bool = True, speed_pct: int = 100, j4_limits: tuple = (J4_MIN_DEG, J4_MAX_DEG),
              max_gap_mm: float = GRIPPER_MAX_GAP_MM, jaw_len_mm: float = GRIPPER_JAW_MM[2]) -> PickPlan:
    """Nesneyi almak için tam plan. Hiçbir komut göndermez; ok=False ise reason söyler."""
    bad = obj.validate()
    if bad:
        return PickPlan(False, bad, obj=obj)
    warnings: List[str] = []

    # 1) Kavranabilecek kenarlar: gripper'a sığanlar, dardan genişe.
    ex, ey = obj.axes()
    edges = sorted([(obj.width, ex, "genişlik"), (obj.depth, ey, "derinlik")], key=lambda e: e[0])
    edges = [e for e in edges if e[0] + settings.open_margin_mm <= max_gap_mm]
    if not edges:
        return PickPlan(False, f"Nesne gripper'a sığmıyor: dar kenarı {min(obj.width, obj.depth):.0f} mm, açıklık "
                               f"en çok {max_gap_mm:.0f} mm (pay {settings.open_margin_mm:.0f} mm ile)", obj=obj)

    # 2) İstenen iniş: çene uçları üst yüzden aşağı, çene boyundan ve nesneden kısa; zemin payının üstünde.
    depth = min(settings.grip_depth_mm, jaw_len_mm - 5.0, obj.height - 2.0)
    if depth < 2.0:
        return PickPlan(False, f"Nesne çok alçak: en az {DIM_MIN_MM + 2:.0f} mm yükseklik gerekir", obj=obj)
    floor_min = float(model.floor_z + model.clearance) + 1.0     # IK'nin zemin denetimine 1 mm pay
    if obj.top - 2.0 < floor_min:
        return PickPlan(False, f"Nesnenin üst yüzü zemin payının altında: çene uçları en az "
                               f"{floor_min:.0f} mm yükseğe inebilir", obj=obj)
    if obj.top - depth < floor_min:
        depth = obj.top - floor_min
        warnings.append(f"Zemin payı yüzünden çeneler üst yüzden yalnız {depth:.0f} mm iner")
    approach_xyz = np.array([obj.x, obj.y, obj.top + settings.approach_mm])
    geo = dict(obj=obj, approach_xyz=approach_xyz)
    wrist = _wrist_on(model)
    if wrist and (abs(model.wrist_deg[1]) > 0.5 or abs(model.wrist_deg[2]) > 0.5):
        return PickPlan(False, "Bilek modülü: önce J5 ve J6'yı 0°'ye getirin (Kontrol > J5 J6 0°); bu plan "
                               "takımı ön kol ekseninde varsayar", obj=obj)
    j4_keep = float(model.wrist_deg[0]) if wrist else 0.0       # J4 adımı yoksa J4 olduğu yerde kalır
    live = model
    j4_guess, want0 = j4_keep, depth
    for _ in range(8 if wrist and use_j4 else 1):              # bilekli: J4 uç noktasını taşır, birlikte çöz
        model = _wrist_model(live, j4_guess)
        depth = want0
        out = _grasp_pose(model, obj, q_now, settings, use_j4, edges, depth, j4_keep, jaw_len_mm, geo)
        if isinstance(out, PickPlan):
            return out
        if not (wrist and use_j4) or abs(out[5] - j4_guess) < 0.05:
            break
        j4_guess = out[5]
    else:
        return PickPlan(False, "Bilek (J4) açısı ve kol duruşu birlikte çözülemedi", **out[7])
    grasp, elbow, tilt, depth, want, j4, (grip_mm, g_axis, g_name), base = out
    if wrist and use_j4:
        model = _wrist_model(live, j4)
    if depth < want - 0.5:
        warnings.append(f"Takım eğik ({tilt:.0f}°): çeneler üst yüzden yalnız {depth:.0f} mm iner")
    if tilt > TILT_WARN_DEG and depth >= want - 0.5:
        warnings.append(f"Gripper dikeyden {tilt:.0f}° eğik iniyor (takım ön kol ekseninde, yönü seçilemiyor)")
    sing = model.singularity(grasp)
    if sing:
        return PickPlan(False, f"Tutma noktası tekilliğe çok yakın: {sing}", **base)
    if use_j4:
        lo, hi = j4_limits
        if not lo - 1e-6 <= j4 <= hi + 1e-6:
            return PickPlan(False, f"Bilek (J4) {j4:+.0f}° gerekiyor, sınır {lo:+.0f}..{hi:+.0f}°", **base)
        j4 = round(j4, 1)
        if wrist:
            model = _wrist_model(live, j4)
    else:
        mis = _misalign(jaw_axis(model, grasp, j4_keep), g_axis)
        if mis > J4_WARN_DEG:
            warnings.append(f"Bilek kullanılmadığı için çeneler nesne yüzüyle {mis:.0f}° açı yapıyor")
    return _finish_plan(model, obj, q_now, settings, speed_pct, use_j4, grasp, elbow, j4, grip_mm, g_name,
                        max_gap_mm, jaw_len_mm, warnings, base)


def _grasp_pose(model, obj, q_now, settings, use_j4, edges, depth, j4_keep, jaw_len_mm, geo):
    """Tutma duruşu, dal, eğim, iniş ve J4. Döner: PickPlan (hata) ya da
    (grasp, elbow, tilt, depth, want, j4, kenar, base)."""

    # 3) Erişim + bilek: tutma noktası için iki dirsek duruşu, takımı en dik olan seçilir. Takım eğikse
    #    gripper tabanı nesneye değmesin diye iniş kısaltılır ve plan o yükseklikte yeniden kurulur.
    want = depth
    for _ in range(8):
        grasp_xyz = np.array([obj.x, obj.y, obj.top - depth])
        lift_xyz = np.array([obj.x, obj.y, grasp_xyz[2] + settings.lift_mm])
        geo.update(grasp_xyz=grasp_xyz, lift_xyz=lift_xyz)
        cands, reasons = [], []
        for elbow in ("up", "down"):
            r = _solve(model, grasp_xyz, q_now, elbow)
            if r.solution is None:
                reasons.append(r.reason)
            else:
                cands.append((tilt_deg(model, r.solution), elbow, r.solution))
        if not cands:
            why = next((x for x in reasons if x and "dirsek duruşuyla" not in x), reasons[0] if reasons else "")
            return PickPlan(False, f"Tutma noktasına erişilemiyor: {why}", reachable=False, **geo)
        tilt, elbow, grasp = min(cands, key=lambda c: c[0])
        base = dict(grasp=grasp, elbow=elbow, tilt_deg=tilt, reachable=True, **geo)
        if use_j4:
            grip_mm, g_axis, g_name = edges[0]
            j4 = j4_for_axis(model, grasp, g_axis)
        else:
            j4 = j4_keep
            ja = jaw_axis(model, grasp, j4_keep)
            grip_mm, g_axis, g_name = min(edges, key=lambda e: _misalign(ja, e[1]))
        allowed = max_descent(model, grasp, j4, jaw_len_mm) - 2.0
        if depth <= allowed + 0.05:
            break
        if allowed < 3.0:
            return PickPlan(False, f"Takım dikeyden {tilt:.0f}° eğik: gripper tabanı nesneye değmeden çeneler "
                                   f"inemiyor (nesneyi başka bir konuma alın)", **base)
        depth = allowed - 0.3                   # eğim inişle biraz değişir: küçük pay
    else:
        return PickPlan(False, "Tutma yüksekliği bulunamadı (takım eğimi değişiyor)", **base)
    return grasp, elbow, tilt, depth, want, j4, (grip_mm, g_axis, g_name), base


def _finish_plan(model, obj, q_now, settings, speed_pct, use_j4, grasp, elbow, j4, grip_mm, g_name, max_gap_mm,
                 jaw_len_mm, warnings, base) -> PickPlan:
    # 4) Yaklaşma ve kaldırma aynı dirsek duruşunda (aradaki düz çizgiler sürekli kalsın).
    approach_xyz = base["approach_xyz"]
    ra = _solve(model, approach_xyz, grasp, elbow)
    if ra.solution is None:
        return PickPlan(False, f"Yaklaşma noktasına erişilemiyor ({settings.approach_mm:.0f} mm yukarısı): "
                               f"{ra.reason}", **base)
    rl = _solve(model, base["lift_xyz"], grasp, elbow)
    if rl.solution is None:
        return PickPlan(False, f"Kaldırma noktasına erişilemiyor ({settings.lift_mm:.0f} mm yukarısı): "
                               f"{rl.reason}", **base)
    approach, lift = ra.solution, rl.solution

    # 5) Gripper açıklığı nesneye göre.
    open_pct = round(_gap_to_pct(grip_mm + settings.open_margin_mm, max_gap_mm), 1)
    close_pct = round(_gap_to_pct(grip_mm - settings.squeeze_mm, max_gap_mm), 1)

    steps = [Step("GRIPPER", "Aç", grip=open_pct)]
    if use_j4:
        steps.append(Step("J4", "Bileği çevir", j4=j4))
    steps += [Step("MOVE_J", "Yaklaş", angles=list(approach)),
              Step("MOVE_L", "İn", angles=list(grasp)),
              Step("GRIPPER", "Tut", grip=close_pct),
              Step("MOVE_L", "Kaldır", angles=list(lift))]
    plan = PickPlan(True, "", steps=tuple(steps), approach=list(approach), lift=list(lift), grip_axis=g_name,
                    grip_mm=grip_mm, open_pct=open_pct, close_pct=close_pct, j4_deg=j4,
                    warnings=tuple(warnings), **base)

    # 6) Programı kuru kuruya planla: düz çizgiler, limitler, zemin, tekillik (mevcut planlayıcılarla).
    for it in check_program(model, plan.steps, list(q_now), speed_pct):
        if it.level == "error":
            return plan._replace(ok=False, reason=f"{plan.steps[it.index].name}: {it.text}")
    # 7) Tutarken ön kol nesneye değmemeli (gripper tabanı 3. adımda denetlendi).
    why = forearm_clash(model, grasp, obj, jaw_len_mm)
    if why:
        return plan._replace(ok=False, reason=f"İn: {why}")
    # 8) Yaklaşırken kol nesneye çarpmasın (inişte çeneler zaten nesneyi sarar, orada denetlenmez).
    i_app = next(k for k, s in enumerate(plan.steps) if s.type == "MOVE_J")
    pv = program_preview(model, plan.steps[i_app:i_app + 1], list(q_now), speed_pct,
                         tuple(getattr(model, "obstacles", ())) + (obj.aabb(settings.approach_clear_mm),))
    for it in pv.issues:
        if it.level == "error":
            return plan._replace(ok=False, reason=f"Yaklaşırken {it.text.replace('Çarpışma: ', '')}")
    return plan


def _misalign(ja: np.ndarray, g: np.ndarray) -> float:
    """Çene kapanma yönü ile kavranan kenarın yönü arasındaki açı (°, 0..90)."""
    c = abs(float(ja @ g)) / max(1e-9, float(np.linalg.norm(ja)) * float(np.linalg.norm(g)))
    return math.degrees(math.acos(min(1.0, c)))


def gripper_base_corners(model, deg: Sequence[float], j4_deg: float, jaw_len_mm: float = GRIPPER_JAW_MM[2]):
    """Gripper tabanının alt yüzünün (çenelerin çıktığı yüz) dört köşesi (4,3), mm."""
    ext = tool_axis(model, deg)
    xj = jaw_axis(model, deg, j4_deg)
    yj = np.cross(ext, xj)
    root = np.asarray(model.fk(deg).tcp, float) - ext * jaw_len_mm
    bw, bt, _ = GRIPPER_BASE_MM
    return np.array([root + xj * sx * bw / 2 + yj * sy * bt / 2 for sx in (-1, 1) for sy in (-1, 1)])


def max_descent(model, deg: Sequence[float], j4_deg: float, jaw_len_mm: float = GRIPPER_JAW_MM[2]) -> float:
    """Bu duruşta çene uçlarının, gripper tabanı üst yüze değmeden nesneye inebileceği en çok yükseklik (mm).
    Takım dik iken çene boyu kadar; eğildikçe tabanın alçak köşesi yüzünden kısalır."""
    tcp_z = float(model.fk(deg).tcp[2])
    return float(gripper_base_corners(model, deg, j4_deg, jaw_len_mm)[:, 2].min()) - tcp_z


def forearm_clash(model, deg: Sequence[float], obj: PickObject, jaw_len_mm: float = GRIPPER_JAW_MM[2],
                  margin_mm: float = 2.0) -> str:
    """Tutma duruşunda ön kol (dirsek -> J4 flanşı, `collision.LINK_RADIUS_MM` kapsül) nesneye değiyorsa açıklaması."""
    f = model.fk(deg)
    ext = tool_axis(model, deg)
    flange = np.asarray(f.tcp, float) - ext * (jaw_len_mm + GRIPPER_BASE_MM[2])
    box = obj.aabb()
    if _seg_box_distance(np.asarray(f.elbow, float), flange, np.array(box.lo, float), np.array(box.hi, float)) \
            < LINK_RADIUS_MM + margin_mm:
        return "ön kol nesneye değiyor"
    return ""


# ---- kuru koşu ----
class PickPreview(NamedTuple):
    points: np.ndarray        # (N,3) eklem açıları
    tcp: np.ndarray           # (N,3)
    grip: np.ndarray          # (N,) gripper açıklığı %
    j4: np.ndarray            # (N,) bilek açısı °
    attached: np.ndarray      # (N,) nesne gripper'da mı
    dt_ms: int
    duration: float
    hits: tuple               # yasak bölgeye/kendine çarpan nokta indeksleri
    issues: tuple


def pick_preview(model, plan: PickPlan, q_now: Sequence[float], speed_pct: int = 100,
                 grip_now: Optional[float] = None, j4_now: Optional[float] = None) -> PickPreview:
    """Planı baştan sona oynatılabilir yola çevirir: kol açıları + gripper, J4 ve nesnenin taşınması.
    Gripper ve J4 adımlarında kol durur; o sürede kareler tekrarlanır ki ikizde açılıp kapanma görünsün."""
    steps = list(plan.steps)
    if any(st.type == "J4" for st in steps):          # bilekli kolda uç noktası planlanan J4 ile hesaplanır
        model = _wrist_model(model, plan.j4_deg)
    pv = program_preview(model, steps, list(q_now), speed_pct, tuple(getattr(model, "obstacles", ())))
    pts, tcp = np.asarray(pv.points, float), np.asarray(pv.tcp, float)
    if len(pts) == 0:
        pts = np.asarray([list(q_now)], float)
        tcp = model.fk_many(pts)[1]
    dt = max(1, int(pv.dt_ms))
    grip = 50.0 if grip_now is None else float(grip_now)
    j4 = 0.0 if j4_now is None else float(j4_now)
    held = False
    out_p, out_t, out_g, out_j, out_a = [], [], [], [], []
    hit_set = set(pv.hits)
    hits: List[int] = []

    def emit(k: int, g: float, j: float, a: bool):
        if k in hit_set:
            hits.append(len(out_p))
        out_p.append(pts[k]), out_t.append(tcp[k]), out_g.append(g), out_j.append(j), out_a.append(a)

    starts = list(pv.starts)
    last_k = 0                                   # kolun o anki duruşu (son yazılan nokta)
    for i, st in enumerate(steps):
        if st.type in ("GRIPPER", "J4"):
            dur = GRIPPER_STEP_S if st.type == "GRIPPER" else min(2.0, abs(st.j4 - j4) / 90.0 + J4_SETTLE_S)
            n = max(2, min(HOLD_FRAMES_MAX, int(round(dur * 1000.0 / dt))))
            g0, j0 = grip, j4
            for s in range(n):
                t = (s + 1) / n
                if st.type == "GRIPPER":
                    grip = g0 + (st.grip - g0) * t
                else:
                    j4 = j0 + (st.j4 - j0) * t
                emit(last_k, grip, j4, held)
            if st.type == "GRIPPER":
                held = st.grip < plan.open_pct - 1e-6      # kapanış nesneyi tutar, açılış bırakır
            continue
        k0 = min(starts[i], len(pts) - 1) if i < len(starts) else len(pts)
        k1 = next((starts[j] for j in range(i + 1, len(starts)) if steps[j].type not in ("GRIPPER", "J4")),
                  len(pts))
        for k in range(k0, min(k1, len(pts))):
            emit(k, grip, j4, held)
            last_k = k
    return PickPreview(points=np.asarray(out_p, float), tcp=np.asarray(out_t, float),
                       grip=np.asarray(out_g, float), j4=np.asarray(out_j, float),
                       attached=np.asarray(out_a, bool), dt_ms=dt, duration=pv.duration,
                       hits=tuple(hits), issues=tuple(pv.issues))


def summary(plan: PickPlan) -> str:
    """Tek satır özet (arayüz ve onay penceresi için)."""
    if not plan.ok:
        return plan.reason
    txt = (f"Tutma noktası X {plan.grasp_xyz[0]:+.0f}  Y {plan.grasp_xyz[1]:+.0f}  Z {plan.grasp_xyz[2]:+.0f} mm · "
           f"{plan.grip_axis} {plan.grip_mm:.0f} mm, gripper açık %{plan.open_pct:.0f} → tut %{plan.close_pct:.0f} · "
           f"J4 {plan.j4_deg:+.0f}° · dirsek {'yukarı' if plan.elbow == 'up' else 'aşağı'}")
    return txt
