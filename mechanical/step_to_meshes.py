"""Montaj1.STEP -> HMI 3B ikizinin parça mesh'leri (hmi/robot_hmi/assets/meshes/robot_meshes.npz).

Yalnız geliştiricide çalışır; uygulama bu betiği değil, ürettiği küçük .npz dosyasını kullanır.
Gerekenler: build123d (OCP ile), numpy, fast-simplification.

    python mechanical/step_to_meshes.py Montaj1.STEP hmi/robot_hmi/assets/meshes/robot_meshes.npz

Ne yapar:
1. Eklem eksenlerini montajdaki silindir yüzlerinden bulur: J1/J2/J3 = "1.33" dişli parçalarının
   r44 göbek silindirleri, ön kol ekseni = ön koldaki (ikinci "omuzkol") r22.5 boru, J4 mili = MG996R'nin
   r3 spline silindiri. Taban alt yüzü = "alt taban vida delikli" parçasının en alt noktası.
2. Model çerçevesine taşır: orijin taban alt yüzünde J1 ekseni, z = J1, y = J2 ekseni, x = ileri.
3. Montaj kolu bükülü durduğu için üst kolu J2 etrafında, ön kolu J3 etrafında döndürerek sıfır
   (dik) duruşa getirir. Viewer3D her karede yalnız bu dört parçayı döndürür.
4. Üçgen sayısını QPainter'ın kaldıracağı düzeye indirir: 4 mm ızgarada köşe birleştirme + quadric
   seyreltme. Step motorlar düz kutu olarak eklenir (asıl modelleri 67 bin üçgen).
Gripper (MakerWorld modeli, paylaşılamaz lisans) montajda yok ve buraya hiç girmez; HMI onu sade çizer.
"""
from __future__ import annotations

import math
import sys

import numpy as np

LINKS = {      # parça adı, montajdaki kaçıncı kopyası, malzeme (0 gövde, 1 eklem/yuva, 2 motor)
    "base": [("alt taban vida delikli", 0, 0), ("alt çevre güncel", 0, 0), ("alt üst kapak", 0, 1)],
    "link1": [("omuz alt taban", 0, 0), ("2", 0, 1), ("NEMA", 1, 2)],
    "link2": [("omuzkol", 0, 0), ("1.33", 1, 1), ("3", 0, 1), ("NEMA", 2, 2)],
    "link3": [("omuzkol", 1, 0), ("1.33", 2, 1), ("123123", 0, 1), ("mg996R_v2.step", 0, 2)],
}
CELL_MM = 4.0
REDUCTION = 0.6
FLANGE_FROM_J3_MM = 256.5      # J3 ekseninden MG996R korna yüzüne (ön kol boyunca)


def _unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def _cylinders(shape, radius, tol=0.05):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    out = []
    for f in shape.faces():
        s = BRepAdaptor_Surface(f.wrapped)
        if s.GetType() == GeomAbs_Cylinder and abs(s.Cylinder().Radius() - radius) < tol:
            ax = s.Cylinder().Axis()
            p, d = ax.Location(), ax.Direction()
            out.append((np.array([p.X(), p.Y(), p.Z()]), _unit([d.X(), d.Y(), d.Z()]), f.area))
    if not out:
        raise SystemExit(f"r{radius} silindiri bulunamadı")
    return max(out, key=lambda c: c[2])[:2]


def _tess(shape):
    v, t = shape.tessellate(0.5, 0.5)
    return np.array([(p.X, p.Y, p.Z) for p in v]), np.array(t, int)


def _cluster(pts, tri, cell):
    key = np.floor(pts / cell).astype(np.int64)
    uq, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    rep = np.zeros((len(uq), 3))
    np.add.at(rep, inv, pts)
    rep /= np.bincount(inv)[:, None]
    t = inv[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    _, first = np.unique(np.sort(t, 1), axis=0, return_index=True)
    t = t[np.sort(first)]
    used = np.unique(t)
    remap = -np.ones(len(rep), int)
    remap[used] = np.arange(len(used))
    return rep[used], remap[t]


def _box(lo, hi):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    v = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                  [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]])
    f = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                  [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])
    return v, f


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def main(step_path, out_path):
    import fast_simplification
    from build123d import import_step
    asm = import_step(step_path)
    parts: dict = {}
    for k in asm.children:
        parts.setdefault(k.label, []).append(k)
    nemas = [k for k in asm.children if k.label.startswith("nema17")]

    j1p, j1d = _cylinders(parts["1.33"][0], 44.0)
    j2p, j2d = _cylinders(parts["1.33"][1], 44.0)
    j3p, _ = _cylinders(parts["1.33"][2], 44.0)
    fap, fad = _cylinders(parts["omuzkol"][1], 22.5)
    shp, _ = _cylinders(parts["mg996R_v2.step"][0], 3.0)
    w = j1d if j1d[2] > 0 else -j1d
    if fad @ (j3p - fap) > 0:                              # ön kol yönü: J3'ten uzağa
        fad = -fad
    v = _unit(j2d - (j2d @ w) * w)
    u = np.cross(v, w)
    bottom = min(_tess(parts["alt taban vida delikli"][0])[0] @ w) - (j1p @ w)
    origin = j1p + w * bottom
    rot = np.stack([u, v, w])

    def tf(p):
        return (np.atleast_2d(p) - origin) @ rot.T

    s = np.array([0.0, 0.0, tf(j2p)[0][2]])
    es = tf(j3p)[0] - s
    q2s, l2 = math.atan2(es[0], es[2]), math.hypot(es[0], es[2])
    fa = fad @ rot.T
    q3s = math.atan2(fa[0], fa[2]) - q2s
    e0 = s + np.array([0.0, 0.0, l2])

    def upper(p):
        return (p - s) @ _ry(-q2s).T + s

    def fore(p):
        return (upper(p) - e0) @ _ry(-q3s).T + e0

    pose = {"base": lambda p: p, "link1": lambda p: p, "link2": upper, "link3": fore}
    out = {}
    for link, items in LINKS.items():
        vs, fs, ms, n0 = [], [], [], 0
        for name, idx, mat in items:
            if name == "NEMA":
                nm = nemas[idx]
                pts = np.concatenate([_tess(ch.moved(nm.location))[0] for ch in nm.children])
                pts = pose[link](tf(pts))
                pv, pf = _box(np.percentile(pts, 0.5, axis=0), np.percentile(pts, 99.5, axis=0))
            else:
                pts, tri = _tess(parts[name][idx])
                pts, tri = _cluster(pose[link](tf(pts)), tri, CELL_MM)
                a, b = fast_simplification.simplify((pts / 100).astype(np.float32), tri.astype(np.int32),
                                                    target_reduction=REDUCTION)
                pv, pf = a.astype(float) * 100, b
            vs.append(pv)
            fs.append(pf + n0)
            ms.append(np.full(len(pf), mat, np.uint8))
            n0 += len(pv)
        out[link + "_v"] = np.concatenate(vs).astype(np.float32)
        out[link + "_f"] = np.concatenate(fs).astype(np.uint16)
        out[link + "_m"] = np.concatenate(ms)

    foot = fap + ((j3p - fap) @ fad) * fad
    flange_tube = fore(tf(foot + fad * FLANGE_FROM_J3_MM))[0]
    sh0 = fore(tf(shp))[0]
    fad0 = fa @ _ry(-q2s).T @ _ry(-q3s).T
    flange = sh0 + ((flange_tube[2] - sh0[2]) / fad0[2]) * fad0       # J4 mili üzerinde, korna yüzü
    out["joints"] = np.array([s, e0, flange], np.float32)
    np.savez_compressed(out_path, **out)
    print(f"h1 {s[2]:.1f}  l2 {l2:.1f}  J3->J4 ucu {flange[2] - e0[2]:.1f}  yanal (TCP) {flange[1]:.1f} mm")
    print(f"montaj duruşu: J2 {math.degrees(q2s):.1f}°, J3 {math.degrees(q3s):.1f}°")
    print("üçgen:", {k: len(out[k + '_f']) for k in LINKS})


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
