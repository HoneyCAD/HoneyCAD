# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung nach dem Rollkugel-Prinzip, vollstaendig auf Mesh-Booleans (manifold3d).

Konvexe Kanten:  Ergebnis = A - ( Vereinigung aller Keile W  -  Vereinigung aller Rollkugel-Koerper S )
Konkave Kanten:  Ergebnis = A + ( Vereinigung aller Keile W' -  Vereinigung aller Rollkugel-Koerper S' )
W = Bereich zwischen Kante und Beruehrungslinien, S = Kreisscheibe (Zylinder) bzw. Kugel der rollenden Kugel.
Alle Koerper werden gemeinsam verrechnet (kein Zusammenstueckeln an Gehrungsebenen) - dadurch gibt es
keine Stufen/Spalten an Ketten aus kurzen Kanten und die Ecken entstehen von selbst als Kugelstuecke.
Liefert None, wenn das Netz nicht geschlossen ist; dann rechnet der Aufrufer mit dem alten Verfahren."""
import math
import os

import numpy as np

from . import csg
from . import fillet as F
from .fillet import _add, _sc, _dot, _cross, _unit

if csg.HAVE_MANIFOLD:
    import numpy as np
    mf = csg._mf

SPHERE_SEG = 40
EXACT = False            # True: Kugelkoerper mit 4*Schritte Segmenten -> genau N Segmente je 90 Grad
LAST_COMPLEX = False


def _seg(steps, n_balls):
    if EXACT:
        return int(max(4, min(128, 4 * steps)))
    return int(max(16, min(96, math.sqrt(300000.0 / max(1, n_balls)), steps * 2)))
ACUTE_LEN = float(__import__('os').environ.get('HC_ACUTE', '0'))
TUBE_LEN = 6.0          # Kanten kuerzer als TUBE_LEN * r werden als Kugelroehre geschuetzt
BUDGET = 400000          # grobe Obergrenze fuer Dreiecke der Schneidkoerper


class _Canon:
    """Fasst Eckpunkte innerhalb einer Toleranz zu einem Schluessel zusammen (Runden an Zellgrenzen versagt)."""

    def __init__(self, tol=0.03):
        self.tol = tol
        self.cell = tol * 2.0
        self.grid = {}
        self.n = 0

    def key(self, P):
        c = self.cell
        ix, iy, iz = int(math.floor(P[0] / c)), int(math.floor(P[1] / c)), int(math.floor(P[2] / c))
        tol2 = self.tol * self.tol
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for k, Q in self.grid.get((ix + dx, iy + dy, iz + dz), ()):
                        if (P[0] - Q[0]) ** 2 + (P[1] - Q[1]) ** 2 + (P[2] - Q[2]) ** 2 <= tol2:
                            return k
        self.n += 1
        self.grid.setdefault((ix, iy, iz), []).append((self.n, P))
        return self.n


def _locals(edges, r, min_gap=0.02):
    """Je Kante: kleinster Abstand zu Kanten, die nicht in der Naehe auf derselben Kette liegen
    (Naehe = Weg entlang der Kette kuerzer als 4 r). Facettenketten feiner Kugeln zaehlen so nicht als 'eng'."""
    n = len(edges)
    if n < 2 or n > 1500:
        return [None] * n
    cn = _Canon()
    ends = []
    vm = {}
    for i, e in enumerate(edges):
        k0, k1 = cn.key(e['C0']), cn.key(e['C1'])
        ends.append((k0, k1))
        vm.setdefault(k0, []).append(i)
        vm.setdefault(k1, []).append(i)
    lens = [math.dist(e['C0'], e['C1']) for e in edges]
    cut = 4.0 * r
    grp = {}
    for i, e in enumerate(edges):
        grp.setdefault(e.get('grp', -1 - i), []).append(i)
    near = []
    for i in range(n):
        seen = {i: 0.0}
        for m_ in grp.get(edges[i].get('grp', -1 - i), ()):
            seen[m_] = 0.0
        stack = [(i, 0.0)]
        while stack:
            j, d = stack.pop()
            for k in ends[j]:
                for m in vm[k]:
                    nd = d + 0.5 * (lens[j] + lens[m])
                    if nd <= cut and (m not in seen or nd < seen[m]):
                        seen[m] = nd
                        stack.append((m, nd))
        near.append(set(seen))
    bbs = []
    for e in edges:
        a, b = e['C0'], e['C1']
        bbs.append((min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]),
                    max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2])))
    local = [None] * n
    for i in range(n):
        bi = bbs[i]
        for j in range(i + 1, n):
            if j in near[i]:
                continue
            bj = bbs[j]
            lim_ = max(local[i] if local[i] is not None else 1e18, local[j] if local[j] is not None else 1e18)
            if lim_ < 1e17:
                gap = max(bj[0] - bi[3], bi[0] - bj[3], bj[1] - bi[4], bi[1] - bj[4], bj[2] - bi[5], bi[2] - bj[5])
                if gap >= lim_:
                    continue
            d = F._seg_dist(edges[i]['C0'], edges[i]['C1'], edges[j]['C0'], edges[j]['C1'])
            if d < min_gap:
                continue
            if local[i] is None or d < local[i]:
                local[i] = d
            if local[j] is None or d < local[j]:
                local[j] = d
    return local


MERGE_LEN = float(__import__("os").environ.get("HC_ML", "1.5"))
MERGE_TURN = math.radians(float(__import__("os").environ.get("HC_MT", "6")))      # max. Gesamtknick einer zusammengefassten Gruppe


def _merge_chains(edges, r):
    """Fasst Ketten kurzer Kanten (feine Kugel-/Zylinderfacetten) entlang einer ebenen Flaeche zu laengeren
    Kanten zusammen; die Normale der Facettenseite wird gemittelt. Gibt neue Kantenliste zurueck."""
    n = len(edges)
    if n < 3:
        return edges
    cn = _Canon()
    ends = []
    vm = {}
    for i, e in enumerate(edges):
        k0, k1 = cn.key(e['C0']), cn.key(e['C1'])
        ends.append((k0, k1))
        vm.setdefault(k0, []).append(i)
        vm.setdefault(k1, []).append(i)
    lens = [math.dist(e['C0'], e['C1']) for e in edges]

    def flat_of(a, b):
        for na, ua in ((a['n1'], a['u1']), (a['n2'], a['u2'])):
            for nb in (b['n1'], b['n2']):
                if _dot(na, nb) > 0.9995:
                    return na
        return None

    def other_vertex(i, k):
        return ends[i][1] if ends[i][0] == k else ends[i][0]

    used = [False] * n
    out = []
    short = 0.9 * r * 2.5
    for i0 in range(n):
        if used[i0] or lens[i0] > short or edges[i0]['phi'] < math.radians(20):
            continue
        # Kette in beide Richtungen verfolgen
        chain = [i0]
        used[i0] = True
        for direction in (0, 1):
            cur = i0
            k = ends[i0][direction]
            while True:
                nxt = [m for m in vm[k] if m != cur]
                if len(vm[k]) != 2 or len(nxt) != 1:
                    break
                m = nxt[0]
                e_m, e_c = edges[m], edges[cur]
                if used[m] or e_m['convex'] != e_c['convex'] or lens[m] > short:
                    break
                if flat_of(e_c, e_m) is None:
                    break
                used[m] = True
                if direction == 0:
                    chain.insert(0, m)
                else:
                    chain.append(m)
                k = other_vertex(m, k)
                cur = m
        if len(chain) < 3:
            for c in chain:
                used[c] = False
            continue
        # gemeinsame ebene Flaeche der ganzen Kette
        flat = None
        for na in (edges[chain[0]]['n1'], edges[chain[0]]['n2']):
            if all(max(_dot(na, edges[c]['n1']), _dot(na, edges[c]['n2'])) > 0.9995 for c in chain):
                flat = na
                break
        if flat is None:
            for c in chain:
                used[c] = False
            continue
        # Reihenfolge der Punkte entlang der Kette
        pts = []
        first = chain[0]
        if len(chain) > 1:
            shared = set(ends[first]) & set(ends[chain[1]])
            start_k = ends[first][1] if ends[first][0] in shared else ends[first][0]
        else:
            start_k = ends[first][0]
        cur_k = start_k
        for c in chain:
            e = edges[c]
            if ends[c][0] == cur_k:
                a, b = e['C0'], e['C1']
                cur_k = ends[c][1]
            else:
                a, b = e['C1'], e['C0']
                cur_k = ends[c][0]
            pts.append((a, b, c))
        # in Gruppen zerlegen (Laenge, Gesamtknick)
        groups = []
        cur = []
        glen = 0.0
        turn = 0.0
        prev_d = None
        for a, b, c in pts:
            d = _unit(_add(b, _sc(a, -1.0)))
            t = 0.0 if prev_d is None else math.acos(max(-1.0, min(1.0, _dot(prev_d, d))))
            if cur and (glen + math.dist(a, b) > MERGE_LEN * r or turn + t > MERGE_TURN):
                groups.append(cur)
                cur, glen, turn = [], 0.0, 0.0
                t = 0.0
            cur.append((a, b, c))
            glen += math.dist(a, b)
            turn += t
            prev_d = d
        if cur:
            groups.append(cur)
        new_edges = []
        for g in groups:
            if len(g) < 2:
                new_edges.append(edges[g[0][2]])
                continue
            A, Bp = g[0][0], g[-1][1]
            L = math.dist(A, Bp)
            if L < 1e-6:
                new_edges.append(edges[g[0][2]])
                continue
            dc = _unit(_add(Bp, _sc(A, -1.0)))
            base = edges[g[0][2]]
            # Facettennormale: laengengewichtet gemittelt; u-Vektoren wie im Original ausrichten
            nf = [0.0, 0.0, 0.0]
            uf_ref = [0.0, 0.0, 0.0]
            u1_ref = [0.0, 0.0, 0.0]
            for a, b, c in g:
                e = edges[c]
                w = math.dist(a, b)
                if _dot(e['n1'], flat) > 0.9995:
                    fac_n, fac_u, flat_u = e['n2'], e['u2'], e['u1']
                else:
                    fac_n, fac_u, flat_u = e['n1'], e['u1'], e['u2']
                nf = _add(tuple(nf), _sc(fac_n, w))
                uf_ref = _add(tuple(uf_ref), _sc(fac_u, w))
                u1_ref = _add(tuple(u1_ref), _sc(flat_u, w))
            nf = _unit(nf)
            u_flat = _unit(_cross(flat, dc))
            if _dot(u_flat, u1_ref) < 0:
                u_flat = _sc(u_flat, -1.0)
            u_fac = _unit(_cross(nf, dc))
            if _dot(u_fac, uf_ref) < 0:
                u_fac = _sc(u_fac, -1.0)
            ca = max(-1.0, min(1.0, _dot(flat, nf)))
            ne = dict(base)
            ne.update(C0=A, C1=Bp, dc=dc, n1=flat, n2=nf, u1=u_flat, u2=u_fac, phi=math.acos(ca))
            new_edges.append(ne)
        out.extend(new_edges)
    rest = [e for i, e in enumerate(edges) if not used[i]]
    return rest + out


FIT_REL = 0.08      # erlaubte Abweichung der Beruehrpunkte von der Flaeche: FIT_REL * r + FIT_ABS (mm)
FIT_ABS = 0.02
SIMPLIFY = float(__import__('os').environ.get('HC_SIMP2', '0'))    # Vereinfachungs-Toleranz in Radien (0 = aus)
DROP_BAD_CONCAVE = True     # exakter Weg: spitze/nicht passende KONKAVE Kanten scharf lassen statt abbrechen
CONCAVE_MAX_DEG = 125.0     # spitzere konkave Kanten (Schnittkurven) bleiben im exakten Weg scharf
MAX_EXACT = int(__import__('os').environ.get('HC_MAXEXACT', '450'))
LOFT_EXT = float(__import__('os').environ.get('HC_LE', '0.5'))
LOFT_DEV = float(__import__('os').environ.get('HC_LD', '0.15'))   # max. Abweichung der Querschnittsebene in mm
LOFT_MINLEN = float(__import__('os').environ.get('HC_LM', '0.9'))
LOFT_STEP = float(__import__('os').environ.get('HC_LS', '0.8'))       # Querschnittsabstand in Radien
LOFT_MIN_TURN = math.radians(float(__import__('os').environ.get('HC_LMT', '8')))   # mittlerer Knick je Kettenpunkt
LOFT_TURN = math.radians(30.0)      # groesserer Knick der Facettenseite beendet eine Kette


def _chains(edges, idxs, ekeys, vmap):
    """Ketten aus mindestens zwei Kanten mit gemeinsamer ebener Flaeche (n1) und verschiedener Facettenseite (n2).
    -> Liste von dict(ids, pts, keys, n1, n2s, r)."""
    used = set()
    out = []

    def flat_dir(e_c, e_m):
        for na in (e_c['n1'], e_c['n2']):
            for nb in (e_m['n1'], e_m['n2']):
                if _dot(na, nb) > 0.9995:
                    return na
        return None

    def other(i, k):
        return ekeys[i][1] if ekeys[i][0] == k else ekeys[i][0]

    for i0 in idxs:
        if i0 in used:
            continue
        chain = [i0]
        used.add(i0)
        for direction in (0, 1):
            cur = i0
            k = ekeys[i0][direction]
            while True:
                lst = vmap.get(k, [])
                if len(lst) != 2:
                    break
                m = lst[0][0] if lst[0][0] != cur else lst[1][0]
                if m == cur or m in used:
                    break
                if flat_dir(edges[cur], edges[m]) is None:
                    break
                used.add(m)
                if direction == 0:
                    chain.insert(0, m)
                else:
                    chain.append(m)
                k = other(m, k)
                cur = m
        if len(chain) < 2:
            used.discard(i0)
            continue
        flat = None
        for na in (edges[chain[0]]['n1'], edges[chain[0]]['n2']):
            if all(max(_dot(na, edges[c]['n1']), _dot(na, edges[c]['n2'])) > 0.9995 for c in chain):
                flat = na
                break
        if flat is None:
            for c in chain:
                used.discard(c)
            continue
        shared = set(ekeys[chain[0]]) & set(ekeys[chain[1]])
        cur_k = ekeys[chain[0]][1] if ekeys[chain[0]][0] in shared else ekeys[chain[0]][0]
        pts, keys, n2s = [], [], []
        for c in chain:
            e = edges[c]
            if ekeys[c][0] == cur_k:
                a, b, ka, kb = e['C0'], e['C1'], ekeys[c][0], ekeys[c][1]
            else:
                a, b, ka, kb = e['C1'], e['C0'], ekeys[c][1], ekeys[c][0]
            if not pts:
                pts.append(a)
                keys.append(ka)
            pts.append(b)
            keys.append(kb)
            cur_k = kb
            n2s.append(e['n2'] if _dot(e['n1'], flat) > 0.9995 else e['n1'])
        parts = [[0]]
        for j in range(1, len(chain)):
            if math.acos(max(-1.0, min(1.0, _dot(n2s[j - 1], n2s[j])))) > LOFT_TURN:
                parts.append([j])
            else:
                parts[-1].append(j)
        for part in parts:
            if len(part) < 2:
                for j in part:
                    used.discard(chain[j])
                continue
            j0, j1 = part[0], part[-1]
            out.append(dict(ids=[chain[j] for j in part], pts=pts[j0:j1 + 2], keys=keys[j0:j1 + 2],
                            n1=flat, n2s=[n2s[j] for j in part],
                            rs=_vertex_radii([edges[chain[j]]['r'] for j in part]), convex=edges[chain[0]]['convex'],
                            col=edges[chain[0]].get('col')))
    return out


def _vertex_radii(er):
    """Radius je Kettenpunkt aus den Kantenradien (Enden: Kante, innen: Minimum der beiden Nachbarn)."""
    n = len(er)
    return [er[0]] + [min(er[k - 1], er[k]) for k in range(1, n)] + [er[-1]]


def _loft_section(P, n1, N, r, convex):
    """Querschnitt (Keil-Polygon) und Kugelmittelpunkt an einem Kettenpunkt."""
    ca = max(-1.0, min(1.0, _dot(n1, N)))
    sg = 1.0 if convex else -1.0
    m = _sc(_add(n1, N), 1.0 / (1.0 + ca))
    C = _add(P, _sc(m, -r * sg))
    T1 = _add(C, _sc(n1, r * sg))
    T2 = _add(C, _sc(N, r * sg))
    phi = math.acos(ca)
    dist = r * math.tan(phi / 2)
    delta = max(0.4, 0.35 * dist)
    o1, o2 = _sc(n1, sg * delta), _sc(N, sg * delta)
    ud = _unit(_add(T2, _sc(P, -1.0)))
    T2e = _add(T2, _sc(ud, LOFT_EXT * r))       # ueber den Beruehrpunkt hinaus: Facettenreste mit abtragen
    poly = [C, T1, _add(T1, o1), _add(P, _add(o1, o2)), _add(T2e, o2), T2e]
    return poly, C, phi, N


def _basis(e):
    dc = e['dc']
    b1 = _unit(_add(e['n1'], _sc(dc, -_dot(e['n1'], dc))))
    return b1, _cross(dc, b1)


def _profile(e, r, N):
    """(Keil-Polygon, Kreis-Polygon) als 3D-Punkte relativ zur Kante."""
    n1, n2, u1, u2, phi = e['n1'], e['n2'], e['u1'], e['u2'], e['phi']
    dist = r * math.tan(phi / 2)
    sp = math.sin(phi)
    sg = 1.0 if e['convex'] else -1.0

    def vec(s):
        a, b = math.sin((1 - s) * phi) / sp, math.sin(s * phi) / sp
        return (n1[0] * a + n2[0] * b, n1[1] * a + n2[1] * b, n1[2] * a + n2[2] * b)
    T1, T2 = _sc(u1, dist), _sc(u2, dist)
    O = _add(T1, _sc(n1, -r * sg))
    delta = max(0.4, 0.35 * dist)
    out_dir1, out_dir2 = _sc(n1, sg * delta), _sc(n2, sg * delta)
    wedge = [O, T1, _add(T1, out_dir1), _add(out_dir1, out_dir2), _add(T2, out_dir2), T2]
    # Kreis: Bogen von T1 nach T2 fein, Rest grob (liegt im Material, ist nur Schutzbereich)
    arc = [_add(O, _sc(vec(k / float(N)), r * sg)) for k in range(N + 1)]
    # Rest des Kreises (Gegenseite): grob, liegt im Material und dient nur als Schutzbereich
    b1 = _unit(n1)
    b2 = _cross(e['dc'], b1)

    def ang(p):
        return math.atan2(_dot(p, b2) - _dot(O, b2), _dot(p, b1) - _dot(O, b1))
    a1, a2 = ang(arc[0]), ang(arc[-1])
    d = a2 - a1
    while d > math.pi:
        d -= 2 * math.pi
    while d <= -math.pi:
        d += 2 * math.pi
    sgn = 1.0 if d > 0 else -1.0
    total = 2 * math.pi - abs(d)
    rest_n = max(4, int(total / (math.pi / 6)))
    rest = []
    for k in range(1, rest_n):
        a = a2 + sgn * total * k / rest_n
        rest.append(_add(O, _add(_sc(b1, math.cos(a) * r), _sc(b2, math.sin(a) * r))))
    circle = arc + rest
    return wedge, circle, O, dist


def _axis_point(e, r, V):
    dist = r * math.tan(e['phi'] / 2)
    sg = 1.0 if e['convex'] else -1.0
    return _add(_add(V, _sc(e['u1'], dist)), _sc(e['n1'], -r * sg))


def _closest_to_lines(pts, dirs):
    """Punkt mit kleinstem Abstand zu allen Geraden (p_i + t d_i)."""
    A = np.zeros((3, 3))
    b = np.zeros(3)
    cen = np.mean(np.asarray(pts, dtype=float), axis=0)
    for p, d in zip(pts, dirs):
        d = np.asarray(d, dtype=float)
        P = np.eye(3) - np.outer(d, d)
        A += P
        b += P @ np.asarray(p, dtype=float)
    lam = 1e-3
    return np.linalg.solve(A + lam * np.eye(3), b + lam * cen)


FRAME = np.eye(3) if csg.HAVE_MANIFOLD else None


def _frame(polys):
    """Rechtshaendiges Achsenkreuz aus den groessten Flaechen (fuer das Kugelraster)."""
    areas = {}
    for p in polys:
        v = p.v
        a = 0.0
        ox, oy, oz = v[0]
        nx = ny = nz = 0.0
        for i in range(1, len(v) - 1):
            ax, ay, az = v[i][0] - ox, v[i][1] - oy, v[i][2] - oz
            bx, by, bz = v[i + 1][0] - ox, v[i + 1][1] - oy, v[i + 1][2] - oz
            nx += ay * bz - az * by
            ny += az * bx - ax * bz
            nz += ax * by - ay * bx
        a = 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)
        k = (round(p.n[0], 2) + 0.0, round(p.n[1], 2) + 0.0, round(p.n[2], 2) + 0.0)
        areas[k] = areas.get(k, 0.0) + a
    if not areas:
        return np.eye(3)
    ks = sorted(areas, key=lambda k: -areas[k])
    na = np.array(ks[0], dtype=float)
    na /= np.linalg.norm(na)
    nb = None
    for k in ks[1:]:
        v = np.array(k, dtype=float)
        v /= np.linalg.norm(v)
        if abs(v @ na) < 0.1:
            nb = v - (v @ na) * na
            nb /= np.linalg.norm(nb)
            break
    if nb is None:
        h = np.array([1.0, 0, 0]) if abs(na[0]) < 0.9 else np.array([0, 1.0, 0])
        nb = np.cross(na, h)
        nb /= np.linalg.norm(nb)
    nc = np.cross(na, nb)
    return np.stack([nb, nc, na], axis=1)          # Spalten = Achsen, z = groesste Flaeche


_LAT = {}


def _lattice(n):
    pts = _LAT.get(n)
    if pts is None:
        th = (math.pi / 2.0) / n
        out = {}
        for i in range(-n, n + 1):
            lat = i * th
            for j in range(4 * n):
                lon = j * th
                x, y, z = math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)
                out[(round(x, 9) + 0.0, round(y, 9) + 0.0, round(z, 9) + 0.0)] = (x, y, z)
        pts = np.array(list(out.values()))
        _LAT[n] = pts
    return pts


class _Builder:
    def __init__(self, colidx):
        self.colidx = colidx
        self.seg = SPHERE_SEG
        self._cache = {}        # gleiche Werkzeuge in den Pruef-Durchgaengen nicht neu bauen

    def _with_color(self, m, col):
        ci = self.colidx.setdefault(col, len(self.colidx))
        mesh = m.to_mesh()
        vp = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3]
        out = np.empty((len(vp), 4), dtype=np.float32)
        out[:, :3] = vp
        out[:, 3] = ci
        return mf.Manifold(mf.Mesh(vert_properties=out, tri_verts=np.asarray(mesh.tri_verts, dtype=np.uint32)))

    def prism(self, e, poly3, s0, s1, col):
        if s1 - s0 < 1e-6:
            return None
        key = ('p', tuple(tuple(round(x, 9) for x in q) for q in poly3), round(s0, 9), round(s1, 9), col,
               tuple(round(x, 9) for x in e['C0']), tuple(round(x, 9) for x in e['dc']))
        if key in self._cache:
            return self._cache[key]
        m = self._prism(e, poly3, s0, s1, col)
        self._cache[key] = m
        return m

    def _prism(self, e, poly3, s0, s1, col):
        b1, b2 = _basis(e)
        dc = e['dc']
        pts = np.array([(_dot(p, b1), _dot(p, b2)) for p in poly3], dtype=float)
        area = 0.0
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            area += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1]
        if abs(area) < 1e-10:
            return None
        if area < 0:
            pts = pts[::-1]
        m = mf.CrossSection([pts]).extrude(s1 - s0)
        o = _add(e['C0'], _sc(dc, s0))
        M = np.array([[b1[0], b2[0], dc[0], o[0]], [b1[1], b2[1], dc[1], o[1]], [b1[2], b2[2], dc[2], o[2]]],
                     dtype=float)
        m = m.transform(M)
        if m.is_empty():
            return None
        return self._with_color(m, col)

    def ball(self, c, r, col):
        key = ('b', round(float(c[0]), 9), round(float(c[1]), 9), round(float(c[2]), 9), round(r, 9), col, self.seg)
        m = self._cache.get(key)
        if m is None:
            m = self._cache[key] = self._ball(c, r, col)
        return m

    def _ball(self, c, r, col):
        if EXACT:
            # Raster aus Breiten-/Laengengraden im Abstand 90/N -> Profile in den Koordinatenebenen sind regelmaessige
            # 4N-Ecke (N=1: Oktaeder = Fase), Ecken werden ein regelmaessiges Kugelraster wie bei Tinkercad
            n = max(1, self.seg // 4)
            pts = (_lattice(n) @ FRAME.T) * (r * 0.999) + np.asarray(c, dtype=float)
            m = mf.Manifold.hull_points(pts)
            return self._with_color(m, col)
        m = mf.Manifold.sphere(r * 0.999, self.seg).translate([float(c[0]), float(c[1]), float(c[2])])
        return self._with_color(m, col)


def _union(ms):
    ms = [m for m in ms if m is not None]
    if not ms:
        return None
    return mf.Manifold.batch_boolean(ms, mf.OpType.Add) if len(ms) > 1 else ms[0]


def _mixed_corners(edges, idxs, vmap):
    """Ecken, an denen genau zwei konvexe Kanten (Rand) auf eine konkave Kante (Taschenecke) treffen.
    -> {Schluessel: dict(O=Achsenpunkt der Fuellung, a=Achsrichtung, V=Ecke, lst=[(i,end,away,Pt)])}"""
    out = {}
    conc = [e for e in edges if not e['convex']]
    if not conc:
        return out
    for key, lst in vmap.items():
        if len(lst) != 2:
            continue
        V = lst[0][3]
        for f in conc:
            Vf = None
            for P in (f['C0'], f['C1']):
                if math.dist(P, V) < 0.05:
                    Vf = P
            if Vf is None:
                continue
            ok = True
            for i, _, _, _ in lst:
                e = edges[i]
                if not any(_dot(nn, mm) > 0.999 for nn in (e['n1'], e['n2']) for mm in (f['n1'], f['n2'])):
                    ok = False
            if not ok:
                continue
            O = _axis_point(f, f['r'], Vf)
            out[key] = dict(O=O, a=f['dc'], V=V, lst=lst)
            break
    return out


def _revolve_bodies(B, edges, info, steps):
    """Rollkugel-Rundung um die Fuellung einer Taschenecke: Querschnitt (Keil und Kreis) der beiden Randkanten
    wird um die Achse der Fuellung gedreht. -> (Keile, Kreise, {i: Abstand der Tangentenstelle von der Ecke})"""
    O, a = np.asarray(info['O'], dtype=float), np.asarray(info['a'], dtype=float)
    a = a / np.linalg.norm(a)
    trims, secs = {}, []
    for i, end, away, Pt in info['lst']:
        e = edges[i]
        aw = np.asarray(away, dtype=float)
        s = float(np.dot(O - np.asarray(Pt, dtype=float), aw))
        L = math.dist(e['C0'], e['C1'])
        if s < 1e-6 or s > L - 1e-6:
            return None
        Q = np.asarray(Pt, dtype=float) + aw * s              # Tangentenstelle auf der Kante
        trims[i] = s
        N = max(1 if EXACT else 2, int(round(steps * e['phi'] / (math.pi / 2))))
        wedge, circle, _O, _d = _profile(e, e['r'], N)
        secs.append((Q, wedge, circle))
    x1 = secs[0][0] - O
    x1 = x1 - a * float(np.dot(x1, a))
    x2 = secs[1][0] - O
    x2 = x2 - a * float(np.dot(x2, a))
    if np.linalg.norm(x1) < 1e-9 or np.linalg.norm(x2) < 1e-9:
        return None
    x1, x2 = x1 / np.linalg.norm(x1), x2 / np.linalg.norm(x2)
    y1 = np.cross(a, x1)
    th = math.atan2(float(np.dot(x2, y1)), float(np.dot(x2, x1)))
    if th < 0:
        a = -a
        y1 = np.cross(a, x1)
        th = math.atan2(float(np.dot(x2, y1)), float(np.dot(x2, x1)))
    if th < 0.05 or th > math.pi + 0.05:
        return None
    Q, wedge, circle = secs[0]
    M = np.array([[x1[0], y1[0], a[0], O[0]], [x1[1], y1[1], a[1], O[1]], [x1[2], y1[2], a[2], O[2]]],
                 dtype=float)
    segs = max(4, int(round(4 * steps * (2 * math.pi) / (2 * math.pi))))

    def rev(poly3):
        pts = []
        for p in poly3:
            d = Q + np.asarray(p, dtype=float) - O
            pts.append((max(float(np.dot(d, x1)), 0.0), float(np.dot(d, a))))
        pts = np.asarray(pts, dtype=float)
        ar = 0.0
        for k in range(len(pts)):
            j = (k + 1) % len(pts)
            ar += pts[k][0] * pts[j][1] - pts[j][0] * pts[k][1]
        if abs(ar) < 1e-10:
            return None
        if ar < 0:
            pts = pts[::-1]
        m = mf.Manifold.revolve(mf.CrossSection([pts]), segs, math.degrees(th))
        if m.is_empty():
            return None
        return m.transform(M)
    return rev(wedge), rev(circle), trims


def _pass(A, edges, convex, steps, B, progress):
    """Ein Durchlauf fuer alle konvexen bzw. konkaven Kanten -> neues Manifold."""
    idxs = [i for i, e in enumerate(edges) if e['convex'] == convex]
    if not idxs:
        return A
    vmap = {}
    cn = _Canon()
    ekeys = {}
    for i in idxs:
        e = edges[i]
        ekeys[i] = (cn.key(e['C0']), cn.key(e['C1']))
        for end, (Pt, away) in enumerate(((e['C0'], e['dc']), (e['C1'], _sc(e['dc'], -1.0)))):
            vmap.setdefault(ekeys[i][end], []).append((i, end, away, Pt))
    # Taschenecken (zwei konvexe Randkanten + konkave Kante): Rotationskoerper statt Kugel/Huelle
    mixed, mixed_trim, rev_w, rev_c = {}, {}, [], []
    if convex and 'norev' not in F.DBG:
        for key, info in _mixed_corners(edges, idxs, vmap).items():
            try:
                res = _revolve_bodies(B, edges, info, steps)
            except Exception:   # noqa
                res = None
            if res is None or res[0] is None or res[1] is None:
                continue
            mixed[key] = info
            rev_w.append(B._with_color(res[0], edges[info['lst'][0][0]].get('col', None)))
            rev_c.append(B._with_color(res[1], edges[info['lst'][0][0]].get('col', None)))
            for i, end, _aw, _pt in info['lst']:
                mixed_trim[(i, end)] = res[2][i]
    # Kugelmittelpunkte an Verbindungsstellen
    centers = {}
    for key, lst in vmap.items():
        if len(lst) < 2 or key in mixed:
            continue
        pts = [_axis_point(edges[i], edges[i]['r'], Pt) for i, _, _, Pt in lst]
        dirs = [edges[i]['dc'] for i, _, _, _ in lst]
        try:
            centers[key] = _closest_to_lines(pts, dirs)
        except Exception:   # noqa
            centers[key] = np.mean(np.asarray(pts, dtype=float), axis=0)
    wedges, circles, balls = [], [], []
    wpoly = {}
    chain_edges = set()
    chain_caps = {}
    if 'noloft' not in F.DBG:
        for ch in _chains(edges, idxs, ekeys, vmap):
            try:
                pts, n2s, rs = ch['pts'], ch['n2s'], ch['rs']
                n0 = len(pts)
                if sum(math.dist(pts[k], pts[k + 1]) for k in range(n0 - 1)) / (n0 - 1) < LOFT_MINLEN * max(rs):
                    continue          # sehr feine Facettenketten: Kante-fuer-Kante-Verfahren ist hier sauberer
                n2s_ = ch['n2s']
                if len(n2s_) > 1:
                    turn = sum(math.acos(max(-1.0, min(1.0, _dot(n2s_[k], n2s_[k + 1])))) for k in range(len(n2s_) - 1))
                    if turn / (len(n2s_) - 1) < LOFT_MIN_TURN:
                        continue      # sanft gekruemmte Kette (z.B. Lochrand einer Kugel): die Gelenke der Einzelkanten
                        #               sind exakt, der Querschnitts-Loft wuerde hier Grate erzeugen
                seglen = [math.dist(pts[k], pts[k + 1]) for k in range(n0 - 1)]
                step_len = LOFT_STEP * (sum(rs) / len(rs))
                # Querschnitte nur etwa alle LOFT_STEP Radien (feine Facettenketten werden so geglaettet)
                sel = [0]
                acc = 0.0
                for k in range(1, n0):
                    acc += seglen[k - 1]
                    if acc >= step_len or k == n0 - 1:
                        sel.append(k)
                        acc = 0.0
                if len(sel) > 2 and sum(seglen[sel[-2]:sel[-1]]) < 0.5 * step_len:
                    sel.pop(-2)
                n_ = len(sel)
                secs, srs = [], []
                for j, k in enumerate(sel):
                    lo = sel[j - 1] if j > 0 else k
                    hi = sel[j + 1] if j < n_ - 1 else k
                    edge_ids = list(range(lo, hi)) if hi > lo else []
                    if j == 0:
                        edge_ids = list(range(k, sel[1]))
                    if j == n_ - 1:
                        edge_ids = list(range(sel[-2], k))
                    N = [0.0, 0.0, 0.0]
                    for e_ in edge_ids:
                        N = _add(tuple(N), _sc(n2s[e_], seglen[e_]))
                    N = _unit(N)
                    rk = min(rs[lo:hi + 1]) if hi >= lo else rs[k]
                    srs.append(rk)
                    secs.append(_loft_section(pts[k], ch['n1'], N, rk, ch['convex']) + (edge_ids,))
                if any(sc_[2] < 1e-3 or sc_[2] > math.pi - 0.05 for sc_ in secs):
                    continue
                # Loft nur, wenn die gemittelte Querschnittsebene die echten Facetten ausreichend genau trifft
                dev = 0.0
                for k, sc_ in enumerate(secs):
                    dist_k = srs[k] * math.tan(sc_[2] / 2)
                    for e_ in sc_[4]:
                        a_ = math.acos(max(-1.0, min(1.0, _dot(sc_[3], n2s[e_]))))
                        dev = max(dev, dist_k * a_)
                if dev > LOFT_DEV:
                    continue
                B.seg = _seg(steps, n_)
                balls_ch = [B.ball(sc_[1], srs[k_], ch['col']) for k_, sc_ in enumerate(secs)]
                lw, ls = [], []
                for k in range(n_ - 1):
                    h = mf.Manifold.hull_points(np.asarray(secs[k][0] + secs[k + 1][0], dtype=float))
                    if not h.is_empty() and h.volume() > 1e-12:
                        lw.append(B._with_color(h, ch['col']))
                    ls.append(mf.Manifold.batch_hull([balls_ch[k], balls_ch[k + 1]]))
                wedges.extend(lw)
                circles.extend(ls)
                chain_edges.update(ch['ids'])
                for k in (0, n_ - 1):
                    chain_caps.setdefault(ch['keys'][0 if k == 0 else -1], []).append(secs[k][0])
            except Exception:   # noqa
                continue
    B.seg = _seg(steps, len(centers))
    tube = []
    for n_, i in enumerate(idxs):
        if i in chain_edges:
            continue
        e = edges[i]
        r = e['r']
        L = math.dist(e['C0'], e['C1'])
        phi = e['phi']
        N = max(1 if EXACT else 2, int(round(steps * phi / (math.pi / 2))))
        wedge, circle, O, dist = _profile(e, r, N)
        wpoly[i] = wedge
        s0w, s1w, s0c, s1c = 0.0, L, 0.0, L
        O0 = _axis_point(e, r, e['C0'])
        for end in (0, 1):
            Pt = e['C0'] if end == 0 else e['C1']
            key = ekeys[i][end]
            if (i, end) in mixed_trim:          # Rand-Ende: Gerade endet an der Tangentenstelle des Bogens
                sv = mixed_trim[(i, end)]
                if end == 0:
                    s0w = s0c = sv
                else:
                    s1w = s1c = L - sv
                continue
            if key not in centers:
                continue
            away_i = e['dc'] if end == 0 else _sc(e['dc'], -1.0)
            ext = dist if (len(vmap[key]) >= 3 and 'noext' not in F.DBG) else 0.0
            for j, _, aw, _p in vmap[key]:
                if j == i:
                    continue
                ej = edges[j]
                for nn, uu in ((e['n1'], e['u1']), (e['n2'], e['u2'])):
                    if any(_dot(nn, m_) > 0.999 for m_ in (ej['n1'], ej['n2'])):
                        if 'reflex' in F.DBG and _dot(aw, uu) < -1e-6:
                            ext = 0.0
            t = _dot(_add(tuple(centers[key]), _sc(O0, -1.0)), e['dc'])
            t = min(max(t, 0.0), L)
            if end == 0:
                s0w = -ext
                s0c = t
            else:
                s1w = L + ext
                s1c = t
        col = e.get('col', None)
        w = B.prism(e, wedge, s0w, s1w, col)
        if (L < TUBE_LEN * r or ekeys[i][0] in centers or ekeys[i][1] in centers) and not ('notube' in F.DBG):
            # kurze Kante (Facettenkette): durchgehende Kugelroehre statt eigener Zylinder -> keine Wuelste
            k0, k1 = ekeys[i]
            cA = centers.get(k0)
            cB = centers.get(k1)
            cA = _axis_point(e, r, e['C0']) if cA is None else tuple(cA)
            cB = _axis_point(e, r, e['C1']) if cB is None else tuple(cB)
            tube.append((cA, cB, r, col))
            c = None
        else:
            c = B.prism(e, circle, s0c, s1c, col)
        if w is not None:
            wedges.append(w)
        if c is not None:
            circles.append(c)
        if progress and n_ % 8 == 0:
            progress(n_, len(idxs))
    for cA, cB, rr, col in tube:
        try:
            h = mf.Manifold.batch_hull([B.ball(cA, rr, col), B.ball(cB, rr, col)])
            if not h.is_empty():
                circles.append(h)
        except Exception:   # noqa
            pass
    for key, C in ([] if 'noball' in F.DBG else centers.items()):
        lst = vmap[key]
        r = min(edges[i]['r'] for i, _, _, _ in lst)
        balls.append(B.ball(C, r, edges[lst[0][0]].get('col', None)))
    # Gelenke aus genau zwei Kanten: konvexe Huelle der beiden Keil-Endflaechen schliesst die Luecke der Kurve
    wedges.extend(rev_w)
    circles.extend(rev_c)
    for key, lst in vmap.items():
        if key in mixed:
            continue
        plain = [x for x in lst if x[0] not in chain_edges]
        sets = len(plain) + len(chain_caps.get(key, []))
        if sets < 2 or 'nohull' in F.DBG:
            continue
        pts = []
        for i, _, _, Pa in plain:
            pts.extend(_add(Pa, p) for p in wpoly[i])
        for cap in chain_caps.get(key, []):
            pts.extend(cap)
        i = lst[0][0]
        try:
            h = mf.Manifold.hull_points(np.asarray(pts, dtype=float))
        except Exception:   # noqa
            continue
        if h.is_empty() or h.volume() < 1e-9:
            continue
        wedges.append(B._with_color(h, edges[i].get('col', None)))
    W = _union(wedges)
    S = _union(circles + balls)
    if W is None:
        return A
    cut = W - S if S is not None else W
    if 'noclip' not in F.DBG:
        # Sicherung gegen Ausreisser: das Werkzeug darf nur in der Umgebung der gerundeten Kanten wirken (Kapseln mit der Breite
        # der Rundung). Bei STL-Netzen koennen Gelenk-Huellen/Lofts an ungluecklichen Eckpunkten riesig werden und sonst weit
        # entfernt Material wegschneiden (Loecher) oder anbauen (Zacken) - beides wuerde gedruckt.
        caps = []
        for i in idxs:
            e = edges[i]
            ph = min(e['phi'], math.radians(170))
            reach = 1.25 * max(e['r'] * math.tan(ph / 2.0), e['r']) + 0.02
            try:
                caps.append(mf.Manifold.batch_hull([mf.Manifold.sphere(reach, 8).translate(tuple(e['C0'])),
                                                    mf.Manifold.sphere(reach, 8).translate(tuple(e['C1']))]))
            except Exception:   # noqa
                continue
        if caps:
            cut = cut ^ mf.Manifold.batch_boolean(caps, mf.OpType.Add)
    return A - cut if convex else A + cut


TAPER_BELOW = float(__import__('os').environ.get('HC_TB', '0'))     # 0 = aus (erzeugte Treppenstufen)
TAPER_SLOPE = float(__import__('os').environ.get('HC_TS', '0.6'))   # max. Radiusaenderung je mm Kettenweg


def _taper(edges, r):
    """Radien benachbarter Kanten duerfen sich nur langsam aendern (weiches Auslaufen an engen Stellen)."""
    cn = _Canon()
    vm = {}
    for i, e in enumerate(edges):
        for k in (cn.key(e['C0']), cn.key(e['C1'])):
            vm.setdefault(k, []).append(i)
    mids = [tuple((a + b) / 2.0 for a, b in zip(e['C0'], e['C1'])) for e in edges]
    pairs = set()
    for lst in vm.values():
        for a in lst:
            for b in lst:
                if a < b:
                    pairs.add((a, b))
    pairs = [(a, b, math.dist(mids[a], mids[b])) for a, b in pairs]
    for _ in range(60):
        changed = False
        for a, b, d in pairs:
            ra, rb = edges[a]['r'], edges[b]['r']
            if ra > rb + TAPER_SLOPE * d + 1e-9:
                edges[a]['r'] = rb + TAPER_SLOPE * d
                changed = True
            elif rb > ra + TAPER_SLOPE * d + 1e-9:
                edges[b]['r'] = ra + TAPER_SLOPE * d
                changed = True
        if not changed:
            break


SPLIT_LEN = float(__import__('os').environ.get('HC_SL', '2.5'))      # Stuecklaenge in Radien


def _split_long(edges, r):
    """Teilt lange Kanten in Stuecke, damit der Radius entlang der Kante weich variieren kann."""
    out = []
    for gi, e in enumerate(edges):
        L = math.dist(e['C0'], e['C1'])
        n = int(min(40, math.ceil(L / (SPLIT_LEN * r)))) if L > 1.5 * SPLIT_LEN * r else 1
        if n <= 1:
            e['grp'] = gi
            out.append(e)
            continue
        for k in range(n):
            a = tuple(e['C0'][i] + (e['C1'][i] - e['C0'][i]) * k / n for i in range(3))
            b = tuple(e['C0'][i] + (e['C1'][i] - e['C0'][i]) * (k + 1) / n for i in range(3))
            ne = dict(e)
            ne['C0'], ne['C1'], ne['grp'] = a, b, gi
            out.append(ne)
    return out


def _tri_arrays(polys):
    tri = []
    for p in polys:
        v = p.v
        for i in range(1, len(v) - 1):
            tri.append((v[0], v[i], v[i + 1]))
    return np.asarray(tri, dtype=float).reshape(-1, 3, 3)


def _points_to_tris(P, T, tol=1.0):
    """Abstand der Punkte P (m,3) zur Oberflaeche aus Dreiecken T (n,3,3), auf tol gedeckelt (Vollsuche ueber die
    Ebenenabstaende, nur die wenigen nahen Dreiecke werden exakt geprueft)."""
    P = np.asarray(P, dtype=float)
    A, B, C = T[:, 0], T[:, 1], T[:, 2]
    n = np.cross(B - A, C - A)
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-14
    A, B, C, n, ln = A[ok], B[ok], C[ok], n[ok], ln[ok]
    n = n / ln[:, None]
    best = np.full(len(P), tol)
    for lo in range(0, len(P), 256):
        p = P[lo:lo + 256]
        dpl = p @ n.T - (A * n).sum(1)[None, :]
        mi, ti = np.nonzero(np.abs(dpl) < tol)
        if len(mi) == 0:
            continue
        pp = p[mi]
        Ai, Bi, Ci, ni = A[ti], B[ti], C[ti], n[ti]
        d = np.abs(dpl[mi, ti])
        q = pp - ni * (dpl[mi, ti])[:, None]

        def seg(a, b):
            ab = b - a
            t_ = np.clip(((pp - a) * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-18), 0.0, 1.0)
            return np.linalg.norm(pp - (a + ab * t_[:, None]), axis=-1)
        v0, v1, v2 = Bi - Ai, Ci - Ai, q - Ai
        d00, d01, d11 = (v0 * v0).sum(-1), (v0 * v1).sum(-1), (v1 * v1).sum(-1)
        d20, d21 = (v2 * v0).sum(-1), (v2 * v1).sum(-1)
        den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
        bv = (d11 * d20 - d01 * d21) / den
        bw = (d00 * d21 - d01 * d20) / den
        inside = (bv >= 0) & (bw >= 0) & (bv + bw <= 1)
        dist = np.where(inside, d, np.minimum(np.minimum(seg(Ai, Bi), seg(Bi, Ci)), seg(Ci, Ai)))
        np.minimum.at(best, lo + mi, dist)
    return best


def _edge_fit_errors(polys, edges, r_of):
    """Abweichung der Beruehrpunkte T1/T2 (Mitte jeder Kante, Abstand r*tan(phi/2) in den Flaechen) von der echten
    Oberflaeche: ist eine Flaeche kuerzer/gebogen, trifft die Rollkugel dort nicht die Ebene (Rundung bekaeme
    eine Stufe). -> Liste der Fehler je Kante (mm)."""
    if not edges:
        return []
    T = _tri_arrays(polys)
    pts = []
    for e in edges:
        M = tuple((e['C0'][k] + e['C1'][k]) / 2 for k in range(3))
        d = r_of(e) * math.tan(e['phi'] / 2)
        pts.append(_add(M, _sc(e['u1'], d)))
        pts.append(_add(M, _sc(e['u2'], d)))
    D = _points_to_tris(np.asarray(pts, dtype=float), T, tol=2.0 * max(r_of(e) for e in edges))
    return [float(max(D[2 * i], D[2 * i + 1])) for i in range(len(edges))]


def _assign_radii(edges, r, polys):
    """Radien (Einheitsradius, nur sehr spitze Kanten einzeln kleiner) und Farben je Kante setzen."""
    loc = _locals(edges, r, 0.02 if len(edges) < 40 else max(0.02, 0.12 * r))
    vals = sorted(v for v in loc if v is not None)
    r_g = r
    if vals:
        k_ = int(0.25 * len(vals)) if len(vals) >= 40 else 0
        r_g = max(0.05, min(r, 0.45 * vals[k_]))
    cn0 = _Canon()
    deg = {}
    for e in edges:
        e['_k0'], e['_k1'] = cn0.key(e['C0']), cn0.key(e['C1'])
        deg[e['_k0']] = deg.get(e['_k0'], 0) + 1
        deg[e['_k1']] = deg.get(e['_k1'], 0) + 1
    per_edge = TAPER_SLOPE > 0 and 'uniform' not in F.DBG and (r_g < TAPER_BELOW * r or 'taper' in F.DBG)
    for e, l_ in zip(edges, loc):
        re_ = r_g
        if per_edge:
            re_ = max(0.05, min(r, 0.45 * l_)) if l_ is not None else r
        t_ = math.tan(e['phi'] / 2)
        if l_ is not None and t_ > 1.5:
            re_ = max(0.05, min(re_, 0.45 * l_ / t_))
        if t_ > 1.5 and ACUTE_LEN > 0 and (deg[e['_k0']] >= 3 or deg[e['_k1']] >= 3):
            # spitze Kante an einer Mehrfach-Ecke: Beruehrungslaenge darf die Kante nicht ueberragen
            re_ = max(0.05, min(re_, ACUTE_LEN * math.dist(e['C0'], e['C1']) / t_))
        e['r'] = re_
        e['col'] = e.get('col') or polys[0].col
    if per_edge:
        _taper(edges, r)
    if any(e['r'] < 0.95 * r for e in edges):
        F.LAST['clamped'] = True


def drop_seams(edges, r):
    """Nahtstellen einer STL: dieselbe Kante mehrfach (z. B. konvex UND konkav - zwei Teile mit innenliegenden Flaechen
    aneinandergesetzt). Dort ist eine Rundung nicht eindeutig (Dellen/Laschen) -> diese Kanten und ihre Nachbarn (1 mm bzw. 3 r)
    weglassen. -> (Kanten, Anzahl doppelter Kanten)"""
    from scipy.spatial import cKDTree
    dupi = set()
    if len(edges) > 1:
        Ca = np.asarray([e['C0'] for e in edges], dtype=float)
        Cb = np.asarray([e['C1'] for e in edges], dtype=float)
        Mi = 0.5 * (Ca + Cb)
        for i, j in cKDTree(Mi).query_pairs(0.02):
            if ((np.linalg.norm(Ca[i] - Ca[j]) < 0.02 and np.linalg.norm(Cb[i] - Cb[j]) < 0.02) or
                    (np.linalg.norm(Ca[i] - Cb[j]) < 0.02 and np.linalg.norm(Cb[i] - Ca[j]) < 0.02)):
                dupi.update((i, j))
    dup = len(dupi)
    if dup:
        seam = np.asarray([q for i in dupi for q in (edges[i]['C0'], edges[i]['C1'])], dtype=float)
        st_ = cKDTree(seam)
        near = max(1.0, 3.0 * r)                         # auch die Nachbarkanten an der Naht scharf lassen
        edges = [e for e in edges if st_.query(e['C0'])[0] > near and st_.query(e['C1'])[0] > near]
    return edges, dup


def round_edges2(polys, r, min_deg=22.0, progress=None, steps=8, exact=False):
    """-> (CPoly-Liste, Anzahl Kanten) oder None (dann altes Verfahren verwenden)."""
    if not csg.HAVE_MANIFOLD or not polys:
        return None
    global EXACT, FRAME
    EXACT = bool(exact)
    FRAME = _frame(polys) if exact else np.eye(3)
    steps = max(1 if exact else 2, int(steps))
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    v0 = A.volume()
    edges = F.find_sharp_edges(polys, min_deg)
    for thr in (30.0, 40.0, 50.0, 60.0):
        if len(edges) <= F.MAX_EDGES:
            break
        min_deg = thr
        edges = F.find_sharp_edges(polys, thr)
    F.LAST['min_deg'] = min_deg
    F.LAST['r'] = r
    F.LAST['clamped'] = False
    if 'merge' in F.DBG:
        edges = _merge_chains(edges, r)
    # Nahtstellen einer STL: dieselbe Kante mehrfach (z. B. konvex UND konkav - zwei Teile mit innenliegenden Flaechen aneinander-
    # gesetzt). Dort ist eine Rundung nicht eindeutig (erzeugt Dellen/Laschen) -> diese Kanten bleiben scharf
    edges, dup = drop_seams(edges, r)
    F.LAST['seam'] = dup
    if not edges:
        return list(polys), 0
    if exact:
        # nur einfache Formen: keine spitzen Kanten, nicht zu viele Kanten. Spitze KONKAVE Kanten (Schnittkurve Kegel/Wand bei
        # zusammengefuegten Grundformen) bleiben scharf statt das ganze Verfahren abzubrechen
        if DROP_BAD_CONCAVE:
            nb = len(edges)
            edges = [e for e in edges if e['convex'] or e['phi'] <= math.radians(CONCAVE_MAX_DEG)]
            F.LAST['concave_sharp'] = nb - len(edges)
            if not edges:
                return list(polys), 0
        if len(edges) > MAX_EXACT or any(e['phi'] > math.radians(138) for e in edges):
            return None
    if TAPER_SLOPE > 0 and 'uniform' not in F.DBG and 'split' in F.DBG and len(edges) <= 150:
        edges = _split_long(edges, r)
    _assign_radii(edges, r, polys)
    if exact and 'nofit' not in F.DBG:
        # Beruehren die Rollkugeln die echten Flaechen? (kurze/gebogene Flaechen, Ueberhang an runden Raendern):
        # sonst bleibt unter der Rundung eine Stufe -> dann das Abstandsfeld-Verfahren verwenden
        errs = _edge_fit_errors(polys, edges, lambda e: e['r'])
        if DROP_BAD_CONCAVE:
            nb = len(edges)
            kept = [(e, x) for e, x in zip(edges, errs) if e['convex'] or x <= FIT_REL * e['r'] + FIT_ABS]
            edges, errs = [k[0] for k in kept], [k[1] for k in kept]
            F.LAST['concave_sharp'] = F.LAST.get('concave_sharp', 0) + nb - len(edges)
            if not edges:
                return list(polys), 0
        if sum(1 for e, x in zip(edges, errs) if x > FIT_REL * e['r'] + FIT_ABS) > 0.02 * len(edges):
            return None
    # Aufloesung begrenzen (Dreiecksbudget)
    st = steps
    while st > 4 and len(edges) * st * 6 > BUDGET:
        st = max(4, int(st * 0.7))
    B = _Builder(colidx)
    # Formtreue-Pruefung (hc.meshcheck): jeder Punkt einer echten Rollkugel-Rundung liegt hoechstens r vom Original entfernt.
    # Weiter entfernte Punkte = Artefakte (Zacken, Loecher, zerknitterte Gelenkstuecke an Facettenstreifen einer STL): die Kanten
    # dort bleiben scharf, neu rechnen.
    from . import meshcheck
    T0 = meshcheck.tris_of(polys) if 'nocheck' not in F.DBG else None
    V0 = T00 = None
    if T0 is not None:
        m0 = A.to_mesh()
        V0, T00 = np.asarray(m0.vert_properties)[:, :3], np.asarray(m0.tri_verts)      # Original (Faltkanten dort sind erlaubt)
    skipped = 0
    skipped_e = []
    work = list(edges)
    for _round in range(10):
        try:
            A1 = _pass(A, work, False, st, B, None)
            A2 = _pass(A1, work, True, st, B, progress)
        except Exception:       # noqa
            return None
        if A2.status() != mf.Error.NoError or A2.is_empty():
            return None
        if T0 is None or not work:
            break
        rmax = max(e['r'] for e in work)
        # gepruefte Geometrie = die, die spaeter weiterverwendet wird (Rueckweg ueber CPoly/float32 wie in der CSG)
        try:
            m2 = csg._to_manifold(csg._from_manifold(A2, [None] * max(1, len(colidx))), {}).to_mesh()
        except Exception:   # noqa
            m2 = A2.to_mesh()
        Xr = np.asarray(m2.vert_properties)[:, :3]
        bad = meshcheck.far_points(T0, Xr, 1.05 * rmax + 0.02)
        Fp = meshcheck.new_folds(Xr, np.asarray(m2.tri_verts), V0, T00)      # nur neue Falten
        # angebautes Material (Ergebnis minus Original) ist nur an konkaven Kanten erlaubt (Auffuellen); sonst Zaehne/Laschen
        try:
            conc = [e for e in work if not e['convex']]
            add = A2 - A
            for piece in (add.decompose() if not add.is_empty() and add.volume() > 1e-3 else []):
                if piece.volume() < 1e-3:
                    continue                            # Rechenrauschen der Booleschen Operationen (< 0,001 mm3)
                pv = np.asarray(piece.to_mesh().vert_properties)[:, :3]
                ok_piece = False
                if conc:
                    C0 = np.asarray([e['C0'] for e in conc], dtype=float)
                    C1 = np.asarray([e['C1'] for e in conc], dtype=float)
                    dv = C1 - C0
                    t = np.clip(np.einsum('ijk,jk->ij', pv[:, None, :] - C0[None], dv) / np.maximum((dv * dv).sum(1), 1e-30)[None], 0, 1)
                    dist = np.linalg.norm(pv[:, None, :] - (C0[None] + t[..., None] * dv[None]), axis=2).min(1)
                    ok_piece = float(dist.max()) <= 1.5 * rmax + 0.05
                if not ok_piece:
                    Fp = np.concatenate([Fp.reshape(-1, 3), pv.mean(0)[None]]) if len(Fp) else pv.mean(0)[None]
        except Exception:   # noqa
            pass
        if not len(bad) and not len(Fp):
            break
        Xb = np.concatenate([Xr[bad], Fp]) if len(Fp) else Xr[bad]
        # je Problemstelle nur die naechstgelegene(n) Kante(n) scharf lassen - nicht alle Kanten in der Naehe (sonst bleiben lange
        # Kanten scharf, die nur an einer Falte vorbeilaufen)
        S0 = np.asarray([e['C0'] for e in work], dtype=float)
        S1 = np.asarray([e['C1'] for e in work], dtype=float)
        Dv = S1 - S0
        DD = np.maximum((Dv * Dv).sum(1), 1e-30)
        drop = set()
        for q in range(0, len(Xb), 256):
            Xq = Xb[q:q + 256]
            t = np.clip(np.einsum('ijk,jk->ij', Xq[:, None, :] - S0[None], Dv) / DD[None], 0, 1)
            dist = np.linalg.norm(Xq[:, None, :] - (S0[None] + t[..., None] * Dv[None]), axis=2)
            dmin = dist.min(1)
            for k in range(len(Xq)):
                if dmin[k] < 10.0:
                    drop.update(np.nonzero(dist[k] <= dmin[k] + 0.05)[0].tolist())
        keep = []
        for k, e in enumerate(work):
            if k in drop:
                skipped += 1
                skipped_e.append((tuple(e['C0']), tuple(e['C1'])))
            else:
                keep.append(e)
        if __import__('os').environ.get('HC_DBG_CHECK'):
            print('Pruefrunde', _round, 'zu weit', len(bad), 'neue Falten', len(Fp), 'Kanten', len(work), '->', len(keep))
        if len(keep) == len(work):
            break                                       # Ursache nicht zuordenbar: so lassen
        work = keep
    F.LAST['skipped'] = skipped
    F.LAST['skipped_edges'] = skipped_e
    edges = work if work else edges
    v1 = A2.volume()
    if not (0.35 * v0 < v1 < 1.4 * v0):
        return None
    if SIMPLIFY > 0:
        try:     # winzige Splitter/Haarlinien und ueberfluessige Teilflaechen zusammenfassen
            A2 = A2.simplify(SIMPLIFY * min(max(e['r'] for e in edges), 6.0))
        except Exception:   # noqa
            pass
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    return csg._from_manifold(A2, colors), len(edges)


CORNER_LEN = float(__import__('os').environ.get('HC_CL', '4.0'))    # Laenge der Eckenrundung in Radien
CORNER_SEG = int(__import__('os').environ.get('HC_CS', '4'))      # Teilstuecke je Kante (Radius laeuft aus)


_INDEX = [None, None, None]       # zuletzt benutzte Kantenliste und ihre Knoten (die Maus fragt fuer dieselbe Liste immer wieder)


LUECKE = 0.17            # mm: so grosse Luecken im Rand ueberbrueckt die Kette (Ecken aus Stuecken, die einzeln zu kurz fuer eine Kante sind)


def _nachbarn(edges):
    """-> Funktion Knoten -> [andere Knoten im Abstand bis LUECKE] (Suchbaum je Kantenliste nur einmal)"""
    ort = _index(edges)[6]
    if _INDEX[2] is None or _INDEX[2][0] is not edges:
        from scipy.spatial import cKDTree
        k = list(ort)
        _INDEX[2] = (edges, k, cKDTree(np.asarray([ort[q] for q in k], dtype=np.float64)))
    _e, k, baum = _INDEX[2]
    return lambda v: [k[q] for q in baum.query_ball_point(ort[v], LUECKE) if k[q] != v]


def _index(edges):
    """-> (Knotenpaar je Kante, {Knoten: [Kanten]}, Laengen, Raumdiagonale, Laengen der geraden Zuege, {Knoten: [Splitter]}) - je
    Kantenliste nur einmal gerechnet. Schnittrechnungen zerlegen einen Rand in Stuecke; solche unter 0,03 mm fallen mit beiden Enden in
    EINEN Knoten: diese Splitter stehen nicht in der Knotenliste (die Kette laeuft ueber sie hinweg und nimmt sie mit). Gerader Zug =
    hintereinander liegende Stuecke derselben Richtung (seit 0.168.0)."""
    if _INDEX[0] is edges and len(_INDEX[1][0]) == len(edges):
        return _INDEX[1]
    cn = _Canon()
    keys, ends, split = [], {}, {}
    for i, e in enumerate(edges):
        k = (cn.key(e['C0']), cn.key(e['C1']))
        keys.append(k)
        if k[0] == k[1]:
            ends.setdefault(k[0], [])
            split.setdefault(k[0], []).append(i)
            continue
        for kk in k:
            ends.setdefault(kk, []).append(i)
    L = [math.dist(e['C0'], e['C1']) for e in edges]
    if edges:
        A = np.asarray([(e['C0'], e['C1']) for e in edges], dtype=np.float64).reshape(-1, 3)
        diag = float(np.linalg.norm(A.max(0) - A.min(0)))
    else:
        diag = 0.0
    zug = list(range(len(edges)))

    def wurzel(i):
        while zug[i] != i:
            zug[i] = zug[zug[i]]
            i = zug[i]
        return i
    ort = {}
    for i, e in enumerate(edges):
        ort.setdefault(keys[i][0], e['C0'])
        ort.setdefault(keys[i][1], e['C1'])
    hat = [v for v in ends if ends[v]]
    paare = [(v, v) for v in hat if len(ends[v]) > 1]
    if len(hat) > 1:                                        # auch ueber Luecken im Rand hinweg
        from scipy.spatial import cKDTree
        paare += [(hat[a], hat[b]) for a, b in cKDTree(np.asarray([ort[v] for v in hat], dtype=np.float64)).query_pairs(LUECKE)]
    for v, u in paare:
        if len(ends[v]) + len(ends[u]) > 24:                # (Spitze eines Faechers)
            continue
        for x in ends[v]:
            for y in ends[u]:
                if x == y or (v == u and x > y) or L[x] < 1e-9 or L[y] < 1e-9 or edges[x]['convex'] != edges[y]['convex']:
                    continue
                a, b = edges[x], edges[y]
                c = sum((a['C1'][q] - a['C0'][q]) * (b['C1'][q] - b['C0'][q]) for q in range(3)) / (L[x] * L[y])
                if (keys[x][0] == v) == (keys[y][0] == u):  # beide beginnen (oder enden) hier: hintereinander = entgegengesetzt
                    c = -c
                if c > 0.9994:                              # < 2 Grad
                    zug[wurzel(x)] = wurzel(y)
    ges = {}
    for i in range(len(edges)):
        ges[wurzel(i)] = ges.get(wurzel(i), 0.0) + L[i]
    Z = [ges[wurzel(i)] for i in range(len(edges))]
    _INDEX[0], _INDEX[1] = edges, (keys, ends, L, diag, Z, split, ort)
    return _INDEX[1]


def pick_chain_smooth(edges, i0, max_turn=35.0, max_dphi=35.0):
    """'Intelligente' Kantenkette (wie Blenders Loop-Auswahl entlang der Kantenrichtung): folgt dem Kantenzug ueber Eckpunkte, solange
    die Richtung hoechstens max_turn Grad abknickt, der Kantenknick aehnlich bleibt (max_dphi) und konvex/konkav gleich ist - ohne
    Laengenregel, daher auch ueber kleine Knicke/Zwischenstuecke einer STL hinweg (z. B. lange Kante - 0,2-mm-Stueck - lange Kante).
    An Verzweigungen die am geradesten weiterlaufende Kante; Quaderecken (90 Grad Richtungswechsel) beenden die Kette."""
    keys, ends, _L, _diag, zug, split, ort = _index(edges)
    nahe = _nachbarn(edges)

    def direction(i, v):
        a, b = edges[i]['C0'], edges[i]['C1']
        if keys[i][0] == v:
            d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        else:
            d = (a[0] - b[0], a[1] - b[1], a[2] - b[2])
        n_ = math.sqrt(sum(x * x for x in d)) or 1.0
        return tuple(x / n_ for x in d)
    cmax = math.cos(math.radians(max_turn))

    def gemeinsam(i, m):                                    # teilen sich die beiden Kanten eine ebene Flaeche?
        return max(sum(x * y for x, y in zip(p, q)) for p in (edges[i]['n1'], edges[i]['n2']) for q in (edges[m]['n1'], edges[m]['n2'])) > 0.999

    def voraus(v, u, dv):                                   # liegt u in Laufrichtung vor v? (nicht die Nachbarfacette nebenan)
        d = [b - a for a, b in zip(ort[v], ort[u])]
        return sum(x * y for x, y in zip(d, dv)) >= 0.8 * math.sqrt(sum(x * x for x in d))

    def lauf(laengen):
        chain, gleich = {i0}, {}
        todo = [(i0, 0), (i0, 1)]

        def weiter(c, v, dv, luecke):
            """beste Fortsetzung der Kante c (Ankunftsrichtung dv) unter den Kanten am Knoten v"""
            best = None
            for m in ends.get(v, ()):
                if m == c or m in chain:
                    continue
                em = edges[m]
                # Knick mit der angeklickten Kante vergleichen (nicht mit dem Nachbarstueck) - sonst wandert die Kette ueber Uebergaenge
                if em['convex'] != edges[i0]['convex'] or abs(math.degrees(em['phi'] - edges[i0]['phi'])) > max_dphi:
                    continue
                if luecke and not gemeinsam(c, m):
                    continue
                dout = direction(m, v)
                cs = dout[0] * dv[0] + dout[1] * dv[1] + dout[2] * dv[2]     # 1 = gerade weiter
                if cs < cmax:
                    continue
                # fast gerade weiter (<= 15 Grad): beliebige Laengen (kleine Knicke/Zwischenstuecke); staerkere Biegung nur zwischen
                # aehnlich langen Stuecken (sonst liefe eine lange Kante z. B. in die Profilboegen einer Rundung hinein)
                if cs < math.cos(math.radians(15.5)):       # (etwas ueber 15: genau 15 Grad kommt haeufig vor)
                    la, lb = zug[c], zug[m]                 # (gerade Zuege: ein Stueck kann in Splitter zerlegt sein)
                    if laengen and max(la, lb) > 4.0 * max(min(la, lb), 1e-9):
                        continue
                if best is None or cs > best[0]:
                    best = (cs, m, v)
            return best
        while todo:
            c, end = todo.pop()
            v = keys[c][end]
            dv = direction(c, keys[c][1 - end])             # Richtung, in der die Kette in v ankommt (von der anderen Seite her)
            best = weiter(c, v, dv, False)
            if best is None and not any(m in chain and m != c for m in ends.get(v, ())):
                w = [q for q in (weiter(c, u, dv, True) for u in nahe(v) if u not in keys[c] and voraus(v, u, dv)) if q]
                if w:                                       # Luecke im Rand: das naechste Stueck, nicht ein gleich gerades dahinter
                    gut = max(w)[0] - 0.02
                    best = min((q for q in w if q[0] >= gut), key=lambda q: math.dist(ort[v], ort[q[2]]))
                    gleich[best[2]] = gleich.get(v, v)
                elif i0 in chain and len(chain) > 2:        # schliesst sich der Rand ueber eine Luecke hinweg?
                    for u in nahe(v):
                        if u not in keys[c] and voraus(v, u, dv) and any(m in chain and m != c for m in ends.get(u, ())):
                            gleich[u] = gleich.get(v, v)
            if best is not None:
                m, v = best[1], best[2]
                chain.add(m)
                todo.append((m, 1 if keys[m][0] == v else 0))
        return chain, gleich

    chain, _g = lauf(True)
    # grob geteilte runde Ecken (4 Stuecke je Viertelkreis = 22,5 Grad): die Laengenregel haelt dort an. Laeuft der Rand ohne sie einmal
    # ganz herum, ist es der Rand EINER Flaeche mit runden Ecken - dann gilt der ganze (Profilboegen einer Rundung schliessen sich nicht)
    rund, gleich = lauf(False)
    if len(rund) > len(chain):
        grad = {}
        for c in rund:
            for v in keys[c]:
                v = gleich.get(v, v)
                grad[v] = grad.get(v, 0) + 1
        if all(g == 2 for g in grad.values()):
            chain = rund
    # Splitter des Randes dazunehmen
    for v in {v for c in list(chain) for v in keys[c]}:
        for u in [v] + (nahe(v) if split else []):
            chain.update(m for m in split.get(u, ()) if edges[m]['convex'] == edges[i0]['convex'] and gemeinsam(i0, m)
                         and abs(math.degrees(edges[m]['phi'] - edges[i0]['phi'])) <= max_dphi)
    return sorted(chain)


def pick_ecken(edges, i0, chosen, chain, max_turn=31.0):
    """Klick auf die Kante i0 des scharfen Ausgangsnetzes, wenn schon Kanten gerundet sind (chosen = {Index: (Radius, Schritte)}): Der Rand
    einer ebenen Flaeche laeuft an einer Ecke glatt weiter, sobald dort die QUERKANTE gerundet ist (Quader: erst die senkrechten Kanten,
    dann oben). Die Kette allein endet an der scharfen Ecke des Ausgangsnetzes. chain(i) = Kette am Ausgangsnetz.
    -> (Menge der Kanten, [(Ecke, Normale der Flaeche, Querkante, Kante davor, Kante danach)])
    Weiter geht es, wenn der Rand so ganz herum fuehrt, sonst nur an waagerechten Flaechen: Eine einzelne runde Ecke ist zweideutig -
    nach EINER gerundeten Oberkante eines Wuerfels laeuft auch der Rand der SEITE glatt weiter, und die naechste Oberkante naehme die
    senkrechte Kante mit (so in 0.167.0). (seit 0.170.1)"""
    keys, ends, L, _diag, _zug, _split, ort = _index(edges)
    nahe = _nachbarn(edges)
    erst = set(chain(i0)) | {i0}
    if not any(int(v[1]) > 0 for v in chosen.values()):
        return erst, []

    def dot(p, q):
        return p[0] * q[0] + p[1] * q[1] + p[2] * q[2]

    def knoten(v):
        return [v] + nahe(v)

    def enden(lauf):                                        # wo hoert der Zug auf? -> [(Kante, 0 | 1)]
        grad = {}
        for i in lauf:
            if keys[i][0] != keys[i][1]:
                for v in keys[i]:
                    grad[v] = grad.get(v, 0) + 1
        an = {}
        for i in lauf:
            for v in set(keys[i]):
                an.setdefault(v, []).append(i)

        def eigen(v):                                       # Knoten desselben Zuges kurz vor seinem Ende (Mini-Fase: 0,15 mm lange Stuecke)
            da, offen = {v: 0.0}, [v]
            while offen:
                x = offen.pop()
                for i in an.get(x, ()):
                    y = keys[i][1] if keys[i][0] == x else keys[i][0]
                    if y not in da and da[x] + L[i] <= 2.0 * LUECKE:
                        da[y] = da[x] + L[i]
                        offen.append(y)
            return da
        aus = []
        for i in lauf:
            for s in (0, 1):
                v = keys[i][s]
                if keys[i][0] != keys[i][1] and grad[v] == 1:
                    da = [u for u in nahe(v) if u in grad]
                    if not da or not set(da) - set(eigen(v)):
                        aus.append((i, s))
        return aus

    def richtung(i, s):                                     # Laufrichtung der Kante i zu ihrem Ende s hin
        p, q = edges[i]['C0'], edges[i]['C1']
        d = [(q[k] - p[k]) / max(L[i], 1e-9) for k in range(3)]
        return d if s else [-x for x in d]

    def andere(i, n):                                       # Normale der zweiten Flaeche an der Kante i
        e = edges[i]
        return e['n2'] if dot(e['n1'], n) >= dot(e['n2'], n) else e['n1']

    def hinueber(a, s, n):                                  # ueber die Ecke am Ende s von a, auf der Flaeche n -> (Querkante, Kante, Ende)
        ea, na, da = edges[a], andere(a, n), richtung(a, s)
        liste = [m for v in knoten(keys[a][s]) for m in ends.get(v, ()) if m != a]
        if len(liste) > 40:
            return None
        for b in liste:
            eb = edges[b]
            if b in chosen or L[b] < 1e-6 or eb['convex'] != ea['convex'] or max(dot(eb['n1'], n), dot(eb['n2'], n)) < 0.999:
                continue
            t = 0 if keys[b][0] in knoten(keys[a][s]) else 1
            nb, db = andere(b, n), richtung(b, t)
            knick = math.degrees(math.acos(max(-1.0, min(1.0, -dot(da, db)))))
            for c in liste:
                if c not in chosen or c == b or int(chosen[c][1]) <= 0 or knick / int(chosen[c][1]) > max_turn or knick > 175.0:
                    continue
                ec = edges[c]
                # (an einer grob geteilten Kugel stehen die Dreiecke neben der Ecke bis zu 20 Grad anders)
                if max(min(dot(ec['n1'], na), dot(ec['n2'], nb)), min(dot(ec['n2'], na), dot(ec['n1'], nb))) > (0.94 if knick > 45.0 else 0.995):
                    return c, b, t
        return None
    alle, ecken = set(erst), []
    for n in (edges[i0]['n1'], edges[i0]['n2']):
        lauf, durch, offen, fertig, ganz = set(erst), [], enden(erst), set(), True
        while offen:
            a, s = offen.pop()
            if (a, s) in fertig:
                continue
            fertig.add((a, s))
            w = None if max(dot(edges[a]['n1'], n), dot(edges[a]['n2'], n)) < 0.999 or a in chosen else hinueber(a, s, n)
            if w is None:
                ganz = False
                continue
            c, b, t = w
            durch.append((ort[keys[a][s]], n, c, a, b))
            fertig.add((b, t))
            if b not in lauf:
                neu = set(chain(b)) | {b}
                lauf |= neu
                offen += enden(neu)
        if durch and (ganz or abs(n[2]) > 0.999):
            alle |= lauf
            ecken += durch
    return alle, ecken


def pick_chain_straight(edges, i0, tol_deg=0.5, tol_lat=0.02, max_detour=4.0, max_steps=12):
    """'Gerade Kanten': nur Kanten auf DERSELBEN Geraden wie die angeklickte Kante (Richtung <= tol_deg, Abstand zur Geraden
    <= tol_lat). Kleine Umwege (Kerbe/Zwischenstuecke einer STL, z. B. 2,6 mm Buckel in der Eisschaber-Bodenkante) nur, wenn sie auf
    dieselbe Gerade ZURUECKFUEHREN (hoechstens max_detour mm, max_steps Stuecke) - eine Rundung am Kantenende fuehrt nie zurueck und
    wird daher nicht mitgenommen."""
    keys, ends, _L, _diag, _zug, _split, _ort = _index(edges)
    a0, b0 = edges[i0]['C0'], edges[i0]['C1']
    d0 = [b0[j] - a0[j] for j in range(3)]
    L0 = math.sqrt(sum(x * x for x in d0)) or 1.0
    d0 = [x / L0 for x in d0]
    cmin = math.cos(math.radians(tol_deg))

    def lat(P):
        w = [P[j] - a0[j] for j in range(3)]
        t = sum(w[j] * d0[j] for j in range(3))
        return math.sqrt(max(0.0, sum(w[j] * w[j] for j in range(3)) - t * t))

    def on_line(i):
        e = edges[i]
        d = [e['C1'][j] - e['C0'][j] for j in range(3)]
        ln = math.sqrt(sum(x * x for x in d)) or 1.0
        return (abs(sum(d[j] * d0[j] for j in range(3))) / ln >= cmin and lat(e['C0']) <= tol_lat and lat(e['C1']) <= tol_lat
                and e['convex'] == edges[i0]['convex'])

    def other(i, v):
        return keys[i][1] if keys[i][0] == v else keys[i][0]

    def pt(i, v):
        return edges[i]['C0'] if keys[i][0] == v else edges[i]['C1']

    chain = {i0}
    todo = [keys[i0][0], keys[i0][1]]
    seen_v = set(todo)
    while todo:
        v = todo.pop()
        nxt = [m for m in ends.get(v, ()) if m not in chain and on_line(m)]
        if nxt:
            for m in nxt:
                chain.add(m)
                w = other(m, v)
                if w not in seen_v:
                    seen_v.add(w)
                    todo.append(w)
            continue
        # Umweg suchen, der auf die Gerade zurueckfuehrt (kurze Tiefensuche)
        best = None
        stack = [(v, [], 0.0)]
        while stack:
            x, path, L = stack.pop()
            for m in ends.get(x, ()):
                if m in chain or m in path or edges[m]['convex'] != edges[i0]['convex']:
                    continue
                y = other(m, x)
                if on_line(m):
                    if path and (best is None or L < best[1]):
                        best = (path + [m], L)
                    continue
                Lm = L + math.dist(edges[m]['C0'], edges[m]['C1'])
                if Lm > max_detour or len(path) + 1 > max_steps:
                    continue
                stack.append((y, path + [m], Lm))
        if best is not None:
            for m in best[0]:
                chain.add(m)
            last = best[0][-1]
            # Ende des Umwegs auf der Geraden: von dort weiter
            for kk in keys[last]:
                if lat(pt(last, kk)) <= tol_lat and kk not in seen_v:
                    seen_v.add(kk)
                    todo.append(kk)
    return sorted(chain)


def pick_chain(edges, i0):
    """Indizes der Kantenkette, zu der Kante i0 gehoert. Folgt dem Kantenzug ueber Eckpunkte:
    - an Punkten mit genau zwei Kanten bei sanftem Knick (facettierter Rand eines runden Lochs),
    - an Verzweigungen (z.B. dort, wo der Lochrand die Quaderkante kreuzt) zur passendsten kurzen Kante.
    Lange gerade Kanten (Quader) bleiben einzeln. Seit 0.168.0 zaehlt die Laufrichtung (vorher lief die Kette an schmalen Facetten
    hinauf und an der naechsten zurueck) und um scharfe Ecken geht es nur noch zwischen Bogenstuecken (nicht um die Felder eines QR-Codes)."""
    keys, ends, _L, _diag, zug, _split, _ort = _index(edges)
    L, short = _L, 0.10 * _diag

    def turn(a, b, v):
        ea, eb = edges[a], edges[b]
        da, db = _add(ea['C1'], _sc(ea['C0'], -1.0)), _add(eb['C1'], _sc(eb['C0'], -1.0))
        c = _dot(da, db) / max(L[a] * L[b], 1e-12)
        if (keys[a][0] == v) == (keys[b][0] == v):          # beide beginnen (oder enden) am Punkt
            c = -c
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))

    def bogen(a, v):                                        # geht es vom ANDEREN Ende aus (nach geraden Stuecken) sanft gebogen weiter?
        for _k in range(80):
            w = keys[a][1] if keys[a][0] == v else keys[a][0]
            t, m = min(((turn(a, m, w), m) for m in ends[w] if m != a and edges[m]['convex'] == edges[a]['convex']), default=(180.0, a))
            if t > 35.0:
                return False
            if t > 1.0:
                return True
            a, v = m, w
        return False

    def ok(a, b, deg, v):
        ea, eb = edges[a], edges[b]
        if ea['convex'] != eb['convex']:
            return False
        ratio = max(L[a], L[b]) / max(min(L[a], L[b]), 1e-6)
        if ratio > (10.0 if max(L[a], L[b]) < short else 4.0):          # winzige Bogenstuecke / lange Kante
            return False
        if abs(math.degrees(ea['phi'] - eb['phi'])) > 55.0:
            return False
        t = turn(a, b, v)
        if t > 40.0 and not (bogen(a, v) and bogen(b, v)):
            return False
        if t >= 150.0:                                      # Spitze, an der zwei Boegen zusammenlaufen (Herz): der Rand geht weiter
            return max(L[a], L[b]) < short and max(_dot(p, q) for p in (ea['n1'], ea['n2']) for q in (eb['n1'], eb['n2'])) > 0.999
        if deg <= 2:
            return t <= 60.0
        return max(L[a], L[b]) < short and t <= 100.0       # Verzweigung: nur bei kurzen (facettierten) Kanten
    chain, todo = {i0}, [(i0, 0), (i0, 1)]
    while todo:
        c, end = todo.pop()
        v = keys[c][end]
        lst = [m for m in ends[v] if m != c and m not in chain]
        deg = len(ends[v])
        cand = [m for m in lst if ok(c, m, deg, v)]
        if not cand and deg == 3:
            # facettierter Rand eines groben Vielecks (z.B. Zylinder mit 16 Seiten): am Eckpunkt trifft nur ein flacher
            # Facettenknick (dritte Kante) auf den Rand - dem Rand weiter folgen statt bei der Einzelkante zu bleiben
            rest = [m for m in ends[v] if m != c]
            for m in rest:
                x = [y for y in rest if y != m]
                if (len(x) == 1 and m not in chain and edges[m]['convex'] == edges[c]['convex'] and turn(c, m, v) <= 32.0
                        and max(zug[c], zug[m]) <= 4.0 * min(zug[c], zug[m])
                        and abs(math.degrees(edges[m]['phi'] - edges[c]['phi'])) < 10.0
                        and math.degrees(edges[x[0]]['phi']) <= 35.0 <= 0.6 * math.degrees(edges[c]['phi'])):
                    cand.append(m)
        if not cand:
            continue
        m = min(cand, key=lambda x: turn(c, x, v))
        chain.add(m)
        todo.append((m, 1 if keys[m][0] == v else 0))
    return sorted(chain)


def _round_corner(A, colidx, edges, V, r):
    """Ecke kuppelfoermig abrunden: die Spitze (Pyramide aus Ecke und den Punkten im Abstand L auf den Kanten)
    wird bis auf eine Kugelkappe abgetragen. Die Kanten bleiben scharf, es gibt keine Stufen oder Absaetze.
    -> (Polygone, 1) oder None (nur konvexe Ecken mit 3 Kanten)."""
    dirs, lens = [], []
    for e in edges:
        for end in (0, 1):
            P = e['C0'] if end == 0 else e['C1']
            if math.dist(P, V) > 0.05:
                continue
            if not e['convex']:
                return None
            Q = e['C1'] if end == 0 else e['C0']
            L = math.dist(P, Q)
            dirs.append(tuple((Q[k] - P[k]) / L for k in range(3)))
            lens.append(L)
    if len(dirs) != 3:
        return None
    L = min(3.5 * r, 0.45 * min(lens))
    delta = min(r, 0.3 * L)
    Vp = np.asarray(V, dtype=float)
    E = [Vp + np.asarray(d) * L for d in dirs]
    u = np.sum(np.asarray(dirs), axis=0)
    nu = np.linalg.norm(u)
    if nu < 1e-6:
        return None
    u = u / nu
    g = float(np.mean([np.dot(x - Vp, u) for x in E]))
    rho = float(np.mean([np.linalg.norm((x - Vp) - u * np.dot(x - Vp, u)) for x in E]))
    if g <= delta + 1e-6:
        return None
    s = (g * g + rho * rho - delta * delta) / (2.0 * (g - delta))
    R = s - delta
    Cc = Vp + u * s
    R = max(R, max(float(np.linalg.norm(x - Cc)) for x in E)) * 1.0005
    pyr = mf.Manifold.hull_points(np.asarray([Vp] + E + [Vp - u * 0.0], dtype=float))
    ball = mf.Manifold.sphere(R, max(24, int(4 * 20))).translate([float(Cc[0]), float(Cc[1]), float(Cc[2])])
    cut = pyr - ball
    if cut.is_empty():
        return None
    B = _Builder(colidx)
    col = edges[0].get('col') if edges else None
    cut = B._with_color(cut, col)
    A2 = A - cut
    if A2.status() != mf.Error.NoError or A2.is_empty():
        return None
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    F.LAST['r'] = r
    F.LAST['clamped'] = L < 3.5 * r - 1e-9
    return csg._from_manifold(A2, colors), 1


def round_selected(polys, r, steps, edges, idxs=None, corner=None, progress=None, corners=None):
    """Rundet nur ausgewaehlte Kanten (idxs aus edges) bzw. die Ecke 'corner' (Punkt): an der Ecke werden die dort
    zusammentreffenden Kanten auf der Laenge von etwa 3 Radien gerundet. -> (Polygone, Anzahl) oder None."""
    if not csg.HAVE_MANIFOLD or not polys:
        return None
    global EXACT, FRAME
    EXACT = True
    FRAME = _frame(polys)
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    steps = max(1, min(32, int(steps)))
    chosen = []
    chosen = [dict(edges[i]) for i in (idxs or [])]
    cl = [tuple(c_) for c_ in (corners or [])]
    if corner is not None:
        cl.append(tuple(corner))
    if cl and 'noroll' not in F.DBG:
        from . import rollball
        resx = None
        try:
            resx = rollball.round_exact(polys, r, steps, [e_ for e_ in chosen if True], cl, edges)
        except Exception:   # noqa
            resx = None
        if resx is not None:
            return resx
    if corner is not None:
        return _round_corner(A, colidx, edges, corner, r)
    if not chosen:
        return None
    if 'noroll' not in F.DBG and all(e_['convex'] for e_ in chosen):
        from . import rollball
        cur, total, ok_all = polys, 0, True
        try:
            for comp in rollball.components(chosen):
                if rollball.is_smooth_loop(comp):
                    # geschlossener, sanft gekruemmter Rand (z.B. Lochrand): Rollkugel in einer Roehre um die Kante
                    res_c = rollball.round_edges_opening(cur, r, steps, 5.0, progress,
                                                         tube=[(e_['C0'], e_['C1']) for e_ in comp])
                else:
                    # einzelne Kanten / Kantenzuege mit Ecken: exakte Schneidkoerper, Enden an unbearbeiteten Ecken buendig
                    res_c = rollball.round_edges_prisms(cur, r, steps, comp)
                if res_c is None:
                    ok_all = False
                    break
                cur, total = res_c[0], total + len(comp)
        except Exception:   # noqa
            ok_all = False
        if ok_all and total:
            return cur, total
    r_used = r
    for _try in range(10):
        _assign_radii(chosen, r_used, polys)
        for e_ in chosen:
            if '_fade' in e_:
                e_['r'] = max(0.05, e_['r'] * e_['_fade'])
        errs = _edge_fit_errors(polys, chosen, lambda e: e['r'])
        if sum(1 for e_, x in zip(chosen, errs) if x > FIT_REL * e_['r'] + FIT_ABS) <= 0.05 * len(chosen):
            break
        r_used *= 0.8                  # Flaeche zu kurz/gebogen fuer diesen Radius: kleiner runden
        if r_used < 0.05:
            return None
    F.LAST['r'] = r_used
    F.LAST['clamped'] = r_used < 0.99 * r
    st = steps
    B = _Builder(colidx)
    try:
        A1 = _pass(A, chosen, False, st, B, None)
        A2 = _pass(A1, chosen, True, st, B, progress)
    except Exception:       # noqa
        return None
    if A2.status() != mf.Error.NoError or A2.is_empty():
        return None
    v0, v1 = A.volume(), A2.volume()
    if not (0.5 * v0 < v1 < 1.2 * v0):
        return None
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    return csg._from_manifold(A2, colors), len(chosen)


def map_edges_to_base(base_edges, cur_edges, idxs, tol=2e-2):
    """Ordnet gewaehlte Kanten des (schon teilweise gerundeten) Netzes den Kanten des urspruenglichen scharfen Netzes zu
    (liegen auf deren Strecke). -> Menge von Basis-Indizes oder None, wenn eine Kante keine Entsprechung hat."""
    def on_seg(P, b):
        a0, a1 = b['C0'], b['C1']
        d = [a1[k] - a0[k] for k in range(3)]
        L2 = sum(x * x for x in d)
        if L2 < 1e-12:
            return False
        t = sum((P[k] - a0[k]) * d[k] for k in range(3)) / L2
        if t < -tol / math.sqrt(L2) or t > 1 + tol / math.sqrt(L2):
            return False
        q = [a0[k] + d[k] * t for k in range(3)]
        return math.dist(q, P) <= tol
    out = set()
    for i in idxs:
        e = cur_edges[i]
        hit = [j for j, b in enumerate(base_edges) if on_seg(e['C0'], b) and on_seg(e['C1'], b)]
        if not hit:
            return None
        out.update(hit)
    return out


def _deckung(C, B, tol):
    """Wie weit liegen die Strecken B auf den Strecken C? -> (Laenge des gemeinsamen Stuecks (Strecken C, Strecken B), Laengen C, Laengen B)"""
    c0, w = C[:, 0], C[:, 1] - C[:, 0]
    n2 = np.maximum((w * w).sum(1), 1e-30)
    b0, d = B[:, 0], B[:, 1] - B[:, 0]
    t0 = ((b0[None] - c0[:, None]) * w[:, None]).sum(2) / n2[:, None]
    dt = (d[None] * w[:, None]).sum(2) / n2[:, None]             # Zuwachs von t ueber die ganze Strecke B
    s = np.where(np.abs(dt) > 1e-12, dt, 1.0)
    u0, u1 = (0.0 - t0) / s, (1.0 - t0) / s                      # wo B die Enden von C erreicht (0..1 auf B)
    a, b = np.clip(np.minimum(u0, u1), 0.0, 1.0), np.clip(np.maximum(u0, u1), 0.0, 1.0)
    nah = np.abs(dt) > 1e-12
    for u in (a, b):                                             # Abstand des gemeinsamen Stuecks von der Geraden C
        t = t0 + u * dt
        q = (b0[None] + u[..., None] * d[None]) - (c0[:, None] + t[..., None] * w[:, None])
        nah &= (q * q).sum(2) <= tol * tol
    lb = np.sqrt((d * d).sum(1))
    return np.where(nah, (b - a) * lb[None], 0.0), np.sqrt((w * w).sum(1)), lb


def on_base(base_edges, cur_edges, tol=2e-2):
    """Gehoert jede Kante von cur_edges noch zu einer Kante des Ausgangsnetzes? -> Liste von bool. Ja, wenn mindestens ihre halbe Laenge
    darauf liegt: ein Stueck davon, mehrere zu EINER Kante verbundene Stuecke oder - an Lochecken neben einer Rundung - eine Kante, die
    ueber die alte Ecke hinaus laenger geworden ist. Als Feldrechnung (Tausende Kanten, nach jedem Klick)."""
    if not cur_edges:
        return []
    if not base_edges:
        return [False] * len(cur_edges)
    C = np.asarray([(e['C0'], e['C1']) for e in cur_edges], dtype=np.float64)
    B = np.asarray([(e['C0'], e['C1']) for e in base_edges], dtype=np.float64)
    out = np.zeros(len(C), dtype=bool)
    # unveraenderte Kanten (gleiche Endpunkte) sofort erkennen
    kb = set(map(bytes, np.rint(B * 1000.0).astype(np.int64).reshape(len(B), -1)))
    kb |= set(map(bytes, np.rint(B[:, ::-1] * 1000.0).astype(np.int64).reshape(len(B), -1)))
    out[:] = [bytes(k) in kb for k in np.rint(C * 1000.0).astype(np.int64).reshape(len(C), -1)]
    rest = np.flatnonzero(~out)
    step = max(1, int(1e5 / len(B)))

    def teil(i):
        z = rest[i:i + step]
        g, lc, _lb = _deckung(C[z], B, tol)
        out[z] = g.sum(1) >= 0.5 * lc
    from . import kerne
    kerne.map_ordered(teil, range(0, len(rest), step))
    return out.tolist()


def map_each(base_edges, cur_edges, idxs, tol=2e-2):
    """Kanten des Ausgangsnetzes zu jeder Kante einzeln -> [Menge von Basis-Indizes (leer = keine Entsprechung)], als Feldrechnung:
    alle, die mindestens zur Haelfte (der kuerzeren von beiden) auf ihr liegen"""
    if not idxs or not base_edges:
        return [set() for _i in idxs]
    C = np.asarray([(cur_edges[i]['C0'], cur_edges[i]['C1']) for i in idxs], dtype=np.float64)
    B = np.asarray([(e['C0'], e['C1']) for e in base_edges], dtype=np.float64)
    out = []
    step = max(1, int(1e5 / len(B)))
    for i in range(0, len(C), step):
        g, lc, lb = _deckung(C[i:i + step], B, tol)
        m = (g >= 0.5 * np.minimum(lc[:, None], lb[None])) & (g > 1e-6)
        out += [set(np.flatnonzero(z).tolist()) for z in m]
    return out


def round_items(polys, edges, chosen, corners, progress=None, order=None, _old=False):
    """Selektives Glaetten: chosen = {Kantenindex: (Radius, Schritte)}, corners = {Eckpunkt: (Radius, Schritte)} - immer
    vom scharfen Ausgangsnetz 'polys' (mit seinen Kanten 'edges') aus. order = Reihenfolge der Auswahl [('e', idx) | ('c', P)].
    Eine Rundung, die an eine frueher gewaehlte angrenzt (gemeinsamer Eckpunkt), uebernimmt deren Radius und Schritte
    (unterschiedliche Radien an einer Ecke ergeben Stufen/Dornen); frueher gewaehlte Rundungen aendern sich nie.
    -> (Polygone, Anzahl) oder None."""
    from . import rollball

    def vk(P):
        return (round(P[0], 3), round(P[1], 3), round(P[2], 3))
    F.LAST.pop('conflict', None)
    F.LAST.pop('skipped', None)
    # Neues Verfahren (bevel2, topologisch wie Blender): jede Kante, jede Ecke. Ecken werden dort automatisch gerundet, wo 2+
    # gewaehlte Kanten zusammenkommen; nur eine einzeln angeklickte Ecke ohne ihre Kanten nimmt den alten Weg.
    if (chosen or corners) and not _old and os.environ.get('HC_OLD_FILLET') != '1':
        from . import bevel2
        ends = {}
        for k in chosen:
            for Q in (edges[k]['C0'], edges[k]['C1']):
                ends[vk(Q)] = ends.get(vk(Q), 0) + 1
        # Ecken: mit 2+ gewaehlten Kanten rundet bevel2 sie automatisch; ohne gewaehlte Kante als Kugelkappe ("Vertex Bevel");
        # genau eine gewaehlte Kante an einer gewaehlten Ecke kann bevel2 nicht -> altes Verfahren
        # Angeklickte Ecken: ohne gewaehlte Kante = Kugelkappe (bevel2), mit 3+ Kanten = automatisch (bevel2); genau 1-2 gewaehlte
        # Kanten an einer angeklickten Ecke: das alte Verfahren (Kugelstueck mit Rampen) fuer die ganze Auswahl. Die Wahl haengt nur
        # von der Auswahl ab, nicht von der Klick-Reihenfolge.
        cov = all(ends.get(vk(P_), 0) not in (1, 2) for P_ in corners)
        lone = {P_: rv for P_, rv in corners.items() if ends.get(vk(P_), 0) == 0}
        if cov:
            # wie bisher: eine Rundung, die an eine frueher gewaehlte angrenzt (gemeinsamer Eckpunkt), uebernimmt deren Radius und
            # Schritte - sonst Stufen an der Ecke
            seq = [k for t_, k in (order or []) if t_ == 'e' and k in chosen] + [k for k in chosen if ('e', k) not in (order or [])]
            par = {}

            def fnd(x):
                while par.get(x, x) != x:
                    x = par[x]
                return x
            owner = {}
            ch2 = dict(chosen)
            for k in seq:
                ends_k = (vk(edges[k]['C0']), vk(edges[k]['C1']))
                roots = {fnd(owner[q]) for q in ends_k if q in owner}
                if roots:
                    first = min(roots, key=seq.index)
                    ch2[k] = ch2[first]
                    for r_ in roots:
                        par[r_] = first
                    par[k] = first
                for q in ends_k:
                    owner.setdefault(q, k)
            try:
                res = bevel2.round_items(polys, edges, ch2, corners=lone)
            except Exception:   # noqa
                res = None
            if res is not None:
                info_b = (bevel2.LAST.get('r') or max([v[0] for v in chosen.values()] + [v[0] for v in corners.values()]), bool(bevel2.LAST.get('clamped')),
                          (bevel2.LAST.get('skipped', 0), bevel2.LAST.get('total', 0)))
                if not info_b[2][0] or len(polys) > 3000:
                    # vollstaendig gerundet (oder grosses Netz: das alte Verfahren braucht dort Minuten) -> neues Ergebnis
                    F.LAST['r'], F.LAST['clamped'], F.LAST['skipped'] = info_b
                    return res
                # Teilergebnis (einzelne Stellen ausgelassen): erst das alte Verfahren versuchen, sonst das Teilergebnis
                try:
                    old = round_items(polys, edges, chosen, corners, progress, order, _old=True)
                except Exception:   # noqa
                    old = None
                if old is not None:
                    return old
                F.LAST['r'], F.LAST['clamped'], F.LAST['skipped'] = info_b
                return res
    # Ecke an einer einspringenden Ecke (konkave Kante dabei, z.B. Sechskant-Loch): rundet die beiden Randkanten mit
    chosen = dict(chosen)
    order = list(order or [])
    for P in list(corners):
        inc_ = [j for j, e_ in enumerate(edges) if min(math.dist(e_['C0'], P), math.dist(e_['C1'], P)) < 1e-3]
        if len(inc_) == 3 and sum(1 for j in inc_ if not edges[j].get('convex', True)) == 1:
            for j in inc_:
                if edges[j].get('convex', True) and j not in chosen:
                    chosen[j] = corners[P]
                    order.append(('e', j))
    seq = []
    seen = set()
    for it in (order or []):
        if (it[0] == 'e' and it[1] in chosen) or (it[0] == 'c' and it[1] in corners):
            seq.append(it)
            seen.add(it)
    seq += [('e', i) for i in chosen if ('e', i) not in seen] + [('c', P) for P in corners if ('c', P) not in seen]
    rref = max([chosen[k][0] for t, k in seq if t == 'e'] + [corners[k][0] for t, k in seq if t == 'c'] + [0.1])
    loc = _locals(edges, rref)

    def edge_limit(idx):
        l_ = loc[idx] if loc and idx < len(loc) else None
        if l_ is None:
            return 1e9
        # Beruehrstreifen r*tan(phi/2) darf hoechstens 45 % des Abstands zur naechsten fremden Kante einnehmen
        return 0.45 * l_ / max(math.tan(min(edges[idx]['phi'], math.radians(150)) / 2.0), 0.3)
    vmap = {}
    eff_e, eff_c = {}, {}
    for t, k in seq:
        req = chosen[k] if t == 'e' else corners[k]
        pts = [vk(edges[k]['C0']), vk(edges[k]['C1'])] if t == 'e' else [vk(k)]
        rr_, st_ = req
        root = (float(req[0]), int(req[1]))
        got = []
        for q in pts:
            if q in vmap and not any(vmap[q][2] == g[2] for g in got):
                got.append(vmap[q])
        if len(got) > 1:         # beide Enden grenzen an Rundungen mit verschiedenem Radius: nicht stimmig rundbar
            F.LAST['conflict'] = tuple(g[2] for g in got)
            return None
        if got:
            rr_, st_, root = got[0]
        if t == 'e':
            rr_ = min(rr_, edge_limit(k))
        else:
            inc_ = [j for j, e_ in enumerate(edges) if min(math.dist(e_['C0'], k), math.dist(e_['C1'], k)) < 1e-3]
            rr_ = min([rr_] + [edge_limit(j) for j in inc_])
        rr_ = max(0.05, rr_)
        for q in pts:
            vmap.setdefault(q, (rr_, st_, root))
        (eff_e if t == 'e' else eff_c)[k] = (rr_, st_)
    # Kette aus einer Auswahl: ein gemeinsamer Radius (kleinster Grenzwert), sonst Stufen zwischen den Facetten
    from . import rollball as _rb
    pre = [dict(edges[i], _r=eff_e[i][0], _steps=eff_e[i][1], _i=i) for i in chosen]
    for comp_ in _rb.components(pre):
        rr_min = min(e_['_r'] for e_ in comp_)
        for e_ in comp_:
            if abs(e_['_r'] - rr_min) > 1e-9 and eff_e[e_['_i']][1] == comp_[0]['_steps']:
                eff_e[e_['_i']] = (rr_min, eff_e[e_['_i']][1])
    ce = []
    for idx in chosen:
        r_, st_ = eff_e[idx]
        e = dict(edges[idx])
        e['_r'], e['_steps'] = float(r_), int(st_)
        ce.append(e)
    cl = [(tuple(P), float(eff_c[P][0]), int(eff_c[P][1])) for P in corners]
    # Ecken, an denen alle (3) Kanten gerundet werden: automatisch runde Ecke (Kugelstueck) statt spitzer Gehrung
    have = {vk(c[0]) for c in cl}
    inc_all = {}
    for j, e_ in enumerate(edges):
        for Q in (e_['C0'], e_['C1']):
            inc_all.setdefault(vk(Q), []).append(j)
    for q, js in inc_all.items():
        if len(js) == 3 and q not in have and all(j in chosen for j in js) and all(edges[j].get('convex', True) for j in js):
            rs = [eff_e[j] for j in js]
            if all(abs(x[0] - rs[0][0]) < 1e-6 and x[1] == rs[0][1] for x in rs):
                cl.append((q, float(rs[0][0]), int(rs[0][1])))
    if not ce and not cl:
        return None
    r0, s0 = (ce[0]['_r'], ce[0]['_steps']) if ce else (cl[0][1], cl[0][2])
    # lange gerade Kanten / kurze Kantenzuege: exakte Schneidkoerper; Kurven aus vielen kurzen Kanten (Lochrand, facettierte
    # Raender): Rollkugel in einer Roehre um die Kette (gleicher Radius zusammen in einem Durchgang)
    prism, tube_groups = [], {}
    for comp in rollball.components(ce):
        straight = all(math.dist(e['C0'], e['C1']) > 2.5 * e['_r'] for e in comp) and (len(comp) < 6 or _sharp_joints(comp))
        if not straight and _exact_chain(comp, polys):
            straight = True
            for e in comp:
                e['_chain'] = True
        if not straight and len(comp) >= 6 and all(e.get('convex', True) for e in comp) and _exact_chain(comp, polys, max_deg=3):
            # grobes Vieleck-Prisma (z.B. Zylinder 16 Seiten, alle Kanten): Raender + flache Facettenknicke, je Punkt 3 Kanten
            # -> exakte Schneidkoerper, Enden an der Nachbarflaeche beschnitten; KEINE Eckkugeln (die liessen an den flachen
            # Knicken Kugelreste und Kerben stehen)
            straight = True
            pts_ = set()
            for e in comp:
                e['_chain'] = True
                pts_.update((vk(e['C0']), vk(e['C1'])))
            cl = [(q, rc, sc_) for q, rc, sc_ in cl if vk(q) not in pts_]
        if straight:
            prism.extend(comp)
        else:
            tube_groups.setdefault((comp[0]['_r'], comp[0]['_steps']), []).extend(comp)
    modes = ('auto', 'dome') if cl else ('auto',)
    cur = total = None
    old_mode = rollball.CORNER_MODE
    try:
        for mode in modes:
            # 1. Versuch: Ecke passend zu angrenzenden Kantenrundungen (Kugelstueck + Rampen); falls das Dornen/Falten ergibt:
            # 2. Versuch: einfache Kuppel
            rollball.CORNER_MODE = mode
            cur, total = polys, 0
            if prism or cl:
                res = rollball.round_exact(cur, r0, s0, prism, cl, edges)
                if res is None:
                    cur = None
                    continue
                cur, total = res
            for (rr, st), comp in tube_groups.items():
                res = rollball.round_edges_opening(cur, rr, st, 5.0, progress, tube=[(e_['C0'], e_['C1']) for e_ in comp])
                if res is None:
                    cur = None
                    break
                cur, total = res[0], total + len(comp)
            if cur is None:
                continue
            if os.environ.get('HC_NOFOLD') != '1' and new_folds(polys, cur):
                cur = None
                continue
            break
    finally:
        rollball.CORNER_MODE = old_mode
    if cur is not None and csg._to_manifold(cur, {}) is None:
        return None          # Ergebnis kein geschlossener Koerper
    if cur is None:
        return None          # nicht rundbar oder Dornen/Falten im Ergebnis: lieber ablehnen als ein verzogenes Objekt liefern
    return cur, total


def _face_extent(polys, e, key):
    """Ausdehnung der an Kante e anliegenden (ebenen) Flaeche - alle Polygone derselben Ebene - senkrecht zur Kante."""
    nrm = np.asarray(e[key], dtype=float)
    u = np.asarray(e['u1'] if key == 'n1' else e['u2'], dtype=float)
    c0 = np.asarray(e['C0'], dtype=float)
    d0 = float(np.dot(nrm, c0))
    best = 0.0
    for p in polys:
        vs = p.v
        if len(vs) < 3:
            continue
        a, b, c = (np.asarray(q, dtype=float) for q in vs[:3])
        nn = np.cross(b - a, c - a)
        ln = np.linalg.norm(nn)
        if ln < 1e-12 or float(np.dot(nn / ln, nrm)) < 0.999 or abs(float(np.dot(nrm, a)) - d0) > 2e-3:
            continue
        best = max(best, max(float(np.dot(np.asarray(q, dtype=float) - c0, u)) for q in vs))
    return best


def _exact_chain(comp, polys, max_deg=2):
    """Kette aus konvexen Kanten (Zylinder-/Kegelrand, Halbkugel, Lochrand aus Facetten), jeder Punkt hoechstens 2 Kettenkanten:
    exakte Schneidkoerper je Facette (bei einspringenden Knicken plus Drehkeil) statt Roehren-Rollkugel, die an flachen Knicken
    hauchduenne Streifen/Spitzen hinterlaesst. Nur wenn beide anliegenden Flaechen mindestens so weit reichen wie der
    Beruehrstreifen (planare Waende) - sonst bleibt es bei der Rollkugel (gekruemmte Waende, z.B. Kugelloch)."""
    def vk(P):
        return (round(P[0], 3), round(P[1], 3), round(P[2], 3))
    if len(comp) < 2 or any(not e.get('convex', True) for e in comp):
        return False
    deg = {}
    for e in comp:
        for P in (e['C0'], e['C1']):
            deg[vk(P)] = deg.get(vk(P), 0) + 1
    if any(n > max_deg for n in deg.values()):
        return False
    if max_deg > 2 and not all(math.dist(e['C0'], e['C1']) > 2.0 * e['_r'] for e in comp):
        return False
    for e in comp:
        t = e['_r'] * math.tan(e['phi'] / 2.0)
        if _face_extent(polys, e, 'n1') < 1.05 * t or _face_extent(polys, e, 'n2') < 1.05 * t:
            return False
    return True


def _sharp_joints(comp, min_deg=40.0):
    """True, wenn die Kanten der Kette an allen gemeinsamen Punkten deutlich abknicken (Quader-Kanten) - dann exakte Schneidkoerper;
    flache Knicke (facettierte Kurven) laufen ueber die Roehre."""
    def vk(P):
        return (round(P[0], 3), round(P[1], 3), round(P[2], 3))
    at = {}
    for e in comp:
        for P, Q in ((e['C0'], e['C1']), (e['C1'], e['C0'])):
            d = [Q[k] - P[k] for k in range(3)]
            n = math.sqrt(sum(x * x for x in d)) or 1.0
            at.setdefault(vk(P), []).append([x / n for x in d])
    for ds in at.values():
        for i in range(len(ds)):
            for j in range(i + 1, len(ds)):
                if sum(ds[i][k] * ds[j][k] for k in range(3)) < -math.cos(math.radians(min_deg)):
                    return False      # fast gerade Fortsetzung (Winkel > 180 - min_deg)
    return True


def fold_points(polys, max_deg=100.0):
    """Mittelpunkte aller Kanten mit Knick > max_deg Grad zwischen Flaechen (Dornen/Falten) in einem Koerper."""
    try:
        import numpy as np
        from . import bevel
        A = csg._to_manifold(polys, {})
        if A is None:
            return []
        M = bevel._Mesh(A)
        cm = math.cos(math.radians(max_deg))
        out = []
        for (a, b), t in M.dmap.items():
            if a > b:
                continue
            u = M.dmap[(b, a)]
            if M.fid[t] == M.fid[u]:
                continue
            if float(np.dot(M.FN[M.fid[t]], M.FN[M.fid[u]])) < cm and min(M.area2[t], M.area2[u]) / 2 > 0.02:
                out.append(tuple((np.asarray(M.V[a]) + np.asarray(M.V[b])) / 2.0))
        return out
    except Exception:   # noqa
        return []


def fold_count(polys, max_deg=100.0):
    return len(fold_points(polys, max_deg))


def new_folds(src, res, tol=0.5):
    """Falten im Ergebnis, die es im Ausgangskoerper (an dieser Stelle) noch nicht gab."""
    f1 = fold_points(res)
    if not f1:
        return []
    f0 = fold_points(src)
    return [p for p in f1 if not any(math.dist(p, q) < tol for q in f0)]
