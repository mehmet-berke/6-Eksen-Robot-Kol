"""Yazılımsal 3B geometri: ilkel (cylinder/disk/box) üçgen üreticileri ve basit STL yükleyici.

OpenGL yok; üçgenler numpy dizileridir, viewer3d bunları raster.py ile piksellere döker. Böylece
exe her Windows'ta sürücü derdi olmadan çalışır ve başsız test edilebilir.
"""
from __future__ import annotations
import math
import struct
import numpy as np


class TriSink:
    """Üçgen biriktirici: verts (N,3), tris (M,3) indeks, renk (M,3) 0..1, köşe normalleri (M,3,3).
    Parçalar numpy bloğu olarak birikir (mesh'ler binlerce üçgen; Python döngüsü olmadan eklenir).
    Normal verilmeyen parça düz (yüz normali) gölgelenir."""

    def __init__(self):
        self._V: list = []
        self._F: list = []
        self._C: list = []
        self._N: list = []
        self._n = 0

    def _add(self, verts, faces, color, normals=None):
        faces = np.asarray(faces, int).reshape(-1, 3)
        self.add_arrays(verts, faces, np.tile(np.asarray(color, float), (len(faces), 1)), normals)

    def add_arrays(self, verts, faces, colors, normals=None):
        """Hazır mesh: verts (N,3), faces (M,3) yerel indeks, colors (M,3), normals (M,3,3) ya da None."""
        verts = np.asarray(verts, float).reshape(-1, 3)
        faces = np.asarray(faces, int).reshape(-1, 3)
        if normals is None:
            a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
            n = np.cross(b - a, c - a)
            n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
            normals = np.repeat(n[:, None, :], 3, axis=1)
        self._V.append(verts)
        self._F.append(faces + self._n)
        self._C.append(np.asarray(colors, float).reshape(-1, 3))
        self._N.append(np.asarray(normals, float).reshape(-1, 3, 3))
        self._n += len(verts)

    def arrays(self):
        if not self._F:
            return np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros((0, 3))
        return np.concatenate(self._V), np.concatenate(self._F), np.concatenate(self._C)

    def normals(self):
        """Köşe normalleri (M,3,3), arrays() üçgenleriyle aynı sırada."""
        return np.concatenate(self._N) if self._N else np.zeros((0, 3, 3))

    # ---- ilkel şekiller ----
    def cylinder(self, p0, p1, r, color, seg=20, caps=True):
        p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
        axis = p1 - p0
        L = np.linalg.norm(axis)
        if L < 1e-9:
            return
        z = axis / L
        x = np.cross(z, [0, 0, 1.0])
        if np.linalg.norm(x) < 1e-6:
            x = np.cross(z, [1.0, 0, 0])
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        verts, faces, norms, dirs = [], [], [], []
        for i in range(seg):
            a = 2 * np.pi * i / seg
            d = math_cos(a) * x + math_sin(a) * y
            dirs.append(d)
            verts.append(p0 + r * d)
            verts.append(p1 + r * d)
        for i in range(seg):                                      # yan yüz: radyal normal (yuvarlak görünür)
            i0, i1 = 2 * i, 2 * i + 1
            j = (i + 1) % seg
            j0, j1 = 2 * j, 2 * j + 1
            faces.append((i0, j0, j1)); norms.append((dirs[i], dirs[j], dirs[j]))
            faces.append((i0, j1, i1)); norms.append((dirs[i], dirs[j], dirs[i]))
        if caps:                                                  # kapaklar düz
            c0 = len(verts); verts.append(p0)
            c1 = len(verts); verts.append(p1)
            for i in range(seg):
                j = (i + 1) % seg
                faces.append((c0, 2 * j, 2 * i)); norms.append((-z, -z, -z))
                faces.append((c1, 2 * i + 1, 2 * j + 1)); norms.append((z, z, z))
        self._add(verts, faces, color, np.array(norms, float))

    def box(self, center, size, color, R=None):
        cx = np.asarray(center, float); sx = np.asarray(size, float) / 2.0
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * sx
        if R is not None:
            corners = corners @ np.asarray(R, float).T
        corners = corners + cx
        f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
        self._add(corners, f, color)


class RobotMeshes:
    """Gerçek tasarımın parça mesh'leri (mechanical/step_to_meshes.py, Montaj1.STEP'ten), sıfır (dik) duruşta,
    model çerçevesinde mm: base (sabit), link1 (J1), link2 (üst kol, J2), link3 (ön kol + J4 yuvası, J3).
    malzeme: 0 gövde, 1 eklem/yuva, 2 motor. joints: J2 ekseni noktası S, J3 ekseni noktası E0, J4 korna yüzü.
    normals: link -> köşe normalleri (M,3,3) ya da None (eski dosya: düz gölge).
    Bilek modülü (varsa): wrist0 (J4 halkası, ön kola bağlı), link4 (J4), link5 (J5), link6 (J6, uç flanşı);
    wrist = J4 servo çerçevesi (orijin, x, y, z) sıfır duruşta, wrist_dims = (J5 yüksekliği, J6 kaçıklığı, flanş)."""
    LINKS = ("base", "link1", "link2", "link3")
    WRIST_LINKS = ("wrist0", "link4", "link5", "link6")

    def __init__(self, parts: dict, shoulder, elbow, flange, normals: dict | None = None,
                 wrist=None, wrist_dims=None):
        self.parts = parts                      # link -> (V (N,3), F (M,3), M (M,))
        self.normals = normals or {}
        self.shoulder = np.asarray(shoulder, float)
        self.elbow = np.asarray(elbow, float)
        self.flange = np.asarray(flange, float)
        self.wrist = None if wrist is None else np.asarray(wrist, float)          # (4,3): o, x, y, z
        self.wrist_dims = None if wrist_dims is None else np.asarray(wrist_dims, float)

    @property
    def has_wrist(self) -> bool:
        return self.wrist is not None and all(k in self.parts for k in self.WRIST_LINKS)

    @property
    def triangles(self) -> int:
        return sum(len(f) for _, f, _ in self.parts.values())

    def poses(self, q1: float, q2: float, q3: float, q4: float = 0.0, q5: float = 0.0, q6: float = 0.0) -> dict:
        """Eklem açıları (model, radyan) -> her parçanın (R, t) dönüşümü: dünya = R @ yerel + t.
        J4/J5/J6 bilek modülünün kendi eksenlerinde (sağ el kuralı, servo mili yönünde) döndürür."""
        c, s = np.cos(q1), np.sin(q1)
        r1 = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])

        def ry(a):
            c, s = np.cos(a), np.sin(a)
            return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
        r2 = r1 @ ry(q2)
        t2 = r1 @ (self.shoulder - ry(q2) @ self.shoulder)
        r3 = r2 @ ry(q3)
        t3 = r2 @ (self.elbow - ry(q3) @ self.elbow) + t2
        out = {"base": (np.eye(3), np.zeros(3)), "link1": (r1, np.zeros(3)), "link2": (r2, t2), "link3": (r3, t3)}
        if self.has_wrist:
            o, x, y, z = self.wrist
            h5, j6, _ = self.wrist_dims
            out["wrist0"] = (r3, t3)
            R, t = r3, t3
            for link, (p, d), a in (("link4", (o, z), q4), ("link5", (o + h5 * z, y), q5),
                                    ("link6", (o + j6 * y, z), q6)):
                Ra = axis_rot(d, a)                                   # yerel (sıfır duruş) eksen etrafında
                R, t = R @ Ra, R @ (p - Ra @ p) + t
                out[link] = (R, t)
        return out


def axis_rot(d, a: float) -> np.ndarray:
    """Birim d ekseni etrafında a radyan (Rodrigues)."""
    d = np.asarray(d, float)
    d = d / np.linalg.norm(d)
    K = np.array([[0.0, -d[2], d[1]], [d[2], 0.0, -d[0]], [-d[1], d[0], 0.0]])
    return np.eye(3) + math.sin(a) * K + (1.0 - math.cos(a)) * (K @ K)


def load_robot_meshes(path) -> "RobotMeshes | None":
    """robot_meshes.npz -> RobotMeshes; dosya yok/bozuksa None (viewer ilkel modele döner)."""
    try:
        with np.load(path) as z:
            parts, normals = {}, {}
            wrist = ("wrist" in z.files and "wrist_dims" in z.files
                     and all(k + "_v" in z.files for k in RobotMeshes.WRIST_LINKS))
            for link in RobotMeshes.LINKS + (RobotMeshes.WRIST_LINKS if wrist else ()):
                v = np.asarray(z[link + "_v"], float)
                f = np.asarray(z[link + "_f"], int)
                m = np.asarray(z[link + "_m"], int)
                if v.ndim != 2 or v.shape[1] != 3 or f.ndim != 2 or f.shape[1] != 3 or len(m) != len(f) \
                        or (len(f) and (f.min() < 0 or f.max() >= len(v))) or not np.isfinite(v).all():
                    return None
                parts[link] = (v, f, m)
                if link + "_n" in z.files:
                    n = np.asarray(z[link + "_n"], float) / 127.0
                    if n.shape != (len(f), 3, 3) or not np.isfinite(n).all():
                        return None
                    normals[link] = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-9)
            j = np.asarray(z["joints"], float)
            if j.shape != (3, 3) or not np.isfinite(j).all():
                return None
            wf = wd = None
            if wrist:
                wf, wd = np.asarray(z["wrist"], float), np.asarray(z["wrist_dims"], float)
                if wf.shape != (4, 3) or wd.shape != (3,) or not (np.isfinite(wf).all() and np.isfinite(wd).all()):
                    return None
        return RobotMeshes(parts, j[0], j[1], j[2], normals, wf, wd)
    except (OSError, KeyError, ValueError):
        return None


def math_cos(a): return float(np.cos(a))
def math_sin(a): return float(np.sin(a))


def load_stl(path):
    """ASCII veya binary STL -> (verts (N,3), faces (M,3)). Basit, bağımlılıksız."""
    with open(path, "rb") as f:
        head = f.read(5)
        f.seek(0)
        if head == b"solid":
            txt = f.read().decode("ascii", "ignore")
            if "facet" in txt:
                return _ascii_stl(txt)
        return _binary_stl(path)


def _binary_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        verts, faces = [], []
        for i in range(n):
            data = f.read(50)
            if len(data) < 50:
                break
            v = struct.unpack("<12f", data[:48])
            b = len(verts)
            verts.extend([v[3:6], v[6:9], v[9:12]])
            faces.append((b, b + 1, b + 2))
    return np.asarray(verts, float), np.asarray(faces, int)


def _ascii_stl(txt):
    verts, faces = [], []
    cur = []
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("vertex"):
            cur.append([float(x) for x in line.split()[1:4]])
            if len(cur) == 3:
                b = len(verts); verts.extend(cur)
                faces.append((b, b + 1, b + 2)); cur = []
    return np.asarray(verts, float), np.asarray(faces, int)
