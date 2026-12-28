# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Magischer Pinsel: aus einem Strich den Rand des Details darunter finden (Auge, Emblem, Schnalle, Schnuersenkel).

Gerechnet wird nur in einem Ausschnitt des vollen Netzes rund um den Strich. Raender sind Falten, Rillen und Kanten in mehreren Groessen (hart = schmal,
weich = breit) und, falls vorhanden, Farbgrenzen. Ein kleinster Schnitt mit "Innendruck" liefert ineinander liegende Moeglichkeiten von klein nach gross;
vorgeschlagen wird die, deren Rand rundum am besten belegt ist."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import sparse as sp
from scipy.sparse import csgraph as cg
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

from . import seams

NODES = 14000                 # so viele Knoten hat der Ausschnitt hoechstens; feinere Netze werden erst zusammengefasst, dann am Rand genau gerechnet
LOW = 0.03                    # Kosten je mm auf einem deutlichen Rand (1 = mitten auf der Flaeche)
EDGES = ('auto', 'hard', 'soft')


class Patch:
    """Ausschnitt des Netzes: Punkte P, Dreiecke T, ix = Nummern im ganzen Netz"""
    def __init__(self, V, F, at, R, rgb=None, only=None):
        """at = Punkte des Strichs (n, 3), R = Halbmesser des Ausschnitts, only = bool je Dreieck: nur dieses Teil"""
        lo, hi = at.min(0) - R, at.max(0) + R
        near = ((V >= lo) & (V <= hi)).all(1)
        f = near[F].all(1)
        if only is not None:
            f &= only
        fi = np.flatnonzero(f)
        ix = np.unique(F[fi])
        d = cKDTree(at).query(V[ix], workers=-1)[0]
        keep = np.zeros(len(V), bool)
        keep[ix[d <= R]] = True
        fi = fi[keep[F[fi]].all(1)]
        new = np.full(len(V), -1, np.int64)
        ix = np.unique(F[fi])
        new[ix] = np.arange(len(ix))
        T = new[F[fi]]
        n = len(ix)
        g = sp.coo_matrix((np.ones(2 * len(T), np.int8), (np.r_[T[:, 0], T[:, 1]], np.r_[T[:, 1], T[:, 2]])), shape=(n, n))
        cc = cg.connected_components(g, directed=False)[1]
        hit = np.unique(cc[cKDTree(V[ix]).query(at)[1]])          # nur die Haut, auf der gemalt wurde
        ok = np.isin(cc, hit)
        fi = fi[ok[T[:, 0]]]
        new = np.full(len(V), -1, np.int64)
        self.ix = ix = ix[ok]
        new[ix] = np.arange(len(ix))
        self.fi, self.T, self.P, self.new = fi, new[F[fi]], V[ix], new
        self.R, self.n = R, len(ix)
        A = self.P[self.T]
        self.fn = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        self.ar = 0.5 * np.linalg.norm(self.fn, axis=1)
        self.va = np.bincount(self.T.ravel(), weights=np.repeat(self.ar / 3, 3), minlength=self.n)
        self._edges()
        d = cKDTree(at).query(self.P[self.T].mean(1), workers=-1)[0]
        self.tri = float(np.median(self.ar[np.argsort(d)[:60]]))      # Dreiecksgroesse unter dem Pinsel
        self.rgb = None if rgb is None else rgb[fi]
        self.cache = {}

    def _edges(self):
        T, n, m = self.T, self.n, len(self.T)
        e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        e.sort(axis=1)
        k = e[:, 0] * n + e[:, 1]
        o = np.argsort(k, kind='stable')
        k = k[o]
        two = np.flatnonzero(k[1:] == k[:-1])
        self.E = E = e[o[two]]
        C = self.P[T].mean(1)
        self.dl = np.linalg.norm(C[o[two] % m] - C[o[two + 1] % m], axis=1)      # Laenge der Trennlinie quer zur Kante
        self.el = np.linalg.norm(self.P[E[:, 0]] - self.P[E[:, 1]], axis=1) + 1e-12
        one = np.ones(len(k), bool)
        one[two] = one[two + 1] = False
        self.rim = np.zeros(n, bool)                              # Rand des Ausschnitts
        self.rim[e[o[one]].ravel()] = True
        self.step = float(np.median(self.el))
        a, b = o[two] % m, o[two + 1] % m
        N = self.fn / np.maximum(2.0 * self.ar, 1e-30)[:, None]
        s = np.linalg.norm(np.cross(N[a], N[b]), axis=1)
        w = np.arctan2(s, np.einsum('ij,ij->i', N[a], N[b])) * np.sign(np.einsum('ij,ij->i', C[b] - C[a], N[a]))
        self.bend = 0.25 * np.bincount(E.ravel(), weights=np.repeat(w * self.el, 2), minlength=n)      # Knick (+ = Falte) je Punkt: haengt nicht an der Dreiecksgroesse
        c = self.dl / self.el
        self.L = sp.csr_matrix((np.r_[-c, -c], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
        self.Ld = np.bincount(E.ravel(), weights=np.repeat(c, 2), minlength=n)

    def spread(self, X, s):
        """Menge X je Punkt ueber die Breite s mm verteilen -> Dichte je mm2 (loest (M + s2/2 L) u = X)"""
        t = 0.5 * s * s
        M = np.maximum(self.va, 1e-9 * self.va.max())
        A = (self.L * t + sp.diags(M + t * self.Ld)).tocsr()
        D = 1.0 / A.diagonal()
        X = X if X.ndim == 2 else X[:, None]
        out = np.zeros_like(X, dtype=float)
        for k in range(X.shape[1]):                               # Verfahren der konjugierten Gradienten, auf 1 Promille genau
            x = D * X[:, k]
            r = X[:, k] - A @ x
            z = D * r
            q, rz, stop = z.copy(), float(r @ z), 1e-5 * float((X[:, k] * D) @ X[:, k]) + 1e-30
            for _ in range(300):
                if rz <= stop:
                    break
                Aq = A @ q
                g = rz / max(float(q @ Aq), 1e-300)
                x += g * q
                r -= g * Aq
                z = D * r
                new = float(r @ z)
                q = z + (new / rz) * q
                rz = new
            out[:, k] = x
        return out

    # ------------------------------------------------------------------ Raender
    def valleys(self, S):
        """Rinne (+) oder Grat (-) der Breite s je Punkt, fuer jedes s in S; 0 = eben oder gleichmaessig rund"""
        todo = sorted({q for s in S for q in (s, 3.0 * s)} - set(self.cache))
        with ThreadPoolExecutor(6) as ex:
            for s, u in zip(todo, ex.map(lambda s: self.spread(self.bend, s)[:, 0], todo)):
                self.cache[s] = u
        return [(s * (self.cache[s] - self.cache[3.0 * s])).astype(np.float32) for s in S]

    def stain(self, s):
        """Farbgrenze je Punkt, 0 bis 1"""
        if self.rgb is None:
            return np.zeros(self.n, np.float32)
        X = seams.lab(self.rgb)
        X[:, 0] *= 0.6
        w = np.repeat(self.ar + 1e-12, 3)
        at = self.T.ravel()
        X = self.spread(np.stack([np.bincount(at, weights=w * np.repeat(X[:, j], 3), minlength=self.n) for j in range(3)], 1) / 3.0, s)
        E = self.E
        d = ((X[E[:, 0]] - X[E[:, 1]]) ** 2).sum(1) / self.el ** 2
        g = np.sqrt(2.0 * np.bincount(E.ravel(), weights=np.repeat(d, 2), minlength=self.n) / np.maximum(np.bincount(E.ravel(), minlength=self.n), 1)) * s * 2.5
        return np.clip((g - 6.0) / 14.0, 0.0, 1.0).astype(np.float32)

    def edges(self, r, kind='auto', gain=1.0, plain=False):
        """Wie deutlich ist hier ein Rand? 0 bis 1 je Punkt. r = Pinselhalbmesser: gibt die Groessen vor, in denen gesucht wird; gain: Empfindlichkeit;
        plain: nur die Form"""
        a = 1.5 * self.step
        fine, wide = max(a, 0.05 * r), max(2.0 * a, 0.16 * r)
        S = {'hard': (fine,), 'soft': (wide, 1.8 * wide), 'auto': (fine, (fine * wide) ** 0.5, wide)}[kind]
        out = np.zeros(self.n, np.float32)
        H = self.valleys(S)
        for h in H:
            t = max(NOISE * float(np.average(np.abs(h), weights=self.va)), WEAK) / gain      # unruhige Haut: nur was sich deutlich abhebt
            x = np.maximum(h, -RIDGE * h) / t
            np.maximum(out, x * x / (1.0 + x * x), out)
        self.form, self.wide, self.h = out, wide, H[-1]
        if self.rgb is not None and not plain:
            if not hasattr(self, 'hue'):
                self.hue = self.stain(max(0.6 * self.step, 0.06 * r))      # Farben springen von Dreieck zu Dreieck: kaum glaetten
            out = 1.0 - (1.0 - out) * (1.0 - HUE * self.hue)
        return out


NOISE, WEAK, RIDGE, HUE = 2.0, 0.02, 0.55, 0.8
STEP = 1.08                   # so viel mehr Flaeche hat die naechste Moeglichkeit mindestens
SURE = 0.55                   # so gut muss die Form allein einen Rand belegen, damit sie gegen die Farbe gilt
GAINS = (1.0, 2.5, 6.0)       # findet sich kein klarer Rand, wird empfindlicher gesucht


class Net:
    """Knotennetz fuer die kleinsten Schnitte: Punkte des Ausschnitts, bei sehr feinen Netzen zu Haeufchen zusammengefasst"""
    def __init__(self, p, e, most=NODES):
        self.p = p
        if p.n <= most:
            self.lb, self.n = np.arange(p.n), p.n
        else:
            q = p.step * (p.n / most) ** 0.5 * 1.1
            k = np.floor((p.P - p.P.min(0)) / q).astype(np.int64)
            k = (k[:, 0] * 73856093) ^ (k[:, 1] * 19349663) ^ (k[:, 2] * 83492791)
            j = k[p.E[:, 0]] == k[p.E[:, 1]]
            g = sp.coo_matrix((np.ones(int(j.sum()), np.int8), (p.E[j, 0], p.E[j, 1])), shape=(p.n, p.n))
            self.n, self.lb = cg.connected_components(g, directed=False)
        a, b = self.lb[p.E[:, 0]], self.lb[p.E[:, 1]]
        k = a != b
        a, b = np.minimum(a, b)[k], np.maximum(a, b)[k]
        c = LOW + (1.0 - LOW) * (1.0 - 0.5 * (e[p.E[k, 0]] + e[p.E[k, 1]])) ** 2
        u, inv = np.unique(a * self.n + b, return_inverse=True)
        self.a, self.b = u // self.n, u % self.n
        self.w = np.bincount(inv, weights=p.dl[k] * c)
        self.l = np.bincount(inv, weights=p.dl[k])
        self.e = np.bincount(inv, weights=p.dl[k] * np.maximum(e[p.E[k, 0]], e[p.E[k, 1]])) / np.maximum(self.l, 1e-12)
        self.base = min(0.85, float((self.l * self.e).sum() / max(float(self.l.sum()), 1e-12)))      # so gut ist hier auch eine beliebige Linie belegt
        self.va = np.bincount(self.lb, weights=p.va, minlength=self.n)
        self.rim = np.bincount(self.lb, weights=p.rim, minlength=self.n) > 0

    def cut(self, src, snk, mu):
        """Kleinster Schnitt zwischen src und snk mit Innendruck mu (1/mm; negativ: Aussendruck) -> bool je Knoten"""
        ix = np.where(src, 0, np.where(snk, 1, -1)).astype(np.int64)
        fr = np.flatnonzero(ix < 0)
        ix[fr] = np.arange(len(fr)) + 2
        p, q = ix[self.a], ix[self.b]
        k = p != q
        unit = 1000.0 / max(float(self.w.mean()), 1e-12)
        A, B, C = np.r_[p[k], q[k]], np.r_[q[k], p[k]], np.r_[self.w[k], self.w[k]]
        if mu and len(fr):
            t = np.zeros(len(fr), np.int64)
            A = np.r_[A, t if mu > 0 else ix[fr], ix[fr] if mu > 0 else t + 1]
            B = np.r_[B, ix[fr] if mu > 0 else t + 1, t if mu > 0 else ix[fr]]
            C = np.r_[C, abs(mu) * self.va[fr], np.zeros(len(fr))]
        g = sp.coo_matrix((np.minimum(np.rint(C * unit), 2 ** 28).astype(np.int64), (A, B)), shape=(len(fr) + 2,) * 2).tocsr()
        g.data = np.minimum(g.data, 2 ** 30).astype(np.int32)
        res = g - cg.maximum_flow(g, 0, 1, method='dinic').flow
        res.data[res.data <= 0] = 0
        res.eliminate_zeros()
        on = np.zeros(len(fr) + 2, bool)
        on[cg.breadth_first_order(res, 0, directed=True, return_predecessors=False)] = True
        return on[ix]

    def rate(self, m):
        """-> (Randlaenge, wie gut der Rand belegt ist 0..1, Flaeche, Anteil des Randes am Rand des Ausschnitts)"""
        c = m[self.a] != m[self.b]
        ln = float(self.l[c].sum())
        on = float((self.l[c] * self.e[c]).sum() / max(ln, 1e-12))
        return ln, max(0.0, (on - self.base) / (1.0 - self.base)), float(self.va[m].sum()), float((m & self.rim).sum()) / max(1.0, float(self.rim.sum()))


class Find:
    """Alle Moeglichkeiten zu einem Strich, von klein nach gross: self.sets = [(bool je Punkt des Ausschnitts, Beleg, Flaeche)], self.best = Nummer"""
    def __init__(self, V, F, at, r, rgb=None, out=(), kind='auto', only=None, grow=7.0, like=None, less=False, plain=False, patches=None):
        """at = Punkte des Strichs, r = Pinselhalbmesser, out = Punkte, die nicht dazugehoeren, like = bool je Punkt des Netzes: so sah die Auswahl
        vorher aus, das Ergebnis soll ihr aehnlich sein (less: ohne das Weggenommene, sonst: mindestens das), plain: nur nach der Form"""
        at, out = np.asarray(at, float).reshape(-1, 3), np.asarray(out, float).reshape(-1, 3)
        self.r, self.at, self.out, self.kind, self.like, self.less, self.plain = r, at, out, kind, like, less, plain
        more_args, patches = (out, kind, only, grow, like, less), {} if patches is None else patches      # beide Suchen teilen sich die Ausschnitte
        if like is not None and like.any():                       # der Ausschnitt fasst die bisherige Auswahl
            grow = max(grow, 1.3 * float(cKDTree(at).query(V[like])[0].max()) / r + 2.0)
        most = 0.5 * float(np.ptp(V, axis=0).max())
        keep, best = ('p', 'net', 'raw', 'best', 'e', 'more', 'value'), None
        for turn in range(3):
            R = min(grow * r, most)
            if R not in patches:
                patches[R] = Patch(V, F, at, R, rgb, only)
            self.p = p = patches[R]
            more = False
            for i, gain in enumerate(GAINS):
                self._look(gain)
                self.value -= 0.06 * i + 0.05 * turn
                more |= self.more
                if best is None or self.value > best['value']:
                    best = {k: getattr(self, k) for k in keep}
                if self.value > 0.62:
                    break
            if not more or best['value'] > 0.8 or p.n > 90000 or grow * r > most:
                break
            grow *= 2.2                                           # der bessere Rand laeuft aus dem Ausschnitt hinaus: groesser suchen
        self.__dict__.update(best)
        lb = self.net.lb
        self.sets = [(m[lb], on, ar) for m, on, ar, _w in self.raw]
        self.by = [self] * len(self.sets)                         # wer die Moeglichkeit gefunden hat: mit Farben oder nur nach der Form
        if not plain and self.p.rgb is not None and float(self.p.hue.max()) > 0.1:
            self._shape(Find(V, F, at, r, rgb, *more_args, plain=True, patches=patches))
        if not plain:
            self._apart()

    def _apart(self):
        """Kleiner und Groesser sollen sichtbar etwas aendern: Moeglichkeiten mit fast gleicher Flaeche fallen weg, die gewaehlte bleibt"""
        keep = [self.best]
        for way in (range(self.best + 1, len(self.sets)), range(self.best - 1, -1, -1)):
            last = self.sets[self.best][2]
            for i in way:
                a = self.sets[i][2]
                if max(a, last) > STEP * min(a, last):
                    keep.append(i)
                    last = a
        keep.sort()
        self.sets, self.by, self.best = [self.sets[i] for i in keep], [self.by[i] for i in keep], keep.index(self.best)

    def _shape(self, f):
        """Farben helfen nur: f hat allein nach der Form gesucht. Laeuft eine Farbgrenze quer durch ein Stueck, das die Form klar umrandet (Fleck,
        verrutschte Textur), gilt die Form; was die Farbe fand, bleibt als kleinere oder groessere Moeglichkeit erhalten"""
        ix = np.union1d(self.p.ix, f.p.ix)                        # die Ausschnitte koennen verschieden gross sein
        va = np.zeros(len(ix))
        for q in (self, f):
            i = np.searchsorted(ix, q.p.ix)
            va[i] = np.maximum(va[i], q.p.va)

        def wide(q, m):
            x = np.zeros(len(ix), bool)
            x[np.searchsorted(ix, q.p.ix)] = m
            return x
        A, B = [wide(self, m) for m, _on, _ar in self.sets], [wide(f, m) for m, _on, _ar in f.sets]
        a, b = self.sets[self.best], f.sets[f.best]
        lead = f.value > self.value
        if self.like is None:
            lead = False
            X = []
            for q, m in ((self, a[0]), (f, b[0])):
                E = q.p.E
                c = m[E[:, 0]] != m[E[:, 1]]
                X.append((0.5 * (q.p.P[E[c, 0]] + q.p.P[E[c, 1]]), q.p.dl[c]))
            if len(X[0][0]) and len(X[1][0]) and f.value > SURE:
                over = float(va[A[self.best] & ~B[f.best]].sum()) / max(a[2], 1e-9)
                on = cKDTree(X[1][0]).query(X[0][0])[0] < max(0.15 * self.r, 2.0 * self.p.step)      # Randstuecke der Farb-Auswahl, die auch die Form kennt
                part = float(X[0][1][on].sum() / max(float(X[0][1].sum()), 1e-12))
                lead = a[2] < 0.85 * b[2] and over < 0.1 and (part > 0.12 or self.value < f.value + 0.1)
        L, G, pick = [q + (self,) for q in self.sets], list(A), self.best
        for k, q in enumerate(f.sets):
            i = next((i for i, g in enumerate(G) if float(va[B[k] ^ g].sum()) < 0.08 * max(q[2], L[i][2])), None)
            if i is None:
                i = len(L)
                L.append(q + (f,))
                G.append(B[k])
            if lead and k == f.best:
                pick = i
        order = sorted(range(len(L)), key=lambda i: L[i][2])
        self.sets, self.by, self.best = [L[i][:3] for i in order], [L[i][3] for i in order], order.index(pick)

    def _look(self, gain):
        self.e = self.p.edges(self.r, self.kind, gain, self.plain)
        self.net = net = Net(self.p, self.e)
        self.src = src = self._spot(self.at, 0.3 * self.r)
        self.snk = net.rim & ~src
        if len(self.out):
            self.snk |= self._spot(self.out, 0.3 * self.r) & ~src
        x = net.rim.copy()                                        # Knoten neben dem Rand des Ausschnitts
        x[net.a[net.rim[net.b]]] = True
        x[net.b[net.rim[net.a]]] = True
        self.brim = x
        self._search()

    def _spot(self, at, r):
        """Knoten dicht an den gemalten Punkten"""
        d = cKDTree(at).query(self.p.P, workers=-1)[0]
        near = d < max(r, 1.3 * self.p.step)
        near[cKDTree(self.p.P).query(at)[1]] = True
        m = np.zeros(self.net.n, bool)
        m[self.net.lb[near]] = True
        return m

    def _parts(self, m):
        """Zusammenhaengende Stuecke von m -> Nummer je Knoten"""
        n = self.net
        k = m[n.a] & m[n.b]
        return cg.connected_components(sp.coo_matrix((np.ones(int(k.sum()), np.int8), (n.a[k], n.b[k])), shape=(n.n, n.n)), directed=False)[1]

    def _own(self, m):
        """Nur die Stuecke von m, auf denen gemalt wurde"""
        cc = self._parts(m)
        return m & np.isin(cc, np.unique(cc[self.src]))

    def _basins(self):
        """Flaeche unter dem Pinsel bis zum naechsten Rand, fuer verschiedene Schwellen: findet auch Ringe (Rahmen, Schnalle), deren Inneres nicht dazugehoert"""
        n, p = self.net, self.p
        cnt = np.maximum(np.bincount(n.lb, minlength=n.n), 1)
        e = np.bincount(n.lb, weights=self.e, minlength=n.n) / cnt
        form = np.bincount(n.lb, weights=p.form, minlength=n.n) / cnt
        h = np.bincount(n.lb, weights=p.h, minlength=n.n) / cnt
        C = np.stack([np.bincount(n.lb, weights=p.P[:, k], minlength=n.n) for k in range(3)], 1) / cnt[:, None]
        for lim in (0.6, 0.42, 0.28, 0.16):
            b = self._own((e < lim) | self.src) & ~self.snk
            if n.va[b].sum() > 0.6 * n.va.sum() or not b.any():
                continue
            cc = self._parts(~b)
            ar = np.bincount(cc, weights=n.va * ~b)
            rest = np.unique(cc[~b])
            far = rest[ar[rest] < 0.5 * ar.max()] if len(rest) > 1 else rest[:0]
            stay = ~b
            for c in far:                                         # Insel im Inneren: gehoert dazu, wenn sie aufgesetzt oder nur aufgemalt ist
                q = (cc == c) & ~b
                if self.snk[q].any():
                    continue
                core = q & (e < lim)
                if core.any() and ar[c] > 0.02 * n.va[b].sum():
                    line = q & (e >= lim)
                    if line.any() and form[line].mean() > 0.45:
                        L = cKDTree(C[line])
                        di, do = L.query(C[core])[0], L.query(C[b])[0]
                        w = 2.0 * p.wide
                        a, z = h[core][di < w], h[b][do < w]
                        if len(a) and len(z) and z.mean() < a.mean() - 0.004:
                            continue                              # der gemalte Teil ist der erhabene: das Innere ist eine Oeffnung
                b = b | q
            stay = ~b
            d = cKDTree(C[b]).query(C, workers=-1)[0]
            yield n.cut(b, self.snk | stay & (d > 3.0 * p.wide), 0.0)

    def _search(self):
        net, r = self.net, self.r
        top = float(net.va[~self.snk].sum())
        M, m = [], self.src
        for mu in (0.0,) + tuple(0.02 * 1.7 ** i / r for i in range(11)):
            m = net.cut(m, self.snk, mu)
            M.append((mu, m, float(net.va[m].sum())))
            if M[-1][2] > 0.8 * top:
                break
        def between(q):
            a, b = q
            if b[2] <= 1.25 * a[2]:
                return []
            mu = (a[0] * b[0]) ** 0.5 if a[0] else 0.4 * b[0]
            m = net.cut(a[1], self.snk | ~b[1], mu)
            return [(mu, m, float(net.va[m].sum()))]
        with ThreadPoolExecutor(8) as ex:
            rings = ex.submit(lambda: [self._own(m) for m in self._basins()])
            for _ in range(2):                                    # grosse Spruenge: dazwischen genauer nachsehen
                N = M[:1]
                for b, x in zip(M[1:], ex.map(between, zip(M, M[1:]))):
                    N += x + [b]
                M = N
            S = [self._own(m) for _mu, m, _a in M] + rings.result()
        R = []
        for y in S:
            ln, on, ar, _x = net.rate(y)
            R.append((y, on if ln else 0.0, ar, bool((y & self.brim).any())))
        R.sort(key=lambda q: q[2])
        out = []
        for q in R:                                               # fast dasselbe: das besser belegte behalten
            if out and (float(net.va[q[0] ^ out[-1][0]].sum()) < 0.08 * q[2]):
                if q[1] > out[-1][1]:
                    out[-1] = q
            else:
                out.append(q)
        self.raw = out
        need = max(0.5 * np.pi * r * r, 16.0 * self.p.tri)         # viel kleiner als der Pinsel oder nur ein paar Dreiecke: selten gemeint
        big = max(60.0 * r * r + 8.0 * r * float(np.linalg.norm(np.ptp(self.at, axis=0))), 4.0 * need)      # viel groesser ebenso
        v = [on - 0.12 * max(0.0, np.log2(need / max(ar, 1e-9))) - 0.06 * max(0.0, np.log2(max(ar, 1e-9) / big)) - (0.3 if w else 0.0) for _y, on, ar, w in out]
        if self.like is not None:                                 # der Nutzer bessert nach: nah an dem bleiben, was er schon hatte
            old = np.bincount(net.lb, weights=self.p.va * self.like[self.p.ix], minlength=net.n)
            a = max(float(old.sum()), 1e-9)
            for i, (y, _on, ar, _w) in enumerate(out):
                both = float(old[y].sum())
                v[i] += 0.8 * (both / max(a + ar - both, 1e-9) if self.less else both / a - 0.1 * max(0.0, np.log2(ar / a)))
        k = int(np.argmax(v))
        self.best = next(i for i in range(len(out)) if v[i] >= v[k] - (0.1 if self.like is None and out[i][2] < 0.5 * out[k][2] else 0.004))      # deutlich kleiner und fast so gut belegt: eher das
        self.value = v[self.best]
        self.more = any(w and on > self.value + 0.05 for _y, on, _ar, w in out)      # der bessere Rand laeuft aus dem Ausschnitt hinaus

    # ------------------------------------------------------------------ feine Linie
    def line(self, k=None):
        """Glatter Rand der Moeglichkeit k (sonst der besten) auf dem vollen Netz -> psi je Punkt des Ausschnitts, > 0 innen"""
        k = self.best if k is None else k
        return self.by[k]._line(self.sets[k][0])

    def ix(self, k=None):
        """Dazu die Nummern der Punkte des Ausschnitts im ganzen Netz"""
        return self.by[self.best if k is None else k].p.ix

    def _line(self, m):
        p = self.p
        q = p.step * (1.0 if self.net.n == p.n else 1.1 * (p.n / NODES) ** 0.5)
        src, snk = self._near(self.at, 0.3 * self.r), p.rim.copy()
        if len(self.out):
            snk |= self._near(self.out, 0.3 * self.r)
        snk &= ~src
        if self.net.n != p.n:                                     # Rand der Haeufchen auf dem feinen Netz nachrechnen
            d = self._off(m)
            fine = Net(p, self.e, p.n)
            m = fine.cut(src | m & (d > 2.5 * q), snk | ~m & (d > 2.5 * q), 0.0)
            q = p.step
        d = self._off(m)
        w = max(3.0 * q, min(0.08 * self.r, 6.0 * q))
        free = (d < w) & ~src & ~snk
        x = np.where(m, 1.0, -1.0)
        if not free.any():
            return x
        E = p.E
        c = (p.dl / p.el + 1e-3) * (LOW + (1.0 - 0.5 * (self.e[E[:, 0]] + self.e[E[:, 1]])) ** 2)
        a, b = E[:, 0], E[:, 1]
        L = sp.csr_matrix((np.r_[-c, -c], (np.r_[a, b], np.r_[b, a])), shape=(p.n, p.n)) + sp.diags(np.bincount(E.ravel(), weights=np.repeat(c, 2), minlength=p.n) + 1e-12)
        i, o = np.flatnonzero(free), np.flatnonzero(~free)
        x[i] = sla.splu(L[i][:, i].tocsc(), permc_spec='MMD_AT_PLUS_A', diag_pivot_thresh=0.0, options=dict(SymmetricMode=True)).solve(-(L[i][:, o] @ x[o]))
        x[(x == 0.0)] = 1e-9
        for sign in (1.0, -1.0):                                  # abgerissene Kruemel gehoeren zur anderen Seite
            on = x * sign > 0
            j = on[a] & on[b]
            cc = cg.connected_components(sp.coo_matrix((np.ones(int(j.sum()), np.int8), (a[j], b[j])), shape=(p.n, p.n)), directed=False)[1]
            ar = np.bincount(cc, weights=p.va * on)
            bad = on & (ar[cc] < 0.02 * float(p.va[m].sum())) & ~np.isin(cc, np.unique(cc[p.rim]))
            x[bad] = -sign * np.maximum(np.abs(x[bad]), 1e-3)
        return x

    def _near(self, at, r):
        d = cKDTree(at).query(self.p.P, workers=-1)[0] < max(r, 1.3 * self.p.step)
        d[cKDTree(self.p.P).query(at)[1]] = True
        return d

    def _off(self, m):
        """Abstand je Punkt zur Grenze von m"""
        p = self.p
        c = m[p.E[:, 0]] != m[p.E[:, 1]]
        if not c.any():
            return np.full(p.n, np.inf)
        return cKDTree(0.5 * (p.P[p.E[c, 0]] + p.P[p.E[c, 1]])).query(p.P, workers=-1)[0]
