"""Montaj1.STEP (+ bilek modülü) -> HMI 3B ikizinin parça mesh'leri (hmi/robot_hmi/assets/meshes/robot_meshes.npz).

Yalnız geliştiricide çalışır; uygulama bu betiği değil, ürettiği küçük .npz dosyasını kullanır.
Gerekenler: build123d, numpy, fast-simplification.

    python mechanical/step_to_meshes.py Montaj1.STEP hmi/robot_hmi/assets/meshes/robot_meshes.npz \
        [bilek_modulu_v3_1_montaj.step]

Ne yapar:
1. Eklem eksenlerini montajdaki silindir yüzlerinden bulur: J1/J2/J3 = "1.33" dişli parçalarının
   r44 göbek silindirleri, ön kol ekseni = ön koldaki (ikinci "omuzkol") r22.5 boru, J4 mili = MG996R'nin
   r3 spline silindiri. Taban alt yüzü = "alt taban vida delikli" parçasının en alt noktası.
2. Model çerçevesine taşır: orijin taban alt yüzünde J1 ekseni, z = J1, y = J2 ekseni, x = ileri.
3. Montaj kolu bükülü durduğu için üst kolu J2 etrafında, ön kolu J3 etrafında döndürerek sıfır
   (dik) duruşa getirir. Viewer3D her karede yalnız bu dört parçayı döndürür.
4. Yüzeyleri CAD'den yeniden üçgenler ve aynı noktadaki köşeleri birleştirir; seyreltme yalnız MG996R
   gövdesinde (eski 4 mm ızgara + seyreltme yüzeyleri köşeli ve pürüzlü yapıyordu). Step motorlar düz kutu olarak eklenir
   (asıl modelleri 67 bin üçgen).
5. Her üçgen köşesine yumuşak normal yazar (keskin kenar eşiği CREASE_DEG): eğri yüzeyler düz ve pürüzsüz
   gölgelenir, kutu kenarları keskin kalır. Viewer bu normalleri piksel başına ara değerler.
6. Bilek modülü montajı (verilirse; robot-kol/bilek-modulu/v3.1/STEP/bilek_modulu_v3_1_montaj.step, J4 servo
   çerçevesinde): J4_sabit (J4 halkası, ön kola bağlı) -> wrist0, J4_cikis -> link4 (J4 ile döner), J5_cikis ->
   link5 (J5), J6_cikis -> link6 (J6, uç flanşı). Servolar ve kornalar gövdelerin içinde kaldığı için alınmaz.
   J4 servo çerçevesi Montaj1.STEP'te ölçülen J4_FRAME ile ön kola yerleşir; `wrist` anahtarı bu çerçeveyi
   (orijin, x, y, z) ve `wrist_dims` J5 yüksekliği, J6 kaçıklığı ve flanş yüzünü tutar (HMI eklem dönüşümleri).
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
TESS = (1.0, 0.5)              # CAD üçgenleme toleransı (mm, radyan)
REDUCTION = {"mg996R_v2.step": 0.9}   # parça başına seyreltme oranı (varsayılan DEFAULT_REDUCTION)
DEFAULT_REDUCTION = 0.0       # CAD üçgenlemesi olduğu gibi: seyreltme yüzeyleri köşeli yapıyordu
CREASE_DEG = 40.0
FLANGE_FROM_J3_MM = 256.5      # J3 ekseninden MG996R korna yüzüne (ön kol boyunca)
# J4 servosu (MG996R, montajda NAUO16) çerçevesi, Montaj1.STEP dünya koordinatında: bilek modülü tasarımı
# (robot-kol/bilek-modulu/kaynak/bilek.py) bu çerçevede çizildi. Orijin: mil ekseni, servo gövde üst düzlemi.
J4_FRAME = {"origin": (-47.06, -405.14, 136.0), "x": (-0.997, 0.078, 0.011), "z": (-0.069, -0.803, -0.592)}
WRIST_DIMS = (41.0, 66.25, 80.75)     # J5 ekseni yüksekliği, J6 ekseni kaçıklığı (y), flanş yüzü (z); bilek v3.1
WRIST_LINKS = {"wrist0": ("J4_sabit", "J4_cikis"), "link4": ("J4_cikis", "J5_cikis"),
               "link5": ("J5_cikis", "J6_cikis"), "link6": ("J6_cikis", None)}
WRIST_SKIP = ("MG996R", "korna")      # gövde içinde, görünmez
WRIST_MAT = {"halka": 1, "flans": 1}  # koyu eklem halkaları ve flanş; gövdeler 0
WRIST_REDUCTION = 0.6


def _unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def _cylinders(shape, radius, tol=0.05):
    from build123d import GeomType
    out = []
    for f in shape.faces():
        if f.geom_type == GeomType.CYLINDER and abs(f.radius - radius) < tol:
            ax = f.axis_of_rotation
            out.append((np.array(tuple(ax.position)), _unit(tuple(ax.direction)), f.area))
    if not out:
        raise SystemExit(f"r{radius} silindiri bulunamadı")
    return max(out, key=lambda c: c[2])[:2]


def _tess(shape, tol=(0.5, 0.5)):
    v, t = shape.tessellate(*tol)
    return np.array([(p.X, p.Y, p.Z) for p in v]), np.array(t, int)


def _fresh_tess(shape):
    """Montajdaki hazır üçgenlemeyi atıp TESS toleransıyla yeniden üçgenler."""
    try:
        from OCP.BRepTools import BRepTools
        BRepTools.Clean_s(shape.wrapped)
    except (ImportError, TypeError):            # build123d'nin kendi OCP derlemesi: önbellek zaten temiz
        pass
    return _tess(shape, TESS)


def _weld(pts, tri, eps=1e-3):
    """Aynı noktadaki köşeleri birleştirir (yüz sınırları seyreltmede kopmasın); bozuk üçgenleri atar."""
    key = np.round(pts / eps).astype(np.int64)
    uq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    rep = pts[first]
    t = inv[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    _, first = np.unique(np.sort(t, 1), axis=0, return_index=True)
    t = t[np.sort(first)]
    used = np.unique(t)
    remap = -np.ones(len(rep), int)
    remap[used] = np.arange(len(used))
    return rep[used], remap[t]


def corner_normals(pts, tri, crease_deg=CREASE_DEG):
    """Üçgen köşesi başına yumuşak normal (M,3,3): köşeyi paylaşan ve yüz normali crease_deg'den az sapan
    üçgenlerin alan ağırlıklı ortalaması. Keskin kenarlarda (kutu köşesi) yüz normali kalır."""
    a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    fn = np.cross(b - a, c - a)                                   # uzunluk = 2 x alan
    unit = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    cos_t = math.cos(math.radians(crease_deg))
    corner = tri.reshape(-1)                                      # köşe -> nokta
    owner = np.repeat(np.arange(len(tri)), 3)                     # köşe -> üçgen
    order = np.argsort(corner, kind="stable")
    cs, os_ = corner[order], owner[order]
    starts = np.flatnonzero(np.r_[True, cs[1:] != cs[:-1]])
    ends = np.r_[starts[1:], len(cs)]
    out = np.zeros((len(corner), 3))
    for s0, e0 in zip(starts, ends):                              # nokta başına: komşu üçgen grubu
        grp = os_[s0:e0]
        u = unit[grp]
        w = (u @ u.T >= cos_t).astype(float)                      # hangi komşu hangisine katılır
        n = w @ fn[grp]
        out[order[s0:e0]] = n
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    return out.reshape(-1, 3, 3)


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


def _leaves(node, stop):
    """Bilek montajı düğümünün katı yaprakları; `stop` etiketli alt montaja (sonraki eklem) girmez."""
    kids = list(getattr(node, "children", []) or [])
    if not kids:
        return [node]
    out = []
    for k in kids:
        if stop is not None and k.label == stop:
            continue
        out += _leaves(k, stop)
    return out


def _find(node, label):
    if node.label == label:
        return node
    for k in getattr(node, "children", []) or []:
        f = _find(k, label)
        if f is not None:
            return f
    return None


def wrist_meshes(path, to_model):
    """Bilek montajı -> {link: (V, F, M)} model sıfır duruşunda. to_model: J4 çerçevesi noktaları -> model."""
    import fast_simplification
    from build123d import import_step
    asm = import_step(path)
    out = {}
    for link, (label, stop) in WRIST_LINKS.items():
        node = _find(asm, label)
        if node is None:
            raise SystemExit(f"bilek montajında {label} yok")
        vs, fs, ms, n0 = [], [], [], 0
        for leaf in _leaves(node, stop):
            name = leaf.label or ""
            if any(k in name for k in WRIST_SKIP):
                continue
            pts, tri = _fresh_tess(leaf)
            pv, pf = _weld(to_model(pts), tri)
            a, b = fast_simplification.simplify((pv / 100).astype(np.float32), pf.astype(np.int32),
                                                target_reduction=WRIST_REDUCTION)
            pv, pf = _weld(a.astype(float) * 100, b)
            mat = next((m for k, m in WRIST_MAT.items() if k in name.lower().replace("ş", "s")), 0)
            vs.append(pv)
            fs.append(pf + n0)
            ms.append(np.full(len(pf), mat, np.uint8))
            n0 += len(pv)
        out[link] = (np.concatenate(vs), np.concatenate(fs), np.concatenate(ms))
    return out


def main(step_path, out_path, wrist_path=None):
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
                pts, tri = _fresh_tess(parts[name][idx])
                pv, pf = _weld(pose[link](tf(pts)), tri)
                red = REDUCTION.get(name, DEFAULT_REDUCTION)
                if red > 0:                                       # yalnız servo gövdesi gibi ayrıntılı parçalar
                    a, b = fast_simplification.simplify((pv / 100).astype(np.float32), pf.astype(np.int32),
                                                        target_reduction=red)
                    pv, pf = _weld(a.astype(float) * 100, b)
            vs.append(pv)
            fs.append(pf + n0)
            ms.append(np.full(len(pf), mat, np.uint8))
            n0 += len(pv)
        out[link + "_v"] = np.concatenate(vs).astype(np.float32)
        out[link + "_f"] = np.concatenate(fs).astype(np.uint16)
        out[link + "_m"] = np.concatenate(ms)
        V, F = np.concatenate(vs), np.concatenate(fs)
        out[link + "_n"] = np.round(corner_normals(V, F) * 127).astype(np.int8)   # (M,3,3) köşe normalleri

    foot = fap + ((j3p - fap) @ fad) * fad
    flange_tube = fore(tf(foot + fad * FLANGE_FROM_J3_MM))[0]
    sh0 = fore(tf(shp))[0]
    fad0 = fa @ _ry(-q2s).T @ _ry(-q3s).T
    flange = sh0 + ((flange_tube[2] - sh0[2]) / fad0[2]) * fad0       # J4 mili üzerinde, korna yüzü
    out["joints"] = np.array([s, e0, flange], np.float32)
    if wrist_path:
        R0 = _ry(-q3s) @ _ry(-q2s) @ rot                   # montaj -> sıfır duruşu (yön)
        o = fore(tf(np.array(J4_FRAME["origin"])))[0]
        z = _unit(R0 @ _unit(J4_FRAME["z"]))
        x = R0 @ _unit(J4_FRAME["x"])
        x = _unit(x - (x @ z) * z)
        y = np.cross(z, x)
        d = shp - np.array(J4_FRAME["origin"])
        assert np.linalg.norm(d - (d @ _unit(J4_FRAME["z"])) * _unit(J4_FRAME["z"])) < 0.1, "J4_FRAME mil ekseninde değil"
        basis = np.stack([x, y, z], axis=1)
        for link, (V, F, M) in wrist_meshes(wrist_path, lambda p: p @ basis.T + o).items():
            out[link + "_v"] = V.astype(np.float32)
            out[link + "_f"] = F.astype(np.uint16)
            out[link + "_m"] = M
            out[link + "_n"] = np.round(corner_normals(V, F) * 127).astype(np.int8)
        out["wrist"] = np.array([o, x, y, z], np.float32)
        out["wrist_dims"] = np.array(WRIST_DIMS, np.float32)
        print(f"bilek: J4 servo üstü J3'ten {(o - e0)[2]:.2f} mm, yanal {o[1]:.2f}, x {o[0]:.2f}")
    np.savez_compressed(out_path, **out)
    print(f"h1 {s[2]:.1f}  l2 {l2:.1f}  J3->J4 ucu {flange[2] - e0[2]:.1f}  yanal (TCP) {flange[1]:.1f} mm")
    print(f"montaj duruşu: J2 {math.degrees(q2s):.1f}°, J3 {math.degrees(q3s):.1f}°")
    print("üçgen:", {k[:-2]: len(out[k]) for k in out if k.endswith("_f")})


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
