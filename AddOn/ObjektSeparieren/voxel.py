# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Wuerfelgitter: Das Modell wird mit kleinen Wuerfeln gefuellt (rund 400 000). Daraus kommen der dickste Punkt (Rumpf),
die Spitzen (Ohr, Pfote, Hand), die Wandstaerke fuer den Verbinder und die Pruefung, ob sich ein Teil herausziehen laesst.
Nur numpy und scipy."""
import numpy as np
from scipy import ndimage as ndi

from hc import bigmesh

CELLS = 400000                # Wuerfel im Koerper
VMIN = 0.0012                 # kleinste Spitze, Anteil am Volumen
DIRS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1), (0, 1, -1),
        (1, 1, 1), (1, 1, -1), (1, -1, 1), (1, -1, -1)]


def volume(V, F):
    A = V[F]
    return float(np.einsum('ij,ij->i', A[:, 0], np.cross(A[:, 1], A[:, 2])).sum() / 6.0)


def fill(V, F, h, pad=2, block=400000):
    """Windungszahl je Wuerfel (Strahlen entlang z). -> (W int32, Mitte des Wuerfels 0)"""
    lo = V.min(0) - (pad + 0.37) * h
    n = np.ceil((V.max(0) - lo) / h).astype(int) + pad + 1
    return _fill(V, F, h, lo, n, block), lo + 0.5 * h


def fill_on(V, F, h, o, n, block=400000):
    """Wie fill, aber auf einem vorgegebenen Gitter: o = Mitte des Wuerfels 0, n = Groesse. -> (W, o)"""
    return _fill(V, F, h, np.asarray(o) - 0.5 * h, np.asarray(n, int), block), np.asarray(o)


def _fill(V, F, h, lo, n, block):
    P = (V - lo) / h - 0.5 + np.array([1.3e-4, 2.1e-4, 0.0])      # winzig versetzt: kein Strahl trifft genau eine Kante
    x, y, z = P[:, 0][F], P[:, 1][F], P[:, 2][F]
    i0, i1 = np.ceil(x.min(1)).astype(np.int64), np.floor(x.max(1)).astype(np.int64)
    j0, j1 = np.ceil(y.min(1)).astype(np.int64), np.floor(y.max(1)).astype(np.int64)
    D = np.zeros(n[0] * n[1] * (n[2] + 1))
    idx = np.flatnonzero((i1 >= i0) & (j1 >= j0))
    nj = (j1 - j0 + 1)[idx]
    cnt = (i1 - i0 + 1)[idx] * nj
    cs = np.r_[0, np.cumsum(cnt)]
    a = 0
    while a < len(idx):                                           # grosse Dreiecke einzeln, viele kleine zusammen
        b = max(a + 1, int(np.searchsorted(cs, cs[a] + 4 * block, 'right')) - 1)
        s, c = idx[a:b], cnt[a:b]
        t = np.repeat(s, c)
        k = np.arange(len(t)) - np.repeat(np.cumsum(c) - c, c)
        w = np.repeat(nj[a:b], c)
        a = b
        ii, jj = i0[t] + k // w, j0[t] + k % w
        X, Y = x[t], y[t]
        d = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
        e0 = (X[:, 1] - ii) * (Y[:, 2] - jj) - (X[:, 2] - ii) * (Y[:, 1] - jj)
        e1 = (X[:, 2] - ii) * (Y[:, 0] - jj) - (X[:, 0] - ii) * (Y[:, 2] - jj)
        e2 = d - e0 - e1
        s_ = np.sign(d)
        ok = (d != 0) & (e0 * s_ >= 0) & (e1 * s_ >= 0) & (e2 * s_ >= 0)
        Z = z[t[ok]]
        zz = (e0[ok] * Z[:, 0] + e1[ok] * Z[:, 1] + e2[ok] * Z[:, 2]) / d[ok]
        kk = np.clip(np.ceil(zz).astype(np.int64), 0, n[2])
        D += np.bincount((ii[ok] * n[1] + jj[ok]) * (n[2] + 1) + kk, weights=-s_[ok], minlength=len(D))
    W = np.cumsum(D.reshape(n[0], n[1], n[2] + 1), 2)[:, :, :-1]
    return np.rint(W).astype(np.int32)


def _shift(d):
    return (slice(0, -d or None), slice(d, None)) if d >= 0 else (slice(-d, None), slice(0, d))


class Grid:
    """Wuerfelgitter eines geschlossenen Koerpers"""

    def __init__(self, V, F, cells=CELLS):
        vol = max(abs(volume(V, F)), 1e-9)
        ext = np.ptp(V, axis=0)
        h = (vol / cells) ** (1 / 3.0)
        h = max(h, float(np.prod(ext + 1e-9) / 4e7) ** (1 / 3.0), float(ext.max()) / 700.0)
        W, self.o = fill(V, F, h)
        self.h = float(h)
        self.deep = int(W.max())                                  # > 1: Huellen stecken ineinander
        self.E = ndi.distance_transform_edt(W > 0) * self.h       # Abstand zur Oberflaeche in mm (auf halbe Wuerfel genau)
        self._link(W > 0)

    def _link(self, G):
        self.G = G
        self.n = int(G.sum())
        if self.n < 50:
            raise ValueError('Das Modell ist zu dünn oder nicht geschlossen.')
        self.num = np.full(G.shape, -1, np.int32)
        self.num[G] = np.arange(self.n, dtype=np.int32)
        self.ijk = np.argwhere(G)
        P, Q, L = [], [], []
        for k, d in enumerate(DIRS):
            a, b = zip(*[_shift(x) for x in d])
            A, B = self.num[a], self.num[b]
            m = (A >= 0) & (B >= 0)
            P.append(A[m])
            Q.append(B[m])
            L.append(np.full(len(P[-1]), np.sqrt(sum(x * x for x in d)), np.float32))
            if k == 2:
                self.p6, self.q6 = np.concatenate(P), np.concatenate(Q)      # Nachbarn ueber eine Flaeche
        self.P, self.Q, self.L = np.concatenate(P), np.concatenate(Q), np.concatenate(L)
        self._near = None

    def only(self, keep):
        """Nur die Wuerfel keep (bool je Koerperwuerfel): die Figur ohne ihren Sockel"""
        g = Grid.__new__(Grid)
        g.o, g.h, g.deep = self.o, self.h, self.deep
        G = np.zeros(self.G.shape, bool)
        G[tuple(self.ijk[keep].T)] = True
        g.E = np.where(G, self.E, 0.0)
        g._link(G)
        return g

    def scaled(self, z):
        """Dasselbe Gitter in anderer Groesse (nur was der Verbinder braucht)"""
        if z == 1.0:
            return self
        g = Grid.__new__(Grid)
        g.G, g.o, g.h = self.G, self.o * z, self.h * z
        return g

    def cropped(self, lo):
        """Dasselbe Gitter, beginnend beim Wuerfel lo"""
        g = Grid.__new__(Grid)
        g.G, g.o, g.h = None, self.o + np.asarray(lo) * self.h, self.h
        return g

    def window(self, a, b):
        """Ausschnitt der Wuerfel a bis b (nur was Details brauchen)"""
        g, s = Grid.__new__(Grid), tuple(slice(i, j) for i, j in zip(a, b))
        g.G, g.E, g.o, g.h = self.G[s], self.E[s], self.o + np.asarray(a) * self.h, self.h
        return g

    def pos(self, c):
        return self.ijk[c] * self.h + self.o

    def near(self):
        """Index des naechsten Koerperwuerfels fuer jeden Gitterplatz"""
        if self._near is None:
            self._near = ndi.distance_transform_edt(~self.G, return_distances=False, return_indices=True).astype(np.int16)
        return self._near

    def cell_at(self, X):
        """Wuerfel zu Punkten (n, 3); ausserhalb der naechste"""
        I = np.clip(np.rint((np.atleast_2d(X) - self.o) / self.h).astype(np.int64), 0, np.array(self.G.shape) - 1)
        c = self.num[I[:, 0], I[:, 1], I[:, 2]]
        out = np.flatnonzero(c < 0)
        if len(out):
            N, J = self.near(), I[out]
            K = N[:, J[:, 0], J[:, 1], J[:, 2]]
            c[out] = self.num[K[0], K[1], K[2]]
        return c

    def cell_of_faces(self, V, F, block=500000):
        """Wuerfel knapp unter jedem Dreieck"""
        out = np.empty(len(F), np.int32)
        for a in range(0, len(F), block):
            A = V[F[a:a + block]]
            n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
            out[a:a + block] = self.cell_at(A.mean(1) - n * 0.6 * self.h)
        return out

    def dist(self, src, limit=np.inf):
        """Weg durch den Koerper von jedem Wuerfel zum Wuerfel src (haelt das Fenster nicht auf)"""
        return bigmesh.Ways(self.n, self.P, self.Q, self.L).near(src, limit)

    def sample(self, arr, X, outside=0.0):
        """arr (Gitterform) an Punkten X (.., 3), dazwischen gemittelt"""
        q = (X - self.o) / self.h
        return ndi.map_coordinates(arr, np.moveaxis(q, -1, 0), order=1, mode='constant', cval=outside)


def valleys(e, k=1.12):
    """Taeler einer Kurve: Stellen, vor und nach denen der Wert um den Faktor k steigt"""
    out, down, cur, ci, top = [], True, np.inf, -1, 0.0
    for j, v in enumerate(e):
        if down:
            if v < cur:
                cur, ci = v, j
            elif v > k * cur:
                out.append(ci)
                down, top = False, v
        elif v > top:
            top = v
        elif v < top / k:
            down, cur, ci = True, v, j
    return out


def tips(g, w=2.0):
    """Spitzen der Figur (Ohr, Pfote, Hand): Enden der Wege vom dicksten Punkt aus. -> Punkte (n, 3)"""
    D = g.dist(int(np.argmax(g.E[g.G])))
    D[~np.isfinite(D)] = 0.0
    band = (D / w).astype(np.int64)
    m = band[g.P] == band[g.Q]
    nn, lb = bigmesh.comps(g.n, g.P[m], g.Q[m])
    nb = np.zeros(nn, np.int64)
    nb[lb] = band
    vol = np.bincount(lb, minlength=nn).tolist()
    far = np.full(nn, -1, np.int64)
    o = np.argsort(D, kind='stable')
    far[lb[o]] = o                                                # fernster Wuerfel je Stueck
    m = ~m
    a, b = lb[g.P[m]].astype(np.int64), lb[g.Q[m]].astype(np.int64)
    e = np.unique(np.minimum(a, b) * nn + np.maximum(a, b))
    e = np.stack([e // nn, e % nn], 1)
    hi = np.where(nb[e[:, 0]] > nb[e[:, 1]], e[:, 0], e[:, 1])
    lo = e[:, 0] + e[:, 1] - hi
    up = [[] for _ in range(nn)]
    for a, b in zip(lo.tolist(), hi.tolist()):
        up[a].append(b)
    uf, tip, big, out = list(range(nn)), far.tolist(), set(), []
    vmin = VMIN * g.n

    def find(a):
        while uf[a] != a:
            uf[a] = uf[uf[a]]
            a = uf[a]
        return a
    for v in np.argsort(-nb, kind='stable').tolist():             # von aussen nach innen zusammenfuehren
        for q in up[v]:
            r, s = find(v), find(q)
            if r == s:
                continue
            if vol[r] < vol[s]:
                r, s = s, r
            if s in big and r in big:                             # zwei Aeste treffen sich: das ist eine eigene Spitze
                out.append(tip[s])
            elif s in big or r not in big:
                tip[r] = tip[s] if nb[lb[tip[s]]] > nb[lb[tip[r]]] or s in big else tip[r]
                if s in big:
                    big.add(r)
            big.discard(s)
            uf[s] = r
            vol[r] += vol[s]
        r = find(v)
        if vol[r] >= vmin:
            big.add(r)
    out += [tip[r] for r in big]
    return g.pos(np.array(sorted(set(out)), int)) if out else np.zeros((0, 3))
