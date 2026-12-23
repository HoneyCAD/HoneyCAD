# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Formtreue-Pruefung nach dem Runden: bei einer echten Rollkugel-Rundung liegt JEDER Punkt des Ergebnisses hoechstens r von der
Originalflaeche entfernt (konvexe und konkave Kanten, Ecken). Punkte weiter weg sind Artefakte (Zacken, Loecher, zerknitterte
Gelenkstuecke) - sie wuerden gedruckt.

far_points(T0, X, thr): Indizes der Punkte X, die weiter als thr von den Dreiecken T0 entfernt sind (Raster ueber die
Dreiecks-Huellquader, exakter Abstand nur gegen Kandidaten - schnell auch fuer 13 000 Dreiecke / 100 000 Punkte)."""
import numpy as np


def _dist_block(X, T):
    """Abstand der Punkte X (n,3) zu den Dreiecken T (m,3,3) -> (n,) Minimum."""
    A, B, C = T[:, 0], T[:, 1], T[:, 2]
    n = np.cross(B - A, C - A)
    ln = np.linalg.norm(n, axis=1)
    n = n / np.maximum(ln, 1e-30)[:, None]
    P = X[:, None, :]
    d = np.einsum('ijk,jk->ij', P - A, n)
    Q = P - d[..., None] * n
    c1 = np.einsum('ijk,jk->ij', np.cross(B - A, Q - A), n) >= 0
    c2 = np.einsum('ijk,jk->ij', np.cross(C - B, Q - B), n) >= 0
    c3 = np.einsum('ijk,jk->ij', np.cross(A - C, Q - C), n) >= 0
    dd = np.where(c1 & c2 & c3 & (ln > 1e-12), np.abs(d), np.inf)
    for E0, E1 in ((A, B), (B, C), (C, A)):
        e = E1 - E0
        t = np.clip(((P - E0) * e).sum(-1) / np.maximum((e * e).sum(-1), 1e-30), 0, 1)
        dd = np.minimum(dd, np.linalg.norm(P - (E0 + e * t[..., None]), axis=-1))
    return dd.min(1)


def far_points(T0, X, thr):
    T0 = np.asarray(T0, dtype=np.float64).reshape(-1, 3, 3)
    X = np.asarray(X, dtype=np.float64).reshape(-1, 3)
    if not len(X):
        return np.zeros(0, dtype=np.int64)
    from . import rustcore
    if rustcore.R is not None and len(T0):
        return np.asarray(rustcore.R.far_points(np.ascontiguousarray(T0.reshape(-1, 9)), np.ascontiguousarray(X), float(thr)), dtype=np.int64)
    return _far_points_py(T0, X, thr)


def _far_points_py(T0, X, thr):
    cell = max(2.0 * thr, 1.0)
    lo = np.minimum(T0.min(1), X.min(0)) - thr
    o = lo.min(0) - 1e-6
    tmin = np.floor((T0.min(1) - thr - o) / cell).astype(np.int64)
    tmax = np.floor((T0.max(1) + thr - o) / cell).astype(np.int64)
    grid = {}
    for k in range(len(T0)):
        a, b = tmin[k], tmax[k]
        for i in range(a[0], b[0] + 1):
            for j in range(a[1], b[1] + 1):
                for l in range(a[2], b[2] + 1):
                    grid.setdefault((i, j, l), []).append(k)
    xc = np.floor((X - o) / cell).astype(np.int64)
    order = np.lexsort((xc[:, 2], xc[:, 1], xc[:, 0]))
    xs = xc[order]
    bad = []
    s = 0
    n = len(order)
    while s < n:
        e = s + 1
        while e < n and (xs[e] == xs[s]).all():
            e += 1
        idx = order[s:e]
        tl = grid.get(tuple(int(v) for v in xs[s]))
        if not tl:
            bad.extend(idx.tolist())
        else:
            Tc = T0[tl]
            for q in range(0, len(idx), 256):
                sub = idx[q:q + 256]
                d = _dist_block(X[sub], Tc)
                bad.extend(sub[d > thr].tolist())
        s = e
    return np.asarray(sorted(bad), dtype=np.int64)


def tris_of(polys):
    return np.asarray([(p.v[0], p.v[j], p.v[j + 1]) for p in polys for j in range(1, len(p.v) - 1)], dtype=np.float64)


def fold_points(V, T, deg=150.0, min_area=1e-4, min_size=0.0, edges_out=None):
    """Mittelpunkte umgeklappter Stellen: Nachbardreiecke (gemeinsame Kante) mit mehr als deg Grad Knick (Falten/Laschen).
    Winzige Dreiecke (Flaeche < min_area mm2) zaehlen nicht."""
    V = np.asarray(V, dtype=np.float64)
    T = np.asarray(T, dtype=np.int64).reshape(-1, 3)
    if not len(T):
        return np.zeros((0, 3))
    # gleiche Positionen verschmelzen (manifold teilt Punkte mit verschiedenen Eigenschaften, z. B. Farbe - sonst haetten
    # Nachbardreiecke keine gemeinsame Kante und Falten blieben unentdeckt)
    V, inv = np.unique(V.round(7), axis=0, return_inverse=True)
    T = inv.reshape(-1)[T]
    T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
    if not len(T):
        return np.zeros((0, 3))
    A = V[T]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    ln = np.linalg.norm(n, axis=1)
    n = n / np.maximum(ln, 1e-30)[:, None]
    e = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], 1).reshape(-1, 2)
    key = np.minimum(e[:, 0], e[:, 1]) * (len(V) + 1) + np.maximum(e[:, 0], e[:, 1])
    order = np.argsort(key, kind='stable')
    ks = key[order]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    t1, t2 = order[same] // 3, order[same + 1] // 3
    big = (ln[t1] > 2 * min_area) & (ln[t2] > 2 * min_area)
    if min_size > 0:                       # nur Falten, deren Dreiecke mindestens min_size gross sind (laengste Kante)
        ext = np.maximum(np.linalg.norm(A[:, 1] - A[:, 0], axis=1), np.maximum(np.linalg.norm(A[:, 2] - A[:, 1], axis=1),
                                                                                   np.linalg.norm(A[:, 0] - A[:, 2], axis=1)))
        big &= np.maximum(ext[t1], ext[t2]) >= min_size
    bad = big & (np.einsum('ij,ij->i', n[t1], n[t2]) < np.cos(np.radians(deg)))
    if edges_out is not None:                       # die geknickten Kanten selbst (fuer den Vergleich mit dem Original)
        ee = e[order[same][bad]]
        edges_out.append(np.stack([V[ee[:, 0]], V[ee[:, 1]]], 1))
    return 0.5 * (A[t1[bad]].mean(1) + A[t2[bad]].mean(1))


def new_folds(V, T, V0, T0, tol=0.02, ref_deg=120.0, **kw):
    """Falten im Ergebnis (V, T), die NICHT auf einer Faltkante des Originals (V0, T0) liegen (z. B. Messerkante der Klinge) ->
    Mittelpunkte. Vergleich ueber die Kanten, nicht ueber Abstaende von Mittelpunkten (sonst verdeckt eine alte Messerkante neue
    Laschen in ihrer Naehe)."""
    eo = []
    # Bezug: Kanten, die schon im Original sehr spitz waren (> ref_deg, z. B. Messerkante) - wird dort durch Einrasten/Runden aus
    # 145 Grad 151 Grad, ist das keine neue Lasche
    fold_points(V0, T0, deg=ref_deg, edges_out=eo, **{k: v for k, v in kw.items() if k not in ('min_size', 'deg')})
    e1 = []
    fp = fold_points(V, T, edges_out=e1, **kw)
    if not len(fp):
        return fp
    E1 = e1[0]
    M = 0.5 * (E1[:, 0] + E1[:, 1])
    if not len(eo) or not len(eo[0]):
        return fp
    S = eo[0]
    S0, S1 = S[:, 0], S[:, 1]
    d = S1 - S0
    dd = np.maximum((d * d).sum(1), 1e-30)
    keep = np.ones(len(M), dtype=bool)
    for q in range(0, len(M), 256):
        Mq = M[q:q + 256]
        t = np.clip(np.einsum('ijk,jk->ij', Mq[:, None, :] - S0[None], d) / dd[None], 0, 1)
        dist = np.linalg.norm(Mq[:, None, :] - (S0[None] + t[..., None] * d[None]), axis=2).min(1)
        keep[q:q + 256] = dist > tol
    return fp[keep]
