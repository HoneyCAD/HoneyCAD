# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - gleichmaessiges Dreiecksnetz in einem Vieleck (mit Loch): Der Rand bleibt genau, wie er ist, innen kommen Punkte dazu.
Erst werden nur die Randpunkte verbunden, dann lange Kanten halbiert und schlechte Kanten umgelegt - dabei kann sich nichts ueberschlagen."""
import numpy as np
from scipy.spatial import cKDTree


def _pairs(F, n):
    """Innere Kanten: (Halbkante, Gegenkante); Halbkante h = Dreieck * 3 + Platz, laeuft von F[h] zur naechsten Ecke"""
    a, b = F.ravel().astype(np.int64), np.roll(F, -1, 1).ravel().astype(np.int64)
    k = np.minimum(a, b) * n + np.maximum(a, b)
    o = np.argsort(k, kind='stable')
    i = np.flatnonzero(k[o][1:] == k[o][:-1])
    return o[i], o[i + 1]


def _corners(F, h):
    t, i = h // 3, h % 3
    return F[t, i], F[t, (i + 1) % 3], F[t, (i + 2) % 3]


def _alone(h, g, w, nt):
    """Kanten auswaehlen, sodass jedes Dreieck hoechstens einmal vorkommt: die mit dem groessten Gewicht zuerst"""
    o = np.argsort(-w, kind='stable')
    r = np.empty(len(o), np.int64)
    r[o] = np.arange(len(o))
    best = np.full(nt, len(o))
    np.minimum.at(best, h // 3, r)
    np.minimum.at(best, g // 3, r)
    return (best[h // 3] == r) & (best[g // 3] == r)


def _cot(P, a, b, c):
    """Kotangens des Winkels bei c"""
    u, v = P[a] - P[c], P[b] - P[c]
    x = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    return (u * v).sum(1) / np.maximum(x, 1e-300)


def _turn(P, F):
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])


def flip(P, F, most=60):
    """Kanten umlegen, bis die Dreiecke so rund wie moeglich sind"""
    F = F.copy()
    for _ in range(most):
        h, g = _pairs(F, len(P))
        a, b, c = _corners(F, h)
        d = _corners(F, g)[2]
        w = -(_cot(P, a, b, c) + _cot(P, a, b, d))
        x, y = _turn(P, np.stack([a, d, c], 1)), _turn(P, np.stack([d, b, c], 1))
        k = (w > 1e-9) & (np.minimum(x, y) > 1e-5 * (x + y))      # nie ein Dreieck ohne Flaeche
        if not k.any():
            break
        h, g, a, b, c, d, w = (q[k] for q in (h, g, a, b, c, d, w))
        k = _alone(h, g, w, len(F))
        F[h[k] // 3] = np.stack([a, d, c], 1)[k]
        F[g[k] // 3] = np.stack([d, b, c], 1)[k]
    return F


def untangle(A, hole=None):
    """Ring A (n, 2), der sich an kleinen Stellen selbst ueberkreuzt (oder das Loch hole streift), oertlich glaetten, bis er sauber ist"""
    import shapely
    A, n = A.copy(), len(A)
    if hole is not None:
        core = shapely.buffer(shapely.Polygon(hole), 0.05)
        shapely.prepare(core)
    grow = 3
    for turn in range(80):
        seg = shapely.linestrings(np.stack([A, np.roll(A, -1, 0)], 1))
        i, j = shapely.STRtree(seg).query(seg, predicate='intersects')
        d = (j - i) % n
        k = (d > 1) & (d <= n // 2)                               # j liegt vor i auf dem kuerzeren Weg
        i, d = i[k], d[k]
        on = np.zeros(n, bool)
        for a, b in zip(i, d):
            on[np.arange(a + 1 - grow, a + b + grow + 1) % n] = True
        if hole is not None:
            k = np.flatnonzero(shapely.contains_xy(core, A[:, 0], A[:, 1]))
            if len(k):
                c = hole.mean(0)
                q = A[k] - c
                A[k] = c + q * 1.03
                on[k] = False
        if not on.any() and (hole is None or not len(k)):
            break
        for _ in range(8):
            A[on] = 0.5 * A[on] + 0.25 * (np.roll(A, 1, 0) + np.roll(A, -1, 0))[on]
        if turn % 10 == 9:
            grow += 3
    return A


def fill(A, g, size):
    """Vieleck g (shapely) mit den Randpunkten A vernetzen; size(Punkte, Abstand zum Rand, naechster Randpunkt) = gewuenschte
    Kantenlaenge; feiner als der Rand darf sie dort nicht sein, sonst werden immer dieselben Kanten halbiert, bis Punkte aufeinander liegen.
    -> (Punkte, Dreiecke gegen den Uhrzeigersinn) - die ersten len(A) Punkte sind der Rand - oder None"""
    import shapely
    tree = cKDTree(A)
    try:
        T = np.array([np.asarray(q.exterior.coords)[:3] for q in shapely.constrained_delaunay_triangles(g).geoms])
    except Exception:   # noqa
        return None
    if T.ndim != 3:
        return None
    d, F = tree.query(T.reshape(-1, 2))
    if d.max() > 1e-6 * np.sqrt(g.area):
        return None
    F = F.reshape(-1, 3)
    F = F[:, ::-1].copy() if _turn(A, F).sum() < 0 else F.copy()      # alle laufen gleich herum; einzeln pruefen geht nicht: auf geraden Seiten
    P, m = A, len(A)                                              # gibt es Dreiecke ohne Flaeche, die legt flip gleich um
    for _ in range(60):
        F = flip(P, F)
        h, q = _pairs(F, len(P))
        a, b, c = _corners(F, h)
        M = (P[a] + P[b]) / 2
        w = np.linalg.norm(P[a] - P[b], axis=1) / size(M, *tree.query(M))
        k = w > 1.4
        if not k.any() or len(P) > 60000:
            break
        h, q, a, b, c, M, w = (x[k] for x in (h, q, a, b, c, M, w))
        k = _alone(h, q, w, len(F))
        d = _corners(F, q)[2]
        n = len(P) + np.arange(int(k.sum()))
        a, b, c, d = a[k], b[k], c[k], d[k]
        P = np.concatenate([P, M[k]])
        F[h[k] // 3], F[q[k] // 3] = np.stack([a, n, c], 1), np.stack([n, a, d], 1)
        F = np.concatenate([F, np.stack([n, b, c], 1), np.stack([b, n, d], 1)])
    for _ in range(4):                                            # Punkte in die Mitte ihrer Nachbarn ruecken
        e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        n = np.bincount(e[:, 0], minlength=len(P))
        S = np.stack([np.bincount(e[:, 0], weights=P[e[:, 1], i], minlength=len(P)) for i in (0, 1)], 1) / np.maximum(n, 1)[:, None]
        Q = P.copy()
        Q[m:] = 0.4 * P[m:] + 0.6 * S[m:]
        for _i in range(6):
            bad = _turn(Q, F) <= 0.1 * np.maximum(_turn(P, F), 0)
            if not bad.any():
                break
            v = np.unique(F[bad])
            Q[v] = P[v]
        else:
            break
        P = Q
        F = flip(P, F)
    return P, F
