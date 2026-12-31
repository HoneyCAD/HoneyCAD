# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CSG (Vereinigung / Differenz) per BSP-Baum - nach dem Algorithmus von csg.js."""
import math

EPS = 1e-5


class CPoly:
    __slots__ = ('v', 'n', 'w', 'col')

    def __init__(self, v, col, n, w):
        self.v = v
        self.col = col
        self.n = n
        self.w = w

    def clone(self):
        return CPoly(list(self.v), self.col, self.n, self.w)

    def flip(self):
        self.v.reverse()
        self.n = (-self.n[0], -self.n[1], -self.n[2])
        self.w = -self.w


def make_poly(v, col):
    """Erzeugt ein Polygon; Normale relativ zum ersten Punkt berechnet (stabil auch fuer winzige Flaechen
    weit vom Ursprung). None bei entartetem Polygon."""
    k = len(v)
    if k < 3:
        return None
    ox, oy, oz = v[0]
    nx = ny = nz = 0.0
    for i in range(1, k - 1):
        ax, ay, az = v[i][0] - ox, v[i][1] - oy, v[i][2] - oz
        bx, by, bz = v[i + 1][0] - ox, v[i + 1][1] - oy, v[i + 1][2] - oz
        nx += ay * bz - az * by
        ny += az * bx - ax * bz
        nz += ax * by - ay * bx
    l = math.sqrt(nx * nx + ny * ny + nz * nz)
    if l < 1e-12:
        return None
    nx /= l
    ny /= l
    nz /= l
    w = sum(nx * p[0] + ny * p[1] + nz * p[2] for p in v) / k
    return CPoly(list(v), col, (nx, ny, nz), w)


def make_polys(v, col):
    """Wie make_poly, zerlegt aber nicht ebene Vielecke (z.B. verwundene Vierecke) in Dreiecke.
    Nicht ebene Polygone wuerden bei BSP-Schnitten an der eigenen Ebene endlos zerfallen."""
    k = len(v)
    p = make_poly(v, col)
    if k <= 3:
        return [p] if p else []
    if p is not None:
        n, w = p.n, p.w
        dev = max(abs(n[0] * q[0] + n[1] * q[1] + n[2] * q[2] - w) for q in v)
        if dev <= 4e-6:
            return [p]
    out = []
    for i in range(1, k - 1):
        t = make_poly([v[0], v[i], v[i + 1]], col)
        if t:
            out.append(t)
    return out


def polys_from(pairs):
    """[(verts, farbe)] -> Liste ebener CPoly."""
    out = []
    for v, c in pairs:
        out.extend(make_polys(list(v), c))
    return out


def _split(pn, pw, poly, cf, cb, front, back):
    nx, ny, nz = pn
    types = []
    ptype = 0
    for p in poly.v:
        t = nx * p[0] + ny * p[1] + nz * p[2] - pw
        ty = 2 if t < -EPS else (1 if t > EPS else 0)
        ptype |= ty
        types.append(ty)
    if ptype == 0:
        n = poly.n
        (cf if nx * n[0] + ny * n[1] + nz * n[2] > 0 else cb).append(poly)
    elif ptype == 1:
        front.append(poly)
    elif ptype == 2:
        back.append(poly)
    else:
        f = []
        b = []
        verts = poly.v
        cnt = len(verts)
        for i in range(cnt):
            j = (i + 1) % cnt
            ti, tj = types[i], types[j]
            vi, vj = verts[i], verts[j]
            if ti != 2:
                f.append(vi)
            if ti != 1:
                b.append(vi)
            if (ti | tj) == 3:
                dx, dy, dz = vj[0] - vi[0], vj[1] - vi[1], vj[2] - vi[2]
                den = nx * dx + ny * dy + nz * dz
                t = (pw - (nx * vi[0] + ny * vi[1] + nz * vi[2])) / den
                v = (vi[0] + dx * t, vi[1] + dy * t, vi[2] + dz * t)
                f.append(v)
                b.append(v)
        if len(f) >= 3:
            front.append(CPoly(f, poly.col, poly.n, poly.w))
        if len(b) >= 3:
            back.append(CPoly(b, poly.col, poly.n, poly.w))


LEAF = 200
LEAF_BIG = 16


class Node:
    """BSP-Knoten. 'aux'-Knoten teilen nur den Raum (ausgleichende Ebenen) und halten keine Polygone;
    dadurch bleibt der Baum flach (kein Rekursionsfehler, kein quadratischer Aufwand)."""
    __slots__ = ('n', 'w', 'front', 'back', 'polys', 'aux')

    def __init__(self, polys=None):
        self.n = None
        self.w = 0.0
        self.front = None
        self.back = None
        self.polys = []
        self.aux = False
        if polys:
            self.build(polys)

    def invert(self):
        stack = [self]
        while stack:
            nd = stack.pop()
            for p in nd.polys:
                p.flip()
            if nd.n is not None:
                nd.n = (-nd.n[0], -nd.n[1], -nd.n[2])
                nd.w = -nd.w
            nd.front, nd.back = nd.back, nd.front
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)

    def clip_polys(self, polys, dflt=False):
        """Entfernt Teile, die im Festkoerper liegen. dflt = Voreinstellung 'innen' (bei aux-Knoten geerbt)."""
        if self.n is None:
            return [] if dflt else list(polys)
        front, back = [], []
        for p in polys:
            _split(self.n, self.w, p, front, back, front, back)
        df, db = (dflt, dflt) if self.aux else (False, True)
        if self.front:
            front = self.front.clip_polys(front, df) if front else front
        elif df:
            front = []
        if self.back:
            back = self.back.clip_polys(back, db) if back else back
        elif db:
            back = []
        return front + back

    def clip_to(self, other):
        stack = [self]
        while stack:
            nd = stack.pop()
            if nd.polys:
                nd.polys = other.clip_polys(nd.polys)
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)

    def all_polys(self):
        out = []
        stack = [self]
        while stack:
            nd = stack.pop()
            out.extend(nd.polys)
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)
        return out

    def _make_aux(self, polys):
        mn = [1e18] * 3
        mx = [-1e18] * 3
        cents = []
        for p in polys:
            v = p.v
            k = len(v)
            c = (sum(q[0] for q in v) / k, sum(q[1] for q in v) / k, sum(q[2] for q in v) / k)
            cents.append(c)
            for i in range(3):
                if c[i] < mn[i]:
                    mn[i] = c[i]
                if c[i] > mx[i]:
                    mx[i] = c[i]
        ax = max(range(3), key=lambda i: mx[i] - mn[i])
        if mx[ax] - mn[ax] < 1e-7:
            return False
        vals = sorted(c[ax] for c in cents)
        w = vals[len(vals) // 2]
        if w <= mn[ax] + 1e-9:
            w = (mn[ax] + mx[ax]) / 2
        n = [0.0, 0.0, 0.0]
        n[ax] = 1.0
        self.n = tuple(n)
        self.w = w
        self.aux = True
        return True

    def build(self, polys):
        """Iterativ gebaut (keine Rekursion)."""
        leaf = LEAF_BIG if len(polys) > 1500 else LEAF
        work = [(self, polys)]
        while work:
            nd, ps = work.pop()
            if not ps:
                continue
            if nd.n is None:
                if len(ps) <= leaf or not nd._make_aux(ps):
                    nd.n = ps[0].n
                    nd.w = ps[0].w
            front, back = [], []
            if nd.aux:
                for p in ps:
                    _split(nd.n, nd.w, p, front, back, front, back)
                if max(len(front), len(back)) >= len(ps) and nd.front is None and nd.back is None:
                    # kein Fortschritt (z.B. alles liegt in der Ebene): als normalen Knoten behandeln
                    nd.aux = False
                    nd.n = ps[0].n
                    nd.w = ps[0].w
                    front, back = [], []
                    for p in ps:
                        _split(nd.n, nd.w, p, nd.polys, nd.polys, front, back)
            else:
                for p in ps:
                    _split(nd.n, nd.w, p, nd.polys, nd.polys, front, back)
            if front:
                if nd.front is None:
                    nd.front = Node()
                work.append((nd.front, front))
            if back:
                if nd.back is None:
                    nd.back = Node()
                work.append((nd.back, back))


def bbox(polys):
    mn = [1e18] * 3
    mx = [-1e18] * 3
    for p in polys:
        for v in p.v:
            for i in range(3):
                if v[i] < mn[i]:
                    mn[i] = v[i]
                if v[i] > mx[i]:
                    mx[i] = v[i]
    return mn, mx


def _overlap(a, b):
    e = 1e-4
    return all(a[0][i] <= b[1][i] + e and b[0][i] <= a[1][i] + e for i in range(3))


def _clone_all(ps):
    return [p.clone() for p in ps]


def union(a, b):
    if not a:
        return list(b)
    if not b:
        return list(a)
    if not _overlap(bbox(a), bbox(b)):
        return list(a) + list(b)
    A = Node(_clone_all(a))
    B = Node(_clone_all(b))
    A.clip_to(B)
    B.clip_to(A)
    B.invert()
    B.clip_to(A)
    B.invert()
    A.build(B.all_polys())
    return A.all_polys()


def subtract(a, b):
    if not a or not b:
        return list(a)
    if not _overlap(bbox(a), bbox(b)):
        return list(a)
    colb = a[0].col
    bc = _clone_all(b)
    for p in bc:
        p.col = colb
    A = Node(_clone_all(a))
    B = Node(bc)
    A.invert()
    A.clip_to(B)
    B.clip_to(A)
    B.invert()
    B.clip_to(A)
    B.invert()
    A.build(B.all_polys())
    A.invert()
    return A.all_polys()


# ---------------------------------------------------------------- Mesh-Booleans mit manifold3d
# Geschlossene Koerper werden (wie bei Blenders "Exact"-Solver) direkt auf Dreiecksnetzen verrechnet:
# nur die sich schneidenden Dreiecke werden neu aufgeteilt, der Rest bleibt unveraendert. Dadurch bleiben
# auch 50 ueberlappende Objekte schnell. Faellt ein Netz nicht geschlossen aus, rechnet der BSP-Weg weiter.

try:
    import sys as _sys
    import os as _os
    _libs = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'libs')
    if _os.path.isdir(_libs) and _libs not in _sys.path:
        _sys.path.append(_libs)
    import numpy as _np
    import manifold3d as _mf
    HAVE_MANIFOLD = True
except Exception:      # pragma: no cover
    HAVE_MANIFOLD = False


def _tri_soup(polys, colidx, repair):
    """Zerlegt Polygone in Dreiecke. Mit repair werden T-Verbindungen aufgeloest (Punkte, die auf fremden
    Kanten liegen, werden in diese Kanten eingefuegt)."""
    grid = None
    if repair:
        cell = 2.0
        grid = {}
        seen = set()
        for p in polys:
            for q in p.v:
                k = (round(q[0], 5), round(q[1], 5), round(q[2], 5))
                if k in seen:
                    continue
                seen.add(k)
                grid.setdefault((int(q[0] // cell), int(q[1] // cell), int(q[2] // cell)), []).append(q)
    tri, cols = [], []
    for p in polys:
        v = p.v
        ci = colidx.setdefault(p.col, len(colidx))
        if grid is not None:
            nv = []
            added = False
            k = len(v)
            for i in range(k):
                a, b = v[i], v[(i + 1) % k]
                nv.append(a)
                dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                L2 = dx * dx + dy * dy + dz * dz
                if L2 < 1e-12:
                    continue
                ins = []
                x0, x1 = sorted((a[0], b[0]))
                y0, y1 = sorted((a[1], b[1]))
                z0, z1 = sorted((a[2], b[2]))
                for gx in range(int((x0 - 1e-4) // cell), int((x1 + 1e-4) // cell) + 1):
                    for gy in range(int((y0 - 1e-4) // cell), int((y1 + 1e-4) // cell) + 1):
                        for gz in range(int((z0 - 1e-4) // cell), int((z1 + 1e-4) // cell) + 1):
                            for q in grid.get((gx, gy, gz), ()):
                                t = ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy + (q[2] - a[2]) * dz) / L2
                                if t <= 1e-6 or t >= 1 - 1e-6:
                                    continue
                                ex, ey, ez = q[0] - a[0] - t * dx, q[1] - a[1] - t * dy, q[2] - a[2] - t * dz
                                if ex * ex + ey * ey + ez * ez < 1e-9:
                                    ins.append((t, q))
                if ins:
                    ins.sort(key=lambda e: e[0])
                    nv.extend(q for _, q in ins)
                    added = True
            if added:
                n = len(nv)
                cx = sum(q[0] for q in nv) / n
                cy = sum(q[1] for q in nv) / n
                cz = sum(q[2] for q in nv) / n
                c = (cx, cy, cz)
                for i in range(n):
                    tri.append((c, nv[i], nv[(i + 1) % n]))
                    cols.append(ci)
                continue
        for i in range(1, len(v) - 1):
            tri.append((v[0], v[i], v[i + 1]))
            cols.append(ci)
    return tri, cols


def _farbkanten(ci):
    """manifold3d vereinfacht nach jedem Schnitt ebene Flaechen und schob dabei bis 0.190.1 die Grenze zwischen zwei Farben um einzelne
    Dreiecke weiter (gemessen bis 5 mm² falsche Farbe neben einem Loch). Hat jede Farbe eine eigene Flaechennummer, bleiben die Kanten
    dazwischen stehen."""
    return {'face_id': _np.ascontiguousarray(ci, dtype=_np.uint32)} if len(ci) and ci.min() != ci.max() else {}


def _to_manifold(polys, colidx, repair=False):
    """CPoly-Liste -> Manifold (Farbindex als 4. Vertex-Eigenschaft). None wenn nicht geschlossen."""
    tri, cols = _tri_soup(polys, colidx, repair)
    if not tri:
        return None
    pos = _np.asarray(tri, dtype=_np.float64).reshape(-1, 3)
    vp = _np.empty((len(pos), 4), dtype=_np.float32)
    vp[:, :3] = pos
    vp[:, 3] = _np.repeat(_np.asarray(cols, dtype=_np.float32), 3)
    tv = _np.arange(len(pos), dtype=_np.uint32).reshape(-1, 3)
    mesh = _mf.Mesh(vert_properties=vp, tri_verts=tv, **_farbkanten(_np.asarray(cols)))
    mesh.merge()
    m = _mf.Manifold(mesh)
    if m.status() != _mf.Error.NoError or m.is_empty() or m.volume() <= 0:
        if not repair and len(polys) <= 6000:     # grosse, rissige Netze lassen sich nicht reparieren
            return _to_manifold(polys, colidx, True)
        return None
    return m


def _from_manifold(m, colors):
    mesh = m.to_mesh()
    vp = _np.asarray(mesh.vert_properties, dtype=_np.float64)
    tv = _np.asarray(mesh.tri_verts)
    if len(tv) == 0:
        return []
    P = vp[tv][:, :, :3]                                   # (M, 3, 3)
    n = _np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = _np.linalg.norm(n, axis=1)
    keep = ln > 1e-12
    n = n / _np.where(keep, ln, 1.0)[:, None]
    if not keep.all():
        # Flaechenlose (kollineare) Dreiecke duerfen nicht wegfallen, sonst ist das Netz offen: sie bekommen die Normale eines
        # Nachbardreiecks (damit sie weder Kanten noch Schattierung stoeren)
        em = {}
        for i in range(len(tv)):
            a, b, c = int(tv[i][0]), int(tv[i][1]), int(tv[i][2])
            for u, v in ((a, b), (b, c), (c, a)):
                em.setdefault((min(u, v), max(u, v)), []).append(i)
        for i in _np.nonzero(~keep)[0]:
            a, b, c = int(tv[i][0]), int(tv[i][1]), int(tv[i][2])
            nb = None
            for u, v in ((a, b), (b, c), (c, a)):
                for j in em.get((min(u, v), max(u, v)), ()):
                    if j != i and keep[j]:
                        nb = j
                        break
                if nb is not None:
                    break
            n[i] = n[nb] if nb is not None else _np.array([0.0, 0.0, 1.0])
        keep = _np.ones(len(tv), dtype=bool)
    w = _np.einsum('ij,ij->i', n, P.mean(axis=1))
    ci = _np.clip(_np.rint(_np.nan_to_num(vp[tv[:, 0], 3])).astype(int), 0, len(colors) - 1)
    out = []
    Pl = P.tolist()
    nl = n.tolist()
    wl = w.tolist()
    for i in _np.nonzero(keep)[0]:
        t = Pl[i]
        out.append(CPoly([tuple(t[0]), tuple(t[1]), tuple(t[2])], colors[ci[i]], tuple(nl[i]), wl[i]))
    return out


def manifold_from_arrays(A, ci, repair=False):
    """Dreiecksfeld A (T, 3, 3) in mm + Farbindex je Dreieck (T,) -> Manifold oder None (nicht geschlossen). Ohne Python-Listen
    (schnell auch fuer Hunderttausende Dreiecke).
    repair=True (nur fuer Rechnungen wie Gruppieren, NICHT fuer Pruefungen "ist das Netz sauber?"): lehnt manifold3d das Netz
    ab, wird es mit repair_mesh geflickt und noch einmal versucht."""
    m = _manifold_plain(A, ci)
    if m is None and repair and HAVE_MANIFOLD and len(A):
        m = manifold_repaired(A, ci)
    return m


def _rows(q):
    """Gleiche Zeilen (n, 3) ganzer Zahlen -> (erstes Vorkommen, Nummer je Zeile)"""
    from . import bigmesh
    return bigmesh.uniq_rows(q)


def _manifold_plain(A, ci):
    if not HAVE_MANIFOLD or len(A) == 0:
        return None
    pos = _np.ascontiguousarray(A, dtype=_np.float64).reshape(-1, 3)
    ci = _np.ascontiguousarray(ci, dtype=_np.int64)
    ein = len(ci) and int(ci.min()) == int(ci.max())
    from . import bigmesh
    if not ein and len(A) >= 1000 and hasattr(bigmesh.R, 'solid_in'):
        # mehrfarbig: gleiche Punkte selbst zusammenlegen, fuenfmal so schnell wie Mesh.merge (0.191.0)
        vp, tv, von, nach = bigmesh.R.solid_in(pos, ci, 1e5)
        m = _mf.Manifold(_mf.Mesh(vert_properties=vp, tri_verts=tv, merge_from_vert=von, merge_to_vert=nach, **_farbkanten(ci)))
        if m.status() == _mf.Error.NoError and not m.is_empty() and m.volume() > 0:
            return m
    if ein:
        # einfarbig: gleiche Punkte per numpy verschmelzen (doppelt so schnell wie Mesh.merge)
        q = _np.ascontiguousarray(_np.round(pos * 1e5).astype(_np.int64))
        first, inv = _rows(q)
        vp = _np.empty((len(first), 4), dtype=_np.float32)
        vp[:, :3] = pos[first]
        vp[:, 3] = float(ci[0])
        mesh = _mf.Mesh(vert_properties=vp, tri_verts=inv.reshape(-1, 3).astype(_np.uint32))
    else:
        vp = _np.empty((len(pos), 4), dtype=_np.float32)
        vp[:, :3] = pos
        vp[:, 3] = _np.repeat(ci.astype(_np.float32), 3)
        tv = _np.arange(len(pos), dtype=_np.uint32).reshape(-1, 3)
        mesh = _mf.Mesh(vert_properties=vp, tri_verts=tv, **_farbkanten(ci))
        mesh.merge()
    m = _mf.Manifold(mesh)
    if m.status() != _mf.Error.NoError or m.is_empty() or m.volume() <= 0:
        return None
    return m


# ---------------------------------------------------------------- Netz flicken (seit 0.112.2)
# manifold3d verlangt ein sauberes Netz: jede Kante muss genau so oft vorwaerts wie rueckwaerts benutzt werden. Schon ein
# einziges verkehrt herum liegendes Dreieck unter 400 000 liess das Gruppieren frueher auf den langsamen BSP-Notweg fallen,
# der bei 60 000 Flaechen abbricht ("Zu viele Flaechen"). Blenders "Exact" rechnet auch mit solchen Netzen weiter; hier wird
# das Netz vorher gezielt geflickt - nur an den Fehlstellen, alles andere bleibt Dreieck fuer Dreieck wie es war.

REPAIRS = []               # Berichte der Reparaturen seit dem letzten Leeren (scene.evaluate_arrays leert, ui zeigt einen Hinweis)


def _edge_balance(T, N):
    """Halbkanten der Dreiecke T (M, 3) -> (Kantenschluessel je Kante, Kante je Halbkante, Richtung je Halbkante (+1/-1),
    Bilanz je Kante = vorwaerts - rueckwaerts). Halbkante h = 3 * Dreieck + Ecke, von T[t, k] nach T[t, k+1]."""
    a = T.ravel()
    b = T[:, [1, 2, 0]].ravel()
    key = _np.minimum(a, b) * N + _np.maximum(a, b)
    s = _np.where(a < b, 1, -1).astype(_np.int64)
    uk, inv = _np.unique(key, return_inverse=True)
    inv = inv.ravel()
    d = _np.bincount(inv, weights=s, minlength=len(uk)).round().astype(_np.int64)
    return uk, inv, s, d


def _simple_loops(path, cols):
    """Geschlossener Weg (Punkte v0..vm-1, Kante i von v_i nach v_i+1 mit Farbe cols[i]) -> Liste einfacher Schleifen."""
    out = []
    seq = path + [path[0]]
    sv, scol, pos = [seq[0]], [], {seq[0]: 0}
    for i in range(1, len(seq)):
        v, c = seq[i], cols[i - 1]
        if v in pos:
            k = pos[v]
            out.append((sv[k:], scol[k:] + [c]))
            for w in sv[k + 1:]:
                pos.pop(w, None)
            del sv[k + 1:]
            del scol[k:]
        else:
            pos[v] = len(sv)
            sv.append(v)
            scol.append(c)
    return out


def repair_mesh(A, ci):
    """Flickt kleine Fehler eines (fast) geschlossenen Dreiecksnetzes, damit manifold3d es annimmt.
    A (T, 3, 3) in mm, ci (T,) Farbindex -> (V (N, 3), Tri (M, 3), Farbindex (M,), Bericht) oder None.
      1. gleiche Punkte verschmelzen (1e-5-Raster wie manifold_from_arrays), Dreiecke mit doppelter Ecke und doppelte
         Dreiecke gleicher Richtung entfallen,
      2. verkehrt herum liegende Dreiecke werden umgedreht, solange das die Kanten-Bilanz verbessert,
      3. was dann noch ungleich ist (Risse, Loecher, T-Stellen), wird mit neuen Dreiecken geschlossen: die ueberzaehligen
         Halbkanten bilden geschlossene Wege (an jedem Punkt gehen gleich viele hinein wie hinaus), jeder Weg bekommt einen
         Faecher (drei Ecken: ein Dreieck). Bestehende Dreiecke werden dabei weder verschoben noch entfernt."""
    A = _np.asarray(A, dtype=_np.float64).reshape(-1, 3, 3)
    ci = _np.asarray(ci, dtype=_np.int64).reshape(-1)
    if len(ci) != len(A):
        ci = _np.full(len(A), int(ci[0]) if len(ci) else 0, dtype=_np.int64)
    fin = _np.isfinite(A).all(axis=(1, 2))
    rep = dict(tris=int(len(A)), nonfinite=int((~fin).sum()))
    A, ci = A[fin], ci[fin]
    if len(A) < 4:
        return None
    pos = A.reshape(-1, 3)
    q = _np.ascontiguousarray(_np.round(pos * 1e5).astype(_np.int64))
    first, inv = _rows(q)
    V = pos[first]
    T = inv.ravel().reshape(-1, 3).astype(_np.int64)
    ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])
    rep['degenerate'] = int((~ok).sum())
    T, tc = T[ok], ci[ok]
    r = _np.argmin(T, axis=1)                                   # gleiche Richtung: auf die kleinste Ecke drehen
    ix = _np.arange(len(T))
    Tc = _np.ascontiguousarray(_np.stack([T[ix, r], T[ix, (r + 1) % 3], T[ix, (r + 2) % 3]], axis=1))
    _u, keep = _np.unique(Tc.view(_np.dtype((_np.void, 24))).ravel(), return_index=True)
    rep['duplicates'] = int(len(T) - len(keep))
    if len(keep) < len(T):
        keep.sort()
        T, tc = T[keep], tc[keep]
    if len(T) < 4:
        return None
    N = len(V)
    uk, inv, s, d = _edge_balance(T, N)
    rep['bad_edges'] = int((d != 0).sum())
    # 2. umgeklappte Dreiecke zurueckdrehen (nur Dreiecke an ungleichen Kanten kommen in Frage)
    flipped = _np.zeros(len(T), dtype=bool)
    for _round in range(4):
        cand = _np.unique(_np.nonzero(d[inv] != 0)[0] // 3)
        if not len(cand) or len(cand) > 300000:
            break
        changed = False
        for t in cand.tolist():
            e = inv[3 * t:3 * t + 3]
            sg = s[3 * t:3 * t + 3]
            dv = d[e]
            nd = dv - 2 * sg
            if int(_np.abs(nd).sum()) < int(_np.abs(dv).sum()):
                d[e] = nd
                s[3 * t:3 * t + 3] = -sg
                flipped[t] = not flipped[t]
                changed = True
        if not changed:
            break
    rep['flipped'] = int(flipped.sum())
    if flipped.any():
        T[flipped] = T[flipped][:, [0, 2, 1]]
    # 3. Rest schliessen: ueberzaehlige Halbkanten -> geschlossene Wege -> Faecher
    bad = _np.nonzero(d != 0)[0]
    rep['loops'] = 0
    rep['patch_tris'] = 0
    if len(bad):
        if int(_np.abs(d[bad]).sum()) > max(20000, len(T) // 10):
            return None                                         # kein kleiner Fehler mehr: nicht raten
        lo, hi = uk[bad] // N, uk[bad] % N
        # Farbe: die eines Dreiecks an dieser Kante
        _u3, hfirst = _np.unique(inv, return_index=True)       # erste Halbkante je Kante
        colb = tc[hfirst[bad] // 3]
        outs = {}
        for u, v, k, c in zip(lo.tolist(), hi.tolist(), d[bad].tolist(), colb.tolist()):
            if k < 0:
                u, v = v, u
            for _i in range(abs(k)):
                outs.setdefault(u, []).append((v, c))
        newV, newT, newC = [], [], []
        nv = N
        for u0 in list(outs.keys()):
            while outs.get(u0):
                path, cols = [u0], []
                v, c = outs[u0].pop()
                cols.append(c)
                guard = 0
                while v != u0:
                    path.append(v)
                    lst = outs.get(v)
                    if not lst or guard > 10 ** 6:
                        return None                             # kann bei ausgeglichenen Punkten nicht vorkommen
                    v, c = lst.pop()
                    cols.append(c)
                    guard += 1
                for loop, lc in _simple_loops(path, cols):
                    rep['loops'] += 1
                    if len(loop) == 3:
                        newT.append((loop[0], loop[2], loop[1]))
                        newC.append(lc[0])
                        continue
                    cen = V[loop].mean(axis=0)
                    newV.append(cen)
                    m_ = len(loop)
                    for i in range(m_):
                        newT.append((loop[(i + 1) % m_], loop[i], nv))
                        newC.append(lc[i])
                    nv += 1
        if newV:
            V = _np.vstack([V, _np.asarray(newV, dtype=_np.float64)])
        if newT:
            T = _np.vstack([T, _np.asarray(newT, dtype=_np.int64)])
            tc = _np.concatenate([tc, _np.asarray(newC, dtype=_np.int64)])
        rep['patch_tris'] = len(newT)
    return V, T, tc, rep


def _manifold_indexed(V, T, tc):
    """Punkte + Dreiecke (Indizes) + Farbindex je Dreieck -> Manifold (Topologie genau wie T, ohne erneutes Verschmelzen)."""
    T = _np.ascontiguousarray(T, dtype=_np.int64)
    tc = _np.asarray(tc, dtype=_np.int64)
    if len(tc) == 0 or int(tc.min()) == int(tc.max()):
        vp = _np.empty((len(V), 4), dtype=_np.float32)
        vp[:, :3] = V
        vp[:, 3] = float(tc[0]) if len(tc) else 0.0
        mesh = _mf.Mesh(vert_properties=vp, tri_verts=T.astype(_np.uint32))
    else:
        # mehrfarbig: je (Punkt, Farbe) ein eigener Punkt mit Farbe; gleiche Lage ueber die Verschmelz-Liste
        cv = T.ravel()
        cc = _np.repeat(tc, 3)
        key = cv * (int(tc.max()) + 1) + cc
        uk, firstc, invc = _np.unique(key, return_index=True, return_inverse=True)
        pv = cv[firstc]                                         # Lage-Punkt je Farb-Punkt
        vp = _np.empty((len(uk), 4), dtype=_np.float32)
        vp[:, :3] = V[pv]
        vp[:, 3] = cc[firstc].astype(_np.float32)
        _u2, rep_ = _np.unique(pv, return_index=True)           # erster Farb-Punkt je Lage-Punkt
        to = _np.empty(len(V), dtype=_np.int64)
        to[pv[rep_]] = rep_
        target = to[pv]
        mv = _np.nonzero(target != _np.arange(len(uk)))[0]
        mesh = _mf.Mesh(vert_properties=vp, tri_verts=invc.ravel().reshape(-1, 3).astype(_np.uint32),
                        merge_from_vert=mv.astype(_np.uint32), merge_to_vert=target[mv].astype(_np.uint32), **_farbkanten(tc))
    return _mf.Manifold(mesh)


def manifold_repaired(A, ci):
    """repair_mesh + Manifold daraus; verkehrt herum (Volumen < 0) wird ganz umgedreht. -> Manifold oder None."""
    try:
        r = repair_mesh(A, ci)
        if r is None:
            return None
        V, T, tc, rep = r
        m = _manifold_indexed(V, T, tc)
        if m.status() == _mf.Error.NoError and not m.is_empty() and m.volume() < 0:
            m = _manifold_indexed(V, T[:, [0, 2, 1]], tc)
            rep['inverted'] = 1
        if m.status() != _mf.Error.NoError or m.is_empty() or m.volume() <= 0:
            return None
        REPAIRS.append(rep)
        del REPAIRS[:-20]
        return m
    except Exception:   # noqa - Reparatur ist nur ein Versuch
        return None


def manifold_to_netz(m):
    """Manifold -> (Punkte (K, 3) float32, Nummern (M, 3) uint32, Farbindex je Dreieck (M,) int) - so, wie manifold es haelt."""
    mesh = m.to_mesh()
    vp, tv = _np.asarray(mesh.vert_properties), _np.asarray(mesh.tri_verts)
    if len(tv) == 0:
        return _np.zeros((0, 3), dtype=_np.float32), _np.zeros((0, 3), dtype=_np.uint32), _np.zeros(0, dtype=_np.int64)
    return _np.ascontiguousarray(vp[:, :3]), tv, _np.rint(vp[tv[:, 0], 3]).astype(_np.int64)


def manifold_to_arrays(m):
    """Manifold -> (Dreiecksfeld (M, 3, 3) float64, Farbindex je Dreieck (M,) int)."""
    V, T, ci = manifold_to_netz(m)
    return V.astype(_np.float64)[T], ci


def array_evaluate(solids, holes):
    """Wie solid_evaluate, aber mit Feldern: solids/holes = [(A (T,3,3), ci (T,)), ...] -> (A, ci) oder None (Fallback)."""
    r = netz_evaluate(solids, holes)
    return None if r is None else (r[0].astype(_np.float64)[r[1]], r[2])


def netz_evaluate(solids, holes):
    """Wie array_evaluate -> (Punkte (K, 3) float32, Nummern (M, 3) uint32, Farbindex je Dreieck) oder None (Fallback)."""
    if not HAVE_MANIFOLD:
        return None
    from . import fleck
    r = fleck.netz(solids, holes)                           # kleines Teil an riesigem Netz: nur die Stelle rechnen (0.191.0)
    return r if r is not None else netz_ganz(solids, holes)


def netz_ganz(solids, holes):
    """netz_evaluate, immer mit den ganzen Koerpern"""
    try:
        ms = []
        for A, ci in solids:
            m = manifold_from_arrays(A, ci, repair=True)
            if m is None:
                return None
            ms.append(m)
        hs = []
        for A, ci in holes:
            m = manifold_from_arrays(A, ci, repair=True)
            if m is None:
                return None
            hs.append(m)
        acc = _mf.Manifold.batch_boolean(ms, _mf.OpType.Add) if len(ms) > 1 else (ms[0] if ms else None)
        if hs:
            cut = _mf.Manifold.batch_boolean(hs, _mf.OpType.Add) if len(hs) > 1 else hs[0]
            acc = cut if acc is None else acc - cut
        if acc is None:
            return None
        return manifold_to_netz(acc)
    except Exception:
        return None


def _to_manifold_repaired(polys, colidx):
    """Wie _to_manifold, bei Fehlern aber mit repair_mesh geflickt (nur fuer Rechnungen, nicht fuer Pruefungen)."""
    m = _to_manifold(polys, colidx)
    if m is not None:
        return m
    tri, cols = _tri_soup(polys, colidx, False)
    if not tri:
        return None
    return manifold_repaired(_np.asarray(tri, dtype=_np.float64).reshape(-1, 3, 3), _np.asarray(cols, dtype=_np.int64))


def solid_evaluate(solids, holes):
    """Vereinigt `solids` (Liste von CPoly-Listen) und zieht `holes` ab. -> CPoly-Liste oder None (Fallback)."""
    if not HAVE_MANIFOLD:
        return None
    try:
        colidx = {}
        first = None
        for s in solids or holes:
            if s:
                first = s[0].col
                break
        if first is None:
            return None
        colidx[first] = 0
        ms = []
        for s in solids:
            m = _to_manifold_repaired(s, colidx)
            if m is None:
                return None
            ms.append(m)
        hs = []
        for h in holes:
            for p in h:
                p.col = first          # Schnittflaechen erhalten die Farbe des ersten Koerpers
            m = _to_manifold_repaired(h, colidx)
            if m is None:
                return None
            hs.append(m)
        acc = _mf.Manifold.batch_boolean(ms, _mf.OpType.Add) if len(ms) > 1 else (ms[0] if ms else None)
        if hs:
            cut = _mf.Manifold.batch_boolean(hs, _mf.OpType.Add) if len(hs) > 1 else hs[0]
            acc = cut if acc is None else acc - cut
        if acc is None or acc.is_empty():
            return [] if acc is not None else None
        colors = [None] * len(colidx)
        for c, i in colidx.items():
            colors[i] = c
        return _from_manifold(acc, colors)
    except Exception:
        return None
