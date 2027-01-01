# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - die Figur und ihre Teile (ohne Oberflaeche, auch fuer die KI). Die Aussenhaut ist EIN Netz; jedes Dreieck gehoert zu
einem Teil. Ein Schnitt teilt die Dreiecke entlang der Naht und legt eine Verbindung (Joint) an. Zwei Teile benutzen an der Naht dieselben
Punkte und dieselbe Schnittflaeche: zusammengesteckt bleibt kein Spalt. Vorhandene Verbindungen werden von neuen Naehten umgangen."""
import copy
import types
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import ndimage as ndi
from scipy import sparse as sp
from scipy.sparse import csgraph as cg
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

from hc import bigmesh

from . import base, cavity, cut, inlay, many, near, refine, review, seams, sheet, voxel
from .mcplist import SHAPES          # noqa: F401

COLORS = [(0.90, 0.27, 0.25), (0.20, 0.58, 0.95), (0.27, 0.75, 0.36), (0.98, 0.68, 0.13), (0.64, 0.37, 0.86), (0.10, 0.74, 0.75),
          (0.95, 0.46, 0.70), (0.62, 0.82, 0.24), (0.58, 0.44, 0.28), (0.36, 0.38, 0.84), (0.96, 0.52, 0.30), (0.42, 0.80, 0.64),
          (0.80, 0.77, 0.28), (0.72, 0.22, 0.50), (0.32, 0.52, 0.46), (0.52, 0.74, 1.00)]
OPT = dict(kind='part', shape='square', tol=0.2, size=1.0, depth=1.0, gap=0.15)
APART = 3.5                   # so viel Abstand (mm) halten zwei Naehte, wenn sonst kein Verbinder passt
LUMP = 0.03                     # Note je mm³ Stoff, der aus der Figur heraussteht (Lappen), weil die Trennflaeche in einer Kehle draussen laeuft
PEG = 0.12                    # kleinere Nebenstellen (Anteil an der groessten Schnittflaeche) bekommen keinen eigenen Verbinder
STEPS = 60                    # so viele Schritte lassen sich zuruecknehmen
FACE = 0.6                    # zeigt so viel eines Details in eine Richtung, ist es keine gewoelbte Schale
SPOT = 2.0                    # mm2: so grosse Stellen einer Markierung bleiben immer erhalten
LEFT = 0.35, 0.995              # so viel der Markierung muss uebrig bleiben, wenn Verdecktes wegfaellt; ist fast nichts verdeckt, hilft es nicht
AROUND = 'Das Detail reicht zu weit um die Figur herum und ließe sich nicht herausnehmen. Bitte in kleineren Stücken markieren.'
SLIM = 'Hinter dem Detail ist die Figur zu dünn. Beim Heraustrennen entstünde dort ein Loch.'
OVER = 0.05                   # bleibt so viel mehr uebrig, wenn nur Verdecktes hinter anderen Teilen wegfaellt, ueberhaengt die Markierung sich selbst
BACK = inlay.BACK             # mm: so dick bleibt die Figur hinter jedem Detail mindestens
NEXT = 5.0                    # mm: kommt hinter einem Loch so bald wieder Figur, ist es nur ein Hohlraum
SHEET = 2.4                   # mm: duenner ist die Figur zu duenn fuer einen Fuss
FEW = 0.01, 0.03, 2.0, 4.0    # Details: so viel vom Inhalt darf beim Einsetzen / Herausziehen anstossen, aber nie mehr als so viele mm³
FLAP = 0.5, 1.2, 0.42, 0.5     # Lappen an der Naht: duenner als das (mm), weiter als das von der Naht weg (mm), flacher als das (Steigung); ab so viel (mm2) lohnt es
HOOK = 1.5, 0.005, 0.85, 0.5   # so viel mm2 (oder dieser Anteil) der Schnittflaeche darf wegen des ebenen Felds um den Zapfen beim Stecken haken; sonst Schritt fuer Schritt schmaler, hoechstens bis hierhin
CRUMB = 3.0, 0.05             # mm3, Anteil an der groessten Stelle: so winzige Kruemel bleiben beim Heraustrennen vieler Stellen an der Figur
TINY = 0.3                    # mm: so duenn (2 x Rauminhalt / Oberflaeche) wird ein Detail mit einer 0.4er Duese unsicher
KINDS = ('part', 'body', 'pin', 'fil', 'none')                    # Zapfen am Teil / am Koerper / loser Stift / Filamentstift / ohne


class SepError(ValueError):
    """Meldung fuer den Nutzer (deutscher Text = Schluessel der Uebersetzung)"""


class NoFoot(SepError):
    """Kein Einsatz moeglich"""


def room(area):
    """So viel mm³ darf beim Uebernehmen freigeschnitten werden (session.ease): 12, an grossen Schnittflaechen (area mm²) im Mittel ein Zehntel mm.
    Zu sehen ist davon nichts: Was beim Herausziehen anstoesst, liegt zusammengesteckt hinter dem Rand, an dem es anstoesst"""
    return max(12.0, 0.1 * area)


def weld(T, tol=1e-6, rows=False):
    """Dreiecke (n, 3, 3) -> (V, F); gleiche Punkte zusammenlegen, entartete Dreiecke weg. rows: dazu die Nummern der behaltenen Dreiecke"""
    P = np.asarray(T, float).reshape(-1, 3)
    lo = P.min(0)
    h = max(float(np.ptp(P, axis=0).max()) * tol, 1e-7)
    q = np.minimum(np.rint((P - lo) / h), 2 ** 21 - 1).astype(np.int64)
    k = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
    _u, first, inv = bigmesh.uniq(k)
    F = inv.reshape(-1, 3)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])
    return (P[first], F[ok], np.flatnonzero(ok)) if rows else (P[first], F[ok])


def origin(T, V, F):
    """Herkunft nach einer Rechnung mit Koerpern: je Dreieck von (V, F) die Nummer seines Dreiecks in T (n, 3, 3). Die meisten sind unveraendert; ein
    geteiltes bekommt das naechste von denen, die es nicht mehr gibt"""
    C, D = T.mean(1), V[F].mean(1)
    lo, h = C.min(0), max(float(np.ptp(C, axis=0).max()) * 2e-6, 1e-9)
    q = np.clip(np.rint((np.concatenate([C, D]) - lo) / h), 0, 2 ** 21 - 1).astype(np.int64)
    _u, first, inv = bigmesh.uniq((q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2])
    out = first[inv[len(C):]]
    new = np.flatnonzero(out >= len(C))
    if len(new):
        free = np.ones(len(C), bool)
        free[out[out < len(C)]] = False
        o = np.flatnonzero(free) if free.any() else np.arange(len(C))
        out[new] = o[cKDTree(C[o]).query(D[new], workers=-1)[1]]
    return out


def shells(V, F):
    n, lb = bigmesh.tri_comps(F, len(V))
    fl = lb[F[:, 0]]
    on = np.zeros(n, bool)                                        # einzelne Punkte ohne Dreieck zaehlen nicht
    on[fl] = True
    return int(on.sum()), (np.cumsum(on) - 1)[fl]


def _wedges(V, F, he, lo, hi):
    """Kante mit mehr als zwei Dreiecken (zwei Falten beruehren sich auf einer Linie): welche zwei gehoeren zum selben Stueck Material?
    he = Halbkanten (Dreieck * 3 + Platz) -> [(Halbkante, Halbkante)] oder None"""
    f, i = he // 3, he % 3
    fw = F[f, i] == lo
    if 2 * int(fw.sum()) != len(he):
        return None
    t = V[hi] - V[lo]
    t = t / max(float(np.linalg.norm(t)), 1e-30)
    u = np.cross(t, np.eye(3)[int(np.argmin(np.abs(t)))])
    u /= np.linalg.norm(u)
    w = V[F[f, (i + 2) % 3]] - V[lo]
    o = np.argsort(np.arctan2(w @ np.cross(t, u), w @ u), kind='stable')
    out, wait = [], []
    for k in np.r_[o, o]:                                         # Material liegt zwischen einem Rueck- und dem naechsten Hinweg
        if any(k in p for p in out) or k in wait:
            continue
        if not fw[k]:
            wait.append(k)
        elif wait:
            out.append((wait.pop(), k))
    return [(int(he[x]), int(he[y])) for x, y in out] if 2 * len(out) == len(he) else None


def _many(V, F):
    """Kanten: (Halbkanten sortiert, Anfang je Kante, Zahl der Dreiecke, untere und obere Ecke je Kante)"""
    a, b = F.ravel(), np.roll(F, -1, 1).ravel()
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    k = lo.astype(np.int64) * len(V) + hi
    o = bigmesh.argsort(k)
    k = k[o]
    st = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    return o, st, np.diff(np.r_[st, len(k)]), lo[o[st]], hi[o[st]]


def clean(V, F, rows=None):
    """Beruehrungsstellen loesen: Punkte und Kanten, an denen sich zwei Flaechenstuecke nur beruehren, werden verdoppelt und ein paar
    Tausendstel auseinandergerueckt. rows: Herkunft je Dreieck, wird mitgefuehrt. -> (V, F, offen, rows)"""
    eps = 2e-5 * float(np.ptp(V, axis=0).max())
    for _ in range(4):
        nf, nv = len(F), len(V)
        o, st, n, lo, hi = _many(V, F)
        x, y = o[st[n == 2]], o[st[n == 2] + 1]
        many = np.flatnonzero(n > 2)
        if 0 < len(many) < 50000:
            q = [p for e in many for p in _wedges(V, F, o[st[e]:st[e] + n[e]], lo[e], hi[e]) or ()]
            if q:
                q = np.array(q)
                x, y = np.r_[x, q[:, 0]], np.r_[y, q[:, 1]]
        nx = lambda h: h - h % 3 + (h + 1) % 3                    # noqa: E731 - naechste Ecke im selben Dreieck
        same = F.ravel()[x] == F.ravel()[y]                       # Ecken am selben Punkt ueber eine saubere Kante verbunden
        u, v = np.r_[x, nx(x)], np.r_[np.where(same, y, nx(y)), np.where(same, nx(y), y)]
        m, lb = bigmesh.comps(3 * nf, u, v)
        if m == nv:
            break
        P, old = np.empty((m, 3)), np.empty(m, np.int64)
        old[lb] = F.ravel()
        P[:] = V[old]
        F2 = lb.reshape(-1, 3)
        dup = np.bincount(old, minlength=nv)[old] > 1
        P = _apart(P, F2, dup, eps)
        V, F = P, F2
    for _ in range(12):                                           # haengt das Material an beiden Enden zusammen: Kante teilen, je Stueck eine Mitte
        o, st, n, lo, hi = _many(V, F)
        many = np.flatnonzero(n > 2)
        if not len(many) or len(many) > 50000:
            break
        used, P, new, F = set(), [], [], F.copy()
        for e in many:
            he = o[st[e]:st[e] + n[e]]
            if any(int(h) // 3 in used for h in he):
                continue                                          # Dreieck in dieser Runde schon geteilt
            q = _wedges(V, F, he, lo[e], hi[e])
            if q is None:
                continue
            used |= {int(h) // 3 for h in he}
            for p in q:
                mid = (V[lo[e]] + V[hi[e]]) / 2
                far = np.mean([V[F[h // 3, (h % 3 + 2) % 3]] for h in p], axis=0) - mid
                k = len(V) + len(P)
                P.append(mid + far * min(0.1, eps / max(float(np.linalg.norm(far)), 1e-30)))
                for h in p:
                    f, i = h // 3, h % 3
                    new.append((k, F[f, (i + 1) % 3], F[f, (i + 2) % 3], f))
                    F[f, (i + 1) % 3] = k
        if not new:
            break
        new = np.array(new, np.int64)
        V, F = np.r_[V, np.array(P)], np.r_[F, new[:, :3]]
        if rows is not None:
            rows = np.r_[rows, rows[new[:, 3]]]
    return V, F, cut.closed(V, F), rows


def _apart(V, F, dup, eps):
    """Verdoppelte Punkte je ein Stueckchen ins eigene Material schieben (hoechstens ein Zehntel der kuerzesten Kante)"""
    f = F[dup[F].any(1)]
    if not len(f):
        return V
    a, b = np.concatenate([f, f]).ravel(), np.concatenate([np.roll(f, -1, 1), np.roll(f, 1, 1)]).ravel()
    k = dup[a]
    a, b = a[k], b[k]
    d = V[b] - V[a]
    n = np.bincount(a, minlength=len(V))
    s = np.stack([np.bincount(a, weights=d[:, i], minlength=len(V)) for i in range(3)], 1) / np.maximum(n, 1)[:, None]
    r = np.full(len(V), np.inf)
    np.minimum.at(r, a, np.linalg.norm(d, axis=1))
    ln = np.linalg.norm(s, axis=1)
    w = np.where(dup & (ln > 1e-12), np.minimum(eps, 0.1 * np.where(np.isfinite(r), r, 0.0)) / np.maximum(ln, 1e-12), 0.0)
    return V + s * np.minimum(w, 0.5)[:, None]


class Joint:
    """Verbindung zweier Teile an einer Nahtschleife. a = Glied (positiv), b = Koerper"""
    __slots__ = ('id', 'group', 'loop', 'a', 'b', 'opt', 'plug', 'caps', 'main', 'note', 'flat', 'inner', 'way', 'lean', 'sides', 'keep', 'peg', 'push', 'deep',
                 'rings', 'move', 'detail', 'want', 'pull', 'left')

    def __init__(self):
        self.deep = self.rings = self.move = self.want = None     # nur bei Details: Tiefe des Fusses, Laenge je Schleife in loop, verschobener Rand, gewuenschte Tiefe
        self.detail = False
        self.pull, self.left = None, 1.0                          # Details, die stellenweise hinter anderem haengen: feste Steckrichtung, uebriger Anteil

    def lines(self):
        """Schnittlinien als einzelne Schleifen (Nummern in V)"""
        return [self.loop] if self.rings is None else np.split(self.loop, np.cumsum(self.rings)[:-1])

    def copy(self):
        j = Joint()
        for k in self.__slots__:
            setattr(j, k, getattr(self, k))
        return j


class Piece:
    __slots__ = ('id', 'name', 'color', 'off', 'cells', 'mesh', 'stand', 'hollow', 'cave')

    def __init__(self):
        self.hollow = self.cave = None                            # innen hohl: Wandstaerke in mm; der fertige Hohlraum (siehe _cave)
        self.stand = False                                        # Sockel mit Beinen: liegt immer auf seiner eigenen Flaeche

    def copy(self):
        p = Piece()
        for k in self.__slots__:
            setattr(p, k, getattr(self, k))
        return p


def job_trace(b, m, bar=None):
    """Feine Naht eines Vorschlags am unzerlegten Modell (Hilfsprozess) -> psi oder None"""
    try:
        return b.trace(b.region(m, 0), 0, bar=bar).astype(np.float32)
    except SepError:
        return None


class Body:
    patch, others = False, ()                                     # nur ein Ausschnitt einer grossen Figur (many.py) und seine fertigen Nachbarstellen
    slim, tried = False, ()                                       # Details: War die Figur dahinter zu duenn? Welche Zuschnitte gingen schon nicht?

    def __init__(self, V, F, name='Körper', stop=None, progress=None, rgb=None):
        """V, F = geschlossenes, verschweisstes Netz in mm (eine Huelle), rgb = Farbe je Dreieck (0 bis 1) als Hilfe oder None"""
        tick = progress or (lambda f: None)
        self.V, self.F = V, F
        with ThreadPoolExecutor(2) as pool:               # Haut und Gitter haben nichts miteinander zu tun
            grid = pool.submit(voxel.Grid, V, F)
            deep = pool.submit(lambda: self._depth(grid.result()))
            self.skin = seams.Skin(V, F, stop, rgb)
            tick(0.4)
            self.grid = grid.result()
            self.tips = voxel.tips(self.grid)
            tick(0.7)
            self.skin.prepare(self.grid)
            self.phi = deep.result()
        tick(1.0)
        self.H = self.skin.H.astype(float)
        self.src = np.arange(len(F))                              # Dreieck -> Dreieck des Originals
        self.lb = self.skin.lb                                    # Punkt -> grober Knoten
        self.lab = np.zeros(len(F), np.int32)
        self.joints, self.count, self.jcount, self.gcount = [], 1, 0, 0
        p = Piece()
        p.id, p.name, p.color, p.off, p.cells, p.mesh = 0, name, None, None, self.grid.G, (V, F)
        self.pieces = {0: p}
        self.parts, self.shown = [], []                           # alle Naehte, ausgewaehlte Vorschlaege
        self.undo, self.redo = [], []
        self.fine = {}                                            # Nummer des Vorschlags -> feine Naht am unzerlegten Modell
        self.splits = []                                          # je Schnitt (a, b, t): neue Punkte auf Kanten
        self.tell = None                                          # Fortschritt melden: tell(wievielte Stelle, von wie vielen)
        self.missed = []                                          # Stellen, die beim letzten Heraustrennen nicht herausgingen (Punkte je Stelle)
        self.data0 = self.light_data()
        self.scale = 1.0                                          # Vergroesserung der ganzen Figur; Netz und Gitter bleiben, wie sie sind

    @staticmethod
    def _depth(g):
        """Tiefe unter der Oberflaeche je Wuerfel des Gitters g, aussen negativ: (Feld, Ecke, Wuerfelgroesse)"""
        return np.where(g.G, g.E - 0.5 * g.h, 0.5 * g.h - ndi.distance_transform_edt(~g.G) * g.h).astype(np.float32), g.o, g.h

    LIGHT = ('V', 'F', 'H', 'lb')

    @classmethod
    def light(cls, d):
        """Nur das Noetige zum Nachziehen von Naehten (Hilfsprozess)"""
        b = cls.__new__(cls)
        for k in cls.LIGHT:
            setattr(b, k, d[k])
        b.lab = np.zeros(len(b.F), np.int32)
        b.joints = []
        b.skin = types.SimpleNamespace(tot=d['tot'], nn=d['nn'], el=d['el'])
        return b

    def light_data(self):
        """Vor dem ersten Schnitt aufrufen"""
        return dict({k: getattr(self, k) for k in self.LIGHT}, tot=self.skin.tot, nn=self.skin.nn, el=self.skin.el)

    # ------------------------------------------------------------------ Verlauf
    KEEP = ('V', 'F', 'H', 'src', 'lb', 'lab', 'count', 'jcount', 'gcount', 'splits', 'scale')

    def _state(self):
        d = {k: getattr(self, k) for k in self.KEEP}
        d['joints'] = [j.copy() for j in self.joints]
        d['pieces'] = {i: p.copy() for i, p in self.pieces.items()}
        return d

    def _restore(self, d):
        for k in self.KEEP:
            setattr(self, k, d[k])
        self.joints = [j.copy() for j in d['joints']]
        self.pieces = {i: p.copy() for i, p in d['pieces'].items()}

    def mark(self):
        self.undo.append(self._state())
        del self.undo[:-STEPS]
        self.redo = []

    def step(self, back=True):
        a, b = (self.undo, self.redo) if back else (self.redo, self.undo)
        if not a:
            return False
        b.append(self._state())
        self._restore(a.pop())
        return True

    # ------------------------------------------------------------------ Naht
    def suggest(self, progress=None, stop=None, farm=None):
        """Naehte suchen (einmal je Figur)"""
        def find(skin, tips):
            if farm is not None and farm.procs:
                try:
                    f = farm.hand(skin)
                    return seams.find(skin, tips, progress, stop, lambda job, items, tk: farm.map(f, job, items, tk, stop))
                except OSError:
                    pass
            return seams.find(skin, tips, progress, stop)
        P = find(self.skin, self.tips)
        main, spare = [p for p in P if not p.spare], [p for p in P if p.spare]
        r = base.stand(self.skin, main, lambda s: [p for p in find(s, voxel.tips(s.grid)) if not p.spare])      # Sockel: Beine bleiben daran, der Koerper kommt herunter
        self.parts, self.shown = refine.suggest(self.skin, main, spare, r)      # zweiter Blick: gleiche Glieder gleich hoch, verdeckte Teile, nichts Zerfranstes
        return self.shown

    def adapt(self, psi, pid):
        """Feine Naht vom unzerlegten Modell auf den jetzigen Stand bringen -> psi oder None (muss neu gesucht werden)"""
        psi = np.asarray(psi, float)
        for a, b, t in self.splits:
            if len(psi) < len(self.V):
                psi = np.concatenate([psi, psi[a] + (psi[b] - psi[a]) * t])
        for lp in self._loops_of(pid):                            # laeuft sie ueber eine vorhandene Naht?
            s = float((psi[lp] > 0).mean())
            if 0.0 < s < 1.0:
                return None
        x = psi > 0
        if not self.splits:
            return psi
        y = self.tidy(x, np.flatnonzero(self.lab == pid), pid)
        return np.where(x == y, psi, np.where(y, 1.0, -1.0))

    def seam(self, part, pid, shun=None):
        """psi fuer einen Vorschlag im Teil pid. shun = Punkte einer anderen Naht: Abstand halten, sonst fehlt dort das Fleisch fuer den Verbinder"""
        f = self.fine.get(id(part))
        psi = None if f is None else self.adapt(f, pid)
        if psi is None:
            psi = self.trace(self.region(part.m, pid), pid, bar=part.bar)
        return psi if shun is None else self.trace(psi > 0, pid, shun=shun, bar=part.bar)

    def plane(self, pid, o, n, only=None):
        """Gerader Schnitt: Ebene durch o mit Richtung n. only(Punkte) -> bool je Punkt: nur Schnittlinien, die ueberwiegend darin liegen.
        -> psi (> 0: das kleinere Stueck)"""
        n = np.asarray(n, float) / max(float(np.linalg.norm(n)), 1e-12)
        d = (self.V - np.asarray(o, float)) @ n
        d = np.where(np.abs(d) < 1e-7 * self.skin.size, 1e-7 * self.skin.size, d)
        for lp in self._loops_of(pid):
            s = d[lp] > 0
            if s.any() and not s.all():
                raise SepError('Der Schnitt läuft durch eine vorhandene Verbindung. Bitte etwas daneben ansetzen.')
        f = np.flatnonzero(self.lab == pid)
        F = self.F[f]
        up = (d > 0)[F].sum(1)
        mix = np.flatnonzero((up > 0) & (up < 3))
        if not len(mix):
            raise SepError('Der Schnitt trifft das Teil nicht.')
        G = F[mix]
        e = np.concatenate([G[:, [0, 1]], G[:, [1, 2]], G[:, [2, 0]]])
        t = np.tile(np.arange(len(mix)), 3)
        c = (d[e[:, 0]] > 0) != (d[e[:, 1]] > 0)
        e, t = np.sort(e[c], 1), t[c]
        k = e[:, 0].astype(np.int64) * len(self.V) + e[:, 1]
        i = np.argsort(k, kind='stable')
        m = k[i][1:] == k[i][:-1]
        nl, ll = cg.connected_components(sp.coo_matrix((np.ones(int(m.sum()), np.int8), (t[i][:-1][m], t[i][1:][m])), shape=(len(mix),) * 2), directed=False)
        use = np.ones(nl, bool)
        if only is not None:
            C = self.V[G].mean(1)
            use = np.bincount(ll, weights=np.asarray(only(C), float), minlength=nl) / np.maximum(np.bincount(ll, minlength=nl), 1) >= 0.5
            if not use.any():
                raise SepError('Bitte die Linie ganz über das Teil ziehen, das ab soll.')
        E, _a, _b = self._graph(f)
        cut_e = np.zeros(len(E), bool)
        ke = E[:, 0].astype(np.int64) * len(self.V) + E[:, 1]
        cut_e = np.isin(ke, np.unique(k[use[ll[t]]]))
        w = bigmesh.tri_sum(F, self._areas()[f], len(self.V))
        rep = np.arange(len(self.V))
        for lp in self._loops_of(pid):
            rep[lp] = lp[0]
        u, v = np.r_[E[~cut_e, 0], rep], np.r_[E[~cut_e, 1], np.arange(len(self.V))]
        _n, cc = bigmesh.comps(len(self.V), u, v)
        x = np.zeros(len(self.V), bool)
        ue = E[cut_e]
        side = np.where(d[ue[:, 0]] > 0, ue[:, 0], ue[:, 1]), np.where(d[ue[:, 0]] > 0, ue[:, 1], ue[:, 0])
        P, Q = np.unique(cc[side[0]]), np.unique(cc[side[1]])
        if len(np.intersect1d(P, Q)):
            raise SepError('An dieser Linie hängt das Teil noch an einer anderen Stelle fest.')
        W = np.bincount(cc, weights=w)
        x = np.isin(cc, P if W[P].sum() <= W[Q].sum() else Q) & (w > 0)
        return np.where(x, 1.0, -1.0) * np.abs(d)

    def _graph(self, f):
        """Kanten der Dreiecke f: (E, Dreieck a, Dreieck b oder -1)"""
        return bigmesh.edge_pairs(self.F[f], len(self.V))[:3]

    def _part(self, pid):
        """Dreiecke des Teils pid: (ihre Nummern, ihre Ecken, die Punkte aufsteigend); gemerkt fuer die zuletzt benutzten Teile"""
        L = self.__dict__.setdefault('_parts', [])
        for k in list(L):
            if k[0] == pid and k[1] is self.F and k[2] is self.lab:
                return k[3:]
        f = np.flatnonzero(self.lab == pid)
        F = self.F if len(f) == len(self.F) else self.F[f]
        k = pid, self.F, self.lab, f, F, bigmesh.compact(F, len(self.V))[0]
        L[:] = [k] + [k for k in L if k[1] is self.F and k[2] is self.lab][:1]
        return k[3:]

    def _loops_of(self, pid):
        return [j.loop for j in self.joints if pid in (j.a, j.b)]

    def region(self, m, pid):
        """Gewuenschter Bereich (bool je grobem Knoten) im Teil pid -> bool je Punkt, ein Stueck, vorhandene Verbindungen ganz auf einer Seite"""
        return self.tidy(np.asarray(m, bool)[self.lb], self._part(pid)[0], pid)

    def tidy(self, x, f, pid):
        pf, F, used = self._part(pid)
        if f is not pf and len(f) != len(pf):
            F = self.F[f]
            used = bigmesh.compact(F, len(self.V))[0]
        nv = len(self.V)
        x = x.copy()
        a = b = None                                              # jede vorhandene Naht zaehlt als ein einziger Punkt
        L = self._loops_of(pid)
        if L:
            a, b = np.concatenate(L), np.concatenate([np.full(len(lp), lp[0]) for lp in L])
            for lp in L:
                x[lp] = x[lp].mean() > 0.5
        n, cc = bigmesh.tri_comps(F, nv, x, a, b)
        side = np.zeros((2, n), bool)
        y, c = x[used], cc[used]
        side[0, c[y]] = side[1, c[~y]] = True
        if (side.sum(1) == 1).all():
            return x                                              # beide Seiten sind schon je ein Stueck
        w = bigmesh.tri_sum(F, self._areas()[f], nv)
        for side in (True, False):
            if not side:
                _n, cc = bigmesh.tri_comps(F, nv, x, a, b)
            on = (x == side) & (w > 0)
            if not on.any():
                return x
            s = np.bincount(cc, weights=w * on)
            x[on & (cc != int(np.argmax(s)))] = not side
        return x

    def trace(self, x, pid, width=2.6, snap=True, shun=None, even=False, bar=None):
        """Naht auf dem vollen Netz genau in die Falte legen. x = bool je Punkt -> psi je Punkt (> 0: Teil). bar: grobe Knoten, die nie zum Teil kommen"""
        fi, F, used = self._part(pid)
        s = bigmesh.tri_count(F, x)
        mix = (s > 0) & (s < 3)
        if not mix.any():
            raise SepError('Die Auswahl umfasst das ganze Teil.')
        psi = np.where(x, 1.0, -1.0)
        h = max(np.sqrt(self.skin.tot / self.skin.nn), self.skin.el)      # Groesse eines groben Knotens
        R = max(width * h, (6.0 if even else APART + 2.0) / self.scale) if even or shun is not None else width * h
        for turn in ((True, False) if snap else (False,)):        # erst der kleinste Schnitt, dann glaetten
            s = bigmesh.tri_count(F, x)
            rim = self.V[F[(s > 0) & (s < 3)]].mean(1)
            r = R if turn else max(1.3 * h, 4 * self.skin.el)
            tree = cKDTree(rim)
            q = self._around(used, rim, r / 0.45)
            d = tree.query(self.V[q], distance_upper_bound=r / 0.45, workers=-1)[0]
            if not turn:                                          # kleiner Fleck: nur schmal glaetten, sonst schrumpft er
                deep = float(d[x[q]].max(initial=0.0)) if len(q) == len(used) or x[q].sum() == x[used].sum() else np.inf
                r = min(r, max(0.45 * deep, 1.5 * self.skin.el))
            near = np.zeros(len(self.V), bool)
            near[q[d < r]] = True
            f = fi[bigmesh.tri_count(F, near) > 0]
            E, fa, fb = self._graph(f)
            T = self.V[self.F[f]]
            C = T.mean(1)
            dl = np.linalg.norm(C[fa] - C[fb], axis=1)
            nod = bigmesh.compact(self.F[f], len(self.V))[0]
            ix = np.full(len(self.V), -1, np.int64)
            ix[nod] = np.arange(len(nod))
            for lp in self._loops_of(pid):                        # vorhandene Naht = ein einziger Knoten
                q = lp[ix[lp] >= 0]
                if len(q):
                    ix[q] = ix[q[0]]
            a, b = ix[E[:, 0]], ix[E[:, 1]]
            keep = a != b
            a, b, dl = a[keep], b[keep], dl[keep]
            hh = np.maximum(self.H[E[keep, 0]], self.H[E[keep, 1]])
            w = dl.copy() if even else dl * seams.cost(hh)        # even: der kuerzeste Weg, egal ob Falte
            if shun is not None:
                w = w * (1.0 + 25.0 * np.maximum(0.0, 1.0 - cKDTree(shun).query(self.V[E[keep, 0]], workers=-1)[0] * self.scale / APART))
            m = x[nod].copy()
            band = near[nod].copy()
            if bar is not None:
                band &= ~bar[self.lb[nod]] | m
            for lp in self._loops_of(pid):                        # eine vorhandene Naht wechselt nur als Ganzes die Seite
                q = lp[ix[lp] >= 0]
                if len(q) and (not turn or len(q) < len(lp) or not band[ix[q]].all()):
                    band[ix[q[0]]] = False
            rm = np.unique(np.r_[a[m[a] != m[b]], b[m[a] != m[b]]])
            if not len(rm):
                raise SepError('Diese Naht lässt sich hier nicht schneiden.')
            _n, cc = bigmesh.comps(len(nod), a, b)                # nur was mit der Naht zusammenhaengt (nicht die Rueckseite duennen Stoffs)
            band &= np.isin(cc, np.unique(cc[rm]))
            if turn:
                y = seams.Skin._mincut(m, band, a, b, w)
                x = x.copy()
                x[nod] = y[ix[nod]]
                x = self.tidy(x, fi, pid)
                continue
            el = np.linalg.norm(self.V[E[keep, 0]] - self.V[E[keep, 1]], axis=1)
            k = np.maximum(w, 1e-9 * w.max()) / np.maximum(el, 1e-9)      # Falten leiten schlecht: dort faellt die Spannung ab
            n = len(nod)
            W = sp.coo_matrix((np.r_[k, k], (np.r_[a, b], np.r_[b, a])), shape=(n, n)).tocsr()
            free = np.flatnonzero(band & (np.bincount(np.r_[a, b], minlength=n) > 0))
            if not len(free):
                break
            val = np.where(m, 1.0, -1.0)
            L = (sp.diags(np.asarray(W.sum(1)).ravel() + 1e-12) - W).tocsr()[free]
            fx = np.ones(n, bool)
            fx[free] = False
            rhs = -(L[:, np.flatnonzero(fx)] @ val[fx])
            val[free] = sla.splu(L[:, free].tocsc(), permc_spec='MMD_AT_PLUS_A', diag_pivot_thresh=0.0, options=dict(SymmetricMode=True)).solve(rhs)
            psi = np.where(x, 1.0, -1.0)
            psi[nod] = val[ix[nod]]
        return psi

    def _around(self, used, P, r):
        """Welche Punkte used liegen im Kasten um P, der rundum r groesser ist?"""
        X, lo, hi = self.V, P.min(0) - r, P.max(0) + r
        for k in range(3):
            c = X[used, k]
            used = used[(c >= lo[k]) & (c <= hi[k])]
        return used

    # ------------------------------------------------------------------ Schneiden
    def cut(self, psi, pid, opt=None, name=None, flat=False, keep=(), legs=None, push=None):
        """Teil pid entlang psi = 0 trennen; psi > 0 wird das neue Glied. -> Nummer des neuen Teils. Vorher mark() aufrufen.
        keep = [(Mitte, Richtung, Radius, Tiefe)]: dort soll spaeter ein Verbinder hinein, die Schnittflaeche weicht aus
        legs: Vorschlag "Sockel mit Beinen" - alle Stellen in eine Richtung stecken, an jedem Bein ein Verbinder; push = feste Steckrichtung (ways_out)"""
        fi = np.flatnonzero(self.lab == pid)
        s = (psi > 0)[self.F[fi]].sum(1)
        if not ((s > 0) & (s < 3)).any():
            raise SepError('Der Schnitt trifft das Teil nicht.')
        opt = dict(OPT, **(opt or {}))
        way = None
        if not flat:
            psi, way = self.settle(psi, pid, opt, keep, legs, push)
            psi = self._trim(psi, pid, way)
        V2, F2, src, (a, b, t), loops, up = self._halves(psi, fi)
        new = self.count
        F = np.concatenate([self.F[self.lab != pid], F2])
        lab = np.concatenate([self.lab[self.lab != pid], np.where(up, new, pid).astype(np.int32)])
        ssrc = np.concatenate([self.src[self.lab != pid], self.src[fi][src]])
        cells = self.pieces[pid].cells
        areas = [np.linalg.norm(cut.area_vector(V2[lp])) for lp in loops]
        z = self.scale
        X, leans = self._skins(V2, F2, up, loops, way)
        self._check_films(V2, loops, X, cells)
        ca, old, S = self._cells(pid, V2, F2, up, loops, X)
        cb = cells & ~ca
        if ca.sum() < 8 or cb.sum() < 8:
            raise SepError('Das Teil wäre zu klein.')
        self.V, self.F, self.lab, self.src = V2, F, lab, ssrc
        self.H = np.concatenate([self.H, self.H[a] + (self.H[b] - self.H[a]) * t])
        self.lb = np.concatenate([self.lb, self.lb[a]])
        self.splits = self.splits + [(a, b, t)]
        self.count += 1
        self.gcount += 1
        for (j, _sd), u in zip(old, S):
            if u:
                if j.a == pid:
                    j.a = new
                else:
                    j.b = new
        p = Piece()
        p.id, p.name, p.color, p.off, p.cells, p.mesh = new, name or '', COLORS[(new - 1) % len(COLORS)], None, ca, None
        p.stand = legs is not None
        self.pieces[new] = p
        q = self.pieces[pid]
        q.cells, q.mesh = cb, None
        for i in np.argsort(-np.array(areas), kind='stable'):     # die groesste Schnittflaeche traegt den Verbinder
            lp = loops[i]
            j = Joint()
            self.jcount += 1
            j.id, j.group, j.loop, j.a, j.b, j.opt = self.jcount, self.gcount, lp, new, pid, opt
            j.plug, j.caps, j.main, j.note, j.flat, j.inner = None, None, i == int(np.argmax(areas)), '', flat, None
            j.way, j.lean, j.keep = way if leans[i] else None, leans[i] or None, keep
            j.push = way if legs is not None and len(loops) > 1 else push      # Sockel mit Beinen: die gemeinsame Richtung gilt auch ohne Hoehenfeld
            j.sides = [cut.area_vector(V2[q]) for k, q in enumerate(loops) if k != i] if j.main else ()
            j.peg = j.main or legs is not None and areas[i] > PEG * max(areas)
            self.joints.append(j)
            self.fit(j)
        return new

    def _wide(self):
        """Lohnt es, Stellen in einem eigenen Ausschnitt zu rechnen?"""
        return not self.patch and len(self.F) > near.BIG

    def cut_detail(self, psi, pid, opt=None, name=None, deep=inlay.DEEP, tol=inlay.TOL, way=None, clean=False, whole=False, how='any'):
        """Kleines Detail (Auge, Emblem, Schnalle) entlang psi = 0 herausloesen, ohne Verbinder: Es reicht deep mm in die Figur hinein und steckt in einer
        passenden Tasche. way = feste Steckrichtung (sonst wird sie gesucht); clean: psi hat keine Kruemel; whole: auch bei grossen Figuren mit dem ganzen
        Netz rechnen; how (nur mit way): 'foot' = nur mit Fuss, 'flush' = nur glatt aufliegend. -> Nummer des neuen Teils. Vorher mark() aufrufen."""
        fi = np.flatnonzero(self.lab == pid)
        T = self.F[fi]
        s = bigmesh.tri_count(T, psi > 0)
        if not ((s > 0) & (s < 3)).any():
            raise SepError('Der Schnitt trifft das Teil nicht.')
        if not clean:
            psi = self._whole_psi(psi, fi, SPOT)
        if way is None:
            self.slim = False
            c = bigmesh.tri_comps(T, len(self.V), psi > 0)[1]
            T = T[bigmesh.tri_count(T, psi > 0) == 3]
            n = np.bincount(c[T[:, 0]], minlength=int(c.max()) + 1) if len(T) else np.zeros(1, int)
            if (n > 0).sum() > (0 if self._wide() and not whole else 1):
                return self._detail_many(psi, c, np.argsort(-n)[:(n > 0).sum()], pid, opt, name, deep, tol)
            r, self.tried = None, []
            for r in self._clears(psi, fi, deep)[:1]:
                if r[2] >= 0.9:
                    break
                back = self._state()                              # ein gutes Stueck haengt hinter anderem fest: gleich gerade und ohne das Verdeckte
                try:
                    return self._detail_clear(r, pid, opt, name, deep, tol)
                except SepError:
                    self._restore(back)
                    self.tried.append(r[2])
        V2, F2, src, (a, b, t), loops, up = self._halves(psi, fi)
        z = self.scale
        new, j = self.count, Joint()
        j.id, j.group, j.a, j.b = self.jcount + 1, self.gcount + 1, new, pid
        j.opt, j.detail = dict(OPT, **(opt or {}), kind='none', tol=float(tol)), True
        j.loop, j.rings, j.deep, j.want = np.concatenate(loops), [len(q) for q in loops], float(deep), float(deep)
        j.plug, j.caps, j.main, j.note, j.flat, j.inner, j.way, j.lean, j.keep, j.push, j.sides, j.peg = None, None, True, '', False, None, None, None, (), None, (), False
        j.pull = way
        back = self._state()
        try:
            if how == 'flush':
                raise NoFoot('')
            self._inlay(j, V2 * z, F2, up)
        except NoFoot:
            return self._detail_other(psi, pid, fi, opt, name, back, deep, tol, way, how)
        old = [(k, 'part' if k.a == pid else 'body') for k in self.joints if pid in (k.a, k.b)]
        S = up[self._first_face(F2, len(V2), [k.loop for k, _s in old])] if old else []
        cells = self.pieces[pid].cells
        ca = cut.cells_of(self.grid, *self._close(V2, F2[up], [], [(j, 'part')] + [q for q, u in zip(old, S) if u]))[0] & cells
        rest = self.lab != pid
        F = np.concatenate([self.F[rest], F2])
        self.lab = np.concatenate([self.lab[rest], np.where(up, new, pid).astype(np.int32)])
        self.src = np.concatenate([self.src[rest], self.src[fi][src]])
        self.V, self.F = V2, F
        self.H = np.concatenate([self.H, self.H[a] + (self.H[b] - self.H[a]) * t])
        self.lb = np.concatenate([self.lb, self.lb[a]])
        self.splits = self.splits + [(a, b, t)]
        self.count, self.gcount, self.jcount = self.count + 1, j.group, j.id
        for (k, _sd), u in zip(old, S):
            if u:
                if k.a == pid:
                    k.a = new
                else:
                    k.b = new
        p = Piece()
        p.id, p.name, p.color, p.off, p.cells, p.mesh = new, name or '', COLORS[(new - 1) % len(COLORS)], None, ca, None
        self.pieces[new] = p
        q = self.pieces[pid]
        q.cells, q.mesh = cells & ~ca, None
        self.joints.append(j)
        if not self.loose(new, pid):
            self._restore(back)
            return self._detail_other(psi, pid, fi, opt, name, back, deep, tol, way, how)
        if way is None and (j.plug.depth > inlay.block(deep) or self.clash[2] > 0.03):      # nur stark gekippt (das wird ein Klotz) oder weiter vorn
            now, hits = self._state(), self.clash[2] > 0.03       # ist etwas im Weg: lieber gerade und ohne das Verdeckte
            self._restore(back)
            try:
                r = r or self._clear(psi, fi, deep, 0.05, True)
                if r is None:
                    raise NoFoot('')
                return self._detail_clear(r, pid, opt, name, deep, tol)
            except SepError:
                if clean and hits:                                # eine von vielen Stellen: Was sich nicht einsetzen laesst, bleibt lieber an der Figur
                    self._restore(back)
                    raise NoFoot(self._why())
                self._restore(now)
        self._detail_note(new)
        return new

    def _detail_many(self, psi, c, order, pid, opt, name, deep, tol):
        """Mehrere getrennte Stellen (Nummer je Punkt in c) als EIN Teil: Jede bekommt ihren eigenen Fuss und geht in ihrer eigenen Richtung heraus. Was sich
        nicht herausnehmen laesst, bleibt an der Figur (missed = seine Punkte)"""
        new, at, miss = None, len(self.splits), []
        n0, todo, most = len(psi), order, 0.0
        tell, self.tell = self.tell, None                         # die Stuecke einer einzelnen Stelle zaehlen nicht mit
        if self._wide():                                          # grosse Figur: jede Stelle im eigenen Ausschnitt; was dort nicht geht, folgt unten
            new, miss, todo = many.cut(self, psi, c, order, pid, opt, name, deep, tol, tell)
        for nr, k in enumerate(todo):
            if tell is not None:
                tell(len(order) - len(todo) + nr + 1, len(order))
            x = np.where(c == k, psi, np.minimum(psi, -1e-3))
            for p, q, t in self.splits[at:]:                      # Punkte, die durch die vorigen Schnitte dazukamen
                x = np.concatenate([x, x[p] + (x[q] - x[p]) * t])
            x[n0:] = np.minimum(x[n0:], -1e-3)
            back = self._state()
            try:
                i = self.cut_detail(x, pid, opt, name, deep, tol, clean=True, whole=True)
                size = self.bulk(i)
                most = max(most, size)
                if size < min(CRUMB[0], CRUMB[1] * most):
                    self._restore(back)
                    raise SepError('Diese Stelle ist zu klein.')
            except SepError as ex:
                miss.append((np.flatnonzero((c == k) & (psi > 0)), ex))
                continue
            if new is None:
                new = i
                continue
            self.lab = np.where(self.lab == i, new, self.lab).astype(np.int32)
            for j in self.joints:
                j.a, j.b = (new if j.a == i else j.a), (new if j.b == i else j.b)
                j.main = j.main and not (j.detail and j.a == new and j is not next(q for q in self.joints if q.a == new and q.detail))
            p, q = self.pieces[new], self.pieces.pop(i)
            p.cells, p.mesh = p.cells | q.cells, None
        if new is None:
            raise miss[0][1]
        self.missed = [q for q, _ex in miss]
        self._detail_note(new)
        return new

    def bulk(self, a):
        """Rauminhalt des Teils a in mm3"""
        V, F = self.mesh(a)
        n, _a, c = bigmesh.tri_shape(V, F)
        return abs(float((n * (c - V[F[0, 0]])).sum())) / 6.0 * self.scale ** 3

    def _own(self, j):
        """Dreiecke des Details, die zur Verbindung j gehoeren (bei getrennten Stuecken nur seines)"""
        m = self.lab == j.a
        J = [k for k in self.joints if k.a == j.a and k.detail]
        if len(J) > 1 or len(J) == 1 and J[0] is not j:
            c = bigmesh.tri_comps(self.F[m], len(self.V), np.ones(len(self.V), bool))[1]
            m[m] = c[self.F[m][:, 0]] == c[j.loop[0]]
        return m

    def isles(self, a, side='part'):
        """Getrennte Stuecke eines Details -> [(seine Verbindungen, V, F geschlossen)]; bei den meisten eines. side='body': mit dem Boden der Tasche
        statt mit seinem Fuss, also alles, was es dem Koerper nimmt"""
        J = [j for j in self.joints if j.a == a and j.detail]
        if side == 'body':
            J = [j for j in J if j.caps is not None]
        elif len(J) < 2:
            return [(J,) + tuple(self.mesh(a))]
        f = self.lab == a
        c = bigmesh.tri_comps(self.F[f], len(self.V), np.ones(len(self.V), bool))[1]
        L = {}
        for j in J:
            L.setdefault(int(c[j.loop[0]]), []).append(j)
        if side == 'body':
            return [(Q,) + self._close(self.V, self.F[f][c[self.F[f][:, 0]] == k], [(j.loop, j.caps[side], True) for j in Q],
                                       [(j, side) for j in self.joints if j.b == a and int(c[j.loop[0]]) == k]) for k, Q in L.items()]
        if len(L) < 2:
            return [(J,) + tuple(self.mesh(a))]
        V, F, out = self.V, self.F[f], []
        for j in J:
            if j.move is not None:
                V = V.copy() if V is self.V else V
                V[j.move[0]] = j.move[1]
        for k, Q in L.items():
            old = [(j, 'part') for j in Q] + [(j, 'body') for j in self.joints if j.b == a and int(c[j.loop[0]]) == k]
            out.append((Q,) + self._close(V, F[c[F[:, 0]] == k], [], old))
        return out

    def _detail_clear(self, r, pid, opt, name, deep, tol, how='foot'):
        """Detail ohne das, was verdeckt ist (r von _clear), gerade heraus; how wie bei cut_detail"""
        F = self.F[self.lab == pid]
        c, t = bigmesh.tri_comps(F, len(self.V), r[0] > 0)[1], bigmesh.tri_count(F, r[0] > 0) == 3
        n = np.bincount(c[F[t][:, 0]], minlength=int(c.max()) + 1) if t.any() else np.zeros(1, int)
        if (n > 0).sum() > 1:                                     # etwas davor teilt das Fenster in mehrere sichtbare Stuecke
            new = self._detail_many(r[0], c, np.argsort(-n)[:(n > 0).sum()], pid, opt, name, deep, tol)
        else:
            new = self.cut_detail(r[0], pid, opt, name, deep, tol, r[1], how=how)
        for j in self.joints:
            if j.a == new and j.b == pid:
                j.left = r[2]
        self._detail_note(new)
        return new

    def _detail_other(self, psi, pid, fi, opt, name, back, deep, tol, way, how):
        """Der gerade Einsatz ging nicht. Haengt die Stelle nur hinter anderen Teilen der Figur fest (Fensterscheibe hinter Masswerk), bleibt das
        Verdeckte an der Figur und der Rest wird ein Einsatz; sonst eine Schale. Erst wenn beides nicht geht, liegt das Detail nur glatt auf"""
        if way is not None:                                       # Steckrichtung steht fest: ein Fuss, der an Stellen ohne Platz auslaeuft
            return self._detail_shell(psi, pid, fi, opt, name, back, deep, tol, way, how)
        R, tried = self._clears(psi, fi, deep, 0.05), self.tried
        todo = R[:1] + [None]
        if R and R[0][2] <= LEFT[0] and R[0][3] <= FACE:          # sonst zeigt fast alles nach vorn: dann ist es keine Schale
            todo.reverse()
        for L in (todo, R[1:]):
            for kind in ('foot', 'flush'):
                for r in L:
                    if kind == 'foot' and r is not None and r[2] in tried:
                        continue
                    try:
                        if r is None:
                            return self._detail_shell(psi, pid, fi, opt, name, back, deep, tol, None, kind)
                        return self._detail_clear(r, pid, opt, name, deep, tol, kind)
                    except SepError:
                        self._restore(back)
        raise NoFoot(self._why(psi, fi))

    def _clears(self, psi, fi, deep, least=LEFT[0]):
        """Wie _clear, als Liste (beste zuerst): Ueberhaengt die Markierung sich selbst (freistehender Stein in einer Fassung), zaehlt erst nur, was hinter
        anderen Teilen liegt. Laeuft sie rund um die Figur (Guertel), geht das nicht; dann zaehlt auch das, was sie selbst verdeckt"""
        a, b = (self._clear(psi, fi, deep, least, own=k) for k in (True, False))
        return [r for r in ((b, a) if a is not None and b is not None and b[2] > a[2] + OVER else (a,)) if r is not None]

    def _clear(self, psi, fi, deep, least=LEFT[0], free=False, own=True):
        """Haengt die Markierung stellenweise hinter anderen Teilen der Figur fest? -> (beschnittene Markierung, Steckrichtung, uebriger Anteil,
        Anteil der Flaeche, die in diese Richtung zeigt) oder None. free: auch wenn nichts im Weg ist (gerade heraus); own wie bei near.hidden"""
        F, V = self.F[fi], self.V * self.scale
        up = bigmesh.tri_count(F, psi > 0) >= 2
        if not up.any():
            return None
        n, ar, _c = bigmesh.tri_shape(V, F[up])
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
        d = near.way(n, ar)
        r = near.clear(V, F, up, psi, d, deep + 3.2, own=own)     # so weit prueft auch session.check
        if r is not None and free and r[1] >= LEFT[1]:
            r = psi, 1.0
        elif r is None or not least < r[1] < LEFT[1]:
            return None
        return r[0], d, r[1], float(ar[n @ d > 0.3].sum() / ar.sum())

    def _detail_shell(self, psi, pid, fi, opt, name, back, deep, tol, way=None, how='any'):
        """Stark gewoelbtes Detail oder mehrere Stellen: gleichmaessig dicke Schale, notfalls nur glatt aufliegend (how wie bei cut_detail). Es muss frei
        sitzen und herausgehen"""
        if how == 'any':
            try:
                return self._detail_shell(psi, pid, fi, opt, name, back, deep, tol, way, 'foot')
            except SepError:
                how = 'flush'
        if how == 'flush':
            F, V = self.F[fi], self.V * self.scale
            n, ar, _c = bigmesh.tri_shape(V, F[bigmesh.tri_count(F, psi > 0) >= 2])
            psi = near.even(V, F, psi, near.way(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30), ar) if way is None else way)
        try:
            new = self.cut(self._whole_psi(psi, fi, SPOT), pid, dict(opt or {}, kind='none', tol=float(tol)), name, flat=True)
        except SepError:
            new = None
        for j in self.joints if new is not None else ():
            if j.a == new and j.b == pid:
                j.detail, j.want, j.pull = True, float(deep), way
        if new is not None and self.fit_detail(new, how):
            return new
        self._restore(back)
        raise NoFoot(self._why())

    def _why(self, psi=None, fi=None):
        """Warum laesst sich das Detail nicht heraustrennen? psi = Markierung, fi = Dreiecke des Teils: dann zaehlt auch, wie dick die Figur dahinter ist"""
        if not self.slim and psi is not None:
            T = self.F[fi][bigmesh.tri_count(self.F[fi], psi > 0) == 3]
            if len(T):
                T = T[::max(1, len(T) // 2000)]
                n, ar, _c = bigmesh.tri_shape(self.V, T)
                n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
                X, in_ = self.V[T].mean(1) * self.scale, np.ones(len(T), bool)
                for t in np.arange(0.6, SHEET + 0.1, 0.3):
                    in_ &= self._in(X - t * n)
                self.slim = float(ar[~in_].sum()) > 0.5 * float(ar.sum())
        return SLIM if self.slim else AROUND

    def _in(self, X):
        """Liegen die Punkte X (mm) in der Figur? (an den Wuerfeln gemessen)"""
        A, o, h = self._phi()
        return ndi.map_coordinates(A, ((X - o) / h).T, order=1, mode='constant', cval=-9.0) > 0

    def fit_detail(self, a, how='any'):
        """Fuss des Details a neu bauen (want = gewuenschte Tiefe, opt = Spiel): so tief, wie es frei sitzt und sich herausziehen laesst -> ging es?
        how wie bei cut_detail"""
        good = True
        for J in [q[0] for q in self.isles(a)]:                   # jedes getrennte Stueck fuer sich
            for f in ((1.0, 0.6, 0.35) if how != 'flush' else ()) + ((0.0,) if J[0].flat and how != 'foot' else ()):
                for j in J:
                    j.deep, j.move = (j.want * f, None) if f else (None, None)
                    self.fit(j)
                if how == 'foot' and any(j.move is None for j in J):
                    continue
                if self.loose(a, J[0].b, J[0]):
                    break
            else:
                good = False
        if good:
            self._detail_note(a)
        else:
            for j in self.joints:
                if j.a == a and j.detail:
                    j.note = 'stuck'
        return good

    def _detail_note(self, a):
        """Hinweis zum Detail a: zu fein zum Drucken, liegt nur glatt auf, nur flach eingelassen"""
        J = [j for j in self.joints if j.a == a and j.detail]
        V, F = self.mesh(a)
        A = V[F] * self.scale
        n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        thin = 2.0 * abs(float(np.einsum('ij,ij->i', A[:, 0], n).sum()) / 6.0) / max(0.5 * float(np.linalg.norm(n, axis=1).sum()), 1e-9)
        for j in J:
            j.note = 'tiny' if thin < TINY else 'flat' if j.move is None else 'shallow' if j.plug.depth < min(1.0, 0.7 * j.want) else 'behind' if j.left < 0.9 else ''

    def _shell(self, j):
        """Schale des stark gewoelbten Details j: die glatte Schnittflaeche wird um seine Tiefe in die Figur versetzt, am besten gerade in Steckrichtung"""
        z, g = self.scale, self.grid
        Y, T = j.caps['body']
        V, own = self.V * z, self.F[self._own(j)]
        n, ar, _c = bigmesh.tri_shape(V, own)
        d = near.way(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30), ar) if j.pull is None else j.pull
        room, solid = self._room(j, V), (self.pieces[j.b].cells | self.pieces[j.a].cells, g.o * z, g.h * z)
        j.move = None
        for way, front in ((d, False), (d, True), (None, False))[:None if j.pull is None else 2]:
            q = cut.film(V[j.loop], None, self._phi(), None, d) if front else (Y * z, T)      # von vorn gesehen ein Hoehenfeld: faltet sich nicht
            if q is None:
                continue
            r = inlay.shell(V, np.unique(own), j.loop, *q, room, solid, j.deep, j.opt['tol'], way)
            if r.deep >= 0.35 and r.rough <= 0.05 + 0.07 * j.deep / j.want:      # ein flacher Fuss mit duennen Stellen lohnt nicht
                break
        else:                                                     # keine saubere Schale moeglich: diese Stelle liegt nur glatt auf
            return
        if way is not None:
            j.plug.d, j.plug.u = d, cut.frame(d)[0]
        j.caps = dict(part=(r.part[0] / z, r.part[1]), body=(r.body[0] / z, r.body[1]), pin=None)
        j.move = r.move[0], r.move[1] / z
        j.plug.depth, j.plug.tol = r.deep, r.tol

    def loose(self, a, b, only=None):
        """Sitzt Teil a frei in Teil b und laesst es sich in Steckrichtung herausziehen? (Volumenrechnung) only: nur das Stueck mit dieser Verbindung"""
        import manifold3d as mf
        J, V, F = next(q for q in self.isles(a) if only is None or only in q[0])
        A = near.solid(np.asarray(V, float) * self.scale, F)
        if A is None:
            return False
        J = [j for j in J or self.joints if j.a == a and j.b == b and j.plug is not None]
        pad = max(4.0, J[0].plug.depth + 4.0)
        lo, hi = np.split(np.array(A.bounding_box()), 2)          # nur die Umgebung des Teils rechnen
        B, _none = near.around(*self.mesh(b), lo - pad, hi + pad, self.scale)
        if B is None:
            return False
        B = B ^ mf.Manifold.cube(tuple(hi - lo + 2 * pad)).translate(tuple(lo - pad))
        v = max(A.volume(), 1e-9)

        for f in self.others:                                     # die Fuesse zweier Nachbarn stossen nicht aneinander
            if (f.box[0] < hi).all() and (f.box[1] > lo).all() and (A ^ near.solid(f.V, f.F)).volume() > 0.002 * v:
                self.clash = 1.0, 1.0, 1.0
                return False
        for k in {k.a for k in self.joints if k.detail and k.b == b and k.a != a and k.a in self.pieces}:
            f = self.F[self.lab == k]
            P = np.concatenate([self.V[f].reshape(-1, 3)] + [j.caps['part'][0] for j in self.joints if j.a == k and j.caps is not None]) * self.scale
            if (P.min(0) < hi).all() and (P.max(0) > lo).all() and (A ^ near.solid(self.mesh(k)[0] * self.scale, self.mesh(k)[1])).volume() > 0.002 * v:
                self.clash = 1.0, 1.0, 1.0
                return False

        def pull(d, way=(0.7, 2.0)):
            return max(abs((A.translate(tuple(d * s)) ^ B).volume()) / v for s in way)
        few = min(FEW[0], FEW[2] / v), min(FEW[1], FEW[3] / v)    # ein grosses Detail darf nicht an einer Stelle durchbrechen
        sit = abs((A ^ B).volume()) / v
        d = J[0].plug.d
        best = pull(d), d
        if sit < few[0] and best[0] > 0.67 * few[1] and J[0].flat:      # in eine andere Richtung heraus?
            u = sum(cut.area_vector(self.V[j.loop]) for j in J)
            for q in [w for w in (u, -u) if w @ d > 0] + list(inlay.tilts(d)):
                q = q / np.linalg.norm(q)
                best = min(best, (pull(q), q), key=lambda x: x[0])
                if best[0] < 0.33 * few[1]:
                    break
            for j in J:
                j.plug.d, j.plug.u = best[1], cut.frame(best[1])[0]
        if sit < few[0] and best[0] < few[1] and J[0].detail and J[0].plug.kind == 'none' and self._through(J, B):
            self.clash, self.slim = (1.0, 1.0, 1.0), True
            return False
        k = J[0].plug.depth
        self.clash = sit, best[0], pull(best[1], (0.5 * k, k, k + 1.5, k + 3.0)) * FEW[1] / few[1]      # das letzte: weiter vorn ist etwas im Weg
        return sit < few[0] and best[0] < few[1]

    def _through(self, J, B):
        """Bleibt hinter den Details J stellenweise weniger als BACK mm Figur stehen? B = Koerper (Volumen in mm)"""
        out, all_ = self._behind(J, B)
        return out > 0.1 * all_

    def _behind(self, J, B):
        """Platte von BACK mm hinter dem Boden der Taschen -> (was davon nicht im Koerper B liegt, alles) in mm³. Ein Loch in einen Hohlraum der Figur, hinter
        dem gleich wieder Figur kommt, sieht niemand; es zaehlt nicht"""
        out, all_ = 0.0, 1e-9
        for j in J:
            Y, T = j.caps['body']
            if j.move is not None:
                T = T[(T >= len(j.loop)).all(1)]                  # nur der Boden, nicht die Waende
            V, F, ar = inlay.plate(np.concatenate([self.V[j.loop], Y]) * self.scale, T, BACK)
            S = near.solid(V, F)
            if S is None:
                continue
            S, all_ = S - B, all_ + BACK * ar
            gone = abs(S.volume())
            if gone > 0.05 * BACK * ar:
                M = S.to_mesh()
                X = np.asarray(M.vert_properties)[:, :3][np.asarray(M.tri_verts)]
                w = np.linalg.norm(np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0]), axis=1)
                X, back = X.mean(1), np.zeros(len(X), bool)
                for t in np.arange(0.6, NEXT, 0.4):
                    back |= self._in(X - t * j.plug.d)
                gone *= float(w[~back].sum() / max(w.sum(), 1e-12))
            out += gone
        return out, all_

    def _whole_psi(self, psi, fi, most=np.inf):
        """Kruemel und Nadelloecher aus der Auswahl nehmen: Jede Seite besteht nur aus Stuecken nennenswerter Groesse. Ab most mm2 bleibt jedes Stueck (bei
        Details ist auch das kleine Kleeblatt neben dem grossen Fenster gewollt)"""
        F, n = self.F[fi], len(self.V)
        psi = psi.copy()
        ar = bigmesh.tri_sum(F, self._areas()[fi] / 3, n)
        all_ = float(ar[psi > 0].sum())
        least = min(max(0.02 * all_, min(0.6 / self.scale ** 2, 0.15 * all_)), most / self.scale ** 2)      # unter 0.6 mm2 ist kein eigener Rand
        for sign in (1, -1):
            on = psi > 0 if sign > 0 else psi <= 0
            cc = bigmesh.tri_comps(F, n, on)[1]
            a = np.bincount(cc, weights=ar * on)
            c = bigmesh.tri_count(F, on)                          # nur Stuecke, die an die andere Seite grenzen
            e = F[(c > 0) & (c < 3)].ravel()
            drop = np.zeros(len(a), bool)
            k = cc[e[on[e]]]
            drop[k[a[k] < least]] = True
            if drop.any():
                bad = on & drop[cc]
                psi[bad] = -sign * np.maximum(np.abs(psi[bad]), 1e-3)
        return psi

    def _room(self, j, V):
        """Wie _phi, dazu die Taschen der anderen Details: Zwischen den Fuessen zweier Nachbarn bleibt Wand stehen. V in mm"""
        A, o, h = self._phi()
        g, z = self.grid, self.scale
        lo, hi = V[j.loop].min(0), V[j.loop].max(0)
        reach, new = 2 * j.deep + 3.0, None
        L = [(np.concatenate([self.V[k.loop], k.caps['body'][0]]) * z, k.caps['body'][1], self.pieces[k.a].cells, g) for k in self.joints
             if not (k is j or not k.detail or k.flat or k.caps is None or k.caps['body'] is None or not {j.a, j.b} & {k.a, k.b})]
        for P, T, cells, q in L + [(P, T, f.cells, f) for f in self.others for P, T in f.wells]:
            a, b = np.maximum(P.min(0) - 2.0, lo - reach), np.minimum(P.max(0) + 2.0, hi + reach)
            a, b = np.maximum(np.ceil((a - o) / h), 0).astype(int), np.minimum(np.floor((b - o) / h) + 1, A.shape).astype(int)
            if (a >= b).any():
                continue
            new = A.copy() if new is None else new
            box = tuple(slice(p, q) for p, q in zip(a, b))
            X = np.stack(np.meshgrid(*(np.arange(p, q) for p, q in zip(a, b)), indexing='ij'), 3) * h + o
            dist = cKDTree(cavity.dense(P, T, 0.5 * h)).query(X, workers=-1)[0]
            i = np.rint((X - q.o * z) / (q.h * z)).astype(int)
            on = ((i >= 0) & (i < np.array(cells.shape))).all(3)
            on[on] = cells[tuple(i[on].T)]
            new[box] = np.minimum(new[box], np.where(on, -dist, dist))
        return (A if new is None else new), o, h

    def _inlay(self, j, V=None, F=None, up=None):
        """Fuss und Tasche des Details j bauen (alles in echten mm)"""
        z = self.scale
        if V is None:
            own = self._own(j)
            k = own | (self.lab == j.b)
            V, F, up = self.V * z, self.F[k], own[k]
        g = self.grid
        try:
            r = inlay.make(V, F, up, j.lines(), self._room(j, V), (self.pieces[j.b].cells | (self.pieces[j.a].cells if j.a in self.pieces else False), g.o * z, g.h * z), j.deep, j.opt['tol'], force=j.id <= self.jcount, way=j.pull)
        except inlay.InlayError as e:
            self.slim |= e.args[0] == 'slim'
            raise NoFoot(self._why()) from e
        j.caps = dict(part=(r.part[0] / z, r.part[1]), body=(r.body[0] / z, r.body[1]), pin=None)
        j.move = r.move[0], r.move[1] / z
        P = V[j.loop]
        j.plug = cut.Plug(P.mean(0), r.d, cut.frame(r.d)[0], 1.0, r.deep, kind='none', tol=r.tol)
        if j.a in self.pieces:
            self.pieces[j.a].mesh = self.pieces[j.b].mesh = None
        return r

    def _halves(self, psi, fi):
        """Dreiecke fi entlang psi = 0 teilen -> (V, F, Herkunft, neue Ecken, Schleifen, Dreieck gehoert zum neuen Teil?)"""
        V, F, p, src, new, loops = cut.split(self.V, self.F[fi], psi)
        up = bigmesh.tri_count(F, p > 0) > bigmesh.tri_count(F, p < 0)
        up |= (bigmesh.tri_count(self.F[fi], psi > 0) == 3)[src]
        return V, F, src, new, loops, up

    def _cells(self, pid, V, F, up, loops, X):
        """Wuerfel des neuen Teils: mit glatten Schnittflaechen X geschlossen fuellen -> (Wuerfel, vorhandene Verbindungen, liegen sie im neuen Teil?)"""
        old = [(j, 'part' if j.a == pid else 'body') for j in self.joints if pid in (j.a, j.b)]
        S = up[self._first_face(F, len(V), [j.loop for j, _s in old])] if old else []
        A = self._close(V, F[up], [(lp, x, True) for lp, x in zip(loops, X)], [(j, sd) for (j, sd), u in zip(old, S) if u])
        return cut.cells_of(self.grid, *A)[0] & self.pieces[pid].cells, old, S

    def _phi(self):
        z = self.scale
        return (self.phi[0] * z, self.phi[1] * z, self.phi[2] * z) if z != 1.0 else self.phi

    def _taken(self, *pids):
        return [k.plug for k in self.joints if k.plug is not None and k.plug.kind != 'none' and {k.a, k.b} & set(pids)]

    @staticmethod
    def _over(P, d):
        """Liegt die Schleife so, dass sie sich als Hoehenfeld in Richtung d fassen laesst?"""
        a = cut.area_vector(P)
        ln = np.linalg.norm(a)
        return ln > 1.0 and a @ d > 0.55 * ln

    def settle(self, psi, pid, opt, keep=(), legs=None, push=None):
        """Grobe Naht in eine druckbare verwandeln: Steckrichtung suchen, eine glatte Flaeche durch die Naht legen, die Naht auf diese Flaeche
        schieben. Danach verhakt sich nichts, kein Rand ist messerscharf, keine Straehne steht ab. -> (psi, Steckrichtung oder None)"""
        r = self._tries(psi, pid, opt, keep, legs, push)
        if r[0] > 0.15:                                            # flach untergeschobenes Teil: in der Falte bleibt nur eine Messerschneide
            try:                                                  # -> dicht daneben quer durch, auf dem kuerzesten Weg
                q = self._tries(self.trace(psi > 0, pid, even=True, bar=None if legs is None else legs.bar), pid, opt, keep, legs, push)
            except SepError:
                q = r
            lost = max(0.0, review.seat(self, psi, pid) - review.seat(self, q[1], pid))      # quer ueber den Muskel statt an der Schulter: nur, wenn es viel bringt
            if q[0] < r[0] - 0.08 - 0.4 * lost and (legs is None or self._spots(q[1], pid) >= self._spots(r[1], pid)):      # Beine nicht wieder zu einer Naht verschmelzen
                r = q
        return r[1], r[2]

    def _beside(self, cells, pids):
        """Wuerfel der Teile pids, die das Teil mit den Wuerfeln cells beruehren, zusammen; None: keins"""
        out, box = None, ndi.find_objects(cells.astype(np.int8)) if pids else ()
        if box and box[0] is not None:
            at = tuple(slice(max(q.start - 3, 0), q.stop + 3) for q in box[0])
            m = ndi.binary_dilation(cells[at], iterations=2)
            for p in pids:
                c = self.pieces[p].cells
                if (c[at] & m).any():
                    out = c if out is None else out | c
        return out

    def _spots(self, psi, pid):
        """Zahl der Schnittstellen, die gross genug fuer einen eigenen Verbinder sind"""
        V, _F, _s, _n, loops, _u = self._halves(psi, np.flatnonzero(self.lab == pid))
        a = [np.linalg.norm(cut.area_vector(V[lp])) for lp in loops]
        return sum(q > PEG * max(a) for q in a)

    def _tries(self, psi, pid, opt, keep, legs=None, push=None):
        """-> (Guete, psi, Steckrichtung oder None): die beste von mehreren Moeglichkeiten, siehe _bad"""
        fi = np.flatnonzero(self.lab == pid)
        z = self.scale
        V2, F2, _src, _new, loops, up = self._halves(psi, fi)
        X = [cut.film(V2[lp], None, self.phi) for lp in loops]
        cells = self.pieces[pid].cells
        ca, old, S = self._cells(pid, V2, F2, up, loops, X)
        if ca.sum() < 8 or (cells & ~ca).sum() < 8:
            return 9.0, psi, None
        near = {j.b if j.a == pid else j.a for (j, _sd), u in zip(old, S) if not u}      # Nachbarn; was am neuen Teil steckt (Hand am Arm), geht mit ihm
        g, taken = self.grid.scaled(z), self._taken(pid) + self._zones(keep)
        av = [cut.area_vector(V2[lp]) for lp in loops]
        i = int(np.argmax([np.linalg.norm(a) for a in av]))
        more = []
        plug = cut.seat(g, V2[loops[i]] * z, ca, cells & ~ca, dict(opt, most=300.0 / (self.skin.size * z), ways=more), taken, push, sides=av[:i] + av[i + 1:],
                        beside=self._beside(ca, near))
        solid = sheet.without(cells, g, taken)
        old = psi > 0
        near, r, fl = self._way(old, fi, sheet.FAR / z)
        lens = [cut._length(V2[lp]) * z for lp in loops]
        skin = self._outside(fi)
        air = 0.0                                                 # Anteil, der durch Luft laeuft
        for lp, (Y, T) in zip(loops, X):
            A = np.concatenate([V2[lp], Y])[T] * z
            C = A.mean(1)
            w = np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1) * (cKDTree(V2[lp] * z).query(C)[0] > 1.5 * g.h)
            air += LUMP * sheet.bulge(C, 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1), skin)
            J = np.clip(np.rint((C - g.o) / g.h).astype(int), 0, np.array(cells.shape) - 1)
            air += 2.0 * float(w[~cells[J[:, 0], J[:, 1], J[:, 2]]].sum() / max(w.sum(), 1e-12)) * cut._length(V2[lp]) * z / sum(lens)
        best = [(self._bad(V2, F2, loops, X, None, [sheet.sides(V2[lp] * z, V2 * z, F2, up) for lp in loops]) + air, psi, None)]   # wie bisher: Naht genau in der Falte, Flaeche wie eine Seifenhaut
        ways = [plug.d]
        if legs is not None and len(loops) > 1:
            more = self._joint_way(av, ca, cells & ~ca, g)
            best[0] = (best[0][0] + (0.3 if more else 0.0),) + best[0][1:]      # die Seifenhaut achtet nicht auf die gemeinsame Richtung
            ways = more[:1] or ways                               # hoechstens drei, siehe unten: jede kostet viel Rechenzeit und Speicher
        for w in more:                                            # weitere Steckrichtungen, falls die erste keine saubere Kante gibt
            if len(ways) < 3 and max(w @ q for q in ways) < 0.94:
                ways.append(w)
        self._phi()
        rims = [sheet.resample(V2[lp] * z, 0.25)[0] for lp in loops]
        rims = [(Q, sheet.sides(Q, V2 * z, F2, up)) for Q in rims]

        def lay(d):
            """Trennflaechen quer zur Steckrichtung d"""
            out = []
            for k, lp in enumerate(loops):
                if self._over(V2[lp] * z, d):
                    Q, ab = rims[k]
                    ln = sheet.lean(Q, d, ab)
                    out.append((Q, sheet.fit(Q, d, *ln, solid=solid, up=ca, g=g, frame=cut.frame), ln[2]))
            return out

        def rate(d, sheets, free, first):
            out = psi if free is None else self._move(psi, old, near, r * z, sheets, fl, fi, pid, free)
            if out is None:
                return
            V3, F3, _s, _n, now, u3 = self._halves(out, fl)
            n1 = [cut._length(V3[lp]) * z for lp in now]
            if sum(q > 1.0 for q in n1) > sum(q > 1.0 for q in lens) or sum(n1) > 1.2 * sum(lens) + 1.0:
                return
            best.append((self._rate(V3, F3, u3, now, d, cells, g, skin) + (0.0 if first else 0.05), out, d))
        S = lay(ways[0])
        if S:                                                     # erst frei schieben, dann nur wenig (weicht Nachbarn aus), zuletzt gar nicht
            rate(ways[0], S, sheet.FREE, True)
        if min(q[0] for q in best) >= 0.05:                       # noch nicht sauber: alle anderen Moeglichkeiten nebeneinander rechnen
            jobs = [(rate, ways[0], S, f, True) for f in (0.3, None) if S]
            jobs += [(lambda d: (lambda T: T and rate(d, T, sheet.FREE, False))(lay(d)), d) for d in ways[1:]]
            with ThreadPoolExecutor(max(1, len(jobs))) as ex:
                for f in [ex.submit(*q) for q in jobs]:
                    f.result()
        return min(best, key=lambda q: q[0])

    def ways_out(self, j, most=8):
        """Das Teil der Verbindung j klemmt: Wohin geht es frei heraus? Genau gemessen, mit Strahlen durch beide Teile ohne ihren Verbinder (der wird dabei
        entfernt, der Aufrufer stellt ihn wieder her) -> hoechstens most Richtungen, die beste zuerst; keine, wenn es nirgends klar freier ist"""
        z, K, d0 = self.scale, j.plug.depth if j.plug.kind != 'none' else 2.0, np.asarray(j.plug.d, float)
        if bigmesh.R is None:
            return []
        for q in self.joints:
            if q.a == j.a and not q.detail:
                q.opt = dict(q.opt, kind='none')
                self.fit(q)
        A, *L = [self.mesh(p) for p in [j.a] + list(dict.fromkeys([j.b] + [q.b for q in self.joints if q.a == j.a]))]      # alle, an denen es liegt
        n = np.cumsum([0] + [len(V) for V, _F in L])
        A, B = (A[0] * z, A[1]), (np.concatenate([V for V, _F in L]) * z, np.concatenate([F + i for (_V, F), i in zip(L, n)]))
        st = [s * K for s in (0.15, 0.3, 0.5, 0.75, 1.0)] + [K + 1.5, K + 3.0]
        full = room(sum(np.linalg.norm(cut.area_vector(self.V[q])) for q in j.lines()) * z * z)
        P = [(t, w) for t, w in cut.cone(d0, 50.0)]
        cost = [float(np.sum(bigmesh.slide(A, B, w, st, 0.25)[:2], 0).max()) / full + 0.004 * t for t, w in P]
        out = []
        for i in np.argsort(cost):
            if cost[i] < 0.6 * cost[0] and all(P[i][1] @ w < 0.94 for w in out) and len(out) < most:
                out.append(P[i][1])
        return out

    @staticmethod
    def _joint_way(av, A, B, g):
        """Steckrichtungen fuer mehrere Schnittflaechen (Beine) auf einmal: jede soll sich moeglichst gerade loesen, nichts darf im Weg sein"""
        ln = np.array([np.linalg.norm(a) for a in av])
        N = np.array([a / max(n, 1e-12) for a, n in zip(av, ln) if n > PEG * ln.max()])
        k = np.arange(4000) + 0.5
        z, w = 1 - 2 * k / len(k), np.pi * (1 + 5 ** 0.5) * k
        D = np.stack([np.cos(w) * np.sqrt(1 - z * z), np.sin(w) * np.sqrt(1 - z * z), z], 1)
        s = (D @ N.T).min(1)
        i = np.argsort(-s)
        i = i[s[i] > max(0.12, s.max() - 0.35)]
        i = i[::max(1, len(i) // 60)]
        if not len(i):
            return []
        hit = cut.clash(g, A, B, D[i])
        k = hit < hit.min() + 0.004                               # anstossen darf nichts, erst danach zaehlt, wie gerade es sich loest
        return [D[q] for q in i[k][np.argsort(-(s[i] - 60.0 * hit)[k])]]

    def _skins(self, V, F, up, loops, way):
        """Schnittflaechen aller Schleifen -> ([(Punkte, Dreiecke)], [Neigung am Rand; None: ohne
        Hoehenfeld, False: ging nicht auf])"""
        z, X, L = self.scale, [], []
        for lp in loops:
            P, sh, ln = V[lp] * z, None, None
            if way is not None and self._over(P, way):
                ln = sheet.lean(P, way, sheet.sides(P, V * z, F, up))
                sh = sheet.fit(P, way, *ln, exact=True, frame=cut.frame)
            Y, T = cut.film(P, None, self._phi(), sh)
            X.append((Y / z, T))
            L.append(ln if sh is None or sh.ok else False)
        return X, L

    def _outside(self, fi):
        """Aussenhaut der Dreiecke fi in echter Groesse -> (Suchbaum, Punkte, Normalen)"""
        u, ix = bigmesh.compact(self.F[fi], len(self.V))
        P = self.V[u] * self.scale
        N = bigmesh.tri_sum(ix, bigmesh.tri_shape(P, ix)[0], len(u))
        return cKDTree(P), P, N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-30)

    def _rate(self, V, F, up, loops, way, solid, g, skin):
        """Guete wie _bad, ohne die Schnittflaechen erst zu vernetzen"""
        X, S, s, n = [], [], 0.0, sum(cut._length(V[lp]) for lp in loops) * self.scale
        for lp in loops:
            P = V[lp] * self.scale
            if self._over(P, way):
                S.append(sheet.sides(P, V * self.scale, F, up))
                sh = sheet.fit(P, way, *sheet.lean(P, way, S[-1]), exact=True, frame=cut.frame)
                if cut.spans(P, sh):
                    X.append((sheet.inward(sh, P), None))
                    s += 2.0 * sheet.air(sh, P, solid, g) * cut._length(P) / n + LUMP * sheet.bulge(*sheet.inside(sh, P), skin)
                    continue
                s += 0.5
            else:
                S.append(sheet.sides(P, V * self.scale, F, up))
            Y, T = cut.film(P, None, self._phi())
            X.append((Y / self.scale, T))
        return s + self._bad(V, F, loops, X, way, S)

    @staticmethod
    def _bad(V, F, loops, X, d, S):
        """Wie schlecht laesst sich das drucken und stecken? Anteil der Naht mit messerscharfer Kante, dazu Flaeche, die sich verhakt"""
        n = [cut._length(V[lp]) for lp in loops]
        s = 0.0
        for lp, (Y, T), q, ab in zip(loops, X, n, S):
            if len(lp) < 12 or q < 0.1 * max(n):
                continue
            a, b, ln = cut.rim(V, F, lp, Y, T, ab)
            s += ln[np.minimum(a, b) < 25.0].sum() / sum(n) + ln[np.minimum(a, b) < 5.0].sum() / sum(n)
        if d is None:                                             # bei der Seifenhaut entscheidet die Hauptflaeche, ob sich etwas verhakt
            k = int(np.argmax(n))
            d = cut.area_vector(V[loops[k]])
            d = d / max(np.linalg.norm(d), 1e-12)
            A = np.concatenate([V[loops[k]], X[k][0]])[X[k][1]]
            N = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
            c = N @ d
            s += 0.06 + 5.0 * float(-c[c < 0].sum() / max(np.linalg.norm(N, axis=1).sum(), 1e-12))
        return float(s)

    def _way(self, x, fi, far):
        """Punkte nahe der Grenze der Auswahl x (bool je Punkt) und ihr Weg dorthin ueber die Haut -> (Nummern, Laenge, Dreiecke des
        Streifens mit etwas Zugabe)"""
        F = self.F[fi]
        s = x[F].sum(1)
        rim = np.unique(F[(s > 0) & (s < 3)])
        used = np.unique(F)
        t = cKDTree(self.V[rim]).query(self.V[used], distance_upper_bound=far + 2.5 / self.scale, workers=-1)[0]
        near, wide = np.zeros(len(self.V), bool), np.zeros(len(self.V), bool)
        near[used[t <= far]] = True
        wide[used[np.isfinite(t)]] = True
        E = self._graph(fi[near[F].all(1)])[0]
        nod = np.flatnonzero(near)
        ix = np.full(len(self.V), -1, np.int64)
        ix[nod] = np.arange(len(nod))
        ln = np.maximum(np.linalg.norm(self.V[E[:, 0]] - self.V[E[:, 1]], axis=1), 1e-9)
        G = sp.coo_matrix((ln, (ix[E[:, 0]], ix[E[:, 1]])), shape=(len(nod),) * 2).tocsr()
        r = cg.dijkstra(G, directed=False, indices=ix[rim], min_only=True, limit=far)
        ok = np.isfinite(r)
        return nod[ok], r[ok], fi[wide[F].any(1)]

    def _move(self, psi, old, near, r, sheets, fl, fi, pid, free):
        """Naht auf die glatten Flaechen schieben -> psi oder None. r = Weg zur alten Naht (mm)"""
        out = np.where(old, 1.0, -1.0) * np.maximum(np.abs(psi), 0.05)
        W = self.V[near] * self.scale
        T = [cKDTree(Q).query(W, workers=-1)[0] for Q, _sh, _su in sheets]
        own = np.argmin(T, 0)
        for k, (Q, sh, sure) in enumerate(sheets):
            m = own == k
            out[near[m]] = sheet.shift(Q, W[m], old[near[m]], sh, r[m], sure, free)
            self._whole(out, near[m], fl, pid, sh)
        for lp in self._loops_of(pid):                            # vorhandene Naehte bleiben, auf welcher Seite sie sind
            out[lp] = np.where(old[lp], 1.0, -1.0) * np.maximum(np.abs(out[lp]), 0.05)
        x = out > 0
        y = self._neat(x, old, near, fl, fi, pid)
        s = y[self.F[fl]].sum(1)
        if not ((s > 0) & (s < 3)).any():
            return None
        return np.where(x == y, out, np.where(y, 1.0, -1.0))

    def _neat(self, x, old, near, fl, fi, pid):
        """Wie tidy, aber nur im Streifen near gerechnet: ausserhalb haengt jede Seite schon zusammen"""
        ix = np.where(old, 0, 1)
        far = np.ones(len(self.V), bool)
        far[near] = False
        for lp in self._loops_of(pid):
            far[lp] = True
        F = self.F[fl]
        q = far[F] & old[F]
        if not q.any() or not (far[F] & ~old[F]).any():
            return self.tidy(x, fi, pid)                          # Streifen verschluckt ein ganzes Teil
        nod = np.flatnonzero(~far)
        ix[nod] = np.arange(len(nod)) + 2
        a, b = F.ravel(), np.roll(F, -1, 1).ravel()
        k = x[a] == x[b]
        n = len(nod) + 2
        _n, cc = cg.connected_components(sp.coo_matrix((np.ones(int(k.sum()), np.int8), (ix[a[k]], ix[b[k]])), shape=(n, n)), directed=False)
        y = x.copy()
        y[nod] = np.where(cc[2:] == cc[0], True, np.where(cc[2:] == cc[1], False, ~x[nod]))
        return y

    def _whole(self, s, near, fi, pid, sh):
        """Duenne Straehnen und flache Kanten nicht laengs durchschneiden: sie gehoeren ganz zu einem Teil. s = Hoehe je Punkt ueber der
        Trennflaeche (wird geaendert). Kleinster Schnitt: kurze Naht, moeglichst quer zur Haut, dicht an der Flaeche"""
        z = self.scale
        band = np.zeros(len(self.V), bool)
        band[near[np.abs(s[near]) < 1.0]] = True
        for lp in self._loops_of(pid):
            band[lp] = False
        F = self.F[fi]
        f = fi[band[F].any(1)]
        if not len(f):
            return
        E, fa, fb = self._graph(f)
        T = self.V[self.F[f]] * z
        N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        a2 = np.linalg.norm(N, axis=1)
        N /= np.maximum(a2, 1e-30)[:, None]
        C = T.mean(1)
        area = np.bincount(self.F[f].ravel(), weights=np.repeat(a2 / 6.0, 3), minlength=len(self.V))
        g = sh.slope(sh.flat(C)[0])
        S = sh.d - g[:, :1] * sh.u - g[:, 1:] * sh.v
        c = np.abs((N * S).sum(1)) / np.linalg.norm(S, axis=1)    # 1 = die Haut laeuft hier in der Trennflaeche: gaebe eine Messerschneide
        flat = np.clip(((c[fa] + c[fb]) / 2 - 0.7) / 0.3, 0.0, 1.0)
        w = np.linalg.norm(C[fa] - C[fb], axis=1) * sheet.WHOLE * (1.0 + 4.0 * flat)
        up = s > 0
        nod = np.flatnonzero(band)
        ix = np.where(up, 0, 1)
        ix[nod] = np.arange(len(nod)) + 2
        p, q = ix[E[:, 0]], ix[E[:, 1]]
        k = (p != q) & (np.maximum(p, q) > 1)
        u = area[nod] * np.abs(s[nod])
        p, q, w = p[k], q[k], w[k]
        cap = np.minimum(np.rint(np.r_[w, u] / max(float(w.mean()), 1e-12) * 1000.0), 2 ** 28)
        on = bigmesh.mincut(len(nod) + 2, np.r_[p, np.where(up[nod], 0, 1)], np.r_[q, ix[nod]], cap)
        bad = np.zeros(len(self.V), bool)
        bad[nod] = on[2:] != up[nod]
        if not bad.any():
            return
        e = E[bad[E[:, 0]] & bad[E[:, 1]]]                        # Kleinkram ist nur Rundung auf die Dreiecke, dort bleibt die glatte Linie
        v = np.flatnonzero(bad)
        ix[v] = np.arange(len(v))
        _n, cc = cg.connected_components(sp.coo_matrix((np.ones(len(e), np.int8), (ix[e[:, 0]], ix[e[:, 1]])), shape=(len(v),) * 2), directed=False)
        top = np.zeros(_n)
        np.maximum.at(top, cc, np.abs(s[v]))
        v = v[((top > 0.2) | (np.bincount(cc, weights=area[v]) > 0.6))[cc]]
        s[v] = np.where(up[v], -1.0, 1.0) * np.maximum(np.abs(s[v]), 0.05)

    def _flaps(self, psi, fi, way):
        """Wo laeuft die Schnittflaeche dicht unter der Haut entlang? Dort bliebe nur ein Fetzen stehen, der sich nicht drucken laesst.
        -> (mm2 solcher Haut, Zahl der Nahtlinien, ihre Laenge, Punkte ringsum, je Punkt: wie schlimm (0 bis 1), Abstand zur Schnittflaeche, Flaeche)"""
        z, (thin, away, flat, _least) = self.scale, FLAP
        V, F, _s, _n, loops, up = self._halves(psi, fi)
        X = self._skins(V, F, up, loops, way)[0]
        ln = [cut._length(V[lp]) * z for lp in loops]
        T = [np.concatenate([V[lp], Y])[t] * z for lp, (Y, t) in zip(loops, X)]
        T = np.concatenate(T)
        Q = sheet.scatter(T, int(min(40.0 * bigmesh.tri_shape(T.reshape(-1, 3), np.arange(3 * len(T)).reshape(-1, 3))[1].sum(), 2e5)) + 9)[0]
        P = np.concatenate([sheet.resample(V[lp] * z, 0.15)[0] for lp in loops])
        u = bigmesh.compact(self.F[fi], len(self.V))[0]
        W = self.V[u] * z
        m = ((W > Q.min(0) - 3.0) & (W < Q.max(0) + 3.0)).all(1)
        u, W = u[m], W[m]
        t, i = cKDTree(Q).query(W, distance_upper_bound=thin, workers=-1)
        k = np.flatnonzero(np.isfinite(t))
        x = cKDTree(P).query(W[k], workers=-1)[0]
        s = np.clip(1.0 - t[k] / np.maximum(np.minimum(thin, flat * x), 1e-9), 0.0, 1.0)
        k, s, x = k[s > 0], s[s > 0], x[s > 0]
        none = 0.0, sum(q > 1.0 for q in ln), sum(ln), u[:0], s[:0], s[:0], s[:0]
        if not (x > away).any():
            return none
        on = np.zeros(len(self.V), bool)
        on[u[k]] = True
        f = fi[bigmesh.tri_count(self.F[fi], on) > 0]
        N, a, _c = bigmesh.tri_shape(self.V, self.F[f])
        v, ix = bigmesh.compact(self.F[f], len(self.V))
        at = np.searchsorted(v, u[k])
        N = bigmesh.tri_sum(ix, N, len(v))[at]
        a = bigmesh.tri_sum(ix, a, len(v))[at] * z * z / 3.0
        d = Q[i[k]] - W[k]
        c = -(d * N).sum(1) / np.maximum(np.linalg.norm(d, axis=1) * np.linalg.norm(N, axis=1), 1e-30)
        s[c < -0.8] = 1.0                                         # die Flaeche laeuft sogar ausserhalb der Haut: umgestuelpt
        ok = (c > 0.5) | (c < -0.8)                               # sonst durch die Luft gemessen
        far = ok & (x > away)
        area = float(a[far].sum())
        if area <= 0.0:
            return none
        r = np.zeros(len(u))
        r[k[ok]] = s[ok]
        m = cKDTree(W[k[far]]).query(W, distance_upper_bound=3.0, workers=-1)[0] < 3.0
        t = np.minimum(cKDTree(Q).query(W[m], distance_upper_bound=2.0, workers=-1)[0], 2.0)
        return area, none[1], none[2], u[m], r[m], t, (bigmesh.tri_sum(self.F[fi], self._areas()[fi], len(self.V)) * z * z / 3.0)[u[m]]

    def _flip(self, psi, near, fi, pid, q):
        """Die Haut solcher Fetzen dem anderen Teil geben, mit moeglichst kurzer Naht -> psi oder None"""
        _area, _n, _l, nod, s, t, a = q
        z, up = self.scale, psi > 0
        band = np.zeros(len(self.V), bool)
        band[nod] = True
        for lp in self._loops_of(pid):
            band[lp] = False
        k = band[nod]
        nod, s, t, a = nod[k], s[k], t[k], a[k]
        if not len(nod):
            return None
        f = near[bigmesh.tri_count(self.F[near], band) > 0]
        E, fa, fb = self._graph(f)
        C = bigmesh.tri_shape(self.V, self.F[f])[2] * z
        w = np.linalg.norm(C[fa] - C[fb], axis=1) * np.where(fb < 0, 0.0, sheet.WHOLE)
        ix = np.where(up, 0, 1)
        ix[nod] = np.arange(len(nod)) + 2
        p, r = ix[E[:, 0]], ix[E[:, 1]]
        k = (p != r) & (np.maximum(p, r) > 1)
        u = a * np.where(s > 0, 0.1 * t, t)                       # umschlagen kostet, was sich aendert; stehen lassen kostet den Fetzen
        own = np.where(up[nod], 0, 1)
        cap = np.minimum(np.rint(np.r_[w[k], u, a * s] / max(float(w[k].mean()), 1e-12) * 1000.0), 2 ** 28)
        on = bigmesh.mincut(len(nod) + 2, np.r_[p[k], own, 1 - own], np.r_[r[k], ix[nod], ix[nod]], cap)
        x = up.copy()
        x[nod] = on[2:]
        y = self.tidy(x, fi, pid)
        bad = np.flatnonzero(y != up)
        if not len(bad):
            return None
        e = bigmesh.edge_pairs(self.F[f], len(self.V))[0]
        g = np.zeros(len(self.V), bool)
        g[bad] = True
        for _ in range(3):
            g[e[g[e].any(1)].ravel()] = True
        v = np.flatnonzero(g)
        ix[v] = np.arange(len(v))
        e = e[g[e].all(1)]
        G = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[ix[e[:, 0]], ix[e[:, 1]]], np.r_[ix[e[:, 1]], ix[e[:, 0]]])), shape=(len(v),) * 2).tocsr()
        n = np.maximum(np.asarray(G.sum(1)).ravel(), 1.0)
        h = np.where(y[v], 1.0, -1.0)
        c = h.copy()
        for _ in range(4):                                        # Zacken von Dreieck zu Dreieck glaetten
            c = 0.5 * c + 0.5 * (G @ c) / n
        out = np.where(y, 1.0, -1.0) * np.maximum(np.abs(psi), 1e-6)
        out[v] = np.where(np.abs(c) < 0.02, 0.02 * h, c)
        for lp in self._loops_of(pid):
            out[lp] = np.where(up[lp], 1.0, -1.0) * np.maximum(np.abs(out[lp]), 0.05)
        x = self.tidy(out > 0, fi, pid)
        return np.where(x == (out > 0), out, np.where(x, 1.0, -1.0))

    def _trim(self, psi, pid, way):
        """Keine Fetzen an der Naht: duenne Haut ueber der Schnittflaeche geht an das andere Teil, dort liegt sie fest auf -> psi"""
        fi, F, _u = self._part(pid)
        n = bigmesh.tri_count(F, psi > 0)
        P = self.V[F[(n > 0) & (n < 3)]]
        m = 4.0 / self.scale
        m = ((self.V > P.min((0, 1)) - m) & (self.V < P.max((0, 1)) + m)).all(1)
        f = fi[bigmesh.tri_count(F, m) > 0]                       # nur rund um die Naht
        q = self._flaps(psi, f, way)
        for _ in range(3):
            if q[0] < FLAP[3]:
                break
            new = self._flip(psi, f, fi, pid, q)
            r = None if new is None else self._flaps(new, f, way)
            if r is None or r[0] > 0.7 * q[0] or r[1] > q[1]:
                break
            psi, q = new, r
        return psi

    def _zones(self, keep):
        z = self.scale
        return [cut.Plug(c * z, d, cut.frame(d)[0], r, L, 'round', 'part') for c, d, r, L in keep]

    def _first_face(self, F, n, loops):
        """Je Schleife ein Dreieck, das an ihr liegt (hier: das zur ersten Kante gehoert)"""
        own = np.full(n, -1, np.int64)
        own[F.ravel()] = np.repeat(np.arange(len(F)), 3)
        return np.array([own[lp[0]] for lp in loops], int)

    def _check_films(self, V, loops, X, cells):
        """Liegt die Schnittflaeche im Fleisch? Sonst (Becher, Aermel) passt eine einfache Haut nicht"""
        E = self.grid.E
        for lp, (P, _F) in zip(loops, X):
            if len(P) > 12 and np.mean(self.grid.sample(E, P) <= 0.0) > 0.35:
                raise SepError('Hier ist das Modell hohl: Die Schnittfläche läge in der Luft. Bitte an einer massiven Stelle trennen.')

    def fit(self, j, plug=None):
        """Verbinder der Verbindung j neu setzen (nach j.opt) und die Schnittflaeche bauen"""
        if j.deep is not None and not j.flat:
            self._inlay(j)
            return
        z, own = self.scale, False                                # Verbinder haben echte mm: hier wird in echter Groesse gerechnet
        P = self.V[j.loop] * z
        o = dict(j.opt, most=300.0 / (self.skin.size * z))
        if not j.main and not j.peg:
            o['kind'] = 'none'
        lead = None if j.main else next((k.plug for k in self.joints if k.group == j.group and k.main and k.plug is not None), None)
        if plug is None and lead is not None and o['kind'] == 'none':               # Nebenflaeche: gleiche Steckrichtung, kein eigener Verbinder
            plug = cut.Plug(P.mean(0), lead.d, lead.u, 1.0, 1.0, kind='none', tol=o['tol'])
        sh = None if j.way is None else self._sheet(j, P)
        if plug is None:
            taken = [p for p in self._taken(j.a, j.b) if p is not j.plug] + self._zones(j.keep)
            Y = None if sh is None else cut.film(P, None, None, sh)[0]
            def seat(o):
                d = lead.d if lead is not None else j.way if j.way is not None else j.push
                more = None if d is not None else self._beside(self.pieces[j.a].cells, {q.b for q in self.joints if q.a == j.a} - {j.b})
                return cut.seat(self.grid.scaled(z), P, self.pieces[j.a].cells, self.pieces[j.b].cells, o, taken, d, Y, j.sides, sh if sh is not None and sh.ok else None, more)
            plug, own = seat(o), True
        if lead is not None and plug.kind != 'none' and (plug.kind != o['kind'] or plug.tight or plug.wall < cut.GOOD_WALL):      # Nebenstelle ohne Platz: dort nur anliegen
            plug = cut.Plug(P.mean(0), lead.d, lead.u, 1.0, 1.0, kind='none', tol=o['tol'])
        j.plug = plug
        if sh is not None and plug.kind != 'none' and not plug.lies(sh) and not plug.lies(sh, True):
            sh = self._sheet(j, P, plug)                          # kurzer Zapfen an einer steilen Stelle: Flaeche dort eben machen
        c = cut.caps(P, plug, o['gap'], self._phi(), sh)
        if own and plug.kind != 'none' and (sh is None or not plug.lies(sh, True)):
            j.plug = plug = self._unhook(P, plug, c, lambda: seat(dict(o, plain=True)), o['gap'])
            c = cut.caps(P, plug, o['gap'], self._phi(), sh)
        j.caps = {k: None if q is None else (q[0] / z, q[1]) for k, q in c.items()}
        j.note = ''
        if j.main and o['kind'] != 'none' and (plug.kind != o['kind'] or plug.tight):
            j.note = {'fil': 'thin', 'none': 'none'}.get(plug.kind, 'small' if plug.kind == o['kind'] else 'flip')
        elif plug.clash > 0.02:
            j.note = 'stuck'
        if j.deep is not None:
            self._shell(j)
        self.pieces[j.a].mesh = self.pieces[j.b].mesh = None

    def _unhook(self, P, plug, caps, other, gap):
        """Ohne Hoehenfeld kann das ebene Feld um einen breiten Zapfen die Schnittflaeche so verbiegen, dass sie beim Stecken hakt: dann einen schmaleren
        nehmen oder den an der anderen Stelle (other), je nachdem, welcher breiter bleibt -> Plug"""
        def bad(p, c=None):
            return cut.hooked(P, (c or cut.caps(P, p, gap, self._phi()))['part'], p.d) - free

        def slim(p, c=None):
            q = p
            while bad(q, c) > most:
                if q.a * HOOK[2] < HOOK[3] * p.a or q.a < 0.8:
                    return None
                q, c = copy.copy(q), None
                q.a *= HOOK[2]
                q.wall += q.a * (1 / HOOK[2] - 1) * cut.reach(q.shape)
            if q.a < min(cut.GOOD_PIN, p.a) - 1e-9:                 # so duenn haelt er schlecht: sagen und die passende Groesse vorschlagen
                q.need, q.safe = (k and max(k, w / q.a) for k, w in ((p.need, cut.GOOD_PIN), (p.safe, cut.SAFE_PIN)))
                q.tight = True
            return q
        F = cut.caps(P, None, gap, self._phi())['part']
        free, most = cut.hooked(P, F, plug.d), max(HOOK[0], HOOK[1] * abs(float(cut.area_vector(P) @ plug.d)))
        if bad(plug, caps) <= most:
            return plug
        p = other()
        L = [q for q in (slim(plug, caps), slim(p) if p.kind == plug.kind and p.d @ plug.d > 0.999 else None) if q is not None]
        return max(L, key=lambda q: q.a) if L else plug

    def _sheet(self, j, P, plug=None):
        """Trennflaeche der Verbindung j genau durch die Naht P, auf Wunsch mit ebenem Feld fuer den Verbinder plug"""
        pad = None if plug is None or plug.kind == 'none' else cut.pad(plug)
        a, b, g = self.pieces[j.a].cells, self.pieces[j.b].cells, self.grid.scaled(self.scale)
        solid = sheet.without(a | b, g, [p for p in self._taken(j.a, j.b) if p is not j.plug] + self._zones(j.keep))
        return sheet.fit(P, j.way, *j.lean, solid=solid, up=a, g=g, pad=pad, exact=True, frame=cut.frame)

    def resize(self, z):
        """Ganze Figur in anderer Groesse (1 = wie im Projekt): Verbinder behalten ihre mm und werden neu gesetzt"""
        k, self.scale = float(z) / self.scale, float(z)
        D = {}                                                    # Details: ihr Fuss behaelt seine mm; geht er so nicht, waechst er mit
        for j in self.joints:
            if j.detail:
                D.setdefault(j.a, []).append((j, j.caps, j.move, j.plug, j.deep, j.note))
            j.plug = None
        for j in self.joints:
            if not j.detail:
                self.fit(j)
        for a, L in D.items():
            try:
                ok = self.fit_detail(a)
            except SepError:
                ok = False
            if not ok:
                for j, c, m, p, d, n in L:
                    p = copy.copy(p)
                    p.c, p.depth, p.tol = np.asarray(p.c) * k, p.depth * k, p.tol * k
                    j.caps, j.move, j.plug, j.deep, j.note = c, m, p, d, n
                self.pieces[a].mesh = self.pieces[L[0][0].b].mesh = None

    def _close(self, V, F, films, old, tight=True):
        """Offenes Netz mit Schnittflaechen schliessen -> (V, F). tight=False: erst alle Punkte V in ihrer Zaehlung, dann die der Schnittflaechen"""
        Vs, Fs, n = [V], [F], len(V)
        for lp, (P, T), rev in films:
            ix = np.concatenate([lp, n + np.arange(len(P))])
            T = ix[T]
            Vs.append(P)
            Fs.append(T[:, ::-1] if rev else T)
            n += len(P)
        for j, side in old:
            P, T = j.caps[side]
            ix = np.concatenate([j.loop, n + np.arange(len(P))])
            Vs.append(P)
            Fs.append(ix[T])
            n += len(P)
        V, F = np.concatenate(Vs), np.concatenate(Fs)
        if not tight:
            return V, F
        u, F = bigmesh.compact(F, len(V))
        return V[u], F

    def _cave_key(self, pid):
        return [self.pieces[pid].hollow, self.scale] + [x for j in self.joints if pid in (j.a, j.b) for x in (j.loop, j.caps, j.plug)]

    def stale(self):
        """Hohle Teile, deren Hohlraum neu gerechnet werden muss (seine Verbindungen, die Wand oder die Groesse sind anders)"""
        out = []
        for i, p in self.pieces.items():
            if p.hollow is not None:
                k = self._cave_key(i)
                if p.cave is None or len(p.cave[0]) != len(k) or any(a is not b and not (isinstance(a, float) and a == b) for a, b in zip(p.cave[0], k)):
                    out.append(i)
        return out

    def cave(self, pid):
        """Hohlraum des Teils (cavity.make), nur gerechnet, wenn sich etwas geaendert hat -> Ergebnis, Text (warum es nicht geht) oder None (nicht hohl)"""
        p = self.pieces[pid]
        if p.hollow is None:
            return None
        if pid in self.stale():
            try:
                r = cavity.make(self, pid, p.hollow)
                old, ids = [(j, 'part' if j.a == pid else 'body') for j in self.joints if pid in (j.a, j.b)], {j.id for j in r[0]}
                M = self._close(self._moved(pid), self.F[self.lab == pid], [(r[1], (r[2], r[3]), False)], [(j, s) for j, s in old if j.id not in ids or s != 'body'])
                if not bigmesh.closed(M[1]):
                    r = 'Der Hohlraum ließ sich hier nicht sauber anschließen. Eine etwas andere Wandstärke hilft.'
            except cavity.CavityError as ex:
                r = str(ex)
            p.cave = self._cave_key(pid), r
        return p.cave[1]

    def _moved(self, pid):
        """Punkte, der Rand von Details um das Spiel zurueckgenommen"""
        V = self.V
        for j in self.joints:
            if j.a == pid and j.move is not None:
                V = V.copy() if V is self.V else V
                V[j.move[0]] = j.move[1]
        return V

    def mesh(self, pid):
        """Geschlossenes Netz eines Teils mit Zapfen und Loechern, ohne Hohlraum (der liegt ganz innen und aendert an den Verbindungen nichts)"""
        p = self.pieces[pid]
        if p.mesh is None:
            old = [(j, 'part' if j.a == pid else 'body') for j in self.joints if pid in (j.a, j.b)]
            p.mesh = self._close(self._moved(pid), self.F[self.lab == pid], [], old)
        return p.mesh

    def pins(self):
        """Lose Stifte: [(Joint, V, F)]"""
        return [(j,) + tuple(j.caps['pin']) for j in self.joints if j.caps and j.caps['pin'] is not None]

    def join(self, jid):
        """Verbindung aufheben: Glied und Koerper sind wieder ein Teil"""
        j = next(k for k in self.joints if k.id == jid)
        a, b = j.a, j.b
        self.joints = [k for k in self.joints if {k.a, k.b} != {a, b}]
        self.lab = np.where(self.lab == a, b, self.lab).astype(np.int32)
        for k in self.joints:
            k.a, k.b = (b if k.a == a else k.a), (b if k.b == a else k.b)
        q = self.pieces[b]
        q.cells = q.cells | self.pieces[a].cells
        q.mesh = None
        del self.pieces[a]
        return b

    def _cave(self, pid):
        """Der fertige Hohlraum des Teils oder None"""
        cave = self.pieces[pid].cave[1] if self.pieces[pid].hollow is not None and pid not in self.stale() else None
        return None if isinstance(cave, str) else cave

    def seen(self, pid):
        """Nummern der Verbindungen, durch deren Tasche man in den Hohlraum des Teils sieht"""
        cave = self._cave(pid)
        return {j.id for j in cave[0]} if cave is not None else set()

    def tris(self, pid, fill=()):
        """Fuer Anzeige und Uebernehmen: (Dreiecke der Aussenhaut als Nummern, Schnittflaechen, Verbinder und Hohlraum als Ecken (n, 3, 3)). Der Hohlraum
        ist dabei, sobald er gerechnet ist (siehe cave). fill: Statt der Taschen dieser Verbindungen die Haut des Details, als waere es noch da"""
        out, done = [], self.seen(pid)
        cave = self._cave(pid)
        if cave is not None:                                      # ersetzt die Taschen, durch die man in den Hohlraum sieht
            out.append(np.concatenate([self.V[cave[1]], cave[2]])[cave[3]])
        for j in self.joints:
            if j.b == pid and j.id in fill and j.id not in done:
                J = [k for k in self.joints if k.id in fill and (k.a, k.b) == (j.a, pid)]
                if j is J[0]:
                    F, on = self.F[self.lab == j.a], np.zeros(len(self.V), bool)
                    on[np.concatenate([k.loop for k in J])] = True
                    c = bigmesh.tri_comps(F, len(self.V), np.ones(len(self.V), bool))[1][F[:, 0]]
                    out.append(self.V[F[np.isin(c, np.unique(c[on[F].any(1)]))]])
            elif pid in (j.a, j.b) and not (j.id in done and j.b == pid):
                P, T = j.caps['part' if j.a == pid else 'body']
                out.append(np.concatenate([self.V[j.loop], P])[T])
        return np.flatnonzero(self.lab == pid), np.concatenate(out) if out else np.zeros((0, 3, 3))

    def offsets(self, far, root=0):
        """Verschiebung je Teil: jedes Glied rueckt in Steckrichtung vom Koerper ab. far = 0: zusammengesteckt, 1: normal"""
        off, todo = {root: np.zeros(3)}, [root]
        gap = 0.09 * self.skin.size
        while todo:
            p = todo.pop()
            for j in sorted(self.joints, key=lambda j: not j.main):
                for a, b, s in ((j.a, j.b, 1.0), (j.b, j.a, -1.0)):
                    if b == p and a not in off:
                        dep = j.plug.depth / self.scale if j.plug.kind != 'none' else 0.0
                        off[a] = off[p] + s * j.plug.d * (dep + gap) * far
                        todo.append(a)
        return {p: off.get(p, np.zeros(3)) for p in self.pieces}

    # ------------------------------------------------------------------ bequem
    def take(self, m, pid=None, opt=None, name=None):
        """Bereich (bool je grobem Knoten) als eigenes Teil abtrennen. -> Nummer des neuen Teils"""
        if pid is None:                                           # das Teil, in dem der groesste Stueck des Bereichs liegt
            c = np.bincount(self.lab, weights=(m[self.lb[self.F]].sum(1) >= 2) * self._areas(), minlength=self.count)
            pid = int(np.argmax(c))
        x = self.region(m, pid)
        psi = self.trace(x, pid)
        self.mark()
        try:
            return self.cut(psi, pid, opt, name)
        except Exception:
            self._restore(self.undo.pop())
            raise

    def _areas(self):
        """Flaeche je Dreieck; gemerkt, solange das Netz dasselbe ist (Punkte und Dreiecke werden nie an Ort und Stelle geaendert)"""
        k = getattr(self, '_ar', None)
        if k is None or k[0] is not self.V or k[1] is not self.F:
            k = self._ar = self.V, self.F, bigmesh.tri_shape(self.V, self.F)[1]
            k[2].flags.writeable = False
        return k[2]
