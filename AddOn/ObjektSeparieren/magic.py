# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Magischer Pinsel: aus einem Strich den Rand des Details darunter finden (Auge, Emblem, Schnalle, Schnuersenkel).

Gerechnet wird nur in einem Ausschnitt des vollen Netzes rund um den Strich. Raender sind Falten, Rillen und Kanten in mehreren Groessen (hart = schmal,
weich = breit) und, falls vorhanden, Farbgrenzen. Ein kleinster Schnitt mit "Innendruck" liefert ineinander liegende Moeglichkeiten von klein nach gross;
vorgeschlagen wird die, deren Rand rundum am besten belegt ist."""
import numpy as np
from scipy import sparse as sp
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

from hc import bigmesh, kerne

from . import seams

NODES = 14000                 # so viele Knoten hat der Ausschnitt hoechstens; feinere Netze werden erst zusammengefasst, dann am Rand genau gerechnet
LOW = 0.03                    # Kosten je mm auf einem deutlichen Rand (1 = mitten auf der Flaeche)
EDGES = ('auto', 'hard', 'soft')


def _many(n):
    """Faeden fuer die Suche nach den naechsten Nachbarn von n Punkten"""
    return 1 if n < 3000 else 4 if n < 20000 else -1


class Patch:
    """Ausschnitt des Netzes: Punkte P, Dreiecke T, ix = Nummern im ganzen Netz"""
    def __init__(self, V, F, at, R, rgb=None, only=None):
        """at = Punkte des Strichs (n, 3), R = Halbmesser des Ausschnitts, only = bool je Dreieck: nur dieses Teil"""
        lo, hi = at.min(0) - R, at.max(0) + R
        near = (V[:, 0] >= lo[0]) & (V[:, 0] <= hi[0])
        for k in (1, 2):
            near &= (V[:, k] >= lo[k]) & (V[:, k] <= hi[k])
        f = bigmesh.tri_count(F, near) == 3
        if only is not None:
            f &= only
        fi = np.flatnonzero(f)
        ix = np.unique(F[fi])
        d = cKDTree(at).query(V[ix], workers=_many(len(ix)))[0]
        keep = np.zeros(len(V), bool)
        keep[ix[d <= R]] = True
        fi = fi[keep[F[fi]].all(1)]
        new = np.full(len(V), -1, np.int64)
        ix = np.unique(F[fi])
        new[ix] = np.arange(len(ix))
        T = new[F[fi]]
        n = len(ix)
        cc = bigmesh.tri_comps(T, n)[1]
        hit = np.unique(cc[cKDTree(V[ix]).query(at)[1]])          # nur die Haut, auf der gemalt wurde
        ok = np.isin(cc, hit)
        fi = fi[ok[T[:, 0]]]
        new = np.full(len(V), -1, np.int64)
        self.ix = ix = ix[ok]
        new[ix] = np.arange(len(ix))
        self.fi, self.T, self.P, self.new = fi, new[F[fi]], V[ix], new
        self.R, self.n = R, len(ix)
        self.fn, self.ar, C = bigmesh.tri_shape(self.P, self.T)
        self.va = bigmesh.tri_sum(self.T, self.ar / 3, self.n)
        self._edges(C)
        d = cKDTree(at).query(C, workers=_many(len(C)))[0]
        self.tri = float(np.median(self.ar[np.argsort(d)[:60]]))      # Dreiecksgroesse unter dem Pinsel
        self.rgb = None if rgb is None else rgb[fi]
        self.cache, self.ways = {}, []

    def off(self, at):
        """(Abstand je Punkt zu den gemalten Punkten at, naechster Punkt je Eintrag von at); gemerkt"""
        for q, r in self.ways:
            if q is at:
                return r
        r = cKDTree(at).query(self.P, workers=_many(self.n))[0], cKDTree(self.P).query(at)[1]
        self.ways.append((at, r))
        return r

    def tone(self):
        """Farbe je Punkt (L* a* b*, Helligkeit zaehlt weniger)"""
        if not hasattr(self, '_tone'):
            X, w = seams.lab(self.rgb), np.repeat(self.ar + 1e-12, 3)
            X[:, 0] *= 0.6
            at = self.T.ravel()
            self._tone = np.stack([np.bincount(at, weights=w * np.repeat(X[:, j], 3), minlength=self.n) for j in range(3)], 1) / np.maximum(np.bincount(at, weights=w, minlength=self.n), 1e-30)[:, None]
        return self._tone

    def _edges(self, C):
        n = self.n
        self.E, a, b, one = bigmesh.edge_pairs(self.T, n)
        E = self.E
        self.dl = np.linalg.norm(C[a] - C[b], axis=1)             # Laenge der Trennlinie quer zur Kante
        self.el = np.linalg.norm(self.P[E[:, 0]] - self.P[E[:, 1]], axis=1) + 1e-12
        self.rim = np.zeros(n, bool)                              # Rand des Ausschnitts
        self.rim[one.ravel()] = True
        self.step = float(np.median(self.el))
        N = self.fn / np.maximum(2.0 * self.ar, 1e-30)[:, None]
        s = np.linalg.norm(np.cross(N[a], N[b]), axis=1)
        w = np.arctan2(s, np.einsum('ij,ij->i', N[a], N[b])) * np.sign(np.einsum('ij,ij->i', C[b] - C[a], N[a]))
        self.bend = 0.25 * np.bincount(E.ravel(), weights=np.repeat(w * self.el, 2), minlength=n)      # Knick (+ = Falte) je Punkt: haengt nicht an der Dreiecksgroesse
        c = self.dl / self.el
        self.L = sp.csr_matrix((np.r_[-c, -c], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
        self.L.sort_indices()
        self.Ld = np.bincount(E.ravel(), weights=np.repeat(c, 2), minlength=n)

    def spread(self, X, s):
        """Menge X je Punkt ueber die Breite s mm verteilen -> Dichte je mm2 (loest (M + s2/2 L) u = X)"""
        t = 0.5 * s * s
        M = np.maximum(self.va, 1e-9 * self.va.max())
        X = X if X.ndim == 2 else X[:, None]
        L, d = self.L.data * t, M + t * self.Ld
        return np.stack([bigmesh.relax(self.L.indptr, self.L.indices, L, d, X[:, k].astype(float)) for k in range(X.shape[1])], 1)

    # ------------------------------------------------------------------ Raender
    def valleys(self, S):
        """Rinne (+) oder Grat (-) der Breite s je Punkt, fuer jedes s in S; 0 = eben oder gleichmaessig rund"""
        todo = sorted({q for s in S for q in (s, 3.0 * s)} - set(self.cache))
        for s, u in zip(todo, kerne.map_ordered(lambda s: self.spread(self.bend, s)[:, 0], todo)):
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

    def edges(self, r, kind='auto', gain=1.0, plain=False, side=0):
        """Wie deutlich ist hier ein Rand? 0 bis 1 je Punkt. r = Pinselhalbmesser: gibt die Groessen vor, in denen gesucht wird; gain: Empfindlichkeit;
        plain: nur die Form; side: 1 nur Falten, -1 nur Kanten, 0 beides"""
        a = 1.5 * self.step
        fine, wide = max(a, 0.05 * r), max(2.0 * a, 0.16 * r)
        S = {'hard': (fine,), 'soft': (wide, 1.8 * wide), 'auto': (fine, (fine * wide) ** 0.5, wide)}[kind]
        out = np.zeros(self.n, np.float32)
        H = self.valleys(S)
        for h in H:
            t = max(NOISE * float(np.average(np.abs(h), weights=self.va)), WEAK) / gain      # unruhige Haut: nur was sich deutlich abhebt
            for q, sign, top in ((h, 1, 1.0), (-RIDGE * h, -1, CREST if side == 0 else 1.0)):
                if side * sign >= 0:
                    x = np.maximum(q, 0.0) / t
                    np.maximum(out, top * (x * x / (1.0 + x * x)), out)
        self.form, self.wide, self.h = out, wide, H[-1]
        if self.rgb is not None and not plain:
            if not hasattr(self, 'hue'):
                self.hue = self.stain(max(0.6 * self.step, 0.06 * r))      # Farben springen von Dreieck zu Dreieck: kaum glaetten
            out = 1.0 - (1.0 - out) * (1.0 - HUE * self.hue)
        return out


NOISE, WEAK, RIDGE, HUE = 2.0, 0.02, 0.55, 0.8
CREST = 0.85                  # ein Grat zaehlt nie ganz so viel wie eine Falte: Der Rand eines aufgesetzten Stuecks liegt unten in der Falte
MINE = 0.2                    # so deutlich muss ein Stueck wie das Detail (oder wie seine Umgebung) aussehen, damit es allein danach geht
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
            self.n, self.lb = bigmesh.comps(p.n, p.E[j, 0], p.E[j, 1])
        a, b = self.lb[p.E[:, 0]], self.lb[p.E[:, 1]]
        k = a != b
        a, b = np.minimum(a, b)[k], np.maximum(a, b)[k]
        c = LOW + (1.0 - LOW) * (1.0 - 0.5 * (e[p.E[k, 0]] + e[p.E[k, 1]])) ** 2
        u, _f, inv = bigmesh.uniq(np.asarray(a, np.int64) * self.n + b)
        self.a, self.b = u // self.n, u % self.n
        self.w = np.bincount(inv, weights=p.dl[k] * c)
        self.l = np.bincount(inv, weights=p.dl[k])
        self.e = np.bincount(inv, weights=p.dl[k] * np.maximum(e[p.E[k, 0]], e[p.E[k, 1]])) / np.maximum(self.l, 1e-12)
        self.base = min(0.85, float((self.l * self.e).sum() / max(float(self.l.sum()), 1e-12)))      # so gut ist hier auch eine beliebige Linie belegt
        self.va = np.bincount(self.lb, weights=p.va, minlength=self.n)
        self.rim = np.bincount(self.lb, weights=p.rim, minlength=self.n) > 0

    def cut(self, src, snk, mu):
        """Kleinster Schnitt zwischen src und snk mit Innendruck mu (1/mm; negativ: Aussendruck; oder ein Wert in mm je Knoten) -> bool je Knoten"""
        ix = np.where(src, 0, np.where(snk, 1, -1)).astype(np.int64)
        fr = np.flatnonzero(ix < 0)
        ix[fr] = np.arange(len(fr)) + 2
        p, q = ix[self.a], ix[self.b]
        k = p != q
        unit = 1000.0 / max(float(self.w.mean()), 1e-12)
        A, B, C = p[k], q[k], self.w[k]
        if np.ndim(mu):
            A, B, C = np.r_[A, np.where(mu[fr] > 0, 0, 1)], np.r_[B, ix[fr]], np.r_[C, np.abs(mu[fr])]
        elif mu and len(fr):
            A, B, C = np.r_[A, np.full(len(fr), 0 if mu > 0 else 1)], np.r_[B, ix[fr]], np.r_[C, abs(mu) * self.va[fr]]
        return bigmesh.mincut(len(fr) + 2, A, B, np.minimum(np.rint(C * unit), 2 ** 28))[ix]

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
            if like is None:
                self._whole()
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

    def _whole(self):
        """Unter fast gleich grossen Moeglichkeiten die richtige waehlen: Fehlt der gewaehlten nur ein Stueck in derselben Farbe (eine Facette des Steins),
        gilt die groessere; blieb an ihr etwas in der Farbe der Umgebung haengen (die Kralle, die den Stein haelt), die kleinere; laeuft ihr Rand
        irgendwo quer ueber eine glatte Flaeche, die mit dem rundum deutlichen Rand"""
        near = [k for k in range(len(self.sets)) if k != self.best and max(self.sets[k][2], self.sets[self.best][2]) < 1.35 * min(self.sets[k][2], self.sets[self.best][2])]
        if not near:
            return
        p = max((self.by[k].p for k in near + [self.best]), key=lambda p: p.n)      # alle im groessten Ausschnitt vergleichen
        g, shape = p.edges(self.r, self.kind), p.edges(self.r, self.kind, plain=True)

        def look(k):
            """-> (Randlaenge, Beleg im Mittel, Beleg am schwaechsten Zehntel, Flaeche, Auswahl)"""
            q, m = self.by[k].p, self.sets[k][0]
            if q is not p:
                i, m = p.new[q.ix[m]], np.zeros(p.n, bool)
                m[i[i >= 0]] = True
            c = np.flatnonzero(m[p.E[:, 0]] != m[p.E[:, 1]])
            e, w = np.maximum(g[p.E[c, 0]], g[p.E[c, 1]]), p.dl[c]
            o = np.argsort(e)
            part = np.clip(0.1 * w.sum() - np.r_[0.0, np.cumsum(w[o])[:-1]], 0.0, w[o])
            return float(w.sum()), float((w * e).sum() / max(w.sum(), 1e-12)), float((part * e[o]).sum() / max(part.sum(), 1e-12)), self.sets[k][2], m

        def like(D, m):
            """Wem gleicht das Stueck D zwischen beiden Raendern? 1 = ganz wie das Detail m, -1 = ganz wie seine Umgebung, 0 = weiss nicht"""
            if p.rgb is None:
                return 0.0
            C, c = p.tone(), np.flatnonzero((m | D)[p.E].sum(1) == 1)
            if not len(c):
                return 0.0
            out = np.isfinite(cKDTree(p.P[p.E[c, 0]]).query(p.P, workers=_many(p.n), distance_upper_bound=self.r)[0]) & ~m & ~D      # einen Pinsel weit neben dem Rand
            a, b, c = [(C[q] * p.va[q, None]).sum(0) / max(float(p.va[q].sum()), 1e-12) for q in (D, m & ~D, out)]
            x, y = np.linalg.norm(a - b), np.linalg.norm(a - c)
            return float((y - x) / max(x + y, 1e-9)) if np.linalg.norm(b - c) > 8.0 else 0.0

        def held(a, b):
            """Wie gut belegt die Form den Rand der Auswahl a dort, wo b anders laeuft? Eine Farbgrenze mitten auf einer glatten Flaeche: gar nicht"""
            c = np.flatnonzero((a[p.E[:, 0]] != a[p.E[:, 1]]) & (b[p.E[:, 0]] == b[p.E[:, 1]]))
            return float((np.maximum(shape[p.E[c, 0]], shape[p.E[c, 1]]) * p.dl[c]).sum() / max(float(p.dl[c].sum()), 1e-12)) if len(c) else 1.0
        first = self.best
        old = look(first)
        for k in sorted(near, key=lambda k: abs(k - first)):
            new = look(k)
            if (new[4] & p.rim).any():
                continue
            big, small = (new, old) if new[3] > old[3] else (old, new)
            D, nest = big[4] & ~small[4], float(p.va[small[4] & ~big[4]].sum()) < 0.03 * small[3]
            s = like(D, small[4]) if D.any() else 0.0
            if nest and new is big and new[0] < 1.02 * old[0] and new[1] > old[1] - 0.02 and s > -0.1 or \
                    (nest and new is small and new[1] > old[1] - 0.03 and s < -0.25 or new[2] > old[2] + 0.15 and new[1] > old[1] - 0.02 and (new is small or s > -0.3)) and \
                    held(new[4], old[4]) > held(old[4], new[4]) - 0.15:
                self.best, old = k, new
        if p.rgb is not None:
            self._mix(p, g, old, [look(k)[4] for k in near + [first] if k != self.best], next(f for f in [self] + self.by if f.p is p), held)

    def _mix(self, p, g, old, Q, by, held):
        """Was nur in der gewaehlten Auswahl liegt oder nur in einer fast gleich grossen anderen (Q), stueckweise nach der Farbe entscheiden: An der einen
        haengt noch die Kralle, die den Stein haelt, der anderen fehlt dafuer ein Streifen des Steins"""
        C, m, on = p.tone(), old[4], old[1]
        for q in Q:
            D = m ^ q
            if not D.any() or (q & p.rim).any():
                continue
            c = np.flatnonzero((m | q)[p.E].sum(1) == 1)
            out = np.isfinite(cKDTree(p.P[p.E[c, 0]]).query(p.P, workers=_many(p.n), distance_upper_bound=self.r)[0]) & ~m & ~q
            a, b = [(C[k] * p.va[k, None]).sum(0) / max(float(p.va[k].sum()), 1e-12) for k in (m & q, out)]
            if np.linalg.norm(a - b) < 20.0:                      # Detail und Umgebung sehen aehnlich aus
                continue
            x, y, w = np.linalg.norm(C - a, axis=1), np.linalg.norm(C - b, axis=1), p.va * D
            s = p.spread(np.stack([w * (y - x) / np.maximum(x + y, 1e-9), w], 1), 0.25 * self.r)
            s = D * s[:, 0] / np.maximum(s[:, 1], 1e-12)
            new = m.copy()
            for side, far in ((False, m & (s < -MINE)), (True, ~m & (s > MINE))):
                cc = bigmesh.mask_comps(p.E[:, 0], p.E[:, 1], far)[1]
                new[far & (np.bincount(cc, weights=p.va * far)[cc] > 0.25 * self.r ** 2)] = side
            if (new == m).all():
                continue
            k = np.flatnonzero(new[p.E[:, 0]] != new[p.E[:, 1]])
            e = float((np.maximum(g[p.E[k, 0]], g[p.E[k, 1]]) * p.dl[k]).sum() / max(float(p.dl[k].sum()), 1e-12))
            if e > on - 0.03 and held(new, m) > held(m, new) - 0.15:
                m, on = new, e
        if m is not old[4]:
            self.sets[self.best], self.by[self.best] = (m, self.sets[self.best][1], float(p.va[m].sum())), by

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
        near = self._near(at, r)
        m = np.zeros(self.net.n, bool)
        m[self.net.lb[near]] = True
        return m

    def _parts(self, m):
        """Zusammenhaengende Stuecke von m -> Nummer je Knoten"""
        n = self.net
        return bigmesh.mask_comps(n.a, n.b, m)[1]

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
            d = cKDTree(C[b]).query(C, workers=_many(len(C)))[0]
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
        ex = kerne.pool()                                         # stehende Faeden: jedes Mal neue zu starten dauert laenger als die Rechnung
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
        self.more = any(w and on > self.value + 0.05 for _y, on, _ar, w in out) or self._torn(out[self.best][0])      # der bessere Rand laeuft aus dem Ausschnitt hinaus

    def _torn(self, m):
        """Laeuft der Rand von m weit aussen quer ueber eine glatte Flaeche? Dann ist das Detail wohl laenger als der Ausschnitt"""
        n = self.net
        c = m[n.a] != m[n.b]
        w = n.l[c] * (n.e[c] < 0.6 * float((n.l[c] * n.e[c]).sum() / max(float(n.l[c].sum()), 1e-12)))
        if w.sum() < 0.04 * n.l[c].sum():
            return False
        d = np.bincount(n.lb, weights=self.p.off(self.at)[0], minlength=n.n) / np.maximum(np.bincount(n.lb, minlength=n.n), 1)
        return float((d[n.a[c]] * w).sum()) > 0.7 * self.p.R * float(w.sum())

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
            cc = bigmesh.mask_comps(a, b, on)[1]
            ar = np.bincount(cc, weights=p.va * on)
            bad = on & (ar[cc] < 0.02 * float(p.va[m].sum())) & ~np.isin(cc, np.unique(cc[p.rim]))
            x[bad] = -sign * np.maximum(np.abs(x[bad]), 1e-3)
        return x

    def _near(self, at, r):
        d, i = self.p.off(at)
        d = d < max(r, 1.3 * self.p.step)
        d[i] = True
        return d

    def _off(self, m):
        """Abstand je Punkt zur Grenze von m"""
        p = self.p
        c = m[p.E[:, 0]] != m[p.E[:, 1]]
        if not c.any():
            return np.full(p.n, np.inf)
        return cKDTree(0.5 * (p.P[p.E[c, 0]] + p.P[p.E[c, 1]])).query(p.P, workers=_many(p.n))[0]
