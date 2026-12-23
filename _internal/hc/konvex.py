# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kanten eines konvexen Koerpers (Quader, Prisma, Keil, Dach, Pyramide, Kegel mit wenigen Seiten ...) mit beliebigen Radien runden
(seit 0.170.2).

Ein konvexer Koerper ist der Schnitt seiner Halbraeume; jede Rundung fuegt nur Halbraeume dazu (die Sehnenflaechen der Kugel, die an
der Kante entlangrollt). Gerundet wird vom groessten Radius zum kleinsten. An einer Ecke, deren Kanten ALLE gewaehlt sind, laeuft die
Kugel mit dem kleinsten Radius zuletzt ueber alles, was dort noch scharf ist: der Rand laeuft um die runde Seitenkante herum, und ist
der Rand groesser als die Seitenkante, wird sein Stoss mit deren Radius rund. Jede Kante behaelt ihr Mass, es bleibt nichts Scharfes.

Je Radius R: Q = Koerper mit allen Ebenen um R eingerueckt = Ort der Kugelmitten. Eine Kante von Q rollt einen Zylinder, eine Ecke von Q
ein Stueck Kugel. Welche davon gebraucht werden, sagt der Normalenkegel der urspruenglichen Ecke."""
import math

import numpy as np

MAX_FLAECHEN = 40
MAX_EBENEN = 40000


GRUND = {'fail': ''}                                       # warum runden() zuletzt nichts geliefert hat


class Unfit(Exception):
    pass


def _unit(a):
    a = np.asarray(a, dtype=np.float64)
    return a / max(math.sqrt(float(a @ a)), 1e-300)


def _ebenen(T):
    """Dreiecke -> Ebenen (n, h) des konvexen Koerpers oder Unfit"""
    c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    f = np.sqrt((c * c).sum(1))
    N, H = [], []
    V = T.reshape(-1, 3)
    for i in np.argsort(-f).tolist():
        if f[i] < 1e-7:
            break
        n = c[i] / f[i]
        if N:
            d = np.asarray(N) @ n
            k = int(np.argmax(d))
            if d[k] > 1.0 - 2e-6 and abs(float(n @ T[i, 0]) - H[k]) < 3e-3:
                continue
        if len(N) >= MAX_FLAECHEN:
            raise Unfit('zu viele Flaechen')
        N.append(n)
        H.append(float(n @ T[i, 0]))
    N, H = np.asarray(N), np.asarray(H)
    if len(N) < 4 or (V @ N.T - H).max() > 3e-3:
        raise Unfit('nicht konvex')
    return N, (V @ N.T).max(0)


def _schnitt(N, H):
    """Schnitt der Halbraeume N x <= H -> (Ecken, [Ebenen je Ecke])"""
    from scipy.optimize import linprog
    from scipy.spatial import HalfspaceIntersection, cKDTree
    k = linprog([0, 0, 0, -1], A_ub=np.column_stack([N, np.ones(len(N))]), b_ub=H, bounds=[(None, None)] * 3 + [(0, None)], method='highs')
    if k.status != 0 or k.x[3] < 1e-4:
        raise Unfit('kein Platz')
    m = k.x[:3]
    hs = HalfspaceIntersection(np.column_stack([N, -(H - N @ m)]), np.zeros(3))
    P = np.asarray(hs.intersections)
    if not np.isfinite(P).all():
        raise Unfit('offen')
    paare = cKDTree(P).query_pairs(2e-7, output_type='ndarray')
    zu = np.arange(len(P))
    if len(paare):
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        zu = connected_components(coo_matrix((np.ones(len(paare)), (paare[:, 0], paare[:, 1])), shape=(len(P), len(P))), directed=False)[1]
    aus, eb = [], {}
    for i, z in enumerate(zu.tolist()):
        if z not in eb:
            eb[z] = (len(aus), set())
            aus.append(P[i] + m)
        eb[z][1].update(int(x) for x in hs.dual_facets[i])
    return np.asarray(aus), [s for _i, s in sorted(eb.values(), key=lambda t: t[0])]


def _kanten(ecken):
    """{(Ebene, Ebene): [Ecken]} - Kanten des Schnittkoerpers"""
    aus = {}
    for q, s in enumerate(ecken):
        s = sorted(s)
        for x in range(len(s)):
            for y in range(x + 1, len(s)):
                aus.setdefault((s[x], s[y]), []).append(q)
    return {k: v for k, v in aus.items() if len(v) >= 2}


def _bogen(a, b, m):
    """m + 1 Richtungen auf dem Bogen von a nach b"""
    w = math.acos(max(-1.0, min(1.0, float(a @ b))))
    if w < 1e-9:
        return np.asarray([a, b])
    t = np.linspace(0.0, 1.0, m + 1)[:, None]
    return (np.sin((1 - t) * w) * a + np.sin(t * w) * b) / math.sin(w)


def _fleck(ns, teil):
    """Richtungen eines Kugelstuecks: ns = Normalen reihum, teil[i] = Teilung des Bogens i -> i+1"""
    n = len(ns)
    rand = np.concatenate([_bogen(ns[i], ns[(i + 1) % n], teil[i])[:-1] for i in range(n)])
    if n == 3 and len(set(teil)) == 1 and teil[0] > 1:      # gleichmaessiges Dreiecksnetz
        m = teil[0]
        A, B = _bogen(ns[0], ns[1], m), _bogen(ns[0], ns[2], m)
        return np.concatenate([rand] + [_bogen(A[i], B[i], i)[1:-1] for i in range(2, m)])
    mitte = _unit(np.sum(ns, axis=0))
    ringe = int(round(math.acos(max(-1.0, min(1.0, float((rand @ mitte).min())))) / (math.pi / 2) * max(teil)))
    if min(teil) <= 1 and sum(1 for t in teil if t > 1) <= 2 or ringe < 2:      # schmaler Streifen: seine Raender genuegen
        return rand
    return np.concatenate([rand, mitte[None]] + [np.asarray([_bogen(mitte, p, ringe)[k] for p in rand[::max(1, int(round(ringe / k)))]]) for k in range(1, ringe)])


def runden(tris, edges, chosen, teil=False):
    """tris (n,3,3) scharfes Netz, edges = fillet.find_sharp_edges, chosen = {Kante: (Radius, Schritte)} -> Dreiecke (k,3,3) oder None
    (nicht konvex, Fase dabei, zu wenig Platz, eine nur teilweise gewaehlte Ecke mit verschiedenen Radien). teil: an so einer Ecke
    stossen die beiden Rundungen aneinander, die dritte Kante bleibt scharf"""
    try:
        return _runden(np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3), edges, chosen, teil)
    except Unfit as ex:
        GRUND['fail'] = str(ex)
    except Exception as ex:   # noqa - Rechenkern (qhull) am Ende: die anderen Verfahren versuchen es
        GRUND['fail'] = repr(ex)
    return None


def sauber(tris, edges, chosen, teil=False):
    """wie runden(), aber nur ein Ergebnis, das auch die Gueteprobe besteht (hc.selrcheck) - sonst None"""
    T = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    T1 = runden(T, edges, chosen, teil)
    if T1 is None:
        return None
    from . import selrcheck
    m = selrcheck.measure(T, T1, selrcheck.edge_list(edges, chosen))
    return None if selrcheck.verdict(m, min(float(v[0]) for v in chosen.values())) else T1


def _runden(T, edges, chosen, teilweise=False):
    from scipy.spatial import ConvexHull
    from .csg import _mf
    if not chosen or any(int(v[1]) <= 0 for v in chosen.values()) or any(not edges[j].get('convex', True) for j in chosen):
        raise Unfit('nur Aussenrundungen')
    N, H = _ebenen(T)
    nf = len(N)
    V, ev = _schnitt(N, H)
    K0 = _kanten(ev)
    # gewaehlte Kanten -> Flaechenpaare; jede muss ganz gewaehlt sein
    mass, lang = {}, {}
    for j, v in chosen.items():
        e = edges[j]
        a, b = np.asarray(e['C0'], dtype=np.float64), np.asarray(e['C1'], dtype=np.float64)
        an = np.flatnonzero((np.abs(N @ a - H) < 5e-3) & (np.abs(N @ b - H) < 5e-3)).tolist()
        k = max(((x, y) for x in an for y in an if x < y and (x, y) in K0),
                key=lambda p: max(float(N[p[0]] @ e['n1'] + N[p[1]] @ e['n2']), float(N[p[0]] @ e['n2'] + N[p[1]] @ e['n1'])), default=None)
        if k is None:
            raise Unfit('Kante nicht gefunden')
        v = (float(v[0]), int(v[1]))
        if mass.setdefault(k, v) != v:
            raise Unfit('Kante mit zwei Radien')
        lang[k] = lang.get(k, 0.0) + math.dist(a, b)
    for k, s in lang.items():
        if s < math.dist(V[K0[k][0]], V[K0[k][-1]]) - 2e-2:
            raise Unfit('Kante nur zum Teil gewaehlt')
    # Ecken: Kantenrichtungen (Normalenkegel), ganz gewaehlt?
    weg, rad, voll = [], [], {}
    for q in range(len(V)):
        ks = [k for k, l_ in K0.items() if q in l_]
        weg.append(np.asarray([_unit(V[max(K0[k], key=lambda z: math.dist(V[z], V[q]))] - V[q]) for k in ks]))
        rad.append(np.asarray([mass[k][0] if k in mass else 1e9 for k in ks]))
        rs = {mass[k][0] for k in ks if k in mass}
        # (eine fast flache Kante - unter 3 Grad, zum Anklicken gar nicht angeboten - zaehlt nicht mit)
        if rs and all(k in mass or float(N[k[0]] @ N[k[1]]) > 0.99863 for k in ks):
            voll[q] = min(rs)
        elif len(rs) > 1 and not teilweise:
            raise Unfit('Ecke nur zum Teil gewaehlt')
    N, H = list(N), list(H)
    von = [frozenset([i]) for i in range(nf)]               # zu welchen Flaechen des Ausgangskoerpers gehoert die Ebene?
    for R in sorted({v[0] for v in mass.values()}, reverse=True):
        st = max(v[1] for v in mass.values() if v[0] == R)
        A, h = np.asarray(N), np.asarray(H)
        if len(A) > MAX_EBENEN:
            raise Unfit('zu fein')
        fertig = [q for q, r in voll.items() if r == R]
        # nur gegen die Flaechen rechnen, die diese Kugel beruehrt - die gegenueberliegende stoert sie nicht
        an = {x for k, v in mass.items() if v[0] == R for x in k} | {x for q in fertig for x in ev[q]}
        Q, eq = _schnitt(A, h - R * np.asarray([v <= an for v in von]))
        KQ = _kanten(eq)
        if an - {x for s in eq for x in s} or any(k not in KQ for k, v in mass.items() if v[0] == R):
            raise Unfit('kein Platz')

        def wo(d):                                          # in wessen Normalenkegel liegt die Richtung (nur Ecken, die jetzt fertig werden)?
            for q in fertig:
                s_ = weg[q] @ d
                if s_.max() < 1e-5 and not (rad[q][s_ > -1e-5] > R).any():      # (auf dem Bogen einer schon groesser gerundeten Kante: nichts zu tun)
                    return q
            return None
        teil = {}
        for k in KQ:                                        # Kanten von Q: Zylinderstuecke
            a, b = A[k[0]], A[k[1]]
            w = math.acos(max(-1.0, min(1.0, float(a @ b))))
            if w < 1e-6:
                continue
            if k in mass:
                if mass[k][0] == R:
                    teil[k] = max(1, mass[k][1])
            elif wo(_unit(a + b)) is not None:
                ab = min(x for x in k) < nf                 # Rand um eine runde Kante: so fein wie die Kante selbst
                teil[k] = max(1, st if ab and w > 0.5 else int(math.ceil(st * w / (math.pi / 2) - 1e-6)))
        n2, h2 = [], []
        for k, m in teil.items():
            B = _bogen(A[k[0]], A[k[1]], m)
            D = B[:-1] + B[1:]
            ln = np.sqrt((D * D).sum(1))
            D = D / ln[:, None]
            n2.append(D)
            h2.append(D @ Q[KQ[k][0]] + R * ln / 2.0)
            von += [von[k[0]] | von[k[1]]] * len(D)
        for q, s in enumerate(eq):                          # Ecken von Q: Kugelstuecke
            s = sorted(s)
            d = _unit(A[s].sum(0))
            if wo(d) is None:
                continue
            e1 = _unit(np.cross(d, [1.0, 0.0, 0.0] if abs(d[0]) < 0.8 else [0.0, 1.0, 0.0]))
            e2 = np.cross(d, e1)
            s.sort(key=lambda x: math.atan2(float(A[x] @ e2), float(A[x] @ e1)))
            tl = [teil.get((min(x, y), max(x, y)), 0) for x, y in zip(s, s[1:] + s[:1])]
            if max(tl) == 0 or len(s) < 3:
                continue
            ns = A[s]
            G = np.cross(ns, np.roll(ns, -1, 0))
            G = G / np.maximum(np.sqrt((G * G).sum(1)), 1e-12)[:, None]
            if math.degrees(math.asin(min(1.0, max(0.0, float((ns @ G.T).max(0).min()))))) < 1.3 * 90.0 / st:
                continue                                    # schmaler Streifen zwischen zwei Zylinderstuecken: die stossen glatt genug an
            X = _fleck([A[x] for x in s], [max(1, t) for t in tl])
            X = np.unique(np.round(X, 12), axis=0)
            hu = ConvexHull(np.concatenate([X, np.zeros((1, 3))]))
            g = (hu.simplices != len(X)).all(1) & (hu.equations[:, 3] < -1e-6)
            E = np.unique(np.round(hu.equations[g], 9), axis=0)
            E = E / np.sqrt((E[:, :3] ** 2).sum(1))[:, None]
            # nur Ebenen, deren Richtung in diesem Stueck liegt - eine andere schnitte jenseits der Ecke in die Flaechen
            E = E[(E[:, :3] @ G.T).min(1) > -1e-6]
            if len(E):
                n2.append(E[:, :3])
                h2.append(E[:, :3] @ Q[q] - R * E[:, 3])
                von += [frozenset().union(*(von[x] for x in s))] * len(E)
        N += list(np.concatenate(n2))
        H += list(np.concatenate(h2))
    P, _e = _schnitt(np.asarray(N), np.asarray(H))
    man = _mf.Manifold.hull_points(P)
    if man.is_empty():
        raise Unfit('leer')
    m = man.to_mesh()
    return np.asarray(m.vert_properties, dtype=np.float64)[:, :3][np.asarray(m.tri_verts)]
