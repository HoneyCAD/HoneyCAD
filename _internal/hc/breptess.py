# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Vernetzung exakter Koerper (hc.brep) mit gleichmaessigen Streifen.

Der Vernetzer von OpenCascade (BRepMesh) verbindet an gekruemmten Flaechen die Randpunkte ueber mehrere Streifen hinweg mit den
Innenpunkten (Faecher): flach schattiert sieht das nach Zacken und Dellen aus. Hier bleiben nur seine RANDPUNKTE (sie sind
zwischen Nachbarflaechen geteilt - das Netz bleibt geschlossen); das Innere jeder gekruemmten Flaeche wird neu aufgebaut:

  * ein Raster in den Flaechen-Koordinaten (u, v), die Weite aus der Kruemmung je Richtung (Winkel zwischen den Normalen
    benachbarter Rasterlinien <= Winkelgrenze); liegen Randpunkte auf einer Linie u = fest oder v = fest (Enden und
    Beruehrlinien einer Rundung), uebernimmt das Raster ihre Lage -> durchgehende Streifen bis an den Rand,
  * alle Rasterzellen, die sicher innerhalb liegen, werden regelmaessig geteilt,
  * der schmale Saum zwischen Raster und Rand wird als Vieleck trianguliert (manifold3d) und im Rastermass nach Delaunay
    geordnet (Kanten tauschen) - kein Dreieck reicht dann ueber mehr als eine Zelle.

Ebenen und Kugeln bleiben, wie BRepMesh sie liefert (dort gibt es keine bevorzugte Richtung)."""
import math

import numpy as np

MARGIN = 0.72              # (Zellen) so weit muss ein Rasterpunkt vom Rand entfernt sein (ueber 0,707: keine Zelle wird geschnitten)
LAST = {}


def _arrays(N, face):
    """Dreiecke einer Flaeche, wie BRepMesh sie abgelegt hat: (P (n,3), UV (n,2), F (m,3)) oder None."""
    loc = N.TopLoc_Location()
    tr = N.BRep_Tool.Triangulation_s(face, loc)
    if tr is None or not loc.IsIdentity() or not tr.HasUVNodes():
        return None
    nn, nt = tr.NbNodes(), tr.NbTriangles()
    if nn < 3 or nt < 1:
        return None
    P = np.empty((nn, 3), dtype=np.float64)
    UV = np.empty((nn, 2), dtype=np.float64)
    for i in range(1, nn + 1):
        p = tr.Node(i)
        q = tr.UVNode(i)
        P[i - 1, 0] = p.X()
        P[i - 1, 1] = p.Y()
        P[i - 1, 2] = p.Z()
        UV[i - 1, 0] = q.X()
        UV[i - 1, 1] = q.Y()
    F = np.empty((nt, 3), dtype=np.int64)
    for i in range(1, nt + 1):
        F[i - 1] = tr.Triangle(i).Get()
    return P, UV, F - 1


def _area2(UV, F):
    a, b, c = UV[F[:, 0]], UV[F[:, 1]], UV[F[:, 2]]
    return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])


def _loops(F, n):
    """Randschleifen (Punktnummern, Umlaufsinn der Dreiecke) oder None, wenn nicht eindeutig."""
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    key = e[:, 0] * n + e[:, 1]
    rev = e[:, 1] * n + e[:, 0]
    bd = e[~np.isin(key, rev)]
    if not len(bd):
        return None
    nxt = {}
    for a, b in bd.tolist():
        if a in nxt:
            return None                                     # zwei Schleifen beruehren sich in einem Punkt
        nxt[a] = b
    loops, seen = [], set()
    for s in list(nxt):
        if s in seen:
            continue
        loop, a = [], s
        while a not in seen:
            seen.add(a)
            loop.append(a)
            a = nxt.get(a)
            if a is None:
                return None
        if a != s or len(loop) < 3:
            return None
        loops.append(loop)
    return loops


def _rates(N, surf, lo, hi, K=6):
    """Kruemmung je Richtung: groesste Drehung der Normale je Einheit von u bzw. v (rad), dazu die mittlere Laenge je Einheit."""
    us = np.linspace(lo[0], hi[0], K + 1)
    vs = np.linspace(lo[1], hi[1], K + 1)
    da = np.zeros((K + 1, K + 1, 3))
    db = np.zeros((K + 1, K + 1, 3))
    got = np.zeros((K + 1, K + 1), dtype=bool)
    P = N.gp_Pnt()
    A, B = N.gp_Vec(), N.gp_Vec()
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            try:
                surf.D1(float(u), float(v), P, A, B)
            except Exception:  # noqa
                continue
            da[i, j] = (A.X(), A.Y(), A.Z())
            db[i, j] = (B.X(), B.Y(), B.Z())
            got[i, j] = True
    # alle Stuetzpunkte auf einmal (seit 0.120.0; vorher je Punkt np.cross / np.linalg.norm - am Korb mit Waben 4 s von 10 s)
    c = np.cross(da, db)
    ln = np.sqrt((c * c).sum(-1))
    su = np.sqrt((da * da).sum(-1))
    sv = np.sqrt((db * db).sum(-1))
    ok = got & (ln > 1e-9 * np.maximum(1e-12, su * sv)) & (ln > 1e-14)
    nrm = np.where(ok[..., None], c / np.where(ln > 0, ln, 1.0)[..., None], 0.0)
    su = np.where(got, su, 0.0)
    sv = np.where(got, sv, 0.0)

    def rate(axis):
        if axis == 0:
            d = (nrm[1:] * nrm[:-1]).sum(-1)
            m = ok[1:] & ok[:-1]
            h = (hi[0] - lo[0]) / K
        else:
            d = (nrm[:, 1:] * nrm[:, :-1]).sum(-1)
            m = ok[:, 1:] & ok[:, :-1]
            h = (hi[1] - lo[1]) / K
        if not m.any() or h <= 0:
            return 0.0, 0.0
        a = np.arccos(np.clip(d[m], -1.0, 1.0)) / h
        return float(a.max()), float(np.percentile(a, 80))

    (ru, ru8), (rv, rv8) = rate(0), rate(1)
    return ru, rv, float(su[ok].mean()) if ok.any() else 1.0, float(sv[ok].mean()) if ok.any() else 1.0, ru8, rv8


def _lines(lo, hi, rate, speed, ang, lin, forced=None, rate8=None):
    """Rasterlinien in einer Richtung (von lo bis hi). forced: Lagen von Randpunkten, die das Raster uebernimmt."""
    rng = hi - lo
    if rng <= 0:
        return np.array([lo, hi])
    th = ang
    if speed > 1e-12 and rate > 0:
        th = min(th, math.sqrt(8.0 * lin * rate / speed))
    need = int(min(4000, max(1, math.ceil(rate * rng / max(th, 1e-9)))))        # so viele Schritte verlangt die Kruemmung
    if forced is not None and len(forced) >= 3:
        f = np.unique(np.round(np.asarray(forced, dtype=np.float64), 12))
        f = f[(f > lo + 1e-9 * rng) & (f < hi - 1e-9 * rng)]
        if len(f):                                          # Linien, die fast aufeinander liegen (kurzes Endstueck einer Kante),
            med = float(np.median(np.diff(np.concatenate([[lo], f, [hi]]))))     # weglassen: sonst entstehen hauchduenne Zellen
            keep, last = [], lo
            for x in f.tolist():
                if x - last >= 0.4 * med and hi - x >= 0.4 * med:
                    keep.append(x)
                    last = x
            f = np.asarray(keep, dtype=np.float64)
        g = np.concatenate([[lo], f, [hi]])
        have = len(g) - 1
        need8 = int(math.ceil((rate8 if rate8 is not None else rate) * rng / max(ang, 1e-9)))   # ohne Ausreisser (Spitzen)
        if have < 0.8 * need8:                              # die Randpunkte sind groeber als die Kruemmung im Innern verlangt
            k = int(min(3, math.ceil(need8 / float(have)))) # (Rundung mit wechselndem Bogenwinkel): jede Spanne gleich teilen
            t = np.arange(k) / float(k)
            g = np.concatenate([(g[:-1, None] + (g[1:] - g[:-1])[:, None] * t[None]).ravel(), [hi]])
        return g
    if rate * rng < 0.5 * ang:
        return np.array([lo, hi])
    return np.linspace(lo, hi, need + 1)


def _inside_grid(segs, nu, nv):
    """Welche Rasterpunkte (i, j), i = 0..nu, j = 0..nv, liegen im Vieleck (Kanten segs (s,2,2) in Raster-Koordinaten)?
    Zeilenweise: Schnittpunkte der Randstuecke mit jeder Rasterzeile, dazwischen abwechselnd innen / aussen."""
    a, b = segs[:, 0], segs[:, 1]
    ya, yb = a[:, 1], b[:, 1]
    lo = np.ceil(np.minimum(ya, yb) - 1e-12).astype(np.int64)        # Zeilen j mit min <= j < max (halboffen wie beim Strahltest)
    hi = np.ceil(np.maximum(ya, yb) - 1e-12).astype(np.int64) - 1
    lo = np.maximum(lo, 0)
    hi = np.minimum(hi, nv)
    cnt = np.maximum(hi - lo + 1, 0)
    ins = np.zeros((nu + 2, nv + 1), dtype=np.int32)
    if cnt.sum() == 0:
        return ins[:nu + 1].astype(bool)
    k = np.repeat(np.arange(len(segs)), cnt)
    off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    j = lo[k] + off
    dy = yb[k] - ya[k]
    ok = np.abs(dy) > 1e-300
    k, j, dy = k[ok], j[ok], dy[ok]
    x = a[k, 0] + (j - ya[k]) * (b[k, 0] - a[k, 0]) / dy
    o = np.lexsort((x, j))
    j, x = j[o], x[o]
    # je Zeile paarweise: zwischen dem 1. und 2., 3. und 4. Schnitt ... liegt das Innere
    first = np.ones(len(j), dtype=bool)
    first[1:] = j[1:] != j[:-1]
    start = np.maximum.accumulate(np.where(first, np.arange(len(j)), 0))
    rank = np.arange(len(j)) - start
    even = (rank % 2) == 0
    pair = even.copy()
    pair[-1] = False
    pair[:-1] &= (j[1:] == j[:-1])
    i0 = np.floor(x[pair] + 1e-9).astype(np.int64) + 1      # erster Rasterpunkt rechts vom Schnitt
    i1 = np.ceil(x[1:][pair[:-1]] - 1e-9).astype(np.int64) - 1          # letzter links vom naechsten
    jj = j[pair]
    i0 = np.clip(i0, 0, nu + 1)
    i1 = np.clip(i1, -1, nu)
    m = i1 >= i0
    np.add.at(ins, (i0[m], jj[m]), 1)
    np.add.at(ins, (i1[m] + 1, jj[m]), -1)
    return np.cumsum(ins, axis=0)[:nu + 1] > 0


def _far_grid(segs, pts, margin):
    """Welche Punkte (m,2) liegen mindestens 'margin' vom Rand (Kanten segs) entfernt? Ueber Stuetzpunkte auf dem Rand (Abstand
    0,2) und einen k-d-Baum - der Fehler von hoechstens 0,1 wird auf den Mindestabstand aufgeschlagen."""
    from scipy.spatial import cKDTree
    a, b = segs[:, 0], segs[:, 1]
    L = np.linalg.norm(b - a, axis=1)
    n = np.maximum(1, np.ceil(L / 0.2).astype(np.int64))
    k = np.repeat(np.arange(len(segs)), n)
    off = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    t = (off / n[k])[:, None]
    S = a[k] + t * (b[k] - a[k])
    dd, _ii = cKDTree(S).query(pts, distance_upper_bound=margin + 0.1)
    return ~np.isfinite(dd)


def _lawson(X, T, rounds=40):
    """Dreiecke T (m,3) ueber Punkten X (n,2) nach Delaunay ordnen: Kanten tauschen (Rand- und Zwangskanten haben nur ein
    Dreieck und bleiben). -> T."""
    T = [list(t) for t in T.tolist()]

    def incircle(a, b, c, d):
        ax, ay = X[a, 0] - X[d, 0], X[a, 1] - X[d, 1]
        bx, by = X[b, 0] - X[d, 0], X[b, 1] - X[d, 1]
        cx, cy = X[c, 0] - X[d, 0], X[c, 1] - X[d, 1]
        return ((ax * ax + ay * ay) * (bx * cy - cx * by) - (bx * bx + by * by) * (ax * cy - cx * ay)
                + (cx * cx + cy * cy) * (ax * by - bx * ay))

    def orient(a, b, c):
        return (X[b, 0] - X[a, 0]) * (X[c, 1] - X[a, 1]) - (X[b, 1] - X[a, 1]) * (X[c, 0] - X[a, 0])

    for _ in range(rounds):
        emap = {}
        for ti, t in enumerate(T):
            for k in range(3):
                emap[(t[k], t[(k + 1) % 3])] = ti
        changed = False
        done = set()
        for (a, b), t1 in list(emap.items()):
            t2 = emap.get((b, a))
            if t2 is None or t1 in done or t2 in done or a > b:
                continue
            A, B = T[t1], T[t2]
            if (a not in A) or (b not in A) or (a not in B) or (b not in B):
                continue
            c = [x for x in A if x != a and x != b]
            d = [x for x in B if x != a and x != b]
            if len(c) != 1 or len(d) != 1:
                continue
            c, d = c[0], d[0]
            n1, n2 = orient(c, a, d), orient(c, d, b)
            if n1 <= 1e-14 or n2 <= 1e-14:
                continue
            s = min(orient(a, b, c), orient(b, a, d))       # flaechenloses Dreieck (drei Randpunkte in einer Linie): immer tauschen
            if (s < 1e-7 and min(n1, n2) > 4.0 * max(s, 0.0) + 1e-9) or incircle(a, b, c, d) > 1e-12:
                T[t1] = [c, a, d]
                T[t2] = [c, d, b]
                done.add(t1)
                done.add(t2)
                changed = True
        if not changed:
            break
    return np.asarray(T, dtype=np.int64).reshape(-1, 3)


def remesh_face(N, face, ang, lin, arr=None, drop=None, flat=False):
    """Eine Flaeche neu vernetzen. -> (Punkte (n,3), Dreiecke (m,3), Umlaufsinn nach aussen) oder None (dann bleibt das Netz
    von BRepMesh). arr: schon gelesene Felder (P, UV, F). drop: Randpunkte (Maske je Punkt), die entfallen - die Boegen quer
    ueber eine Rundung werden so zur Sehne (Fase). flat: keine Innenpunkte, die Flaeche spannt sich nur zwischen ihren
    Randpunkten (Fasenflaeche zwischen den beiden Beruehrlinien, Eck-Dreieck)."""
    import manifold3d as mf
    if arr is None:
        arr = _arrays(N, face)
    if arr is None:
        return None
    P, UV, F = arr
    a2 = _area2(UV, F)
    flipped = (a2 < 0).sum() > (a2 > 0).sum()
    if flipped:
        F = F[:, ::-1]
    loops = _loops(F, len(P))
    if loops is None:
        return None
    if drop is not None and drop.any():
        loops = [[i for i in lp if not drop[i]] for lp in loops]
        loops = [lp for lp in loops if len(lp) >= 3]
        if not loops:                                       # die Flaeche faellt ganz weg (alle Raender wurden zur selben Sehne)
            return P, np.zeros((0, 3), dtype=np.int64), flipped
    surf = N.BRep_Tool.Surface_s(face)
    bnd = np.unique(np.concatenate(loops))
    lo, hi = UV[bnd].min(0), UV[bnd].max(0)
    rng = hi - lo
    if rng[0] <= 1e-12 or rng[1] <= 1e-12:
        return None
    if flat:
        ru = rv = ru8 = rv8 = 0.0
        su = sv = 1.0
    else:
        ru, rv, su, sv, ru8, rv8 = _rates(N, surf, lo, hi)
    tol = 1e-6 * rng
    onu = bnd[(np.abs(UV[bnd, 0] - lo[0]) < tol[0]) | (np.abs(UV[bnd, 0] - hi[0]) < tol[0])]      # Randpunkte auf u = fest
    onv = bnd[(np.abs(UV[bnd, 1] - lo[1]) < tol[1]) | (np.abs(UV[bnd, 1] - hi[1]) < tol[1])]      # ... auf v = fest

    def forced(nodes, ax, side_ax):
        """Lagen der Randpunkte einer Seite (die mit den meisten Punkten), wenn sie die ganze Spanne abdeckt."""
        best = None
        for val in (lo[side_ax], hi[side_ax]):
            s = nodes[np.abs(UV[nodes, side_ax] - val) < tol[side_ax]]
            if len(s) >= 3:
                x = UV[s, ax]
                if x.max() - x.min() > 0.98 * rng[ax] and (best is None or len(s) > len(best)):
                    best = x
        return best

    us = _lines(lo[0], hi[0], ru, su, ang, lin, forced(onv, 0, 1) if ru * rng[0] >= 0.5 * ang else None, ru8)
    vs = _lines(lo[1], hi[1], rv, sv, ang, lin, forced(onu, 1, 0) if rv * rng[1] >= 0.5 * ang else None, rv8)
    nu, nv = len(us) - 1, len(vs) - 1
    if nu * nv > 400000:
        return None
    # Rand in Raster-Koordinaten (Zellen = Einheitsquadrate)
    X = np.stack([np.interp(UV[:, 0], us, np.arange(nu + 1)), np.interp(UV[:, 1], vs, np.arange(nv + 1))], axis=1)
    segs = np.concatenate([np.stack([X[l], X[np.roll(l, -1)]], axis=1) for l in (np.asarray(lp) for lp in loops)])
    keep = np.zeros((nu + 1, nv + 1), dtype=bool)
    if nu >= 2 and nv >= 2:
        keep = _inside_grid(segs, nu, nv)
        qi, qj = np.nonzero(keep)
        if len(qi):
            far = _far_grid(segs, np.stack([qi, qj], axis=1).astype(np.float64), MARGIN)
            keep[qi[~far], qj[~far]] = False
    cell = keep[:-1, :-1] & keep[1:, :-1] & keep[:-1, 1:] & keep[1:, 1:] if nu >= 1 and nv >= 1 else np.zeros((0, 0), dtype=bool)
    for _ in range(50):                                     # Zellen, die nur ueber Eck zusammenhaengen: eine fallen lassen
        if cell.shape[0] < 2 or cell.shape[1] < 2:
            break
        a, b, c, d = cell[:-1, :-1], cell[1:, :-1], cell[:-1, 1:], cell[1:, 1:]
        p1 = a & d & ~b & ~c
        p2 = b & c & ~a & ~d
        if not (p1.any() or p2.any()):
            break
        ii, jj = np.nonzero(p1)
        cell[ii, jj] = False
        ii, jj = np.nonzero(p2)
        cell[ii + 1, jj] = False
    used = np.zeros((nu + 1, nv + 1), dtype=bool)
    ci, cj = np.nonzero(cell)
    for di, dj in ((0, 0), (1, 0), (0, 1), (1, 1)):
        used[ci + di, cj + dj] = True
    gid = -np.ones((nu + 1, nv + 1), dtype=np.int64)
    ui, uj = np.nonzero(used)
    nb = len(P)
    gid[ui, uj] = nb + np.arange(len(ui))
    G2 = np.stack([us[ui], vs[uj]], axis=1)                 # neue Innenpunkte in (u, v)
    XG = np.stack([ui, uj], axis=1).astype(np.float64)      # ... in Raster-Koordinaten
    tris = []
    if len(ci):
        g00, g10, g01, g11 = gid[ci, cj], gid[ci + 1, cj], gid[ci, cj + 1], gid[ci + 1, cj + 1]
        tris.append(np.stack([g00, g10, g11], axis=1))
        tris.append(np.stack([g00, g11, g01], axis=1))
    # Saum: Flaechenrand (aussen CCW, Loecher CW) + Umriss der Zellen als Loch
    polys = [np.asarray(lp, dtype=np.int64) for lp in loops]
    if len(ci):
        ed = np.concatenate([np.stack([g00, g10], 1), np.stack([g10, g11], 1), np.stack([g11, g01], 1), np.stack([g01, g00], 1)])
        tot = nb + len(ui)
        key = ed[:, 0] * tot + ed[:, 1]
        rev = ed[:, 1] * tot + ed[:, 0]
        out = ed[~np.isin(key, rev)]
        nxt = {}
        for a, b in out.tolist():                           # als Loch: umgekehrter Umlauf
            if b in nxt:
                return None
            nxt[b] = a
        seen = set()
        for s in list(nxt):
            if s in seen:
                continue
            loop, a = [], s
            while a not in seen:
                seen.add(a)
                loop.append(a)
                a = nxt.get(a)
                if a is None:
                    return None
            if a != s or len(loop) < 3:
                return None
            polys.append(np.asarray(loop, dtype=np.int64))
    XA = np.concatenate([X, XG]) if len(ui) else X
    idx = np.concatenate(polys)
    try:
        tb = np.asarray(mf.triangulate([XA[p] for p in polys]), dtype=np.int64).reshape(-1, 3)
    except Exception:  # noqa
        return None
    if not len(tb):
        return None
    tb = idx[tb]
    tb = _lawson(XA, tb)
    tris.append(tb)
    T = np.concatenate(tris)
    # pruefen: Rand unveraendert, innen jede Kante zweimal
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    tot = nb + len(ui)
    key = e[:, 0] * tot + e[:, 1]
    uk, cnt = np.unique(key, return_counts=True)
    if (cnt != 1).any():
        return None
    rev = e[:, 1] * tot + e[:, 0]
    bd = e[~np.isin(key, rev)]
    want = np.concatenate([np.stack([l, np.roll(l, -1)], axis=1) for l in (np.asarray(lp) for lp in loops)])
    if len(bd) != len(want) or not np.isin(want[:, 0] * tot + want[:, 1], bd[:, 0] * tot + bd[:, 1]).all():
        return None
    A2 = (XA[T[:, 1], 0] - XA[T[:, 0], 0]) * (XA[T[:, 2], 1] - XA[T[:, 0], 1]) - (XA[T[:, 1], 1] - XA[T[:, 0], 1]) * (XA[T[:, 2], 0] - XA[T[:, 0], 0])
    if (A2 < -1e-12).any():
        return None
    PG = np.empty((len(ui), 3), dtype=np.float64)
    for k in range(len(ui)):
        p = surf.Value(float(G2[k, 0]), float(G2[k, 1]))
        PG[k, 0] = p.X()
        PG[k, 1] = p.Y()
        PG[k, 2] = p.Z()
    PA = np.concatenate([P, PG]) if len(ui) else P
    # der Umlaufsinn in (u, v) gehoert zur Normale Su x Sv; BRepMesh kann ihn umgekehrt abgelegt haben (dann oben gedreht)
    return PA, T, flipped


FOLD_DEG = 60.0            # (Grad) so stark knicken benachbarte Dreiecke EINER Freiformflaeche nie - darueber ist sie gefaltet


def _folds(P, T, deg=FOLD_DEG, most=6):
    """Gefaltete Stellen im Netz einer Flaeche: Kanten, an denen die beiden Dreiecke staerker als deg knicken (eine Rundung wird
    in Streifen von 4-15 Grad vernetzt; die gefaltete Eckflaeche am Korb im Projekt "test" hatte 93 Grad). -> Mitten der
    schlimmsten Kanten (hoechstens most) oder []."""
    F = np.asarray(T, dtype=np.int64)
    P = np.asarray(P, dtype=np.float64)
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-18
    nn = n / np.maximum(ln, 1e-30)[:, None]
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    tri = np.concatenate([np.arange(len(F))] * 3)
    key = np.minimum(E[:, 0], E[:, 1]) * len(P) + np.maximum(E[:, 0], E[:, 1])
    o = np.argsort(key, kind='stable')
    ks = key[o]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    if not len(same):
        return []
    a, b = tri[o][same], tri[o][same + 1]
    good = ok[a] & ok[b]
    cosv = np.clip((nn[a] * nn[b]).sum(1), -1.0, 1.0)
    bad = good & (cosv < math.cos(math.radians(deg)))
    if not bad.any():
        return []
    ev = E[o][same][bad]
    worst = np.argsort(cosv[bad])[:most]
    mid = (P[ev[worst, 0]] + P[ev[worst, 1]]) / 2.0
    return [tuple(float(v) for v in m) for m in mid]


CHORD_SHARP = 12.0         # (Grad) ab diesem Knick ist eine Kante zwischen Rundung und alter Flaeche ein ENDE der Rundung (Bogen
#                            quer), darunter eine Beruehrlinie (laengs) - die bleibt


def _key(p):
    return np.asarray(p, dtype=np.float32).tobytes()


def _chord_drop(N, shape, newfaces):
    """Fase als Sehne der Rundung: welche Randpunkte entfallen? Alle inneren Punkte der Boegen QUER ueber eine Rundung -
    das sind die Kanten zwischen zwei neuen Flaechen (Rundung / Eckstueck / Naht) und die Enden einer Rundung an einer
    alten Flaeche (dort trifft sie mit Knick auf). Die Beruehrlinien (glatter Uebergang neu / alt) bleiben.
    -> (Menge der Punkt-Schluessel, Funktion 'ist die Flaeche neu?')."""
    from . import brep
    table = {}
    for f in newfaces:
        table.setdefault(f.__hash__(), []).append(f)

    def isnew(f):
        return any(g.IsSame(f) for g in table.get(f.__hash__(), ()))

    emap = N.TopTools_IndexedDataMapOfShapeListOfShape()
    N.TopExp.MapShapesAndAncestors_s(shape, N.TopAbs_EDGE, N.TopAbs_FACE, emap)
    drop = set()
    for i in range(1, emap.Extent() + 1):
        e = N.to_edge(emap.FindKey(i))
        if N.BRep_Tool.Degenerated_s(e):
            continue
        faces = [N.to_face(f) for f in emap.FindFromIndex(i)]
        if not faces:
            continue
        nn = [isnew(f) for f in faces]
        if not any(nn):
            continue
        if not all(nn):                                     # neu / alt: nur das Ende einer Rundung (Knick) wird zur Sehne
            try:
                cv = N.BRepAdaptor_Curve(e)
                t = 0.5 * (cv.FirstParameter() + cv.LastParameter())
                n1, n2 = brep._face_normal(N, faces[0], e, t), brep._face_normal(N, faces[1], e, t)
            except Exception:  # noqa
                n1 = n2 = None
            if n1 is None or n2 is None:
                continue
            if math.degrees(math.acos(float(np.clip(np.dot(n1, n2), -1.0, 1.0)))) < CHORD_SHARP:
                continue
        loc = N.TopLoc_Location()
        tr = N.BRep_Tool.Triangulation_s(faces[0], loc)
        if tr is None:
            continue
        pol = N.BRep_Tool.PolygonOnTriangulation_s(e, tr, loc)
        if pol is None:
            continue
        m = pol.NbNodes()
        for k in range(2, m):                               # ohne die beiden Endpunkte
            q = tr.Node(pol.Node(k))
            drop.add(_key((q.X(), q.Y(), q.Z())))
    return drop, isnew


def mesh(N, shape, lin, ang_deg, kinds=None, chord=None, lin_edges=None, ang_round=None):
    """Koerper vernetzen: BRepMesh fuer Raender / Ebenen / Kugeln, eigene Streifen fuer die uebrigen gekruemmten Flaechen.
    chord: Liste der neuen Flaechen einer Rundung (Rundungen, Eckstuecke) - dann wird daraus die FASE: jede Rundung wird zur
    ebenen bzw. geradlinigen Flaeche zwischen ihren beiden Beruehrlinien, jedes Eckstueck zum Dreieck.
    ang_round (Grad, nur mit chord): Winkelschritt im INNEREN aller Flaechen, die keine Fase werden (gewaehlte Rundungen,
    alte gewoelbte Flaechen) - ang_deg gilt dann fuer die Fasen und fuer alle Raender. (Die Randpunkte auszuduennen, damit
    auch die Raender grob werden, verfaelscht die Form: Kugelflaechen muessten dann neu vernetzt werden. Gemessen 0.109.0.)
    -> (Dreiecke (n,3,3) float32, Anzahl neu vernetzter Flaechen) oder (None, 0)."""
    import os
    import tempfile
    from OCP.StlAPI import StlAPI_Writer
    try:
        N.BRepTools.Clean_s(shape)
    except Exception:  # noqa
        pass
    from . import brep as _brep
    ang = math.radians(float(ang_deg))
    LAST['folds'] = []
    LAST['fold_faces'] = []                                 # die gefalteten Flaechen selbst (seit 0.120.0: werden neu aufgespannt)
    N.BRepMesh_IncrementalMesh(shape, float(lin_edges if lin_edges is not None else lin), False, ang, True)
    extra, redone = [], 0
    bld = N.BRep_Builder()
    skip = (N.GeomAbs_Plane, N.GeomAbs_Sphere)
    exact = (N.GeomAbs_Plane, N.GeomAbs_Cylinder, N.GeomAbs_Cone, N.GeomAbs_Sphere, N.GeomAbs_Torus)
    drop, isnew = (None, None)
    if chord is not None:
        drop, isnew = _chord_drop(N, shape, chord)
    ang_r = math.radians(float(ang_round)) if (chord is not None and ang_round is not None) else ang
    nf = 0
    ex = N.TopExp_Explorer(shape, N.TopAbs_FACE)
    while ex.More():
        nf += 1
        ex.Next()
    lo, hi = _brep._PROG['lo'], _brep._PROG['hi']
    ex = N.TopExp_Explorer(shape, N.TopAbs_FACE)
    k_f = 0
    while ex.More():
        f = N.to_face(ex.Current())
        ex.Next()
        k_f += 1
        if k_f % 64 == 0:                                   # Fortschritt fuer die Anzeige unten links (seit 0.119.0)
            _brep._progress(lo + (hi - lo) * k_f / max(1, nf), 'Netz wird erzeugt (Fläche %d von %d)' % (k_f, nf))
        must = False
        try:
            st = N.BRepAdaptor_Surface(f).GetType()
            if chord is None:
                if st in skip:
                    continue
                r = remesh_face(N, f, ang, float(lin))
            else:
                arr = _arrays(N, f)
                if arr is None:
                    return None, 0
                P32 = arr[0].astype(np.float32)
                mask = np.fromiter((P32[k].tobytes() in drop for k in range(len(P32))), dtype=bool, count=len(P32)) if drop else np.zeros(len(P32), dtype=bool)
                new = isnew(f)
                must = bool(new or mask.any())
                if not must and st in skip:
                    continue
                r = remesh_face(N, f, ang if new else ang_r, float(lin), arr=arr, drop=mask, flat=new)
        except Exception:  # noqa
            r = None
        if r is None:
            if must:
                return None, 0                              # ohne diese Flaeche passt das Netz nicht mehr zusammen
            continue
        PA, T, flip = r
        if st not in exact and len(T) > 1:                  # Freiformflaeche (Eckstueck, Rundung zwischen gewoelbten Flaechen): gefaltet?
            fp = _folds(PA, T)
            if fp:
                LAST['folds'].extend(fp)
                LAST['fold_faces'].append(f)
        rev = (f.Orientation() == N.TopAbs_REVERSED) != bool(flip)
        tri = PA[T[:, ::-1] if rev else T].astype(np.float32)
        try:
            bld.UpdateFace(f, None)                         # diese Flaeche schreibt die STL-Ausgabe nicht mehr
        except Exception:  # noqa
            continue
        extra.append(tri)
        redone += 1
    fd, path = tempfile.mkstemp(prefix='hc_brep_', suffix='.stl')
    os.close(fd)
    T0 = np.zeros((0, 3, 3), dtype=np.float32)
    try:
        w = StlAPI_Writer()
        w.ASCIIMode = False
        if w.Write(shape, path):
            raw = np.fromfile(path, dtype=np.uint8)
            if len(raw) >= 84:
                n = int(np.frombuffer(raw[80:84].tobytes(), dtype='<u4')[0])
                if n > 0 and len(raw) >= 84 + 50 * n:
                    rec = np.frombuffer(raw[84:84 + 50 * n].tobytes(), dtype=np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]))
                    T0 = np.ascontiguousarray(rec['v'])
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    parts = [T0] + extra
    parts = [p for p in parts if len(p)]
    if not parts:
        return None, 0
    return np.concatenate(parts), redone
