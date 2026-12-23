# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fertige Rundungen an einem Netz erkennen und zuruecknehmen (seit 0.172.0).

Rundet man an einem Koerper weiter, dessen Rundungen nur noch als Netz da sind (STL, zusammengefuegt, Projekt aus einer aelteren
Fassung), stossen neue und alte Rundung an der gemeinsamen Ecke hart aufeinander. Sauber wird es nur, wenn vom scharfen Koerper aus
beide zusammen gerechnet werden. Dieses Modul stellt den scharfen Koerper wieder her:

1. Ebene Teilflaechen bilden. Zwischen zwei groesseren Ebenen A und B liegt eine Rundung, wenn die schmalen Streifen dazwischen alle
   laengs derselben Richtung laufen und ihre Kanten auf EINEM Kreis liegen, der A und B beruehrt (Band).
2. Was zwischen Baendern uebrig bleibt und glatt an sie anschliesst, ist eine runde Ecke.
3. Jeder Punkt eines Bandes wandert auf die Schnittgerade seiner Ebenen, jeder Punkt einer Ecke auf ihren Schnittpunkt. Die Streifen
   haben danach keine Flaeche mehr und fallen weg; die ebenen Flaechen werden aus ihrem neuen Umriss neu vernetzt.

Ob das Ergebnis stimmt, entscheidet der Aufrufer: scharfer Koerper + dieselben Rundungen muss wieder den Koerper von vorher ergeben.

zurueck(T, nah) -> dict(T scharfes Netz, kanten [(C0, C1, Radius, Schritte, innen)]) oder None (GRUND['fail'])
basis(T, nah, thr) -> Ausgangsnetz fuer das selektive Glaetten (wie Obj.sel_base['base']), geprueft, oder None"""
import math

import numpy as np

from .auslauf import _Netz, _unit, _zuege

GRUND = {'fail': ''}
KNICK = 32.0              # Grad: groesserer Knick zwischen zwei Streifen = echte Kante


class _Nein(Exception):
    pass


class Flaechen:
    """Ebene Teilflaechen des Netzes samt Nachbarschaft"""

    def __init__(self, T):
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        N = self.N = _Netz(T)
        if (N.nb < 0).any():
            raise _Nein('Netz nicht geschlossen')
        V, F, m = N.V, N.F, len(N.F)
        w = (V[F[:, 0]] * N.n).sum(1)
        # gleiche Ebene: Normale gleich und die Punkte des Nachbarn liegen in der Ebene (Nadeln: nur die Punkte zaehlen)
        i, j = N.t, N.nb
        gr = np.where(N.a2[i] >= N.a2[j], i, j)
        kl = np.where(N.a2[i] >= N.a2[j], j, i)
        ab = np.abs((V[F[kl]] * N.n[gr][:, None, :]).sum(2) - w[gr][:, None]).max(1)
        eben = (ab < 2e-5) & ((N.n[i] * N.n[j]).sum(1) > 1.0 - 1e-6) | (ab < 3e-6) & (N.a2[kl] < 1e-5)
        _c, lab = connected_components(coo_matrix((np.ones(int(eben.sum())), (i[eben], j[eben])), shape=(m, m)), directed=False)
        self.lab = lab
        k = self.k = int(lab.max()) + 1
        self.A = np.bincount(lab, N.a2 / 2, k)
        b = np.zeros(k, dtype=np.int64)                      # groesstes Dreieck gibt Normale und Lage
        o = np.argsort(N.a2, kind='stable')
        b[lab[o]] = o
        self.n, self.w = N.n[b], w[b]
        g = lab[i] != lab[j]
        self.ka = np.flatnonzero(g)                          # gerichtete Randkanten (Nummern in N.E)
        self.von, self.nach = lab[i[g]], lab[j[g]]
        self.p0, self.p1 = V[N.E[self.ka, 0]], V[N.E[self.ka, 1]]
        d = self.p1 - self.p0
        self.ln = np.sqrt((d * d).sum(1))
        self.d = d / np.maximum(self.ln, 1e-30)[:, None]
        self.cos = (self.n[self.von] * self.n[self.nach]).sum(1)
        o = np.argsort(self.von, kind='stable')
        self.ord, self.beg = o, np.searchsorted(self.von[o], np.arange(k + 1))

    def rand(self, f):
        return self.ord[self.beg[f]:self.beg[f + 1]]


MAX_EBENEN = 400          # so viele Teilflaechen (die groessten) kommen als Ebenen neben einer Rundung in Frage


def _streifen(S, fs):
    """Welche der Teilflaechen fs sind selbst nur Streifen einer gebogenen Flaeche? Zwei gegenueberliegende Nachbarn, aehnlich gross und
    um den gleichen kleinen Winkel nach verschiedenen Seiten geknickt. -> {Flaeche}"""
    aus = set()
    c0, c1 = math.cos(math.radians(KNICK)), math.cos(math.radians(0.3))
    for f in fs:
        k = S.rand(f)
        k = k[(S.cos[k] > c0) & (S.cos[k] < c1) & (S.ln[k] > 1e-4)]
        g = np.unique(S.nach[k])
        g = g[(S.A[g] < 3.0 * S.A[f]) & (S.A[f] < 1.5 * S.A[g])]
        if len(g) < 2:
            continue
        d = S.n[g] - S.n[f]
        w = np.sqrt((d * d).sum(1))
        if (((d @ d.T) < -0.5 * w[:, None] * w[None]) & (w[:, None] < 1.4 * w[None]) & (w[None] < 1.4 * w[:, None])).any():
            aus.add(int(f))
    return aus


def _linien(S):
    """Gerade Beruehrlinien: wo an eine groessere Teilflaeche flach etwas anschliesst -> [(Flaeche, Punkt, Richtung, Anfang, Ende)]"""
    ck = math.cos(math.radians(KNICK))
    gross = np.zeros(S.k, dtype=bool)
    gross[np.argsort(-S.A, kind='stable')[:MAX_EBENEN]] = True
    k = np.flatnonzero(gross[S.von] & (S.cos > ck) & (S.ln > 1e-4))
    st = _streifen(S, np.unique(S.von[k]).tolist())
    if st:
        k = k[~np.isin(S.von[k], list(st))]
    je = {}
    for x in k.tolist():
        je.setdefault(int(S.von[x]), []).append(x)
    aus = []
    for f, xs in je.items():
        xs = sorted(xs, key=lambda x: -S.ln[x])
        frei = np.ones(len(xs), dtype=bool)
        X = np.asarray(xs)
        for i, x in enumerate(xs):
            if not frei[i] or S.ln[x] < 0.01:
                continue
            P, d = S.p0[x], S.d[x]
            def ab(Q):
                q = Q - P
                return np.sqrt(np.maximum((q * q).sum(1) - (q @ d) ** 2, 0.0))
            m = frei & (ab(S.p0[X]) < 1e-4) & (ab(S.p1[X]) < 1e-4)
            m[i] = True
            frei &= ~m
            t = np.concatenate([(S.p0[X[m]] - P) @ d, (S.p1[X[m]] - P) @ d])
            aus.append((f, P, d, float(t.min()), float(t.max())))
    return aus


def baender(S):
    """-> ([dict(A, B Teilflaechen, r, innen, d Richtung, n Schritte)], Band je Dreieck oder -1). Ein Band liegt zwischen zwei Ebenen,
    deren Beruehrlinien parallel und gleich weit von der Schnittgeraden entfernt sind; dazwischen liegen alle Punkte auf dem Zylinder"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    N = S.N
    V, F = N.V, N.F
    wer = np.full(len(F), -1, dtype=np.int64)
    L = _linien(S)
    aus = []
    if len(L) < 2:
        return aus, wer
    f = np.asarray([l_[0] for l_ in L])
    P = np.asarray([l_[1] for l_ in L])
    D = np.asarray([l_[2] for l_ in L])
    lo, hi = np.asarray([l_[3] for l_ in L]), np.asarray([l_[4] for l_ in L])
    n = S.n[f]
    paare = []
    for i in range(len(L)):
        j = np.arange(i + 1, len(L))
        if not len(j):
            break
        c = np.clip(n[j] @ n[i], -1.0, 1.0)
        dd = D[j] @ D[i]
        # (kurze Linien haben eine ungenaue Richtung: auf ihrer Laenge duerfen sie nur 1e-4 mm abweichen)
        schief = np.sqrt(np.maximum(1.0 - dd * dd, 0.0)) * np.minimum(hi[j] - lo[j], hi[i] - lo[i])
        g = (f[j] != f[i]) & (c < math.cos(math.radians(5))) & (c > math.cos(math.radians(175))) & (schief < 1e-4) & (np.abs(dd) > 0.999)
        for y in j[g].tolist():
            d = D[i] if hi[i] - lo[i] >= hi[y] - lo[y] else D[y]
            q = P[y] - P[i]
            q = q - d * float(q @ d)
            wi = math.acos(float(np.clip(n[y] @ n[i], -1, 1)))
            r = math.sqrt(float(q @ q)) / (2.0 * math.sin(wi / 2.0))
            if r < 0.01:
                continue
            s = 1 if float(q @ n[i]) > 0 else -1             # innen (Hohlkehle): der Bogen hebt sich von der Ebene ab nach aussen
            M = P[i] + n[i] * (s * r)
            e = M - n[y] * (s * r) - P[y]
            e = e - d * float(e @ d)
            if math.sqrt(float(e @ e)) > 2e-4 + 1e-3 * r:
                continue
            t0 = np.sort([(P[i] - M) @ d + lo[i] * float(D[i] @ d), (P[i] - M) @ d + hi[i] * float(D[i] @ d)])
            t1 = np.sort([(P[y] - M) @ d + lo[y] * float(D[y] @ d), (P[y] - M) @ d + hi[y] * float(D[y] @ d)])
            ueb = min(t0[1], t1[1]) - max(t0[0], t1[0])
            if ueb < min(0.01, 0.1 * r):
                continue
            paare.append((min(S.A[f[i]], S.A[f[y]]), int(f[i]), int(f[y]), r, s, M, d, wi, n[i], n[y]))
    paare.sort(key=lambda x: -x[0])
    ebene = set()
    pv = V[F]
    for _a, fa, fb, r, s, M, d, wi, na, nb in paare:
        if (wer[S.lab == fa] >= 0).any() or (wer[S.lab == fb] >= 0).any():
            continue
        tol = 1e-4 + 1e-3 * r
        q = pv - M
        ax = q @ d
        q = q - ax[..., None] * d
        rad = np.sqrt((q * q).sum(2))
        auf = (np.abs(rad - r) < tol).all(1)
        # Liegen die "Ebenen" selbst ganz auf dem Zylinder, sind sie nur Streifen einer runden Wand
        if auf[S.lab == fa].all() or auf[S.lab == fb].all():
            continue
        cw = math.cos(wi / 2.0) - 1e-3
        mi = _unit(na + nb) * -s                             # vom Mittelpunkt zur Bogenmitte
        kl = N.a2 < 2e-6
        auf &= (wer < 0) & (S.lab != fa) & (S.lab != fb) & ((q @ mi) >= rad * cw - tol).all(1)
        auf &= (np.abs(N.n @ d) < 3e-3) & ((N.n * q.mean(1)).sum(1) * -s > 0.5 * r) | kl & ((q.max(1) - q.min(1)).max(1) < 0.5 * r)
        if not auf.any():
            continue
        i, j = N.t, N.nb
        g = auf[i] & auf[j]
        m = len(F)
        _c, lb = connected_components(coo_matrix((np.ones(int(g.sum())), (i[g], j[g])), shape=(m, m)), directed=False)
        # zusammenhaengende Stuecke, die BEIDE Ebenen beruehren
        ra = np.unique(lb[i[auf[i] & (S.lab[j] == fa)]])
        rb = np.unique(lb[i[auf[i] & (S.lab[j] == fb)]])
        for c in np.intersect1d(ra, rb).tolist():
            t = auf & (lb == c)
            if t.sum() < 2:
                continue
            nw = np.diff(np.sort(np.arctan2(q[t] @ np.cross(d, mi), q[t] @ mi).reshape(-1)))
            sn = max(2, int((nw > 0.3 * nw.max()).sum()))    # Schritte: Zahl der deutlichen Spruenge im Winkel
            wer[t] = len(aus)
            ebene |= {fa, fb}
            aus.append(dict(A=fa, B=fb, r=float(r), innen=s > 0, d=d, n=min(sn, 128), winkel=math.degrees(wi)))
    return aus, wer


def _ecken(S, bd, wer):
    """Glatte Reste zwischen den Baendern: zusammenhaengende Dreiecke, die weder zu einem Band noch zu einer seiner Ebenen gehoeren
    -> (Zahl, Ecke je Dreieck oder -1)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    N = S.N
    eb = np.zeros(S.k, dtype=bool)
    for b in bd:
        eb[[b['A'], b['B']]] = True
    frei = (wer < 0) & ~eb[S.lab]
    i, j = N.t, N.nb
    # (Nadeln: ihre Normale ist Zufall, sie verbinden immer)
    weich = ((N.n[i] * N.n[j]).sum(1) > math.cos(math.radians(KNICK))) | (N.a2[i] < 1e-6) | (N.a2[j] < 1e-6)
    g = frei[i] & frei[j] & weich
    m = len(N.F)
    _c, lb = connected_components(coo_matrix((np.ones(int(g.sum())), (i[g], j[g])), shape=(m, m)), directed=False)
    an = np.unique(lb[i[frei[i] & (wer[j] >= 0) & weich]])
    aus = np.full(m, -1, dtype=np.int64)
    for nr, c in enumerate(an.tolist()):
        aus[frei & (lb == c)] = nr
    return len(an), aus


def zurueck(T, nah=None, weit=1e-2):
    """T (n,3,3) Netz in der Welt; nah: Punkte (k,3) - nur Rundungen, die mit einer Rundung an einem dieser Punkte zusammenhaengen,
    sonst alle -> dict(T, kanten, weg = Zahl der Baender) oder None"""
    GRUND['fail'] = ''
    try:
        return _zurueck(T, nah, weit)
    except _Nein as ex:
        GRUND['fail'] = str(ex)
    except Exception as ex:   # noqa - lieber gar nicht zuruecknehmen als falsch
        GRUND['fail'] = repr(ex)
    return None


def _zurueck(T, nah, weit):
    S = Flaechen(T)
    bd, wer = baender(S)
    if not bd:
        raise _Nein('keine Rundung erkannt')
    ne, ek = _ecken(S, bd, wer)
    N = S.N
    V, F, lab = N.V, N.F, S.lab
    nb = len(bd)
    # Gruppe je Dreieck: 0..nb-1 Band, nb.. Ecke, -1 bleibt; Gruppen mit gemeinsamen Punkten gehoeren zusammen
    fg = np.where(wer >= 0, wer, np.where(ek >= 0, nb + ek, -1))
    pg = [np.unique(F[fg == x]) for x in range(nb + ne)]
    if nah is not None:
        an = {}
        for x, p in enumerate(pg):
            for v in p.tolist():
                an.setdefault(v, []).append(x)
        nah = np.asarray(nah, dtype=np.float64).reshape(-1, 3)
        offen = [x for x, p in enumerate(pg) if len(p) and min(float(np.sqrt(((V[p] - q) ** 2).sum(1)).min()) for q in nah) < weit]
        da = set(offen)
        while offen:
            for v in pg[offen.pop()].tolist():
                for y in an[v]:
                    if y not in da:
                        da.add(y)
                        offen.append(y)
        if not da:
            raise _Nein('keine Rundung an dieser Stelle')
    else:
        da = set(range(nb + ne))
    eb = [None] * (nb + ne)                                  # Ebenen je Gruppe
    for x in range(nb):
        eb[x] = {bd[x]['A'], bd[x]['B']}
    inc = {}
    for x in da:
        for v in pg[x].tolist():
            inc.setdefault(v, set()).add(x)
    for x in da:
        if x >= nb:
            m = set()
            for v in pg[x].tolist():
                for y in inc[v]:
                    if y < nb:
                        m |= eb[y]
            eb[x] = m
    # Flaechen, die bleiben und einen Punkt der Rundungen beruehren
    bleibt = ~np.isin(fg, sorted(da))
    bew = np.zeros(len(V), dtype=bool)
    bew[list(inc)] = True
    ber = np.unique(lab[bleibt & bew[F].any(1)])
    fv = {}
    for t in np.flatnonzero(bleibt & bew[F].any(1)).tolist():
        for v in F[t].tolist():
            if bew[v]:
                fv.setdefault(v, set()).add(int(lab[t]))
    rmax = max(bd[x]['r'] for x in da if x < nb)
    W = V.copy()
    je = {}
    for v, gs in inc.items():
        m = set(fv.get(v, ()))
        for x in gs:
            m |= eb[x]
        je.setdefault(tuple(sorted(m)), []).append(v)
    for m, vs in je.items():                                 # Punkte mit denselben Ebenen: auf deren Schnitt, auf dem kuerzesten Weg
        A = S.n[list(m)]
        b = S.w[list(m)][None] - V[vs] @ A.T
        u, sv, vt = np.linalg.svd(A, full_matrices=False)
        k = sv > 1e-2 * sv[0]
        d = (b @ u) * np.where(k, 1.0 / np.where(k, sv, 1.0), 0.0) @ vt
        if np.abs(d @ A.T - b).max() > 2e-4 or float((d * d).sum(1).max()) > (12.0 * rmax) ** 2:
            raise _Nein('Ebenen treffen sich nicht')
        W[vs] = V[vs] + d
    # gleiche Punkte zusammenlegen
    ids = np.arange(len(V))
    li = np.asarray(sorted(inc))
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    # (an einer Ecke fallen Tausende Punkte zusammen: erst gleiche auf einem Raster, dann nur noch deren Vertreter vergleichen)
    _u, rep, inv = np.unique(np.round(W[li] / 1e-4).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    inv = np.asarray(inv).reshape(-1)
    pr = cKDTree(W[li[rep]]).query_pairs(2e-4, output_type='ndarray')
    _c, lb = connected_components(coo_matrix((np.ones(len(pr)), (pr[:, 0], pr[:, 1])), shape=(len(rep), len(rep))), directed=False)
    erst = np.full(int(lb.max()) + 1, -1, dtype=np.int64)
    for x, c in enumerate(lb.tolist()):
        if erst[c] < 0:
            erst[c] = li[rep[x]]
    ids[li] = erst[lb[inv]]
    neu_v = np.unique(ids[li])
    tn = cKDTree(W[neu_v])
    from . import ballround
    mf = ballround._mf()
    aus = [F[bleibt & ~np.isin(lab, ber)]]
    for f in ber.tolist():
        i = S.ka[S.rand(f)]
        K = {}
        for a, b in ids[N.E[i]].tolist():
            if a == b:
                continue
            # Punkte, die durch das Zuruecknehmen auf diese Kante gerutscht sind, gehoeren hinein (die Nachbarflaeche hat sie auch)
            zw = [a, b]
            d = W[b] - W[a]
            L = math.sqrt(float(d @ d))
            if bew[a] or bew[b] or L > 0:
                c = [int(neu_v[q]) for q in tn.query_ball_point((W[a] + W[b]) / 2.0, L / 2.0 + 1e-6)]
                c = [q for q in c if q not in (a, b)]
                if c:
                    t = ((W[c] - W[a]) @ d) / (L * L)
                    h = np.sqrt((((W[c] - W[a]) - t[:, None] * d) ** 2).sum(1))
                    zw = [a] + [q for _t, q in sorted((float(t[j]), c[j]) for j in range(len(c)) if h[j] < 2e-4 and 0 < t[j] < 1)] + [b]
            for x, y in zip(zw[:-1], zw[1:]):
                if K.get((y, x), 0) > 0:
                    K[(y, x)] -= 1
                else:
                    K[(x, y)] = K.get((x, y), 0) + 1
        kant = [e for e, x in K.items() for _ in range(x)]
        if not kant:
            continue
        n = S.n[f]
        e1 = _unit(np.cross([1.0, 0, 0] if abs(n[0]) < 0.9 else [0, 1.0, 0], n))
        e2 = np.cross(n, e1)
        P2 = np.stack([W @ e1, W @ e2], 1)
        loops = _zuege(P2, kant)
        if loops is None:
            raise _Nein('Umriss')
        ar = sum(0.5 * float((P2[lp][:, 0] * np.roll(P2[lp][:, 1], -1) - np.roll(P2[lp][:, 0], -1) * P2[lp][:, 1]).sum()) for lp in loops)
        if ar <= 0:
            raise _Nein('Flaeche umgestuelpt')
        tri = np.asarray(mf.triangulate([P2[lp] for lp in loops]))
        nrn = np.concatenate([np.asarray(lp) for lp in loops])
        aus.append(nrn[tri])
    G = np.concatenate(aus)
    T0 = W[G]
    m0 = ballround.from_tris(T0)
    if m0 is None or m0.volume() <= 0 or len(m0.decompose()) != len(ballround.from_tris(T).decompose()):
        raise _Nein('nicht geschlossen')
    # die gerundeten Kanten: Schnittgerade jedes Bandes, so weit seine Punkte reichen
    kanten = []
    for x in sorted(da):
        if x < nb:
            b = bd[x]
            X = W[pg[x]]
            t = X @ b['d']
            kanten.append((X[int(t.argmin())].copy(), X[int(t.argmax())].copy(), float(b['r']), int(b['n']), bool(b['innen'])))
    return dict(T=T0, kanten=kanten, weg=len(kanten))


def _glatte_zahl(r):
    """Gemessener Radius -> so, wie er wohl eingegeben wurde (auf Hundertstel, wenn er dicht daran liegt)"""
    q = round(r, 2)
    return q if q > 0 and abs(q - r) < 5e-4 + 2e-3 * r else round(r, 4)


def basis(T, nah, thr, farben=None):
    """Rundungen an den Punkten nah (k,3) zuruecknehmen und die Gegenprobe machen: scharfer Koerper + dieselben Rundungen muss wieder T
    ergeben (hoechstens ein paar Hundertstel daneben). farben: Farbe je Dreieck von T (Liste) oder eine Farbe
    -> dict(polys, edges, chosen, corners, thr, order, stumpf) oder None (GRUND['fail'])"""
    from . import ballround, csg, fillet, planefillet
    z = zurueck(T, nah)
    if z is None:
        return None
    T0 = z['T']
    col = farben
    if isinstance(farben, (list, tuple)):
        names = list(dict.fromkeys(farben))
        nr = {c: i for i, c in enumerate(names)}
        ci = ballround.colors_for(T0, T, np.asarray([nr[c] for c in farben], dtype=np.int64))
        col = [names[i] for i in ci.tolist()]
    paare = [([tuple(p) for p in t], col[i] if isinstance(col, list) else col) for i, t in enumerate(T0.tolist())]
    polys = csg.polys_from(paare)
    E = fillet.find_sharp_edges(polys, thr)
    if not E:
        GRUND['fail'] = 'keine Kanten'
        return None
    A = np.asarray([e['C0'] for e in E], dtype=np.float64)
    B = np.asarray([e['C1'] for e in E], dtype=np.float64)
    chosen = {}
    for P, Q, r, n, innen in z['kanten']:
        d = Q - P
        L = math.sqrt(float(d @ d))
        if L < 1e-3:
            continue
        d = d / L
        ta, tb = (A - P) @ d, (B - P) @ d
        ha = np.sqrt(np.maximum(((A - P) ** 2).sum(1) - ta ** 2, 0.0))
        hb = np.sqrt(np.maximum(((B - P) ** 2).sum(1) - tb ** 2, 0.0))
        g = (ha < 1e-3) & (hb < 1e-3) & (np.minimum(ta, tb) > -2e-3) & (np.maximum(ta, tb) < L + 2e-3)
        js = [j for j in np.flatnonzero(g).tolist() if bool(E[j].get('convex', True)) != innen]
        if abs(float(np.abs(tb - ta)[js].sum()) - L) > 5e-3 + 1e-3 * L:
            GRUND['fail'] = 'Kante nicht gefunden'           # (nur ein Teil einer laengeren Kante war gerundet)
            return None
        for j in js:
            chosen[j] = (_glatte_zahl(r), int(max(1, min(32, n))))
    if not chosen:
        GRUND['fail'] = 'keine Kante'
        return None
    bs = dict(polys=polys, edges=E, chosen=chosen, corners={}, thr=thr, order=[('e', j) for j in chosen], tri=T0)
    # Gegenprobe. Wo ein freies Ende abweicht, war die Rundung stumpf abgeschnitten - das bleibt dann so
    enden = {}
    for j in chosen:
        for X in (E[j]['C0'], E[j]['C1']):
            enden.setdefault(tuple(round(float(x), 3) for x in X), []).append(X)
    enden = [v[0] for v in enden.values() if len(v) == 1]
    stumpf = []
    orc = ballround._Oracle(np.asarray(T, dtype=np.float64).reshape(-1, 3, 3))
    # (grobe Boegen genuegen, solange ihre Pfeilhoehe unter 0,004 mm bleibt: 7 statt 32 Schritte, ein Mehrfaches schneller)
    prob = {j: (r, min(n, max(2, math.ceil(math.pi / 4.0 / math.acos(max(0.5, 1.0 - 0.004 / r)))))) for j, (r, n) in chosen.items()}
    for lagen in (False, True):
        for _ in range(2):
            T1, info = planefillet.round_edges(T0, E, prob, lagen, stumpf)
            if T1 is None or info.get('limited'):
                break
            ab = _abweichung(T, T1, orc)
            if ab is None:
                break
            if not len(ab):
                bs['stumpf'] = stumpf
                return bs
            rm = 1.6 * max(v[0] for v in chosen.values())
            neu = [P for P in enden if P not in stumpf and np.sqrt(((ab - np.asarray(P)) ** 2).sum(1)).min() < rm]
            if not neu:
                break
            stumpf = stumpf + neu
        stumpf = []
    GRUND['fail'] = 'Gegenprobe'
    return None


def _abweichung(T, T1, orc):
    """Punkte, an denen die Koerper T und T1 mehr als ein paar Hundertstel auseinander liegen -> (k,3) (leer = gleich) oder None"""
    from . import ballround
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    o1 = ballround._Oracle(T1)
    if not orc.ok or not o1.ok:
        return None
    aus = []
    for X, o in ((T1, orc), (T, o1)):
        P = np.unique(np.concatenate([X.reshape(-1, 3), X.mean(1)]).round(5), axis=0)
        w = np.sqrt(((P - o.nearest(P)) ** 2).sum(1))
        aus.append(P[w > 0.02])
    return np.concatenate(aus)


def grenzt(T, P, tol=2e-3):
    """Liegt der Punkt P am Rand einer Rundung (flache Knicke an seinen Kanten)? Schnelle Vorpruefung"""
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    t = T[(np.abs(T - np.asarray(P, dtype=np.float64)).max(2) < tol).any(1)]
    if len(t) < 3:
        return False
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    a = np.sqrt((n * n).sum(1))
    n = n[a > 1e-7] / a[a > 1e-7][:, None]
    w = np.degrees(np.arccos(np.clip(n @ n.T, -1.0, 1.0)))
    return bool(((w > 0.5) & (w < KNICK)).any())


def uebertragen(E0, E1, js):
    """Kanten js der Liste E0 in E1 wiederfinden (dort koennen sie laenger sein, weil eine Rundung zurueckgenommen wurde)
    -> {j: Index in E1}; fehlende stehen nicht darin"""
    if not E1:
        return {}
    A = np.asarray([e['C0'] for e in E1], dtype=np.float64)
    B = np.asarray([e['C1'] for e in E1], dtype=np.float64)
    L = np.sqrt(((B - A) ** 2).sum(1))
    U = (B - A) / np.maximum(L, 1e-12)[:, None]
    aus = {}
    for j in js:
        P, Q = np.asarray(E0[j]['C0'], dtype=np.float64), np.asarray(E0[j]['C1'], dtype=np.float64)
        M = (P + Q) / 2.0
        d = (Q - P) / max(1e-12, math.dist(P, Q))
        t = ((M - A) * U).sum(1)
        ab = np.sqrt(np.maximum(((M - A) ** 2).sum(1) - t * t, 0.0))
        g = np.flatnonzero((np.abs(U @ d) > 0.9999) & (ab < 1e-3) & (t > -1e-3) & (t < L + 1e-3))
        if len(g):
            aus[j] = int(g[ab[g].argmin()])
    return aus
