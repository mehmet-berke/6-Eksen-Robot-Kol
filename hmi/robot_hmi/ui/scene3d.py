"""Yazılımsal 3B geometri: ilkel (cylinder/disk/box) üçgen üreticileri ve basit STL yükleyici.

OpenGL yok; üçgenler numpy dizileridir, viewer3d bunları QPainter ile çizer. Böylece
exe her Windows'ta sürücü derdi olmadan çalışır ve başsız test edilebilir.
"""
from __future__ import annotations
import struct
import numpy as np


class TriSink:
    """Üçgen biriktirici: verts (N,3), tris (M,3) indeks, renk (M,3) 0..1."""

    def __init__(self):
        self.V: list = []
        self.F: list = []
        self.C: list = []

    def _add(self, verts, faces, color):
        base = len(self.V)
        self.V.extend(verts)
        for a, b, c in faces:
            self.F.append((base + a, base + b, base + c))
            self.C.append(color)

    def arrays(self):
        if not self.F:
            return np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros((0, 3))
        return np.asarray(self.V, float), np.asarray(self.F, int), np.asarray(self.C, float)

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
        verts, faces = [], []
        for i in range(seg):
            a = 2 * np.pi * i / seg
            d = math_cos(a) * x + math_sin(a) * y
            verts.append(p0 + r * d)
            verts.append(p1 + r * d)
        for i in range(seg):
            i0, i1 = 2 * i, 2 * i + 1
            j0, j1 = 2 * ((i + 1) % seg), 2 * ((i + 1) % seg) + 1
            faces.append((i0, j0, j1)); faces.append((i0, j1, i1))
        if caps:
            c0 = len(verts); verts.append(p0)
            c1 = len(verts); verts.append(p1)
            for i in range(seg):
                j = (i + 1) % seg
                faces.append((c0, 2 * j, 2 * i))
                faces.append((c1, 2 * i + 1, 2 * j + 1))
        self._add(verts, faces, color)

    def box(self, center, size, color, R=None):
        cx = np.asarray(center, float); sx = np.asarray(size, float) / 2.0
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * sx
        if R is not None:
            corners = corners @ np.asarray(R, float).T
        corners = corners + cx
        f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
        self._add(corners, f, color)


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
