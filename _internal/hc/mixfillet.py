# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung grosser Netze (STL/OBJ) im Mischweg:
  1. lange gerade konvexe Kanten exakt: je Kante ein Schneidwerkzeug aus den beiden angrenzenden Flaechen (Ecke ausserhalb des
     Rollkugel-Zylinders, wie roundfeat bei den Grundformen), auf die Kantenlaenge begrenzt - das sind am Eisschaber 41 Kanten,
     aber 61 % der Kantenlaenge,
  2. danach die uebrigen (gebogenen) Kantenzuege mit dem Abstandsfeld-Verfahren (fillet3),
  3. Formtreue-Pruefung macht der Aufrufer (fillet.round_edges).
Liefert (CPoly-Liste, Anzahl Kanten) oder None."""
import math
import time

import numpy as np

from . import csg

ON_LINE = 0.05           # Punkte so nah an der Kantenlinie gelten als auf ihr (mm)
STRAIGHT_MIN = 3.0       # ab dieser Laenge (mm) gilt eine Kante als gerade Kante fuer das exakte Werkzeug
LAST = {}


def straight_edges(edges, r):
    out = []
    for e in edges:
        L = math.dist(e['C0'], e['C1'])
        if not e['convex'] or L < max(STRAIGHT_MIN, 3.0 * r):
            continue
        if not (math.radians(20) <= e['phi'] <= math.radians(150)):
            continue
        out.append(e)
    return out


def face_widths(polys, edges):
    """Breite der beiden ebenen Flaechen an jeder Kante: kleinster Abstand von der Kantenlinie zum gegenueberliegenden Rand der
    Flaeche (nur Randstuecke, die sich mit der Kante ueberlappen). -> [(w1, w2)]. Ein Rundungswerkzeug darf nicht breiter sein,
    sonst schneidet es ueber die Flaeche hinaus (Schlitz, schmale Stufe)."""
    key = lambda p: (round(p[0], 4), round(p[1], 4), round(p[2], 4))
    tris = []
    for p in polys:
        v = p.v
        for j in range(1, len(v) - 1):
            tris.append((v[0], v[j], v[j + 1], p.n))
    T = np.asarray([[t[0], t[1], t[2]] for t in tris], dtype=float)
    N = np.asarray([t[3] for t in tris], dtype=float)
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
    em = {}
    for i in range(len(T)):
        ks = [key(T[i][k]) for k in range(3)]
        for k in range(3):
            a, b = ks[k], ks[(k + 1) % 3]
            em.setdefault((min(a, b), max(a, b)), []).append(i)
    nbr = [[] for _ in range(len(T))]
    for fs in em.values():
        if len(fs) == 2:
            nbr[fs[0]].append(fs[1])
            nbr[fs[1]].append(fs[0])
    from scipy.spatial import cKDTree
    C = T.mean(1)
    tr = cKDTree(C)
    out = []
    for e in edges:
        a, b = np.asarray(e['C0'], dtype=float), np.asarray(e['C1'], dtype=float)
        d = b - a
        L = float(np.linalg.norm(d))
        d /= max(L, 1e-12)
        ws = []
        for n in (np.asarray(e['n1'], dtype=float), np.asarray(e['n2'], dtype=float)):
            h = float(n @ a)
            # Keim: Dreiecke dieser Ebene, die an der Kante liegen
            # alle Dreiecke dieser Ebene, die mit einer Ecke auf der Kante liegen (auch grosse Nadeldreiecke)
            onp = np.nonzero((N @ n > 0.9999) & (np.abs(C @ n - h) < 1e-3))[0]
            seed = []
            if len(onp):
                W_ = T[onp] - a
                tt = W_ @ d
                dl = np.linalg.norm(W_ - tt[..., None] * d, axis=2)
                hit = ((dl < ON_LINE) & (tt > -ON_LINE) & (tt < L + ON_LINE)).any(1)
                seed = onp[hit].tolist()
            if not seed:
                ws.append(0.0)
                continue
            reg = set(seed)
            st = list(seed)
            while st:
                f = st.pop()
                for g in nbr[f]:
                    if g not in reg and float(N[g] @ n) > 0.9999 and abs(float(C[g] @ n) - h) < 1e-3:
                        reg.add(g)
                        st.append(g)
            # Rand der Flaeche (Kanten mit nur einem Dreieck in der Flaeche), ohne die Kante selbst
            w = 1e9
            for f in reg:
                for k in range(3):
                    p, q = T[f][k], T[f][(k + 1) % 3]
                    kk = (min(key(p), key(q)), max(key(p), key(q)))
                    if sum(1 for g in em[kk] if g in reg) != 1:
                        continue
                    dp = np.linalg.norm(np.cross(p - a, d))
                    dq = np.linalg.norm(np.cross(q - a, d))
                    if dp < ON_LINE and dq < ON_LINE:
                        continue                         # liegt auf der Kantenlinie (STL-Punkte oft einige 1/100 daneben)
                    tp, tq = float((p - a) @ d), float((q - a) @ d)
                    if max(tp, tq) < -1e-6 or min(tp, tq) > L + 1e-6:
                        continue                         # ausserhalb der Kantenlaenge
                    w = min(w, dp, dq) if (dp > ON_LINE and dq > ON_LINE) else min(w, max(dp, dq))
            ws.append(w)
        out.append(tuple(ws))
    return out


def round_mixed(polys, r, steps=10, min_deg=22.0, progress=None):
    from . import fillet as F
    from .roundfeat import _edge_tool
    t0 = time.time()
    mf = csg._mf
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    edges = F.find_sharp_edges(polys, min_deg)
    st = straight_edges(edges, r)
    LAST.update(straight=len(st), edges=len(edges), excess=0)
    if not st:
        return None
    tools = []
    widths = face_widths(polys, st)
    n_small = 0
    for e, (w1, w2) in zip(st, widths):
        a, b = np.asarray(e['C0'], dtype=float), np.asarray(e['C1'], dtype=float)
        n1, n2 = np.asarray(e['n1'], dtype=float), np.asarray(e['n2'], dtype=float)
        h1, h2 = float(n1 @ a), float(n2 @ a)
        L = float(np.linalg.norm(b - a))
        # Rundungsbreite d = r tan(phi/2) muss auf beide Flaechen passen - sonst Radius dieser Kante verkleinern
        tq = math.tan(e['phi'] / 2.0)
        re_ = min(r, 0.95 * min(w1, w2) / max(tq, 1e-9))
        if re_ < 0.3 * r:
            n_small += 1
            continue                                     # zu schmal: das Abstandsfeld-Verfahren kuemmert sich
        # Werkzeug darf nur so viel abtragen, wie die exakte Rundung dieser Kante verlangt (Laenge x Profilflaeche) - traegt es
        # mehr ab, schneidet es an einem Ende in fremde Geometrie (Rippe trifft Platte, Schlitz): Enden kuerzen, sonst weglassen
        ph = e['phi']
        prof = re_ * re_ * (math.tan(ph / 2.0) - ph / 2.0)
        dd = re_ * tq
        mid = 0.5 * (a + b)
        dv = (b - a) / max(L, 1e-12)
        used = None
        for cut_ in (0.0, 1.0, 2.0, 3.0):
            Lc = L - 2.0 * cut_ * dd
            if Lc < 0.5 * L:
                break
            a2, b2 = mid - 0.5 * Lc * dv, mid + 0.5 * Lc * dv
            try:
                tl = _edge_tool(n1, h1, n2, h2, a2, b2, re_, max(2, int(steps)), 0.5 * Lc)
            except Exception:   # noqa
                break
            rem = (A ^ tl).volume()
            if rem <= 1.15 * prof * Lc + 1e-3:
                used = tl
                break
        if used is None:
            n_excess = LAST.get('excess', 0) + 1
            LAST['excess'] = n_excess
            continue                                     # schneidet in fremde Geometrie: dem Abstandsfeld ueberlassen
        tools.append(used)
    LAST['narrow'] = n_small
    if progress:
        progress(1, 4)
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    # 1. zuerst die gebogenen Kantenzuege (und alles andere) mit dem Abstandsfeld-Verfahren auf dem ORIGINAL - dort arbeitet es
    #    am besten (auf einem schon geschnittenen Netz verwirft es viele Zellen)
    from . import fillet3
    res3 = None
    try:
        res3 = fillet3.round_edges3(polys, r, min_deg, None, steps)
    except Exception:   # noqa
        res3 = None
    LAST['curved_ok'] = res3 is not None
    B = csg._to_manifold(res3[0], {}) if res3 is not None else None
    if B is None:
        B = A
    LAST['t_curved'] = time.time() - t0
    # 2. danach die geraden Kanten exakt nachschneiden: das Werkzeug nimmt nur Material ausserhalb des exakten Rollkugel-
    #    Zylinders weg - was das Abstandsfeld dort schon gerundet hat, bleibt; was fehlt, wird ergaenzt
    if tools:
        B = B - mf.Manifold.batch_boolean(tools, mf.OpType.Add)
        if B.status() != mf.Error.NoError or B.is_empty():
            return None
    LAST['t_total'] = time.time() - t0
    return csg._from_manifold(B, colors), len(st) + (res3[1] if res3 is not None else 0)
