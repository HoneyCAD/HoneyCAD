# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung zusammengefuegter Grundformen (Gruppen) ueber die bekannten Bausteine statt ueber das Gesamtnetz.

Alle Grundformen des Baukastens sind konvex. Fuer einen konvexen Koerper ist die echte Rollkugel-Rundung (morphologisches
Oeffnen) exakt und billig:  O(P) = Q + Kugel = Huelle(Kugeln um die Ecken von Q),  Q = P mit allen Flaechen um r nach innen
versetzt. Ablauf:
  1. Bausteine (auch aus verschachtelten Gruppen) als Weltkoerper; Bausteine, deren Vereinigung selbst konvex ist (Wuerfel + Dach
     = Haus, buendig aneinander), zusammenfassen - sonst entstuende an der buendigen Naht eine Rille,
  2. je Teil: abzutragendes Material R = P - O(P), davon nur, was KEIN anderes Teil abdeckt (Rundung endet sauber an der Wand des
     Nachbarn, keine Kerben, keine Rillen auf gemeinsamen Flaechen),
  3. Ergebnis = Vereinigung - alle R, danach Loecher abziehen (deren Raender bleiben scharf bzw. werden vom Kantenverfahren
     gerundet).
Konkave Schnittkanten zwischen Bausteinen bleiben scharf (wie bisher). Nicht konvexe Bausteine (Stern, Text, Rohr, ...) ->
None, der Aufrufer nimmt das Kantenverfahren.
"""
import math
import time

import numpy as np

from . import csg

LAST = {}
MAX_PARTS = 40
SIMPLIFY = True


def _flatten(o, out):
    """Bausteine einer Gruppe (rekursiv) -> [(Obj, hole)]; Gruppen-Loch-Status wird vererbt."""
    kids = getattr(o, 'children', None)
    if o.kind == 'group' and kids:
        for c in kids:
            _flatten(c, out)
    else:
        out.append(o)
    return out


def _is_convex(M):
    try:
        H = M.hull()
        v, h = M.volume(), H.volume()
        return v > 0 and abs(h - v) <= 1e-5 * h + 1e-6
    except Exception:   # noqa
        return False


def _planes(M, min_deg=22.0):
    """Stuetzebenen (n, d) eines konvexen Koerpers aus seinen Dreiecken (zusammengefasst) und die flachen Kanten zwischen
    Ebenen (Facettenkanten eines Zylinders/Kegels, Knick < min_deg): [(i, j, Winkel)]. Zusaetzlich: gibt es echte Kanten?"""
    mm = M.to_mesh()
    V = np.asarray(mm.vert_properties)[:, :3].astype(float)
    T = np.asarray(mm.tri_verts)
    P = V[T]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    out = []
    tp = np.full(len(T), -1)
    for t in np.nonzero(ok)[0]:
        ni = n[t] / ln[t]
        di = float(ni @ P[t, 0])
        for k, (m, e) in enumerate(out):
            if float(ni @ m) > 1 - 1e-9 and abs(di - e) < 1e-6:
                tp[t] = k
                break
        else:
            tp[t] = len(out)
            out.append((ni, di))
    key = lambda q: (round(q[0], 4), round(q[1], 4), round(q[2], 4))
    em = {}
    for t in np.nonzero(ok)[0]:
        ks = [key(P[t, k]) for k in range(3)]
        for k in range(3):
            a, b = ks[k], ks[(k + 1) % 3]
            em.setdefault((min(a, b), max(a, b)), set()).add(int(tp[t]))
    flat, sharp = set(), []
    lim = math.cos(math.radians(min_deg))
    for (a, b), ps in em.items():
        if len(ps) != 2:
            continue
        i, j = sorted(ps)
        c = float(out[i][0] @ out[j][0])
        if c > lim:
            flat.add((i, j))
        else:
            sharp.append((np.asarray(a, float), np.asarray(b, float), math.acos(max(-1.0, min(1.0, c))), i, j))
    return out, flat, sharp


def _inset_vertices(pl, r):
    """Ecken von Q = {x: n.x <= d - r fuer alle Ebenen} (Halbraum-Schnitt, scipy)."""
    from scipy.spatial import HalfspaceIntersection
    from scipy.optimize import linprog
    N = np.asarray([n for n, _d in pl])
    D = np.asarray([d - r for _n, d in pl])
    # innerer Punkt: Mittelpunkt der groessten Kugel in Q (Chebyshev)
    nn = np.linalg.norm(N, axis=1)
    res = linprog(np.r_[0, 0, 0, -1.0], A_ub=np.c_[N, nn], b_ub=D, bounds=[(None, None)] * 3 + [(0, None)], method='highs')
    if not res.success or res.x[3] < 1e-6:
        return None
    hs = HalfspaceIntersection(np.c_[N, -D], res.x[:3])
    return np.asarray(hs.intersections, dtype=float)


def _opened(M, r, ball, mf, steps=8):
    """Exakte Rollkugel-Oeffnung eines konvexen Koerpers; None, wenn er duenner als 2r ist."""
    pl, flat, sharp = _planes(M)
    if not sharp:
        return None, None                                # keine echte Kante (Kugel): nichts zu runden
    qv = None
    try:
        qv = _inset_vertices(pl, r)
    except Exception:   # noqa
        qv = None
    if qv is None or not len(qv):
        return None, None
    # Kugelpunkte + Flaechennormalen: in Richtung jeder Flaeche reicht die (vieleckige) Kugel dann genau r weit - sonst traegt
    # das Kugelraster an jeder Facette eines Zylinders/Kegels einen hauchduennen Streifen ab. Minimal groesser (1+2e-4), damit
    # unberuehrte Flaechen nicht deckungsgleich geschnitten werden
    # je echte Kante der exakte Kreisbogen zwischen den beiden Flaechennormalen (gleiche Segmentzahl wie das Kugelraster): sonst
    # ist das Profil zwischen den Meridianen des Rasters gröber -> kleine Knicke (dunkle Striche) am Zylinderrand
    arcs = [n for n, _d in pl]
    seen = set()
    seg = (math.pi / 2.0) / max(1, steps)
    for _a, _b, phi, i, j in sharp:
        if (i, j) in seen:
            continue
        seen.add((i, j))
        k = max(1, int(math.ceil(phi / seg - 1e-9)))
        n1, n2 = pl[i][0], pl[j][0]
        so = math.sin(phi)
        if so < 1e-9:
            continue
        for t in range(1, k):
            u = t / k
            arcs.append((math.sin((1 - u) * phi) * n1 + math.sin(u * phi) * n2) / so)
    # Ecken (drei und mehr Flaechen an echten Kanten): Kugelflicken zwischen den Normalen der Ecke (Faecher um die mittlere
    # Normale, je Dreieck 'steps' Unterteilungen) - statt eines globalen Kugelrasters, dessen Meridiane nicht zu den Kanten passen
    key = lambda q: (round(float(q[0]), 4), round(float(q[1]), 4), round(float(q[2]), 4))
    at, cnt = {}, {}
    for a_, b_, _phi, i, j in sharp:
        for q in (a_, b_):
            at.setdefault(key(q), set()).update((i, j))
            cnt[key(q)] = cnt.get(key(q), 0) + 1
    done = set()
    for vk, ps in at.items():
        if len(ps) < 3 or cnt[vk] < 3:
            continue                                     # Randpunkt eines Zylinders (2 echte Kanten): kein Eckflicken
        fk = tuple(sorted(ps))
        if fk in done:
            continue
        done.add(fk)
        Nc = np.asarray([pl[k][0] for k in fk])
        m = Nc.sum(0)
        if np.linalg.norm(m) < 1e-9:
            continue
        m = m / np.linalg.norm(m)
        e1 = np.cross(m, [1.0, 0, 0] if abs(m[0]) < 0.9 else [0, 1.0, 0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(m, e1)
        ang = np.arctan2(Nc @ e2, Nc @ e1)
        Nc = Nc[np.argsort(ang)]
        k = max(1, int(steps))
        for t in range(len(Nc)):
            na, nb = Nc[t], Nc[(t + 1) % len(Nc)]
            for u in range(k + 1):
                for v in range(k + 1 - u):
                    w = k - u - v
                    q = u * m + v * na + w * nb
                    ln = np.linalg.norm(q)
                    if ln > 1e-9:
                        arcs.append(q / ln)
    bn = np.asarray(arcs) * (1.0 + 2e-4)
    pts = (qv[:, None, :] + r * bn[None, :, :]).reshape(-1, 3)
    O = mf.Manifold.hull_points(pts)
    # nur in der Naehe ECHTER Kanten abtragen (sonst rundet die Oeffnung auch die flachen Facettenkanten eines Zylinders um
    # tausendstel mm -> Lamellen/Linien): Huelle um jedes scharfe Kantenstueck, Abstand bis zum Ende der Rundung
    boxes = []
    for a, b, phi, _i, _j in sharp:
        rho = r * max(1.0, math.tan(min(phi, math.radians(150)) / 2.0)) * 1.1 + 0.02
        cub = np.array([[x, y, z] for x in (-rho, rho) for y in (-rho, rho) for z in (-rho, rho)])
        boxes.append(mf.Manifold.hull_points(np.concatenate([a + cub, b + cub])))
    near = mf.Manifold.batch_boolean(boxes, mf.OpType.Add) if len(boxes) > 1 else boxes[0]
    return O, near


def round_group(g, r, steps=8, min_deg=22.0):
    """-> (CPoly-Liste, Anzahl Bausteine) oder None."""
    if not csg.HAVE_MANIFOLD:
        return None
    from . import scene as sc
    from .fillet2 import _lattice
    mf = csg._mf
    t0 = time.time()
    parts = _flatten(g, [])
    if len(parts) < 1 or len(parts) > MAX_PARTS:
        return None
    solids, holes = [], []
    colidx = {}
    for o in parts:
        src = sc.sharp_equiv(o) if getattr(o, 'fillet_src', None) is not None else o
        if src is None:
            return None
        P = sc.world_cpolys(src)
        if not P:
            continue
        M = csg._to_manifold(P, colidx)
        if M is None or M.is_empty():
            return None
        (holes if o.hole else solids).append((M, P[0].col))
    if not solids:
        return None
    for M, _c in solids:
        if not _is_convex(M):
            LAST['why'] = 'nicht konvexer Baustein'
            return None
    # 1. Teile mit konvexer Vereinigung zusammenfassen
    pieces = [[M, c] for M, c in solids]
    merged = True
    while merged and len(pieces) > 1:
        merged = False
        for i in range(len(pieces)):
            for j in range(i + 1, len(pieces)):
                U = pieces[i][0] + pieces[j][0]
                if _is_convex(U):
                    pieces[i][0] = U
                    del pieces[j]
                    merged = True
                    break
            if merged:
                break
    # 2. je Teil: behalten = Teil ^ (Oeffnung + alles ausserhalb der Kanten-Umgebung); Ergebnis = Vereinigung der behaltenen
    #    Teile - was ein Nachbar abdeckt, liefert dessen Teil zurueck (Rundung endet an seiner Wand). Schnitt statt doppelter
    #    Differenz: M - (M - O) hinterliess an der Originalkante hauchduenne Haeute (sichtbare Zacken)
    ball = _lattice(max(1, int(steps)))
    keeps = []
    clamped = False
    for i, (M, col) in enumerate(pieces):
        O = near = None
        rr = r
        if _planes(M)[2]:
            for _k in range(6):
                O, near = _opened(M, rr, ball, mf, steps)
                if O is not None:
                    break
                rr *= 0.7                                # Teil duenner als 2r: Radius oertlich verkleinern
        clamped = clamped or rr < r - 1e-9
        if O is None:
            keeps.append(M)                              # keine echte Kante (Kugel) bzw. nicht rundbar
            continue
        bb = M.bounding_box()
        lo = np.asarray(bb[:3]) - 1.0
        hi = np.asarray(bb[3:]) + 1.0
        far = mf.Manifold.cube((hi - lo).tolist()).translate(lo.tolist()) - near
        keeps.append(M ^ _colored(O + far, col, colidx, mf))
    res = mf.Manifold.batch_boolean(keeps, mf.OpType.Add) if len(keeps) > 1 else keeps[0]
    if holes:
        res = res - mf.Manifold.batch_boolean([h[0] for h in holes], mf.OpType.Add)
    if res.status() != mf.Error.NoError or res.is_empty():
        return None
    if SIMPLIFY:
        try:
            res = res.simplify(min(0.01, 0.01 * r))      # haarfeine Splitter der Booleschen Operationen
        except Exception:   # noqa
            pass
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    LAST.update(parts=len(parts), pieces=len(pieces), holes=len(holes), t=time.time() - t0, clamped=clamped)
    return csg._from_manifold(res, colors), len(parts)


def _colored(m, col, colidx, mf):
    """Farbe (Eigenschaftskanal) setzen - Huellen verlieren sie; Schnittflaechen bekommen die Farbe ihres Teils."""
    ci = float(colidx.setdefault(col, len(colidx)))
    try:
        return m.set_properties(1, lambda pos, old: [ci])
    except Exception:   # noqa
        mesh = m.to_mesh()
        vp = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3]
        out = np.empty((len(vp), 4), dtype=np.float32)
        out[:, :3] = vp
        out[:, 3] = ci
        me = mf.Mesh(vert_properties=out, tri_verts=np.asarray(mesh.tri_verts, dtype=np.uint32))
        me.merge()
        return mf.Manifold(me)
