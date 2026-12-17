"""Yazılımsal z-tamponlu üçgen tarayıcı (numpy): robotu düz, pürüzsüz yüzeylerle çizer.

QPainter üçgenleri tek tek ve tek renkle boyar; eğri yüzeyler o yüzden üçgen üçgen görünür. Bu modül
üçgenleri piksellere kendisi döker: köşe normalleri piksel başına ara değerlenir (Phong gölgeleme),
gizli yüzeyler z-tamponla atılır, kenarlar 2x2 alt örneklemeyle yumuşatılır. Çıktı premultiplied RGBA
bir dizidir; viewer3d onu QImage olarak çizer. OpenGL ve Qt gerektirmez, başsız test edilir.
"""
from __future__ import annotations

import numpy as np

MAX_SAMPLES = 1_500_000          # tek seferde işlenen örnek sayısı (bellek sınırı)
TILE = 8                         # örnekleme karosu (alt örnek pikseli)


def face_normals(V, F):
    """Üçgen başına birim normal (M,3)."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    n = np.cross(b - a, c - a)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def render(V, F, C, N, eye, basis, focal, size, light, ambient=0.38, ss=2, alpha=1.0, cull=True):
    """V (n,3) dünya mm, F (m,3), C (m,3) 0..1 renk, N (m,3,3) köşe normalleri (birim; None = düz yüz),
    eye (3,), basis (r, u, f) kamera eksenleri, focal piksel, size (w, h).
    Dönüş: (h, w, 4) uint8 premultiplied RGBA ve görünen üçgen sayısı."""
    w, h = int(size[0]), int(size[1])
    out = np.zeros((h, w, 4), np.uint8)
    if len(F) == 0 or w <= 0 or h <= 0:
        return out, 0
    V = np.asarray(V, float)
    F = np.asarray(F, int)
    r, u, f = (np.asarray(x, float) for x in basis)
    W, H = w * ss, h * ss
    rel = V - np.asarray(eye, float)
    cz = rel @ f
    safe = np.where(cz > 1.0, cz, 1.0)
    sx = W / 2 + focal * ss * (rel @ r) / safe
    sy = H / 2 - focal * ss * (rel @ u) / safe

    fn = face_normals(V, F)
    keep = (cz[F] > 1.0).all(axis=1)
    if cull:
        cen = V[F].mean(axis=1)
        view = np.asarray(eye, float) - cen
        keep &= np.einsum("ij,ij->i", fn, view) > -0.02 * np.linalg.norm(view, axis=1)
    X, Y, Z = sx[F], sy[F], cz[F]
    x0 = np.floor(X.min(axis=1)).astype(int)
    x1 = np.ceil(X.max(axis=1)).astype(int)
    y0 = np.floor(Y.min(axis=1)).astype(int)
    y1 = np.ceil(Y.max(axis=1)).astype(int)
    keep &= (x1 >= 0) & (y1 >= 0) & (x0 < W) & (y0 < H)
    area = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
    keep &= np.abs(area) > 1e-9
    tris = np.flatnonzero(keep)
    if len(tris) == 0:
        return out, 0
    T = TILE
    # kenar fonksiyonları: w_k(x, y) = a_k x + b_k y + c_k, üçgenin içinde üçü de >= 0 (iki yönde de)
    Xt, Yt, A = X[tris], Y[tris], area[tris][:, None]
    ea = np.stack([Yt[:, 1] - Yt[:, 2], Yt[:, 2] - Yt[:, 0], Yt[:, 0] - Yt[:, 1]], 1) / A
    eb = np.stack([Xt[:, 2] - Xt[:, 1], Xt[:, 0] - Xt[:, 2], Xt[:, 1] - Xt[:, 0]], 1) / A
    ec = np.stack([Xt[:, 1] * Yt[:, 2] - Xt[:, 2] * Yt[:, 1], Xt[:, 2] * Yt[:, 0] - Xt[:, 0] * Yt[:, 2],
                   Xt[:, 0] * Yt[:, 1] - Xt[:, 1] * Yt[:, 0]], 1) / A
    ea, eb, ec = ea.astype(np.float32), eb.astype(np.float32), ec.astype(np.float32)
    bx0, by0 = np.clip(x0[tris], 0, W - 1), np.clip(y0[tris], 0, H - 1)
    bw = np.clip(x1[tris], 1, W) - bx0                     # sınır kutusundaki piksel sütunu / satırı sayısı
    bh = np.clip(y1[tris], 1, H) - by0
    span = np.maximum(bw, bh)
    # Küçük üçgenler (çoğunluk) yalnız kendi sınır kutularını örnekler: G x G ızgara, G = 2, 4 ya da 8.
    # Büyükler 8x8 karolara bölünür, hiçbir köşesi içeride olamayan karo atılır.
    groups = []
    lo = 0
    for G in tuple(g for g in (2, 4, 8) if g <= T):
        sel = np.flatnonzero((span > lo) & (span <= G))
        lo = G
        if len(sel):
            groups.append((sel, bx0[sel], by0[sel], G))
    big = np.flatnonzero(span > T)
    if len(big):
        tx0, tx1 = bx0[big] // T, (bx0[big] + bw[big] - 1) // T
        ty0, ty1 = by0[big] // T, (by0[big] + bh[big] - 1) // T
        ntx, nty = tx1 - tx0 + 1, ty1 - ty0 + 1
        cnt = ntx * nty
        k = np.repeat(big, cnt)
        kb = np.repeat(np.arange(len(big)), cnt)
        loc = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        tx = (tx0[kb] + loc % ntx[kb]) * T
        ty = (ty0[kb] + loc // ntx[kb]) * T
        a_, b_, c_ = ea[k], eb[k], ec[k]
        best = (c_ + np.maximum(a_ * tx[:, None], a_ * (tx[:, None] + T))
                + np.maximum(b_ * ty[:, None], b_ * (ty[:, None] + T)))
        ok = (best >= 0).all(axis=1)
        groups.append((k[ok], tx[ok], ty[ok], T))
    pix_l, dep_l, tri_l, b1_l, b2_l = [], [], [], [], []
    for k, gx, gy, G in groups:
        off = np.arange(G, dtype=np.float32) + 0.5
        step = max(1, MAX_SAMPLES // (G * G))
        for s0 in range(0, len(k), step):
            sl = slice(s0, s0 + step)
            kk = k[sl]
            n = len(kk)
            cx = np.broadcast_to(gx[sl, None, None].astype(np.float32) + off[None, None, :], (n, G, G))
            cy = np.broadcast_to(gy[sl, None, None].astype(np.float32) + off[None, :, None], (n, G, G))
            ws = [(ea[kk, j, None, None] * cx + eb[kk, j, None, None] * cy + ec[kk, j, None, None])
                  for j in range(3)]
            m = (ws[0] >= 0) & (ws[1] >= 0) & (ws[2] >= 0) & (cx < W) & (cy < H)
            if not m.any():
                continue
            loc = np.broadcast_to(np.arange(n)[:, None, None], m.shape)[m]
            t = tris[kk][loc]
            iz = (1.0 / Z[t]).astype(np.float32)
            q0, q1, q2 = ws[0][m] * iz[:, 0], ws[1][m] * iz[:, 1], ws[2][m] * iz[:, 2]
            inv = q0 + q1 + q2
            pix_l.append(cy[m].astype(np.int64) * W + cx[m].astype(np.int64))
            dep_l.append(1.0 / inv)
            tri_l.append(t)
            b1_l.append(q1 / inv)
            b2_l.append(q2 / inv)
    if not pix_l:
        return out, 0
    pix = np.concatenate(pix_l)
    dep = np.concatenate(dep_l).astype(np.float32)
    # z-tampon: pozitif float32'nin bit deseni sıralamayı korur, her piksel en küçüğünü tutar
    bits = dep.view(np.int32)
    p0 = int(pix.min())
    zb = np.full(int(pix.max()) - p0 + 1, np.iinfo(np.int32).max, np.int32)
    np.minimum.at(zb, pix - p0, bits)
    win = np.flatnonzero(bits == zb[pix - p0])                    # her pikselin en yakın örneği
    pix = pix[win]
    tri = np.concatenate(tri_l)[win]
    b1 = np.concatenate(b1_l)[win][:, None]
    b2 = np.concatenate(b2_l)[win][:, None]
    b0 = 1.0 - b1 - b2

    vf = V.astype(np.float32)[F[tri]]
    P = b0 * vf[:, 0] + b1 * vf[:, 1] + b2 * vf[:, 2]
    if N is None:
        n = fn[tri]
    else:
        nc = np.asarray(N, np.float32)[tri]
        n = b0 * nc[:, 0] + b1 * nc[:, 1] + b2 * nc[:, 2]
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    view = np.asarray(eye, np.float32) - P
    view /= np.maximum(np.linalg.norm(view, axis=1, keepdims=True), 1e-12)
    facing = np.einsum("ij,ij->i", n, view)
    flip = facing < 0                                             # arka yüz görünüyorsa (ince parça) çevir
    n[flip] *= -1
    facing = np.abs(facing)
    diff = np.clip(n @ np.asarray(light, np.float32), 0, 1)
    shade = np.clip(ambient + (1 - ambient) * diff + facing ** 24 * 0.25, 0, 1.15)
    rgb = np.clip(np.asarray(C, np.float32)[tri] * shade[:, None], 0, 1)

    py, px = pix // W, pix % W                                    # yalnız robotun kapladığı bölge işlenir
    r0, c0 = (py.min() // ss) * ss, (px.min() // ss) * ss
    r1, c1 = (py.max() // ss + 1) * ss, (px.max() // ss + 1) * ss
    acc = np.zeros((r1 - r0, c1 - c0, 4), np.float32)
    acc[py - r0, px - c0, :3] = rgb
    acc[py - r0, px - c0, 3] = 1.0
    hh, ww = (r1 - r0) // ss, (c1 - c0) // ss
    acc = acc.reshape(hh, ss, ww, ss, 4).mean(axis=(1, 3))        # alt örnek ortalaması: yumuşak kenar
    out[r0 // ss:r0 // ss + hh, c0 // ss:c0 // ss + ww] = np.clip(acc * (255.0 * alpha), 0, 255).astype(np.uint8)
    return out, len(np.unique(tri))
