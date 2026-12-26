# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung (Fillet) fuer beliebige geschlossene Polygonnetze.

Scharfe Kanten werden ueber die Schnittgeraden benachbarter Ebenen gefunden (robust gegen
T-Verbindungen aus CSG). Konvexe Kanten werden mit einem Zylinder-Schneidkoerper abgezogen,
konkave Kanten mit einem Fuellkoerper aufgefuellt (BSP-CSG, lokal begrenzt).
"""
import math

import numpy as np

from . import csg
from .gen import triangulate, _area2


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sc(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


MAX_DEG = 172.0


SPLITTER = 0.005         # mm: so schmal ist eine Flaeche nur als Rest einer Schnittrechnung - ihre Richtung ist Zufall


def _tiefe(e):
    """Wie weit reicht das Vieleck von seiner Kante aus nach innen? (mm)"""
    u, q = e[4], e[6]
    o = _dot(q, u)
    return max(_dot(p, u) for p in e[8]) - o


def _schluessel_zusammen(lines):
    """Dieselbe Kante zweier Flaechen kann durch Rechenrauschen unter zwei Schluesseln liegen, wenn ein Wert genau auf der Rundungsgrenze
    sitzt: dann faende sie ihren Partner nicht und waere nicht anklickbar. Solche Eintraege zusammenlegen."""
    keys = list(lines)
    if not keys:
        return
    X = np.asarray([tuple(e[5]) + tuple(e[6]) for e in (lines[k][0] for k in keys)], dtype=np.float64) * np.array([1e3] * 3 + [1e2] * 3)
    rand = np.abs(np.abs(X - np.floor(X)) - 0.5) < 2e-3
    for i in np.flatnonzero(rand.any(1)).tolist():
        k = keys[i]
        if k not in lines:
            continue
        z = np.flatnonzero(rand[i]).tolist()
        for m in range(1, 2 ** len(z)):
            a = list(k)
            for b, c in enumerate(z):
                if m >> b & 1:                              # die andere Seite der Rundungsgrenze
                    u, o = math.floor(X[i, c]), math.floor(X[i, c]) + 1
                    s, nk = (1e3, 3) if c < 3 else (1e2, 2)
                    a[c] = type(k[c])(round((o if abs(float(k[c]) * s - u) < 0.5 else u) / s, nk) + 0.0)
            a = tuple(a)
            if a != k and a in lines:
                lines[a] += lines.pop(k)
                break


def find_sharp_edges(polys, min_deg=22.0, max_deg=None):
    """Scharfe Kanten zwischen ebenen Vielecken. Splitterflaechen (seit 0.168.0) bestimmen weder, ob eine Kante vorspringt, noch
    ergeben sie eigene Kanten, wo an derselben Stelle zwei ordentliche Flaechen zusammenstossen."""
    lines = {}
    for p in polys:
        n, v = p.n, p.v
        k = len(v)
        pk = (round(n[0], 3), round(n[1], 3), round(n[2], 3), round(p.w, 2))
        for i in range(k):
            a, b = v[i], v[(i + 1) % k]
            dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            L = math.sqrt(dx * dx + dy * dy + dz * dz)
            if L < 1e-6:
                continue
            d = (dx / L, dy / L, dz / L)
            u = _cross(n, d)  # zeigt von der Kante ins Polygon hinein
            s = 1.0
            for c in d:
                if abs(c) > 1e-6:
                    if c < 0:
                        s = -1.0
                    break
            dc = (d[0] * s, d[1] * s, d[2] * s)
            ta, tb = _dot(a, dc), _dot(b, dc)
            q = (a[0] - dc[0] * ta, a[1] - dc[1] * ta, a[2] - dc[2] * ta)
            key = (round(dc[0], 3) + 0.0, round(dc[1], 3) + 0.0, round(dc[2], 3) + 0.0,
                   round(q[0], 2) + 0.0, round(q[1], 2) + 0.0, round(q[2], 2) + 0.0)
            lines.setdefault(key, []).append((min(ta, tb), max(ta, tb), pk, n, u, dc, q, p.col, v))
    _schluessel_zusammen(lines)
    cos_min = math.cos(math.radians(min_deg))
    cos_max = math.cos(math.radians(max_deg if max_deg is not None else MAX_DEG))
    edges = []
    for ents in lines.values():
        planes = {}
        dicke, duenn = [], []
        for e in ents:
            planes.setdefault(e[2], []).append(e)
        if len(planes) < 2:
            continue
        pks = list(planes)
        for i in range(len(pks)):
            for j in range(i + 1, len(pks)):
                A, B = planes[pks[i]], planes[pks[j]]
                n1, n2 = A[0][3], B[0][3]
                ca = _dot(n1, n2)
                if ca > cos_min + 1e-6 or ca < cos_max - 1e-6:     # Toleranz: Kanten genau auf der Schwelle (z.B. 90 Grad) nicht zufaellig auslassen
                    continue
                # Aussen oder innen entscheidet sich an jedem Stueck fuer sich: auf derselben Geraden kann die Flaeche an einer Stelle
                # auf der einen, daneben auf der anderen Seite liegen (Balken und Stamm eines T, E, F oder H) (seit 0.170.1)
                segs = {True: [], False: []}
                for ea in A:
                    for eb in B:
                        t0, t1 = max(ea[0], eb[0]), min(ea[1], eb[1])
                        if t1 - t0 > 1e-4:
                            segs[_dot(n1, eb[4]) < 0].append((t0, t1, ea, eb))
                dc, q = A[0][5], A[0][6]
                zuege = []
                for conv, sg in segs.items():
                    sg.sort(key=lambda x: x[:2])
                    zug = []
                    for t0, t1, ea, eb in sg:
                        if zug and t0 <= zug[-1][1] + 1e-4:
                            zug[-1][1] = max(zug[-1][1], t1)
                            zug[-1][2].append(ea)
                            zug[-1][3].append(eb)
                        else:
                            zug.append([t0, t1, [ea], [eb]])
                    for t0, t1, ga, gb in zug:
                        ea, eb = (max(X, key=_tiefe) if len(X) > 1 else X[0] for X in (ga, gb))
                        zuege.append((t0, t1, ea, eb, conv))
                if segs[True] and segs[False]:              # dieselbe Stelle zweimal (Splitter auf der falschen Seite): die tiefere Flaeche gilt
                    tf = [min(_tiefe(z[2]), _tiefe(z[3])) for z in zuege]
                    zuege = [z for a, z in enumerate(zuege) if not any(
                        y[4] != z[4] and tf[b] > tf[a] and min(y[1], z[1]) - max(y[0], z[0]) > 0.5 * (z[1] - z[0]) for b, y in enumerate(zuege))]
                    zuege.sort(key=lambda z: z[:2])
                for t0, t1, ea, eb, conv in zuege:
                    if t1 - t0 < 0.02:
                        continue
                    ziel = duenn if len(planes) > 2 and min(_tiefe(ea), _tiefe(eb)) < SPLITTER else dicke
                    ziel.append(dict(
                        C0=_add(q, _sc(dc, t0)), C1=_add(q, _sc(dc, t1)), dc=dc,
                        n1=n1, n2=n2, u1=ea[4], u2=eb[4], phi=math.acos(max(-1.0, min(1.0, ca))),
                        convex=conv, col=A[0][7]))
        edges += dicke
        for e in duenn:                                     # Splitter: nur, wo keine ordentliche Kante liegt
            dc = e['dc']
            t0, t1 = _dot(e['C0'], dc), _dot(e['C1'], dc)
            da = sum(max(0.0, min(t1, _dot(g['C1'], dc)) - max(t0, _dot(g['C0'], dc))) for g in dicke)
            if da < 0.5 * (t1 - t0):
                edges.append(e)
    if EDGE_FILTER is not None:
        edges = [e for e in edges if EDGE_FILTER(e)]       # parametrisch importiert: nur echte Kanten (Flaechengrenzen)
    return edges


EDGE_FILTER = None      # Funktion(kante) -> bool; gesetzt waehrend der Rundung eines parametrisch importierten Netzes


def _section(e, r, steps=8):
    n1, n2, u1, u2, phi = e['n1'], e['n2'], e['u1'], e['u2'], e['phi']
    dist = r * math.tan(phi / 2)
    N = max(2, int(round(steps * phi / (math.pi / 2))))
    delta = max(0.4, 0.35 * dist)
    sp = math.sin(phi)

    def vec(s):
        a, b = math.sin((1 - s) * phi) / sp, math.sin(s * phi) / sp
        return (n1[0] * a + n2[0] * b, n1[1] * a + n2[1] * b, n1[2] * a + n2[2] * b)

    T1, T2 = _sc(u1, dist), _sc(u2, dist)
    if e['convex']:
        O = _add(T1, _sc(n1, -r))
        arc = [_add(O, _sc(vec(k / N), r)) for k in range(N + 1)]
        outer = [_add(T2, _sc(n2, delta)), _sc(_add(n1, n2), delta), _add(T1, _sc(n1, delta))]
    else:
        O = _add(T1, _sc(n1, r))
        arc = [_add(O, _sc(vec(k / N), -r)) for k in range(N + 1)]
        outer = [_add(T2, _sc(n2, -delta)), _sc(_add(n1, n2), -delta), _add(T1, _sc(n1, -delta))]
    return arc + outer, dist, N


def _prism(e, rel, ext, col, ext1=None):
    dc = e['dc']
    # exakt orthonormale Basis senkrecht zur Kante (Flaechennormalen sind bei gewendelten/gekruemmten
    # Netzen nie ganz exakt senkrecht)
    b1 = e['n1']
    b1 = _unit(_add(b1, _sc(dc, -_dot(b1, dc))))
    b2 = _cross(dc, b1)
    pts2 = [(_dot(p, b1), _dot(p, b2)) for p in rel]
    if _area2(pts2) < 0:
        pts2 = pts2[::-1]
    # alle Punkte aus derselben Basis rekonstruieren -> Deckel und Seitenwaende passen exakt aufeinander
    ring = [_add(_sc(b1, x), _sc(b2, y)) for x, y in pts2]
    S0 = _add(e['C0'], _sc(dc, -ext))
    E0 = _add(e['C1'], _sc(dc, ext if ext1 is None else ext1))
    polys = []
    for tri in triangulate(pts2):
        r3 = [_add(_sc(b1, x), _sc(b2, y)) for x, y in tri]
        polys.append([_add(E0, p) for p in r3])
        polys.append([_add(S0, p) for p in r3][::-1])
    m = len(ring)
    for i in range(m):
        j = (i + 1) % m
        polys.append([_add(S0, ring[i]), _add(S0, ring[j]), _add(E0, ring[j]), _add(E0, ring[i])])
    return [p for p in (csg.make_poly(v, col) for v in polys) if p]


class PolySet:
    """Polygonmenge mit Raster-Index: schnelle Suche nach Polygonen in der Naehe eines Koerpers."""

    def __init__(self, polys, cell):
        self.cell = max(cell, 0.25)
        self.items = {}
        self.grid = {}
        self.big = set()
        self._n = 0
        self.add_many(polys)

    def _span(self, mn, mx):
        c = self.cell
        return (int(math.floor(mn[0] / c)), int(math.floor(mx[0] / c)),
                int(math.floor(mn[1] / c)), int(math.floor(mx[1] / c)),
                int(math.floor(mn[2] / c)), int(math.floor(mx[2] / c)))

    def add_many(self, polys):
        for p in polys:
            xs = [v[0] for v in p.v]
            ys = [v[1] for v in p.v]
            zs = [v[2] for v in p.v]
            mn, mx = (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))
            self._n += 1
            k = self._n
            sp = self._span(mn, mx)
            ncell = (sp[1] - sp[0] + 1) * (sp[3] - sp[2] + 1) * (sp[5] - sp[4] + 1)
            if ncell > 300:
                self.items[k] = (p, mn, mx, None)
                self.big.add(k)
                continue
            keys = [(i, j, l) for i in range(sp[0], sp[1] + 1) for j in range(sp[2], sp[3] + 1)
                    for l in range(sp[4], sp[5] + 1)]
            self.items[k] = (p, mn, mx, keys)
            for key in keys:
                self.grid.setdefault(key, set()).add(k)

    def near(self, mn, mx):
        sp = self._span(mn, mx)
        ids = set(self.big)
        ncell = (sp[1] - sp[0] + 1) * (sp[3] - sp[2] + 1) * (sp[5] - sp[4] + 1)
        if ncell > 20000:
            ids = set(self.items)
        else:
            for i in range(sp[0], sp[1] + 1):
                for j in range(sp[2], sp[3] + 1):
                    for l in range(sp[4], sp[5] + 1):
                        c = self.grid.get((i, j, l))
                        if c:
                            ids |= c
        e = 1e-3
        out = []
        for k in ids:
            p, a, b, _ = self.items[k]
            if (b[0] < mn[0] - e or a[0] > mx[0] + e or b[1] < mn[1] - e or a[1] > mx[1] + e
                    or b[2] < mn[2] - e or a[2] > mx[2] + e):
                continue
            out.append(k)
        return out

    def take(self, ids):
        polys = []
        for k in ids:
            p, a, b, keys = self.items.pop(k)
            polys.append(p)
            if keys is None:
                self.big.discard(k)
            else:
                for key in keys:
                    g = self.grid.get(key)
                    if g is not None:
                        g.discard(k)
        return polys

    def all(self):
        return [v[0] for v in self.items.values()]


def _local_set(S, B, op):
    mn, mx = csg.bbox(B)
    ids = S.near(mn, mx)
    if not ids:
        if op == 'union':
            S.add_many(B)
        return
    near = S.take(ids)
    S.add_many(csg.subtract(near, B) if op == 'sub' else csg.union(near, B))


def _local(A, B, op):
    mn, mx = csg.bbox(B)
    e = 1e-3
    near, far = [], []
    for p in A:
        vs = p.v
        if (max(v[0] for v in vs) < mn[0] - e or min(v[0] for v in vs) > mx[0] + e or
                max(v[1] for v in vs) < mn[1] - e or min(v[1] for v in vs) > mx[1] + e or
                max(v[2] for v in vs) < mn[2] - e or min(v[2] for v in vs) > mx[2] + e):
            far.append(p)
        else:
            near.append(p)
    if not near:
        return A + B if op == 'union' else A
    res = csg.subtract(near, B) if op == 'sub' else csg.union(near, B)
    return far + res


CSG_STEPS = 16


def _unit(v):
    l = math.sqrt(_dot(v, v)) or 1.0
    return (v[0] / l, v[1] / l, v[2] / l)


def _match_arc(p, arcs):
    n = p.n
    for a in arcs:
        dc = a['dc']
        if abs(n[0] * dc[0] + n[1] * dc[1] + n[2] * dc[2]) > 1e-4:
            continue
        al = math.atan2(_dot(n, a['w']), _dot(n, a['n1']))
        if al < -0.03 or al > a['phi'] + 0.03:
            continue
        D = a['phi'] / a['N']
        kf = al / D - 0.5
        k = int(round(kf))
        if abs(kf - k) > 0.06 or k < 0 or k >= a['N']:
            continue
        O = a['O']
        exp = a['sigma'] * a['r'] * math.cos(D / 2)
        tol = 2e-3 * a['r'] + 2e-4
        if all(abs(n[0] * (v[0] - O[0]) + n[1] * (v[1] - O[1]) + n[2] * (v[2] - O[2]) - exp) < tol
               for v in p.v):
            return a, k
    return None


def _refine_poly(p, a, k, M):
    D = a['phi'] / a['N']
    O, dc, n1, w, r = a['O'], a['dc'], a['n1'], a['w'], a['r']
    pieces = [p]
    for j in range(1, M):
        al = (k + j / M) * D
        m = _add(_sc(n1, -math.sin(al)), _sc(w, math.cos(al)))
        wd = _dot(m, O)
        new = []
        for q in pieces:
            fr, bk = [], []
            csg._split(m, wd, q, fr, bk, fr, bk)
            new.extend(fr)
            new.extend(bk)
        pieces = new
    out = []
    for q in pieces:
        vs = []
        for v in q.v:
            d = (v[0] - O[0], v[1] - O[1], v[2] - O[2])
            ax = _dot(d, dc)
            perp = (d[0] - dc[0] * ax, d[1] - dc[1] * ax, d[2] - dc[2] * ax)
            rho = math.sqrt(_dot(perp, perp))
            if rho > 1e-9:
                f = r / rho
                perp = (perp[0] * f, perp[1] * f, perp[2] * f)
            vs.append((O[0] + dc[0] * ax + perp[0], O[1] + dc[1] * ax + perp[1],
                       O[2] + dc[2] * ax + perp[2]))
        out.append(csg.CPoly(vs, q.col, q.n, q.w))
    return out


def _refine(polys, arcs, steps, steps_csg):
    if not arcs:
        return polys
    out = []
    for p in polys:
        m = _match_arc(p, arcs)
        if m is None:
            out.append(p)
            continue
        M = max(1, int(round(steps / float(m[0].get('csg', steps_csg)))))
        if M <= 1:
            out.append(p)
        else:
            out.extend(_refine_poly(p, m[0], m[1], M))
    return out


def _find_corners(edges):
    """Ecken, an denen genau 3 Kanten gleicher Art (konvex/konkav) mit 3 Flaechen zusammenlaufen."""
    vm = {}
    for e in edges:
        for P, away in ((e['C0'], e['dc']), (e['C1'], _sc(e['dc'], -1.0))):
            key = (round(P[0], 2) + 0.0, round(P[1], 2) + 0.0, round(P[2], 2) + 0.0)
            vm.setdefault(key, []).append((P, away, e))
    out = []
    for lst in vm.values():
        if len(lst) != 3:
            continue
        convex = lst[0][2]['convex']
        if any(l[2]['convex'] != convex for l in lst):
            continue
        ns = []
        for _, _, e in lst:
            for n in (e['n1'], e['n2']):
                if not any(_dot(n, m) > 0.999 for m in ns):
                    ns.append(n)
        if len(ns) != 3:
            continue
        ds = [_unit(l[1]) for l in lst]
        out.append(dict(V=lst[0][0], ns=ns, ds=ds, convex=convex,
                        lens=[math.dist(l[2]['C0'], l[2]['C1']) for l in lst],
                        r=min(l[2].get('r', 1e18) for l in lst)))
    return out


def _corner_body(cn, r, K, col):
    """Schnittkoerper fuer eine Kugel-Ecke (Bereich zwischen Kugel und Ecke)."""
    ns, ds, V = cn['ns'], cn['ds'], cn['V']
    n1, n2, n3 = ns
    det = _dot(n1, _cross(n2, n3))
    if abs(det) < 0.15:
        return None
    b = -r if cn['convex'] else r
    X = _sc(_add(_add(_sc(_cross(n2, n3), b), _sc(_cross(n3, n1), b)), _sc(_cross(n1, n2), b)), 1.0 / det)
    c = _add(V, X)
    for d, L in zip(ds, cn['lens']):
        sk = _dot(d, _add(c, _sc(V, -1.0)))
        if sk < -1e-6 or L < sk + 1e-4:
            return None
    W = []
    for m in range(3):
        i, j = [q for q in range(3) if q != m]
        ray = _unit(_cross(ds[i], ds[j]))
        if _dot(ray, ds[m]) > 0:
            ray = _sc(ray, -1.0)
        if _dot(ray, ds[m]) > -1e-6:
            return None
        W.append(ray)
    dv = math.sqrt(_dot(X, X))
    Rout = 1.3 * dv + 0.3 * r
    dirs = {}
    for a in range(K + 1):
        for bb in range(K + 1 - a):
            v = _add(_add(_sc(W[0], a), _sc(W[1], bb)), _sc(W[2], K - a - bb))
            dirs[(a, bb)] = _unit(v)
    tris = []
    for a in range(K):
        for bb in range(K - a):
            tris.append(((a, bb), (a + 1, bb), (a, bb + 1)))
            if a + bb < K - 1:
                tris.append(((a + 1, bb), (a + 1, bb + 1), (a, bb + 1)))
    fixed = []
    for t in tris:
        p0, p1, p2 = (dirs[k] for k in t)
        nrm = _cross(_add(p1, _sc(p0, -1.0)), _add(p2, _sc(p0, -1.0)))
        cen = _add(_add(p0, p1), p2)
        fixed.append(t if _dot(nrm, cen) > 0 else (t[0], t[2], t[1]))

    def pt(k, rad):
        return _add(c, _sc(dirs[k], rad))

    polys = []
    edge_count = {}
    for t in fixed:
        polys.append([pt(t[0], Rout), pt(t[1], Rout), pt(t[2], Rout)])
        polys.append([pt(t[2], r), pt(t[1], r), pt(t[0], r)])
        for u, v in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            key = (min(u, v), max(u, v))
            edge_count.setdefault(key, []).append((u, v))
    for lst in edge_count.values():
        if len(lst) == 1:
            u, v = lst[0]
            polys.append([pt(v, Rout), pt(u, Rout), pt(u, r), pt(v, r)])
    vol = 0.0
    for poly in polys:
        a0 = poly[0]
        for i in range(1, len(poly) - 1):
            vol += _dot(a0, _cross(poly[i], poly[i + 1]))
    if vol < 0:
        polys = [pl[::-1] for pl in polys]
    cps = [q for q in (csg.make_poly(pl, col) for pl in polys) if q]
    return cps, dict(c=c, r=r, K=K, convex=cn['convex'], ds=ds)


def _concave_corner_ops(cn, r, col):
    """Rechtwinklige konkave Ecke: (Block, Kugel, Kugeldaten). Block vereinigen, dann Kugel abziehen."""
    ns = cn['ns']
    for i in range(3):
        for j in range(i + 1, 3):
            if abs(_dot(ns[i], ns[j])) > 0.02:
                return None
    V = cn['V']
    delta = 0.3 * r
    c = V
    for n in ns:
        c = _add(c, _sc(n, r))
    pts = {}
    for i, a in enumerate((-delta, r)):
        for j, b in enumerate((-delta, r)):
            for k, cc in enumerate((-delta, r)):
                pts[(i, j, k)] = _add(_add(_add(V, _sc(ns[0], a)), _sc(ns[1], b)), _sc(ns[2], cc))
    quads = [((0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)), ((1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0)),
             ((0, 0, 0), (0, 0, 1), (1, 0, 1), (1, 0, 0)), ((0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)),
             ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), ((0, 0, 1), (0, 1, 1), (1, 1, 1), (1, 0, 1))]
    polys = [[pts[k] for k in q] for q in quads]
    vol = 0.0
    for poly in polys:
        a0 = poly[0]
        for i in range(1, len(poly) - 1):
            vol += _dot(a0, _cross(poly[i], poly[i + 1]))
    if vol < 0:
        polys = [pl[::-1] for pl in polys]
    block = [q for q in (csg.make_poly(pl, col) for pl in polys) if q]
    from .geom import mesh_sphere
    ball = []
    for verts, _ in [(v, None) for v in mesh_sphere(24)]:
        pl = [(c[0] + 2 * r * x, c[1] + 2 * r * y, c[2] + 2 * r * z) for (x, y, z) in verts]
        q = csg.make_poly(pl, col)
        if q:
            ball.append(q)
    return block, ball, dict(c=c, r=r, K=12, convex=False, ds=cn['ds'])


def _match_sphere(p, spheres):
    for sp in spheres:
        c, r = sp['c'], sp['r']
        lo = r * math.cos(1.5 * (math.pi / 2) / sp['K'])
        ok = True
        for v in p.v:
            dd = math.sqrt((v[0] - c[0]) ** 2 + (v[1] - c[1]) ** 2 + (v[2] - c[2]) ** 2)
            if dd < lo - 1e-3 * r or dd > r * 1.002:
                ok = False
                break
        if not ok:
            continue
        cen = (sum(v[0] for v in p.v) / len(p.v) - c[0], sum(v[1] for v in p.v) / len(p.v) - c[1],
               sum(v[2] for v in p.v) / len(p.v) - c[2])
        ln = math.sqrt(_dot(cen, cen)) or 1.0
        if abs(_dot(p.n, cen)) / ln < 0.9:
            continue
        if all(_dot(_add(v, _sc(c, -1.0)), d) <= 1e-3 * r for v in p.v for d in sp['ds']):
            return sp
    return None


def _refine_sphere_poly(p, sp, M):
    c, r = sp['c'], sp['r']
    out = []
    v0 = p.v[0]
    for i in range(1, len(p.v) - 1):
        A, B, C = v0, p.v[i], p.v[i + 1]

        def P(a, b):
            w0, w1, w2 = (M - a - b) / float(M), a / float(M), b / float(M)
            q = (A[0] * w0 + B[0] * w1 + C[0] * w2, A[1] * w0 + B[1] * w1 + C[1] * w2,
                 A[2] * w0 + B[2] * w1 + C[2] * w2)
            d = (q[0] - c[0], q[1] - c[1], q[2] - c[2])
            ln = math.sqrt(_dot(d, d)) or 1.0
            return (c[0] + d[0] * r / ln, c[1] + d[1] * r / ln, c[2] + d[2] * r / ln)

        for a in range(M):
            for b in range(M - a):
                out.append(csg.CPoly([P(a, b), P(a + 1, b), P(a, b + 1)], p.col, p.n, p.w))
                if a + b < M - 1:
                    out.append(csg.CPoly([P(a + 1, b), P(a + 1, b + 1), P(a, b + 1)], p.col, p.n, p.w))
    return out


def _vkey(P):
    return (round(P[0], 2) + 0.0, round(P[1], 2) + 0.0, round(P[2], 2) + 0.0)


def _axis_point(e, r, V):
    """Punkt auf der Zylinderachse der Kante e auf Hoehe der Ecke V."""
    dist = r * math.tan(e['phi'] / 2)
    sg = 1.0 if e['convex'] else -1.0
    return _add(_add(V, _sc(e['u1'], dist)), _sc(e['n1'], -r * sg))


def _line_mid(p1, d1, p2, d2):
    """Mittelpunkt der kuerzesten Verbindung zweier Geraden (Schnittpunkt der Achsen)."""
    w0 = _add(p1, _sc(p2, -1.0))
    a, b, c = _dot(d1, d1), _dot(d1, d2), _dot(d2, d2)
    d, e = _dot(d1, w0), _dot(d2, w0)
    den = a * c - b * b
    if abs(den) < 1e-9:
        return p1
    s_ = (b * e - c * d) / den
    t_ = (a * e - b * d) / den
    q1 = _add(p1, _sc(d1, s_))
    q2 = _add(p2, _sc(d2, t_))
    return _sc(_add(q1, q2), 0.5)


def _halfspace_body(Q, d, size):
    """Grosser Quader, der den Halbraum {(p-Q).d >= 0} ausreichend abdeckt."""
    d = _unit(d)
    helper = (1.0, 0.0, 0.0) if abs(d[0]) < 0.9 else (0.0, 1.0, 0.0)
    b1 = _unit(_cross(d, helper))
    b2 = _cross(d, b1)
    pts = {}
    for i, z in enumerate((0.0, size)):
        for j, x in enumerate((-size, size)):
            for k, y in enumerate((-size, size)):
                pts[(i, j, k)] = _add(_add(_add(Q, _sc(d, z)), _sc(b1, x)), _sc(b2, y))
    quads = [((0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 0, 1)), ((1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0)),
             ((0, 0, 0), (0, 0, 1), (1, 0, 1), (1, 0, 0)), ((0, 1, 0), (1, 1, 0), (1, 1, 1), (0, 1, 1)),
             ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), ((0, 0, 1), (0, 1, 1), (1, 1, 1), (1, 0, 1))]
    polys = [[pts[k] for k in q] for q in quads]
    vol = 0.0
    for poly in polys:
        a0 = poly[0]
        for i in range(1, len(poly) - 1):
            vol += _dot(a0, _cross(poly[i], poly[i + 1]))
    if vol < 0:
        polys = [pl[::-1] for pl in polys]
    return [q for q in (csg.make_poly(pl, None) for pl in polys) if q]


def _shares_face(e1, e2):
    return any(_dot(n, m) > 0.999 for n in (e1['n1'], e1['n2']) for m in (e2['n1'], e2['n2']))


import os as _os
DEBUG_STOP = None
DBG = _os.environ.get('HC_DBG', '')
CORNER_CSG = 8
CORNER_MAX = 48


def _seg_dist(p1, q1, p2, q2):
    """Kuerzester Abstand zweier Strecken im Raum."""
    d1, d2 = _add(q1, _sc(p1, -1.0)), _add(q2, _sc(p2, -1.0))
    r_ = _add(p1, _sc(p2, -1.0))
    a, e, f = _dot(d1, d1), _dot(d2, d2), _dot(d2, r_)
    c = _dot(d1, r_)
    b = _dot(d1, d2)
    den = a * e - b * b
    s_ = min(1.0, max(0.0, (b * f - c * e) / den)) if den > 1e-12 else 0.0
    t_ = (b * s_ + f) / e if e > 1e-12 else 0.0
    if t_ < 0.0:
        t_ = 0.0
        s_ = min(1.0, max(0.0, -c / a)) if a > 1e-12 else 0.0
    elif t_ > 1.0:
        t_ = 1.0
        s_ = min(1.0, max(0.0, (b - c) / a)) if a > 1e-12 else 0.0
    c1 = _add(p1, _sc(d1, s_))
    c2 = _add(p2, _sc(d2, t_))
    return math.dist(c1, c2)


def edge_locals(edges, min_gap=0.02):
    """Je Kante: kleinster Abstand zu nicht verbundenen scharfen Kanten (None = kein Nachbar).
    Kanten, die nur eine facettierte Kurve bilden (kleine Knicke), zaehlen als verbunden."""
    n = len(edges)
    if n > 1500 or n < 2:
        return [None] * n
    vm = {}
    for i, e in enumerate(edges):
        for Pt, away in ((e['C0'], e['dc']), (e['C1'], _sc(e['dc'], -1.0))):
            vm.setdefault(_vkey(Pt), []).append((i, away))
    adj = [set() for _ in range(n)]
    share = [set() for _ in range(n)]
    for lst in vm.values():
        for x in range(len(lst)):
            for y in range(x + 1, len(lst)):
                i, ai = lst[x]
                j, aj = lst[y]
                share[i].add(j)
                share[j].add(i)
                if _dot(ai, aj) < -0.82 or _dot(ai, aj) > 0.34:   # Kurvenfacette oder spitze Ecke (Spitze)
                    adj[i].add(j)
                    adj[j].add(i)
    near = []
    for i in range(n):
        seen = {i}
        frontier = {i}
        for _ in range(3):
            frontier = {k for f in frontier for k in adj[f]} - seen
            seen |= frontier
        near.append(seen | share[i])
    bbs = []
    for e in edges:
        a, b = e['C0'], e['C1']
        bbs.append((min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]),
                    max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2])))
    local = [None] * n                      # kleinster Abstand je Kante
    for i in range(n):
        bi = bbs[i]
        for j in range(i + 1, n):
            if j in near[i]:
                continue
            bj = bbs[j]
            lim_ = max(local[i] if local[i] is not None else 1e18, local[j] if local[j] is not None else 1e18)
            if lim_ < 1e17:
                gap = max(bj[0] - bi[3], bi[0] - bj[3], bj[1] - bi[4], bi[1] - bj[4],
                          bj[2] - bi[5], bi[2] - bj[5])
                if gap >= lim_:
                    continue
            ei, ej = edges[i], edges[j]
            d = _seg_dist(ei['C0'], ei['C1'], ej['C0'], ej['C1'])
            if d < min_gap:
                continue
            if local[i] is None or d < local[i]:
                local[i] = d
            if local[j] is None or d < local[j]:
                local[j] = d
    return local


def feature_limit(edges, factor=0.45, min_gap=0.02):
    """Groesster sinnvoller Einheitsradius (kleinster Kantenabstand * factor)."""
    loc = [v for v in edge_locals(edges, min_gap) if v is not None]
    return factor * min(loc) if loc else None


MAX_EDGES = 450
def _drop_debris(polys, r, void_lim=0.0):
    """Entfernt winzige lose Splitter (Reste der Schnittkoerper), die keine echten Teile sind."""
    if len(polys) < 100:
        return polys
    par = {}

    def find(x):
        while par.setdefault(x, x) != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    def key(v):
        return (round(v[0], 3), round(v[1], 3), round(v[2], 3))
    keys = []
    for p in polys:
        ks = [key(v) for v in p.v]
        keys.append(ks[0])
        r0 = find(ks[0])
        for k in ks[1:]:
            rk = find(k)
            if rk != r0:
                par[rk] = r0
    comp = {}
    for i, p in enumerate(polys):
        comp.setdefault(find(keys[i]), []).append(i)
    if len(comp) < 2:
        return polys
    drop = set()
    lim = 0.5 * r ** 3
    for ids in comp.values():
        if len(ids) > 300 and void_lim <= 0:
            continue
        v = 0.0
        for i in ids:
            vs = polys[i].v
            a0 = vs[0]
            for j in range(1, len(vs) - 1):
                b, c = vs[j], vs[j + 1]
                v += (a0[0] * (b[1] * c[2] - b[2] * c[1]) - a0[1] * (b[0] * c[2] - b[2] * c[0])
                      + a0[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        if (len(ids) <= 300 and abs(v) < lim) or (v < 0 and abs(v) < void_lim):
            drop.update(ids)      # winziger Splitter bzw. winziger Hohlraum im Inneren
    if not drop or len(drop) > 0.1 * len(polys):
        return polys
    return [p for i, p in enumerate(polys) if i not in drop]


def clean_slivers(polys):
    """Flaechenlose Splitter der Booleschen Operationen (erscheinen als dunkle Linien entlang der Rundungen) entfernen: nahe Punkte
    verschmelzen, zu Linien zusammengefallene Dreiecke in die Nachbarflaeche einfuegen (wie roundfeat._clean_tris), Farben bleiben.
    Erste Toleranz, die ein geschlossenes Netz ergibt (Pruefung verschoben, float32); sonst unveraendert."""
    from .roundfeat import _clean_tris  # noqa: F401  (gleiches Verfahren)
    from .bevel2 import _fix_slivers
    from scipy.spatial import cKDTree
    idx, V, faces, cols, fn = {}, [], [], [], []
    for p in polys:
        f = []
        for q in p.v:
            k = (round(q[0], 7), round(q[1], 7), round(q[2], 7))
            i = idx.get(k)
            if i is None:
                i = idx[k] = len(V)
                V.append(q)
            f.append(i)
        faces.append(f)
        cols.append(p.col)
        fn.append(p.n)
    V = np.asarray(V, dtype=np.float64)
    if not len(V):
        return polys
    off = np.array([123.4, -77.7, 55.5])
    tree_pairs = cKDTree(V)
    for eps, k in ((1e-4, 1), (2e-4, 1), (5e-5, 2), (4e-4, 1), (1e-3, 1)):
        rep = np.arange(len(V))
        for a, b in tree_pairs.query_pairs(eps, output_type='ndarray').tolist():
            ra, rb = a, b
            while rep[ra] != ra:
                ra = rep[ra]
            while rep[rb] != rb:
                rb = rep[rb]
            if ra != rb:
                rep[max(ra, rb)] = min(ra, rb)
        for i in range(len(rep)):
            r_ = i
            while rep[r_] != r_:
                r_ = rep[r_]
            rep[i] = r_
        F2, C2, N2 = [], [], []
        for f, c, n in zip(faces, cols, fn):
            g = []
            for x in f:
                x = int(rep[x])
                if not g or g[-1] != x:
                    g.append(x)
            if len(g) > 1 and g[0] == g[-1]:
                g.pop()
            if len(g) >= 3 and len(set(g)) == len(g):
                F2.append(g)
                C2.append(c)
                N2.append(n)
        try:
            F2, C2, N2 = _fix_slivers(V, F2, C2, N2, eps, lim=eps * k)
        except Exception:   # noqa
            continue
        test = [csg.CPoly([tuple(V[x] + off) for x in f], None, None, None) for f in F2]
        if csg._to_manifold(test, {}) is not None:
            out = []
            for f, c, n in zip(F2, C2, N2):
                vs = [tuple(V[x]) for x in f]
                w = (n[0] * vs[0][0] + n[1] * vs[0][1] + n[2] * vs[0][2]) if n is not None else None
                out.append(csg.CPoly(vs, c, n, w))
            return out
    return polys


def smooth_slivers(polys, r):
    """Haarfeine Splitter/Lamellen der Booleschen Operationen (dunkle Linien entlang der Rundungen) per manifold-Vereinfachung
    entfernen: erlaubte Abweichung 1 % von r (hoechstens 0,01 mm). Farben bleiben."""
    try:
        ci = {}
        M = csg._to_manifold(polys, ci)
        if M is None:
            return polys
        M2 = M.simplify(min(0.01, 0.01 * r))
        if M2.status() != csg._mf.Error.NoError or M2.is_empty():
            return polys
        cols = [None] * len(ci)
        for c, i in ci.items():
            cols[i] = c
        return csg._from_manifold(M2, cols)
    except Exception:   # noqa
        return polys


CHAIN_MIN_POLYS = 2000     # ab so vielen Flaechen (STL-Netze) zuerst die Kantenzug-Rollkugel
LOW_STEPS = 24      # bis zu dieser Schrittzahl: exakte N Segmente (wie Tinkercad) bei einfachen Formen

LAST = {'r': 0.0, 'clamped': False, 'min_deg': 22.0}


def _scharf_angaben(T0, T1, r, min_deg=22.0, te=None, hoechstens=4000):
    """Wie viel der Kanten von T0 steht in T1 noch scharf da? Fuer grosse Netze: an einer gleichmaessigen Auswahl gemessen, Bruchteile einer
    Sekunde. te = nur diese Kanten (chainfillet.true_edge_segments). -> dict wie LAST['netz'], zuege = None (nicht gezaehlt), oder None"""
    from . import ballround, chainfillet
    try:
        M = chainfillet.Mesh(np.asarray(T0, dtype=np.float64))
        A, B = M.V[M.ea[:, 0]], M.V[M.ea[:, 1]]
        K = M.V[M.F]
        N = np.cross(K[:, 1] - K[:, 0], K[:, 2] - K[:, 0])
        ln = np.sqrt((N * N).sum(1))
        N = N / np.maximum(ln, 1e-30)[:, None]
        phi = np.arccos((N[M.fa] * N[M.fb]).sum(1).clip(-1.0, 1.0))
        L = np.sqrt(((B - A) ** 2).sum(1))
        j = np.flatnonzero((phi >= math.radians(min_deg)) & (L > 0.05) & (ln[M.fa] > 1e-12) & (ln[M.fb] > 1e-12))
        if te is not None:
            echt = {tuple(p) for p in np.round((te[0] + te[1]) / 2.0, 4).tolist()}
            j = np.asarray([i for i in j if tuple(np.round((A[i] + B[i]) / 2.0, 4).tolist()) in echt], dtype=np.int64)
        if not len(j):
            return None
        j = j[::max(1, len(j) // hoechstens)]
        tief = r * (1.0 / np.maximum(np.cos(phi[j] / 2.0), 0.05) - 1.0)
        P = (A[j] + B[j]) / 2.0
        d = np.sqrt(((P - ballround._Oracle(np.asarray(T1, dtype=np.float64).reshape(-1, 3, 3)).nearest(P)) ** 2).sum(1))
        steht = (d < 0.15 * tief) & (tief > 0.01)
        return dict(r=float(r), rmin=float(r), klein=0.0, scharf=float(L[j][steht].sum() / L[j].sum()), zuege=None)
    except Exception:  # noqa
        return None


def _chain_manifold(src, r, steps, min_deg, progress, need_recon=True):
    """Kantenzug-Rollkugel direkt auf dem Dreiecksfeld des Netz-Objekts (ohne Polygonlisten) -> (Manifold, Zuege, Marke) oder
    None. Parametrisch importiert: nur ECHTE Kanten der erkannten Flaechen (Normalen je Dreiecksecke aus dem Import) -
    Facettenknicke vorhandener Rundungen und tangentiale Uebergaenge bleiben, wie sie sind; gerundet wird das Originalnetz
    (solange Groesse/Drehung unveraendert sind), sonst das eingerastete Netz."""
    from . import scene as _sc
    from . import chainfillet
    rc = getattr(src, 'recon', None)
    if (need_recon and not rc) or 'nochain' in DBG:
        return None
    try:
        Tw = np.asarray(_sc.world_tri_array(src)[0], dtype=np.float64).reshape(-1, 3, 3)
        te, T = None, Tw
        if rc:
            if rc.get('N') is not None and len(rc['N']) == len(Tw):
                Nu = np.asarray(rc['N'], dtype=np.float64).reshape(-1, 3, 3)
                sz = np.asarray([src.size[i] * src.flip[i] for i in range(3)], dtype=np.float64)
                Nw = (Nu / sz) @ np.asarray(src.rot_mat(), dtype=np.float64).T
                if src.flip[0] * src.flip[1] * src.flip[2] < 0:
                    Nw = Nw[:, ::-1]                               # gespiegelt: Umlaufsinn wie world_tri_array
                te = chainfillet.true_edge_segments(Tw, Nw, min_deg)
            same = (rc.get('T0') is not None and all(abs(float(a) - float(b)) < 1e-3 for a, b in
                                                    zip(src.size, rc.get('T0_size', src.size)))
                    and all(abs(float(a)) < 1e-9 for a in src.rot) and all(f == 1 for f in src.flip))
            if same:
                T = np.asarray(rc['T0'], dtype=np.float64) + np.asarray(src.pos, dtype=np.float64)
        resc = chainfillet.round_mesh(T, r, steps, min_deg, progress, true_edges=te)
    except Exception:   # noqa
        return None
    if resc is None or chainfillet.LAST.get('genus', (0, 1))[0] != chainfillet.LAST.get('genus', (0, 1))[1]:
        return None
    tag = 'chainfillet-recon' if te is not None else ('chainfillet-orig' if rc else 'chainfillet')
    LAST['netz'] = _scharf_angaben(T, csg.manifold_to_arrays(resc)[0], r, min_deg, te)
    return resc, chainfillet.LAST.get('chains', 0), tag


def round_obj_arrays(src, r, steps=8, progress=None, min_deg=22.0):
    """Grosse Netz-Objekte (z. B. nach dem Deformer, > 30000 Flaechen): Rundung ohne den Umweg ueber Polygonlisten.
    -> (Dreiecksfeld (n,3,3) in Weltkoordinaten, Anzahl Zuege) oder None."""
    LAST['netz'] = None
    res = _chain_manifold(src, r, steps, min_deg, progress, need_recon=False)
    if res is None:
        return None
    m, n, tag = res
    LAST['method'], LAST['method_mesh'] = 'mesh', tag
    LAST['r'], LAST['clamped'], LAST['skipped'] = r, False, 0
    return csg.manifold_to_arrays(m)[0], n


TEXT_SURFACE = None        # von der Oberflaeche gesetzt: Funktion(Text-Objekt) -> textfit.Surface der uebrigen Objekte


def _ebenen_ordnen(T):
    """Gerader Text: die Dreiecke seiner beiden ebenen Flaechen moeglichst rund anordnen (Diagonalen tauschen, Punkte und Raender bleiben).
    Haarschmale Dreiecke klappen sonst um, sobald der Text an eine gewoelbte Flaeche angeschmiegt wird. (seit 0.170.1)"""
    from . import reconstruct as _rc, planefillet
    V, F = _rc._weld(np.asarray(T, dtype=np.float64), 1e-6)
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    z = V[:, 2][F]
    aus = np.ones(len(F), dtype=bool)
    neu = []
    for z0, sg in ((float(V[:, 2].max()), 1), (float(V[:, 2].min()), -1)):
        k = np.abs(z - z0).max(1) < 1e-6
        if k.sum() > 1:
            G = F[k] if sg > 0 else F[k][:, ::-1]           # (Umlauf in der Ebene links herum)
            G = planefillet._flip(V[:, :2], G, rounds=60)
            neu.append(G if sg > 0 else G[:, ::-1])
            aus &= ~k
    return V[np.concatenate([F[aus]] + neu)] if neu else T


def _round_text(src, r, steps, min_deg, progress):
    """Text (Schrift) runden: Kantenzug-Rollkugel direkt am Netz (Sekunden statt bis zu einer Minute ueber das alte
    Netzverfahren). Der Radius wird auf die Strichstaerke der Schrift begrenzt (mittlere Strichbreite = 2 x Deckflaeche /
    Umfang) und so weit verkleinert, bis das Ergebnis ohne Falten/Spaene ist. -> (CPoly-Liste, Anzahl) oder None."""
    from . import scene as _sc
    from . import chainfillet, meshcheck
    # Text: exakt ueber den 2D-Umriss des GERADEN Textes (hc.textround) - Sekundenbruchteile, ohne Boolesche Operationen.
    # Gebogener Text: gerade runden, danach genauso biegen wie den Text selbst.
    if src.wrap is not None and TEXT_SURFACE is not None:
        # an eine Flaeche angeschmiegter Text: den geraden Text runden und genauso anschmiegen wie den Text selbst
        try:
            import math
            from . import textround, textbend, textfit
            from . import reconstruct as _rc
            pr = src.params
            d0 = np.asarray([float(v) for v in src.wrap['straight']['size']])
            unit = textbend._straight(pr)
            U = np.asarray([v for v, _c in unit if len(v) == 3], dtype=np.float64)
            rt = textround.round_local(U * d0, r, steps) if len(U) == len(unit) else None
            if rt is None and len(U) == len(unit):
                LAST['method'], LAST['method_mesh'], LAST['text_fail'] = 'mesh', 'textround-none', True
                LAST['r'], LAST['clamped'], LAST['skipped'] = r, False, 0
                return _sc.world_cpolys(src), 0
            if rt is not None:
                Lr, rr = rt
                P = np.asarray(src.wrap['P'], dtype=np.float64)
                Nn, Uu, _V = textfit.frame(src.wrap['N'], float(pr.get('fit_rot', 0.0)))
                radius = math.hypot(d0[0], d0[1]) / 2.0 * 1.6 + d0[2] + 4.0
                near = TEXT_SURFACE(src).near(P, radius)
                if near.count:
                    g = textfit.grid_step(float(d0[0]), float(d0[1]))
                    Ms = csg.manifold_from_arrays(Lr, np.zeros(len(Lr), dtype=np.int64))
                    Lr = _ebenen_ordnen(np.asarray(csg.manifold_to_arrays(Ms.refine_to_length(max(g, 0.3)))[0], dtype=np.float64))
                    W = textfit.wrap_points(Lr.reshape(-1, 3), tuple(d0.tolist()), near, P, Nn, Uu,
                                            float(pr.get('fit_depth', 0.3))).reshape(-1, 3, 3)
                    Vw, Fw = _rc._weld(W, 1e-6)
                    Fw = Fw[(Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2])]
                    W = Vw[Fw]
                    W = W[np.linalg.norm(np.cross(W[:, 1] - W[:, 0], W[:, 2] - W[:, 0]), axis=1) > 1e-10]
                    if csg.manifold_from_arrays(W, np.zeros(len(W), dtype=np.int64)) is not None:
                        P0 = _sc.world_cpolys(src)
                        col = P0[0].col if P0 else None
                        out = [csg.CPoly([tuple(q) for q in t_], col, None, None) for t_ in W.tolist()]
                        LAST['method'], LAST['method_mesh'] = 'mesh', 'textround-wrap'
                        LAST['r'], LAST['clamped'], LAST['skipped'] = rr, False, 0
                        LAST['text_r'] = rr if rr < 0.99 * r else None
                        return out, 1
                    LAST['text_dbg'] = 'angeschmiegt: nicht geschlossen'
        except Exception as ex:   # noqa
            LAST['text_dbg'] = repr(ex)
    if src.wrap is None:
        try:
            from . import textround, textbend
            from .geom import get_mesh
            pr = src.params
            bent = textbend.is_bent(pr)
            if bent:
                unit = get_mesh('text', {k: pr[k] for k in ('text', 'font', 'detail') if k in pr})
                d0 = np.asarray([float(v) for v in pr['d0']])
            else:
                unit = src.base_polys()
                d0 = np.asarray([abs(float(v)) for v in src.size])
            U = np.asarray([v for v, _c in unit if len(v) == 3], dtype=np.float64)
            rt = textround.round_local(U * d0, r, steps) if len(U) == len(unit) else None
            if rt is None and len(U) == len(unit):
                # Schrift zu fein (Striche/Verbindungen duenner als die kleinste Rundung): nichts aendern, statt minutenlang
                # das allgemeine Netzverfahren zu versuchen
                LAST['method'], LAST['method_mesh'], LAST['text_fail'] = 'mesh', 'textround-none', True
                LAST['r'], LAST['clamped'], LAST['skipped'] = r, False, 0
                return _sc.world_cpolys(src), 0
            if rt is not None:
                Lr, rr = rt
                if bent:
                    nx, ny = textbend._counts(pr['tbend'])
                    w, h = float(d0[0]), float(d0[1])
                    # fuer das Biegen fein genug teilen (Kanten hoechstens so lang wie ein Biegestreifen) - ueber manifold
                    # (teilt gemeinsame Kanten gleich; das Schneiden je Dreieck liess gelegentlich Luecken)
                    step = min([w / nx] * (nx > 1) + [h / ny] * (ny > 1) + [max(w, h)])
                    Ms = csg.manifold_from_arrays(Lr, np.zeros(len(Lr), dtype=np.int64))
                    Lr = np.asarray(csg.manifold_to_arrays(Ms.refine_to_length(max(step, 0.3)))[0], dtype=np.float64)
                    B = textbend.bend_points(Lr.reshape(-1, 3), tuple(d0.tolist()), pr['tbend']).reshape(-1, 3, 3)
                    mn, mx = (np.asarray(v, dtype=np.float64) for v in textbend.bbox(pr))
                    Lr = (B - 0.5 * (mn + mx)) * (np.asarray([abs(float(v)) for v in src.size]) / np.maximum(mx - mn, 1e-9))
                fl = np.asarray(src.flip, dtype=np.float64)
                W = (Lr * fl) @ np.asarray(src.rot_mat(), dtype=np.float64).T + np.asarray(src.pos, dtype=np.float64)
                if fl[0] * fl[1] * fl[2] < 0:
                    W = W[:, ::-1]
                # Schnittpunkte auf gemeinsamen Kanten (beim Biegen in Streifen geschnitten) unterscheiden sich um Rundungsfehler:
                # verschweissen, sonst gilt das Netz je nach Lage im Raum als offen
                from . import reconstruct as _rc
                Vw, Fw = _rc._weld(W, 1e-6)
                Fw = Fw[(Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2])]
                W = Vw[Fw]
                ar = np.linalg.norm(np.cross(W[:, 1] - W[:, 0], W[:, 2] - W[:, 0]), axis=1)
                W = W[ar > 1e-10]
                if csg.manifold_from_arrays(W, np.zeros(len(W), dtype=np.int64)) is not None:
                    P0 = _sc.world_cpolys(src)
                    col = P0[0].col if P0 else None
                    out = [csg.CPoly([tuple(q) for q in t_], col, None, None) for t_ in W.tolist()]
                    LAST['method'], LAST['method_mesh'] = 'mesh', 'textround-bent' if bent else 'textround'
                    LAST['r'], LAST['clamped'], LAST['skipped'] = rr, False, 0
                    LAST['text_r'] = rr if rr < 0.99 * r else None
                    return out, 1
                LAST['text_dbg'] = 'nicht geschlossen'
        except Exception as ex:   # noqa
            LAST['text_dbg'] = repr(ex)
    try:
        T = np.asarray(_sc.world_tri_array(src)[0], dtype=np.float64).reshape(-1, 3, 3)
        A = csg.manifold_from_arrays(T, np.zeros(len(T), dtype=np.int64))
        if A is None:
            return None
        vol, area = float(A.volume()), float(A.surface_area())
        h = max(1e-6, float(min(abs(v) for v in src.size)) if src.wrap is not None else abs(float(src.size[2])))
        cap = vol / h                                           # Deckflaeche der Schrift
        per = max(1e-6, (area - 2.0 * cap) / h)                 # Umfang aller Buchstaben
        stroke = 2.0 * cap / per                                # mittlere Strichbreite
        r0 = min(r, 0.42 * stroke, 0.45 * h)
        n_parts = len(A.decompose())
        V0, I0 = None, None
        for f in (1.0, 0.8, 0.65, 0.5, 0.4, 0.3):
            rr = r0 * f
            if rr < 0.05:
                break
            m = chainfillet.round_mesh(T, rr, steps, min_deg, progress)
            if m is None or chainfillet.LAST.get('genus', (0, 1))[0] != chainfillet.LAST.get('genus', (0, 1))[1]:
                continue
            if len(m.decompose()) != n_parts:
                continue
            if V0 is None:
                m0 = A.to_mesh()
                V0, I0 = np.asarray(m0.vert_properties)[:, :3], np.asarray(m0.tri_verts)
            mm = m.to_mesh()
            V1, I1 = np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts)
            if len(np.asarray(meshcheck.new_folds(V1, I1, V0, I0)).reshape(-1, 3)):
                continue                                        # Spaene/Falten: Radius zu gross fuer duenne Striche
            P0 = _sc.world_cpolys(src)
            out = csg._from_manifold(m, [P0[0].col if P0 else None])
            if not out:
                return None
            LAST['method'], LAST['method_mesh'] = 'mesh', 'chainfillet-text'
            LAST['r'], LAST['clamped'], LAST['skipped'] = rr, False, 0
            LAST['text_r'] = rr if rr < 0.99 * r else None
            return out, chainfillet.LAST.get('chains', 0)
    except Exception:   # noqa
        return None
    return None


def round_obj(src, r, steps=8, progress=None, min_deg=22.0, fase=False):
    """Kantenabrundung eines Objekts: Grundformen und Gruppen aus Grundformen ueber die bekannten Bausteine (hc.groupfillet,
    exakt, Sekundenbruchteile), sonst ueber das Netz (round_edges). -> (CPoly-Liste, Anzahl); fase: ebene Fase statt Bogen.
    LAST['netz'] (nur beim Weg ueber das Netz, sonst None) sagt, wie gut es ging: siehe _round_netz"""
    from . import scene as _sc
    LAST['netz'] = None
    if src.kind != 'mesh' and 'nogroup' not in DBG and not fase:
        from . import groupfillet
        try:
            res = groupfillet.round_group(src, r, steps, min_deg)
        except Exception:   # noqa
            res = None
        if res is not None:
            LAST['r'], LAST['clamped'], LAST['skipped'] = r, bool(groupfillet.LAST.get('clamped')), 0
            LAST['method'] = 'groupfillet'
            return res
    LAST['method'] = 'mesh'
    LAST['text_r'] = None
    LAST['text_fail'] = False
    if src.kind == 'text' and 'nochain' not in DBG and not fase:
        rt = _round_text(src, r, steps, min_deg, progress)
        if rt is not None:
            return rt
    res_ = _chain_manifold(src, r, steps, min_deg, progress) if getattr(src, 'recon', None) and not fase else None
    if res_ is not None:
        P0 = _sc.world_cpolys(src)
        out = csg._from_manifold(res_[0], [P0[0].col if P0 else None])
        if out:
            LAST['method_mesh'] = res_[2]
            LAST['r'], LAST['clamped'], LAST['skipped'] = r, False, 0
            return out, res_[1]
    return round_edges(_sc.world_cpolys(src), r, min_deg, progress, steps, fase)


def _flaechen(T, farben):
    """Dreiecke (n,3,3) -> CPoly-Liste. Flaechenlose Dreiecke fallen nicht weg (sonst waere das Netz offen), sie bekommen die Normale
    eines Nachbarn (wie csg._from_manifold)."""
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.sqrt((n * n).sum(1))
    gut = ln > 1e-12
    n = n / np.where(gut, ln, 1.0)[:, None]
    n[~gut] = (0.0, 0.0, 1.0)
    if not gut.all():
        an = {}
        schlecht = np.flatnonzero(~gut)
        P = {tuple(p) for p in T[schlecht].reshape(-1, 3).tolist()}
        for i in np.flatnonzero(np.isin(T[:, :, 0], [p[0] for p in P]).any(1) & gut):
            for p in T[i].tolist():
                if tuple(p) in P:
                    an.setdefault(tuple(p), set()).add(int(i))
        for i in schlecht:
            a, b, c = (an.get(tuple(p), set()) for p in T[i].tolist())
            nb = next((x for x in (a & b, b & c, c & a, a, b, c) if x), None)
            if nb:
                n[i] = n[min(nb)]
    w = np.einsum('ij,ij->i', n, T.mean(axis=1)).tolist()
    return [csg.CPoly([tuple(p) for p in t], c, tuple(m), d) for t, c, m, d in zip(T.tolist(), farben, n.tolist(), w)]


def _ohne_splitter(T):
    """Haarfeine Dreiecke eines fertigen Netzes entfernen (Rollkugel und Minkowski hinterlassen Tausende): sie machen das Teil traege, geben
    falsche Schatten und Striche und stoeren jede weitere Rechnung. Die Form aendert sich um hoechstens einen halben Tausendstel mm.
    -> Dreiecke, unveraendert, wenn es nichts bringt oder etwas nicht stimmt"""
    from . import ballround
    try:
        m = ballround.from_tris(T)
        q = m.simplify(5e-4)
        if q.is_empty() or q.genus() != m.genus() or abs(q.volume() - m.volume()) > 1e-3 * abs(m.volume()) or len(q.decompose()) != len(m.decompose()):
            return T
        N = np.asarray(ballround.to_tris(q), dtype=np.float64).reshape(-1, 3, 3)
        return N if len(N) < len(T) and ballround.from_tris(N) is not None else T
    except Exception:  # noqa
        return T


def _verbunden(polys, T0):
    """Koerper, die nur ineinander stecken (Punkte der Blindenschrift in ihrer Platte, im Kreis erweiterte Teile), zu einem vereinigen:
    ihre Haut hat innen Kanten, die niemand sieht, und an der Naht keine. -> (CPoly-Liste, Dreiecke), unveraendert, wenn nichts ueberlappt"""
    from . import ballround
    import manifold3d as m3
    try:
        m = ballround.from_tris(T0)
        d = m.decompose() if m is not None else []
        if not 1 < len(d) <= 400:
            return polys, T0
        v = [x.volume() for x in d]
        if min(v) <= 0.0:                                   # (Hohlraeume bleiben Hohlraeume)
            return polys, T0
        u = m3.Manifold.batch_boolean(d, m3.OpType.Add)
        if u.is_empty() or abs(u.volume() - sum(v)) < 1e-5 * sum(v) and len(u.decompose()) == len(d):
            return polys, T0
        T = np.asarray(ballround.to_tris(u), dtype=np.float64).reshape(-1, 3, 3)
        if ballround.from_tris(T) is None:
            return polys, T0
    except Exception:  # noqa
        return polys, T0
    return _flaechen(T, _farben_von(T, polys, T0)), T


def _farben_von(T1, polys, T0):
    """Farbe je Dreieck von T1 aus dem Netz polys (T0 = seine Dreiecke)"""
    farben = list(dict.fromkeys(p.col for p in polys))
    if len(farben) < 2:
        return [farben[0] if farben else None] * len(T1)
    from . import ballround
    nr = {c: i for i, c in enumerate(farben)}
    ci = ballround.colors_for(T1, T0, [nr[p.col] for p in polys for _ in range(len(p.v) - 2)])
    return [farben[c] for c in ci.tolist()]


def _round_netz(polys, T0, r, steps, min_deg, fase):
    """Alle Kanten eines Netzes ueber hc.netzrund (seit 0.185.1: geprueft, mit Zeitgrenze). -> (CPoly-Liste, Anzahl), Anzahl 0 = das Teil
    bleibt, wie es ist, oder None: zu viele Kanten, weiter mit den Verfahren fuer grosse Netze.
    LAST['netz'] = dict(r = gerechnetes Mass, rmin, klein und scharf = Anteile der Kantenlaenge, zuege = so viele Kantenzuege blieben scharf)
    oder dict(fail=...)"""
    from . import netzrund
    alt = polys
    polys, T0 = _verbunden(polys, T0)
    E = find_sharp_edges(polys, min_deg)
    if not E:
        return list(alt), 0
    T1, info = netzrund.runden(T0, E, r, steps, fase, polys=polys)
    if T1 is None:
        if info.get('fail') == 'zu viele Kanten':
            return None
        LAST['netz'] = info
        return list(alt), 0
    T1 = _ohne_splitter(T1)
    out = _flaechen(T1, _farben_von(T1, polys, T0))
    LAST['netz'], LAST['method_mesh'] = info, 'netzrund ' + info['weg']
    LAST['r'], LAST['clamped'] = info['r'], info['klein'] > 0.002
    return out, len(E)


def round_edges(polys, r, min_deg=22.0, progress=None, steps=8, fase=False):
    """-> (neue Polygone, Anzahl gerundeter Kanten). steps = Segmente pro 90 Grad (bis 256).

    Ablauf: 1) konkave Kanten/Ecken auffuellen, 2) Kanten NEU erkennen (die aufgefuellten Bereiche
    haben neue konvexe Raender), 3) konvexe Kanten (mit Gehrung) und Ecken abtragen."""
    steps = max(1, min(20, int(steps)))
    LAST['skipped'] = 0
    LAST['netz'] = None
    from . import meshcheck
    T0 = meshcheck.tris_of(polys) if 'nocheck' not in DBG else None
    if T0 is not None and 'nonetz' not in DBG and 'oldfillet' not in DBG:
        resn = _round_netz(polys, T0, r, steps, min_deg, fase)
        if resn is not None:
            return resn


    def shape_ok(res):
        """Formtreue: kein Punkt weiter als r vom Original (sonst Zacken/Loecher) und keine neuen Falten (Saegezaehne,
        umgeklappte Laschen) - sonst naechstes Verfahren."""
        if T0 is None:
            return True
        T1 = meshcheck.tris_of(res[0])
        X = np.unique(T1.reshape(-1, 3).round(7), axis=0)
        if len(meshcheck.far_points(T0, X, 1.05 * r + 0.02)):
            return False
        fp = meshcheck.new_folds(T1.reshape(-1, 3), np.arange(3 * len(T1)).reshape(-1, 3),
                                 T0.reshape(-1, 3), np.arange(3 * len(T0)).reshape(-1, 3))
        return not len(fp)
    # 0. Netze (STL): echte Rollkugel je Kantenzug (hc.chainfillet) - exakte Kreisbogen-Profile aus der 2D-Rollkugel je Querschnitt,
    #    Formtreue (Abstand <= r) und Topologie (Genus) geprueft; ein paar Sekunden auch fuer grosse Netze
    if 'nochain' not in DBG and 'oldfillet' not in DBG and len(polys) >= CHAIN_MIN_POLYS:
        from . import chainfillet
        try:
            T_ = meshcheck.tris_of(polys)
            resc = chainfillet.round_mesh(T_, r, steps, min_deg, progress)
        except Exception:   # noqa
            resc = None
        if resc is not None and chainfillet.LAST.get('genus', (0, 1))[0] == chainfillet.LAST.get('genus', (0, 1))[1]:
            col = polys[0].col if polys else None
            out = csg._from_manifold(resc, [col])
            if out:
                LAST['method_mesh'] = 'chainfillet'
                LAST['netz'] = _scharf_angaben(T_, meshcheck.tris_of(out), r, min_deg)
                return out, chainfillet.LAST.get('chains', 0)
    # 1. exakte Kantenwerkzeuge (schnell, Ebenen/Facetten exakt; spitze konkave Schnittkurven bleiben scharf) - zuerst, weil die
    #    Minkowski-Rollkugel bei zusammengefuegten Grundformen (Kegel in Wuerfel) bis zum Zeitlimit (40 s) rechnet
    if steps <= LOW_STEPS and 'oldfillet' not in DBG and 'nolow' not in DBG and 'rollfirst' not in DBG:
        from . import fillet2
        try:
            res2 = fillet2.round_edges2(polys, r, min_deg, progress, steps, exact=True)
        except Exception:   # noqa
            res2 = None
        if res2 is not None and res2[1] and shape_ok(res2):
            return smooth_slivers(res2[0], r), res2[1]
    if 'noroll' not in DBG and 'oldfillet' not in DBG:
        from . import rollball
        resb = None
        try:
            resb = rollball.round_edges_opening(polys, r, steps, min_deg, progress)
        except Exception:   # noqa
            resb = None
        if resb is not None:
            return resb                        # echte Rollkugel (Minkowski): formtreu nach Konstruktion
    if steps <= LOW_STEPS and 'oldfillet' not in DBG and 'nolow' not in DBG:
        from . import fillet2
        try:
            res2 = fillet2.round_edges2(polys, r, min_deg, progress, steps, exact=True)
        except Exception:   # noqa
            res2 = None
        if res2 is not None and shape_ok(res2):
            return res2
    if 'oldfillet' not in DBG and 'nomix' not in DBG:
        # Mischweg: gebogene Kantenzuege per Abstandsfeld, gerade Kanten danach exakt (hc.mixfillet)
        from . import mixfillet
        try:
            resm = mixfillet.round_mixed(polys, r, steps, min_deg, progress)
        except Exception:   # noqa
            resm = None
        if resm is not None and shape_ok(resm):
            return resm
    if 'oldfillet' not in DBG and 'nosdf' not in DBG:
        from . import fillet3
        try:
            res3 = fillet3.round_edges3(polys, r, min_deg, progress, steps)
        except Exception:   # noqa
            res3 = None
        if res3 is not None and shape_ok(res3):
            return res3
    if 'oldfillet' not in DBG:
        from . import fillet2
        try:
            res = fillet2.round_edges2(polys, r, min_deg, progress, steps)
        except Exception:   # noqa
            res = None
        if res is not None:
            return res
    steps_csg = min(steps, CSG_STEPS)
    edges0 = find_sharp_edges(polys, min_deg)
    # Facettierte Kurven (z.B. Draht der Feder, Buchstaben) wuerden tausende Scheinkanten ergeben:
    # Schwellwert schrittweise anheben, bis die Zahl der Kanten handhabbar ist
    for thr in (30.0, 40.0, 50.0, 60.0):
        if len(edges0) <= MAX_EDGES:
            break
        min_deg = thr
        edges0 = find_sharp_edges(polys, thr)
    LAST['min_deg'] = min_deg
    ne = len(edges0)
    # viele Kanten (Schrift, Zahnraeder): CSG groeber rechnen, die Boegen werden danach exakt verfeinert
    steps_csg = min(steps, CSG_STEPS if ne <= 120 else (8 if ne <= 300 else 4))
    LAST['clamped'] = False
    LAST['r'] = r

    def assign_radii(edges):
        """Einheitsradius (streng bei wenigen Kanten, 25-%-Perzentil bei vielen); nur sehr spitze
        Kanten (Stern-/Herzspitze) bekommen zusaetzlich einen kleineren eigenen Radius."""
        loc = edge_locals(edges, 0.02 if len(edges) < 40 else max(0.02, 0.12 * r))
        vals = sorted(v for v in loc if v is not None)
        r_g = r
        if vals:
            k_ = int(0.25 * len(vals)) if len(vals) >= 40 else 0
            r_g = max(0.05, min(r, 0.45 * vals[k_]))
        for e_, l_ in zip(edges, loc):
            re_ = r_g
            t_ = math.tan(e_['phi'] / 2)
            if l_ is not None and t_ > 1.5:
                re_ = max(0.05, min(re_, 0.45 * l_ / t_))
            e_['r'] = re_
        if any(e_['r'] < 0.95 * r for e_ in edges):
            LAST['clamped'] = True

    assign_radii(edges0)
    col = polys[0].col if polys else None
    cell = max(0.5, 2.0 * r)
    A = list(polys)
    arcs = []
    spheres = []
    done = [0]
    total = [len(edges0) + len(_find_corners(edges0)) + 1]

    def tick():
        done[0] += 1
        if progress:
            progress(min(done[0], total[0]), total[0])

    def make_vmap(edges):
        vm = {}
        for idx, e in enumerate(edges):
            for end, (Pt, away) in enumerate(((e['C0'], e['dc']), (e['C1'], _sc(e['dc'], -1.0)))):
                vm.setdefault(_vkey(Pt), []).append((idx, end, away))
        return vm

    def end_plan(edges, vmap, i, e, dist):
        """Konvex: pro Ende (Verlaengerung, Gehrungsebene oder None)."""
        plans = []
        for end, (Pt, away) in enumerate(((e['C0'], e['dc']), (e['C1'], _sc(e['dc'], -1.0)))):
            lst = vmap.get(_vkey(Pt), [])
            others = [x for x in lst if x[0] != i and edges[x[0]]['convex']]
            if len(lst) == 3 and len(others) == 2:          # reine konvexe Ecke -> Kugelsegment
                plans.append((0.3 * dist, None))
                continue
            partner = next((x for x in others if _shares_face(e, edges[x[0]])), None)
            if 'nomiter' in DBG:
                partner = None
            if partner is None:
                plans.append((0.3 * dist if len(lst) <= 2 else 0.0, None))
                continue
            e2 = edges[partner[0]]
            a1, a2 = away, partner[2]
            mdir = _add(a1, _sc(a2, -1.0))
            if math.sqrt(_dot(mdir, mdir)) < 1e-6:
                plans.append((0.3 * dist, None))
                continue
            O1 = _axis_point(e, e.get('r', r), Pt)
            O2 = _axis_point(e2, e2.get('r', r), Pt)
            Q = _line_mid(O1, e['dc'], O2, e2['dc'])
            if math.dist(Q, Pt) > 3.0 * (dist + e.get('r', r)):        # fast parallele Achsen: Ebene direkt an der Ecke
                Q = _sc(_add(O1, O2), 0.5)
            plans.append((2.0 * (dist + e.get('r', r)), (Q, _unit(mdir))))
        return plans

    def do_edges(edges, convex):
        nonlocal A
        vmap = make_vmap(edges)
        for i, e in enumerate(edges):
            if e['convex'] != convex:
                continue
            cs = steps_csg if convex else min(steps_csg, 6)
            er = e.get('r', r)
            rel, dist, N = _section(e, er, cs)
            if convex:
                plans = end_plan(edges, vmap, i, e, dist)
                B = _prism(e, rel, plans[0][0], col, plans[1][0])
                for end, (ext_, miter) in enumerate(plans):
                    if miter and B:
                        Q, m = miter
                        B0 = B
                        # alles hinter der Gehrungsebene (auf der Seite des Nachbarn) abschneiden
                        bmn, bmx = csg.bbox(B)
                        hsz = 2.5 * max(bmx[k] - bmn[k] for k in range(3)) + 2.0 * (dist + er)
                        B = csg.subtract(B, _halfspace_body(Q, _sc(m, -1.0), hsz))
                        if 'logmiter' in DBG:
                            def _vol(ps):
                                v = 0.0
                                for q in ps:
                                    a0 = q.v[0]
                                    for k in range(1, len(q.v) - 1):
                                        v += _dot(a0, _cross(q.v[k], q.v[k + 1])) / 6.0
                                return abs(v)
                            print('miter edge', i, 'end', end, 'len %.2f' % math.dist(e['C0'], e['C1']), 'vol %.2f -> %.2f' % (_vol(B0), _vol(B)),
                                  'C%s' % ([round(x, 1) for x in (e['C0'] if end == 0 else e['C1'])],))
            else:
                # Auffuellen: nur an einfachen Knickstellen ueberlappen, an Mehrfach-Ecken buendig enden
                ex = []
                for Pt in (e['C0'], e['C1']):
                    ex.append(0.2 * dist if len(vmap.get(_vkey(Pt), [])) <= 2 else 0.0)
                B = _prism(e, rel, ex[0], col, ex[1])
            if B:
                _local_set(A, B, 'sub' if convex else 'union')
                n1, n2, u1 = e['n1'], e['n2'], e['u1']
                sg = 1.0 if convex else -1.0
                O = _add(_add(e['C0'], _sc(u1, dist)), _sc(n1, -er * sg))
                w = _unit(_add(n2, _sc(n1, -_dot(n1, n2))))
                arcs.append(dict(O=O, dc=e['dc'], n1=n1, w=w, phi=e['phi'], r=er, N=N, sigma=sg, csg=cs))
            tick()

    def do_corners(edges, convex):
        nonlocal A
        for cn in [x for x in _find_corners(edges) if x['convex'] == convex]:
            rc = min(cn.get('r', r), r)
            if not convex:
                res = _concave_corner_ops(cn, rc, col)
                if res:
                    block, ball, sp = res
                    _local_set(A, block, 'union')
                    _local_set(A, ball, 'sub')
                    spheres.append(sp)
                    tick()
                    continue
            res = _corner_body(cn, rc, CORNER_CSG, col)
            if res:
                body, sp = res
                _local_set(A, body, 'sub' if convex else 'union')
                spheres.append(sp)
            tick()

    has_concave = any(not e['convex'] for e in edges0)

    def run(redetect):
        """Ein kompletter Durchlauf (konkav auffuellen -> Kanten ggf. neu erkennen -> konvex abtragen)."""
        nonlocal A, arcs, spheres
        A = PolySet(polys, cell)
        arcs = []
        spheres = []
        done[0] = 0
        if has_concave:
            do_edges(edges0, False)
            do_corners(edges0, False)
        if has_concave and redetect:
            cen = [sp['c'] for sp in spheres]

            def on_sphere(e):
                # Kanten auf der Kugelflaeche einer gerundeten Ecke sind nur Facettenstoesse
                for c in cen:
                    if math.dist(e['C0'], c) <= 1.15 * r and math.dist(e['C1'], c) <= 1.15 * r:
                        return True
                return False

            edges1 = [e for e in find_sharp_edges(A.all(), min_deg)
                      if (e['phi'] >= math.radians(55.0) or math.dist(e['C0'], e['C1']) >= 3.0 * r)
                      and not on_sphere(e)]
            assign_radii(edges1)
        else:
            edges1 = edges0
        total[0] = done[0] + len(edges1) + len(_find_corners(edges1)) + 1
        do_edges(edges1, True)
        if 'nocorner' not in DBG:
            do_corners(edges1, True)
        return A.all(), arcs, spheres

    def sharp_length(Ax, sph):
        """Gesamtlaenge verbliebener scharfer Kanten (je kleiner, desto sauberer gerundet)."""
        cen = [sp['c'] for sp in sph]
        tot = 0.0
        for e in find_sharp_edges(Ax, 40.0):
            ln = math.dist(e['C0'], e['C1'])
            if any(math.dist(e['C0'], c) <= 1.15 * r and math.dist(e['C1'], c) <= 1.15 * r for c in cen):
                continue
            tot += ln
        return tot

    if has_concave and 'noredetect' not in DBG:
        # zwei Wege rechnen und den saubereren nehmen (Neuerkennung hilft an Aussparungen, schadet an anderen Formen)
        cands = []
        orig_len = sum(math.dist(e['C0'], e['C1']) for e in edges0) or 1.0
        for rd in (True, False):
            A_, arcs_, sph_ = run(rd)
            cands.append((sharp_length(A_, sph_), 0 if rd else 1, A_, arcs_, sph_))
            if cands[-1][0] <= 0.04 * orig_len:      # schon sauber genug -> zweiten Weg sparen
                break
        best = min(cands, key=lambda t: (t[0], t[1]))
        A, arcs, spheres = best[2], best[3], best[4]
    else:
        A, arcs, spheres = run(False)
    BUDGET = 250000
    if steps > 6:
        eff = steps
        while eff > steps_csg and len(A) * (eff / float(steps_csg)) > BUDGET:
            eff = max(steps_csg, int(eff * 0.7))
        A = _refine(A, arcs, eff, steps_csg)
    mc = max(1, int(round(min(steps, CORNER_MAX) / float(CORNER_CSG))))
    while mc > 1 and len(A) * mc > BUDGET:
        mc -= 1
    if spheres and mc > 1:
        out = []
        for p in A:
            sp = _match_sphere(p, spheres)
            if sp is None:
                out.append(p)
            else:
                out.extend(_refine_sphere_poly(p, sp, mc))
        A = out
    A = _drop_debris(A, r)
    return A, len(edges0)
