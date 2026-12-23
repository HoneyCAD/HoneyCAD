# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fase an einzelnen Kanten eines NETZES (Selektives Glaetten mit Fase, seit 0.109.0) - fuer alles, was sich nicht exakt
nachbauen laesst (STL, Text, Verformtes, vereinigte Netze). Grundformen und Gruppen daraus rechnen hc.roundfeat / hc.brep.

Verfahren: je Kantenstueck ein Prisma entlang der Kante. Sein Querschnitt ist das Dreieck zwischen der Kante und den beiden
Punkten, die auf den Nachbarflaechen im Abstand d von ihr liegen (gleicher Abstand auf beiden Flaechen, wie Fusions 'Equal
Distance'). Aussenkante: das Prisma wird abgezogen; Innenkante: es wird dazugefuegt.
Stoss zweier gewaehlter Kantenstuecke: Laeuft die Kante hinter dem Stoss aus dem Koerper hinaus (Aussenstoss: Ecke eines
Quaders, Rand eines Zylinders), enden die Prismen einfach an der Kante - ihre Vereinigung ist dort schon die Gehrung. Liefe
sie im Material weiter (einspringender Stoss: innere Ecke einer L-Form, Rand eines Lochs), endet jedes Prisma an der Ebene
der Winkelhalbierenden - einfach verlaengert schnitte es eine Kerbe in die Flaeche. Gemessen (0.109.0): ueberall die
Halbierende zu nehmen, laesst an schiefen Aussenecken (verjuengter Quader) ein kleines Horn stehen.
Freie Enden eines Schnitts reichen 0,001 mm ueber die Kante hinaus, Fuellungen enden genau an ihr. Treffen sich drei Fasen
an einer Ecke mit genau drei Kanten, kommt das Eck-Dreieck dazu (wie beim Fasen-Werkzeug von OpenCascade).

Die Netzverfahren der Rundung (hc.bevel2, hc.ballround) koennen das nicht: ihr kleinster Bogen hat zwei Abschnitte - gemessen
entsteht mit 'einem Schritt' eine grobe Rundung (23 statt 40 mm3 Abtrag an einer 20-mm-Kante mit 2 mm)."""
import math

import numpy as np

from . import csg

LAST = {}
END_EPS = 1e-3             # (mm) so weit reicht ein Prisma ueber ein freies Kantenende hinaus
JOIN_EPS = 2e-5            # (mm) so weit ueberlappen sich zwei Prismen an der Gehrung (keine deckungsgleichen Flaechen)
FILL_IN = 1e-3             # (mm) so tief greift ein Fuellprisma in das Material (damit es sicher verschmilzt)
SIMPLIFY = 1e-4            # (mm) Splitter bis zu dieser Groesse fallen nach dem Schneiden zusammen
MAX_EDGES = 6000


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else None


def _vk(P):
    return (round(float(P[0]), 3), round(float(P[1]), 3), round(float(P[2]), 3))


def _frame(e):
    """-> (a, b, u, n1, n2, w1, w2) oder None. w1 / w2: in Flaeche 1 / 2 quer zur Kante, von der Kante weg."""
    a, b = np.asarray(e['C0'], dtype=np.float64), np.asarray(e['C1'], dtype=np.float64)
    u = _unit(b - a)
    n1, n2 = _unit(e['n1']), _unit(e['n2'])
    if u is None or n1 is None or n2 is None:
        return None
    w1, w2 = _unit(np.cross(n1, u)), _unit(np.cross(n2, u))
    if w1 is None or w2 is None:
        return None
    sg = 1.0 if e.get('convex', True) else -1.0             # Aussenkante: von der Kante weg geht es UNTER die andere Flaeche
    if float(np.dot(w1, n2)) * sg > 0:
        w1 = -w1
    if float(np.dot(w2, n1)) * sg > 0:
        w2 = -w2
    return a, b, u, n1, n2, w1, w2


def _prism(fr, d, convex, s0, s1):
    """Prisma entlang der Kante von s0 bis s1 (mm ab C0; darf ueber die Enden hinausreichen)."""
    mf = csg._mf
    a, b, u, n1, n2, w1, w2 = fr
    t1, t2 = d * w1, d * w2
    if convex:
        big = 2.0 * d + 1.0
        pts = [t1, t1 + big * n1, big * (n1 + n2), t2 + big * n2, t2]
    else:
        m = FILL_IN
        pts = [t1, t1 - m * n1, -m * (n1 + n2), t2 - m * n2, t2]
    ex = _unit(n1 - float(np.dot(n1, u)) * u)
    ey = np.cross(u, ex)
    p2 = [(float(np.dot(p, ex)), float(np.dot(p, ey))) for p in pts]
    ar = sum(p2[i][0] * p2[(i + 1) % len(p2)][1] - p2[(i + 1) % len(p2)][0] * p2[i][1] for i in range(len(p2)))
    if abs(ar) < 1e-12:
        return None
    if ar < 0:
        p2 = p2[::-1]
    cs = mf.CrossSection([np.asarray(p2, dtype=np.float64)])
    body = mf.Manifold.extrude(cs, float(s1 - s0))
    M = np.column_stack([ex, ey, u, a + u * s0])
    return body.transform(M.tolist())


def _corner_tool(V, parts, convex):
    """Drei Fasen an einer Ecke mit drei Kanten: das Eck-Dreieck. parts = [(Richtung von der Ecke weg, d, n1, n2)] x 3.
    Seine Ecken liegen auf den drei Flaechen dort, wo sich die neuen Kanten zweier Fasen schneiden."""
    mf = csg._mf
    Q = []
    for x in range(3):
        for y in range(x + 1, 3):
            ua, da, na1, na2 = parts[x]
            ub, db, nb1, nb2 = parts[y]
            if not any(float(np.dot(p, q)) > 0.999 for p in (na1, na2) for q in (nb1, nb2)):
                return None                                 # keine gemeinsame Flaeche
            sn = float(np.linalg.norm(np.cross(ua, ub)))
            if sn < 1e-6:
                return None
            Q.append(V + (db * ua + da * ub) / sn)
    Q = np.asarray(Q)
    c = Q.mean(0)
    if float(np.linalg.norm(np.cross(Q[1] - Q[0], Q[2] - Q[0]))) < 1e-9:
        return None
    k = 3.0 if convex else 1.6
    return mf.Manifold.hull_points(np.concatenate([c[None] + k * (Q - c[None]), (c + k * (V - c))[None]]))


def chamfer_edges(tris, edges, chosen):
    """tris: Dreiecke (n,3,3) des Koerpers (er darf an anderen Kanten schon gerundet sein). edges: scharfe Kanten des
    Ausgangsnetzes (hc.fillet.find_sharp_edges: C0, C1, n1, n2, convex). chosen: {Nummer: Abstand d}.
    -> (Dreiecke (m,3,3), info) oder None."""
    if not csg.HAVE_MANIFOLD or not chosen or len(chosen) > MAX_EDGES:
        return None
    mf = csg._mf
    T = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    A = csg.manifold_from_arrays(T, np.zeros(len(T), int))
    if A is None:
        return None
    frames, at = {}, {}
    for i, d in chosen.items():
        if i >= len(edges):
            continue
        fr = _frame(edges[i])
        if fr is None or float(d) <= 0:
            continue
        frames[i] = fr
        for end, P in ((0, fr[0]), (1, fr[1])):
            at.setdefault(_vk(P), []).append((i, end))
    if not frames:
        return None
    deg, vkind, vfac = {}, {}, {}                           # je Punkt: scharfe Kanten (alle, nicht nur die gewaehlten),
    for e in edges:                                         # ihre Art (aussen / innen) und die Normalen ihrer Flaechen
        m1, m2 = _unit(e['n1']), _unit(e['n2'])
        for P in (e['C0'], e['C1']):
            k = _vk(P)
            deg[k] = deg.get(k, 0) + 1
            vkind.setdefault(k, set()).add(bool(e.get('convex', True)))
            if m1 is not None and m2 is not None:
                vfac.setdefault(k, []).extend([m1, m2])
    cuts, fills, bound = [], [], 0.0
    for i, fr in frames.items():
        a, b, u, n1, n2, w1, w2 = fr
        d = float(chosen[i])
        cvx = bool(edges[i].get('convex', True))
        L = float(np.linalg.norm(b - a))
        planes = []
        ext = [END_EPS, END_EPS] if cvx else [0.0, 0.0]     # (ein Fuellprisma darf am freien Ende nicht ueber den Koerper hinausragen)
        sgn = 1.0 if cvx else -1.0
        held = [False, False]
        for end, J, out in ((0, a, u), (1, b, -u)):          # out: an diesem Ende von J aus entlang der eigenen Kante
            for j, jend in at.get(_vk(J), ()):
                if j == i or bool(edges[j].get('convex', True)) != cvx:
                    continue
                fo = frames[j]
                oth = fo[2] if jend == 0 else -fo[2]         # die andere Kante von J weg
                # Wohin laeuft die eigene Kante ueber J hinaus weiter? Verlaesst sie dort den Koerper (Aussenstoss, z. B.
                # die Ecke eines Quaders, der Rand eines Zylinders), enden die Prismen einfach an der Kante: ihre
                # Vereinigung ist dann schon die Gehrung. Gemessen am verjuengten Quader: mit der Halbierenden bliebe an
                # schiefen Ecken ein Horn stehen. Nur wenn sie im Material weiterliefe (einspringender Stoss), braucht
                # es die Halbierende - sonst entstuende eine Kerbe. Fuellungen (Innenkanten): dasselbe mit dem Leerraum.
                if sgn * float(np.dot(-out, fo[3])) > 1e-6 or sgn * float(np.dot(-out, fo[4])) > 1e-6:
                    continue
                nrm = _unit(out - oth)
                if nrm is None:
                    continue                                 # liegt auf der eigenen Kante (doppelt gewaehlt)
                planes.append((nrm, float(np.dot(nrm, J)) - JOIN_EPS))
                ext[end] = 3.0 * d + 1.0
                held[end] = True
            key = _vk(J)
            if not held[end] and deg.get(key, 0) >= 3 and vkind.get(key) == {cvx}:
                # Ende an einer echten Ecke (alle ihre Kanten von derselben Art): stehen die anderen Flaechen dort schraeg
                # (verjuengter Quader), reicht der Koerper unter der Kante weiter als bis zur Ecke - das Prisma muss so
                # weit ueberstehen, sonst bleibt am Ende der Fase ein Ohr stehen. Nur so weit, wie diese Flaechen es
                # verlangen (nicht pauschal: in einer U-Form laege dahinter der andere Schenkel).
                c = -out
                need = 0.0
                for q in (d * w1, d * w2):
                    lim = None
                    for nq in vfac.get(key, ()):
                        cn = sgn * float(np.dot(c, nq))
                        if cn > 1e-9:
                            v = max(0.0, -sgn * float(np.dot(q, nq)) / cn)
                            lim = v if lim is None else min(lim, v)
                    if lim is not None:
                        need = max(need, lim)
                ext[end] = min(3.0 * d + 1.0, need) + (END_EPS if cvx else 0.0)
        body = _prism(fr, d, cvx, -ext[0], L + ext[1])
        if body is None:
            continue
        for nrm, off in planes:
            body = body.trim_by_plane(nrm.tolist(), off)
        if body.is_empty():
            continue
        (cuts if cvx else fills).append(body)
        bound += 0.5 * d * d * float(np.linalg.norm(np.cross(w1, w2))) * (L + 2.0 * d)
    if not cuts and not fills:
        return None
    # Eck-Dreieck: genau drei scharfe Kanten am Punkt, alle drei gewaehlt, alle aussen oder alle innen
    for key, lst in at.items():
        if len(lst) != 3 or deg.get(key, 0) != 3:
            continue
        kinds = {bool(edges[i].get('convex', True)) for i, _e in lst}
        if len(kinds) != 1:
            continue
        V = np.asarray(key, dtype=np.float64)
        parts = []
        for i, end in lst:
            fr = frames[i]
            parts.append((fr[2] if end == 0 else -fr[2], float(chosen[i]), fr[3], fr[4]))
        cvx = kinds.pop()
        tool = _corner_tool(V, parts, cvx)
        if tool is not None:
            (cuts if cvx else fills).append(tool)
            bound += abs(tool.volume())
    res = A
    if cuts:
        res = res - (mf.Manifold.batch_boolean(cuts, mf.OpType.Add) if len(cuts) > 1 else cuts[0])
    if fills:
        res = res + (mf.Manifold.batch_boolean(fills, mf.OpType.Add) if len(fills) > 1 else fills[0])
    if res.is_empty():
        return None
    v0, v1 = A.volume(), res.volume()
    try:
        if res.genus() != A.genus() or len(res.decompose()) != len(A.decompose()):
            return None
    except Exception:   # noqa
        return None
    if abs(v1 - v0) < 1e-9 or abs(v1 - v0) > 1.3 * bound + 1e-6:
        return None                                         # nichts geschehen oder weit mehr als die Fasen selbst: verwerfen
    out = np.asarray(csg.manifold_to_arrays(res)[0], dtype=np.float64).reshape(-1, 3, 3)
    try:
        # die hauchduennen Ueberlappungen an den Gehrungen hinterlassen flaechenlose Splitter. Gemessen: erst das fertige Netz
        # neu einlesen (flaechenlose Dreiecke entfallen dabei), dann zusammenfallen lassen - aber nur, wenn das den Koerper
        # sonst nicht veraendert
        m2 = csg.manifold_from_arrays(out, np.zeros(len(out), int))
        if m2 is not None and not m2.is_empty():
            r2 = m2.simplify(SIMPLIFY)
            if (r2.status() == mf.Error.NoError and not r2.is_empty() and r2.genus() == m2.genus()
                    and abs(r2.volume() - m2.volume()) < 1e-3 + 1e-6 * abs(m2.volume())):
                m2 = r2
            o2 = np.asarray(csg.manifold_to_arrays(m2)[0], dtype=np.float64).reshape(-1, 3, 3)
            if len(o2):
                out = o2
    except Exception:   # noqa
        pass
    info = dict(edges=len(frames), cut=float(v0 - v1), cuts=len(cuts), fills=len(fills))
    LAST.clear()
    LAST.update(info)
    return out, info
