"""Telemetri kaydını geri yükleme ve çözümleme (saf numpy; UI ve donanımdan bağımsız).

CsvRecorder'ın yazdığı oturum dosyası okunur, eklem hızı/ivmesi türetilir ve eklem torku tahmin edilir.

- Türevler ham telemetriden değil, kısa pencereli hareketli ortalamadan alınır: 50 Hz'de 0.02°
  sayısallaştırma gürültüsü iki kez türevlenince ivmeyi tamamen boğuyor. Pencere `SMOOTH_WIN` örnek.
- Tork tahmini noktasal kütle modelidir (yerçekimi + atalet). Kütleler CLAUDE.md'deki STEP analizi
  varsayımlarıdır; link kütleleri bilinmediği için 0 gelir ve girildikçe tahmin iyileşir.
  J1 ekseni dikey olduğundan yerçekimi torku taşımaz, yalnızca atalet görünür.
"""
from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence

import numpy as np

from .config import JOINTS, N_JOINTS, data_dir
from .kinematics import KinematicModel

G = 9.80665
SMOOTH_WIN = 7                 # türev öncesi hareketli ortalama penceresi (örnek)
MAX_SAMPLES = 120_000          # bellek tavanı: daha uzun kayıt seyreltilerek yüklenir (~40 dk @50 Hz)
HEADER0 = "unix_s"


@dataclass(frozen=True)
class TorqueParams:
    """Noktasal kütle modeli (gram). Varsayımlar CLAUDE.md STEP analizinden; link kütleleri bilinmiyor."""
    upper_arm_g: float = 0.0       # J2 -> J3 link (bilinmiyor; girilince hesaba katılır)
    forearm_g: float = 0.0         # J3 -> TCP link (bilinmiyor)
    j3_motor_g: float = 280.0      # dirsek motoru, dirsek ekseninde
    wrist_g: float = 188.0         # bilek + gripper, uçta
    payload_g: float = 200.0       # yük, uçta

    def total_g(self) -> float:
        return self.upper_arm_g + self.forearm_g + self.j3_motor_g + self.wrist_g + self.payload_g


@dataclass(frozen=True)
class Session:
    """Bir oturum kaydı. Diziler sabit boylu ve aynı uzunlukta (N)."""
    path: str
    t: np.ndarray                  # (N,) saniye, ilk örnek 0
    angles: np.ndarray             # (N,3) derece (motor açısı)
    enabled: np.ndarray            # (N,) bool
    homed: np.ndarray              # (N,) bool
    speed: np.ndarray              # (N,) % (bilinmiyorsa nan)
    states: tuple                  # (N,) durum adı
    decimated: int = 1             # 1'den büyükse kayıt bu oranda seyreltildi
    dropped_rows: int = 0          # okunamayan satır sayısı

    # ---- türetilmiş (tembel değil: yükte bir kez hesaplanır) ----
    vel: Optional[np.ndarray] = None       # (N,3) derece/s
    acc: Optional[np.ndarray] = None       # (N,3) derece/s^2
    tcp: Optional[np.ndarray] = None       # (N,3) mm
    torque: Optional[np.ndarray] = None    # (N,3) N·m

    @property
    def n(self) -> int:
        return len(self.t)

    @property
    def duration(self) -> float:
        return float(self.t[-1] - self.t[0]) if self.n else 0.0

    @property
    def rate_hz(self) -> float:
        return (self.n - 1) / self.duration if self.duration > 0 else 0.0

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    def index_at(self, t_s: float) -> int:
        if self.n == 0:
            return 0
        return int(np.clip(np.searchsorted(self.t, t_s), 0, self.n - 1))

    def state_at(self, i: int) -> str:
        return self.states[i] if 0 <= i < len(self.states) else ""

    def alarm_spans(self) -> List[tuple]:
        """Kayıttaki alarm aralıkları: [(t_başlangıç, t_bitiş, durum)] (ESTOP / FAULT_COMM)."""
        from .config import LATCHED_STATES
        out: List[tuple] = []
        cur = None
        for i, st in enumerate(self.states):
            bad = st in LATCHED_STATES
            if bad and cur is None:
                cur = (float(self.t[i]), st)
            elif not bad and cur is not None:
                out.append((cur[0], float(self.t[i]), cur[1]))
                cur = None
        if cur is not None:
            out.append((cur[0], float(self.t[-1]), cur[1]))
        return out

    def summary(self) -> dict:
        d = dict(satir=self.n, sure_s=self.duration, hz=self.rate_hz,
                 seyreltme=self.decimated, bozuk_satir=self.dropped_rows,
                 alarm=len(self.alarm_spans()))
        if self.vel is not None:
            d["max_hiz"] = [float(np.max(np.abs(self.vel[:, k]))) for k in range(N_JOINTS)]
            d["max_ivme"] = [float(np.max(np.abs(self.acc[:, k]))) for k in range(N_JOINTS)]
        if self.torque is not None:
            d["max_tork"] = [float(np.max(np.abs(self.torque[:, k]))) for k in range(N_JOINTS)]
        return d


def recordings_dir() -> str:
    d = os.path.join(data_dir(), "recordings")
    os.makedirs(d, exist_ok=True)
    return d


def list_recordings(folder: Optional[str] = None) -> List[str]:
    """Kayıt klasöründeki CSV dosyaları, en yenisi başta."""
    folder = folder or recordings_dir()
    try:
        names = [os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(".csv")]
    except OSError:
        return []
    return sorted(names, key=lambda p: os.path.getmtime(p), reverse=True)


def _moving_average(x: np.ndarray, w: int) -> np.ndarray:
    """Kenarları koruyan hareketli ortalama (sütun başına)."""
    if w < 2 or len(x) < w:
        return x.astype(float)
    k = np.ones(w) / w
    pad = w // 2
    out = np.empty_like(x, dtype=float)
    for c in range(x.shape[1]):
        p = np.pad(x[:, c].astype(float), (pad, pad), mode="edge")
        out[:, c] = np.convolve(p, k, mode="same")[pad:pad + len(x)]
    return out


def _derivative(y: np.ndarray, t: np.ndarray, edge: int = SMOOTH_WIN) -> np.ndarray:
    """Merkezi fark; zaman adımı eşit olmasa da çalışır, duran saatte 0 döner.

    Kayıt başı ve sonundaki `edge` örnek, yumuşatma penceresinin kenar etkisiyle yapay sıçrama
    gösterir (ikinci türevde kat kat büyür); o örnekler ilk geçerli değerle doldurulur.
    """
    n = len(t)
    if n < 2:
        return np.zeros_like(y, dtype=float)
    dt = np.gradient(t)
    dt = np.where(np.abs(dt) < 1e-9, np.nan, dt)
    d = np.gradient(y, axis=0) / dt[:, None]
    d = np.nan_to_num(d, nan=0.0, posinf=0.0, neginf=0.0)
    e = min(edge, n // 2)
    if e > 0:
        d[:e] = d[e]
        d[n - e:] = d[n - e - 1]
    return d


def load_csv(path: str, model: Optional[KinematicModel] = None,
             params: Optional[TorqueParams] = None, max_samples: int = MAX_SAMPLES) -> Session:
    """Oturum CSV'sini oku ve çözümle. Bozuk satırlar atlanır, uzun kayıt seyreltilir."""
    cols = [f"{j.key}_deg" for j in JOINTS]
    rows: List[tuple] = []
    dropped = 0
    with open(path, "r", newline="", encoding="utf-8") as f:
        rd = csv.reader(f)
        try:
            head = next(rd)
        except StopIteration:
            raise ValueError("Kayıt dosyası boş")
        if not head or head[0] != HEADER0 or any(c not in head for c in cols):
            raise ValueError("Bu dosya bir oturum kaydı değil (başlık uyuşmuyor)")
        ix = {name: i for i, name in enumerate(head)}
        ia = [ix[c] for c in cols]
        for r in rd:
            try:
                t = float(r[ix["unix_s"]])
                a = tuple(float(r[i]) for i in ia)
                st = r[ix["state"]] if "state" in ix else ""
                en = bool(int(r[ix["enabled"]])) if "enabled" in ix else False
                hm = bool(int(r[ix["homed"]])) if "homed" in ix else False
                sp = r[ix["speed_pct"]] if "speed_pct" in ix else ""
                rows.append((t, a, st, en, hm, float(sp) if sp not in ("", None) else math.nan))
            except (ValueError, IndexError, KeyError):
                dropped += 1
    if not rows:
        raise ValueError("Kayıtta okunabilir satır yok")
    step = max(1, math.ceil(len(rows) / max_samples))
    if step > 1:
        rows = rows[::step]
    t = np.array([r[0] for r in rows], float)
    t = t - t[0]
    s = Session(path=path, t=t,
                angles=np.array([r[1] for r in rows], float),
                states=tuple(r[2] for r in rows),
                enabled=np.array([r[3] for r in rows], bool),
                homed=np.array([r[4] for r in rows], bool),
                speed=np.array([r[5] for r in rows], float),
                decimated=step, dropped_rows=dropped)
    return analyze(s, model, params)


def analyze(s: Session, model: Optional[KinematicModel] = None,
            params: Optional[TorqueParams] = None) -> Session:
    """Hız, ivme, TCP ve tork dizilerini hesaplayıp oturuma ekler."""
    sm = _moving_average(s.angles, SMOOTH_WIN)
    vel = _derivative(sm, s.t)
    acc = _derivative(_moving_average(vel, SMOOTH_WIN), s.t)
    tcp = None
    torque = None
    if model is not None:
        tcp = model.fk_many(s.angles)[1]
        torque = joint_torques(model, s.angles, params or TorqueParams(), acc)
    return replace(s, vel=vel, acc=acc, tcp=tcp, torque=torque)


def joint_torques(model: KinematicModel, angles_deg: np.ndarray, params: TorqueParams,
                  acc_deg_s2: Optional[np.ndarray] = None) -> np.ndarray:
    """Eklem torku tahmini (N·m), (N,3).

    Yerçekimi: kol düzlemindeki yatay kol uzunlukları ile noktasal kütleler.
    Atalet: her eklem için eksene göre nokta kütle eylemsizliği (I = Σ m r²) çarpı açısal ivme.
    """
    a = np.atleast_2d(np.asarray(angles_deg, float))
    n = len(a)
    sign = np.array([mp.sign for mp in model.maps], float)
    off = np.array([mp.offset_deg for mp in model.maps], float)
    q = np.radians((a - off) * sign)                        # (N,3) radyan, model açıları
    l3e, _, phi = model._eff()                              # bilek sabit: J3 -> TCP eşdeğer boy ve açı kayması
    q2, q3 = q[:, 1], q[:, 2] + phi
    l2, l3 = model.l2 / 1000.0, l3e / 1000.0                # m
    m = np.array([params.upper_arm_g, params.forearm_g, params.j3_motor_g,
                  params.wrist_g, params.payload_g]) / 1000.0
    m_ua, m_fa, m_m3, m_wr, m_pl = m

    # yatay (radyal) kol uzunlukları: q2 dikeyden ölçülür -> yatay bileşen sin(q2)
    r_elbow = l2 * np.sin(q2)
    r_tcp = r_elbow + l3 * np.sin(q2 + q3)
    r_ua = 0.5 * r_elbow                                     # üst kol ağırlık merkezi
    r_fa = r_elbow + 0.5 * l3 * np.sin(q2 + q3)              # ön kol ağırlık merkezi

    tau2 = G * (m_ua * r_ua + m_m3 * r_elbow + m_fa * r_fa + (m_wr + m_pl) * r_tcp)
    tau3 = G * (m_fa * (r_fa - r_elbow) + (m_wr + m_pl) * (r_tcp - r_elbow))

    # eksene uzaklıklar (atalet için): J2 ve J3 eksenleri kol düzlemine dik
    d_el, d_tcp = l2, np.full(n, l3, float)
    i2 = m_ua * (0.5 * l2) ** 2 + m_m3 * d_el ** 2 + m_fa * _dist2(l2, l3, q3, 0.5) + \
        (m_wr + m_pl) * _dist2(l2, l3, q3, 1.0)
    i3 = m_fa * (0.5 * l3) ** 2 + (m_wr + m_pl) * d_tcp ** 2
    # J1 (dikey eksen): yerçekimi torku yok, yalnızca atalet (yatay yarıçaplar)
    i1 = m_ua * r_ua ** 2 + m_m3 * r_elbow ** 2 + m_fa * r_fa ** 2 + (m_wr + m_pl) * r_tcp ** 2

    tau = np.zeros((n, N_JOINTS))
    tau[:, 1] = tau2
    tau[:, 2] = tau3
    if acc_deg_s2 is not None and len(acc_deg_s2) == n:
        al = np.radians(np.asarray(acc_deg_s2, float))
        # atalet torku eklem ekseninde: işaret yönü tersse de büyüklük aynı (sign² = 1)
        tau[:, 0] += i1 * al[:, 0]
        tau[:, 1] += i2 * al[:, 1]
        tau[:, 2] += i3 * al[:, 2]
    return tau


def _dist2(l2: float, l3: float, q3: np.ndarray, frac: float) -> np.ndarray:
    """J2 ekseninden, ön kol üzerinde frac oranındaki noktaya uzaklığın karesi (kosinüs teoremi)."""
    d = frac * l3
    return l2 ** 2 + d ** 2 + 2 * l2 * d * np.cos(q3)


def joint_limit_margin(s: Session) -> List[float]:
    """Her eklem için kayıt boyunca limite en yakın kalan pay (derece)."""
    out = []
    for k, j in enumerate(JOINTS):
        col = s.angles[:, k]
        out.append(float(min(np.min(col - j.min_deg), np.min(j.max_deg - col))) if s.n else 0.0)
    return out


def speed_envelope(s: Session) -> List[tuple]:
    """Her eklem için (en yüksek |hız|, limitin yüzdesi, en yüksek |ivme|, limitin yüzdesi)."""
    out = []
    for k, j in enumerate(JOINTS):
        v = float(np.max(np.abs(s.vel[:, k]))) if s.vel is not None and s.n else 0.0
        a = float(np.max(np.abs(s.acc[:, k]))) if s.acc is not None and s.n else 0.0
        out.append((v, 100.0 * v / j.max_vel, a, 100.0 * a / j.max_acc))
    return out


def resample(s: Session, hz: float) -> tuple:
    """Grafik için sabit adımlı örnekleme: (t, değerler) — çizim maliyetini sınırlar."""
    if s.n == 0:
        return np.zeros(0), np.zeros((0, N_JOINTS))
    step = max(1, int(round(s.rate_hz / max(hz, 1e-6))))
    return s.t[::step], s.angles[::step]


def to_sequence(s: Session, decimate: int = 1) -> Sequence[Sequence[float]]:
    """3B ikizi sürmek için açı dizisi."""
    return s.angles[::max(1, decimate)]
