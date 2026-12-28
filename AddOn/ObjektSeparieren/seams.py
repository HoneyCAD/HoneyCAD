# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Naehte finden: Ein Koerperteil endet dort, wo eine Falte oder Stoffkante es ganz umlaeuft (Minima-Regel, Hoffman und
Richards). Verfahren nach Au, Zheng, Chen, Xu, Tai "Mesh Segmentation with Concavity-Aware Fields" (2012), hier mit eigener Auswahl:
1. Hohlheit je Punkt in zwei Massstaeben (wie tief liegt der Punkt unter seiner geglaetteten Umgebung).
2. Von jeder Spitze (und verteilten Punkten) fliesst ein Strom ueber die Oberflaeche zum Rumpf; Falten leiten schlecht. Die Linien gleicher
   Spannung sammeln sich in den Falten. Wo ihre gewichtete Laenge im Verhaeltnis zum Teil am kleinsten ist, liegt eine Naht.
3. Jede Naht wird mit einem kleinsten Schnitt (Min-Cut) genau in die Falte gezogen.
4. Bevorzugt wird das GANZE Glied: der aeusserste gute Schnitt, bevor ein zweites Glied dazukommt.
5. Rinde, Fell, Schuppen: dort liegt ueberall eine Rille, eine Rille allein beweist nichts. Dann zaehlt zusaetzlich der Knick im Grossen -
   laeuft das Glied weich in den Koerper, wird die Naht schlechter bewertet.
6. Hat das Modell Farben, hilft eine Farbgrenze (Rocksaum, Aermel) dort, wo die Falte flach ist. Die Form fuehrt, die Farbe hilft nur: Texturen
   haben oft Fehler, darum lohnt sich ein Umweg um einen Fleck nie (HUE)."""
import numpy as np
from scipy import sparse as sp
from scipy.sparse import csgraph as cg
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

NODES = 45000
SEEDS = 26                    # verteilte Punkte zusaetzlich zu den Spitzen
FLOOR = 0.04                  # so billig ist ein Schnitt mitten in einer tiefen Falte
SMIN, SMAX = 0.0015, 0.5      # Anteil an der Oberflaeche
ROUGH = 0.75, 0.65            # mittlere Kosten der ganzen Oberflaeche: ab hier beginnt "rau", ab hier zaehlt der Knick voll
HUE = 0.26                    # Farbgrenze: ein Schnitt darauf kostet noch 64 % - der halbe Weg um einen Farbfleck herum ist damit nie billiger als gerade hindurch
STAIN = 6.0, 14.0             # Farbabstand (Lab, Helligkeit nur halb): darunter Schattierung, ab der Summe eine deutliche Grenze
SOFT = 1.5                    # so viel schlechter wird die Naht einer rauen Figur ganz ohne Knick


def cost(h):
    return np.maximum(FLOOR, 1.0 - h) ** 1.5


class Coarse:
    """Grobe Oberflaeche (hoechstens rund 100 000 Knoten) mit gewichteten Kanten - damit wird gesucht, auch in Hilfsprozessen"""
    KEEP = ('nn', 'a', 'b', 'w', 'l', 'na', 'P', 'tot', 'sink', 'pe', 'pa', 'pb', 'nq', 'rough')

    def state(self):
        return {k: getattr(self, k) for k in self.KEEP}

    @classmethod
    def load(cls, d):
        s = cls()
        for k in cls.KEEP:
            setattr(s, k, d[k])
        s._wire()
        s._factor()
        return s

    def _wire(self):
        self.nl = np.linalg.norm(self.P[self.a] - self.P[self.b], axis=1)
        self.gr = sp.csr_matrix((np.r_[self.nl, self.nl], (np.r_[self.a, self.b], np.r_[self.b, self.a])), shape=(self.nn, self.nn))
        self.tree = cKDTree(self.P)

    def only(self, keep, search=True):
        """Nur die Knoten keep (bool): die Figur ohne ihren Sockel. full = ihre Nummern in der ganzen Figur"""
        s, ix, e = Coarse(), np.cumsum(keep) - 1, keep[self.a] & keep[self.b]
        s.nn, s.full, s.rough = int(keep.sum()), np.flatnonzero(keep), self.rough
        s.a, s.b, s.w, s.l = ix[self.a[e]], ix[self.b[e]], self.w[e], self.l[e]
        s.na, s.P, s.nq = self.na[keep], self.P[keep], self.nq[keep]
        s.tot, s.tall = float(s.na.sum()), self.tall or float(np.ptp(self.P, axis=0).max())
        rim = keep[self.a] != keep[self.b]
        s.ground = np.zeros(s.nn, bool)                           # hier steht sie auf dem Sockel
        s.ground[ix[np.where(keep[self.a[rim]], self.a[rim], self.b[rim])]] = True
        s._wire()
        s.prepare(self.grid.only(keep[self.cn]), search)
        return s

    # ------------------------------------------------------------------ Feld
    ground = tall = None

    def prepare(self, grid, search=True):
        """Strom fliesst zum Rumpf: alle Punkte nahe am dicksten Punkt der Figur"""
        self.grid = grid
        k = grid.ijk[np.argmax(grid.E[grid.G])]
        center, radius = k * grid.h + grid.o, float(grid.E.max())
        self.cn = self.tree.query(grid.pos(np.arange(grid.n)), workers=-1)[1]     # naechster Oberflaechenknoten je Wuerfel
        self.ce = grid.E[grid.G]
        self.pe = np.minimum(self.ce[grid.p6], self.ce[grid.q6])
        self.pa, self.pb = self.cn[grid.p6], self.cn[grid.q6]
        sink = np.flatnonzero(np.linalg.norm(self.P - center, axis=1) < 1.25 * radius)
        if len(sink) < 5:
            sink = self.tree.query(center, k=min(60, self.nn))[1]
        self.sink = np.zeros(self.nn, bool)
        self.sink[sink] = True
        if search:
            self._factor()

    def _factor(self):
        L = sp.coo_matrix((np.r_[self.w, self.w], (np.r_[self.a, self.b], np.r_[self.b, self.a])), shape=(self.nn, self.nn)).tocsr()
        d = np.asarray(L.sum(1)).ravel()
        self.fr = np.flatnonzero(~self.sink)
        self.ix = np.full(self.nn, -1, np.int64)
        self.ix[self.fr] = np.arange(len(self.fr))
        M = (sp.diags(d + 1e-9 * d.mean()) - L).tocsr()[self.fr][:, self.fr].tocsc()
        self.lu = sla.splu(M, permc_spec='MMD_AT_PLUS_A', diag_pivot_thresh=0.0, options=dict(SymmetricMode=True))

    def seeds(self, tips, n=SEEDS):
        """Startpunkte: Spitzen, dazu gleichmaessig verteilte Punkte"""
        s = [int(q) for q in np.atleast_1d(self.tree.query(tips)[1])] if len(tips) else []
        s = list(dict.fromkeys(q for q in s if not self.sink[q]))
        k = len(s)
        d = cg.dijkstra(self.gr, directed=False, indices=np.r_[s, np.flatnonzero(self.sink)[:1]].astype(int), min_only=True)
        d[~np.isfinite(d)] = -1
        for _ in range(n):
            q = int(np.argmax(np.where(self.sink, -1, d)))
            if d[q] <= 0:
                break
            s.append(q)
            d = np.minimum(d, cg.dijkstra(self.gr, directed=False, indices=q, limit=float(d[q])))
        return s, k

    def field(self, seed):
        r = np.zeros(len(self.fr))
        r[self.ix[seed]] = 1.0
        x = np.zeros(self.nn)
        x[self.fr] = self.lu.solve(r)
        return x

    def profile(self, x):
        """Naht hinter jedem Punkt der Reihenfolge: -> (Reihenfolge, gewichtete Laenge, Laenge, Flaeche)"""
        od = np.argsort(-x, kind='stable')
        rk = np.empty(self.nn, np.int64)
        rk[od] = np.arange(self.nn)
        lo, hi = np.minimum(rk[self.a], rk[self.b]), np.maximum(rk[self.a], rk[self.b])
        f = lambda w: np.cumsum(np.bincount(lo, weights=w, minlength=self.nn) - np.bincount(hi, weights=w, minlength=self.nn))  # noqa: E731
        return od, f(self.w), f(self.l), np.cumsum(self.na[od])

    def rate(self, m):
        """Bereich (bool je Knoten) -> (Guete, Anteil Naht ausserhalb von Falten, Laenge mm, Flaechenanteil); kleine Guete = gute Naht"""
        c = m[self.a] != m[self.b]
        cw, cl, ar = float(self.w[c].sum()), float(self.l[c].sum()), float(self.na[m].sum())
        return cw / np.sqrt(max(min(ar, self.tot - ar), 1e-9)), cw / max(cl, 1e-9), cl / 1.27, ar / self.tot

    def fold(self, m, n=160):
        """Knick im Grossen, 0 = laeuft weich weiter, 1 = ringsum deutliche Kehle: Winkel zwischen den gemittelten Flaechen beiderseits der Naht"""
        c = np.flatnonzero(m[self.a] != m[self.b])
        s = 0.35 * float(self.l[c].sum()) / 1.27 / (2 * np.pi)
        rim = np.unique(np.r_[self.a[c], self.b[c]])
        rim = rim[np.linspace(0, len(rim) - 1, min(n, len(rim))).astype(int)]
        d = cg.dijkstra(self.gr, directed=False, indices=rim, limit=2.0 * s)
        out = []
        for e in d:
            k = np.isfinite(e) & (e > 0.4 * s)
            A, B = np.flatnonzero(k & m), np.flatnonzero(k & ~m)
            if len(A) < 3 or len(B) < 3:
                continue
            u, v = self.na[A] @ self.nq[A], self.na[B] @ self.nq[B]
            u, v = u / max(np.linalg.norm(u), 1e-20), v / max(np.linalg.norm(v), 1e-20)
            w = np.degrees(np.arccos(np.clip(u @ v, -1, 1)))
            way = np.average(self.P[B], axis=0, weights=self.na[B] + 1e-12) - np.average(self.P[A], axis=0, weights=self.na[A] + 1e-12)
            out.append(min(w / 40.0, 1.0) if way @ (u - v) > 0 else 0.0)
        return float(np.mean(out)) if out else 1.0

    def snap(self, m, reach=0.45, must=None):
        """Naht in die Falte ziehen: kleinster Schnitt in einem Streifen um die Naht. m = bool je Knoten -> bool je Knoten"""
        c = np.flatnonzero(m[self.a] != m[self.b])
        if not len(c):
            return m
        ln = float(self.l[c].sum()) / 1.27
        rim = np.unique(np.r_[self.a[c], self.b[c]])
        r = reach * max(ln / (2 * np.pi), 2 * self.nl.mean())
        d = cg.dijkstra(self.gr, directed=False, indices=rim, min_only=True, limit=r)
        return self._mincut(m, np.isfinite(d), self.a, self.b, self.w, self.sink if must is None else None)

    @staticmethod
    def _mincut(m, band, a, b, w, sink=None):
        n = len(m)
        if not (m & ~band).any():                                 # Streifen verschluckt das Teil: Kern behalten
            return m
        e = np.flatnonzero((band[a] | band[b]))
        ix = np.full(n, -1, np.int64)
        nod = np.flatnonzero(band)
        ix[nod] = np.arange(len(nod)) + 2                         # 0 = Quelle (Teil), 1 = Senke (Rest)
        ix[~band] = np.where(m[~band], 0, 1)
        if sink is not None:
            ix[sink] = 1
        p, q = ix[a[e]], ix[b[e]]
        k = p != q
        cap = np.maximum(1, np.rint(w[e][k] / max(w[e].mean(), 1e-12) * 1000)).astype(np.int64)
        g = sp.coo_matrix((np.r_[cap, cap], (np.r_[p[k], q[k]], np.r_[q[k], p[k]])), shape=(len(nod) + 2,) * 2).tocsr()
        g.data = np.minimum(g.data, 2 ** 30).astype(np.int32)
        f = cg.maximum_flow(g, 0, 1, method='dinic').flow
        res = g - f
        res.data[res.data <= 0] = 0
        res.eliminate_zeros()
        reach = cg.breadth_first_order(res, 0, directed=True, return_predecessors=False)
        on = np.zeros(len(nod) + 2, bool)
        on[reach] = True
        return on[ix]

    def thick(self, m):
        """Groesster Innenkreis der Schnittstelle in mm (Radius): duenner Stoff hat fast keinen"""
        c = m[self.pa] != m[self.pb]
        return float(self.pe[c].max()) if c.any() else 0.0

    def section(self, m):
        """Querschnitt der Schnittstelle in mm²"""
        return float((m[self.pa] != m[self.pb]).sum()) * self.grid.h ** 2 / 1.5

    def across(self, m):
        """Flaechenvektor der Schnittstelle in mm²: zeigt aus dem Bereich heraus"""
        g = self.grid
        c = np.flatnonzero(m[self.pa] != m[self.pb])
        e = (g.ijk[g.q6[c]] - g.ijk[g.p6[c]]) * np.where(m[self.pa[c]], 1.0, -1.0)[:, None]
        return e.sum(0) * g.h ** 2

    def stands(self, m):
        """Grundplatte, Stein, Wolke: ein niedriges Stueck, auf dem die ganze Figur steht - es bleibt an den Fuessen und gibt beim Drucken Halt"""
        if self.ground is not None:
            return False
        z, flat = self.P[:, 2], self.bottom()
        lo, h = float(z.min()), float(np.ptp(z))
        return float(self.na[m & flat].sum()) > 0.05 * float(self.na[m].sum()) and self.floor(m) > 0.9 and float(np.quantile(z[m], 0.98)) < lo + BASE * h

    def bottom(self):
        """Knoten der Standflaeche: eben und ganz unten, ohne Sockel die Stellen, an denen die Figur auf ihm steht"""
        z = self.P[:, 2]
        return self.ground if self.ground is not None else (z < z.min() + 0.01 * np.ptp(z)) & (self.nq[:, 2] < -0.8)

    def floor(self, m):
        """Anteil der Standflaeche, der zu diesem Bereich gehoert"""
        flat = self.bottom()
        return float(self.na[m & flat].sum()) / max(float(self.na[flat].sum()), 1e-12)

    def rims(self, m):
        """Nahtschleifen eines Bereichs, ohne ganz kleine: ([(Mitte, Radius)], Laenge aller zusammen)"""
        c = np.flatnonzero(m[self.a] != m[self.b])
        if len(c) < 6:
            return [], 0.0
        X = (self.P[self.a[c]] + self.P[self.b[c]]) / 2
        p = cKDTree(X).query_pairs(4 * float(np.median(self.nl)), output_type='ndarray')
        _n, lb = cg.connected_components(sp.coo_matrix((np.ones(len(p), np.int8), (p[:, 0], p[:, 1])), shape=(len(c),) * 2), directed=False)
        w = np.bincount(lb, weights=self.l[c]) / 1.27
        return [(X[lb == k].mean(0), w[k] / (2 * np.pi)) for k in np.flatnonzero(w > 0.3 * w.max())], float(w.sum())

    def held(self, m, q=0.0):
        """0 = haengt an einer Stelle. 1 = wie ein Henkel an zwei weit entfernten Stellen (Stab in beiden Haenden); zwei Beine nebeneinander oder
        ein Arm, dessen Hand am Koerper anliegt, zaehlen nicht. 2 = kurzes Stueck zwischen mehreren Naehten (Manschette mitten im Bein)"""
        L, ln = self.rims(m)
        if not L:
            return 0
        if any(np.linalg.norm(x - y) > HELD * max(a, b) for j, (x, a) in enumerate(L) for y, b in L[:j]):
            return 1
        far = float(self.na[m].sum()) * 4 * np.pi / ln ** 2
        return 2 if q > 0.35 and (len(L) > 2 or len(L) == 2 and far < CUFF) else 0

    def onward(self, m, near, far, inward=False):
        """Naechste gute Naht ausserhalb (oder innerhalb) der Naht von m; near, far = Abstand in Nahtradien. -> bool je Knoten oder None"""
        c = np.flatnonzero(m[self.a] != m[self.b])
        r = float(self.l[c].sum()) / 1.27 / (2 * np.pi)
        rim = np.unique(np.r_[self.a[c], self.b[c]])
        d = cg.dijkstra(self.gr, directed=False, indices=rim, min_only=True, limit=far * r)
        x = ~m if inward else m
        src, snk = x | (d < near * r), ~x & ~np.isfinite(d)
        if float(self.na[snk].sum()) < 0.5 * SMIN * self.tot:
            return None
        y = self.solid(self._mincut(src, ~src & ~snk, self.a, self.b, self.w))
        return ~y if inward else y

    def _comps(self, x):
        k = x[self.a] & x[self.b]
        nc, cc = cg.connected_components(sp.coo_matrix((np.ones(int(k.sum()), np.int8), (self.a[k], self.b[k])), shape=(self.nn, self.nn)), directed=False)
        return cc, np.bincount(cc, weights=self.na * x, minlength=nc)

    def solid(self, m):
        """Beide Seiten der Naht je ein Stueck: Inseln weg, Loecher zu"""
        for flip in (False, True):
            x = ~m if flip else m
            cc, ar = self._comps(x)
            x = x & (cc == int(np.argmax(ar)))
            m = ~x if flip else x
        return m

    def single(self, m):
        """Bereich mit mehreren Nahtschleifen in einzelne Naehte zerlegen. -> [bool je Knoten], jeweils die kleinere Seite"""
        cc, ar = self._comps(~m)
        out = []
        for i in np.argsort(-ar)[:8]:
            if ar[i] < SMIN * self.tot:
                break
            c = cc == i
            out.append(c if ar[i] <= 0.5 * self.tot else ~c)
        return out


class Skin(Coarse):
    """Oberflaeche eines geschlossenen Koerpers mit Falten"""

    def __init__(self, V, F, stop=None, rgb=None):
        """rgb = Farbe je Dreieck (n, 3), 0 bis 1, oder None"""
        self.V, self.F = V, F
        nv, nf = len(V), len(F)
        A = V[F]
        fn = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        self.ar = np.linalg.norm(fn, axis=1) * 0.5
        C = A.mean(1)
        self.va = np.bincount(F.ravel(), weights=np.repeat(self.ar / 3, 3), minlength=nv)
        self.size = float(np.ptp(V, axis=0).max())
        e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        e.sort(axis=1)
        k = e[:, 0].astype(np.int64) * nv + e[:, 1]
        o = np.argsort(k, kind='stable')
        k = k[o]
        i = np.flatnonzero(k[1:] == k[:-1])
        self.E = e[o[i]]                                          # Kanten mit zwei Nachbarn
        self.fa, self.fb = o[i] % nf, o[i + 1] % nf
        self.dl = np.linalg.norm(C[self.fa] - C[self.fb], axis=1)
        E = self.E
        self.W = sp.csr_matrix((np.ones(2 * len(E), np.float32), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(nv, nv))
        self.deg = np.maximum(np.asarray(self.W.sum(1)).ravel(), 1).astype(np.float32)
        self.el = float(np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1).mean())
        vn = np.stack([np.bincount(F.ravel(), weights=np.repeat(fn[:, j], 3), minlength=nv) for j in range(3)], 1)
        self.vn = vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-30)
        self.fold_ = self.H = self._hollow(stop)                  # fold_: nur die Form
        self.tint = None                                          # Farbe je Punkt (Lab), leicht geglaettet
        self.hue = None if rgb is None else self._stain(np.asarray(rgb, np.float32))
        if self.hue is not None:
            self.H = 1.0 - (1.0 - self.H) * (1.0 - HUE * self.hue)
        self._nodes()

    def smooth(self, X, s, most=60):
        n = min(most, max(1, int(round(2 * (s / self.el) ** 2))))
        X = X.astype(np.float32)
        d = 0.5 / self.deg
        d = d if X.ndim == 1 else d[:, None]
        for _ in range(n):
            X = 0.5 * X + d * (self.W @ X)
        return X

    def _hollow(self, stop):
        """0 = eben oder erhaben, 1 = tief in einer Falte"""
        V = (self.V - self.V.mean(0)).astype(np.float32)
        out = np.zeros(len(V), np.float32)
        for f in (0.004, 0.012):
            if stop is not None and stop():
                raise InterruptedError()
            s = max(f * self.size, self.el)
            N = self.smooth(self.vn, 0.35 * s)
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-20)
            h = np.einsum('ij,ij->i', self.smooth(V, s) - V, N) / s
            np.maximum(out, np.clip(h * 6.0, 0.0, 1.0), out)
        return out

    def _stain(self, rgb):
        """Farbgrenze je Punkt: 0 = einfarbig oder nur schattiert, 1 = deutliche Grenze. Sie muss im Kleinen scharf und im Grossen noch da sein:
        Flecken, Poren und duenne Linien zaehlen nicht. None: das Modell ist praktisch einfarbig"""
        X = lab(rgb)
        X[:, 0] *= 0.5                                            # Licht und Schatten sind oft mit aufgemalt
        if float(np.average(np.abs(X - np.average(X, axis=0, weights=self.ar + 1e-12)).sum(1), weights=self.ar + 1e-12)) < 1.0:
            return None
        nv = len(self.V)
        at = self.F.ravel()
        w = np.repeat(self.ar + 1e-12, 3)
        X = np.stack([np.bincount(at, weights=w * np.repeat(X[:, j], 3), minlength=nv) for j in range(3)], 1) / np.maximum(np.bincount(at, weights=w, minlength=nv), 1e-30)[:, None]
        E = self.E
        el = np.linalg.norm(self.V[E[:, 0]] - self.V[E[:, 1]], axis=1) + 1e-12
        n = np.maximum(np.bincount(E.ravel(), minlength=nv), 1)
        out = None
        for f, most in ((0.004, 60), (0.012, 200)):
            s = max(f * self.size, self.el)
            X = self.smooth(X, s, most)
            self.tint = X if self.tint is None else self.tint
            d = (((X[E[:, 0]] - X[E[:, 1]]) / el[:, None]) ** 2).sum(1)
            g = np.sqrt(2.0 * np.bincount(E.ravel(), weights=np.repeat(d, 2), minlength=nv) / n) * s * 2.5      # Hoehe der Stufe, die so steil waere
            c = np.clip((g - STAIN[0]) / STAIN[1], 0.0, 1.0).astype(np.float32)
            out = c if out is None else out * np.minimum(1.0, 1.5 * c)
        return out

    def _nodes(self):
        """Grobe Knoten (hoechstens rund 100 000) mit Kantenlaenge und gewichteter Laenge zwischen ihnen"""
        V, E, nv = self.V, self.E, len(self.V)
        if nv > 1.6 * NODES:
            s = np.sqrt(self.ar.sum() / NODES)
            c = np.floor((V - V.min(0)) / s).astype(np.int64)
            key = ((c[:, 0] * 2000003 + c[:, 1]) * 2000003 + c[:, 2]) * 2 + (self.H > 0.3)     # Falten bekommen eigene Knoten
            m = key[E[:, 0]] == key[E[:, 1]]
            self.nn, self.lb = cg.connected_components(sp.coo_matrix((np.ones(int(m.sum()), np.int8), (E[m, 0], E[m, 1])), shape=(nv, nv)), directed=False)
        else:
            self.nn, self.lb = nv, np.arange(nv)
        lb, n = self.lb, self.nn
        w = self.dl * cost(np.maximum(self.H[E[:, 0]], self.H[E[:, 1]]))
        a, b = lb[E[:, 0]], lb[E[:, 1]]
        m = a != b
        a, b = np.minimum(a, b)[m].astype(np.int64), np.maximum(a, b)[m].astype(np.int64)
        u, inv = np.unique(a * n + b, return_inverse=True)
        self.a, self.b = u // n, u % n
        self.w = np.bincount(inv, weights=w[m])
        self.l = np.bincount(inv, weights=self.dl[m])
        self.na = np.bincount(lb, weights=self.va, minlength=n)
        self.P = np.stack([np.bincount(lb, weights=V[:, j] * (self.va + 1e-12), minlength=n) for j in range(3)], 1) / (self.na + 1e-12 * np.bincount(lb, minlength=n))[:, None]
        self.tot = float(self.na.sum())
        q = np.stack([np.bincount(lb, weights=self.vn[:, j] * self.va, minlength=n) for j in range(3)], 1)
        self.nq = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-20)
        ww, ll = (self.w, self.l) if self.hue is None else ((self.dl * cost(np.maximum(self.fold_[E[:, 0]], self.fold_[E[:, 1]])))[m], self.dl[m])      # rau ist nur die Form
        self.rough = float(np.clip((ROUGH[0] - ww.sum() / max(ll.sum(), 1e-9)) / (ROUGH[0] - ROUGH[1]), 0, 1))
        self._wire()


def lab(rgb):
    """sRGB (0 bis 1) -> CIE Lab: Abstaende darin entsprechen dem Auge"""
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    x = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]], np.float32) / np.array([0.9505, 1.0, 1.089], np.float32)
    t = np.where(x > 0.008856, np.cbrt(x), 7.787 * x + 16.0 / 116.0)
    return np.stack([116.0 * t[:, 1] - 16.0, 500.0 * (t[:, 0] - t[:, 1]), 200.0 * (t[:, 1] - t[:, 2])], 1).astype(np.float32)


class Part:
    """Vorschlag: Bereich der Oberflaeche mit einer guten Naht"""
    __slots__ = ('m', 'q', 'open', 'length', 'share', 'held', 'nr', 'level', 'seed', 'tip', 'center', 'r', 'core', 'was', 'stand', 'limb', 'bar', 'spare')

    def __init__(self, sk, m, seed=None, tip=False):
        self.m = m
        self.q, self.open, self.length, self.share = sk.rate(m)
        self.nr, self.level, self.seed, self.tip, self.was, self.stand, self.bar = 0, 0, seed, tip, None, False, None      # stand: Sockel samt Beinen, bar: Schritt, bleibt am Koerper (base.py)
        self.spare = False                                        # Reserve: nur zum Anklicken oder als Ersatz (complete)
        self.r = min(sk.thick(m), self.length / (2 * np.pi))      # an einer Kugel reicht die Schnittstelle bis zur Mitte: dicker als der Umfang erlaubt ist sie nie
        self.limb = self.share * sk.tot * 4 * np.pi / max(self.length, 1e-9) ** 2      # Oberflaeche im Verhaeltnis zur Schnittstelle: Hals 12, Kugelhaelfte 2
        self.held = sk.held(m, self.q)
        self.core = float(sk.na[m & sk.sink].sum()) > 0.5 * float(sk.na[sk.sink].sum())
        self.center = np.average(sk.P[m], axis=0, weights=sk.na[m] + 1e-12)

    @property
    def sure(self):
        """Trennt "Automatisch" das von sich aus? Deutliche Naht oder ein weit abstehendes Glied mit rundem, engem Hals ganz ohne Falte"""
        return self.level == 1 and (self.q <= AUTO or self.q <= SMOOTH and self.limb >= STICK and self.length < 1.25 * 2 * np.pi * self.r and not self.held)

    def turn(self, sk):
        """Andere Seite der Naht; noch einmal: wieder wie gefunden"""
        self.m, self.bar = ~self.m, None
        self.share = 1.0 - self.share
        self.core, self.was = (False, self.core) if self.was is None else (self.was, None)
        self.center = np.average(sk.P[self.m], axis=0, weights=sk.na[self.m] + 1e-12)


def _valleys(e, k):
    from .voxel import valleys
    return valleys(e, k)


# ---------------------------------------------------------------------- Aufgaben (einzeln, auch in Hilfsprozessen: farm.py)
def job_raw(sk, it):
    """Startpunkt -> [(Guete, Bereich, Startpunkt, Spitze?)]"""
    s, tip = it
    out = []
    od, cw, _cl, ar = sk.profile(sk.field(s))
    ok = np.flatnonzero((ar > SMIN * sk.tot) & (ar < (1 - SMIN) * sk.tot))
    if len(ok) < 50:
        return out
    j = ok[::max(1, len(ok) // 4000)]
    q = cw[j] / np.sqrt(np.minimum(ar[j], sk.tot - ar[j]))
    for v in _valleys(np.r_[q, 9e9], 1.10):
        if v < len(j) and q[v] < (3.6 if tip else 2.6):
            m = np.zeros(sk.nn, bool)
            m[od[:j[v] + 1]] = True
            for c in sk.single(m):                                # jede Naht fuer sich: das Stueck dazwischen ist spaeter ein eigenes Teil
                qc = sk.rate(c)[0]
                if qc < (3.8 if tip else 2.8):
                    out.append((qc, c, s, tip))
    return out


def job_snap(sk, it):
    """Grober Bereich -> Part mit der Naht in der Falte oder None"""
    m, s, tip = it
    m = sk.solid(sk.snap(m, must=False))
    if not m.any() or m.all():
        return None
    p = Part(sk, m, s, tip)
    return p if SMIN <= p.share <= SMAX and p.length > 0 else None


ONWARD = ((0.6, 2.4, False), (0.25, 1.2, False), (0.5, 2.0, True))


def job_on(sk, it):
    """Naechste Naht weiter aussen oder innen -> Part oder None"""
    m, s, tip, k = it
    m = sk.onward(m, *ONWARD[k])
    if m is None or not m.any() or m.all():
        return None
    if float(sk.na[m].sum()) > 0.5 * sk.tot:
        m = ~m
    n = Part(sk, m, s, tip)
    return n if n.share >= SMIN and n.length > 0 and n.q < 2.6 else None


def job_fold(sk, m):
    return sk.fold(m)


JOBS = dict(raw=job_raw, snap=job_snap, on=job_on, fold=job_fold)


def find(sk, tips, progress=None, stop=None, run=None):
    """Alle guten Naehte. -> [Part], noch ohne Stufen. run(Aufgabe, Liste, tick) verteilt die Arbeit (sonst der Reihe nach)"""
    tick = progress or (lambda f: None)

    def serial(job, items, tk):
        out = []
        for i, it in enumerate(items):
            if stop is not None and stop():
                raise InterruptedError()
            out.append(JOBS[job](sk, it))
            tk((i + 1) / len(items))
        return out
    run = run or serial
    seeds, nt = sk.seeds(tips)
    raw = [r for q in run('raw', [(s, i < nt) for i, s in enumerate(seeds)], lambda f: tick(0.45 * f)) for r in q]
    raw.sort(key=lambda r: r[0])
    first, extra = [], []
    for q, m, s, t in raw:                                        # fast Gleiches nur einmal genau rechnen
        a, ln = float(sk.na[m].sum()), sk.rate(m)[2]
        near = lambda L: [gap(a, b, ln, lb) < APART for b, x, _s, _t, lb in L if min(a, b) > 0.85 * max(a, b) and float(sk.na[m & x].sum()) > 0.92 * min(a, b)]  # noqa: E731, B023
        like = near(first)
        if not like:
            first.append((a, m, s, t, ln))
        elif not any(like) and not any(near(extra)):              # gleich gross, aber an anderer Stelle: nur als Reserve
            extra.append((a, m, s, t, ln))
    got = run('snap', [(m, s, t) for _a, m, s, t, _l in first + extra], lambda f: tick(0.45 + 0.3 * f))
    spare = [p for p in got[len(first):] if p is not None]
    out = unique(sk, [p for p in got[:len(first)] if p is not None], spare=spare)
    todo, done = [p for p in out if p.q < 2.0 and p.share > 0.01][:14], 0
    while todo and done < 3:                                      # von guten Naehten aus weiter nach aussen und innen (Hals -> Halskrause)
        got = run('on', [(p.m, p.seed, p.tip, k) for p in todo for k in range(len(ONWARD))], lambda f: tick(0.75 + 0.25 * (done + f) / 3))
        todo = []
        for n in sorted((g for g in got if g is not None), key=lambda p: p.q):
            if any(_same(sk, n, o) for o in out if o.q <= n.q + 0.02):
                continue
            out = [o for o in out if not _same(sk, n, o)] + [n]
            if n.q < 1.0 and len(todo) < 8:
                todo.append(n)
        done += 1
    if sk.rough > 0:
        few = [p for p in out if p.q < 1.8 and p.share > 0.002]
        for p, f in zip(few, run('fold', [p.m for p in few], lambda f: None)):
            p.q += SOFT * sk.rough * (1.0 - f)
    tick(1.0)
    out = better(sk, unique(sk, out, spare=spare))
    spare = [p for p in unique(sk, spare, spare=[]) if not any(_twice(sk, p, o) for o in out)]
    for p in spare:
        p.spare = True
    return out + spare


def better(sk, parts):
    """Zwei gute Naehte ineinander (beide Fluegel, unterer Fluegel) ergeben die Naht des Rests: ersetzt die schlechtere des oberen Fluegels.
    Neue Vorschlaege entstehen dabei nicht"""
    good = [p for p in parts if p.q < CLEAR and 0.01 < p.share < 0.5]
    for k, o in enumerate(parts):
        if not (CLEAR < o.q < 1.5 and o.share > 0.01):
            continue
        for j in good:
            for i in good:
                if j.share > o.share and abs(j.share - i.share - o.share) < 0.12 * o.share and _inside(sk, i, j) and _apart(sk, i, o) and _inside(sk, o, j):
                    n = Part(sk, j.m & ~i.m, o.seed, o.tip)
                    if n.q < parts[k].q - 0.2 and n.length <= 1.1 * o.length and _same(sk, n, o, 0.85):
                        parts[k] = n
    return parts


def _same(sk, a, b, same=0.90):
    s, t = min(a.share, b.share), max(a.share, b.share)
    return s > same * t and float(sk.na[a.m & b.m].sum()) / sk.tot > same * t


def _inside(sk, a, b, tol=0.92):
    """Liegt a in b?"""
    return a.share < b.share and float(sk.na[a.m & b.m].sum()) >= tol * a.share * sk.tot


def _apart(sk, a, b, tol=0.08):
    return float(sk.na[a.m & b.m].sum()) <= tol * min(a.share, b.share) * sk.tot


SLACK = 0.25                  # so viel schlechter darf die aeussere Naht sein, damit das ganze Glied gewinnt
HELD = 8.0                    # so viele Nahtradien liegen zwei Steckstellen auseinander: das Teil spannt sich wie ein Henkel
LIMB = 5.0                    # dasselbe Verhaeltnis fuer ein deutlich abstehendes Glied
CUFF = 3.1                    # dasselbe Verhaeltnis fuer ein Stueck zwischen zwei Naehten: darunter ist es kuerzer als etwa drei Durchmesser
BULGE = 1.8                   # Oberflaeche im Verhaeltnis zur Kreisscheibe mit derselben Naht: darunter ist es ein flacher Ring oder Buckel, kein Glied
SMALL = 0.03                  # Kleineres (Ohr, Tasche am Guertel) wird nicht von selbst getrennt
TWIN = 0.15                   # so viel schlechter darf die Naht am gleichen Glied auf der anderen Seite sein
WEAK = 0.015                  # Halbe Dicke der Schnittstelle im Verhaeltnis zur Figur: darunter (duenner Zopf) haelt kein Verbinder
BASE = 0.3                    # hoechstens so hoch (Anteil der Figur) ist eine Grundplatte
NEXT = 0.11                   # zwei Teile hintereinander nur, wenn das aeussere so viel eigene Oberflaeche mitbringt
LONG = 3.0                    # hoechstens so viel laenger ist die aeussere Naht (Handgelenk -> Schulter); mehr ist ein anderes Stueck (Kopf -> Umhang)
FAIR = 1.5                    # bis zu diesem Vielfachen gilt eine aeussere Naht nicht als laenger
THIN = 0.12                   # Dicke der Schnittstelle im Verhaeltnis zur Naht: darunter ist es duenner Stoff, nichts fuer die Automatik
TRUNK = 0.25                  # bis zu dieser Guete ist eine Naht deutlich genug, um daran Rumpf und Glied zu vertauschen
CLEAR = 0.4                   # bis zu dieser Guete gilt eine Naht als gut
FAINT = 0.75                  # ab hier ist eine Naht nur noch gerade so deutlich
OWN = 0.1                     # so scharf abgesetzt ist ein eigener Gegenstand an einem Glied
SMOOTH = 1.45                 # dasselbe fuer einen runden Hals ohne Falte, an dem mindestens so viel haengt:
STICK = 7.0                   # Kopf 12, Arme 7 bis 8; Beine, die breit in den Rumpf uebergehen, haben 3 bis 5
AUTO = 0.85                    # bis zu dieser Guete trennt "Automatisch" von sich aus


def choose(sk, parts, qmax=2.9):
    """Naehte auswaehlen, die sich nicht kreuzen. Stufe 1 = ganze Koerperteile (Kopf, Arm, Bein), Stufe 2 und 3 = Naehte darin (Hand, Ohr).
    Setzt level und nr. -> [Part], Stufe 1 zuerst, darin die deutlichsten zuerst"""
    for p in parts:                                               # jeder Aufruf beginnt mit den Naehten, wie sie gefunden wurden
        if getattr(p, 'was', None) is not None:
            p.turn(sk)
        p.was = None
    plate = [p for p in parts if sk.stands(p.m)]
    for p in parts:                                               # Taille ueber einer Grundplatte: das Teil sind die Beine mit der Platte, nicht der Rumpf
        if p.core and p.share > 0.35 and p.length < 1.5 * 2 * np.pi * p.r and any(_apart(sk, p, b) for b in plate):
            p.turn(sk)
    ok = sorted([p for p in parts if p.q <= qmax], key=lambda p: p.q)
    n = len(ok)
    I = np.zeros((n, n), bool)                                    # I[i, j]: i liegt in j
    X = np.zeros((n, n), bool)                                    # X[i, j]: i und j ohne Ueberschneidung
    for i in range(n):
        for j in range(n):
            if i != j:
                I[i, j] = _inside(sk, ok[i], ok[j])
                if i < j:
                    X[i, j] = X[j, i] = _apart(sk, ok[i], ok[j])
    sh = np.array([p.share for p in ok])
    q = np.array([p.q for p in ok])
    ln = np.array([p.length for p in ok])
    for p in parts:
        p.level = p.nr = 0
    base = np.array([sk.stands(p.m) for p in ok], bool)
    flat = np.array([p.share * sk.tot * 4 * np.pi < BULGE * max(p.length, 1e-9) ** 2 for p in ok], bool)      # Ring, Buckel, Stueck Maehne: kein Glied
    neck = np.array([p.length < 1.5 * 2 * np.pi * p.r for p in ok], bool)                                     # eine einfache Stelle, z. B. die Taille
    hals = np.array([p.q <= CLEAR + 0.2 and p.limb >= STICK and p.length < 1.15 * 2 * np.pi * p.r for p in ok], bool)      # runder, enger Hals
    lone = np.zeros(n, bool)
    comp = np.zeros(n, bool)                                      # mehrere Glieder auf einmal (beide Beine, Beine und Schweif)

    def like(i, j, near=0.8):
        return min(sh[i], sh[j]) > 0.85 * max(sh[i], sh[j]) and min(ln[i], ln[j]) > near * max(ln[i], ln[j])

    def far(i, j):
        return abs(np.log(sh[i] / sh[j])) + abs(np.log(ln[i] / ln[j]))
    for j in np.argsort(sh):
        many = own = False
        # Steckt ein Paar gleicher Glieder darin (Arme, Beine), ist es Rumpf oder Huefte und kein Kopf
        both = hals[j] and any(I[i, j] and I[k, j] and X[i, k] and like(i, k) and max(q[i], q[k]) <= AUTO and sh[i] + sh[k] > 0.3 * sh[j] for i in range(n) for k in range(i))
        for od, more in ((-sh, 1.3), (-sh, 0.5), (q, 1.3)):        # grosse zuerst: das ganze Bein, nicht nur der Fuss
            got, area = [], 0.0
            for i in np.argsort(od):
                if I[i, j] and not comp[i] and not (neck[j] and (flat[i] or base[i])) and q[i] <= max(AUTO, q[j] + more) and sh[i] >= 0.12 * sh[j] and all(X[i, k] for k in got):
                    got.append(i)
                    area += sh[i]
            # Kein Sammelstueck: enger Hals davor (Kopf mit zwei Zoepfen, Stab in zwei Haenden) oder viel bessere Naht (Beine mit Sockel unterm Rock)
            own |= len(got) >= 2 and (ln[j] < 0.5 * ln[got].sum() and (ln[j] < 1.3 * 2 * np.pi * ok[j].r or ok[j].held == 1) or q[j] <= min(0.1, q[got].min()) and q[j] < 0.35 * q[got].max())
            own |= len(got) >= 2 and q[j] < 0.5 * q[got].min() and any(X[j, k] and like(j, k, 0.6) and q[k] <= CLEAR for k in range(n))      # Fluegel aus Federgruppen
            own |= len(got) >= 2 and q[j] < 0.35 * q[got].min() and ln[j] < 1.8 * 2 * np.pi * ok[j].r      # Arm mit Schwert
            own |= hals[j] and not both                           # Kopf mit Feuerstrahl
            many |= len(got) >= 2 and area >= 0.55 * sh[j]
        comp[j] = many and not own
        # Nur eins von zwei gleichen Gliedern steckt darin (Fluegel mit Schwertarm, Hinterleib mit einem Fluegel): kein Teil fuer sich
        lone[j] = ok[j].held != 1 and not any(X[j, k] and like(j, k) and q[k] <= AUTO and sh[j] + sh[k] < 0.8 for k in range(n)) and any(
            I[i, j] and X[i, k] and X[j, k] and like(i, k, 0.45) and max(q[i], q[k]) <= min(CLEAR, q[j] + SLACK) and not base[i] and not base[k]
            and min(sh[i], sh[k]) >= 2 * SMALL and sh[i] < 0.8 * sh[j] and sh[i] * sk.tot * 4 * np.pi > LIMB * ln[i] ** 2
            and (q[j] > max(q[i], q[k]) + 0.03 or any(I[m, j] and X[m, i] and sh[m] > 0.6 * (sh[j] - sh[i]) and q[m] <= q[j] + 0.15 for m in range(n)))
            for i in range(n) for k in range(n))
    pick = []

    def worth(j, i):
        """Lohnt die aeussere Naht j statt i? Ein wenig schlechter darf sie sein, aber je laenger sie ist, desto weniger"""
        return q[j] <= q[i] + (SLACK + 0.25 * q[i]) / max(1.0, ln[j] / (FAIR * ln[i]))

    def fits(i):
        return all(X[i, k] or I[i, k] or I[k, i] for k in pick)
    bad = np.array([p.r < THIN * p.length / (2 * np.pi) or (p.core and p.q > 0.9) for p in ok], bool) | lone      # Stoff; Rumpf als "Teil"
    for j in range(n):                                            # quer durch den Rumpf, nicht am Hals und nicht wirklich deutlich: nur, wenn dort Glieder dranhaengen
        if ok[j].core and q[j] > 0.35 and ln[j] > 1.6 * 2 * np.pi * ok[j].r:
            own = [i for i in range(n) if I[i, j] and q[i] <= AUTO and sh[i] >= SMALL and not flat[i]]
            bad[j] |= not any(X[i, k] for i in own for k in own)
    for i in range(n):                                            # von der deutlichsten Naht aus nach aussen gehen
        if comp[i] or bad[i] or not fits(i) or any(k == i for k in pick):
            continue
        best = i
        for j in np.argsort(sh):
            if I[i, j] and not comp[j] and not bad[j] and worth(j, i) and fits(j) and j not in pick:
                if ln[j] <= LONG * ln[i] and not any(I[i, k] and I[k, j] for k in pick):      # nicht ueber eine bessere Naht hinweg
                    best = int(j)
        if any(abs(sh[best] - sh[k]) < 0.12 * sh[best] and (I[best, k] or I[k, best]) for k in pick):
            best = i
        # Weiter aussen, aber deutlich schlechter: das Glied endet schon an der inneren Naht (Fuss am Hosensaum, Arm an der Stoffkante)
        if not hals[best] and any(I[best, k] is np.False_ and I[k, best] and sh[k] >= 0.35 * sh[best] and not worth(best, k) for k in pick):
            continue
        if best not in pick:
            pick.append(best)
        if best != i and fits(i):
            pick.append(i)
    # Was auf dem Boden sitzt und selbst ein Glied traegt (Schweif), ist der Rumpf: dann gehoert die andere Seite der Naht ab (Kopf mit Halskrause)
    tall = sk.tall or float(np.ptp(sk.P, axis=0).max())
    past = np.zeros(n, bool)                                      # Rumpf mit schlechter Naht: verdeckt seine Glieder nicht
    for i in list(pick):
        if sh[i] > 0.15 and not ok[i].core and sh[i] * sk.tot * 4 * np.pi < LIMB * ln[i] ** 2 and sk.floor(ok[i].m) > (0.2 if q[i] > TRUNK else 0.9) and any(
                I[k, i] and sh[k] >= 0.05 and q[k] <= AUTO and ok[k].r >= WEAK * tall and sh[k] * sk.tot * 4 * np.pi > LIMB * ln[k] ** 2
                and sk.floor(ok[k].m) < 0.02 for k in pick):
            past[i] = q[i] > TRUNK
            if past[i] or sh[i] <= 0.3:
                continue
            ok[i].turn(sk)
            sh[i] = ok[i].share
            for k in range(n):
                if k != i:
                    I[i, k], I[k, i], X[i, k] = _inside(sk, ok[i], ok[k]), _inside(sk, ok[k], ok[i]), _apart(sk, ok[i], ok[k])
                    X[k, i] = X[i, k]
            flat[i] = sh[i] * sk.tot * 4 * np.pi < BULGE * ln[i] ** 2
    # Gleiche Glieder gleich behandeln: geht das eine Bein bis zum Rock, dann auch das andere und nicht nur der Stiefel
    for i in list(pick):
        for j in [j for j in pick if I[i, j]]:
            for k in [k for k in pick if X[i, k] and X[j, k] and like(i, k)]:
                if any(I[k, m] and like(j, m) for m in pick):
                    continue
                two = [m for m in range(n) if I[k, m] and X[j, m] and like(j, m) and not comp[m] and not bad[m] and q[m] <= min(AUTO, q[j] + TWIN) and fits(m)]
                if two:
                    pick.append(min(two, key=lambda m: q[m]))
    # Ein Glied passt nicht zu seinem Gegenstueck, dieselbe Stelle hat aber eine bessere Naht, die passt: nur der Fluegel, nicht Fluegel mit Kopf
    for p in list(pick):
        free = [t for t in pick if X[p, t] and not ok[t].core and not base[t]]      # Rumpf und Sockel sind kein Gegenstueck
        if ok[p].core or any(like(p, t) and all(far(t, p) <= far(t, k) for k in free if k != t and X[t, k]) for t in free):      # der Arm ist nicht das Gegenstueck des Beins
            continue
        two = [m for t in free if q[t] <= CLEAR and 0.6 < sh[t] / sh[p] < 1.66 for m in range(n)
               if m != p and (I[m, p] or I[p, m]) and like(m, t) and X[m, t] and q[m] < q[p] - 0.05 and q[m] <= max(q[t] + TWIN, q[p] - 0.2) and not bad[m] and
               all(X[m, k] or I[m, k] or I[k, m] for k in pick if k not in (p, m))]
        if two:
            m = min(two, key=lambda m: q[m])
            if m in pick:
                pick.remove(p)
            else:
                pick[pick.index(p)] = m
    lev = {}
    low = [past[i] or base[i] or sh[i] < SMALL or ok[i].r < WEAK * tall or ok[i].held or flat[i] for i in range(n)]      # steht zur Wahl, aber nicht von sich aus
    for i in sorted(pick, key=lambda i: -sh[i]):
        up = [k for k in pick if I[i, k] and (past[i] or not past[k]) and not (      # Umhang, halber Oberkoerper: verdeckt mit seiner schlechten Naht keinen Schild
            q[k] > AUTO and ok[k].limb < LIMB <= ok[i].limb and q[i] <= CLEAR + 0.2 and q[i] < q[k] - 0.3 and not low[i])]
        if not up:
            lev[i] = 2 if low[i] else 1
            continue
        k = min(up, key=lambda k: sh[k])                          # naechste Naht darueber
        main = min((k for k in up if lev[k] == 1), key=lambda k: sh[k], default=None)
        big = main is not None and sh[i] >= 0.12 and sh[main] - sh[i] >= NEXT and worth(i, main) and not low[i]      # zwei grosse Stuecke hintereinander: Kopf und Halskrause
        big |= main is not None and q[i] <= min(OWN, q[main] - 0.3) and sh[i] >= max(SMALL, 0.45 * sh[main]) and ok[i].limb >= LIMB and not low[i]      # eigener Gegenstand (Feuer im Maul)
        lev[i] = 1 if big else min(3, lev[k] + 1)
    # Nur eine zu schlechte Naht (ganzes Bein, weich angewachsen) liegt darueber, das gleiche Glied gegenueber wird aber getrennt: beide oder keins
    for i in pick:
        if lev[i] > 1 and not low[i] and q[i] <= AUTO and all(q[k] > AUTO or low[k] for k in pick if I[i, k]) and any(
                lev[k] == 1 and q[k] <= AUTO and X[i, k] and like(i, k) for k in pick):
            lev[i] = 1
    # Beide liegen unter so einer Naht (halber Rumpf mit beiden Beinen), sind selbst aber klar abgesetzt: beide
    for i in pick:
        if lev[i] > 1 and not low[i] and q[i] <= CLEAR and all(q[k] > AUTO for k in pick if I[i, k]) and any(
                X[i, k] and like(i, k) and not low[k] and q[k] <= CLEAR and all(q[m] > AUTO for m in pick if I[k, m]) for k in pick):
            lev[i] = 1
    # Ein Stiefel, eine Hand wird getrennt, das Gegenstueck ist nur um Haaresbreite zu klein dafuer
    for i in pick:
        if lev[i] > 1 and 0.75 * SMALL < sh[i] < SMALL and q[i] <= AUTO and ok[i].r >= WEAK * tall and not ok[i].held and not flat[i] and not base[i] and \
                all(q[k] > AUTO or low[k] for k in pick if I[i, k]) and any(lev[k] == 1 and q[k] <= AUTO and X[i, k] and like(i, k, 0.6) for k in pick):
            lev[i] = 1
    # Nur ein Arm ist gerade noch deutlich genug, der andere nicht mehr: beide oder keiner
    for i in pick:
        if lev[i] == 1 and FAINT < q[i] <= AUTO and not any(lev.get(k) == 1 and ok[k].q <= AUTO and X[i, k] and like(i, k, 0.6) for k in range(n)) and any(
                q[k] > AUTO and X[i, k] and like(i, k) and min(ok[i].r, ok[k].r) > 0.8 * max(ok[i].r, ok[k].r) and not flat[i] and not flat[k] for k in range(n)):
            lev[i] = 2
    out = [ok[i] for i in sorted(pick, key=lambda i: (lev[i], q[i]))]
    for i in pick:
        ok[i].level = lev[i]
    for i, p in enumerate(out):
        p.nr = i + 1
    return out


SPREAD = 60.0                 # so weit (Grad) duerfen die beiden Glieder eines Paars auseinander zeigen: Beine 14 bis 35, Fluegel weit darueber


def pairs(sk, parts, shown):
    """Nachbarglieder mit einer gemeinsamen Naht (beide Beine unter dem Rock): ein Teil mit einem Verbinder statt zwei. Nur wenn diese Naht
    mindestens so sauber ist wie die einzelnen und kaum etwas vom Rumpf mitkommt. -> [(Part, [einzelne Parts])]"""
    one = [p for p in shown if p.sure and not p.stand]

    def far(a, b):                                                # Unterschied in Groesse und Nahtlaenge
        return abs(np.log(a.share / b.share)) + abs(np.log(a.length / b.length))

    def twins(a, b):
        """Zwei gleiche Glieder: keins von beiden hat woanders ein aehnlicheres Gegenstueck (Fluegel und Fluegel, nicht Hals und Fluegel)"""
        d = far(a, b)
        return min(a.share, b.share) > 0.7 * max(a.share, b.share) and all(min(far(c, a), far(c, b)) >= d for c in one if c is not a and c is not b)

    def way(p):
        """Richtung, in die ein Glied von seiner Naht weg zeigt"""
        c = np.flatnonzero(p.m[sk.a] != p.m[sk.b])
        d = p.center - (sk.P[sk.a[c]] + sk.P[sk.b[c]]).mean(0) / 2
        return d / max(np.linalg.norm(d), 1e-12)
    out, used = [], set()
    cand = [(p, [o for o in one if _inside(sk, o, p)]) for p in parts if p.level != 1 and p.q <= AUTO and p.share < 0.6 and not p.spare]
    for c, mine in sorted(cand, key=lambda t: (t[0].share - sum(p.share for p in t[1]) > 0.12 * t[0].share, t[0].q)):      # nur die Beine geht vor Beine samt Rock
        # keins davon liegt in einem anderen (Kopf in der Halskrause ist kein Paar), alle uebrigen ganz ausserhalb
        if len(mine) != 2 or not twins(*mine):
            continue
        if any(id(p) in used for p in mine) or not all(_apart(sk, a, b) for a in mine for b in mine if a is not b):
            continue
        if not all(_apart(sk, p, c) for p in one if not any(p is k for k in mine)):
            continue
        if way(mine[0]) @ way(mine[1]) < np.cos(np.radians(SPREAD)):      # Fluegel stehen auseinander: einzeln lassen sie sich viel besser drucken
            continue
        rest = c.share - sum(p.share for p in mine)               # Huefte zwischen den Beinen: mehr davon nur bei klar besserer Naht
        most = 0.35 if c.q < min(p.q for p in mine) and not c.core else 0.12
        if rest <= most * c.share and c.q <= max(p.q for p in mine) + 0.05 and c.r >= 0.8 * max(p.r for p in mine):
            out.append((c, mine))
            used |= {id(p) for p in mine}
    return out


APART = 0.6                   # so viele Nahtradien liegen zwei Naehte auseinander, damit es zwei verschiedene sind (ueber dem Knie und am Rock)


def gap(a, b, la, lb):
    """Abstand zweier Naehte am selben Glied in Nahtradien: Flaeche des Streifens dazwischen durch seinen Umfang"""
    ln = max((la + lb) / 2, 1e-9)
    return abs(a - b) / ln / (ln / (2 * np.pi))


def _twice(sk, p, k):
    """Dieselbe Naht noch einmal: fast derselbe Bereich und dieselbe Stelle"""
    return _same(sk, p, k, 0.80) and gap(p.share * sk.tot, k.share * sk.tot, p.length, k.length) < APART


def unique(sk, parts, same=0.80, spare=None):
    """Fast gleiche Bereiche nur einmal, die schaerfere Naht bleibt. spare: Liste fuer die weggelassenen Naehte, die an einer anderen Stelle sitzen -
    das ganze Bein faellt sonst weg, nur weil die Naht ueber dem Knie einen Hauch schaerfer ist (complete)"""
    keep = []
    for p in sorted(parts, key=lambda p: p.q):
        like = [k for k in keep if _same(sk, p, k, same)]
        if not like:
            keep.append(p)
        elif spare is not None and not any(_twice(sk, p, k) for k in like):
            spare.append(p)
    return keep


def complete(sk, parts, spare):
    """Auswaehlen und danach Glieder an ihr Gegenstueck angleichen: Reicht das rechte Bein bis zum Rock, das linke aber nur bis ueber das Knie, liegt die
    fehlende Naht meist in der Reserve. Es wird nur verlaengert, nie gekuerzt, und alle uebrigen Teile muessen bleiben. -> (Naehte, ausgewaehlte)"""
    far = lambda a, b: abs(np.log(a.share / b.share)) + abs(np.log(a.length / b.length))  # noqa: E731
    parts, spare = list(parts), list(spare)
    shown = choose(sk, parts)
    seen = set()
    while spare:
        one = [p for p in shown if p.sure and not p.core and p.was is None]
        two = []
        for p in one:
            for s in spare:
                if (id(p), id(s)) in seen or s.core or s.q > min(AUTO, p.q + SLACK + 0.25 * p.q) or s.r < THIN * s.length / (2 * np.pi) or not _inside(sk, p, s):
                    continue
                free = [t for t in one if t is not p and _apart(sk, s, t)]
                t = min(free, key=lambda t: far(s, t), default=None)
                if t is not None and t.share > p.share and min(s.share, t.share) > 0.85 * max(s.share, t.share) and min(s.length, t.length) > 0.6 * max(s.length, t.length) \
                        and far(s, t) < far(p, t) - 0.2:
                    two.append((far(s, t), p, s))
        if not two:
            break
        _f, p, s = min(two, key=lambda c: c[0])
        seen.add((id(p), id(s)))
        new = choose(sk, [s if x is p else x for x in parts])
        if s.sure and all(x.sure for x in one if x is not p):
            parts = [s if x is p else x for x in parts]
            spare = [p if x is s else x for x in spare]
            shown, s.spare, p.spare, p.level, p.nr = new, False, True, 0, 0
        else:
            shown = choose(sk, parts)
            s.level = s.nr = 0
    return parts + spare, shown
