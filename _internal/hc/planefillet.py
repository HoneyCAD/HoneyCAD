# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Selektives Glaetten an ebenen Flaechen (seit 0.168.0): der Rand einer ebenen Flaeche wird ueber ihre Hoehenlinien gerundet.

Fast jede angeklickte Kante eines Netzes (Deckel, Generator-Teil, STL, Ausschnitt) begrenzt auf einer Seite eine EBENE Flaeche.
Die Rollkugel an so einer Kante laesst sich in der Ebene rechnen: in der Tiefe t liegt die Rundung ueberall im gleichen Abstand s(t)
vom Umriss. Aus dem Umriss entstehen also Schritte + 1 ineinander liegende Hoehenlinien (genau versetzter Umriss, Clipper), dazwischen
je ein Band aus Dreiecken. Die Baender koennen sich nicht falten - sie liegen in der Draufsicht lueckenlos nebeneinander -, egal wie
kurz und unregelmaessig die Kantenstuecke sind, wie eng die Boegen und wie duenn der Koerper unter der Flaeche ist (die gegenueber
liegende Seite spielt keine Rolle, anders als bei hc.ballround). Dieses Werkzeug wird vom Koerper abgezogen (Aussenkante) bzw.
angefuegt (Innenkante). Fase: nur zwei Hoehenlinien.

Enden: laeuft die Nachbarkante quer weg, geht die Rundung bis zu ihr durch; laeuft sie (fast) gerade weiter, bleibt die Kugel dort
stehen (runder Auslauf). Geht eine gewaehlte Innenkante in gerader Linie in eine gewaehlte Aussenkante ueber (Wand neben einer
Oeffnung), enden beide in der gemeinsamen Gehrungsebene (0.171.0). Treffen sich gewaehlte Kanten verschiedener Ebenen in einer Ecke, wird nacheinander gerechnet: der Umriss
der naechsten Flaeche hat dann schon die runde Ecke - es entsteht die Kugelecke.
Passt der Radius nicht (Wand zu niedrig, Flaeche zu schmal), wird der groesste passende genommen (info['rmin']).

round_edges(tris, edges, chosen) -> (Dreiecksfeld oder None, info)"""
import math

import numpy as np

EPS = 0.02                # mm: so weit steht das Werkzeug ueber den Koerper hinaus
ENDE = math.radians(150)  # Innenwinkel am Kettenende: darunter geht die Rundung bis zur Nachbarkante durch, darueber bleibt die Kugel stehen
PHI_TOL = math.radians(2.0)
RECHT = math.radians(0.03)     # so nah an 90 Grad gilt als genau rechtwinklig (0,3 waren zu viel: bei 1 mm liegt die Wand 5 Tausendstel daneben)
PLAN_TOL = 2e-3
MIN_SHARE = 0.12          # kleiner als dieser Teil des gewuenschten Radius wird nicht gerundet
MAX_CHAINS = 400
BOGEN = 1000              # Kennung (+1000) der Bogenstuecke, um die ein Fuss herumlaeuft (_chains, weiter)


class Unfit(Exception):
    """Diese Auswahl laesst sich ueber die ebene Flaeche nicht runden (Grund als Text)"""


def _unit(a):
    a = np.asarray(a, dtype=np.float64)
    return a / max(1e-30, math.sqrt(float((a * a).sum())))


def _unit_rows(a):
    return a / np.maximum(np.sqrt((a * a).sum(1)), 1e-30)[:, None]


def _huelle(P):
    """konvexe Huelle weniger Punkte (gegen den Uhrzeigersinn)"""
    P = sorted((float(p[0]), float(p[1])) for p in P)

    def halb(ps):
        h = []
        for p in ps:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return np.asarray(halb(P) + halb(P[::-1]))


def _rot90(d):
    return np.array([-d[1], d[0]])


# ---------------------------------------------------------------- Koerper
def _solid(v, f):
    from . import ballround
    m = ballround._mf()
    if hasattr(m, 'Mesh64'):
        me = m.Mesh64(vert_properties=np.ascontiguousarray(v, dtype=np.float64), tri_verts=np.ascontiguousarray(f, dtype=np.uint64))
    else:
        me = m.Mesh(vert_properties=np.ascontiguousarray(v, dtype=np.float32), tri_verts=np.ascontiguousarray(f, dtype=np.uint32))
    s = m.Manifold(me)
    if s.status() != m.Error.NoError or s.is_empty():
        return None
    p = np.asarray(v, dtype=np.float64)[np.asarray(f, dtype=np.int64)]
    p = p - p.reshape(-1, 3).mean(0)
    vol = float(np.einsum('ij,ij->i', p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()) / 6.0
    # beim Einlesen verzogen (Dreieck quer durch den Koerper)? Dann lieber gar nicht
    return s if abs(s.volume() - vol) < 1e-3 * abs(vol) + 1e-6 else None


def _heal(v, f):
    """Loecher ohne Flaeche schliessen: beim Umrechnen in Vielecke fallen Dreiecke weg, deren Ecken auf einer Geraden liegen"""
    n = len(v)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    offen = e[~np.isin(e[:, 0] * n + e[:, 1], e[:, 1] * n + e[:, 0])]
    if not len(offen) or len(offen) > 3000:
        return f
    nach = {}
    for a, b in offen.tolist():
        nach.setdefault(b, []).append(a)                    # Loch andersherum umlaufen
    neu = []
    while nach:
        a0 = next(iter(nach))
        lp, a = [a0], a0
        while True:
            z = nach.get(a)
            if not z:
                return f
            b = z.pop()
            if not z:
                del nach[a]
            if b == a0:
                break
            lp.append(b)
            a = b
            if len(lp) > 60:
                return f
        P = v[lp]
        i = int(((P - P[0]) ** 2).sum(1).argmax())          # die beiden Enden der Geraden
        j = int(((P - P[i]) ** 2).sum(1).argmax())
        if _segdist(P, P[i:i + 1], P[j:j + 1]).max() > 2e-4:
            return f
        # von einem Ende aus auffaechern (laengs der Geraden der Reihe nach)
        lp = lp[i:] + lp[:i]
        neu += [(lp[0], lp[k], lp[k + 1]) for k in range(1, len(lp) - 1)]
    return np.concatenate([f, np.asarray(neu, dtype=f.dtype).reshape(-1, 3)])


def _glatt(man, tol):
    """Hauchduenne Reste und Falten ohne Dicke entfernen. Das Vereinfachen verzieht sehr selten ein grosses Dreieck (alle Ecken liegen
    richtig, aber es spannt sich quer durch eine Kehle) - darum muss jedes neue Dreieck auf dem Koerper von vorher liegen"""
    from . import ballround
    orc = None
    for m2 in (man.as_original().simplify(tol), man.simplify(tol), man.simplify(0.05 * tol)):
        if m2.is_empty() or abs(m2.volume() - man.volume()) >= 1e-4 * abs(man.volume()):
            continue
        if orc is None:
            orc = ballround._Oracle(ballround.to_tris(man))
            if not orc.ok:
                return man
        T = ballround.to_tris(m2)
        X = np.concatenate([T.mean(1), (T[:, 0] + T[:, 1]) / 2.0, (T[:, 1] + T[:, 2]) / 2.0, (T[:, 2] + T[:, 0]) / 2.0])
        if float(((X - orc.nearest(X)) ** 2).sum(1).max()) < (1e-3 + 2.0 * tol) ** 2:
            return m2
    return man


class _Body:
    """Netz mit Nachbarschaft und Abstandsfeld"""

    def __init__(self, man):
        from . import ballround
        self.man = man
        self.v, self.f, _me = ballround._mesh(man)
        p = self.v[self.f]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        self.a2 = np.sqrt((n * n).sum(1))
        self.n = n / np.maximum(self.a2, 1e-30)[:, None]
        # Splitter aus Schnittrechnungen: ihre Richtung ist Zufall, sie gehoeren zu jeder Ebene, in der ihre drei Punkte liegen
        lang = np.sqrt(np.stack([((p[:, (k + 1) % 3] - p[:, k]) ** 2).sum(1) for k in range(3)], 1).max(1))
        self.schmal = self.a2 < 5e-3 * lang
        self._orc = None

    def oracle(self):
        if self._orc is None:
            from . import ballround
            self._orc = ballround._Oracle(self.v[self.f])
        return self._orc

    def dist(self, P):
        P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
        return np.sqrt(((P - self.oracle().nearest(P)) ** 2).sum(1))


# ---------------------------------------------------------------- ebene Flaeche
class _Face:
    """Ebene Flaeche des Koerpers (Normale n, Lage w): Umrisslinien in der Ebene, Flaeche links der Laufrichtung"""

    def __init__(self, body, n, w, near):
        self.n = n = _unit(n)
        h = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        self.e1 = _unit(np.cross(h, n))
        self.e2 = np.cross(n, self.e1)
        v, f = body.v, body.f
        d = v @ n - w
        on = np.abs(d) < PLAN_TOL
        t = np.flatnonzero(on[f].all(1) & ((body.n @ n > 0.9) | body.schmal))
        if not len(t):
            raise Unfit('keine ebene Flaeche')
        self.w = float(np.average(v[f[t]].reshape(-1, 3) @ n, weights=np.repeat(np.maximum(body.a2[t], 1e-12), 3)))
        F = f[t]
        E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        nv = len(v) + 1
        k, kr = E[:, 0] * nv + E[:, 1], E[:, 1] * nv + E[:, 0]
        rand = ~np.isin(k, kr)
        # nur Teilflaechen, an deren Rand gewaehlte Kanten liegen
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        o = np.argsort(np.minimum(k, kr), kind='stable')
        ks = np.minimum(k, kr)[o]
        same = np.flatnonzero(ks[1:] == ks[:-1])
        ti = np.tile(np.arange(len(F)), 3)
        _c, lab = connected_components(coo_matrix((np.ones(len(same)), (ti[o[same]], ti[o[same + 1]])), shape=(len(F), len(F))), directed=False)
        bE, bl = E[rand], lab[ti[rand]]
        M = (v[bE[:, 0]] + v[bE[:, 1]]) / 2.0
        hit = near(M, v[bE[:, 0]], v[bE[:, 1]])
        keep = np.isin(bl, np.unique(bl[hit]))
        bE = bE[keep]
        if not len(bE):
            raise Unfit('Kante nicht am Rand der Flaeche')
        self.P = np.stack([v @ self.e1, v @ self.e2], 1)
        self.loops = self._walk(bE)
        self.tri = t[np.isin(lab, np.unique(bl[hit]))]

    def _walk(self, bE):
        """Randkanten -> geschlossene Linienzuege; an Beruehrpunkten immer so abbiegen, dass sich Zuege nicht kreuzen"""
        out = {}
        for a, b in bE.tolist():
            out.setdefault(a, []).append(b)
        P, loops = self.P, []
        while out:
            a0 = next(iter(out))
            a, b, lp = a0, out[a0].pop(), [a0]
            if not out[a0]:
                del out[a0]
            while b != a0:
                lp.append(b)
                nx = out.get(b)
                if not nx:
                    raise Unfit('Rand der Flaeche ist offen')
                if len(nx) == 1:
                    c = nx[0]
                else:                                       # am weitesten links halten (Flaeche liegt links)
                    di = P[b] - P[a]
                    c = max(nx, key=lambda q: math.atan2(di[0] * (P[q] - P[b])[1] - di[1] * (P[q] - P[b])[0], float(di @ (P[q] - P[b]))))
                nx.remove(c)
                if not nx:
                    del out[b]
                a, b = b, c
                if len(lp) > len(bE) + 2:
                    raise Unfit('Rand der Flaeche ist verschlungen')
            if len(lp) >= 3:
                loops.append(lp)
        return loops

    def world(self, xy, z):
        return self.e1 * xy[:, :1] + self.e2 * xy[:, 1:2] + self.n * (self.w + np.asarray(z, dtype=np.float64))[:, None]


def _segdist(P, A, B):
    from . import selrcheck
    return selrcheck._seg_dist(np.asarray(P, dtype=np.float64), A, B)


# ---------------------------------------------------------------- Ketten auf dem Umriss
class _Chain:
    """gewaehltes Stueck eines Umrisses: pts (k,2) in Laufrichtung (Flaeche links), closed; phi, konvex, r, steps"""


LUECKE = 0.2             # mm: winzige Randstuecke zwischen zwei gewaehlten gehoeren dazu (etwas mehr als fillet2.LUECKE)


def _clean(pts, mark, keep):
    """doppelte und auf einer Geraden liegende Punkte aus einem geschlossenen Zug nehmen (mark: Kennzahl je Kante i -> i+1)"""
    pts, mark = [np.asarray(p, dtype=np.float64) for p in pts], list(mark)
    i, still = 0, 0
    while len(pts) > 3 and still <= len(pts):
        n = len(pts)
        i %= n
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        u, w = b - a, c - b
        lu, lw = math.hypot(*u), math.hypot(*w)
        weg = False
        if lu < 1e-6 or lw < 1e-6:
            weg = True
        elif mark[i - 1] == mark[i]:
            ac = c - a
            la = math.hypot(*ac)
            weg = la > 1e-9 and abs(ac[0] * u[1] - ac[1] * u[0]) / la < keep and float(u @ w) > 0
        if weg:
            if lw < 1e-6 or lu >= 1e-6:                     # Kante i-1 uebernimmt
                mk = mark[i - 1]
            else:
                mk = mark[i]
            del pts[i]
            del mark[i]
            mark[i - 1 if i > 0 else -1] = mk
            i -= 1
            still = 0
        else:
            i += 1
            still += 1
    return pts, mark


def _deckung(a, b, A, B):
    """Welche Teile der Strecke a -> b decken die Strecken A -> B ab? -> [(von, bis)] in mm ab a; Luecken bis LUECKE zaehlen mit.
    (Die erste Rundung fasst Randstuecke zusammen: eine Kante des Koerpers kann aus mehreren gewaehlten Stuecken bestehen.)"""
    u = b - a
    ln = float(np.sqrt(u @ u))
    if ln < 1e-9:
        return []
    u = u / ln
    ta, tb = (A - a) @ u, (B - a) @ u
    qa = np.sqrt(np.maximum(((A - a) ** 2).sum(1) - ta ** 2, 0.0))
    qb = np.sqrt(np.maximum(((B - a) ** 2).sum(1) - tb ** 2, 0.0))
    lo, hi = np.minimum(ta, tb), np.maximum(ta, tb)
    # (parallel und dicht daran: beide Enden, bei laengeren Stuecken die Stelle neben dieser Kante)
    q0, q1 = np.where(ta <= tb, qa, qb), np.where(ta <= tb, qb, qa)
    d = np.maximum(hi - lo, 1e-12)
    m0, m1 = np.clip(lo, 0.0, ln), np.clip(hi, 0.0, ln)
    ql, qh = q0 + (q1 - q0) * (m0 - lo) / d, q0 + (q1 - q0) * (m1 - lo) / d
    ok = (m1 - m0 > 1e-6) & (np.maximum(ql, qh) < 0.012) & (np.abs(tb - ta) > 0.98 * np.sqrt(((B - A) ** 2).sum(1)))
    out = []
    for x, y in sorted(zip(m0[ok].tolist(), m1[ok].tolist())):
        if out and x - out[-1][1] < LUECKE:
            out[-1][1] = max(out[-1][1], y)
        else:
            out.append([x, y])
    return [tuple(q) for q in out]


def _angelegt(V, W, frei, A, B):
    """Randkanten V -> W (nur die mit frei), auf denen gewaehlte Strecken A -> B liegen -> [(Kante, Nummern der Strecken)]"""
    fr = np.flatnonzero(frei)
    if not len(fr):
        return []
    s = np.flatnonzero(_segdist((A + B) / 2.0, V[fr], W[fr]) < 0.012)
    if not len(s):
        return []
    ln = np.sqrt(((W[fr] - V[fr]) ** 2).sum(1))
    fr = fr[_segdist((V[fr] + W[fr]) / 2.0, A[s], B[s]) < ln / 2.0 + 0.012]
    out = []
    X = (A[s] + B[s]) / 2.0
    for q in fr.tolist():
        k = s[_segdist(X, V[q:q + 1], W[q:q + 1]) < 0.012]
        if len(k):
            out.append((q, k))
    return out


def _chains(face, body, segs, alt_dist=None, weiter=False):
    """Welche Randstuecke sind gewaehlt? segs: (A (k,3), B (k,3), Kennung je Strecke). -> [(pts, mark, loop-Richtung)] je Umriss"""
    A, B, kn = segs
    out = []
    for lp in face.loops:
        V, P2 = body.v[lp], face.P[lp]
        W = np.roll(V, -1, 0)
        M = (V + W) / 2.0
        mark = np.full(len(lp), -1, dtype=np.int64)
        for kk in np.unique(kn):
            s = kn == kk
            d = np.maximum(_segdist(M, A[s], B[s]), 0.5 * np.maximum(_segdist(V, A[s], B[s]), _segdist(W, A[s], B[s])))
            mark[(d < 0.012) & (mark < 0)] = kk
        # Kanten, deren Mitte frei liegt: aus mehreren gewaehlten Stuecken zusammengesetzt? Sonst an deren Enden teilen
        teil = {}
        for q, s in _angelegt(V, W, mark < 0, A, B):
            ln = math.dist(V[q], W[q])
            for kk in np.unique(kn[s]):
                w = s[kn[s] == kk]
                st = [(0.0 if x < 0.024 else x, ln if ln - y < 0.024 else y) for x, y in _deckung(V[q], W[q], A[w], B[w])]
                if len(st) == 1 and st[0] == (0.0, ln):
                    mark[q] = kk
                    break
                teil.setdefault(q, []).extend((x, y, kk) for x, y in st)
        if teil:
            V2, P3, mk2 = [], [], []
            for q in range(len(lp)):
                V2.append(V[q])
                P3.append(P2[q])
                mk2.append(mark[q])
                if q not in teil or mark[q] >= 0:
                    continue
                ln, p2 = math.dist(V[q], W[q]), P2[(q + 1) % len(lp)]
                for x, y, kk in sorted(teil[q]):
                    for t, k2 in ((x, kk), (y, -1)):
                        if t <= 0.0:
                            mk2[-1] = k2
                        elif t < ln:
                            V2.append(V[q] + (W[q] - V[q]) * (t / ln))
                            P3.append(P2[q] + (p2 - P2[q]) * (t / ln))
                            mk2.append(k2)
            V, P2, mark = np.asarray(V2), np.asarray(P3), np.asarray(mk2, dtype=np.int64)
            W = np.roll(V, -1, 0)
            M = (V + W) / 2.0
        ln = np.sqrt(((W - V) ** 2).sum(1))
        neu = np.zeros(len(V), dtype=bool)
        if alt_dist is not None:
            neu = alt_dist(M) > 1e-3
        # Luecken: winzige oder erst durch die vorige Rundung entstandene Stuecke zwischen zwei gewaehlten gehoeren dazu
        if (mark >= 0).any() and (mark < 0).any():
            n = len(V)
            st = int(np.flatnonzero(mark >= 0)[0])
            i = st
            end = st + n
            while i < end:
                if mark[i % n] >= 0:
                    i += 1
                    continue
                j = i
                while mark[j % n] < 0 and j < end:
                    j += 1
                run = [q % n for q in range(i, j)]
                a, b = mark[(i - 1) % n], mark[j % n]
                if a == b and (ln[run].sum() < LUECKE or neu[run].all()):
                    mark[run] = a
                i = j
            if weiter:                                      # um die gerade gerundete Seitenkante herum: der Bogen am Fuss gehoert dazu
                D_ = (np.roll(P2, -1, 0) - P2) / np.maximum(ln, 1e-12)[:, None]
                for q0 in np.flatnonzero(mark >= 0).tolist():
                    for s_ in (1, -1):
                        q = q0
                        for _ in range(n):
                            x = (q + s_) % n
                            if mark[x] >= 0 or not neu[x] or float(D_[q] @ D_[x]) < math.cos(math.radians(32.0)):
                                break
                            mark[x] = mark[q] % BOGEN + BOGEN
                            q = x
        pts, mk = _clean(list(P2), mark.tolist(), 2e-4)
        q = np.asarray(pts)
        if len(q) < 3 or abs(_area(q)) < 2e-3 * float(np.sqrt(((np.roll(q, -1, 0) - q) ** 2).sum(1)).sum()):
            continue                                        # Splitter: schmaler als ein paar Tausendstel
        out.append((np.asarray(pts), np.asarray(mk)))
    return out


# ---------------------------------------------------------------- Hoehenlinien -> Werkzeug
def _polys(cs):
    """Umrisse als Punktfelder, ohne Punkte, die praktisch aufeinander liegen (an so einem Paar klappt sonst beim Einlesen ein Dreieck
    quer durch den Koerper)"""
    aus = []
    for p in cs.to_polygons():
        p = np.asarray(p, dtype=np.float64)
        for _ in range(3):
            weg = ((p - np.roll(p, 1, 0)) ** 2).sum(1) < 1e-12
            if not weg.any():
                break
            weg[1:] &= ~weg[:-1]                            # (von mehreren hintereinander nicht alle auf einmal)
            p = p[~weg]
        if len(p) >= 3:
            aus.append(p)
    return aus


def _area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float((x * np.roll(y, -1) - y * np.roll(x, -1)).sum())


class _Tool:
    def __init__(self):
        self.V, self.F, self.n = [], [], 0

    def add(self, xy, z):
        """Punkte einer Hoehenlinie -> Nummern"""
        i = np.arange(self.n, self.n + len(xy))
        self.V.append(np.column_stack([xy, np.broadcast_to(np.asarray(z, dtype=np.float64), (len(xy),))]))
        self.n += len(xy)
        return i


def _match(P, Q, lim):
    """Punkt fuer Punkt zusammengehoerige Linien? -> Versatz oder None"""
    if len(P) != len(Q):
        return None
    k = int(((Q - P[0]) ** 2).sum(1).argmin())
    d = np.sqrt(((np.roll(Q, -k, 0) - P) ** 2).sum(1))
    return k if d.max() <= lim else None


class _Naehe:
    """Umrisskanten mit schneller Suche: welche liegen naeher als 'reich' an einem Punkt?"""

    def __init__(self, A, B, reich):
        self.A, self.d = A, B - A
        self.l2 = np.maximum((self.d * self.d).sum(1), 1e-18)
        L = np.sqrt(self.l2)
        self.ud = self.d / np.maximum(L, 1e-12)[:, None]
        self.h = max(reich / 3.0, float(L.sum()) / 20000.0, 1e-6)
        nk = np.maximum(1, np.ceil(L / self.h)).astype(np.int64)
        self.own = np.repeat(np.arange(len(A)), nk)
        self.tree = None
        if len(A) > 60:
            from scipy.spatial import cKDTree
            k0 = np.arange(len(self.own)) - np.repeat(np.cumsum(nk) - nk, nk)
            self.tree = cKDTree(A[self.own] + ((k0 + 0.5) / nk[self.own])[:, None] * self.d[self.own])

    def gruppen(self, X, s):
        """-> [(Zeilen, Kanten je Zeile)]: darunter sind sicher alle Kanten, die hoechstens s entfernt sind"""
        alle = np.arange(len(self.A))
        if self.tree is None or not len(X):
            return [(np.arange(len(X)), np.broadcast_to(alle, (len(X), len(alle))))] if len(X) else []
        aus, z = [], np.arange(len(X))
        for K in (12, 40, 120):                             # (an einer runden Ecke liegen Dutzende kurzer Kanten dicht beieinander)
            K = min(K, len(self.own))
            if not len(z) or K > 0.7 * len(alle) and K < len(self.own):
                break
            dm, ii = self.tree.query(X[z], k=K, workers=-1 if len(z) > 20000 else 8 if len(z) > 1500 else 1)
            gut = (dm[:, -1] > s + 0.5 * self.h + 1e-6) | (K == len(self.own))
            if gut.any():
                aus.append((z[gut], self.own[ii[gut]]))
                z = z[~gut]
        st = max(1, 1000000 // len(alle))
        return aus + [(z[k:k + st], np.broadcast_to(alle, (len(z[k:k + st]), len(alle)))) for k in range(0, len(z), st)]

    def abstand(self, X, k):
        """Abstand der Punkte X (m,2) zu ihren Kanten k (m,K)"""
        dx, dy = self.d[:, 0][k], self.d[:, 1][k]           # (x und y getrennt: gleiche Zahlen, doppelt so schnell)
        qx, qy = X[:, 0:1] - self.A[:, 0][k], X[:, 1:2] - self.A[:, 1][k]
        t = np.minimum(np.maximum((qx * dx + qy * dy) / self.l2[k], 0.0), 1.0)
        qx = qx - t * dx
        qy = qy - t * dy
        return np.sqrt(qx * qx + qy * qy)

    def naechste(self, X, s):
        """Abstand zur naechsten Kante (wo er groesser ist als s: nur ungefaehr)"""
        out = np.zeros(len(X))
        for z, k in self.gruppen(X, s):
            out[z] = self.abstand(X[z], k).min(1)
        return out


def _trapeze(P, ket, nA, feld):
    """wie _streifen; Streifen, die sich an einer Spitze gegenseitig ueberlappen, werden (der kuerzere zuerst) wieder weggelassen"""
    from . import ballround
    m = ballround._mf()
    aus = set()
    for _ in range(16):
        z = _streifen(P, ket, nA, feld, aus)
        if z is None:
            return None
        tri, ringe, mehr, wem, lang = z
        Q = np.concatenate([P, mehr[:, :2]])
        schlecht = set()
        for r in ringe:
            w = {wem[k] for k in zip(r.tolist(), np.roll(r, -1).tolist()) if k in wem}
            if not w:
                continue                                    # (unberuehrter Rand, auch ein Loch)
            f = _area(Q[r])
            if f > 0:
                t = r[np.asarray(m.triangulate([Q[r]], -1, False), dtype=np.int64).reshape(-1, 3)]
                x = (Q[t[:, 1], 0] - Q[t[:, 0], 0]) * (Q[t[:, 2], 1] - Q[t[:, 0], 1]) - (Q[t[:, 1], 1] - Q[t[:, 0], 1]) * (Q[t[:, 2], 0] - Q[t[:, 0], 0])
                if len(x) and float(x.min()) > -1e-9 and abs(float(x.sum()) / 2.0 - f) < 1e-7 + 1e-6 * f:
                    continue
            elif f > -1e-9:
                continue
            schlecht.add(min(w, key=lambda k: lang[k]))
        if not schlecht:
            return tri, ringe, mehr
        aus |= schlecht
    return None


def _streifen(P, ket, nA, feld, aus=()):
    """Band zwischen zwei Hoehenlinien aus den ebenen Streifen der einzelnen Randkanten zusammensetzen. P: alle Punkte, ket: Nummern je Linie
    (Band links), nA: Punkte der ersten Linie. feld = (Umrisskanten (_Naehe), None, Abstand der ersten, der zweiten Linie, ihre Hoehen).
    -> (Dreiecke der Streifen, Ringe der Reste an Ecken und Enden, Hilfspunkte (x, y, Hoehe 0 bis 1), {Ringkante: Umrisskante},
    {Umrisskante: Laenge}) oder None. aus: diese Umrisskanten auslassen"""
    nah, sa, sb = feld[0], feld[2], feld[3]
    mehr = []
    a = np.concatenate(ket)
    b = np.concatenate([np.roll(k, -1) for k in ket])
    M, d = (P[a] + P[b]) / 2.0, P[b] - P[a]
    ln = np.sqrt((d * d).sum(1))
    innen = (a >= nA)
    von = np.full(len(M), -1, dtype=np.int64)
    s_ = np.where(innen, sb, sa)
    for z, k in nah.gruppen(M, max(sa, sb) + 1e-3):
        D, ud, dz = nah.abstand(M[z], k), nah.ud[k], d[z][:, None]
        quer = np.abs(dz[..., 0] * ud[..., 1] - dz[..., 1] * ud[..., 0]) / np.maximum(ln[z], 1e-12)[:, None]
        # (nur gleiche Laufrichtung: an duennen Stuecken ist die Gegenseite fast gleich weit weg; die zweite Linie laeuft andersherum)
        quer = np.where((dz * ud).sum(2) * np.where(innen[z], -1.0, 1.0)[:, None] > 0, quer, 9.0)
        D = np.abs(D - s_[z][:, None]) + np.where(quer < 2e-3 + 2e-6 / np.maximum(ln[z], 1e-9)[:, None], 0.0, 9.0)
        w = D.argmin(1)
        r = np.arange(len(z))
        von[z] = np.where((D[r, w] > 2e-4) | (ln[z] < 1e-7), -1, k[r, w])
    paar = {}
    for i, k in enumerate(von.tolist()):
        if k >= 0:
            paar.setdefault(k, ([], []))[int(innen[i])].append(i)
    tri, kan = [], {(int(x), int(y)): 1 for x, y in zip(a, b)}

    def ar(i, j, k):
        return float((P[j][0] - P[i][0]) * (P[k][1] - P[i][1]) - (P[j][1] - P[i][1]) * (P[k][0] - P[i][0]))
    wem, lang = {}, {}
    for wer, (A_, B_) in paar.items():
        if len(A_) != 1 or len(B_) != 1 or wer in aus:
            continue
        a0, a1, b0, b1 = int(a[A_[0]]), int(b[A_[0]]), int(a[B_[0]]), int(b[B_[0]])
        if min(ar(a0, a1, b0), ar(a0, b0, b1)) < 1e-12 or min(ar(a0, a1, b1), ar(a1, b0, b1)) < 1e-12:
            continue
        # ragt an einem Ende (Spitze eines duennen Stuecks) ein anderer Punkt in den Streifen? Dann dort ein Hilfspunkt in der Ebene des
        # Streifens, damit nur kurze Dreiecke zu diesem Punkt gehen
        e = d[A_[0]] / ln[A_[0]]
        X = P[:, 0] * e[0] + P[:, 1] * e[1] - float(P[a0] @ e)
        Y = P[:, 1] * e[0] - P[:, 0] * e[1] - float(P[a0][1] * e[0] - P[a0][0] * e[1])
        h = float(Y[b0])
        r_ = X[a1] + (X[b0] - X[a1]) * Y / h                # rechtes und linkes Ende des Streifens auf der Hoehe des Punktes
        l_ = X[b1] * Y / h
        drin = (Y > 1e-7) & (Y < h - 1e-7) & (X > l_ - 1e-3 * h) & (X < r_ + 1e-3 * h)
        x0 = x1 = -1
        if drin.any():
            re, li = float(X[a1] + X[b0]) / 2.0, float(X[b1]) / 2.0
            rechts = X[drin] > (re + li) / 2.0
            xr = min(re, float(X[drin][rechts].min())) - 0.3 * h if rechts.any() else re
            xl = max(li, float(X[drin][~rechts].max())) + 0.3 * h if not rechts.all() else li
            if xr < xl + 0.3 * h:
                continue

            def punkt(x, y):                                # (so tief, dass alle hineinragenden Punkte draussen bleiben)
                y = max(1e-3 * h, min(0.5 * h, y))
                mehr.append(np.append(P[a0] + e * x + np.array([-e[1], e[0]]) * y, y / h))
                return len(P) + len(mehr) - 1
            xd, yd = X[drin], Y[drin]
            xa = float(X[a1])
            x1 = punkt(xr, 0.6 * float((yd[rechts] / np.maximum(xa - xd[rechts], 1e-9)).min()) * (xa - xr)) if rechts.any() and xr < xa else -1
            x0 = punkt(xl, 0.6 * float((yd[~rechts] / np.maximum(xd[~rechts], 1e-9)).min()) * xl) if not rechts.all() and xl > 0 else -1
        if x0 >= 0 and x1 >= 0:
            tri += [(a0, a1, x1), (a0, x1, x0), (x0, x1, b1), (x1, b0, b1)]
        elif x1 >= 0:
            tri += [(a0, a1, x1), (a0, x1, b1), (x1, b0, b1)]
        elif x0 >= 0:
            tri += [(a0, a1, x0), (x0, a1, b0), (x0, b0, b1)]
        else:
            tri += [(a0, a1, b0), (a0, b0, b1)] if ln[A_[0]] > ln[B_[0]] else [(a0, a1, b1), (a1, b0, b1)]
        lang[wer] = float(ln[A_[0]])
        for x, y in ((a0, a1), (b0, b1)):
            kan.pop((x, y), None)
        for x, y in ((b0, a1),) if x1 < 0 else ((b0, x1), (x1, a1)):
            if (y, x) in kan:
                del kan[(y, x)]
            else:
                kan[(x, y)] = 1
                wem[(x, y)] = wer
        for x, y in ((a0, b1),) if x0 < 0 else ((a0, x0), (x0, b1)):
            if (y, x) in kan:
                del kan[(y, x)]
            else:
                kan[(x, y)] = 1
                wem[(x, y)] = wer
    if not tri:
        return None
    mehr = np.asarray(mehr, dtype=np.float64).reshape(-1, 3)
    P = np.concatenate([P, mehr[:, :2]])
    raus = {}
    for x, y in kan:
        raus.setdefault(x, []).append(y)
    ringe = []
    while raus:
        s = next(iter(raus))
        r, x, vor = [s], s, None
        for _ in range(len(kan) + 1):
            L = raus.get(x)
            if not L:
                return None
            if len(L) > 1 and vor is not None:              # Ringe beruehren sich hier: den kleinsten nehmen
                w0 = math.atan2(*(P[vor] - P[x])[::-1])
                y = min(L, key=lambda k: (w0 - math.atan2(*(P[k] - P[x])[::-1])) % (2.0 * math.pi) or 9.0)
            else:
                y = L[0]
            L.remove(y)
            if not L:
                del raus[x]
            vor, x = x, y
            if x == s:
                break
            r.append(x)
        else:
            return None
        ringe.append(np.asarray(r, dtype=np.int64))
    return np.asarray(tri, dtype=np.int64), ringe, mehr, wem, lang


def _ring(T, La, Lb, up, ds, feld=None):
    """Band zwischen den Hoehenlinien La (Linien, Nummern) und Lb; Lb liegt in der Flaeche von La (oder umgekehrt). up: Normale
    zeigt aus der Ebene heraus (+z). Kanten der Linien werden genau uebernommen -> das Werkzeug ist immer geschlossen."""
    from . import ballround
    m = ballround._mf()
    (Pa, Ia), (Pb, Ib) = La, Lb
    if sum(_area(p) for p in Pb) > sum(_area(p) for p in Pa):
        (Pa, Ia), (Pb, Ib) = (Pb, Ib), (Pa, Ia)
        if feld is not None:
            feld = feld[:2] + (feld[3], feld[2], feld[5], feld[4])
    done = False
    if len(Pa) == len(Pb) and len(Pa):
        paare = []
        frei = set(range(len(Pb)))
        for i, p in enumerate(Pa):
            best = None
            for j in frei:
                k = _match(p, Pb[j], 8.0 * ds + 1e-6)
                if k is not None:
                    best = (j, k)
                    break
            if best is None:
                break
            frei.discard(best[0])
            paare.append((i,) + best)
        if len(paare) == len(Pa):
            T0 = len(T.F)
            for i, j, k in paare:
                a, b = Ia[i], np.roll(Ib[j], -k)
                a1, b1 = np.roll(a, -1), np.roll(b, -1)
                pa, pb = Pa[i], np.roll(Pb[j], -k, 0)
                pa1, pb1 = np.roll(pa, -1, 0), np.roll(pb, -1, 0)
                # Viereck a a1 b1 b: Diagonale so, dass beide Dreiecke in der Draufsicht richtig herum liegen
                def ar(x, y, z):
                    return (y[:, 0] - x[:, 0]) * (z[:, 1] - x[:, 1]) - (y[:, 1] - x[:, 1]) * (z[:, 0] - x[:, 0])
                q1 = np.minimum(ar(pa, pa1, pb1), ar(pa, pb1, pb))
                q2 = np.minimum(ar(pa, pa1, pb), ar(pa1, pb1, pb))
                if min(float(np.maximum(q1, q2).min()), 0.0) < -1e-9 - 5e-6 * abs(ds):      # (Punkte sind auf ein paar Millionstel genau)
                    paare = None
                    break
                s = q1 >= q2
                tr = np.concatenate([np.stack([a, a1, np.where(s, b1, b)], 1), np.stack([np.where(s, a, a1), b1, b], 1)])
                T.F.append(tr if up else tr[:, ::-1])
            done = paare is not None
            if not done:                                    # frei vernetzen (und unten pruefen)
                del T.F[T0:]
                done = None
    if not done:
        ps = [p for p in Pa] + [p[::-1] for p in Pb]
        ix = np.concatenate([i for i in Ia] + [i[::-1] for i in Ib]) if len(ps) else np.zeros(0, dtype=np.int64)
        if not len(ps):
            return
        P = np.concatenate(ps)
        nA = sum(len(p) for p in Pa)
        hoch = np.repeat([0, 1], [nA, len(P) - nA])
        wahr = None
        if feld is not None:
            def wahr(X):                                    # Abstand vom Umriss -> 0 bis 1 zwischen den beiden Linien
                return np.clip((feld[0].naechste(X, max(feld[2], feld[3])) - feld[2]) / (feld[3] - feld[2]), 0.0, 1.0)
        tr = None
        if feld is not None:
            n0 = np.cumsum([0] + [len(p) for p in ps])
            z = _trapeze(P, [np.arange(n0[i], n0[i + 1]) for i in range(len(ps))], nA, feld)
            if z is not None:
                fest, ringe, mehr = z
                P0, h0 = P, hoch
                if len(mehr):
                    P, hoch = np.concatenate([P, mehr[:, :2]]), np.append(hoch, np.minimum(mehr[:, 2], wahr(mehr[:, :2])))
                rest = np.zeros((0, 3), dtype=np.int64)
                if ringe:
                    rest = np.concatenate(ringe)[np.asarray(m.triangulate([P[r] for r in ringe], -1, False), dtype=np.int64).reshape(-1, 3)]
                    if len(rest):
                        rest = _flip(P, rest, hoch=hoch, wahr=wahr)
                P, tr, hoch = _grat_punkte(P, np.concatenate([fest, rest]), hoch, wahr, 0.1 * abs(ds), abs(feld[5] - feld[4]))
                f = (P[tr[:, 1], 0] - P[tr[:, 0], 0]) * (P[tr[:, 2], 1] - P[tr[:, 0], 1]) - (P[tr[:, 1], 1] - P[tr[:, 0], 1]) * (P[tr[:, 2], 0] - P[tr[:, 0], 0])
                soll = sum(_area(p) for p in ps)
                if float(f.min()) < -1e-5 * abs(ds) or abs(float(f.sum()) / 2.0 - soll) > 1e-6 * abs(soll) + 1e-7:
                    tr, P, hoch = None, P0, h0
                elif len(P) > len(P0):
                    ix = np.append(ix, T.add(P[len(P0):], feld[4] + hoch[len(P0):] * (feld[5] - feld[4])))
        if tr is None:
            tr = np.asarray(m.triangulate(ps, -1, False), dtype=np.int64).reshape(-1, 3)
            tr = _flip(P, tr, hoch=hoch, wahr=wahr)
            if wahr is not None:
                n0 = len(P)
                P, tr, hoch = _grat_punkte(P, tr, hoch, wahr, 0.1 * abs(ds), abs(feld[5] - feld[4]))
                if len(P) > n0:
                    ix = np.append(ix, T.add(P[n0:], feld[4] + hoch[n0:] * (feld[5] - feld[4])))
            if done is None:
                f = (P[tr[:, 1], 0] - P[tr[:, 0], 0]) * (P[tr[:, 2], 1] - P[tr[:, 0], 1]) - (P[tr[:, 1], 1] - P[tr[:, 0], 1]) * (P[tr[:, 2], 0] - P[tr[:, 0], 0])
                soll = sum(_area(p) for p in ps)
                if not len(f) or float(f.min()) < -1e-5 * abs(ds) or abs(float(f.sum()) / 2.0 - soll) > 1e-6 * abs(soll) + 1e-7:
                    raise Unfit('Hoehenlinien ueberschneiden sich')
        tr = ix[tr]
        T.F.append(tr if up else tr[:, ::-1])


def _flip(P, T, rounds=12, hoch=None, wahr=None):
    """Diagonalen tauschen, bis die Dreiecke des Bandes moeglichst rund sind (Delaunay) - sonst faechern sie um Ecken herum.
    hoch: Hoehenlinie je Punkt - Dreiecke, deren Punkte alle auf derselben liegen, waeren waagerechte Stufen in der Rundung: moeglichst wenige.
    wahr(P): wahre Hoehe (0 bis 1 zwischen den beiden Linien) - dann die Diagonale, die ihr am naechsten kommt (Grat duenner Stuecke)"""
    T = T.copy()
    n = len(P)
    for _ in range(rounds):
        e = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], 1).reshape(-1, 2)
        k = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
        o = np.argsort(k, kind='stable')
        s = np.flatnonzero(k[o][1:] == k[o][:-1])
        h1, h2 = o[s], o[s + 1]
        a, b = e[h1, 0], e[h1, 1]
        c = T[h1 // 3, (h1 % 3 + 2) % 3]
        d = T[h2 // 3, (h2 % 3 + 2) % 3]
        A, B, C, D = P[a], P[b], P[c], P[d]

        def cr(x, y, z):
            return (y[:, 0] - x[:, 0]) * (z[:, 1] - x[:, 1]) - (y[:, 1] - x[:, 1]) * (z[:, 0] - x[:, 0])

        def cot(x, y, z):                                   # Kotangens des Winkels bei x
            u, w = y - x, z - x
            return (u * w).sum(1) / np.maximum(np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]), 1e-30)
        gut = (cr(C, D, B) > 1e-14) & (cr(D, C, A) > 1e-14)
        besser = cot(C, A, B) + cot(D, A, B) < -1e-6        # Winkelsumme gegenueber > 180 Grad
        if hoch is not None:
            ha, hb, hc_, hd = hoch[a], hoch[b], hoch[c], hoch[d]
            vor = ((ha == hb) & (hb == hc_)).astype(int) + ((ha == hb) & (hb == hd))
            nach = ((hc_ == hd) & (hd == hb)).astype(int) + ((hc_ == hd) & (hd == ha))
            besser = (nach < vor) | ((nach == vor) & besser)
            if wahr is not None and gut.any():
                f1, f2 = np.zeros(len(a)), np.zeros(len(a))
                w = wahr(np.concatenate([(A[gut] + B[gut]) / 2.0, (C[gut] + D[gut]) / 2.0]))
                k_ = int(gut.sum())
                f1[gut] = np.abs(w[:k_] - (ha[gut] + hb[gut]) / 2.0)
                f2[gut] = np.abs(w[k_:] - (hc_[gut] + hd[gut]) / 2.0)
                besser = (f2 < f1 - 0.03) | ((np.abs(f2 - f1) <= 0.03) & besser)
        z = np.flatnonzero(gut & besser)
        if not len(z):
            break
        used = np.zeros(len(T), dtype=bool)
        cnt = 0
        for i in z.tolist():
            t1, t2 = h1[i] // 3, h2[i] // 3
            if used[t1] or used[t2]:
                continue
            used[t1] = used[t2] = True
            T[t1] = (c[i], d[i], b[i])
            T[t2] = (d[i], c[i], a[i])
            cnt += 1
        if not cnt:
            break
    return T


def _grat_punkte(P, T, hoch, wahr, dmin, dz):
    """Laufen zwei Rundungen in einem Grat zusammen (Strich, der schmaler ist als zweimal der Radius), liegen dort zwischen zwei
    Hoehenlinien keine Punkte: die Dreiecke waeren flach oder kippten quer ueber den Grat (haarfeine Linie). Innere Kanten, deren Mitte
    nicht auf der wahren Hoehe liegt, werden dort geteilt. -> P, T, hoch (neue Punkte hinten angehaengt)"""
    tol = max(0.06, 5e-4 / max(dz, 1e-9))                   # (Anteil der Bandhoehe; unter einem halben Tausendstel mm sieht man nichts)
    for _ in range(14):
        if not len(T):
            break
        n = len(P)
        e = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], 1).reshape(-1, 2)
        k = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
        o = np.argsort(k, kind='stable')
        s = np.flatnonzero(k[o][1:] == k[o][:-1])
        h1, h2 = o[s], o[s + 1]
        a, b = e[h1, 0], e[h1, 1]
        L = np.sqrt(((P[a] - P[b]) ** 2).sum(1))
        g = np.flatnonzero(L > 2.0 * dmin)
        X, w, fehl = (P[a] + P[b]) / 2.0, np.zeros(len(a)), np.zeros(len(a))
        if len(g):                                          # die Stelle mit der groessten Abweichung
            t = np.array([0.5, 0.25, 0.75])
            Y = P[a[g]][:, None] + t[None, :, None] * (P[b[g]] - P[a[g]])[:, None]
            w3 = wahr(Y.reshape(-1, 2)).reshape(-1, 3)
            f3 = np.abs(w3 - (hoch[a[g]][:, None] + t[None] * (hoch[b[g]] - hoch[a[g]])[:, None])) * np.array([1.0, 0.8, 0.8])
            k3, r3 = f3.argmax(1), np.arange(len(g))
            X[g], w[g], fehl[g] = Y[r3, k3], w3[r3, k3], f3[r3, k3]
            # quer ueber den Grat steigt die Hoehe von beiden Enden an: genau dorthin, wo sich beide Anstiege treffen
            h0, h1_ = hoch[a[g]], hoch[b[g]]
            m0, m1 = 4.0 * (w3[:, 1] - h0), 4.0 * (h1_ - w3[:, 2])
            with np.errstate(divide='ignore', invalid='ignore'):
                ts = np.where(np.abs(m0 - m1) > 1e-6, (h1_ - m1 - h0) / (m0 - m1), -1.0)
            q = np.flatnonzero((fehl[g] > tol) & (ts > 0.03) & (ts < 0.97) & (np.minimum(ts, 1.0 - ts) * L[g] > 0.5 * dmin))
            if len(q):
                Z = P[a[g[q]]] + ts[q, None] * (P[b[g[q]]] - P[a[g[q]]])
                wz = wahr(Z)
                gut = np.abs(wz - (h0[q] + m0[q] * ts[q])) < 0.02
                X[g[q[gut]]], w[g[q[gut]]] = Z[gut], wz[gut]
        # lange Kante zwischen haarschmalen Dreiecken: schon ein Tausendstel mm knickt dort sichtbar (entscheidend ist der Winkel)
        lk = np.flatnonzero((fehl <= tol) & (fehl * dz > 1e-4) & (L > 0.6))
        knick = np.zeros(len(a), dtype=bool)
        if len(lk):
            u = (P[b[lk]] - P[a[lk]]) / L[lk][:, None]
            br = []
            for h_ in (h1[lk], h2[lk]):
                v = P[T[h_ // 3, (h_ % 3 + 2) % 3]] - P[a[lk]]
                br.append(np.maximum(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]), 1e-9))
            knick[lk] = fehl[lk] * dz * (1.0 / br[0] + 1.0 / br[1]) > 0.12
        z = np.flatnonzero((fehl > tol) | knick)
        if not len(z) or len(P) > 60000:
            break
        z = z[np.argsort(-L[z], kind='stable')]
        used = np.zeros(len(T), dtype=bool)
        neu, dazu = [], []
        for i in z.tolist():
            t1, t2 = int(h1[i]) // 3, int(h2[i]) // 3
            if used[t1] or used[t2]:
                continue
            used[t1] = used[t2] = True
            c, d = int(T[t1][(h1[i] % 3 + 2) % 3]), int(T[t2][(h2[i] % 3 + 2) % 3])
            m = n + len(neu)
            neu.append(i)
            A, B = int(a[i]), int(b[i])
            T[t1], T[t2] = (A, m, c), (B, m, d)
            dazu += [(m, B, c), (m, A, d)]
        P, hoch = np.concatenate([P, X[neu]]), np.append(hoch, w[neu])
        T = _flip(P, np.concatenate([T, np.asarray(dazu, dtype=T.dtype)]), rounds=4, hoch=hoch, wahr=wahr)
    return P, T, hoch


def _levels(phi, r, steps):
    """Hoehenlinien von der Wand zur Flaeche: [(Abstand vom Umriss nach innen, Tiefe)], D"""
    D = r * math.tan(phi / 2.0) if steps > 0 else r
    if steps <= 0:                                          # Fase: gleicher Abstand r auf beiden Flaechen
        return [(-r * math.cos(phi) if abs(phi - math.pi / 2) > 1e-6 else 0.0, r * math.sin(phi)), (r, 0.0)], r
    out = []
    b0 = math.pi / 2 - phi
    for i in range(steps + 1):
        b = b0 + (math.pi / 2 - b0) * i / steps
        out.append((D - r * math.cos(b), r - r * math.sin(b)))
    if abs(phi - math.pi / 2) < 1e-6:
        out[0] = (0.0, r)
    out[-1] = (D, 0.0)
    return out, D


def _duenn(lev, linie):
    """Zusaetzliche Hoehenlinien, wo ein duennes Stueck (Serife) zwischen zwei Linien ganz verschwindet: dicht unter seinem Grat"""
    from . import ballround
    J = ballround._mf().JoinType
    if len(lev) == 2 and lev[0][0] > -1e-9 and lev[1][0] - lev[0][0] > 0.02:
        # Fase: nur zwei Linien - wo der Strich schmaler ist, braucht ihr Grat Linien dazwischen (in der ebenen Fase fallen sie wieder weg)
        ds = lev[1][0] - lev[0][0]
        a, b = linie(lev[0][0]), linie(lev[1][0])
        duenn = bool(a)
        if a and b:
            duenn = any(not c.offset(-0.08 * ds, J.Miter, 6.0).is_empty() and max(c.bounds()[2] - c.bounds()[0], c.bounds()[3] - c.bounds()[1]) > 0.5 * ds
                        for c in (_cs(a) - _cs(b).offset(ds * 1.05, J.Miter, 6.0)).decompose())
        if duenn:
            lev = [tuple(lev[0][k] + i / 10.0 * (lev[1][k] - lev[0][k]) for k in (0, 1)) for i in range(11)]
    neu = []
    for i, ((s0, t0), (s1, t1)) in enumerate(zip(lev[:-1], lev[1:])):
        ds = s1 - s0
        if ds < 1e-4 or s0 < -1e-9:
            continue
        a, b = linie(s0), linie(s1)
        if not a or not b:
            continue
        a, b = _cs(a), _cs(b)
        for c in (a - b.offset(ds * 1.02, J.Miter, 6.0)).decompose():
            x0, y0, x1, y1 = c.bounds()
            if math.hypot(x1 - x0, y1 - y0) < 4.0 * ds or c.offset(-0.08 * ds, J.Miter, 6.0).is_empty():
                continue
            lo, hi = 0.08, 1.0
            for _ in range(7):
                q = (lo + hi) / 2.0
                if c.offset(-q * ds, J.Miter, 6.0).is_empty():
                    hi = q
                else:
                    lo = q
            lo *= 0.985
            if lo < 0.97:
                neu.append((c.area(), i, lo, ds))
    dazu = {}
    for _f, i, q, _ds in sorted(neu, reverse=True)[:12]:
        if all(abs(q - x) > 0.03 for x in dazu.get(i, [])):
            dazu.setdefault(i, []).append(q)
    out = []
    for i, p in enumerate(lev):
        out.append(p)
        out += [tuple(p[k] + q * (lev[i + 1][k] - p[k]) for k in (0, 1)) for q in sorted(dazu.get(i, []))]
    return out


def _hinten_grob(Q, zug, R):
    """Rueckseite des Hilfsumrisses vereinfachen (seit 0.173.1). Sie liegt zwei Radien hinter der Kette und wird am Ende weggeschnitten, trug
    aber neun von zehn Punkten (je Stueck eines Bogens ein Zacken), und jede Hoehenlinie lief durch alle: 4,7 s statt 0,1 s je Werkzeug."""
    from . import ballround
    A, B = (np.column_stack([np.asarray([z[k] for z in zug]), np.zeros(len(zug))]) for k in (0, 1))
    weit, tol = 1.6 * R + 0.2, 0.15 * R
    aus, n0, n1 = [], 0, 0
    if not len(zug):
        return Q
    for p in _polys(Q):
        n = len(p)
        fern = _segdist(np.column_stack([p, np.zeros(n)]), A, B) > weit
        n0 += n
        if n < 8 or not fern.any():
            aus.append(p)
            n1 += n
            continue
        if fern.all():                                      # (Umriss, der ganz hinten liegt: zwei gegenueberliegende Punkte bleiben)
            fern[[0, int(((p - p[0]) ** 2).sum(1).argmax())]] = False
        p, fern = (np.roll(x, -int(np.flatnonzero(~fern)[0]), 0) for x in (p, fern))
        bleibt = np.ones(n, dtype=bool)
        i = 0
        while i < n:
            if not fern[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and fern[j + 1]:
                j += 1
            i, j = max(i - 1, 0), min(j + 1, n - 1)         # (samt dem Nachbarn, der ohnehin bleibt)
            offen = [(i, j)]                                # Douglas-Peucker: hoechstens tol daneben
            bleibt[i + 1:j] = False
            while offen:
                a, b = offen.pop()
                if b - a < 2:
                    continue
                z = np.zeros((b - a - 1, 1))
                d = _segdist(np.hstack([p[a + 1:b], z]), np.append(p[a], 0.0)[None], np.append(p[b], 0.0)[None])
                k = int(d.argmax())
                if d[k] > tol:
                    k += a + 1
                    bleibt[k] = True
                    offen += [(a, k), (k, b)]
            i = j + 1
        aus.append(p[bleibt])
        n1 += int(bleibt.sum())
    if n1 > 0.9 * n0:
        return Q
    Q2 = _cs(aus)
    # (nur, wenn der Umriss dabei heil bleibt: gleich viele Stuecke, vorne unveraendert)
    J = ballround._mf().JoinType.Miter
    if len(_polys(Q2)) != len(aus) or abs(Q2.area() - Q.area()) > 0.1 * abs(Q.area()):
        return Q
    band = _union([np.array([a - _rot90(u) * 1.2 * R, b - _rot90(u) * 1.2 * R, b + _rot90(u) * 1.2 * R, a + _rot90(u) * 1.2 * R]) for a, b, u in zug])
    if not ((Q - Q2) + (Q2 - Q)).offset(-1e-5, J, 3.0).__xor__(band).is_empty():
        return Q
    return Q2


_WERKZEUGE = {}                                             # fertige Werkzeuge: bei jedem Klick wird die ganze Auswahl neu gerechnet, meist sind
_WERKZEUGE_MAX = 4000000                                    # alle bis auf eins dieselben wie beim letzten Mal (Dreiecke im Gedaechtnis)


def _build(Q, sig, lev, fine):
    """Werkzeug aus dem Umriss, schon einmal gebaute aus dem Gedaechtnis (gleich auf ein Millionstel mm) -> (Punkte, Dreiecke)"""
    import hashlib
    h = hashlib.sha1(repr((float(sig), int(fine), [(round(float(s), 9), round(float(t), 9)) for s, t in lev])).encode())
    ps = []
    for p in _polys(Q):                                     # (wo der Umriss anfaengt, ist Zufall)
        q = np.round(p, 6) + 0.0
        ps.append(np.roll(q, -int(np.lexsort((q[:, 1], q[:, 0]))[0]), 0).tobytes())
    for x in sorted(ps):
        h.update(x + b'|')
    k = h.digest()
    w = _WERKZEUGE.pop(k, None)
    if w is None:
        w = _bauen(Q, sig, lev, fine)
        for a in w:
            a.setflags(write=False)
    _WERKZEUGE[k] = w                                       # (zuletzt benutzte hinten)
    try:
        while len(_WERKZEUGE) > 1 and sum(len(x[1]) for x in list(_WERKZEUGE.values())) > _WERKZEUGE_MAX:
            _WERKZEUGE.pop(next(iter(_WERKZEUGE)), None)
    except (RuntimeError, StopIteration):                   # (ein anderer Faden raeumt gerade auf)
        pass
    return w


def _bauen(Q, sig, lev, fine):
    """Werkzeug aus dem Umriss Q (gefuellt; sig +1 = die Flaeche liegt innen, -1 = aussen, Lochrand). z: 0 = Flaeche, Tiefe negativ."""
    from . import ballround
    m = ballround._mf()
    J = m.JoinType
    T = _Tool()

    def linie(s):
        if abs(s) < 1e-9:
            return _polys(Q)
        return _polys(Q.offset(-sig * s, J.Round if s > 0 else J.Miter, 6.0, fine))
    smin = min(0.0, min(s for s, _t in lev))
    lev = _duenn(lev, linie)
    rand = linie(smin - EPS)
    kon = [linie(s) for s, _t in lev]
    zs = [-t for _s, t in lev]

    def lage(P, z):
        return P, [T.add(p, z) for p in P]
    L0 = lage(rand, zs[0])
    LL = [lage(k, z) for k, z in zip(kon, zs)]
    top = EPS
    L0t = (rand, [T.add(p, top) for p in rand])
    LNt = (kon[-1], [T.add(p, top) for p in kon[-1]])
    if not rand or not kon[0]:
        raise Unfit('Umriss verschwindet')
    _ring(T, L0, LL[0], False, EPS + lev[0][0] - smin)
    U = _polys(Q)
    nah = _Naehe(np.concatenate(U), np.concatenate([np.roll(p, -1, 0) for p in U]), max(abs(s) for s, _t in lev) + 1e-3)
    for i in range(len(LL) - 1):
        s0, s1 = lev[i][0], lev[i + 1][0]
        ds = s1 - s0
        _ring(T, LL[i], LL[i + 1], ds < 0, abs(ds), (nah, None, s0, s1, zs[i], zs[i + 1]) if min(s0, s1) >= -1e-9 and abs(ds) > 1e-6 else None)
    _ring(T, L0t, LNt, True, EPS + lev[-1][0] - smin)

    def wand(P, Iu, Io, aussen):
        for a, b in zip(Iu, Io):
            a1, b1 = np.roll(a, -1), np.roll(b, -1)
            tr = np.concatenate([np.stack([a, a1, b1], 1), np.stack([a, b1, b], 1)])
            T.F.append(tr if aussen else tr[:, ::-1])
    wand(rand, L0[1], L0t[1], sig > 0)
    wand(kon[-1], LL[-1][1], LNt[1], sig < 0)
    return np.concatenate(T.V), np.concatenate(T.F)


def _cs(polys):
    from . import ballround
    m = ballround._mf()
    return m.CrossSection([np.ascontiguousarray(p, dtype=np.float64) for p in polys], m.FillRule.Positive)


def _para(a, b, t):
    p = np.array([a, b, b + t, a + t])
    return p if _area(p) > 0 else p[::-1]


def _union(ps):
    from . import ballround
    m = ballround._mf()
    ps = [p for p in ps if abs(_area(p)) > 1e-12]
    if not ps:
        return m.CrossSection()
    return m.CrossSection.batch_boolean([_cs([p if _area(p) > 0 else p[::-1]]) for p in ps], m.OpType.Add)


# ---------------------------------------------------------------- eine Kette
def _faecher(P, d, w, r):
    """Kreisausschnitt um P von der Richtung d aus um den Winkel w (Bogenmass, mit Vorzeichen), Halbmesser mindestens r, an beiden
    Seiten ein Grad breiter (kein haarfeiner Spalt zum Nachbarn)"""
    g1 = math.copysign(math.radians(1.0), w)
    a0, w = math.atan2(d[1], d[0]) - g1, w + 2.0 * g1
    k = max(2, int(abs(w) / math.radians(7.5)) + 1)
    rr = r / math.cos(abs(w) / k / 2.0)
    return np.array([P] + [P + rr * np.array([math.cos(a0 + w * i / k), math.sin(a0 + w * i / k)]) for i in range(k + 1)])


def _aussen(weg, s):
    """Schmale Streifen aussen an den Nachbarwaenden (auch um die Biegung eines runden Strichendes): so weit schneidet das Werkzeug ueber
    die Wand hinaus, sonst bliebe dort eine Haut ohne Dicke stehen. s = -1: Flaeche links der Kanten, 1: rechts"""
    aus, vor = [], None
    for a, b in weg:
        d = b - a
        if float(d @ d) < 1e-16:
            continue
        d = _unit(d)
        n = _rot90(d) * s
        aus.append(np.array([a, b, b + n * EPS, a + n * EPS]))
        if vor is not None:
            w = math.atan2(vor[0] * d[1] - vor[1] * d[0], float(vor @ d))
            if w * s < -1e-6:                               # nach aussen gewoelbt: Luecke zwischen den Streifen
                aus.append(_faecher(a, _rot90(vor) * s, w, EPS))
        vor = d
    return aus


def _limit(body, face, loops, li, idx, geo, D):
    """Groesster Abstand der Beruehrlinie (mm), der an dieser Kette ueberall Platz hat: Wand hoch genug, Flaeche breit genug"""
    pts, mk = loops[li]
    n = len(pts)
    k = len(idx)
    A = pts[idx]
    B = pts[(idx + 1) % n]
    ln = np.sqrt(((B - A) ** 2).sum(1))
    u = (B - A) / np.maximum(ln, 1e-12)[:, None]
    il = np.stack([-u[:, 1], u[:, 0]], 1)
    big = ln > 0.02 * ln.max()
    if k > 400:                                             # sehr viele Stuecke: Stichprobe
        big &= (np.arange(k) % (k // 400 + 1)) == 0
    A, B, ln, u, il = A[big], B[big], ln[big], u[big], il[big]
    ort = np.asarray(idx)[big]
    lim = np.inf
    # 1. Wand: vom Umriss aus im Winkel phi weg von der Flaeche
    phi, conv = geo['phi'], geo['conv']
    out3 = -(face.e1 * il[:, :1] + face.e2 * il[:, 1:2])
    s = -1.0 if conv else 1.0
    tw = s * math.sin(phi) * face.n[None] + math.cos(phi) * out3
    ts = (0.25, 0.5, 0.75) if len(ln) < 200 else (0.5,)
    h = np.linspace(0.0, 1.0, 41)[1:]
    for t in ts:
        M = face.world(A + t * (B - A), np.zeros(len(A)))
        P = (M[:, None, :] + h[None, :, None] * D * tw[:, None, :]).reshape(-1, 3)
        bad = body.dist(P).reshape(len(A), -1) > 1.5e-3
        first = np.where(bad.any(1), bad.argmax(1), 999)
        for i in np.flatnonzero(first < 999).tolist():      # genauer: halbieren zwischen letzter guter und erster schlechter Stelle
            lo, hi = (h[first[i] - 1] if first[i] else 0.0), h[first[i]]
            if lo * D > lim:
                continue
            for _ in range(12):
                q = (lo + hi) / 2.0
                if body.dist(M[i] + q * D * tw[i])[0] > 4e-4:
                    hi = q
                else:
                    lo = q
            lim = min(lim, lo * D)
        if geo['offen'] and len(ln) == 1:
            break
    # 2. Flaeche: gegenueber liegender Rand
    a = np.concatenate([p for p, _m in loops])
    b = np.concatenate([np.roll(p, -1, 0) for p, _m in loops])
    ch = np.concatenate([q for _p, q in loops]) >= 0
    own = np.zeros(len(ch), dtype=bool)
    own[sum(len(p) for p, _m in loops[:li]) + np.asarray(idx)] = True
    e = b - a
    le = np.sqrt((e * e).sum(1))
    iq = np.stack([-e[:, 1], e[:, 0]], 1) / np.maximum(le, 1e-12)[:, None]
    n0 = sum(len(p) for p, _m in loops[:li])
    lauf = np.concatenate([[0.0], np.cumsum(np.sqrt(((np.roll(pts, -1, 0) - pts) ** 2).sum(1)))])       # Weg am Umriss entlang
    eng = np.full(len(A), np.inf)                           # je Kante: Platz bis zur anderen Seite derselben Kette
    for t in ts:
        M = A + t * (B - A)
        for i in range(len(M)):
            den = il[i, 0] * e[:, 1] - il[i, 1] * e[:, 0]
            w = a - M[i]
            with np.errstate(divide='ignore', invalid='ignore'):
                x = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
                y = (w[:, 0] * il[i, 1] - w[:, 1] * il[i, 0]) / den
            g = (x > 1e-6) & (y >= -1e-9) & (y <= 1 + 1e-9)
            if not g.any():
                continue
            x = np.where(g, x, np.inf)
            j = int(x.argmin())
            # (gegenueber heisst: fast parallel - in einer spitzen Ecke derselben Kette laufen beide Rundungen auf Gehrung zusammen)
            if float(iq[j] @ il[i]) < (-0.97 if own[j] else -0.5):
                if own[j]:
                    eng[i] = min(eng[i], 0.5 * float(x[j]))
                    continue
                platz = float(x[j]) * (0.5 if ch[j] else 1.0)
                if n0 <= j < n0 + n:  # um das Kettenende herum gleich da: Strichende, spitze Ecke
                    w = abs(lauf[j - n0] + float(y[j]) * le[j] - lauf[ort[i]] - t * ln[i])
                    w = min(w, lauf[-1] - w)
                    keil = float(iq[j] @ il[i])             # (nur wo beide Seiten zusammenlaufen - an einer Leiste zaehlt ihre Breite)
                    if w < 5.0 * x[j] and keil > -0.92:
                        continue
                    if w < 12.0 * x[j] and keil > -0.985:
                        eng[i] = min(eng[i], platz)
                        continue
                lim = min(lim, platz)
    # Spitzen und kurze Engstellen (bis ein Fuenftel der Laenge) begrenzen nicht: dort laufen beide Seiten in einem Grat zusammen,
    # wie an der Spitze eines Herzens
    o = np.argsort(eng)
    cu = np.cumsum(ln[o]) / max(1e-12, float(ln.sum()))
    lim = min(lim, float(eng[o][min(len(o) - 1, int(np.searchsorted(cu, 0.2)))]))
    # 3. umlaufender Rand: die innerste Hoehenlinie darf nicht verschwinden, und zerfallen nur an einer haarduennen Stelle (Buchstabe k):
    # dort laufen beide Seiten in einem Grat zusammen, statt dass der ganze Rand nur so duenn gerundet wird
    if k == n and lim > 0:
        sig = 1.0 if _area(pts) > 0 else -1.0
        Q = _cs([pts if sig > 0 else pts[::-1]])
        from . import ballround
        J = ballround._mf().JoinType.Round

        def heil(q, ganz=True):
            c = Q.offset(-sig * q, J, 6.0, 32)
            return not c.is_empty() and (c.num_contour() == 1 or not ganz)
        d = min(lim, D)
        for ganz in (True, False):
            if heil(d * 0.999, ganz):
                lim = d
                break
            lo, hi = 0.0, d
            for _ in range(14):
                q = (lo + hi) / 2.0
                if heil(q, ganz):
                    lo = q
                else:
                    hi = q
            if lo > 0.4 * d or not ganz:
                lim = lo
                break
    return lim


def _wall_lean(body, face, V, W, vor, h0):
    """Wand an der Randkante V-W (vor: in Laufrichtung, Flaeche links): wie weit laedt sie bis zur Tiefe h0 aus (mm; 0 = senkrecht)
    und steht dort Material ueber der Flaeche?"""
    M = face.world(((V + W) / 2.0)[None], [0.0])[0]
    d = (W - V) if vor else (V - W)
    u = d / max(1e-12, math.hypot(*d))
    out = -(face.e1 * -u[1] + face.e2 * u[0])
    # kurz neben der Kante: ueber der Flaeche Material? (Innenkante)
    e = 0.004
    tief = np.concatenate([[min(0.05, 0.1 * h0)], np.linspace(0.125, 1.0, 8) * h0])
    q = np.concatenate([[0.0005], np.linspace(0.0, 1.0, 81)[1:] ** 1.5]) * 9.0 * h0
    P = [(M + e * out + e * face.n)[None]]
    P += [M + q[:, None] * out - t * face.n for t in tief]  # nach aussen: erste Stelle, die ins Freie zeigt
    dd, _g, _v = body.oracle().rt.query(np.ascontiguousarray(np.concatenate(P)), 1e18)
    drin = np.asarray(dd) < 0
    oben = bool(drin[0])
    aus = 0.0
    if not oben:
        vor_q, vor_t, vor_m = 0.0, 0.0, 9.0
        ab = np.asarray(dd, dtype=np.float64)[1:].reshape(len(tief), -1)
        for t, z, d_ in zip(tief.tolist(), drin[1:].reshape(len(tief), -1), ab):
            x = 0.0 if not z[0] else 99.0
            if z[0] and (~z).any():                         # Austritt zwischen zwei Proben (auf die Probe gerundet spraenge die Steigung)
                k = int((~z).argmax())
                x = float(q[k - 1] + (q[k] - q[k - 1]) * abs(d_[k - 1]) / max(1e-12, abs(d_[k - 1]) + abs(d_[k])))
            m = (x - vor_q) / (t - vor_t)
            if m > 1.5 * max(vor_m, 0.3) + 0.2:             # Sprung: dort beginnt ein anderes Koerperteil (Spalt, Stufe) - so weit nicht
                break
            aus, vor_q, vor_t, vor_m = max(aus, x), x, t, m
    return aus, oben


def _chain_tool(body, face, loops, li, idx, closed, geo, r, steps, gegen=None, knapp=False, stumpf=()):
    """Werkzeug einer Kette (Koerper in der Welt). gegen: gewaehlte Kanten der anderen Woelbung (Anfaenge, Enden)"""
    from . import ballround
    m = ballround._mf()
    pts, _mk = loops[li]
    n = len(pts)
    sig = 1.0 if _area(pts) > 0 else -1.0
    base = pts if sig > 0 else pts[::-1]
    lev, D = _levels(geo['phi'], r, steps)
    fine = int(max(16, min(96, 4 * max(steps, 6))))
    h0 = max(t for _s, t in lev)
    conv = geo['conv']
    Q = _cs([base])
    if closed:
        V, F = _build(Q, sig, lev, fine)
        man = _solid(*_place(face, V, F, conv))
        if man is None:
            raise Unfit('Werkzeug nicht geschlossen')
        return man
    mu = 0.05 + 0.02 * D
    R = D + mu
    A, B = pts[idx], pts[(idx + 1) % n]
    ln = np.sqrt(((B - A) ** 2).sum(1))
    U = (B - A) / np.maximum(ln, 1e-12)[:, None]
    ext_p, sekt, enden, rest, gehr = [], [], [], [], []
    H = 2.0 * R + 0.3                                       # so tief reicht der Hilfsumriss (von hinten stoert dann keine Hoehenlinie)
    vorn, hinten, dahinter = [], [], []                     # (Anfang, Ende, Richtung) der Kanten samt Verlaengerung; Flaeche hinter einem Kugelende
    for ende in (0, 1):
        i = idx[-1] if ende else idx[0]
        u = U[-1] if ende else -U[0]                        # aus der Kette heraus
        il = _rot90(U[-1] if ende else U[0])
        Vp = pts[(i + 1) % n] if ende else pts[i]
        # Randkanten ab dem Kettenende, bis die Reichweite verlassen ist
        weg, j = [], (i + 1) % n if ende else (i - 1) % n
        for _ in range(n - len(idx)):
            a, b = (pts[j], pts[(j + 1) % n]) if ende else (pts[(j + 1) % n], pts[j])
            weg.append((a, b))
            if float((b - Vp) @ il) > R + 0.1 or math.hypot(*(b - Vp)) > 6.0 * R:
                break
            j = (j + 1) % n if ende else (j - 1) % n
        if not weg:
            raise Unfit('Kette ohne Ende')
        ub = _unit(weg[0][1] - weg[0][0])
        th = math.acos(max(-1.0, min(1.0, float(-u @ ub))))  # Innenwinkel zwischen Kante (rueckwaerts) und Nachbarkante
        if float(ub @ il) < -1e-9:
            th = 2.0 * math.pi - th
        if th >= ENDE and gegen is not None and len(gegen[0]) and \
                _segdist(face.world(((weg[0][0] + weg[0][1]) / 2.0)[None], np.zeros(1)), gegen[0], gegen[1])[0] < 0.012:
            # Hier geht es mit einer gewaehlten Kante der anderen Woelbung weiter (Fuss einer Wand, daneben der Rand einer Oeffnung,
            # seit 0.171.0): beide enden in der gemeinsamen Gehrungsebene. Mit Kugelenden liefen Auffuellung und Abtrag ineinander
            quer = _unit(u + ub) if th < math.radians(330) else u
            lang = R * math.tan(min(abs(th - math.pi) / 2.0, math.radians(75.0))) + 0.1
            enden.append((ende, lang, lang))
            gehr.append((Vp, quer))
            Ve = Vp + u * (lang + 0.02 - min(0.0, min(s for s, _t in lev)))
            dahinter.append(np.array([Ve - il * H, Ve + u * H - il * H, Ve + u * H + il * H, Ve + il * H]))
            (hinten if ende else vorn).append((Vp, Ve, u) if ende else (Ve, Vp, -u))
        elif th >= ENDE and len(stumpf) and np.sqrt(((np.asarray(stumpf) - face.world(Vp[None], np.zeros(1))) ** 2).sum(1)).min() < 5e-3:
            # Diese Rundung endete schon vorher stumpf, und das bleibt so (hc.rueckbau): gerade abgeschnitten quer zur Kante
            lang = R * math.tan(abs(th - math.pi) / 2.0) + 0.1
            enden.append((ende, lang, lang))
            gehr.append((Vp, u))
            Ve = Vp + u * (lang + 0.02 - min(0.0, min(s for s, _t in lev)))
            dahinter.append(np.array([Ve - il * H, Ve + u * H - il * H, Ve + u * H + il * H, Ve + il * H]))
            (hinten if ende else vorn).append((Vp, Ve, u) if ende else (Ve, Vp, -u))
        elif th < ENDE:
            aus, oben = _wall_lean(body, face, weg[0][0], weg[0][1], bool(ende), h0)
            if conv:
                ext = 0.0 if oben else (EPS + aus) / max(0.3, math.sin(th))
            else:
                ext = EPS / max(0.3, math.sin(th)) if oben else 0.0
            if ext > 0:
                ext_p += [_para(a, b, u * ext) for a, b in weg] + _aussen(weg, -1.0 if ende else 1.0)
            lang = R / max(0.2, abs(math.tan(th))) + ext + 0.1 if abs(th - math.pi / 2) > 1e-3 else ext + 0.1
            enden.append((ende, lang, ext))
            # (so kurz wie moeglich, dahinter volle Flaeche: das andere Ende desselben Zuges liegt an zwei Serifen dicht gegenueber)
            # (schraege Wand: Hoehenlinien liegen auch ausserhalb des Umrisses, um so viel laenger)
            Ve = Vp + u * (lang + 0.02 - min(0.0, min(s for s, _t in lev)))
            dahinter.append(np.array([Ve - il * H, Ve + u * H - il * H, Ve + u * H + il * H, Ve + il * H]))
            (hinten if ende else vorn).append((Vp, Ve, u) if ende else (Ve, Vp, -u))
        else:
            # ueber die Wand hinaus (sonst bliebe eine Haut) - aber nur, so weit sie reicht: wo die Flaeche frei endet, stuende es ueber
            wand = []
            for a, b in weg:
                if _wall_lean(body, face, a, b, bool(ende), h0)[1] == conv:
                    break
                wand.append((a, b))
            if wand:
                ext_p += [_para(a, b, -il * EPS) for a, b in wand] + _aussen(wand, -1.0 if ende else 1.0)
            sekt.append((Vp, il, u, False))
            # Weicht die Nachbarwand nach aussen zurueck, laeuft die Rundung noch bis zu ihr weiter - sonst bliebe dort ein duenner Grat
            tief = t2 = 0.0
            for a, b in weg:
                pa, pb, d = a - Vp, b - Vp, _unit(b - a)
                if float(pa @ u) >= R or float(d @ il) < -0.7 or float(d @ u) <= 0.0:   # (rueckwaerts: spitze Kerbe, dahinter ist nichts zu tun)
                    tief = max(tief, -float(pa @ il))
                    break
                q = 1.0 if float(pb @ u) <= R else (R - float(pa @ u)) / max(1e-9, float((pb - pa) @ u))
                tief = max(tief, -float((pa + q * (pb - pa)) @ il))
            if tief > 1e-6:
                t2 = min(tief, 2.0 * R) + 0.01
                rest.append(np.array([Vp + il * 0.01, Vp + u * R + il * 0.01, Vp + u * R - il * t2, Vp - il * t2]))
            enden.append((ende, 0.0, 0.0))
            dahinter.append(np.array([Vp - il * (t2 + H), Vp + u * H - il * (t2 + H), Vp + u * H + il * H, Vp + il * H]))
    # Hilfsumriss nur aus den Kanten der Kette: auf ihrer Flaechenseite ein Band der Tiefe H, an den Enden gerade weiter. Nicht gewaehlte
    # Kanten kommen darin nicht vor - weder ein schmaler Steg noch eine spitze Kerbe daneben stoert die Hoehenlinien
    zug = vorn + [(A[q], B[q], U[q]) for q in range(len(idx))] + hinten
    k1, w0 = H * math.tan(math.radians(1.0)), EPS
    for q, (a, b, u) in enumerate(zug):
        il = _rot90(u)
        dahinter.append(np.array([a, b, b + u * k1 + il * H, a - u * k1 + il * H]))
    aussen = [np.array([a - _rot90(u) * w0, b - _rot90(u) * w0, b, a]) for a, b, u in zug]
    for (_a, b, u), (_c, _d, v) in zip(zug[:-1], zug[1:]):
        w = math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v))
        if abs(w) > 1e-9:
            (dahinter if w < 0 else aussen).append(_faecher(b, _rot90(u) * (1.0 if w < 0 else -1.0), w, H if w < 0 else w0))
    Au = _union(aussen)
    G = _union(dahinter) - (Au - Q if sig > 0 else Au ^ Q)
    # (nur die Stuecke, an denen die Kette liegt - samt ihren Loechern: ein fast umlaufender Zug ist selbst der Rand eines Lochs)
    M = np.column_stack([(A + B) / 2.0, np.zeros(len(A))])

    def daran(c):
        return any(_segdist(M, np.column_stack([p, np.zeros(len(p))]), np.column_stack([np.roll(p, -1, 0), np.zeros(len(p))])).min() < 1e-3 for p in _polys(c))
    nah = [p for c in G.decompose() if daran(c) for p in _polys(c)]
    if not nah:
        raise Unfit('Umriss verloren')
    V, F = _build(_hinten_grob(_cs(nah), zug, R), 1.0, lev, fine)
    man = _solid(*_place(face, V, F, conv))
    if man is None:
        raise Unfit('Werkzeug nicht geschlossen')
    # Bereich der Kette: Streifen innen (nur auf der Flaeche und bis zu den Nachbarwaenden) + schmaler Rand aussen
    smin = min(0.0, min(s for s, _t in lev))
    aus = EPS * 2 - smin
    inn, rnd = [p if _area(p) > 0 else p[::-1] for p in rest], []
    for q in range(len(idx)):
        a, b, u = A[q], B[q], U[q]
        il = _rot90(u)
        la = enden[0][1] if q == 0 else 0.0
        lb = enden[1][1] if q == len(idx) - 1 else 0.0
        inn.append(np.array([a - u * la, b + u * lb, b + u * lb + il * R, a - u * la + il * R]))
        xa = enden[0][2] if q == 0 else aus
        xb = enden[1][2] if q == len(idx) - 1 else aus
        if knapp:                                           # (um einen Bogen herum, dahinter ist die Flaeche zu Ende: nichts darf ueberstehen)
            xa = 0.0 if q and float(U[q - 1][0] * u[1] - U[q - 1][1] * u[0]) < 0 else xa
            xb = 0.0 if q < len(idx) - 1 and float(u[0] * U[q + 1][1] - u[1] * U[q + 1][0]) < 0 else xb
        rnd.append(np.array([a - u * xa - il * aus, b + u * xb - il * aus, b + u * xb + il * 1e-3, a - u * xa + il * 1e-3]))
        if q + 1 < len(idx):
            v2 = U[q + 1]
            if float(u[0] * v2[1] - u[1] * v2[0]) < -1e-9:  # einspringend: Kugel laeuft um den Punkt
                sekt.append((b, il, _rot90(v2), True))
    for Vp, d0, d1, innen in sekt:
        # (ein Grad Ueberlappung mit den Streifen daneben - sonst bleiben haarfeine Spalte stehen)
        w = math.atan2(d0[0] * d1[1] - d0[1] * d1[0], float(d0 @ d1))
        a0 = math.atan2(d0[1], d0[0])
        g1 = math.copysign(math.radians(1.0), w)
        a0 -= g1
        w += 2.0 * g1 if innen else g1
        k = max(2, int(abs(w) / math.radians(7.5)) + 1)
        rr = R / math.cos(abs(w) / k / 2.0)
        inn.append(np.array([Vp] + [Vp + rr * np.array([math.cos(a0 + w * i / k), math.sin(a0 + w * i / k)]) for i in range(k + 1)]))
    Ex = _union(ext_p)
    S = _union(inn)
    S = (S ^ (Q + Ex)) if sig > 0 else (S - (Q - Ex))
    # der schmale Rand aussen darf in einer spitzen Kerbe nicht in die Nachbarwand schneiden
    Rn, J = _union(rnd), m.JoinType.Miter
    Z = S + (Rn - Q.offset(-5e-5, J, 3.0) if sig > 0 else Rn ^ Q.offset(5e-5, J, 3.0))
    if knapp:                                               # nicht ueber den freien Rand der Flaeche hinter dem Kettenende hinaus
        weg_ = []
        for j, nach in (((idx[-1] + 1) % n, True), ((idx[0] - 1) % n, False)):
            a, b = pts[j], pts[(j + 1) % n]
            if not _wall_lean(body, face, *((a, b) if nach else (b, a)), nach, h0)[1]:
                weg_.append(_para(a, b, -_rot90(_unit(b - a)) * 5 * EPS))
        if weg_:
            Z = Z - _union(weg_)
    for Vp, quer in gehr:                                   # (nur bis zur Gehrungsebene)
        w = _rot90(quer) * 1e4
        hb = np.array([Vp - w, Vp + w, Vp + w - quer * 1e4, Vp - w - quer * 1e4])
        Z = Z ^ _cs([hb if _area(hb) > 0 else hb[::-1]])
    if Z.is_empty():
        raise Unfit('leerer Bereich')
    pr = m.Manifold.extrude(Z, h0 + 2.0 + EPS * 4)
    me = pr.to_mesh64() if hasattr(pr, 'to_mesh64') else pr.to_mesh()
    V = np.asarray(me.vert_properties, dtype=np.float64)[:, :3].copy()
    V[:, 2] -= h0 + 1.0
    pr = _solid(*_place(face, V, np.asarray(me.tri_verts).astype(np.int64), conv))
    out = man ^ pr
    if out.is_empty():
        raise Unfit('leeres Werkzeug')
    return out


def _place(face, V, F, conv):
    """Werkzeug aus der Ebene in die Welt; Innenkante: gespiegelt (die Fuellung liegt ueber der Flaeche)"""
    z = V[:, 2] if conv else -V[:, 2]
    return face.world(V[:, :2], z), (F if conv else F[:, ::-1])


def _wand_normalen(body, face, pts):
    """Richtung der Wand an jedem Stueck des Umrisses (Welt, (n,3)); Stuecke neben Splittern: Mittel der Nachbarn"""
    v, f = body.v, body.f
    E = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    ti = np.tile(np.arange(len(f)), 3)
    nv = len(v) + 1
    innen = np.zeros(len(f), dtype=bool)
    innen[face.tri] = True
    k = E[:, 0] * nv + E[:, 1]
    kr = E[:, 1] * nv + E[:, 0]
    wer = dict(zip(k.tolist(), ti.tolist()))
    rand = innen[ti] & np.asarray([not innen[wer[x]] if x in wer else False for x in kr.tolist()])
    bE, bt = E[rand], np.asarray([wer[x] for x in kr[rand].tolist()], dtype=np.int64)
    A, B = face.P[bE[:, 0]], face.P[bE[:, 1]]
    L = np.sqrt(((B - A) ** 2).sum(1))
    n = len(pts)
    N = np.zeros((n, 3))
    da = np.zeros(n, dtype=bool)
    M = (A + B) / 2.0
    gut = ~body.schmal[bt] & (L > 1e-4)

    def abstand(P, a, b):                                   # Punkt(e) von Strecke(n), je Zeile
        d = b - a
        t = np.clip(((P - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-30), 0.0, 1.0)
        return np.sqrt(((P - a - t[:, None] * d) ** 2).sum(1))
    for i in range(n):
        a, b = pts[i][None], pts[(i + 1) % n][None]
        s = gut & (abstand(M, a, b) < 1e-3)
        if not s.any():                                     # (Teilstueck einer laengeren Randkante)
            s = gut & (abstand((a + b) / 2.0, A, B) < 1e-3)
        if s.any():
            N[i] = _unit((body.n[bt[s]] * L[s][:, None]).sum(0))
            da[i] = True
    if not da.any():
        raise Unfit('Wand unbekannt')
    for i in np.flatnonzero(~da).tolist():
        vor = next(j for j in range(1, n + 1) if da[(i - j) % n])
        nach = next(j for j in range(1, n + 1) if da[(i + j) % n])
        N[i] = _unit(N[(i - vor) % n] * nach + N[(i + nach) % n] * vor)
    return N


def _rand_tool(body, face, pts, conv, r, steps):
    """Werkzeug fuer einen Umriss, der rundum glatt laeuft, dessen Wand aber verschieden schraeg steht (Pyramidenstumpf oder Keil mit
    runden Seitenkanten: im Eckbogen aendert sich der Winkel stetig). Die Kugel wird an jeder Ecke des Umrisses genau eingepasst:
    sie beruehrt die Flaeche und beide Waende daneben. Gerechnet in der Ebene der Flaeche, Tiefe negativ (Innenkante gespiegelt).
    -> Koerper oder None (Umriss hat scharfe Ecken - dafuer ist _chain_tool da)"""
    n = len(pts)
    U = _unit_rows(np.roll(pts, -1, 0) - pts)
    ln = np.sqrt(((np.roll(pts, -1, 0) - pts) ** 2).sum(1))
    IL = np.stack([-U[:, 1], U[:, 0]], 1)
    Nw = _wand_normalen(body, face, pts)
    co = np.clip(Nw @ face.n, -1.0, 1.0)
    phi = np.arccos(co)
    if phi.min() < math.radians(3) or phi.max() > math.radians(172):
        raise Unfit('Winkel zu flach oder zu spitz')
    dreh = np.arctan2(U[:, 0] * np.roll(U, -1, 0)[:, 1] - U[:, 1] * np.roll(U, -1, 0)[:, 0], (U * np.roll(U, -1, 0)).sum(1))      # am Ende von i
    W = np.column_stack([-IL * np.sin(phi)[:, None], np.cos(phi)])
    if np.abs(dreh).max() > math.radians(32.0) or (W * np.roll(W, -1, 0)).sum(1).min() < math.cos(math.radians(32.0)):
        return None
    D = r * np.tan(phi / 2.0)
    C = np.zeros((n, 2))
    for j in range(n):                                      # Kugelmitte an der Ecke zwischen i = j-1 und j
        i = j - 1
        w = dreh[i]
        if abs(w) < 2e-3:
            C[j] = pts[j] + _unit(IL[i] + IL[j]) * (D[i] + D[j]) / 2.0
        else:
            C[j] = pts[j] + np.linalg.solve(np.stack([IL[i], IL[j]]), np.array([D[i], D[j]]))
    lauf = ((np.roll(C, -1, 0) - C) * U).sum(1)
    if (lauf < -2e-3 - 0.02 * np.minimum(ln, r)).any():     # die Kugel ist groesser als die Ecke
        raise Unfit('kein Platz')
    # Platz: die Beruehrlinie auf der Flaeche und die auf der Wand muessen auf dem Koerper liegen
    Wm = _unit_rows(np.roll(W, 1, 0) + W)
    halb = np.arccos(np.clip((np.roll(W, 1, 0) * W).sum(1), -1.0, 1.0)) / 2.0
    z = lambda P: P if conv else P * np.array([1.0, 1.0, -1.0])
    K = np.column_stack([C, np.full(n, -r)])
    K2 = (K + np.roll(K, -1, 0)) / 2.0
    pruef = np.concatenate([K + [0.0, 0.0, r], K2 + [0.0, 0.0, r], K2 + r * W])
    pruef = z(pruef)
    if body.dist(face.world(pruef[:, :2], pruef[:, 2])).max() > 0.004 + 0.004 * r:
        raise Unfit('kein Platz')
    oben = np.array([0.0, 0.0, 1.0])
    e = 0.5 * EPS
    sp, ganz = [], []

    def bogen(c, w):                                        # von der Flaeche zur Wand
        a = math.acos(max(-1.0, min(1.0, float(w[2]))))
        return [c + r * (math.sin(a - a * k / steps) * oben + math.sin(a * k / steps) * w) / math.sin(a) for k in range(steps + 1)]
    for j in range(n):
        i = j - 1
        rand = np.append(pts[j] - (C[j] - pts[j]) * (e / r), e)
        kopf = K[j] + [0.0, 0.0, r + e]
        w_ = [(Wm[j], (r + e) / math.cos(halb[j]))]
        if dreh[i] > math.radians(0.2):                     # Aussenecke: die Kugel beruehrt beide Waende an verschiedenen Stellen
            w_ = [(W[i], r + e), w_[0], (W[j], r + e)]
        for w, t in w_:
            sp.append([rand, kopf] + bogen(K[j], w) + [K[j] + t * w])
    V = np.asarray(sp)
    m, k = V.shape[:2]
    Iu = np.arange(m * k).reshape(m, k)
    a, b = Iu, np.roll(Iu, -1, 0)
    a1, b1 = np.roll(a, -1, 1), np.roll(b, -1, 1)
    F = np.concatenate([np.stack([a, b, b1], 2).reshape(-1, 3), np.stack([a, b1, a1], 2).reshape(-1, 3)])
    V = V.reshape(-1, 3)
    _q, ei, zu = np.unique(np.round(V, 7), axis=0, return_index=True, return_inverse=True)
    V, F = V[ei], np.asarray(zu).reshape(-1)[F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])]
    p = V[F]
    if float((p[:, 0] * np.cross(p[:, 1], p[:, 2])).sum()) < 0:
        F = F[:, ::-1]
    man = _solid(*_place(face, V, F, conv))
    if man is None:
        raise Unfit('Werkzeug nicht geschlossen')
    return man


def _merke(info, face, pts, idx, js, A, B, r):
    """Diese Kette wurde mit r gerundet (kleiner als gewuenscht): bei jeder ihrer Kanten vermerken (info['eff'])"""
    a, b = pts[idx], pts[(np.asarray(idx) + 1) % len(pts)]
    A, B = np.column_stack([A @ face.e1, A @ face.e2]), np.column_stack([B @ face.e1, B @ face.e2])
    d = _pt_strecken((A + B) / 2.0, a, b)[0].min(1)
    g = np.sqrt(((b - a) ** 2).sum(1)) > 0.02               # (von einer Kante, deren Mitte ein Eckbogen geschluckt hat, ist nur ein Ende uebrig)
    if g.any():
        d = np.minimum(d, _pt_strecken((a[g] + b[g]) / 2.0, A, B)[0].min(0))
    eff = dict(info.get('eff', {}))
    for q in np.flatnonzero(d < 0.012).tolist():
        eff[js[q]] = min(r, eff.get(js[q], r))
    info['eff'] = eff


def _runde_ecken(edges, chosen, js, face, eff):
    """Ecken, um die der Rand dieser Flaeche herumlaeuft und an denen die Querkante kleiner gerundet ist als der Rand: eine groessere
    Kugel passt nicht um die runde Ecke (es bliebe ein Knick stehen). -> [(Ecke in der Ebene, Radius der Querkante, Reichweite)]"""
    at = {}
    for j in chosen:
        if int(chosen[j][1]) > 0:
            for P in (edges[j]['C0'], edges[j]['C1']):
                at.setdefault(tuple(round(float(c), 2) for c in P), set()).add(j)
    im, aus = set(js), []
    for P, l_ in at.items():
        a, c = l_ & im, l_ - im
        if len(a) != 2 or not c:
            continue
        rr = max(float(chosen[j][0]) for j in a)
        kv = {bool(edges[j].get('convex', True)) for j in a}
        for j in c:
            e = edges[j]
            rq = float(eff.get(j, chosen[j][0]))
            if rq < 0.99 * rr and kv == {bool(e.get('convex', True))} and abs(float(np.dot(e['dc'], face.n))) > 0.05:
                P3 = np.asarray(P, dtype=np.float64)
                aus.append((np.array([P3 @ face.e1, P3 @ face.e2]), rq, 1.2 * rq * math.tan(min(float(e['phi']), 3.0) / 2.0) / abs(float(np.dot(e['dc'], face.n))) + 0.05))
    return aus


# ---------------------------------------------------------------- alles zusammen
def _groups(edges, chosen, genau=False, seite=None, teilung=()):
    """gewaehlte Kanten nach ebenen Flaechen ordnen -> [(n, w, [Kanten])]. Gehen zwei Kanten glatt ineinander ueber, kommen beide zu
    ihrer gemeinsamen Ebene (eine Kante kann so zu ZWEI Ebenen gehoeren: von beiden aus entsteht dieselbe Rundung); alle uebrigen
    kommen zu der Ebene mit den meisten Kanten."""
    pl, kand, at = {}, {}, {}
    ln = {j: math.dist(edges[j]['C0'], edges[j]['C1']) for j in chosen}
    for j in chosen:
        e = edges[j]
        kand[j] = []
        for nn in (e['n1'], e['n2']):
            n = _unit(nn)
            w = float(n @ (np.asarray(e['C0']) + np.asarray(e['C1']))) / 2.0
            key = None
            for k, (n2, w2, _l) in pl.items():
                if float(n @ n2) > (0.9999999 if genau else 0.99995) and abs(w - w2) < 5e-3:
                    key = k
                    break
            if key is None:
                key = len(pl)
                pl[key] = (n, w, [])
            pl[key][2].append(j)
            kand[j].append(key)
        for P, d in ((e['C0'], 1.0), (e['C1'], -1.0)):
            at.setdefault(tuple(round(float(c), 2) for c in P), []).append((j, d * _unit(np.asarray(e['C1'], dtype=np.float64) - np.asarray(e['C0'], dtype=np.float64))))
    fest = {j: set() for j in chosen}
    gleich = []
    teilung = {tuple(round(float(c), 2) for c in P) for P in teilung}
    for P_, lst in at.items():
        if len(lst) != 2 or lst[0][0] == lst[1][0] or float(lst[0][1] @ lst[1][1]) > -math.cos(math.radians(32.0)):
            continue
        a, b = lst[0][0], lst[1][0]
        g = set(kand[a]) & set(kand[b])
        if len(g) == 1:
            fest[a] |= g
            fest[b] |= g
        elif len(g) == 2 and P_ not in teilung:             # Stuecke derselben geraden Kante
            gleich.append((a, b))
    for lst in at.values():
        # Zwei Aussenkanten mit verschiedenem Mass an einer Ecke, die dritte bleibt scharf: beide von ihrer gemeinsamen Flaeche aus -
        # jede von einer anderen gerechnet, blieb eine Nase stehen (0.172.0)
        if len(lst) == 2 and lst[0][0] != lst[1][0] and abs(float(lst[0][1] @ lst[1][1])) < 0.9:
            a, b = lst[0][0], lst[1][0]
            g = set(kand[a]) & set(kand[b])
            if len(g) == 1 and edges[a].get('convex', True) and edges[b].get('convex', True) and chosen[a] != chosen[b] \
                    and not fest[a] and not fest[b] and a not in (seite or {}) and b not in (seite or {}):
                fest[a] |= g
                fest[b] |= g
    for j, n in (seite or {}).items():                      # (Fuss neben einer Seitenkante: von der Ebene aus, auf der sie steht)
        if j in chosen and not fest[j]:
            fest[j] |= {k for k in kand[j] if abs(float(pl[k][0] @ n)) > 0.99995}
    still = False
    while not still:
        still = True
        for a, b in gleich:
            if fest[a] != fest[b]:
                fest[a] |= fest[b]
                fest[b] = set(fest[a])
                still = False
    aus = {}
    for j, ks in fest.items():
        for k in ks:
            aus.setdefault(k, set()).add(j)
    rest = {j for j in chosen if not fest[j]}
    while rest:
        k = max(pl, key=lambda k: (sum(1 for j in set(pl[k][2]) if j in rest) + len(aus.get(k, ())), sum(ln[j] for j in set(pl[k][2]) if j in rest)) if any(j in rest for j in pl[k][2]) else (0, 0.0))
        js = {j for j in pl[k][2] if j in rest}
        if not js:
            break
        aus.setdefault(k, set()).update(js)
        rest -= js
    return [(pl[k][0], pl[k][1], sorted(js)) for k, js in aus.items()]


def _reihe(edges, chosen):
    """In welcher Reihenfolge die gewaehlten Kanten gerundet werden -> [{Kanten}, {Kanten}, ...]. An einer Ecke aus drei Kanten bilden
    zwei den umlaufenden Rand, die dritte (Seitenkante) muss vorher rund sein, damit der Rand um sie herumlaeuft: die anders
    gewoelbte (Seitenkante eines Sockels vor seinem Fuss), sonst die mit dem anderen Mass. Ohne solche Ecken: alle zugleich.
    -> (Stufen, [(diese Kante, vor dieser), ...], {Kante: Normale der Ebene, von der aus sie gerundet werden soll},
    {Kanten, die um neue Boegen herum weiterlaufen}, {Kante: [(Endpunkt, Normale), ...]} = was jedes Ende verlangt, siehe _teilen)"""
    am = {}
    for j, e in enumerate(edges):
        for P in (e['C0'], e['C1']):
            am.setdefault(tuple(round(float(c), 2) for c in P), []).append(j)
    mass = {j: (float(v[0]), int(v[1])) for j, v in chosen.items()}
    zu = {j: j for j in chosen}

    def wurzel(j):
        while zu[j] != j:
            zu[j] = zu[zu[j]]
            j = zu[j]
        return j

    def binde(l_):                                          # gleiches Mass und an dieser Ecke zusammen: ein Zug
        for a, b in zip(l_[:-1], l_[1:]):
            if mass[a] == mass[b]:
                zu[wurzel(a)] = wurzel(b)
    vor, seite, lauf, wunsch = [], {}, set(), {}
    for P_, l_ in am.items():
        c_ = [j for j in l_ if j in chosen]
        if len(l_) >= 4 and c_:
            # Vier Kanten in einem Punkt (Pfosten neben einer Oeffnung, seit 0.172.0): Seitenkante und Fuss derselben Wand, die eine nach
            # aussen, die andere nach innen gewoelbt. Erst die Seitenkante bis auf den Boden, dann der Fuss vom Boden aus - er laeuft
            # an der runden Kante aus. Beide zusammen von der Wand aus gerechnet schnitten sich gegenseitig an. Auch der Fuss allein:
            # von der Wand aus gerechnet endete er dort stumpf
            for a in l_:
                for b in c_:
                    if not edges[a].get('convex', True) or edges[b].get('convex', True):
                        continue
                    da = _unit(np.asarray(edges[a]['C1'], dtype=np.float64) - np.asarray(edges[a]['C0'], dtype=np.float64))
                    db = _unit(np.asarray(edges[b]['C1'], dtype=np.float64) - np.asarray(edges[b]['C0'], dtype=np.float64))
                    nb_ = [_unit(edges[b][k]) for k in ('n1', 'n2')]
                    na_ = [_unit(edges[a][k]) for k in ('n1', 'n2')]
                    eig = [n for n in nb_ if max(float(n @ x) for x in na_) < 0.9999]
                    if abs(float(da @ db)) < 0.9 and len(eig) == 1:
                        seite[b] = eig[0]
                        wunsch.setdefault(b, []).append((P_, eig[0]))
                        if a not in chosen:
                            continue
                        vor.append((a, b))
                        lauf |= {a, b}
                        seite[a] = max(na_, key=lambda n: max(float(n @ x) for x in nb_))      # (gemeinsame Wand: bis zum Boden durch)
                        wunsch.setdefault(a, []).append((P_, seite[a]))
        if len(c_) < 2:
            continue
        if len(l_) == 3:
            kv = [bool(edges[j].get('convex', True)) for j in l_]
            merk = kv if len(set(kv)) == 2 else [mass.get(j) for j in l_]
            einer = [j for j, x in zip(l_, merk) if merk.count(x) == 1]
            if len(einer) == 1 and (merk is kv or len(c_) == 3):
                paar = [j for j in c_ if j != einer[0]]
                binde(paar)
                if einer[0] in chosen:
                    vor += [(einer[0], j) for j in paar]
                    d = np.asarray(edges[einer[0]]['C1'], dtype=np.float64) - np.asarray(edges[einer[0]]['C0'], dtype=np.float64)
                    d = _unit(d)
                    for j in paar:                          # (der Rand laeuft um die Seitenkante herum: von der Ebene aus, auf der sie steht)
                        n = [x for x in (_unit(edges[j][k]) for k in ('n1', 'n2')) if abs(float(x @ d)) > 0.9999]
                        if len(n) == 1:
                            wunsch.setdefault(j, []).append((P_, n[0]))
                            seite.setdefault(j, n[0])
            else:                                           # (auch zwei gleiche neben einer nicht gewaehlten: derselbe Rand)
                binde(c_)
        elif len(l_) == 2:
            binde(c_)
    if not vor:
        return [set(chosen)], vor, seite, lauf, wunsch
    stufe, paare = {}, {(wurzel(a), wurzel(b)) for a, b in vor}
    for _ in range(12):
        neu = False
        for a, b in paare:
            if stufe.get(a, 0) > stufe.get(b, 0) - 1:       # (vom Ende her gezaehlt: was nichts vor sich herschiebt, kommt zuletzt)
                stufe[a] = stufe.get(b, 0) - 1
                neu = True
        if not neu:
            break
    else:
        # im Kreis (dieselbe Kante hier zuerst, dort zuletzt): nur die Woelbung ordnet, einmal
        a_ = {a for a, _b in vor}
        return [x for x in (a_, set(chosen) - a_) if x], [], seite, lauf, wunsch
    aus = {}
    for j in chosen:
        aus.setdefault(stufe.get(wurzel(j), 0), set()).add(j)
    return [aus[k] for k in sorted(aus)], vor, seite, lauf, wunsch


def _teilen(edges, chosen):
    """Verlangen die beiden Enden einer geraden Kante verschiedene Ebenen, wird sie dazwischen geteilt (seit 0.173.1). Rand einer Oeffnung:
    am Pfosten muss er von der Wand aus gerundet werden, an der runden Innenecke gegenueber von oben, sonst laeuft er nicht um sie herum,
    sondern schneidet gerade durch ihre Fuellung. Beide Haelften enden an der Teilung gerade abgeschnitten und haben denselben Bogen.
    -> (Kanten, Auswahl, {neue Kante: urspruengliche}, [Teilungspunkte]); ohne Widerspruch unveraendert"""
    wunsch = _reihe(edges, chosen)[4]
    if len(wunsch) == 0 or not any(chosen):
        return edges, chosen, {}, []
    key = lambda P: tuple(round(float(c), 2) for c in P)
    C = {j: (np.asarray(edges[j]['C0'], dtype=np.float64), np.asarray(edges[j]['C1'], dtype=np.float64)) for j in chosen}
    am = {}
    for j in chosen:
        for P in C[j]:
            am.setdefault(key(P), []).append(j)

    def gerade(a, b):                                       # Stuecke derselben geraden Kante (gleiche Flaechen, gleiches Mass)
        n = [_unit(edges[x][k]) for x in (a, b) for k in ('n1', 'n2')]
        return chosen[a] == chosen[b] and bool(edges[a].get('convex', True)) == bool(edges[b].get('convex', True)) and \
            max(min(n[0] @ n[2], n[1] @ n[3]), min(n[0] @ n[3], n[1] @ n[2])) > 0.99995
    E2, ch2, her, punkte, fertig = list(edges), dict(chosen), {}, [], set()
    for j0 in wunsch:
        if j0 in fertig or j0 not in chosen:
            continue
        zug, offen = {j0}, [j0]
        while offen:
            a = offen.pop()
            for P in C[a]:
                for b in am[key(P)]:
                    if b not in zug and gerade(a, b):
                        zug.add(b)
                        offen.append(b)
        fertig |= zug
        O = C[j0][0]
        u = _unit(C[j0][1] - O)

        def reich(j, P):                                    # so weit reden die Rundungen an diesem Ende mit
            D = lambda i: float(chosen[i][0]) * (math.tan(min(float(edges[i]['phi']), 2.8) / 2.0) if int(chosen[i][1]) > 0 else 1.0)
            return D(j) + max([D(i) for i in am.get(P, ()) if i not in zug] + [0.0])
        w = sorted(((float((np.asarray(P, dtype=np.float64) - O) @ u), reich(j, P), n) for j in zug for P, n in wunsch.get(j, ())), key=lambda x: x[0])
        for (s1, r1, n1), (s2, r2, n2) in zip(w[:-1], w[1:]):
            if abs(float(n1 @ n2)) > 0.9999 or s2 - s1 < 0.05:
                continue
            frei = (s2 - r2) - (s1 + r1)
            t = s1 + r1 + frei / 2.0 if frei > 0 else s1 + (s2 - s1) * r1 / (r1 + r2)
            enden = [float((P - O) @ u) for j in zug for P in C[j]]
            nah = min(enden, key=lambda x: abs(x - t))
            if abs(nah - t) < 0.05 and s1 + 0.01 < nah < s2 - 0.01:      # (dort stossen ohnehin zwei Stuecke aneinander)
                t = nah
            X = O + t * u
            punkte.append(tuple(float(x) for x in X))
            for j in sorted(zug):
                a, b = (float((P - O) @ u) for P in C[j])
                if min(a, b) + 1e-3 < t < max(a, b) - 1e-3:
                    k = len(E2)
                    E2.append(dict(E2[j], C0=punkte[-1], C1=E2[j]['C1']))
                    E2[j] = dict(E2[j], C1=punkte[-1])
                    ch2[k], her[k] = chosen[j], her.get(j, j)
                    zug.add(k)
                    C[j], C[k] = (C[j][0], X), (X, C[j][1])
                    break
    return (E2, ch2, her, punkte) if punkte else (edges, chosen, {}, [])


def _luecken_zu(pts, mk, kurz):
    """Winzige nicht gewaehlte Stuecke zwischen zwei gewaehlten (abgeflachter Grund einer spitzen Kerbe) gehoeren mit dazu - sonst
    bliebe dort ein Zaehnchen stehen"""
    n = len(mk)
    if (mk < 0).all() or (mk >= 0).all():
        return mk
    ln = np.sqrt(((np.roll(pts, -1, 0) - pts) ** 2).sum(1))
    st = int(np.flatnonzero(mk >= 0)[0])
    mk = mk.copy()
    i = 0
    while i < n:
        if mk[(st + i) % n] >= 0:
            i += 1
            continue
        j = i
        while j < n and mk[(st + j) % n] < 0:
            j += 1
        w = [(st + q) % n for q in range(i, j)]
        if float(ln[w].sum()) < kurz:
            mk[w] = mk[(st + i - 1) % n]
        i = j
    return mk


def _run_group(body, edges, chosen, grp, info, alt, man=None, rund=(), weiter=False):
    """Alle Ketten einer ebenen Flaeche -> neuer Koerper (rund: schon gerundete Kanten)"""
    n, w, js = grp
    A = np.asarray([edges[j]['C0'] for j in js], dtype=np.float64)
    B = np.asarray([edges[j]['C1'] for j in js], dtype=np.float64)
    # Kennung: konvex, Winkel (Klassen), Radius, Schritte
    kl, kn, geo = {}, [], {}
    for j in js:
        e = edges[j]
        n1, n2 = _unit(e['n1']), _unit(e['n2'])
        c = max(-1.0, min(1.0, float(n1 @ n2)))
        phi = math.acos(c)
        if abs(phi - math.pi / 2) < RECHT:
            phi = math.pi / 2
        conv = bool(e.get('convex', True))
        r, st = float(chosen[j][0]), int(chosen[j][1])
        key = None
        for k, g in geo.items():
            if g['conv'] == conv and g['r'] == r and g['steps'] == st and abs(g['phi0'] - phi) < PHI_TOL:
                key = k
                break
        if key is None:
            key = len(geo)
            geo[key] = dict(conv=conv, r=r, steps=st, phi0=phi, ph=[], ln=[])
        geo[key]['ph'].append(phi)
        geo[key]['ln'].append(math.dist(e['C0'], e['C1']))
        kn.append(key)
    for g in geo.values():
        g['phi'] = float(np.average(g['ph'], weights=g['ln']))
        if abs(g['phi'] - math.pi / 2) < RECHT:
            g['phi'] = math.pi / 2
        if not math.radians(3) < g['phi'] < math.radians(172):
            raise Unfit('Winkel zu flach oder zu spitz')
    kn = np.asarray(kn)

    def near(M, V, W):
        h = _segdist(M, A, B) < 0.012
        h[[q for q, _s in _angelegt(V, W, ~h, A, B)]] = True
        return h
    face = _Face(body, n, w, near)
    ecken = _runde_ecken(edges, {j: chosen[j] for j in chosen if j in rund or j in js}, js, face, info.get('eff', {}))

    def passt(pts, r):                                      # groesste Kugel, die um die runden Ecken dieses Umrisses passt
        # (viel kleinere Ecken begrenzen nicht: dort laeuft der Rand auf Gehrung zusammen wie an einer scharfen Ecke)
        r0 = r
        Z = np.column_stack([pts, np.zeros(len(pts))])
        for P, rq, weit in ecken:
            if 0.5 * r0 <= rq < r and _segdist(np.array([[P[0], P[1], 0.0]]), Z, np.roll(Z, -1, 0))[0] < weit:
                r = rq
        return r
    # Raender mit verschieden schraegen Waenden, die rundum glatt laufen: eigenes Werkzeug mit dem wahren Winkel an jeder Stelle
    cuts, fills = [], []
    glatt = []
    if len(js) > 1 and any(g['steps'] > 0 and abs(g['phi'] - math.pi / 2) > 10 * RECHT for g in geo.values()):
        art = {}
        kg = np.asarray([art.setdefault((geo[k]['conv'], geo[k]['r'], geo[k]['steps']), len(art)) for k in kn.tolist()])
        arten = list(art)
        for pts, mk in _chains(face, body, (A, B, kg), alt):
            if (mk < 0).any() or len(set(mk.tolist())) != 1 or arten[int(mk[0])][2] <= 0 or len(pts) > 3000:
                continue
            conv, r0, st = arten[int(mk[0])]
            r = passt(pts, r0)
            T = _rand_tool(body, face, pts, conv, r, st)
            if T is not None:
                (cuts if conv else fills).append(T)
                info['rmin'] = min(info['rmin'], r)
                if r < r0:
                    info['limited'] = info['ecke'] = True
                    _merke(info, face, pts, np.arange(len(pts)), js, A, B, r)
                glatt.append(pts.mean(0))
    alle = loops = _chains(face, body, (A, B, kn), alt, weiter)
    if glatt:
        loops = [(p_, mk) for p_, mk in loops if min(math.dist(p_.mean(0), c) for c in glatt) > 1e-6]
    if not glatt and not any((mk >= 0).any() for _p, mk in loops):
        raise Unfit('Kante nicht am Rand der Flaeche')
    # Kanten, die noch da sind, aber nicht am Rand DIESER Ebene liegen (fast gleiche Ebene daneben: Innenseite und Schenkel eines A)
    M = (A + B) / 2.0
    M2 = np.column_stack([M @ face.e1, M @ face.e2, np.zeros(len(M))])
    nah = np.full(len(js), np.inf)
    for p_, mk in alle:
        s = mk >= 0
        if s.any():
            z0 = np.zeros((int(s.sum()), 1))
            nah = np.minimum(nah, _segdist(M2, np.hstack([p_[s], z0]), np.hstack([np.roll(p_, -1, 0)[s], z0])))
    weg = [q for q in np.flatnonzero((nah > 0.05) | (np.abs(M @ face.n - face.w) > 0.05)).tolist()]
    if weg:
        # noch eine Kante? Ein Schritt in jede der beiden Flaechen bleibt auf dem Koerper (sonst hat eine Nachbarrundung sie mitgenommen)
        da = np.ones(len(weg), dtype=bool)
        for u in ('u1', 'u2'):
            da &= body.dist(M[weg] + 0.03 * np.asarray([edges[js[q]][u] for q in weg], dtype=np.float64)) < 3e-3
        info['fehlt'] = [js[q] for q, x in zip(weg, da.tolist()) if x]
    gegen = {}
    for cv in (True, False):
        k_ = [j for j in chosen if bool(edges[j].get('convex', True)) != cv]
        gegen[cv] = (np.asarray([edges[j]['C0'] for j in k_], dtype=np.float64).reshape(-1, 3),
                     np.asarray([edges[j]['C1'] for j in k_], dtype=np.float64).reshape(-1, 3))
    cnt = 0
    kurz = 0.15 * min(g['r'] for g in geo.values())
    loops = [(p_, _luecken_zu(p_, mk, kurz)) for p_, mk in loops]
    dazu = [mk >= BOGEN for _p, mk in loops]
    loops = [(p_, np.where(mk >= BOGEN, mk % BOGEN, mk)) for p_, mk in loops]
    for li, (pts, mk) in enumerate(loops):
        N = len(pts)
        ket = []
        if (mk < 0).all():
            continue
        if (mk >= 0).all() and len(set(mk.tolist())) == 1:
            ket.append((np.arange(N), True, int(mk[0])))
        else:
            st = next((i for i in range(N) if mk[i] != mk[i - 1]), 0)
            i = 0
            while i < N:
                k = int(mk[(st + i) % N])
                j = i
                while j < N and mk[(st + j) % N] == k:
                    j += 1
                if k >= 0:
                    ket.append((np.asarray([(st + q) % N for q in range(i, j)]), False, k))
                i = j
        for idx, closed, k in ket:
            cnt += 1
            if cnt > MAX_CHAINS:
                raise Unfit('zu viele Ketten')
            g = dict(geo[k], offen=not closed)
            tan = math.tan(g['phi'] / 2.0) if g['steps'] > 0 else 1.0
            r = passt(pts[np.append(idx, (idx[-1] + 1) % N)], g['r']) if g['steps'] > 0 else g['r']
            if r < g['r']:
                info['limited'] = info['ecke'] = True
                _merke(info, face, pts, idx, js, A, B, r)
            # (am Bogen unter einer runden Seitenkante endet die Flaeche oft spitz: dort wird die Rundung an ihrem Rand abgeschnitten)
            lim = _limit(body, face, loops, li, idx[~dazu[li][idx]] if dazu[li][idx].any() else idx, g, r * tan) / tan
            if lim < r * 0.9995:
                if lim < MIN_SHARE * r or lim < 0.02:
                    raise Unfit('kein Platz')
                r = passt(pts[np.append(idx, (idx[-1] + 1) % N)], lim) if g['steps'] > 0 else lim
                info['limited'] = True
                _merke(info, face, pts, idx, js, A, B, r)
            info['rmin'] = min(info['rmin'], r)
            (cuts if g['conv'] else fills).append(_chain_tool(body, face, loops, li, idx, closed, g, r, g['steps'], gegen[g['conv']],
                                                              bool(dazu[li][idx].any()), info.get('stumpf') or ()))
    from . import ballround
    m = ballround._mf()
    man = body.man if man is None else man
    if fills:
        man = man + (fills[0] if len(fills) == 1 else m.Manifold.batch_boolean(fills, m.OpType.Add))
    if cuts:
        man = man - (cuts[0] if len(cuts) == 1 else m.Manifold.batch_boolean(cuts, m.OpType.Add))
    if man.status() != m.Error.NoError or man.is_empty():
        raise Unfit('Rechnung')
    return man


def _run_prism(body, edges, chosen, js, info):
    """Gerade Kanten, deren Nachbarflaechen fuer den Radius zu schmal sind (Facetten einer krummen Wand: Buchstaben, SVG-Teile,
    Zahnflanken): im Querschnitt rollt der Kreis ueber den ganzen Umriss (Clipper: versetzen um -r und zurueck), die abgeschnittene
    Ecke wird laengs der Kante ausgezogen."""
    from . import ballround
    m = ballround._mf()
    J = m.JoinType
    cuts, fills = [], []
    for j in js:
        e = edges[j]
        P0, P1 = np.asarray(e['C0'], dtype=np.float64), np.asarray(e['C1'], dtype=np.float64)
        L = math.dist(P0, P1)
        u = _unit(P1 - P0)
        r, st = float(chosen[j][0]), int(chosen[j][1])
        conv = bool(e.get('convex', True))
        if st <= 0 or L < 0.05:
            raise Unfit('kein Platz')
        a = _unit(e['n1'])
        a = _unit(a - u * float(a @ u))
        b = np.cross(u, a)
        # Koerper so drehen, dass die Kante laengs z steht und in der Mitte schneiden; oben und unten muss es genauso aussehen
        M = np.column_stack([np.stack([a, b, u]), -np.stack([a, b, u]) @ P0])
        K = body.man.transform(M)
        fine = int(max(24, min(128, 8 * max(st, 6))))
        q = 6.0 * r + 1.0
        box = m.CrossSection.square((2 * q, 2 * q), True)
        S = K.slice(L / 2.0) ^ box

        def stueck(S):
            C = (S - S.offset(-r, J.Round, 6.0, fine).offset(r, J.Round, 6.0, fine)) if conv else (S.offset(r, J.Round, 6.0, fine).offset(-r, J.Round, 6.0, fine) - S)
            best = None
            for c in C.decompose():
                if c.area() < 1e-5:
                    continue
                d = min(float(np.sqrt((np.asarray(p) ** 2).sum(1)).min()) for p in c.to_polygons())
                if d < 0.012 and (best is None or c.area() > best.area()):
                    best = c
            return best
        C = stueck(S)
        if C is None:
            raise Unfit('kein Platz')
        lo = np.min([np.asarray(p).min(0) for p in C.to_polygons()], 0)
        hi = np.max([np.asarray(p).max(0) for p in C.to_polygons()], 0)
        if max(-lo.min(), hi.max()) > 4.0 * r + 0.5:
            raise Unfit('kein Platz')
        feld = m.CrossSection.square(tuple(float(x) for x in (hi - lo) + 0.2)).translate(tuple(float(x) for x in lo - 0.1))
        for t in (min(0.01, 0.02 * L), L - min(0.01, 0.02 * L)):
            X = (K.slice(t) ^ feld)
            Y = (S ^ feld)
            if (X - Y).area() + (Y - X).area() > 0.01 * r * r:
                raise Unfit('Querschnitt aendert sich')
        # Enden: Aussenkante ins Freie, Innenkante ins Material etwas laenger, sonst buendig
        z0, z1, w = 0.0, L, 1e-3
        S0, S1 = (K.slice(-w) ^ C).area() / C.area(), (K.slice(L + w) ^ C).area() / C.area()
        if (S0 < 0.05) if conv else (S0 > 0.95):
            z0 -= EPS
        if (S1 < 0.05) if conv else (S1 > 0.95):
            z1 += EPS
        # quer genauso: ueber die Waende hinaus (Aussenkante) bzw. in sie hinein, sonst bliebe eine Haut oder ein haarfeiner Spalt
        C = (C.offset(EPS, J.Round, 6.0, 24) - (S - C)) if conv else (C.offset(EPS, J.Round, 6.0, 24) ^ (S + C))
        # (Umrisse ohne Flaeche bringen die Schnittrechnung durcheinander: es blieb ein Spiess stehen)
        C = m.CrossSection([p for p in (np.asarray(p) for p in C.to_polygons()) if abs(_area(p)) > 1e-5 * r * r], m.FillRule.Positive)
        T = m.Manifold.extrude(C, z1 - z0).translate((0.0, 0.0, z0))
        R3 = np.stack([a, b, u]).T
        (cuts if conv else fills).append(T.transform(np.column_stack([R3, P0])))
        info['rmin'] = min(info['rmin'], r)
    man = body.man
    if fills:
        man = man + (fills[0] if len(fills) == 1 else m.Manifold.batch_boolean(fills, m.OpType.Add))
    if cuts:
        man = man - (cuts[0] if len(cuts) == 1 else m.Manifold.batch_boolean(cuts, m.OpType.Add))
    if man.status() != m.Error.NoError or man.is_empty():
        raise Unfit('Rechnung')
    return man


def _pt_strecken(P, A, B):
    """Abstand der Punkte P (m,2) zu den Strecken A-B (n,2) -> (Abstand (m,n), Naechster Punkt als Anteil (m,n))"""
    d = B - A
    q = P[:, None] - A[None]
    t = np.clip((q * d).sum(2) / np.maximum((d * d).sum(1), 1e-18), 0.0, 1.0)
    return np.sqrt(((q - t[..., None] * d) ** 2).sum(2)), t


def _umriss_ecken(S, wahl):
    """Gewaehlte Ecken eines Umrisses runden (oder fasen). wahl = {Nummer: (Punkt, Radius, Schritte)} -> (Umriss, {Nummer: (Radius, Punkte auf dem
    Bogen, Weg von der Ecke bis zum Bogenende, ersetzter Umriss)}). Gesucht wird der Kreis, der die Seite vor und die Seite nach der Ecke beruehrt und nirgends ueber den Umriss ragt: seine Mitte ist ein
    Eckpunkt des um r versetzten Umrisses. Liegen zwei gewaehlte Ecken so dicht, dass jede fuer sich keinen Platz hat (abgeschraegte Spitze
    in Schriften), beruehrt er die Seiten davor und danach. Passt er gar nicht, der groesste passende."""
    from . import ballround
    m = ballround._mf()
    J = m.JoinType
    SCHARF = math.radians(25.0)
    polys = [np.asarray(p, dtype=np.float64) for p in S.to_polygons()]
    wo, nutz = {}, {}
    for k, (P, r, st) in wahl.items():
        best = min(((float(np.sqrt(((p - P) ** 2).sum(1)).min()), a) for a, p in enumerate(polys)), default=(9.0, 0))
        if best[0] > 3e-3:
            continue
        i = int(((polys[best[1]] - P) ** 2).sum(1).argmin())
        wo.setdefault((best[1], i), []).append((k, float(r), int(st)))
    if not wo:
        return S, {}
    alleA = np.concatenate(polys)
    alleB = np.concatenate([np.roll(p, -1, 0) for p in polys])
    versatz = {}

    def mitten(r):                                          # Ecken des um r versetzten Umrisses (r > 0: innen, r < 0: aussen)
        k = round(r, 9)
        if k not in versatz:
            ps = S.offset(-r, J.Round, 6.0, 96).to_polygons()
            versatz[k] = np.concatenate([np.asarray(p, dtype=np.float64) for p in ps]) if len(ps) else np.zeros((0, 2))
        return versatz[k]
    info = []
    for p in polys:
        d = np.roll(p, -1, 0) - p
        l_ = np.sqrt((d * d).sum(1))
        u = d / np.maximum(l_, 1e-12)[:, None]
        v = np.roll(u, 1, 0)
        w = np.arctan2(v[:, 0] * u[:, 1] - v[:, 1] * u[:, 0], (v * u).sum(1))
        info.append((l_, u, w))

    def seite(a, i, vor):
        """Strecken der Seite vor (bzw. nach) Ecke i bis zur naechsten scharfen Ecke, von der Ecke weg gezaehlt -> (Nummern, Weg bis dahin)"""
        n = len(polys[a])
        l_, _u, w = info[a]
        idx, weg, s, i_, halb = [], [], 0.0, i, 0.499 * float(l_.sum())
        for _ in range(n - 1):
            e = (i_ - 1) % n if vor else i_
            idx.append(e)
            weg.append(s)
            s += float(l_[e])
            i_ = (i_ - 1) % n if vor else (i_ + 1) % n
            if abs(w[i_]) >= SCHARF or (a, i_) in wo or s >= halb:      # (nur eine Ecke im ganzen Umriss: jede Seite bis zur Haelfte)
                break
        return np.asarray(idx), np.asarray(weg)

    def kreis(a, i0, i1, r, sg):
        """Kreis (Radius r) an der Seite vor i0 und der Seite nach i1 -> (Mitte, Weg vor, Weg nach, Beruehrpunkt vor, nach) oder None"""
        M = mitten(r * sg)
        if not len(M):
            return None
        p = polys[a]
        n = len(p)
        q = (p[i0] + p[i1]) / 2.0
        dreh = abs(sum(float(info[a][2][(i0 + k) % n]) for k in range((i1 - i0) % n + 1)))
        M = M[np.sqrt(((M - q) ** 2).sum(1)) < 12.0 * r + math.dist(p[i0], p[i1])]
        if not len(M):
            return None
        s = [seite(a, i0, True), seite(a, i1, False)]
        XY = [(p[e], p[(e + 1) % n]) for e, _w in s]
        D = [_pt_strecken(M, *x)[0].min(1) for x in XY]
        tol = 2e-3 * r + 1e-4
        ok = np.flatnonzero((np.abs(D[0] - r) < tol) & (np.abs(D[1] - r) < tol))
        best = None
        for c in ok.tolist():
            C = M[c].copy()
            for _ in range(6):                              # genau: beide Abstaende = r
                N, x = [], []
                for A_, B_ in XY:
                    d, t = _pt_strecken(C[None], A_, B_)
                    j = int(d[0].argmin())
                    N.append((C - (A_[j] + t[0, j] * (B_[j] - A_[j]))) / max(d[0, j], 1e-12))
                    x.append(r - d[0, j])
                N = np.asarray(N)
                if abs(np.linalg.det(N)) < 1e-6:
                    break
                C = C + np.linalg.solve(N, np.asarray(x))
            if math.dist(C, M[c]) > 0.02 * r + 1e-3 or _pt_strecken(C[None], alleA, alleB)[0].min() < r - tol:
                continue
            w, T = [], []
            for (A_, B_), (e, weg), vor in zip(XY, s, (True, False)):
                d, t = _pt_strecken(C[None], A_, B_)
                j = int(d[0].argmin())
                T.append(A_[j] + t[0, j] * (B_[j] - A_[j]))
                w.append(float(weg[j]) + math.dist(T[-1], B_[j] if vor else A_[j]))
            if abs(math.dist(C, T[0]) - r) + abs(math.dist(C, T[1]) - r) > 1e-5 + 1e-4 * r:
                continue
            # die Seiten laufen bis zum Bogen halbwegs geradeaus (sonst beruehrt der Kreis irgendwo weit weg die andere Seite des Umrisses)
            if w[0] > 1.3 * math.dist(T[0], p[i0]) + 1e-3 or w[1] > 1.3 * math.dist(T[1], p[i1]) + 1e-3:
                continue
            # ... und es faellt nicht viel mehr weg als an einer geraden Ecke mit diesem Winkel (ein schmales Strichende wuerde sonst um
            # Millimeter gekuerzt, bis der Kreis hineinpasst - dann lieber ein kleinerer Radius)
            if math.dist(C, q) - r > 1.8 * r * (1.0 / math.cos(min(dreh, 3.0) / 2.0) - 1.0) + 0.05:
                continue
            if best is None or w[0] + w[1] < best[1] + best[2]:
                best = (C, w[0], w[1], T[0], T[1])
        return best

    def fenster(a, i, r, sg):
        """Ecken um i, die ein gemeinsamer Bogen ersetzen darf: [(erste, letzte)], kleinstes zuerst"""
        n = len(polys[a])
        l_, _u, w = info[a]
        out = [(0, 0)]
        rand = []
        for vor in (True, False):
            k, s, x = i, 0.0, [0]
            for z in range(1, min(n - 2, 40)):
                e = (k - 1) % n if vor else k
                s += float(l_[e])
                k = (k - 1) % n if vor else (k + 1) % n
                if s > 2.2 * r or k == i:
                    break
                if (a, k) in wo or abs(w[k]) >= SCHARF:
                    if w[k] * sg <= 0 or ((a, k) not in wo and s > min(0.25 * r, 0.3)):
                        break
                    x.append(z)
            rand.append(x)
        for x in rand[0]:
            for y in rand[1]:
                if x or y:
                    # nur ueber winzige Stuecke hinweg (eine schmale Endkappe bleibt, dort wird der Radius kleiner)
                    z = [(i - x + t) % n for t in range(x + y + 1)]
                    weg, dreh = sum(float(l_[k]) for k in z[:-1]), abs(sum(float(w[k]) for k in z))
                    if weg < max(0.35, 0.3 * r) and dreh < math.radians(150.0 if weg > 0.12 else 175.0):
                        out.append((x, y))
        return sorted(out, key=lambda t: t[0] + t[1])[:16]

    def bogen(a, i, r, st):
        """-> (erste Ecke, letzte Ecke, Radius, Mitte, Weg vor, Weg nach, Beruehrpunkte) mit groesstem passenden Radius <= r"""
        n = len(polys[a])
        w = float(info[a][2][i])
        sg = 1.0 if w > 0 else -1.0
        if st <= 0:                                         # Fase: r auf jeder Seite
            T, weit = [], []
            for vor in (True, False):
                e, weg = seite(a, i, vor)
                g_ = weg[-1] + float(info[a][0][e[-1]])
                x = min(r, g_)
                j = int(np.searchsorted(weg, x, 'right') - 1)
                A_, B_ = polys[a][e[j]], polys[a][(e[j] + 1) % n]
                t = (x - weg[j]) / max(float(info[a][0][e[j]]), 1e-12)
                T.append(A_ + (1 - t if vor else t) * (B_ - A_))
                weit.append(x)
            return (i, i, min(weit), None, weit[0], weit[1], T[0], T[1])

        def such(r):
            for x, y in fenster(a, i, r, sg):
                i0, i1 = (i - x) % n, (i + y) % n
                k = kreis(a, i0, i1, r, sg)
                if k is not None:
                    return (i0, i1, r) + k
            return None
        b = such(r)
        if b is None:
            lo, hi = 0.0, r
            for f in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.12, 0.06, 0.03):      # (nicht ueberall stetig: von oben her suchen)
                b = such(f * r)
                if b is not None:
                    lo = f * r
                    break
                hi = f * r
            for _ in range(7 if b is not None else 0):
                x = such((lo + hi) / 2.0)
                if x is not None:
                    lo, b = (lo + hi) / 2.0, x
                else:
                    hi = (lo + hi) / 2.0
        return b if b is not None and b[2] > 0.015 else None

    fertig = {}                                             # {(Umriss, Ecke): Bogen}
    soll = {k: (min(x[1] for x in v), v[0][2]) for k, v in wo.items()}
    for (a, i), (r, st) in soll.items():
        b = bogen(a, i, r, st)
        if b is not None:
            fertig[(a, i)] = b
    # Nachbarn duerfen sich nicht ueberlappen: sonst beide kleiner
    laenge = [np.concatenate([[0.0], np.cumsum(x[0])]) for x in info]

    def bereich(a, b):
        g_ = laenge[a][-1]
        s0 = laenge[a][b[0]] - b[4]
        return s0, s0 + b[4] + (laenge[a][b[1]] - laenge[a][b[0]]) % g_ + b[5]
    for _ in range(60):
        eng = set()
        for a in range(len(polys)):
            g_ = laenge[a][-1]
            L = [(bereich(a, b), k) for k, b in fertig.items() if k[0] == a]
            for x in range(len(L)):
                for y in range(x + 1, len(L)):
                    (s0, s1), k = L[x]
                    (t0, t1), k2 = L[y]
                    b, b2 = fertig[k], fertig[k2]
                    if b[:2] == b2[:2] and abs(b[2] - b2[2]) < 1e-9:
                        continue                            # derselbe Bogen
                    if any(s0 + z * g_ < t1 - 1e-6 and t0 < s1 + z * g_ - 1e-6 for z in (-1, 0, 1)):
                        gr = max(b[2], b2[2])
                        eng |= {q for q in (k, k2) if fertig[q][2] > 0.8 * gr}
        if not eng:
            break
        for k in eng:
            b = bogen(k[0], k[1], fertig[k][2] * 0.9, soll[k][1])
            if b is None:
                del fertig[k]
            else:
                fertig[k] = b
    else:
        return S, {}
    out = []
    for a, p in enumerate(polys):
        n = len(p)
        w_ = info[a][2]
        weg = np.zeros(n, dtype=bool)
        ein = {}                                            # {Ecke, an deren Stelle der Bogen kommt: Punkte}
        for k, b in fertig.items():
            if k[0] != a or b[0] in ein:
                continue
            i0, i1, r, C, v0, v1, T0, T1 = b
            for vor, i_, v in ((True, i0, v0), (False, i1, v1)):
                s, k_ = 0.0, i_
                weg[i_] = True
                for _z in range(n):
                    s += float(info[a][0][(k_ - 1) % n if vor else k_])
                    k_ = (k_ - 1) % n if vor else (k_ + 1) % n
                    if s > v + (2e-3 if abs(w_[k_]) < SCHARF else 1e-5):
                        break
                    weg[k_] = True
            k_ = i0
            while k_ != i1:
                weg[k_] = True
                k_ = (k_ + 1) % n
            st = soll[k][1]
            if C is None:
                ein[i0] = np.array([T0, T1])
            else:
                x, y = T0 - C, T1 - C
                t = math.atan2(x[0] * y[1] - x[1] * y[0], float(x @ y))
                if t * w_[k[1]] < 0:                        # (mehr als ein halber Kreis)
                    t += math.copysign(2.0 * math.pi, w_[k[1]])
                t = np.linspace(0.0, t, max(2, int(math.ceil(st * abs(t) / max(abs(float(w_[k[1]])), 0.35)))) + 1)
                z = np.stack([C[0] + x[0] * np.cos(t) - x[1] * np.sin(t), C[1] + x[0] * np.sin(t) + x[1] * np.cos(t)], 1)
                z[-1] = T1
                ein[i0] = z
        q = []
        for i in range(n):
            if i in ein:
                q.append(ein[i])
            elif not weg[i]:
                q.append(p[i][None])
        if q:
            q = np.concatenate(q)
            q = q[np.sqrt(((q - np.roll(q, 1, 0)) ** 2).sum(1)) > 1e-6]
            out.append(q)
    for (a, i), b in fertig.items():
        # fuer die Pruefung: 7 Punkte auf dem Bogen, groesster Weg am Umriss von der Ecke bis zum Bogenende
        g_ = laenge[a][-1]
        weit = max(b[4] + (laenge[a][i] - laenge[a][b[0]]) % g_, b[5] + (laenge[a][b[1]] - laenge[a][i]) % g_)
        t = np.linspace(0.0, 1.0, 7)[:, None]
        z = b[6] * (1.0 - t) + b[7] * t
        if b[3] is not None:
            x, y = b[6] - b[3], b[7] - b[3]
            w = math.atan2(x[0] * y[1] - x[1] * y[0], float(x @ y))
            if w * info[a][2][i] < 0:
                w += math.copysign(2.0 * math.pi, info[a][2][i])
            w = w * t[:, 0]
            z = np.stack([b[3][0] + x[0] * np.cos(w) - x[1] * np.sin(w), b[3][1] + x[0] * np.sin(w) + x[1] * np.cos(w)], 1)
        k, alt = b[0], [polys[a][b[0]]]                    # der ersetzte Umriss: Bogenanfang, Ecken, Bogenende
        while k != b[1]:
            k = (k + 1) % len(polys[a])
            alt.append(polys[a][k])
        for vor, k, v in ((True, b[0], b[4]), (False, b[1], b[5])):
            s = 0.0
            while True:
                s += float(info[a][0][(k - 1) % len(polys[a]) if vor else k])
                if s >= v:
                    break
                k = (k - 1) % len(polys[a]) if vor else (k + 1) % len(polys[a])
                alt.insert(0 if vor else len(alt), polys[a][k])
        alt = np.asarray([b[6]] + alt + [b[7]])
        for x in wo[(a, i)]:
            nutz[x[0]] = (float(b[2]), z, float(weit), alt)
    if not nutz:
        return S, {}
    R = _cs(out)
    soll_f = sum(_area(q) for q in out)                     # ueberschneidet sich der neue Umriss?
    if len(out) != len(polys) or abs(R.area() - soll_f) > 1e-6 * abs(soll_f) + 1e-6:
        return S, {}
    return R, nutz


def _laengs(edges, grp, vor=()):
    """Gerade Kanten, die nicht mit querliegenden zusammen einen Rand bilden (Quader!), nach Richtung -> [(Richtung, [Kanten], Drehung in
    die Ebene quer dazu)]. vor: siehe _reihe (eine Kante, vor der eine andere Richtung dran ist, bleibt draussen)"""
    frei = []
    for _n, _w, js in grp:
        d0 = np.asarray(edges[js[0]]['dc'], dtype=np.float64)
        if all(abs(float(d0 @ np.asarray(edges[j]['dc'], dtype=np.float64))) > 0.99999 for j in js):
            frei += [j for j in js if j not in frei]
    art = {}
    for j in frei:
        d = np.asarray(edges[j]['dc'], dtype=np.float64)
        for k, (d2, l_) in art.items():
            if abs(float(d @ d2)) > 0.9999999:
                l_.append(j)
                break
        else:
            art[len(art)] = (d, [j])
    aus = []
    for u, js in sorted(art.values(), key=lambda x: -len(x[1])):
        da = set(js)
        spaet = {b for a, b in vor if b in da and a not in da}
        js = [j for j in js if j not in spaet]
        if not js:
            continue
        h_ = np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0])
        a = _unit(np.cross(h_, u))
        aus.append((u, js, np.stack([a, np.cross(u, a), u])))
    return aus


def _saum(C, d):
    """Flaeche um d breiter, jedes Stueck fuer sich (winzige Reste mit falschem Umlauf kippen sonst das Ganze ins Negative)"""
    from . import ballround
    m = ballround._mf()
    teile = [m.CrossSection([p]).offset(d, m.JoinType.Miter, 2.0) for p in C.to_polygons() if _area(np.asarray(p, dtype=np.float64)) > 1e-7]
    return m.CrossSection.batch_boolean(teile, m.OpType.Add) if teile else m.CrossSection()


def _lagen(body, edges, chosen, grp, info, vor=()):
    """Wie _saeule, aber fuer eine Schicht des Koerpers: Buchstabe auf einem Schild, Tasche, Sockel. Zwischen den beiden Enden der Kante
    ist der Querschnitt rund um die Ecke ueberall gleich; dort wird genau das Stueck zwischen altem und neuem Umriss entfernt bzw.
    ergaenzt. -> (Koerper, {erledigte Kanten}) oder None"""
    from . import ballround
    m = ballround._mf()
    man, erledigt = body.man, set()
    for u, js, M in _laengs(edges, grp, vor):
        T = np.column_stack([M, np.zeros(3)])
        zur = np.column_stack([M.T, np.zeros(3)])
        P = body.v @ M.T
        lagen = {}
        for j in js:
            z = sorted((float(u @ np.asarray(edges[j]['C0'])), float(u @ np.asarray(edges[j]['C1']))))
            lagen.setdefault((round(z[0], 2), round(z[1], 2)), []).append((j, z))
        for l_ in lagen.values():
            z0, z1 = float(np.mean([z[0] for _j, z in l_])), float(np.mean([z[1] for _j, z in l_]))
            h = z1 - z0
            if h < 0.05:
                continue
            K = man.transform(T)
            S = K.slice(z0 + 0.5 * h).simplify(2e-5)
            if S.is_empty():
                continue
            wahl = {j: (M[:2] @ ((np.asarray(edges[j]['C0']) + np.asarray(edges[j]['C1'])) / 2.0), float(chosen[j][0]), int(chosen[j][1])) for j, _z in l_}
            R, nutz = _umriss_ecken(S, wahl)
            if not nutz or R.is_empty() or R.num_contour() != S.num_contour():
                continue
            weg, dazu = _saum(S - R, 0.01) - R, _saum(R - S, 0.01) ^ R
            nah = weg + dazu + (S - R) + (R - S)
            # rund um die Ecken ueberall derselbe Querschnitt: drei Schnitte und kein Punkt dazwischen
            gleich = all(((S ^ nah) - Sx).area() + ((Sx ^ nah) - S).area() < 1e-4 + 1e-3 * nah.area()
                         for Sx in (K.slice(z0 + 0.03 * h), K.slice(z0 + 0.27 * h), K.slice(z0 + 0.77 * h), K.slice(z1 - 0.03 * h)))
            mitten = P[(P[:, 2] > z0 + 0.01) & (P[:, 2] < z1 - 0.01)]
            if not gleich or (len(mitten) and any(np.hypot(*(mitten[:, :2] - wahl[j][0]).T).min() < 0.5 * nutz[j][2] for j in nutz)):
                continue
            unten, oben = K.slice(z0 - 0.004), K.slice(z1 + 0.004)
            neu = man
            for C, ab in ((weg, True), (dazu, False)):
                if C.is_empty() or C.area() < 1e-9:
                    continue
                # Enden: ins Freie hinaus (Abtragen) bzw. ins Volle hinein (Auffuellen), sonst genau auf der Flaeche
                frei = [((C ^ X).area() if ab else (C - X).area()) < 1e-6 for X in (unten, oben)]
                a_, b_ = z0 - (0.01 if frei[0] else 0.0), z1 + (0.01 if frei[1] else 0.0)
                W = m.Manifold.extrude(C, b_ - a_).translate((0.0, 0.0, a_)).transform(zur)
                neu = neu - W if ab else neu + W
            if neu.status() != m.Error.NoError or neu.is_empty():
                continue
            man = neu
            for j, (r, z, weit, alt) in nutz.items():
                h_ = 0.5 * (z0 + z1)
                info.setdefault('bogen', {})[j] = (np.column_stack([z, np.full(len(z), h_)]) @ M, weit, np.column_stack([alt, np.full(len(alt), h_)]) @ M)
                info['rmin'] = min(info['rmin'], r)
                if r < 0.9995 * float(chosen[j][0]):
                    info['limited'] = True
                    info['eff'] = {**info.get('eff', {}), j: float(r)}
            erledigt |= set(nutz)
    return (man, erledigt) if erledigt else None


def _saeule(body, edges, chosen, grp, info, vor=()):
    """Koerper mit ueberall gleichem Querschnitt (Buchstaben, Logos, Platten): seine Laengskanten werden im Umriss gerundet und der neue
    Umriss hochgezogen - genau und ohne Schnittrechnung. -> (Koerper, {erledigte Kanten}) oder None"""
    from . import ballround
    m = ballround._mf()
    vol = body.man.volume()
    for u, js, M in _laengs(edges, grp, vor):
        t = body.v @ u
        z0, z1 = float(t.min()), float(t.max())
        h = z1 - z0
        # alle Punkte liegen auf den beiden Endflaechen, und das Volumen passt dazu
        if h < 0.05 or not (np.minimum(t - z0, z1 - t) < 2e-3).all():
            continue
        js = [j for j in js if math.dist(edges[j]['C0'], edges[j]['C1']) > h - 5e-3]
        if not js:
            continue
        K = body.man.transform(np.column_stack([M, np.zeros(3)]))
        S = K.slice(z0 + 0.5 * h).simplify(2e-5)
        S1, S2 = K.slice(z0 + 0.02 * h), K.slice(z1 - 0.02 * h)
        tol = 1e-4 * S.area() + 1e-4
        if S.is_empty() or abs(S.area() * h - vol) > 1e-4 * abs(vol) + 1e-4 or (S - S1).area() + (S1 - S).area() > tol or (S - S2).area() + (S2 - S).area() > tol:
            continue
        wahl = {j: (M[:2] @ ((np.asarray(edges[j]['C0']) + np.asarray(edges[j]['C1'])) / 2.0), float(chosen[j][0]), int(chosen[j][1])) for j in js}
        R, nutz = _umriss_ecken(S, wahl)
        if not nutz or R.is_empty() or R.num_contour() != S.num_contour():
            continue
        man = m.Manifold.extrude(R, h).translate((0.0, 0.0, z0)).transform(np.column_stack([M.T, np.zeros(3)]))
        if man.status() != m.Error.NoError or man.is_empty():
            continue
        for j, (r, z, weit, alt) in nutz.items():
            h_ = float(u @ (np.asarray(edges[j]['C0']) + np.asarray(edges[j]['C1']))) / 2.0
            info.setdefault('bogen', {})[j] = (np.column_stack([z, np.full(len(z), h_)]) @ M, weit, np.column_stack([alt, np.full(len(alt), h_)]) @ M)
            info['rmin'] = min(info['rmin'], r)
            if r < 0.9995 * float(chosen[j][0]):
                info['limited'] = True
                info['eff'] = {**info.get('eff', {}), j: float(r)}
        return man, set(nutz)
    return None


def round_edges(tris, edges, chosen, lagen=False, stumpf=None):
    """tris (n,3,3) scharfes Netz, edges = fillet.find_sharp_edges, chosen = {Kante: (Radius, Schritte)} (Schritte 0 = Fase).
    -> (Dreiecke (k,3,3), info) oder (None, info); info: rmin = kleinster verwendeter Radius, limited, fail = Grund, eff = {Kante:
    verwendeter Radius}, wo er kleiner ist als gewuenscht, ecke = begrenzt, weil die Kugel nicht um eine runde Ecke passt.
    lagen: Laengskanten einer Schicht (Buchstabe auf einem Schild) im Umriss runden - zweiter Versuch, wenn der erste nicht sauber war
    stumpf: Punkte, an denen eine Rundung gerade abgeschnitten endet statt rund auszulaufen"""
    from . import ballround
    from . import deform as df
    rmax = max(float(v[0]) for v in chosen.values()) if chosen else 0.0
    info = dict(rmin=rmax, limited=False, fail='')
    if stumpf:
        info['stumpf'] = [tuple(float(x) for x in P) for P in stumpf]
    try:
        if not chosen:
            raise Unfit('keine Kante')
        from . import konvex                                # einfacher konvexer Koerper: jede Kante behaelt ihr Mass (seit 0.170.2)
        T1 = konvex.sauber(tris, edges, chosen, lagen)
        if T1 is not None:
            return T1, info
        info['nochmal'] = not lagen and konvex.GRUND['fail'].startswith('Ecke')       # (als zweiter Versuch: lagen=True)
        v, f, _ok = df.weld(np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3))
        man = _solid(v, f) or _solid(v, _heal(v, f))
        if man is None:
            raise Unfit('Netz nicht geschlossen')
        body = _Body(man)
        if not body.oracle().ok:
            raise Unfit('Rechenkern fehlt')
        edges, chosen, her, punkte = _teilen(edges, chosen)
        if punkte:
            info['stumpf'] = list(info.get('stumpf') or ()) + punkte
        stufen, vor, seite, lauf, _w = _reihe(edges, chosen)
        grp = [x for st_ in stufen for x in _groups(edges, {j: chosen[j] for j in chosen if j in st_}, seite=seite, teilung=punkte)]
        sl = (_lagen if lagen else _saeule)(body, edges, chosen, grp, info, vor)
        if lagen and sl is None:
            raise Unfit('keine Schicht')
        info['umriss'] = sl is not None                     # (Laengskanten schon im Umriss gerundet: ein zweiter Versuch bringt nichts Neues)
        weg = set()
        if sl is not None:
            man, weg = sl
            body = _Body(man)
        grp = []
        for st_ in stufen:                                  # je Stufe: einzelne Kanten zuerst, umlaufende Raender zuletzt
            st_ = {j: chosen[j] for j in chosen if j in st_ and j not in weg}
            grp += sorted(_groups(edges, st_, seite=seite, teilung=punkte), key=lambda g: len(g[2])) if st_ else []
        if len(grp) > 60:
            raise Unfit('zu viele Flaechen')
        alt = None
        body0, fertig = body, set()
        nach = 0
        i = -1
        while i + 1 < len(grp):
            i += 1
            g = grp[i]
            rund = weg | fertig
            doppelt = bool(fertig & set(g[2]))              # Kante schon von einer anderen Ebene aus gerundet: dort weiter vom Ausgangskoerper aus
            fertig |= set(g[2])
            if doppelt:
                man = _run_group(body0, edges, chosen, g, info, None, man, rund)
                continue
            if i or sl is not None:
                if i:
                    body = _Body(man)
                if alt is None:
                    a0 = np.asarray([e['C0'] for e in edges], dtype=np.float64)
                    b0 = np.asarray([e['C1'] for e in edges], dtype=np.float64)

                    def alt(P):                             # Abstand von den Kanten des Ausgangskoerpers
                        return _segdist(P, a0, b0)
            merk = dict(info)
            d0 = np.asarray(edges[g[2][0]]['dc'], dtype=np.float64)
            parallel = all(abs(float(d0 @ np.asarray(edges[j]['dc'], dtype=np.float64))) > 0.99999 for j in g[2])
            try:
                man = _run_group(body, edges, chosen, g, info, alt, None, rund, any(j in lauf for j in g[2]))
                if info['limited'] and not merk['limited'] and parallel and not info.get('ecke'):
                    raise Unfit('kein Platz')               # (vielleicht passt der volle Radius im Querschnitt)
            except Unfit:
                eng = dict(info) if info['limited'] and not merk['limited'] else None
                man2 = man
                info.clear()
                info.update(merk)
                if len(g[2]) > 24:
                    raise
                try:
                    man = _run_prism(body, edges, chosen, g[2], info)
                except Unfit as ex2:
                    if eng is None or man2 is body.man:
                        raise Unfit('kein Platz' if str(ex2) == 'kein Platz' else str(ex2))
                    info.clear()
                    info.update(eng)
                    man = man2
            fehlt = info.pop('fehlt', None)
            if fehlt:                                       # auf ihrer eigenen Ebene nachholen
                nach += 1
                if nach > 12 or len(fehlt) == len(g[2]):
                    raise Unfit('Kante nicht am Rand der Flaeche')
                fertig -= set(fehlt)
                grp[i + 1:i + 1] = sorted(_groups(edges, {j: chosen[j] for j in fehlt}, True), key=lambda x: len(x[2]))
            if hasattr(man, 'simplify'):                    # hauchduenne Reste und Falten ohne Dicke (Rechengenauigkeit) schliessen
                st = max(int(v[1]) for v in chosen.values())
                rk = min(float(v[0]) for v in chosen.values())
                tol = min(2e-5, 0.1 * rk * (1.0 - math.cos(math.pi / 4.0 / max(1, st))))
                man = _glatt(man, tol)
        T = ballround.to_tris(man)
        if not len(T):
            raise Unfit('leer')
        _zurueck(info, edges, her)
        return T, info
    except Unfit as ex:
        info['fail'] = str(ex)
    except Exception as ex:   # noqa
        info['fail'] = repr(ex)
    return None, info


def _zurueck(info, edges, her):
    """Angaben zu geteilten Kanten (_teilen) wieder auf die urspruenglichen beziehen"""
    if not her:
        return
    eff = info.get('eff')
    for k, j in her.items():
        if eff and k in eff:
            eff[j] = min(eff.pop(k), eff.get(j, math.inf))
    if info.get('bogen'):                                   # (die Punkte gelten fuer die Mitte der Kante)
        for k, j in her.items():
            info['bogen'].pop(k, None)
            info['bogen'].pop(j, None)


def staffel_zuerst(edges, chosen):
    """Sind an einer Vier-Kanten-Ecke genau drei gewaehlt, darunter Fuss und Pfostenkante? Zusammen werfen sie immer Falten."""
    vor, lauf = _reihe(edges, chosen)[1:4:2]
    for a in {a for a, _b in vor if a in lauf}:
        for P in (edges[a]['C0'], edges[a]['C1']):
            da = [j for j, e in enumerate(edges) if min(math.dist(P, e['C0']), math.dist(P, e['C1'])) < 0.01]
            if len(da) >= 4 and sum(j in chosen for j in da) == 3:
                return True
    return False


def gestaffelt(tris, edges, chosen, stumpf=None, thr=8.0):
    """Zweiter Weg fuer die Vier-Kanten-Ecke (Pfosten neben einer Oeffnung), wenn Fuss, Rand und Pfostenkante zusammen Falten werfen: erst
    Fuss und Rand, danach die Pfostenkante auf dem fertigen Zwischenstand (seit 0.172.0). -> wie round_edges"""
    from . import csg, fillet
    edges, chosen, her, punkte = _teilen(edges, chosen)
    stumpf = list(stumpf or ()) + punkte
    vor, lauf = _reihe(edges, chosen)[1:4:2]
    spaet = sorted({a for a, _b in vor if a in lauf})
    if not spaet or len(spaet) == len(chosen):
        return None, dict(fail='keine Staffel', limited=False)
    T1, info = round_edges(tris, edges, {j: v for j, v in chosen.items() if j not in spaet}, False, stumpf)
    if T1 is None:
        return None, info
    E1 = fillet.find_sharp_edges(csg.polys_from([([tuple(p) for p in t], '#888888') for t in np.asarray(T1, dtype=np.float64).tolist()]), thr)
    c0 = np.asarray([e['C0'] for e in E1], dtype=np.float64).reshape(-1, 3)
    c1 = np.asarray([e['C1'] for e in E1], dtype=np.float64).reshape(-1, 3)
    ch, von = {}, {}
    for j in spaet:                                         # Stuecke der Pfostenkante im Zwischenstand
        a, b = (np.asarray(edges[j][k], dtype=np.float64) for k in ('C0', 'C1'))
        n = float(np.linalg.norm(b - a))
        u = (b - a) / max(n, 1e-12)
        da = np.ones(len(E1), dtype=bool)
        for c in (c0, c1):
            t = (c - a) @ u
            da &= (np.linalg.norm(c - a - t[:, None] * u, axis=1) < 2e-3) & (t > -1e-2) & (t < n + 1e-2)
        js = np.flatnonzero(da).tolist()
        if sum(math.dist(E1[i]['C0'], E1[i]['C1']) for i in js) < 0.3 * n:
            return None, dict(info, fail='Kante nicht mehr da')
        for i in js:
            ch[i], von[i] = chosen[j], j
    T2, i2 = round_edges(T1, E1, ch, False, stumpf)
    if T2 is None:
        return None, i2
    eff = dict(info.get('eff') or {})
    for i, x in (i2.get('eff') or {}).items():
        eff[von[i]] = min(float(x), eff.get(von[i], float(x)))
    _zurueck(dict(eff=eff), edges, her)
    return T2, dict(info, eff=eff, limited=bool(info['limited'] or i2['limited']), rmin=min(info['rmin'], i2['rmin']))
