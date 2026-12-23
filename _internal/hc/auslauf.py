# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rundes Ende einer Rundung (seit 0.172.0).

Endet eine Rundung mitten auf einer ebenen Flaeche (Fuss eines Pfostens neben einer Oeffnung), bleibt dort eine kleine ebene Stirnflaeche
stehen: ein Zwickel, dessen eine Kante gerade auf der Flaeche liegt und dessen Spitze auslaeuft. Diese Stirnkante laesst sich nicht wie
eine normale Kante runden - an ihrer Spitze ist die Wand null Millimeter hoch, jede Hohlkehle steht dort als Klotz ueber. Richtig ist,
was die Kugel tut: Sie rollt mit DEMSELBEN Radius um den Eckpunkt herum weiter. Der Zwickel wird also um die Senkrechte im Eckpunkt
gedreht, bis er in der Flucht der Wand liegt; Stirnkante und Bogenkante verschwinden, die Rundung laeuft glatt aus.

finde(T, C0, C1, n1, n2) -> dict oder None: gehoert die Kante C0-C1 (Flaechennormalen n1, n2) zu so einer Stirnflaeche?
anwenden(T, z) -> neues Dreiecksfeld oder None (dann passt dort nichts hin; am Koerper ist nichts geaendert)."""
import math

import numpy as np

EPS = 0.01                # mm: Ueberlappung mit dem Koerper
TOL = 2e-3
GRUND = {'fail': ''}


def _unit(a):
    a = np.asarray(a, dtype=np.float64)
    return a / max(1e-30, float(math.sqrt(float(a @ a))))


class _Netz:
    def __init__(self, T):
        from . import deform as df
        self.V, self.F, _ok = df.weld(np.asarray(T, dtype=np.float64).reshape(-1, 3, 3))
        self.topo()
        if (self.nb < 0).any():                              # (Loecher ohne Flaeche: beim Umrechnen in Vielecke fallen Nadeln weg)
            from . import planefillet
            self.F = np.asarray(planefillet._heal(self.V, self.F), dtype=np.int64)
            self.topo()

    def topo(self):
        p = self.V[self.F]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        self.a2 = np.sqrt((n * n).sum(1))
        self.n = n / np.maximum(self.a2, 1e-30)[:, None]
        F, m = self.F, len(self.F)
        self.E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        self.t = np.tile(np.arange(m), 3)
        N = len(self.V) + 1
        k, kr = self.E[:, 0] * N + self.E[:, 1], self.E[:, 1] * N + self.E[:, 0]
        o = np.argsort(k, kind='stable')
        i = np.clip(np.searchsorted(k[o], kr), 0, len(k) - 1)
        g = o[i]
        self.nb = np.where(k[g] == kr, self.t[g], -1)       # Dreieck jenseits jeder gerichteten Kante

    def flaeche(self, P, n, seed):
        """zusammenhaengende Dreiecke in der Ebene (P, n), ausgehend von seed (bool je Dreieck) -> bool je Dreieck"""
        d = np.abs((self.V - P) @ n)
        # (streng: der erste Streifen einer feinen Rundung liegt nur ein Grad und ein paar Zehntausendstel daneben)
        on = ((d < 1e-4)[self.F].all(1) & (self.n @ n > 1.0 - 2e-6)) | ((d < 2e-5)[self.F].all(1) & (self.a2 < 1e-6))
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        q = (self.nb >= 0) & on[self.t] & on[self.nb]
        m = len(self.F)
        _c, lab = connected_components(coo_matrix((np.ones(int(q.sum())), (self.t[q], self.nb[q])), shape=(m, m)), directed=False)
        s = on & seed
        return on & np.isin(lab, np.unique(lab[s])) if s.any() else np.zeros(m, dtype=bool)


def _netz(T):
    return T if isinstance(T, _Netz) else _Netz(T)


def _an_strecke(X, A, B):
    d = B - A
    t = np.clip(((X - A) @ d) / max(1e-30, float(d @ d)), 0.0, 1.0)
    return np.sqrt(((X - A - t[:, None] * d) ** 2).sum(1))


def finde(T, C0, C1, n1, n2):
    """-> dict(P Eckpunkt, q Richtung der Stirnkante, b Normale der Flaeche, c Normale der Stirnflaeche, s +1 innen / -1 aussen,
    r Radius bzw. Fasenmass, prof [(Abstand von der Wand, Hoehe ueber bzw. unter der Flaeche)] vom Rand der Rundung zur Wand) oder None"""
    N = _netz(T)
    C0, C1, n1, n2 = (np.asarray(x, dtype=np.float64) for x in (C0, C1, n1, n2))
    L = math.dist(C0, C1)
    if L < 0.02 or abs(float(_unit(n1) @ _unit(n2))) > 0.02:
        return None
    for c, b in ((_unit(n1), _unit(n2)), (_unit(n2), _unit(n1))):
        M = (N.V[N.E[:, 0]] + N.V[N.E[:, 1]]) / 2.0
        auf = (_an_strecke(M, C0, C1) < TOL) & (_an_strecke(N.V[N.E[:, 0]], C0, C1) < TOL) & (_an_strecke(N.V[N.E[:, 1]], C0, C1) < TOL)
        auf &= (N.nb >= 0) & (N.n[N.nb] @ b > 1.0 - 1e-6)    # (dahinter die Flaeche, nicht der erste Streifen der Rundung)
        seed = np.zeros(len(N.F), dtype=bool)
        seed[N.t[auf]] = True
        fl = N.flaeche(C0, c, seed)
        if not fl.any():
            continue
        rand = fl[N.t] & ~((N.nb >= 0) & fl[N.nb])
        an = {}
        for i in np.flatnonzero(rand).tolist():
            u, w = N.E[i].tolist()
            an.setdefault(u, []).append((w, i))
            an.setdefault(w, []).append((u, i))
        for P, Q in ((C0, C1), (C1, C0)):
            z = _zwickel(N, an, auf, P, Q, c, b, L)
            if z is not None:
                return z
    return None


def _zwickel(N, an, auf, P, Q, c, b, L):
    q = _unit(Q - P)
    k = [v for v in an if math.dist(N.V[v], Q) < 1e-4]
    ip = [v for v in an if math.dist(N.V[v], P) < 1e-4]
    if len(k) != 1 or len(ip) != 1:
        return None
    v, vor, kette, s = k[0], None, [], 0
    while len(kette) < 400:
        w = [(x, i) for x, i in an.get(v, ()) if x != vor and not auf[i]]
        if len(w) != 1:
            return None
        x, i = w[0]
        g = int(N.nb[i])
        if g < 0 or abs(float(N.n[g] @ c)) > 0.01:          # (dahinter laeuft die Rundung quer zur Stirnflaeche)
            return None
        kette.append(v)
        vor, v = v, x
        d = N.V[v] - P
        ab, h = float(d @ q), float(d @ b)
        if s == 0:
            s = 1 if h > 0 else -1
        if h * s < -TOL or ab > L + TOL or ab < -TOL:
            return None
        if ab < TOL and abs(h * s - L) < min(TOL, 0.01 * L):  # an der Wand angekommen (der Bogen naehert sich ihr sehr flach)
            kette.append(v)
            break
    else:
        return None
    X = N.V[kette] - P
    prof = np.stack([X @ q, (X @ b) * s], 1)
    if not (np.diff(prof[:, 0]) < 1e-6).all() or not (np.diff(prof[:, 1]) > -1e-6).all():
        return None
    r = L
    if abs(prof[-1, 1] - r) > 0.01 * r + TOL:
        return None
    n = len(prof) - 1
    if n > 1 and np.abs(np.hypot(prof[:, 0] - r, prof[:, 1] - r) - r).max() > 0.004 * r + TOL:
        return None                                         # (kein Viertelkreis, der beide Flaechen beruehrt)
    prof[0], prof[-1, 0] = (r, 0.0), 0.0
    return dict(P=N.V[ip[0]].copy(), q=q, b=np.asarray(b), c=np.asarray(c), s=s, r=float(r), prof=prof, n=n)


def anwenden(T, z):
    """Zwickel z (finde) um den Eckpunkt drehen und anfuegen (innen) bzw. ausschneiden (aussen) -> Dreiecksfeld oder None"""
    from . import ballround, planefillet
    from . import deform as df
    GRUND['fail'] = ''
    man = ballround.from_tris(np.asarray(T, dtype=np.float64).reshape(-1, 3, 3))
    if man is None:
        GRUND['fail'] = 'Netz nicht geschlossen'
        return None
    P, q, b, s, r, prof = z['P'], z['q'], z['b'], z['s'], z['r'], np.asarray(z['prof'], dtype=np.float64)
    b = _unit(b - q * float(b @ q))
    c = np.cross(b, q)
    c = c * (1.0 if float(c @ z['c']) > 0 else -1.0) * s     # innen: von der Rundung weg, aussen: in den Koerper hinein
    m = ballround._mf()
    k = max(12, min(32, z['n'])) if z['n'] > 1 else 24
    d0 = math.radians(1.0)
    ph = np.concatenate([[-d0], np.linspace(0.0, math.pi / 2, k + 1)])

    def dreh(prof, unten):
        """Profil (Abstand, Hoehe) + Saum unter der Flaeche, gedreht -> geschlossener Koerper"""
        pr = np.vstack([prof, [[0.0, -unten], [prof[0, 0], -unten]]])       # Bogen, dann an der Achse hinunter, unten zurueck
        nP, V, F = len(pr), [], []
        for w in ph:
            di = q * math.cos(w) + c * math.sin(w)
            V.append(P + pr[:, :1] * di + pr[:, 1:2] * s * b)
        V = np.concatenate(V)
        for i in range(len(ph) - 1):
            for j in range(nP):
                a, e = i * nP + j, i * nP + (j + 1) % nP
                F += [(a, e, a + nP), (e, e + nP, a + nP)]
        tri = np.asarray(m.triangulate([pr]))
        F += [tuple(t[::-1]) for t in tri.tolist()] + [tuple(t) for t in (tri + (len(ph) - 1) * nP).tolist()]
        W, G, _ok = df.weld(V[np.asarray(F)], 1e-9)          # (an der Achse fallen Punkte zusammen)
        K = planefillet._solid(W, G)
        if K is None or K.volume() < 0:
            K = planefillet._solid(W, G[:, ::-1])
        return K
    K = dreh(prof, EPS)
    if K is None or K.volume() <= 0:
        GRUND['fail'] = 'Werkzeug'
        return None
    # Platz? Innen muss der Raum ueber der Flaeche frei und die Flaeche darunter da sein, aussen darunter Material und darueber nichts
    M4 = np.column_stack([q, np.cross(b, q), b, P + b * ((-0.025 if s > 0 else 0.005) * r)])
    e3 = np.cross(q, c)
    ecke = m.Manifold.cube((r, r, 3 * r)).transform(np.column_stack([q, c, e3, P - 1.5 * r * e3]))
    saum = m.Manifold.cylinder(0.02 * r, r * 0.985, r * 0.985, 64).transform(M4) ^ ecke
    drin = float((saum ^ man).volume())
    zuviel = float((K ^ man).volume()) if s > 0 else float((K - man).volume())
    if (drin < 0.985 * float(saum.volume()) if s > 0 else drin > 0.015 * float(saum.volume())) or \
            zuviel > _sockel(r) + 2e-4 * r ** 3:
        GRUND['fail'] = 'kein Platz'
        return None
    T1 = _einsetzen(T, z, c, k)
    if T1 is None:
        return None
    m1 = ballround.from_tris(T1)
    if m1 is None or abs((m1.volume() - man.volume()) * s - _dreh_vol(prof, k)) > 1e-3 * r ** 3 + 1e-7 * abs(man.volume()):
        GRUND['fail'] = 'nicht geschlossen'
        return None
    return T1


def _dreh_vol(prof, k):
    """Rauminhalt des eingesetzten Stuecks (Viertelkreis aus k geraden Abschnitten)"""
    x, h = prof[:, 0], prof[:, 1]
    # Integral von (Abstand * Hoehe) unter dem Streckenzug, mal Summe der Dreieckswinkel
    a, b, u, v = x[:-1], x[1:], h[:-1], h[1:]
    i = np.abs(((a - b) * (2 * a * u + a * v + b * u + 2 * b * v) / 6.0).sum())
    return float(i * k * math.sin(math.pi / 2 / k))


def _einsetzen(T, z, c, k):
    """Das gedrehte Stueck direkt ins Netz setzen: Stirnflaeche, Flaeche und Endebene bekommen neue Umrisse und werden neu vernetzt,
    alle anderen Dreiecke bleiben, wie sie sind (eine Verschneidung liesse haarduenne Nadeln stehen)"""
    P, q, b, s, r, prof = z['P'], z['q'], _unit(z['b']), z['s'], z['r'], z['prof']
    N = _netz(T)
    V, F = [tuple(x) for x in N.V.tolist()], N.F.copy()
    # Endpunkt der Rundung in der Flaeche: liegt er auf einer Kante des Netzes, wird sie dort geteilt
    S = P + r * c
    d = np.sqrt(((N.V - S) ** 2).sum(1))
    if d.min() < 1e-4:
        iS = int(d.argmin())
    else:
        A, B = N.V[N.E[:, 0]], N.V[N.E[:, 1]]
        u = B - A
        t = ((S - A) * u).sum(1) / np.maximum((u * u).sum(1), 1e-30)
        w = np.sqrt(((A + t[:, None] * u - S) ** 2).sum(1))
        an = np.flatnonzero((w < 2e-4) & (t > 0) & (t < 1))
        iS = len(V)
        if len(an):
            e = N.E[an[int(np.argmin(w[an]))]]
            t0 = float(np.clip((S - N.V[e[0]]) @ (N.V[e[1]] - N.V[e[0]]) / max(1e-30, float((N.V[e[1]] - N.V[e[0]]) @ (N.V[e[1]] - N.V[e[0]]))), 0, 1))
            V.append(tuple((N.V[e[0]] + t0 * (N.V[e[1]] - N.V[e[0]])).tolist()))
            G = []
            for f in F.tolist():
                if e[0] in f and e[1] in f:
                    for j in range(3):
                        a_, b_, c_ = f[j], f[(j + 1) % 3], f[(j + 2) % 3]
                        if {a_, b_} == {int(e[0]), int(e[1])}:
                            G += [[a_, iS, c_], [iS, b_, c_]]
                            break
                else:
                    G.append(f)
            F = np.asarray(G)
        else:
            V.append(tuple(S.tolist()))
    W = np.asarray(V, dtype=np.float64)
    M = _Netz.__new__(_Netz)
    M.V, M.F = W, F
    M.topo()

    def nr(X, tol=1e-4):
        d_ = np.sqrt(((M.V - X) ** 2).sum(1))
        return int(d_.argmin()) if d_.min() < tol else None
    iP = nr(P)
    bog = [nr(P + q * x + b * (s * h)) for x, h in prof]
    if iP is None or None in bog or len(set(bog)) != len(bog):
        GRUND['fail'] = 'Ecken nicht gefunden'
        return None
    iR = bog[-1]
    V = [tuple(x) for x in M.V.tolist()]
    # Drehflaeche: je Stellung eine Reihe Punkte vom Rand (auf der Flaeche) bis kurz vor die Achse
    # (alle Punkte des Bogens, auch dicht an der Achse: laesst man dort welche weg, bleiben Mini-Kanten an der Spitze)
    reihen = [bog[:-1]]
    for i in range(1, k + 1):
        w = math.pi / 2 * i / k
        di = q * math.cos(w) + c * math.sin(w)
        re = []
        for j, (x, h) in enumerate(prof[:-1]):
            if i == k and j == 0:
                re.append(iS)
                continue
            re.append(len(V))
            V.append(tuple((P + di * x + b * (s * h)).tolist()))
        reihen.append(re)
    neu = []
    for A, B in zip(reihen[:-1], reihen[1:]):
        for j in range(len(A) - 1):
            neu += [(A[j], A[j + 1], B[j]), (A[j + 1], B[j + 1], B[j])]
        neu.append((A[-1], iR, B[-1]))
    V = np.asarray(V)
    neu = np.asarray(neu)
    g = V[neu[0]]
    luft = np.cross(g[1] - g[0], g[2] - g[0]) @ b            # (die Drehflaeche schaut immer von der Flaeche weg nach aussen)
    if luft < 0:
        neu = neu[:, ::-1]

    def weg(X, Y, an):                                       # Netzkanten von X nach Y auf der Strecke, sonst die Strecke selbst
        d_ = V[Y] - V[X]
        L2 = float(d_ @ d_)
        zw = []
        for v in an:
            t = float((V[v] - V[X]) @ d_) / L2
            if v not in (X, Y) and 0 < t < 1 and float(np.sum((V[X] + t * d_ - V[v]) ** 2)) < 1e-8:
                zw.append((t, v))
        return [X] + [v for _t, v in sorted(zw)] + [Y]

    def flaeche(n, X):
        n = _unit(n)
        seed = np.zeros(len(M.F), dtype=bool)
        seed[M.t[np.isin(M.E, X).any(1)]] = True
        return M.flaeche(P, n, seed)
    A2 = lambda lp, n: float(sum(np.cross(V[lp[i]] - P, V[lp[(i + 1) % len(lp)]] - P) @ n for i in range(len(lp))))
    capn, endn = _unit(z['c']), -q * s
    cap, bod = flaeche(capn, bog[:-1]), flaeche(b, [bog[0]])
    end, geg = flaeche(endn, [iP, iS, iR]), flaeche(-endn, [iP, iS, iR])

    def ecken(fl):
        return set(np.unique(M.F[fl]).tolist())
    achse = weg(iR, iP, ecken(cap) | ecken(end) | ecken(geg))
    pq, sp = weg(iP, bog[0], ecken(bod)), weg(iS, iP, ecken(bod))
    Z = pq[:-1] + bog[:-1] + achse[:-1]                      # Zwickel: P -> Q -> Bogen -> R -> P
    D = pq[:-1] + [x[0] for x in reihen[:-1]] + sp[:-1]      # Viertelscheibe: P -> Q -> S -> P
    H = [iS] + reihen[-1][1:] + achse[:-1] + sp[::-1][:-1]   # Endflaeche: S -> Bogen -> R -> P -> S

    def richtig(lp, n):
        return lp if A2(lp, n) > 0 else lp[::-1]

    def inhalt(fl):
        p = V[M.F[fl]]
        return p, np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])

    def deckt(fl, X, n):                                     # liegt der Punkt X in der Flaeche?
        if not fl.any():
            return False
        p, _n = inhalt(fl)
        s_ = [np.cross(p[:, (j + 1) % 3] - p[:, j], X - p[:, j]) @ n for j in range(3)]
        return bool(((s_[0] >= 0) & (s_[1] >= 0) & (s_[2] >= 0)).any())
    if not cap.any() or not bod.any():
        GRUND['fail'] = 'Flaeche'
        return None
    todo = [(cap, capn, [(richtig(Z, capn), -1)]), (bod, b, [(richtig(D, b), -1)])]
    mitte = P + 0.12 * r * c + b * (s * 0.12 * r)
    if deckt(geg, mitte, -endn):
        todo.append((geg, -endn, [(richtig(H, -endn), -1)]))
    else:
        todo.append((end, endn, [(richtig(H, endn), 1)]))
    bleibt = np.ones(len(M.F), dtype=bool)
    aus = [neu]
    from . import ballround
    m = ballround._mf()
    for fl, n, lps in todo:
        bleibt &= ~fl
        K = {}
        i = np.flatnonzero(fl[M.t] & ~((M.nb >= 0) & fl[M.nb]))
        for a_, b_ in M.E[i].tolist():
            K[(a_, b_)] = K.get((a_, b_), 0) + 1
        for lp, vz in lps:
            lp = lp if vz > 0 else lp[::-1]
            for a_, b_ in zip(lp, lp[1:] + lp[:1]):
                if K.get((b_, a_), 0) > 0:
                    K[(b_, a_)] -= 1
                else:
                    K[(a_, b_)] = K.get((a_, b_), 0) + 1
        kant = [e for e, x in K.items() for _ in range(x)]
        if not kant:
            continue
        e1 = _unit(np.cross([1.0, 0, 0] if abs(n[0]) < 0.9 else [0, 1.0, 0], n))
        e2 = np.cross(n, e1)
        P2 = np.stack([V @ e1, V @ e2], 1)
        loops = _zuege(P2, kant)
        if loops is None:
            GRUND['fail'] = 'Umriss'
            return None
        tri = np.asarray(m.triangulate([P2[lp] for lp in loops]))
        nrn = np.concatenate([np.asarray(lp) for lp in loops])
        aus.append(nrn[tri])
    F1 = np.concatenate([M.F[bleibt]] + aus)
    return V[F1]


def _zuege(P, kant):
    """gerichtete Kanten -> geschlossene Zuege (Flaeche links); an Beruehrpunkten nach links abbiegen"""
    out = {}
    for a, b in kant:
        out.setdefault(a, []).append(b)
    loops = []
    while out:
        a0 = next(iter(out))
        a, b, lp = a0, out[a0].pop(), [a0]
        if not out[a0]:
            del out[a0]
        while b != a0:
            lp.append(b)
            nx = out.get(b)
            if not nx or len(lp) > len(kant) + 2:
                return None
            d = P[b] - P[a]
            c = nx[0] if len(nx) == 1 else max(nx, key=lambda q: math.atan2(d[0] * (P[q] - P[b])[1] - d[1] * (P[q] - P[b])[0], float(d @ (P[q] - P[b]))))
            nx.remove(c)
            if not nx:
                del out[b]
            a, b = b, c
        if len(lp) >= 3:
            loops.append(lp)
    return loops


def _sockel(r):
    """So viel steckt das Werkzeug von sich aus im Koerper (Saum an der Flaeche, Ueberlappung mit der Rundung), reichlich gerechnet"""
    return 1.15 * (EPS * r * r * math.pi / 4 + math.pi / 180.0 * 0.12 * r ** 3 + EPS * r * r * math.pi / 360) + 1e-9
