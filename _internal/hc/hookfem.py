# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Scheibenrechnung fuer flache Teile (seit 0.99.0): Spannungen und Durchbiegung eines ebenen Profils unter Last.

Wofuer: Haken (hc.hookcalc) werden als Seitenprofil gebaut und in die Breite gezogen. Wie viel so ein Profil traegt, haengt an
Armansatz, Ausrundung, Stuetze, Biegung der Spitze - das laesst sich nicht in eine Formel fassen. Deshalb wird das Profil hier als
Scheibe gerechnet (ebener Spannungszustand, Dicke = Breite des Hakens):
  1. Netz: Randpunkte des Profils + Punkte im Inneren, Delaunay-Dreiecke; Dreiecke ausserhalb fallen weg. Geprueft wird, dass alle
     Randkanten im Netz liegen (sonst feiner).
  2. Elemente: Dreiecke mit sechs Knoten (quadratischer Ansatz) - schon zwei, drei Elemente ueber die Dicke geben Biegung richtig wieder.
  3. Lager (festgehaltene Randstuecke), Lasten (auf Randstuecke verteilt), Loesung des Gleichungssystems.
  4. Vergleichsspannung (von Mises) an den Ecken, ueber die anliegenden Elemente gemittelt; die naechste Umgebung von Last und Lagern
     zaehlt nicht mit (dort sind die Spitzen eine Folge der punktfoermigen Annahme).
Einheiten: mm, N, MPa. Das Ergebnis ist ein RICHTWERT fuer gleichmaessiges Material; ein gedrucktes Teil ist geschichtet und streut.
"""
import math

import numpy as np

MAX_ELEMS = 2600           # mehr Elemente bringen am Richtwert nichts mehr, kosten aber Zeit bei jedem Zug am Regler


def _inside(P, polys):
    """Punkte (n, 2) innerhalb der Flaeche aus Umrissen (aussen und Loecher, gerade/ungerade)"""
    x, y = P[:, 0][:, None], P[:, 1][:, None]
    ins = np.zeros(len(P), bool)
    for Q in polys:
        a, b = Q[:, 0][None, :], Q[:, 1][None, :]
        c, d = np.roll(Q[:, 0], -1)[None, :], np.roll(Q[:, 1], -1)[None, :]
        with np.errstate(divide='ignore', invalid='ignore'):
            hit = ((b > y) != (d > y)) & (x < (c - a) * (y - b) / (d - b) + a)
        ins ^= (np.count_nonzero(hit, axis=1) % 2).astype(bool)
    return ins


def _thin(Q, dmin):
    """Umriss ausduennen: Ecken, die naeher als dmin am vorigen behaltenen Punkt liegen, fallen weg (Ausrundungen kommen aus der
    Geometrie-Bibliothek mit sehr kurzen Kanten) - ausser an einem Knick ueber 30 Grad."""
    n = len(Q)
    if n < 4:
        return Q
    prev, nxt = np.roll(Q, 1, axis=0), np.roll(Q, -1, axis=0)
    a, b = Q - prev, nxt - Q
    cosang = np.einsum('ij,ij->i', a, b) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-12)
    sharp = cosang < math.cos(math.radians(30.0))
    tiny = 0.05 * dmin                                           # zusammenfallende Punkte (kommen aus der Geometrie-Bibliothek) immer weg
    keep = [0]
    for i in range(1, n):
        dd = float(np.hypot(*(Q[i] - Q[keep[-1]])))
        if dd >= tiny and (sharp[i] or dd >= dmin):
            keep.append(i)
    while len(keep) > 3:
        dd = float(np.hypot(*(Q[keep[-1]] - Q[0])))
        if dd < tiny or (not sharp[keep[-1]] and dd < dmin):
            keep.pop()
        else:
            break
    return Q[keep]


def mesh(cs, h):
    """Dreiecksnetz der Flaeche cs (manifold CrossSection) mit Kantenlaenge etwa h
    -> (Punkte (n, 2), Dreiecke (m, 3), Randkanten (k, 2), alle Randkanten im Netz?)"""
    from scipy.spatial import Delaunay, cKDTree
    polys = [q for q in (_thin(np.asarray(p, float), 0.22 * h) for p in cs.to_polygons()) if len(q) >= 3]
    hb = 0.75 * h
    bp, be, dense = [], [], []
    for Q in polys:
        i0 = len(bp)
        nxt = np.roll(Q, -1, axis=0)
        for a, b in zip(Q, nxt):
            L = float(np.hypot(*(b - a)))
            if L < 1e-9:
                continue
            k = max(1, int(math.ceil(L / hb)))
            for j in range(k):
                bp.append(a + (b - a) * (j / float(k)))
            kd = max(1, int(math.ceil(L / (h / 3.0))))
            for j in range(kd):
                dense.append(a + (b - a) * (j / float(kd)))
        n = len(bp) - i0
        be += [(i0 + j, i0 + (j + 1) % n) for j in range(n)]
    bp = np.asarray(bp)
    lo, hi = bp.min(0), bp.max(0)
    xs = np.arange(lo[0], hi[0] + h, h)
    ys = np.arange(lo[1], hi[1] + h, h * math.sqrt(3.0) / 2.0)
    G = np.array([(x + (0.5 * h if j % 2 else 0.0), y) for j, y in enumerate(ys) for x in xs])
    G = G[_inside(G, polys)]
    if len(G):
        dist, _i = cKDTree(np.asarray(dense)).query(G)
        G = G[dist >= 0.62 * h]
    P = np.vstack([bp, G]) if len(G) else bp
    tri = Delaunay(P).simplices
    A, B, C = P[tri[:, 0]], P[tri[:, 1]], P[tri[:, 2]]
    area = 0.5 * ((B[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (B[:, 1] - A[:, 1]) * (C[:, 0] - A[:, 0]))
    keep = (np.abs(area) > 1e-7 * h * h) & _inside((A + B + C) / 3.0, polys)
    tri = tri[keep]
    area = area[keep]
    tri[area < 0] = tri[area < 0][:, [0, 2, 1]]
    have = set()
    for a, b, c in tri:
        have.update(((min(a, b), max(a, b)), (min(b, c), max(b, c)), (min(a, c), max(a, c))))
    ok = all((min(a, b), max(a, b)) in have for a, b in be)
    return P, tri, np.asarray(be), ok


def _lst(P, tri):
    """Sechs-Knoten-Dreiecke: Mittelknoten anlegen -> (alle Punkte, Elemente (m, 6))"""
    edges = {}
    pts = [p for p in P]
    out = np.zeros((len(tri), 6), np.int64)
    out[:, :3] = tri
    for e, (a, b, c) in enumerate(tri):
        for k, (u, v) in enumerate(((a, b), (b, c), (c, a))):
            key = (u, v) if u < v else (v, u)
            m = edges.get(key)
            if m is None:
                m = edges[key] = len(pts)
                pts.append(0.5 * (P[u] + P[v]))
            out[e, 3 + k] = m
    return np.asarray(pts), out


def _B(X, L):
    """Verzerrungs-Matrizen aller Elemente an der Stelle L = (L1, L2, L3) -> (m, 3, 12), dazu die Flaechen"""
    x, y = X[:, :3, 0], X[:, :3, 1]
    b = np.stack([y[:, 1] - y[:, 2], y[:, 2] - y[:, 0], y[:, 0] - y[:, 1]], axis=1)
    c = np.stack([x[:, 2] - x[:, 1], x[:, 0] - x[:, 2], x[:, 1] - x[:, 0]], axis=1)
    A2 = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])       # doppelte Flaeche
    dx = np.zeros((len(X), 6))
    dy = np.zeros((len(X), 6))
    for i in range(3):
        dx[:, i] = (4.0 * L[i] - 1.0) * b[:, i]
        dy[:, i] = (4.0 * L[i] - 1.0) * c[:, i]
    for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
        dx[:, 3 + k] = 4.0 * (L[i] * b[:, j] + L[j] * b[:, i])
        dy[:, 3 + k] = 4.0 * (L[i] * c[:, j] + L[j] * c[:, i])
    dx /= A2[:, None]
    dy /= A2[:, None]
    Bm = np.zeros((len(X), 3, 12))
    Bm[:, 0, 0::2] = dx
    Bm[:, 1, 1::2] = dy
    Bm[:, 2, 0::2] = dy
    Bm[:, 2, 1::2] = dx
    return Bm, 0.5 * A2


def solve(cs, width, E, nu, fixed, loads, h=None, exclude=2.0):
    """Profil cs als Scheibe der Dicke `width` rechnen.
    fixed: Liste (x, y, Radius, Richtungen) - Randknoten im Radius um (x, y) werden in 'x', 'y' oder 'xy' festgehalten;
           oder ('line', x0, y0, x1, y1, Abstand, Richtungen) - Randknoten nahe der Strecke.
    loads: Liste (x, y, Fx, Fy, Radius) - Kraft in N, verteilt auf die Randknoten im Radius.
    exclude: Umgebung (mm) um Lastpunkte und Lager, die bei der groessten Spannung nicht mitzaehlt.
    -> dict(sig = groesste Vergleichsspannung in MPa, at = (x, y) dieser Stelle, defl = Verschiebung der Lastpunkte in Lastrichtung
            in mm (Mittel), nodes, elems, ok (Netz hat alle Randkanten), P, tri, vm (Spannung je Eckknoten), u)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import spsolve
    area = abs(cs.area())
    if h is None:
        h = 1.0
    h = max(h, math.sqrt(area / (0.43 * MAX_ELEMS)))
    for _try in range(3):
        P, tri, be, ok = mesh(cs, h)
        if ok or len(tri) > 2 * MAX_ELEMS:
            break
        h *= 0.6
    nb = len(P)
    X, el = _lst(P, tri)
    n = len(X)
    D = E / (1.0 - nu * nu) * np.array([[1.0, nu, 0.0], [nu, 1.0, 0.0], [0.0, 0.0, 0.5 * (1.0 - nu)]])
    Xe = X[el]
    Ke = np.zeros((len(el), 12, 12))
    for L in ((0.5, 0.5, 0.0), (0.0, 0.5, 0.5), (0.5, 0.0, 0.5)):
        Bm, A = _B(Xe, L)
        Ke += (np.transpose(Bm, (0, 2, 1)) @ (D @ Bm)) * (A * width / 3.0)[:, None, None]
    dof = np.stack([2 * el, 2 * el + 1], axis=2).reshape(len(el), 12)
    rows = np.repeat(dof, 12, axis=1).ravel()
    cols = np.tile(dof, (1, 12)).ravel()
    K = coo_matrix((Ke.ravel(), (rows, cols)), shape=(2 * n, 2 * n)).tocsr()
    bnodes = np.unique(be.ravel())
    BX = X[bnodes]
    fix = np.zeros(2 * n, bool)
    near_sup = np.zeros(nb, bool)
    for f in fixed:
        if f[0] == 'line':
            _t, x0, y0, x1, y1, tol, dirs = f
            a, b = np.array([x0, y0]), np.array([x1, y1])
            ab = b - a
            t = np.clip(((BX - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
            dist = np.hypot(*(BX - (a + t[:, None] * ab)).T)
            sel = bnodes[dist <= tol]
            if not len(sel):                                     # (die Geometrie-Bibliothek rundet Koordinaten leicht: naechster Knoten)
                sel = bnodes[dist <= float(dist.min()) + 0.05]
            t2 = np.clip(((P - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
            near_sup |= np.hypot(*(P - (a + t2[:, None] * ab)).T) <= tol + exclude
        else:
            x0, y0, r, dirs = f
            dist = np.hypot(BX[:, 0] - x0, BX[:, 1] - y0)
            sel = bnodes[dist <= r]
            if not len(sel):
                sel = bnodes[[int(np.argmin(dist))]]
            near_sup |= np.hypot(P[:, 0] - x0, P[:, 1] - y0) <= r + exclude
        if 'x' in dirs:
            fix[2 * sel] = True
        if 'y' in dirs:
            fix[2 * sel + 1] = True
    F = np.zeros(2 * n)
    near_load = np.zeros(nb, bool)
    lsel = []
    for x0, y0, fx, fy, r in loads:
        dist = np.hypot(BX[:, 0] - x0, BX[:, 1] - y0)
        sel = bnodes[dist <= r]
        if not len(sel):
            sel = bnodes[[int(np.argmin(dist))]]
        F[2 * sel] += fx / len(sel)
        F[2 * sel + 1] += fy / len(sel)
        near_load |= np.hypot(P[:, 0] - x0, P[:, 1] - y0) <= r + exclude
        lsel.append((sel, fx, fy))
    used = np.zeros(n, bool)
    used[el.ravel()] = True
    fix[np.repeat(~used, 2)] = True                              # Punkte ohne Element (kommen nicht vor, waeren aber frei beweglich)
    if not fix[0::2].any() or not fix[1::2].any():
        raise ValueError('Scheibe ist nicht gelagert')
    free = ~fix
    u = np.zeros(2 * n)
    u[free] = spsolve(K[free][:, free].tocsc(), F[free])
    ue = u[dof]
    sig = np.zeros((nb, 3))
    cnt = np.zeros(nb)
    for k, L in enumerate(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))):
        Bm, _A = _B(Xe, L)
        s = ((D @ Bm) @ ue[:, :, None])[:, :, 0]
        np.add.at(sig, el[:, k], s)
        np.add.at(cnt, el[:, k], 1.0)
    sig /= np.maximum(cnt, 1.0)[:, None]
    vm = np.sqrt(sig[:, 0] ** 2 - sig[:, 0] * sig[:, 1] + sig[:, 1] ** 2 + 3.0 * sig[:, 2] ** 2)
    ok_nodes = (cnt > 0) & ~near_sup & ~near_load
    if not ok_nodes.any():
        ok_nodes = cnt > 0
    i = int(np.argmax(np.where(ok_nodes, vm, -1.0)))
    defl = 0.0
    for sel, fx, fy in lsel:
        fn = math.hypot(fx, fy)
        if fn > 0.0:
            defl += float(np.mean(u[2 * sel] * fx + u[2 * sel + 1] * fy)) / fn
    return dict(sig=float(vm[i]), at=(float(P[i, 0]), float(P[i, 1])), defl=defl / max(1, len(lsel)), nodes=n, elems=len(el), ok=bool(ok),
                P=P, tri=tri, vm=vm, u=u, h=h, counted=ok_nodes)
