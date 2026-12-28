# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Naht zeichnen: Der Nutzer setzt Punkte, dazwischen sucht sich die Linie den billigsten Weg ueber die Oberflaeche - in Falten und auf
Farbgrenzen ist er billig, darum rastet sie dort ein (Dijkstra auf den groben Knoten). Geschlossen trennt sie ein Stueck ab. Wer nur vorne
Punkte setzt, braucht das Modell nicht zu drehen: Dann laeuft die Naht hinten herum weiter (Gegenpunkt auf der Rueckseite)."""
import numpy as np
from scipy import sparse as sp
from scipy.sparse import csgraph as cg
from scipy.spatial import cKDTree

from . import seams
from .body import SepError

FREE = 0.25                   # so billig ist der Weg in der tiefsten Falte: hoechstens das Vierfache des geraden Wegs macht die Linie dafuer
FLAT = 0.6                    # runder als so umfahrene Flecken sind gewollt; sonst wird auch der Weg auf der anderen Seite des Teils versucht
ROUND = 0.35                  # letzter und erster Punkt so nah beieinander (Anteil der Linie): die Punkte liegen schon rings um das Teil
THIN = 0.2                    # Flaeche mal 4 pi durch Laenge hoch zwei: darunter ist die geschlossene Linie nur hin und zurueck gelaufen


class Path:
    """Punkte (grobe Knoten) auf einem Teil und die Linie dazwischen"""
    def __init__(self, body, pid, nodes, snap=True):
        """nodes = Teil je grobem Knoten (Session._nodes)"""
        self.b, self.pid, self.snap = body, pid, snap
        self.here = nodes == pid
        self.magnet(snap)
        self.pts, self.legs = [], []                              # Punkte; Linie von Punkt i zum naechsten
        self.back = None                                          # Weg vom letzten zum ersten Punkt, wenn die Linie geschlossen ist
        self.extra = None                                         # Gegenpunkt auf der Rueckseite
        self.shut = self.ring = False                             # soll geschlossen sein; Punkte liegen ringsum

    def magnet(self, snap):
        """Einrasten an (Falten und Farbgrenzen sind billig) oder aus (kuerzester Weg)"""
        sk = self.b.skin
        self.snap = snap
        ok = self.here[sk.a] & self.here[sk.b]
        a, b = sk.a[ok], sk.b[ok]
        ln = np.linalg.norm(sk.P[a] - sk.P[b], axis=1) + 1e-9
        c = np.minimum(FREE + (1.0 - FREE) * seams.cost(depth(sk)), 1.0) if snap else np.ones(sk.nn)
        w = ln * (c[a] + c[b]) / 2
        self.g = sp.csr_matrix((np.r_[w, w], (np.r_[a, b], np.r_[b, a])), shape=(sk.nn, sk.nn))
        self._tree = {}

    # ------------------------------------------------------------------ Weg
    def _from(self, n):
        if n not in self._tree:
            if len(self._tree) > 12:
                self._tree.clear()
            d, p = cg.dijkstra(self.g, directed=False, indices=n, return_predecessors=True)
            self._tree[n] = d, p
        return self._tree[n]

    def _drawn(self, a, z):
        """Knoten dicht an der schon gezeichneten Linie, ausser rund um ihre beiden Enden"""
        P = self.b.skin.P
        L = P[np.unique(np.concatenate([np.asarray(w, np.int64) for w in self.legs]))]
        r = 0.12 * float(sum(np.linalg.norm(np.diff(P[np.asarray(w)], axis=0), axis=1).sum() for w in self.legs))
        near = np.isfinite(cKDTree(L).query(P, distance_upper_bound=r, workers=-1)[0])
        return near & (np.linalg.norm(P - P[a], axis=1) > r) & (np.linalg.norm(P - P[z], axis=1) > r)

    def way(self, a, b, half=None, shy=False):
        """Billigster Weg von Knoten a nach b -> [Knoten] mit beiden Enden. half = (Punkt, Richtung): moeglichst nur auf dieser Seite der Ebene;
        shy: der gezeichneten Linie ausweichen"""
        if half is None and not shy:
            d, p = self._from(a)
        else:
            sk = self.b.skin
            off = self._drawn(a, b) if shy else (sk.P - half[0]) @ half[1] < -1.5 * sk.nl.mean()
            g = self.g.tocoo()
            w = np.where(off[g.row] | off[g.col], 8.0 if shy else 30.0, 1.0) * g.data
            d, p = cg.dijkstra(sp.csr_matrix((w, (g.row, g.col)), shape=g.shape), directed=False, indices=a, return_predecessors=True)
        if not np.isfinite(d[b]):
            raise SepError('Diese beiden Punkte hängen nicht zusammen.')
        out = [int(b)]
        while out[-1] != a:
            out.append(int(p[out[-1]]))
        return out[::-1]

    def preview(self, n):
        """Weg vom letzten Punkt zum Knoten unter der Maus oder None"""
        if not self.pts or self.back is not None or not self.here[n] or n == self.pts[-1]:
            return None
        try:
            return self.way(self.pts[-1], n)
        except SepError:
            return None

    # ------------------------------------------------------------------ Punkte
    def add(self, n):
        if not self.here[n]:
            raise SepError('Bitte auf demselben Teil bleiben.')
        if n in self.pts:
            return False
        if self.pts:
            self.legs.append(self.way(self.pts[-1], n))
        self.pts.append(int(n))
        self.open()
        return True

    def insert(self, k, n):
        """Neuen Punkt hinter Punkt k einfuegen"""
        self.pts.insert(k + 1, int(n))
        self.redo()

    def drag(self, k, n):
        """Punkt k waehrend des Ziehens nach n: nur seine beiden Stuecke neu, geschlossen wird erst beim Loslassen"""
        self.pts[k] = int(n)
        self.shut = self.shut or self.back is not None
        self.open()
        if k > 0:
            self.legs[k - 1] = self.way(self.pts[k - 1], n)
        if k + 1 < len(self.pts):
            self.legs[k] = self.way(n, self.pts[k + 1])

    def remove(self, k=-1):
        if self.pts:
            self.pts.pop(k)
            self.redo()

    def redo(self):
        self.shut = self.shut or self.back is not None
        self.open()
        self.legs = [self.way(a, b) for a, b in zip(self.pts, self.pts[1:])]

    def open(self):
        self.back = self.extra = None

    # ------------------------------------------------------------------ Schliessen
    def loop(self):
        """Alle Knoten der geschlossenen Linie"""
        return np.unique(np.concatenate([np.asarray(w, np.int64) for w in self.legs + [self.back or []]]))

    def close(self, far=None):
        """Linie schliessen. far = (Knoten auf der Rueckseite, Punkt vorne): Umweg darueber, wenn die Linie sonst nur hin und zurueck liefe.
        -> Bereich je Knoten"""
        if len(self.pts) < 2:
            raise SepError('Bitte mindestens zwei Punkte setzen.')
        a, z = self.pts[-1], self.pts[0]
        self.extra = None
        best = None
        for via in (None, far) if self.around() else (far, None):
            if via is not None and (via[0] in (a, z) or not self.here[via[0]]) or via is None and len(self.pts) < 3:
                continue                                          # zwei Punkte: der direkte Rueckweg ist derselbe Weg
            if via is None:
                self.back = self.way(a, z)
            else:                                                 # auf der einen Seite nach hinten, auf der anderen wieder nach vorne
                u = self.b.skin.P[a] - self.b.skin.P[z]
                u = u / max(np.linalg.norm(u), 1e-12)
                self.back = self.way(a, via[0], (via[1], u)) + self.way(via[0], z, (via[1], -u))[1:]
            m, f = self._area()
            if via is None and f < FLAT:                          # Punkte vorne und hinten an einem Bein: der Rueckweg gehoert auf die andere Seite
                w = self.back
                self.back = self.way(a, z, shy=True)
                m2, f2 = self._area()
                if m2 is not None and f2 > max(1.5, 2.0 * f):
                    m, f = m2, f2
                else:
                    self.back = w
            if m is not None and (best is None or f > best[1] and best[1] < THIN):
                best = m, f, self.back, via
            if best is not None and best[1] >= THIN:
                break
        if best is None or best[1] < THIN / 10:
            self.open()
            raise SepError('Die Linie umschließt noch nichts. Bitte das Modell drehen und Punkte rund um das Teil setzen.')
        self.back, self.extra = best[2:]
        self.shut = True
        return best[0]

    def around(self):
        """Liegen die Punkte schon rings um das Teil? Dann ist der letzte wieder nah am ersten"""
        if self.ring:
            return True
        P = [np.linalg.norm(np.diff(self.b.skin.P[np.asarray(w)], axis=0), axis=1).sum() for w in self.legs]
        return len(self.pts) > 2 and float(np.linalg.norm(self.b.skin.P[self.pts[-1]] - self.b.skin.P[self.pts[0]])) < ROUND * sum(P)

    def middle(self):
        """Mitte der gezeichneten Linie"""
        P = np.concatenate([self.b.skin.P[np.asarray(w)] for w in self.legs])
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        return P[int(np.searchsorted(s, s[-1] / 2))]

    def _area(self):
        """Was die geschlossene Linie abtrennt -> (bool je Knoten, Rundheit) oder (None, 0)"""
        sk = self.b.skin
        L = self.loop()
        on = self.here.copy()
        on[L] = False
        k = on[sk.a] & on[sk.b]
        _n, cc = cg.connected_components(sp.coo_matrix((np.ones(int(k.sum()), np.int8), (sk.a[k], sk.b[k])), shape=(sk.nn, sk.nn)), directed=False)
        w = np.bincount(cc[on], weights=sk.na[on], minlength=cc.max() + 1)
        big = int(np.argmax(w))
        m = on & (cc != big)
        if float(sk.na[m].sum()) < 2.0 * float(sk.na[L].mean()):
            return None, 0.0
        P = [sk.P[np.asarray(q)] for q in self.legs + [self.back]]
        ln = sum(float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) for p in P)
        f = float(sk.na[m].sum()) * 4 * np.pi / max(ln, 1e-9) ** 2
        m[L] = True                                               # die Linie selbst gehoert zum Stueck, die feine Naht entscheidet spaeter
        return m, f

    # ------------------------------------------------------------------ Anzeige
    def lines(self):
        """[(Punkte (n, 3), Normalen (n, 3))] der Linie, leicht geglaettet"""
        sk = self.b.skin
        out = []
        for w in self.legs + ([self.back] if self.back is not None else []):
            out.append(smooth(sk.P[np.asarray(w)]) + (sk.nq[np.asarray(w)],))
        return out


def depth(sk):
    """Groesste Faltentiefe je grobem Knoten"""
    if getattr(sk, 'deep', None) is None:
        h = np.zeros(sk.nn)
        np.maximum.at(h, sk.lb, sk.H.astype(float))
        sk.deep = h
    return sk.deep


def near_fold(b, n, r, here):
    """Knoten in hoechstens r Entfernung von n, der am tiefsten in einer Falte liegt; ohne deutliche Falte bleibt es n"""
    sk = b.skin
    d = np.linalg.norm(sk.P - sk.P[n], axis=1)
    k = np.flatnonzero((d <= r) & here & (sk.nq @ sk.nq[n] > -0.2))
    if not len(k):
        return n
    v = depth(sk)[k] - 0.4 * d[k] / max(r, 1e-12)
    i = int(np.argmax(v))
    return int(k[i]) if depth(sk)[k[i]] > 0.35 and v[i] > depth(sk)[n] else n


def smooth(P):
    """Treppchen der groben Knoten herausnehmen, Enden bleiben -> (P,)"""
    P = np.array(P, float)
    for _ in range(3):
        if len(P) > 2:
            P[1:-1] = 0.25 * P[:-2] + 0.5 * P[1:-1] + 0.25 * P[2:]
    return (P,)


def behind(b, pid, o, d, front=None):
    """Gegenpunkt: Der Strahl o + t d tritt vorne in das Teil ein und hinten wieder aus -> (Knoten an der ersten Austrittsstelle, Punkt vorne) oder None.
    front: dort soll er eintreten - was davor liegt (ein Arm vor dem Bauch), zaehlt nicht"""
    F = b.F[b.lab == pid]
    o, d = np.asarray(o, float), np.asarray(d, float)
    a = np.linalg.svd(d[None])[2][1:]                             # nur Dreiecke, deren Schatten quer zum Strahl den Strahl umfasst
    for k in range(2):
        q = ((b.V - o) @ a[k])[F] if not k else ((b.V[F] - o) @ a[k])
        F = F[(q.min(1) <= 1e-9) & (q.max(1) >= -1e-9)]
    A, B, C = (b.V[F[:, k]] for k in range(3))
    e1, e2 = B - A, C - A
    q = np.cross(d, e2)
    det = np.einsum('ij,ij->i', e1, q)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - A
    u = np.einsum('ij,ij->i', s, q) * inv
    r = np.cross(s, e1)
    v = (r @ d) * inv
    t = np.einsum('ij,ij->i', e2, r) * inv
    hit = np.flatnonzero(ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9))
    out = hit[det[hit] < 0]                                       # Rueckseite: Strahl verlaesst das Teil
    first = hit[det[hit] > 0]
    if not len(out) or not len(first):
        return None
    t0 = t[first].min() if front is None else t[first][np.argmin(np.abs(t[first] - (np.asarray(front, float) - o) @ d / (d @ d)))]
    out = out[t[out] > t0]
    return (int(b.lb[F[out[np.argmin(t[out])], 0]]), o + t0 * d) if len(out) else None
