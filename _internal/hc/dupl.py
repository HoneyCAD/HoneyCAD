# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Duplikation (Taste O), Rechenteil ohne Oberflaeche. Zwei Dinge:

  * Kopieren: n Kopien in einer Reihe (Schritt = Mass der Auswahl + Abstand) oder im Kreis um einen Drehpunkt. Eine Kopie teilt sich
    das Netz mit dem Original (scene.Obj.clone), sie kostet nur ihre Lage - auch auf der Grafikkarte.
  * Erweitern (Shift): EIN durchgehendes Teil statt vieler Kopien. Der Raum wird an einer passenden Stelle aufgetrennt, die eine Haelfte
    verschoben (Lin) oder gedreht (Rot) und die Luecke mit genau dem Querschnitt dieser Stelle gefuellt. Waende, Loecher, Rundungen
    und Enden behalten so ihr Mass - anders als beim Strecken. Weil das eine Abbildung des Raums ist, darf man sie auf jedes Teil einer
    Gruppe einzeln anwenden: Gruppen bleiben Gruppen, ein Quader bleibt ein (laengerer) Quader (_ext, immer nachgemessen).
    Wo aufgetrennt wird, entscheidet best_cut: am liebsten dort, wo sich der Querschnitt nicht aendert.
    Muster (Lochreihe, Zahnstange, Gewinde): find_pattern erkennt, was sich mindestens dreimal gleichmaessig wiederholt - dann kommen
    ganze Wiederholungen dazu statt eines glatten Stuecks.
    Liegt der Drehpunkt IM Teil, gibt es keine zwei Haelften: dann entsteht der ueberstrichene Koerper (sweep: Anfang, Ende und die
    dazwischen gedrehten Querschnitte vereinigt)."""
import math

import numpy as np

from . import csg, scene as sc
from .geom import euler_from_matrix

SIMP, FINE = 0.0002, 0.01   # beim Drehen: Punkte, die weniger als so viel (mm) ausmachen, fallen weg (vor / nach dem Zurueckbiegen)
AXIS_R = 0.02           # so eng um die Achse (mm) wird beim Drehen anders gerechnet
MAX_N = 500                 # so viele Stuecke hoechstens
MAX_TRIS = 60_000_000       # so viele Dreiecke darf die Ansicht durch eine Duplikation hoechstens bekommen
NB = 240                    # Abschnitte, in denen der Querschnitt untersucht wird
NICE = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 9, 10, 12, 15, 18, 20, 22.5, 24, 30, 36, 40, 45, 60, 72, 90, 120, 180)   # teilen 360 glatt
MIN_LEN = 1e-6


class DuplError(ValueError):
    def __init__(self, text, *a):
        super().__init__(text % a if a else text)
        self.text, self.a = text, a                              # fuer die Uebersetzung: Text und Einsetzungen getrennt


# ---------------------------------------------------------------- Hilfen
def rot_about(a, deg):
    """Drehmatrix um die Einheitsachse a (rechte Hand)."""
    a = np.asarray(a, dtype=np.float64)
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    K = np.array([[0.0, -a[2], a[1]], [a[2], 0.0, -a[0]], [-a[1], a[0], 0.0]])
    return np.eye(3) * c + s * K + (1.0 - c) * np.outer(a, a)


def arrays(o):
    """Dreiecke eines Objekts in der Welt: (A (T, 3, 3), Farbnummer (T,), [Farben])."""
    A, cols = sc.world_tri_array(o)
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
    if isinstance(cols, str) or cols is None:
        return A, np.zeros(len(A), dtype=np.int64), [cols or o.color]
    names = {}
    ci = np.fromiter((names.setdefault(c or o.color, len(names)) for c in cols), dtype=np.int64, count=len(A))
    return A, ci, list(names)


def _main_first(A, ci, names):
    """Farben so ordnen, dass die mit der groessten Flaeche die Nummer 0 hat (neue Drehflaechen bekommen Nummer 0)"""
    if len(names) < 2:
        return ci, names
    ar = np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    o = np.argsort(-np.bincount(ci, weights=ar, minlength=len(names)), kind='stable')
    inv = np.empty(len(o), dtype=np.int64)
    inv[o] = np.arange(len(o))
    return inv[ci], [names[i] for i in o]


def _from_mf(M):
    """Manifold -> (A, ci); reine Drehkoerper haben noch keine Farbe"""
    me = M.to_mesh64()
    V, F = np.asarray(me.vert_properties), np.asarray(me.tri_verts).astype(np.int64)
    if V.shape[1] < 4 or not len(F):
        return V[:, :3][F], np.zeros(len(F), dtype=np.int64)
    return V[:, :3][F], np.rint(np.nan_to_num(V[F[:, 0], 3])).astype(np.int64)      # winzige Splitter koennen ohne Farbe sein


def volume(A):
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
    if not len(A):
        return 0.0
    c = A.reshape(-1, 3).mean(0)
    B = A - c
    return float(np.einsum('ij,ij->i', B[:, 0], np.cross(B[:, 1], B[:, 2])).sum() / 6.0)


def tri_count(objs):
    """Dreiecke der Objekte (geschaetzt: Vielecke der Grundformen zaehlen doppelt)"""
    return sum(len(o.base_polys()) * (1 if o.kind in ('mesh', 'group') else 2) for o in objs)


def box_of(objs, axes=None):
    """Huelle entlang der drei Achsen: (mn, mx) je Achse; axes None = Weltachsen (dann ueber aabb, ohne Netz)."""
    if axes is None:
        ab = [o.aabb() for o in objs]
        return (np.min([a for a, _b in ab], axis=0).astype(np.float64), np.max([b for _a, b in ab], axis=0).astype(np.float64))
    mn, mx = np.full(3, np.inf), np.full(3, -np.inf)
    for o in objs:
        P = arrays(o)[0].reshape(-1, 3) @ np.asarray(axes, dtype=np.float64).T
        mn, mx = np.minimum(mn, P.min(0)), np.maximum(mx, P.max(0))
    return mn, mx


# ---------------------------------------------------------------- Kopien
def copies_lin(objs, v, n):
    """n Kopien, jede um den Vektor v (mm) weiter als die vorige."""
    v = [float(x) for x in v]
    out = []
    for k in range(1, int(n) + 1):
        d = [x * k for x in v]
        for o in objs:
            c = o.clone(new_id=True)
            c.pos = [round(o.pos[i] + d[i], 6) + 0.0 for i in range(3)]
            for key in ('aabb', 'aabb_lod'):                    # reines Verschieben: Huelle mitnehmen statt neu rechnen
                ab = o._cache.get(key)
                if ab:
                    c._cache[key] = tuple(tuple(q[i] + d[i] for i in range(3)) for q in ab)
            out.append(c)
    return out


def copies_rot(objs, P, a, step, n):
    """n Kopien, jede um step Grad weiter um die Achse a durch P gedreht."""
    out = []
    for k in range(1, int(n) + 1):
        R = tuple(tuple(float(x) for x in row) for row in rot_about(a, step * k))
        for o in objs:
            c = o.clone(new_id=True)
            sc.rotate_obj(c, R, tuple(float(x) for x in P))
            out.append(c)
    return out


# ---------------------------------------------------------------- Querschnitt entlang des Wegs
def _spread(lo, hi, w, m0, bw, nb):
    """Gewicht w je Dreieck gleichmaessig auf die Abschnitte [lo, hi] verteilen -> Summe je Abschnitt."""
    w = np.asarray(w, dtype=np.float64)
    i0 = np.clip(((lo - m0) / bw).astype(np.int64), 0, nb - 1)
    i1 = np.clip(((hi - m0) / bw).astype(np.int64), 0, nb - 1)
    one = i0 == i1
    out = np.bincount(i0[one], weights=w[one], minlength=nb).astype(np.float64)
    if (~one).any():
        l, h, w, a, b = lo[~one], hi[~one], w[~one], i0[~one], i1[~one]
        den = w / np.maximum(h - l, 1e-300)
        out += np.bincount(a, weights=den * np.maximum(m0 + (a + 1) * bw - l, 0.0), minlength=nb)
        out += np.bincount(b, weights=den * np.maximum(h - (m0 + b * bw), 0.0), minlength=nb)
        d = np.zeros(nb + 1)
        np.add.at(d, a + 1, den * bw)
        np.add.at(d, b, -den * bw)
        out += np.cumsum(d)[:nb]
    return out


def profile(lo, hi, area, nt, flux, nb=NB):
    """Wie veraendert sich der Querschnitt entlang des Wegs? lo, hi: Bereich je Dreieck auf dem Weg, area: Flaeche, nt: Anteil der
    Normalen in Wegrichtung, flux: Beitrag zur Schnittflaeche (hinter dem Dreieck). -> dict(m0, bw, ang, prism, Q)"""
    m0, m1 = float(lo.min()), float(hi.max())
    bw = max((m1 - m0) / nb, 1e-12)
    at = np.minimum(np.abs(nt), 1.0)
    L = _spread(lo, hi, area * np.sqrt(np.maximum(1.0 - at * at, 0.0)), m0, bw, nb)
    S = _spread(lo, hi, area * at, m0, bw, nb)
    hard = at > 0.05                                             # (~3 Grad): alles darunter gilt als laengs laufend
    Sh = _spread(lo[hard], hi[hard], (area * at)[hard], m0, bw, nb) if hard.any() else np.zeros(nb)
    F = _spread(lo, hi, flux, m0, bw, nb)
    Q = np.maximum(-(np.cumsum(F) - 0.5 * F), 0.0)
    has = L > 1e-9 * max(float(L.max()), 1e-30)
    ang = np.where(has, np.arctan2(S, np.maximum(L, 1e-300)), math.pi / 2)
    prism = has & (Sh <= 1e-4 * L) & (Q > 0.005 * max(float(Q.max()), 1e-30))
    return dict(m0=m0, m1=m1, bw=bw, nb=nb, ang=ang, prism=prism, Q=Q, S=S, L=L)


def best_cut(pf, end=1):
    """Stelle auf dem Weg, an der aufgetrennt wird. Zuerst die Bereiche, in denen sich der Querschnitt nicht aendert: von den laengeren
    (mindestens ein Viertel des laengsten - duenne Waende und Koepfe behalten so ihre Dicke) der am naechsten am gezogenen Ende
    (end = +1 / -1). Sonst dort, wo die Flanken am ehesten laengs laufen und der Querschnitt gross ist. -> (Stelle, glatt?)"""
    nb, bw, m0 = pf['nb'], pf['bw'], pf['m0']
    pr = pf['prism'].astype(np.int8)
    d = np.diff(np.concatenate([[0], pr, [0]]))
    runs = list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))
    mid = 0.5 * (pf['m0'] + pf['m1'])
    if runs:
        top = max(b - a for a, b in runs)
        if top >= max(2, 0.08 * nb):
            good = [r for r in runs if r[1] - r[0] >= 0.25 * top]
            a, b = good[-1] if end > 0 else good[0]
            c = m0 + 0.5 * (a + b) * bw
            if a * bw + m0 < mid < b * bw + m0 and b - a > 0.98 * nb:
                c = mid
            return c, True
    Q = pf['Q'] / max(float(pf['Q'].max()), 1e-30)
    cost = pf['ang'] / (math.pi / 2) + 0.35 * (1.0 - Q)
    k = np.array([0.25, 0.5, 0.25])
    cost = np.convolve(np.concatenate([cost[:1], cost, cost[-1:]]), k, 'valid')
    cost[Q < 0.02] += 10.0
    x = m0 + (np.arange(nb) + 0.5) * bw
    cost = cost + 0.24 * np.abs(x - mid) / max(pf['m1'] - m0, 1e-12)         # aehnlich gut: eher die Mitte
    c = float(x[int(np.argmin(cost))])
    if abs(c - mid) <= 1.6 * bw:
        c = mid
    return c, False


def _tri_dir(A):
    """(doppelte Flaeche als Vektor, Flaeche, Einheitsnormale) je Dreieck"""
    X = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    ln = np.linalg.norm(X, axis=1)
    return 0.5 * X, 0.5 * ln, X / np.maximum(ln, 1e-300)[:, None]


def profile_lin(A, n, nb=NB):
    n = np.asarray(n, dtype=np.float64)
    h = A @ n
    F, ar, N = _tri_dir(A)
    ok = ar > 0
    return profile(h.min(1)[ok], h.max(1)[ok], ar[ok], (N @ n)[ok], (F @ n)[ok], nb)


# ---------------------------------------------------------------- Auftrennen
def split(A, ci, h, nn):
    """Netz an der Flaeche h = 0 auftrennen (h: Abstand je Ecke (T, 3); nn: Normale der Dreiecke in Richtung h). Punkte genau darauf
    zaehlen zu beiden Seiten. -> (AL, ciL, AR, ciR, p, q, ce): linke und rechte Dreiecke, gerichtete Randkanten p -> q der linken
    Seite mit Farbe. Die neuen Punkte einer Kante sind in beiden Nachbardreiecken bitgleich - das Ergebnis bleibt dicht."""
    s = np.sign(h).astype(np.int8)
    lo, hi = s.min(1), s.max(1)
    co = (lo == 0) & (hi == 0)
    left = ((hi <= 0) & (lo < 0)) | (co & (nn > 0))
    right = ((lo >= 0) & (hi > 0)) | (co & (nn <= 0))
    X = (lo < 0) & (hi > 0)
    AL, CL, AR, CR, P, Q, CE = [A[left]], [ci[left]], [A[right]], [ci[right]], [], [], []

    def cut(p, q, hp, hq):
        """Schnittpunkt der Kante, immer vom negativen zum positiven Ende gerechnet"""
        neg = (hp < 0)[:, None]
        a, b = np.where(neg, p, q), np.where(neg, q, p)
        ha, hb = np.where(hp < 0, hp, hq), np.where(hp < 0, hq, hp)
        return a + (b - a) * (ha / (ha - hb))[:, None]

    def roll(idx, k):
        """Dreiecke idx so drehen, dass Ecke k vorn steht"""
        o = np.stack([k, (k + 1) % 3, (k + 2) % 3], 1)
        r = np.arange(len(idx))[:, None]
        return A[idx][r, o], h[idx][r, o], s[idx][r, o]

    ix = np.nonzero(X)[0]
    if len(ix):
        nz = (s[ix] == 0).sum(1)
        i2 = ix[nz == 0]
        if len(i2):                                              # eine Ecke allein auf ihrer Seite
            st = s[i2]
            k = np.argmax(st == -np.sign(st.sum(1))[:, None].astype(np.int8), axis=1)
            T, H, _S = roll(i2, k)
            p = cut(T[:, 0], T[:, 1], H[:, 0], H[:, 1])
            q = cut(T[:, 0], T[:, 2], H[:, 0], H[:, 2])
            t1 = np.stack([T[:, 0], p, q], 1)
            t2 = np.stack([p, T[:, 1], T[:, 2]], 1)
            t3 = np.stack([p, T[:, 2], q], 1)
            l1 = H[:, 0] < 0
            c = ci[i2]
            AL += [t1[l1], t2[~l1], t3[~l1]]
            CL += [c[l1], c[~l1], c[~l1]]
            AR += [t1[~l1], t2[l1], t3[l1]]
            CR += [c[~l1], c[l1], c[l1]]
            P.append(np.where(l1[:, None], p, q))
            Q.append(np.where(l1[:, None], q, p))
            CE.append(c)
        i1 = ix[nz == 1]
        if len(i1):                                              # eine Ecke genau auf der Flaeche
            k = np.argmax(s[i1] == 0, axis=1)
            T, H, _S = roll(i1, k)
            p = cut(T[:, 1], T[:, 2], H[:, 1], H[:, 2])
            t1 = np.stack([T[:, 0], T[:, 1], p], 1)
            t2 = np.stack([T[:, 0], p, T[:, 2]], 1)
            l1 = H[:, 1] < 0
            c = ci[i1]
            AL += [t1[l1], t2[~l1]]
            CL += [c[l1], c[~l1]]
            AR += [t1[~l1], t2[l1]]
            CR += [c[~l1], c[l1]]
            P.append(np.where(l1[:, None], p, T[:, 0]))
            Q.append(np.where(l1[:, None], T[:, 0], p))
            CE.append(c)
    # Kanten des Netzes, die genau auf der Flaeche liegen: Rand nur, wenn nicht auch die Gegenkante links liegt
    il = np.nonzero(left & ((s == 0).sum(1) >= 2))[0]
    if len(il):
        a = np.concatenate([A[il][:, k] for k in range(3)])
        b = np.concatenate([A[il][:, (k + 1) % 3] for k in range(3)])
        on = np.concatenate([(s[il][:, k] == 0) & (s[il][:, (k + 1) % 3] == 0) for k in range(3)])
        cc = np.concatenate([ci[il]] * 3)
        a, b, cc = a[on], b[on], cc[on]
        if len(a):
            _u, inv = np.unique(np.round(np.concatenate([a, b]) * 1e6).astype(np.int64), axis=0, return_inverse=True)
            inv = inv.ravel().astype(np.int64)
            m = int(inv.max()) + 1
            f, r = inv[:len(a)] * m + inv[len(a):], inv[len(a):] * m + inv[:len(a)]
            keep = ~np.isin(f, r)
            P.append(a[keep])
            Q.append(b[keep])
            CE.append(cc[keep])
    z = np.zeros((0, 3))
    return (np.concatenate(AL), np.concatenate(CL), np.concatenate(AR), np.concatenate(CR), np.concatenate(P) if P else z,
            np.concatenate(Q) if Q else z.copy(), np.concatenate(CE) if CE else np.zeros(0, dtype=np.int64))


def _quads(P, Q, P2, Q2, c):
    """Wandstreifen zwischen den Randkanten P -> Q und ihrer verschobenen Lage P2 -> Q2 (Kante des Nachbarn ist Q -> P)"""
    T = np.concatenate([np.stack([Q, P, P2], 1), np.stack([Q, P2, Q2], 1)])
    C = np.concatenate([c, c])
    ar = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    ok = ar > 1e-12
    return T[ok], C[ok]


# ---------------------------------------------------------------- die beiden Abbildungen
class Lin:
    """Raum bei n*x = c auftrennen, alles dahinter um d (mm, >= 0) in Richtung n verschieben, Luecke mit dem Querschnitt fuellen."""
    kind = 'lin'

    def __init__(self, n, c, d):
        self.n, self.c, self.d = np.asarray(n, dtype=np.float64), float(c), float(d)

    def height(self, A):
        h = A @ self.n - self.c
        h[np.abs(h) < 1e-7 * max(1.0, float(np.abs(h).max()) if h.size else 1.0)] = 0.0
        return h

    def along(self, A):
        return _tri_dir(A)[2] @ self.n

    def local(self, R, p, c0):
        """Dieselbe Abbildung im Eigensystem einer Gruppe (Welt = R (x - c0) + p)"""
        R = np.asarray(R, dtype=np.float64)
        return Lin(R.T @ self.n, self.c - float(self.n @ (np.asarray(p) - R @ np.asarray(c0))), self.d)

    def shift(self, A):
        return A + self.d * self.n

    def move(self, o):
        o.pos = [round(float(o.pos[i] + self.d * self.n[i]), 6) + 0.0 for i in range(3)]
        o.touch()

    def wall(self, P, Q, c):
        return _quads(P, Q, self.shift(P), self.shift(Q), c)

    def grow(self, o):
        """Grundform laenger statt festes Netz: nur entlang einer eigenen Achse. -> Kandidat (muss nachgemessen werden) oder None"""
        R = np.asarray(o.rot_mat(), dtype=np.float64)
        k = R.T @ self.n
        i = int(np.argmax(np.abs(k)))
        if abs(k[i]) < 1.0 - 1e-9:
            return None
        q = o.clone()
        q.size[i] += self.d
        q.pos = [round(float(q.pos[j] + 0.5 * self.d * self.n[j]), 6) + 0.0 for j in range(3)]
        q.touch()
        return q


class Rot:
    """Raum an der Halbebene durch die Achse (P, a) auftrennen (m = Normale der Ebene in Drehrichtung), alles dahinter um deg Grad
    (>= 0) weiterdrehen, Luecke mit dem gedrehten Querschnitt fuellen. Nur fuer Teile, die ganz auf einer Seite der Achse liegen."""
    kind = 'rot'

    def __init__(self, P, a, m, deg, rmax=20.0):
        self.P, self.a, self.m = (np.asarray(v, dtype=np.float64) for v in (P, a, m))
        self.deg, self.rmax = float(deg), float(rmax)
        self.R = rot_about(self.a, self.deg)

    def height(self, A):
        h = (A - self.P) @ self.m
        h[np.abs(h) < 1e-7 * max(1.0, self.rmax)] = 0.0
        return h

    def along(self, A):
        return _tri_dir(A)[2] @ self.m

    def local(self, R, p, c0):
        R = np.asarray(R, dtype=np.float64)
        return Rot(R.T @ (self.P - np.asarray(p)) + np.asarray(c0), R.T @ self.a, R.T @ self.m, self.deg, self.rmax)

    def shift(self, A, deg=None):
        R = self.R if deg is None else rot_about(self.a, deg)
        return (A - self.P) @ R.T + self.P

    def move(self, o):
        sc.rotate_obj(o, tuple(tuple(float(x) for x in r) for r in self.R), tuple(float(x) for x in self.P))

    def wall(self, P, Q, c):
        return revolve_strip(P, Q, c, self.P, self.a, self.deg, self.rmax)

    def grow(self, o):
        return None


def arc_steps(deg, rmax):
    """Schritte eines Bogens: hoechstens 0,02 mm Abweichung vom Kreis, 1 bis 6 Grad je Schritt"""
    d = 2.0 * math.degrees(math.acos(max(0.0, 1.0 - 0.02 / max(rmax, 0.03))))
    return max(1, int(math.ceil(abs(deg) / min(6.0, max(1.0, d)) - 1e-9)))


def revolve_strip(P, Q, c, piv, a, deg, rmax):
    """Kanten P -> Q um die Achse (piv, a) ueber deg Grad ziehen -> (Dreiecke, Farbnummer)"""
    k = arc_steps(deg, rmax)
    rp, rq = P - piv, Q - piv
    for r in (rp, rq):                                           # Punkte auf der Achse wirklich auf die Achse legen
        ax = np.outer(r @ a, a)
        near = np.linalg.norm(r - ax, axis=1) < 1e-6 * max(1.0, rmax)
        r[near] = ax[near]
    out, col = [], []
    p0, q0 = P, Q
    for j in range(1, k + 1):
        M = rot_about(a, deg * j / k).T
        p1, q1 = rp @ M + piv, rq @ M + piv
        T, C = _quads(p0, q0, p1, q1, c)
        out.append(T)
        col.append(C)
        p0, q0 = p1, q1
    return np.concatenate(out), np.concatenate(col)


def insert(A, ci, f):
    """Netz durch die Abbildung f (Lin oder Rot) -> (A, ci)"""
    if not len(A) or abs(f.d if f.kind == 'lin' else f.deg) < 1e-12:
        return A, ci
    AL, cL, AR, cR, P, Q, ce = split(A, ci, f.height(A), f.along(A))
    W, cw = f.wall(P, Q, ce) if len(P) else (np.zeros((0, 3, 3)), ce)
    B, cb = np.concatenate([AL, f.shift(AR), W]), np.concatenate([cL, cR, cw])
    ar = np.linalg.norm(np.cross(B[:, 1] - B[:, 0], B[:, 2] - B[:, 0]), axis=1)
    ok = ar > 0
    return B[ok], cb[ok]


def mesh_like(o, A, ci, names):
    """Festes Netz an der Stelle von o: Name, Drehung, Farbe, Loch und Nummer bleiben"""
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    p = np.asarray(o.pos, dtype=np.float64)
    cols = None if len(names) == 1 and names[0] == o.color else [names[i] for i in ci]
    if cols is not None and len(set(cols)) == 1:
        cols = None if cols[0] == o.color else cols
    q = sc.mesh_from_array((A - p) @ R, o.color, o.name, cols)
    q.pos = [round(float(v), 6) + 0.0 for v in p + R @ np.asarray(q.pos)]
    q.rot = list(o.rot)
    q.id, q.hole, q.hidden, q.locked = o.id, o.hole, o.hidden, o.locked
    q.params = {k: v for k, v in o.params.items() if k in sc.BAKE_KEEP and k != 'offs'}     # Toleranz steckt schon im Netz
    q.touch()
    return q


def _measure(A):
    V = A.reshape(-1, 3)
    c = V.mean(0)
    B = A - c
    d = np.einsum('ij,ij->i', B[:, 0], np.cross(B[:, 1], B[:, 2])) / 6.0
    v = float(d.sum())
    cg = c + (B.sum(1) * d[:, None]).sum(0) / 4.0 / v if abs(v) > 1e-12 else c
    return v, cg, V.min(0), V.max(0)


def _same(a, b, size):
    """Zwei Netze gleich gross, gleich schwer, gleicher Schwerpunkt? (Volumen auf 0,01 %, Lage auf 0,002 mm)"""
    tol = max(0.002, 1e-5 * size)
    return (abs(a[0] - b[0]) <= 1e-4 * max(abs(a[0]), 1e-9) and float(np.abs(a[1] - b[1]).max()) <= tol
            and float(np.abs(a[2] - b[2]).max()) <= tol and float(np.abs(a[3] - b[3]).max()) <= tol)


GROUP_KEEP = ('ams', 'ams_hex', 'no_support', 'bend_r', 'inner')


def _plain_group(g):
    """Gruppe ohne eigenen Massstab, Spiegelung oder Merkmale: ihre Teile lassen sich einzeln erweitern"""
    return (g.kind == 'group' and bool(g.children) and g.c0 is not None and g.s0 is not None and list(g.flip) == [1, 1, 1]
            and all(abs(g.size[i] - g.s0[i]) <= 1e-6 * max(1.0, g.s0[i]) for i in range(3))
            and not any(v for k, v in g.params.items() if k not in GROUP_KEEP) and not getattr(g, 'sel_base', None))


def _ext(o, f):
    """Ein Objekt durch die Abbildung f -> neues Objekt (gleiche Nummer, gleicher Name)"""
    A, ci, names = arrays(o)
    if not len(A):
        return o.clone()
    h = f.height(A)
    if h.max() <= 0:
        q = o.clone()
        q.touch()
        return q
    if h.min() >= 0:
        q = o.clone()
        f.move(q)
        return q
    B, cb = insert(A, ci, f)
    want = _measure(B)
    size = float((want[3] - want[2]).max())
    if _plain_group(o):
        q = o.clone()
        g = f.local(o.rot_mat(), o.pos, o.c0)
        q.children = [_ext(c, g) for c in o.children]
        try:
            if sc.regroup(q) and _same(_measure(arrays(q)[0]), want, size):
                return q
        except Exception:   # noqa - dann eben als festes Netz
            pass
    elif o.kind not in ('mesh', 'group', 'image'):
        try:
            q = f.grow(o)
            if q is not None and _same(_measure(arrays(q)[0]), want, size):
                return q
        except Exception:   # noqa
            pass
    return mesh_like(o, B, cb, names)


# ---------------------------------------------------------------- Muster
def find_pattern(A, n, solid=None):
    """Wiederholt sich das Teil entlang n mindestens dreimal gleichmaessig (Lochreihe, Zaehne, Gewinde)? -> dict(p = Teilung, c =
    Schnittstelle, a, b = Bereich) oder None. Gesucht wird im Verlauf von Schnittflaeche, Schwerpunkt und Traegheit des Querschnitts
    (ein Gewinde hat ueberall die gleiche Flaeche, nur die Lage wandert), bestaetigt an wirklichen Querschnitten."""
    n = np.asarray(n, dtype=np.float64)
    nb = 1500
    pf = profile_lin(A, n, nb)
    Q, bw, m0 = pf['Q'], pf['bw'], pf['m0']
    top = float(Q.max())
    if top <= 0:
        return None
    sig = _signals(A, n, pf) / top
    best = None
    for k in range(8, nb // 3 + 1):
        # was sich nach k Abschnitten wiederholt, weicht viel weniger ab, als es sich innerhalb von k Abschnitten aendert
        rng = _window_range(sig, k)[:, :nb - k].max(0)
        same = (np.abs(sig[:, k:] - sig[:, :-k]).max(0) <= 0.08 * rng) & (rng > 0.002)
        if not same.any():
            continue
        d = np.diff(np.concatenate([[0], same.astype(np.int8), [0]]))
        st, en = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        j = int(np.argmax(en - st))
        a, b = int(st[j]), int(en[j]) + k                        # in [a, b) wiederholt sich alles nach k Abschnitten
        if b - a < 2.95 * k:
            continue
        err = float(np.abs(sig[:, a + k:b] - sig[:, a:b - k]).mean())
        if best is None:
            best = [k, a, b, err]
        elif k <= best[0] + 3:                                   # Nachbarn derselben Teilung: die genaueste nehmen
            if err < best[3]:
                best = [k, a, b, err]
        else:
            break
    if best is None:
        return None
    k, a, b, _err = best

    def err(j):
        return float(np.abs(sig[:, a + j:b] - sig[:, a:b - j]).mean())
    e0, e1, e2 = err(k - 1), err(k), err(k + 1)                   # feiner als ein Abschnitt: |Abweichung| waechst beidseitig linear
    dk = 0.5 * (e0 - e2) / max(max(e0, e2) - e1, 1e-30)
    p = _exact_period(A, n, (k + max(-0.5, min(0.5, dk))) * bw, m0 + a * bw, m0 + b * bw, bw)
    if p is None or p < 0.05:
        return None
    a, b = m0 + a * bw, m0 + b * bw
    # Schnittstelle: moeglichst dort, wo der Querschnitt gerade gleich bleibt, eine Teilung Platz dahinter
    x = m0 + (np.arange(nb) + 0.5) * bw
    room = (x > a + 2 * bw) & (x + p < b - 2 * bw)
    if not room.any():
        return None
    cost = pf['ang'] + 0.02 * np.abs(x - 0.5 * (a + b - p)) / max(b - a, 1e-9)
    c = float(x[room][int(np.argmin(cost[room]))])
    M = solid if solid is not None else csg.manifold_from_arrays(A, np.zeros(len(A), dtype=np.int64), repair=True)
    if M is None:
        return None
    T = _to_z(n)
    Mz = M.transform(T)
    for q in np.linspace(0.07, 0.93, 6):
        z = c + q * p - (p if c + q * p + p > b else 0.0)
        s0, s1 = Mz.slice(z), Mz.slice(z + p)
        ar = max(s0.area(), 1e-9)
        if (s0 - s1).area() + (s1 - s0).area() > 0.012 * ar + 1e-6:
            return None
    return dict(p=p, c=c, a=a, b=b, long=b - a >= _longest_run(pf))


def _longest_run(pf):
    d = np.diff(np.concatenate([[0], pf['prism'].astype(np.int8), [0]]))
    st, en = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    return float((en - st).max() * pf['bw']) if len(st) else 0.0


def _window_range(x, k):
    """max - min in jedem Fenster von k Werten (Reihe je Zeile; am Ende kuerzer)"""
    hi, lo, w = x.copy(), x.copy(), 1
    while w < k:
        j = min(w, k - w)
        hi[:, :-j] = np.maximum(hi[:, :-j], hi[:, j:])
        lo[:, :-j] = np.minimum(lo[:, :-j], lo[:, j:])
        w += j
    return hi - lo


def _signals(A, n, pf):
    """Verlauf von Flaeche, Schwerpunkt und Traegheit des Querschnitts entlang n (alle in der Groessenordnung der Flaeche)"""
    u, v = _basis(n)
    F, ar, _N = _tri_dir(A)
    ok = ar > 0
    A, fl = A[ok], (F @ n)[ok]
    h = A @ n
    x, y = A @ u, A @ v
    x, y = x - 0.5 * (x.min() + x.max()), y - 0.5 * (y.min() + y.max())
    R = max(float(np.hypot(x, y).max()), 1e-9)
    x, y = x / R, y / R

    def quad(p, q):                                              # Mittelwert von p * q ueber das Dreieck
        return (3.0 * p.mean(1) * 3.0 * q.mean(1) + (p * q).sum(1)) / 12.0
    out = []
    for w in (1.0, x.mean(1), y.mean(1), quad(x, x) - quad(y, y), 2.0 * quad(x, y)):
        G = _spread(h.min(1), h.max(1), fl * w, pf['m0'], pf['bw'], pf['nb'])
        out.append(-(np.cumsum(G) - 0.5 * G))
    return np.stack(out)


def _exact_period(A, n, p, a, b, bw):
    """Teilung aus den Netzpunkten genau bestimmen: Punkte mit gleicher Lage quer zum Weg, deren Abstand nahe p liegt"""
    V = A.reshape(-1, 3)
    h = V @ n
    V = V[(h >= a) & (h <= b)]
    if len(V) > 60000:
        V = V[:: len(V) // 60000 + 1]
    u, v = _basis(n)
    key = np.round(np.stack([V @ u, V @ v], 1) * 200.0).astype(np.int64)
    _k, inv = np.unique(key, axis=0, return_inverse=True)
    h = V @ n
    L = float(h.max() - h.min()) * 2.0 + 10.0 * p                  # Zeile und Hoehe in einer Zahl: Partner per Suche finden
    w = inv.ravel() * L + (h - h.min())
    w.sort()
    i = np.clip(np.searchsorted(w, w + p), 1, len(w) - 1)
    d = np.where(np.abs(w[i] - w - p) < np.abs(w[i - 1] - w - p), w[i] - w, w[i - 1] - w)
    d = d[np.abs(d - p) <= 1.5 * bw]
    if len(d) < 6:
        return p
    q = float(np.median(d))
    near = np.abs(d - q) < 2e-3                                   # viele Paare mit genau demselben Abstand: das ist die Teilung
    return float(np.median(d[near])) if near.sum() >= max(6, 0.3 * len(d)) else p


def _basis(n):
    n = np.asarray(n, dtype=np.float64)
    e = np.eye(3)[int(np.argmin(np.abs(n)))]
    u = np.cross(e, n)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def _to_z(n):
    """3 x 4 Matrix: Richtung n wird zur Hoehe"""
    u, v = _basis(n)
    return np.column_stack([np.stack([u, v, np.asarray(n, dtype=np.float64)]), np.zeros(3)])


def pattern_parts(M, n, pt, eps=0.002):
    """(vorn, eine Teilung, hinten) des Musterkoerpers als Manifold; vorn und Teilung ragen eps in das naechste Stueck"""
    c, p = pt['c'], pt['p']
    n = tuple(float(x) for x in n)
    neg = tuple(-x for x in n)
    front = M.trim_by_plane(neg, -(c + eps))
    slab = M.trim_by_plane(n, c).trim_by_plane(neg, -(c + p + eps))
    return front, slab, M.trim_by_plane(n, c)


def pattern_insert(A, ci, n, pt, k):
    """k ganze Teilungen einfuegen -> (A, ci) oder None"""
    M = csg.manifold_from_arrays(A, ci, repair=True)
    if M is None:
        return None
    n = np.asarray(n, dtype=np.float64)
    front, slab, back = pattern_parts(M, n, pt)
    parts = [front] + [slab.translate(tuple(float(x) for x in n * pt['p'] * j)) for j in range(k)]
    parts.append(back.translate(tuple(float(x) for x in n * pt['p'] * k)))
    import manifold3d as mf
    R = mf.Manifold.batch_boolean(parts, mf.OpType.Add)
    if R.is_empty() or R.volume() <= 0:
        return None
    return csg.manifold_to_arrays(R)


def _pattern_group(o, n, pt, k, want):
    """Muster in einer Gruppe: durchgehende Teile werden laenger, was ganz in einer Teilung liegt (ein Loch, ein Zahn), kommt k-mal
    dazu. So bleibt die Gruppe auflosbar. -> Gruppe oder None (wenn es nachgemessen nicht genau passt)"""
    if not _plain_group(o):
        return None
    try:
        q = o.clone()
        g = Lin(n, pt['c'], k * pt['p']).local(o.rot_mat(), o.pos, o.c0)
        kids, more = [], []
        for c in o.children:
            h = arrays(c)[0] @ g.n - g.c
            if h.min() >= 0 and h.max() <= pt['p'] + 1e-6:
                more += [(c, j) for j in range(k)]
            kids.append(_ext(c, g))
        for c, j in more:
            m = c.clone(new_id=True)
            m.pos = [round(float(m.pos[i] + j * pt['p'] * g.n[i]), 6) + 0.0 for i in range(3)]
            m.touch()
            kids.append(m)
        q.children = kids
        if sc.regroup(q) and _same(_measure(arrays(q)[0]), want, float((want[3] - want[2]).max())):
            return q
    except Exception:   # noqa - dann festes Netz
        pass
    return None


# ---------------------------------------------------------------- Drehen: Lage zur Achse
def axis_info(A, P, a):
    """Lage der Dreiecke zur Achse (P, a): dict(one = ganz auf einer Seite, ext = Winkelbreite, phi0 = Anfang, rmax, u, v)"""
    P, a = np.asarray(P, dtype=np.float64), np.asarray(a, dtype=np.float64)
    u, v = _basis(a)
    V = A.reshape(-1, 3) - P
    x, y = V @ u, V @ v
    r = np.hypot(x, y)
    rmax = float(r.max()) if len(r) else 0.0
    far = r > 1e-5 * max(1.0, rmax)
    out = dict(one=False, ext=360.0, phi0=0.0, rmax=rmax, u=u, v=v)
    if not far.any():
        return out
    phi = np.degrees(np.arctan2(y[far], x[far])) % 360.0
    H = np.bincount(np.minimum((phi * 10.0).astype(np.int64), 3599), minlength=3600) > 0
    k = np.nonzero(H)[0]
    gaps = np.diff(np.concatenate([k, [k[0] + 3600]]))
    j = int(np.argmax(gaps))
    if gaps[j] < 1790:                                           # keine freie Haelfte: die Achse geht durch das Teil
        return out
    mid = (k[j] + 0.5 * gaps[j]) / 10.0                          # Mitte der freien Seite
    rel = (phi - mid) % 360.0
    lo, hi = float(rel.min()), float(rel.max())
    out.update(ext=hi - lo, phi0=(mid + lo) % 360.0, one=hi - lo <= 180.0 + 1e-3)
    return out


def profile_rot(A, P, a, inf, nb=NB):
    """Wie profile_lin, aber entlang des Drehwinkels (Grad ab inf['phi0'])"""
    P = np.asarray(P, dtype=np.float64)
    V = A - P
    x, y = V @ inf['u'], V @ inf['v']
    r = np.hypot(x, y)
    on = r <= 1e-5 * max(1.0, inf['rmax'])
    mid = inf['phi0'] + 0.5 * inf['ext']
    ph = (np.degrees(np.arctan2(y, x)) - mid + 180.0) % 360.0 - 180.0 + 0.5 * inf['ext']
    ph = np.clip(ph, 0.0, inf['ext'])
    big, small = np.where(on, -np.inf, ph).max(1), np.where(on, np.inf, ph).min(1)      # Punkte auf der Achse haben keinen Winkel
    F, ar, N = _tri_dir(A)
    ok = (ar > 0) & np.isfinite(big) & np.isfinite(small)
    cen = V.mean(1)
    w = np.cross(np.asarray(a, dtype=np.float64), cen)
    rc = np.linalg.norm(w, axis=1)
    nt = np.einsum('ij,ij->i', N, w) / np.maximum(rc, 1e-12)
    return profile(small[ok], big[ok], ar[ok], nt[ok], np.einsum('ij,ij->i', F, w)[ok], nb)


def _half_area(A, P, a, u, v, phi):
    """Schnittflaechen-Moment der Halbebene unter dem Winkel phi (Grad) - und der gegenueberliegenden"""
    d = math.cos(math.radians(phi)) * u + math.sin(math.radians(phi)) * v
    m = np.cross(a, d)
    V = A - P
    h = V @ m
    s = h > 0
    X = s.any(1) & ~s.all(1)
    if not X.any():
        return 0.0, 0.0
    V, h, s = V[X], h[X], s[X]
    one = s.sum(1) == 1
    k = np.where(one, np.argmax(s, 1), np.argmax(~s, 1))
    o = np.stack([k, (k + 1) % 3, (k + 2) % 3], 1)
    ix = np.arange(len(V))[:, None]
    V, h = V[ix, o], h[ix, o]
    p = V[:, 0] + (V[:, 1] - V[:, 0]) * (h[:, 0] / (h[:, 0] - h[:, 1]))[:, None]
    q = V[:, 0] + (V[:, 2] - V[:, 0]) * (h[:, 0] / (h[:, 0] - h[:, 2]))[:, None]
    p, q = np.where(one[:, None], p, q), np.where(one[:, None], q, p)
    rp, rq, zp, zq = p @ d, q @ d, p @ a, q @ a
    out = []
    for sg in (1.0, -1.0):                                       # Integral r^2 dz ueber den Rand, an der Achse abgeschnitten
        r0, r1 = np.maximum(sg * rp, 0.0), np.maximum(sg * rq, 0.0)
        out.append(abs(float(((r0 * r0 + r0 * r1 + r1 * r1) / 3.0 * (zq - zp)).sum())))
    return out[0], out[1]


def sweep_planes(A, P, a, inf):
    """Halbebenen (Winkel in Grad), deren Querschnitt beim Drehen die Huelle bildet: oertlich groesste Schnittflaechen"""
    P, a = np.asarray(P, dtype=np.float64), np.asarray(a, dtype=np.float64)
    if len(A) > 200000:                                          # sehr feine Netze: jedes k-te Dreieck taugt nicht - lieber weniger Winkel
        n = 24
    else:
        n = 60
    st = 180.0 / n
    r = [_half_area(A, P, a, inf['u'], inf['v'], (k + 0.013) * st) for k in range(n)]
    v = np.array([x[0] for x in r] + [x[1] for x in r])
    top = float(v.max())
    if top <= 0:
        return []
    out = []
    m = len(v)
    for k in range(m):
        if v[k] < 0.02 * top or v[k] < v[k - 1] or v[k] <= v[(k + 1) % m]:
            continue
        lo = min(min(v[(k - j) % m] for j in range(1, 6)), min(v[(k + j) % m] for j in range(1, 6)))
        if v[k] - lo < 0.004 * v[k]:
            continue                                             # rundum gleich (Drehkoerper): da gibt es nichts zu ueberstreichen
        x0, x1 = (k - 1) * st, (k + 1) * st
        for _i in range(12):                                     # Gipfel genau suchen
            a0, a1 = x0 + (x1 - x0) / 3.0, x1 - (x1 - x0) / 3.0
            if _half_area(A, P, a, inf['u'], inf['v'], a0)[0] < _half_area(A, P, a, inf['u'], inf['v'], a1)[0]:
                x0 = a0
            else:
                x1 = a1
        out.append((v[k], (0.5 * (x0 + x1)) % 360.0))
    out.sort(reverse=True)
    if len(out) >= 8 and out[0][0] - out[-1][0] < 0.03 * top and all(q[0] > 0 for q in out) and top - float(v.min()) < 0.03 * top:
        return []                                                # Vieleck, das einen Kreis meint: Drehen aendert nichts
    return [q for _v, q in out[:24]]


def wrap(M, pl, deg):
    """Teil neben der Achse, dessen Ende beim Drehen wieder auf seinen Anfang trifft (deg zwischen free_angle und 360): vordere
    Haelfte + Bogen + hintere Haelfte vereinigt; bei 360 Grad der reine Drehkoerper."""
    import manifold3d as mf
    P, a, m, inf = pl['P'], pl['a'], pl['m'], pl['inf']
    n = max(3, int(round(arc_steps(deg, inf['rmax']) * 360.0 / deg)))
    to, back = _frame(P, inf, a, pl['phi'])
    cs = M.transform(to).slice(0.0).simplify(0.002)
    if cs.is_empty():
        return M
    if deg >= 360.0 - 1e-6:
        return mf.Manifold.revolve(cs, n, 360.0).transform(back)
    k = float(m @ P)
    R = rot_about(a, deg)
    parts = [mf.Manifold.revolve(cs, n, deg).transform(back), M.trim_by_plane(tuple(-m), -k),
             M.trim_by_plane(tuple(m), k).transform(np.column_stack([R, P - R @ P]))]
    return mf.Manifold.batch_boolean([q for q in parts if not q.is_empty()], mf.OpType.Add)


def _frame(P, inf, a, phi):
    """3 x 4 Matrizen: Welt -> (Abstand, Hoehe, quer) der Halbebene phi, und Welt <- (x, y, z) der Drehung ab phi"""
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    d = c * inf['u'] + s * inf['v']
    m = np.cross(a, d)
    P = np.asarray(P, dtype=np.float64)
    to = np.stack([d, np.asarray(a, dtype=np.float64), -m])
    back = np.stack([d, m, np.asarray(a, dtype=np.float64)], 1)
    return np.column_stack([to, -to @ P]), np.column_stack([back, P])


def sweep_sections(M, P, a, inf, peaks):
    """Halbschnitte [(Winkel, CrossSection in Abstand/Hoehe)], die beim Drehen zur Huelle beitragen; None = rundum gleich. Abgetastet wird
    alle 5 bis 10 Grad und genau an den Gipfeln (peaks). Reicht fuer die Vorschau; genau rechnet sweep."""
    import manifold3d as mf
    n = 36 if M.num_tri() < 60000 else 18                        # Schnitte ueber 180 Grad, jeder liefert zwei Halbebenen
    bb = M.bounding_box()
    big = 4.0 * (inf['rmax'] + max(abs(float(v)) for v in bb) + float(np.abs(P).max()) + 1.0)
    half = mf.CrossSection.square((big, 2.0 * big)).translate((0.0, -big))
    S = {}
    for phi in {round((k + 0.013) * 180.0 / n, 6) for k in range(n)} | {round(q % 180.0, 6) for q in peaks}:
        cs = M.transform(_frame(P, inf, a, phi)[0]).slice(0.0).simplify(0.002)      # Punkte mitten auf geraden Kanten weg
        S[phi], S[phi + 180.0] = cs ^ half, cs.mirror((1.0, 0.0)) ^ half
    U = mf.CrossSection.batch_boolean(list(S.values()), mf.OpType.Add)
    top = U.area()
    if top <= 0:
        return None
    facet = 1.1 * (1.0 - math.cos(math.pi / len(peaks))) if len(peaks) >= 12 else 0.0               # Facetten eines Drehkoerpers zaehlen nicht
    core = U.offset(-(0.01 + max(0.006, facet) * inf['rmax']), mf.JoinType.Miter)
    if all((core - cs).area() < 1e-6 * top for cs in S.values()):
        return None
    w = sorted(S)
    k0 = w.index(max(S, key=lambda q: S[q].area()))
    w = w[k0:] + w[:k0]
    cov, out = mf.CrossSection(), []
    for i, phi in enumerate(w):                                  # weg, was der vorige (schon gesicherte) oder der naechste ueberdeckt
        cs = S[phi]
        if i == 0 or (cs - (cov + S[w[(i + 1) % len(w)]])).area() > 2e-4 * top:
            out.append((phi, cs))
            cov = cs
        else:
            cov = cs ^ cov
    return out


def _polar_cut(A, ci, P, a, inf, mid, step):
    """Dreiecke an den Halbebenen des Winkelrasters teilen -> Eckpunkte als (Abstand, Hoehe, Winkel); der Sektor liegt um mid und ist
    schmaler als 180 Grad. Die Punkte bleiben dabei genau auf den ebenen Flaechen des Teils."""
    c, s = math.cos(math.radians(mid)), math.sin(math.radians(mid))
    d0, m0 = c * inf['u'] + s * inf['v'], c * inf['v'] - s * inf['u']

    def polar(B):
        V = B - P
        x, y = V @ d0, V @ m0
        return np.stack([np.hypot(x, y), V @ a, mid + np.degrees(np.arctan2(y, x))], -1)

    def snap(W):
        g = np.round(W[..., 2] / step) * step
        W[..., 2] = np.where(np.abs(W[..., 2] - g) * np.maximum(W[..., 0], 0.05) < 6e-5, g, W[..., 2])       # 0,001 Mikrometer
        return W
    W = snap(polar(A))
    lo, hi = np.floor(W[..., 2].min(1) / step + 1e-9), np.ceil(W[..., 2].max(1) / step - 1e-9)
    todo = hi - lo > 1.5
    done, cd = [W[~todo]], [ci[~todo]]
    B, W, cb = A[todo], W[todo], ci[todo]
    if len(B):
        for g in np.arange(lo[todo].min() + 1, hi[todo].max()) * step:       # aufsteigend: was darunter liegt, ist fertig
            h = W[..., 2] - g
            X = (h.min(1) < 0) & (h.max(1) > 0)
            low = h.max(1) <= 0
            done.append(W[low])
            cd.append(cb[low])
            keep = ~X & ~low
            if X.any():
                w = math.radians(g - mid)
                n = math.cos(w) * m0 - math.sin(w) * d0
                Bx, hx, cx, Wx = B[X], h[X], cb[X], W[X]
                e = (Bx - P) @ n
                e[hx == 0.0] = 0.0
                k = np.argmax(np.where((hx > 0).sum(1) == 1, 1, 0)[:, None] * (hx > 0) + np.where((hx > 0).sum(1) == 1, 0, 1)[:, None] * (hx < 0), 1)
                o = np.stack([k, (k + 1) % 3, (k + 2) % 3], 1)               # Ecke 0 liegt allein auf ihrer Seite (Ecke auf der Ebene zaehlt gegenueber)
                ix = np.arange(len(k))[:, None]
                Bx, e, Wx = Bx[ix, o], e[ix, o], Wx[ix, o]

                def at(i, j):                                                # Schnittpunkt, immer gleich herum gerechnet
                    f = e[:, i] < e[:, j]
                    p, q = np.where(f[:, None], Bx[:, i], Bx[:, j]), np.where(f[:, None], Bx[:, j], Bx[:, i])
                    u, v = np.where(f, e[:, i], e[:, j]), np.where(f, e[:, j], e[:, i])
                    return p + (q - p) * (u / (u - v))[:, None]
                p, q = at(0, 1), at(0, 2)
                z1, z2 = e[:, 1] == 0.0, e[:, 2] == 0.0
                p[z1], q[z2] = Bx[z1, 1], Bx[z2, 2]
                N = np.concatenate([np.stack([Bx[:, 0], p, q], 1), np.stack([p, Bx[:, 1], Bx[:, 2]], 1), np.stack([p, Bx[:, 2], q], 1)])
                up0 = e[:, 0] > 0
                up = np.concatenate([up0, ~up0, ~up0])
                ok = np.concatenate([np.ones(len(k), bool), ~z1, ~z2])
                cn = np.concatenate([cx, cx, cx])
                WN = snap(polar(N))
                on = np.concatenate([np.stack([np.zeros(len(k), bool), np.ones(len(k), bool), np.ones(len(k), bool)], 1),
                                     np.stack([np.ones(len(k), bool), z1, z2], 1), np.stack([np.ones(len(k), bool), z2, np.ones(len(k), bool)], 1)])
                WN[..., 2][on] = g
                done.append(WN[ok & ~up])
                cd.append(cn[ok & ~up])
                B, W, cb = np.concatenate([B[keep], N[ok & up]]), np.concatenate([W[keep], WN[ok & up]]), np.concatenate([cb[keep], cn[ok & up]])
            else:
                B, W, cb = B[keep], W[keep], cb[keep]
        done.append(W)
        cd.append(cb)
    W = np.concatenate(done)
    W[..., :2] = np.round(W[..., :2] * 65536.0) / 65536.0                    # gleiche Flaechen liegen dann bitgenau gleich
    return W[:, ::-1], np.concatenate(cd)                 # (Abstand, Hoehe, Winkel) ist linkshaendig: Umlauf drehen


def _shift_sweep(W, ci, L):
    """Netz W (Abstand, Hoehe, Winkel), dessen Saeulen entlang des Winkels je ein Stueck sind, um L weiterschieben -> (Netz, Farbe): hintere
    Flaechen bleiben, vordere wandern, dazwischen stehen Waende"""
    e1, e2 = W[:, 1, :2] - W[:, 0, :2], W[:, 2, :2] - W[:, 0, :2]
    n = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    go = n > 1e-10 * (1.0 + np.abs(e1).max(1) * np.abs(e2).max(1))
    q = np.round(W.reshape(-1, 3) * 1e5).astype(np.int64)
    _u, inv = np.unique(np.ascontiguousarray(q).view(np.dtype((np.void, 24))).ravel(), return_inverse=True)
    F = inv.reshape(-1, 3)[~go]
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    PQ = np.concatenate([W[~go][:, [0, 1]], W[~go][:, [1, 2]], W[~go][:, [2, 0]]])
    N = int(inv.max()) + 1
    key, rev = E[:, 0].astype(np.int64) * N + E[:, 1], E[:, 1].astype(np.int64) * N + E[:, 0]
    k, first, cnt = np.unique(key, return_index=True, return_counts=True)
    kr, cr = np.unique(rev, return_counts=True)
    j = np.minimum(np.searchsorted(kr, k), len(kr) - 1)
    net = cnt - np.where(kr[j] == k, cr[j], 0)
    f = np.repeat(first[net > 0], net[net > 0])                              # Rand der liegen bleibenden Flaechen
    p, r = PQ[f, 0], PQ[f, 1]
    up = np.array([0.0, 0.0, L])
    wall = np.concatenate([np.stack([r, p, p + up], 1), np.stack([r, p + up, r + up], 1)])
    out = W.copy()
    out[go] += up
    cw = np.tile(ci[~go], 3)[f]                                              # die Wand hat die Farbe der Flaeche, an der sie haengt
    return np.concatenate([out, wall]), np.concatenate([ci, cw, cw])


def _off_main(w, step, end=1e9):
    """Sektorgrenzen nie auf eine Hauptebene (0, 90 ...) legen: dort trennt sweep den fertigen Koerper"""
    return w + step if abs((w + 45.0) % 90.0 - 45.0) < 1e-6 and w + 1.5 * step < end else w


def _sectors(M, P, a, inf, cuts, step):
    """Teil in Sektoren teilen, in denen jeder Kreis um die Achse nur ein Stueck des Teils trifft -> [(W, ci, Umriss)]"""
    import manifold3d as mf
    P = np.asarray(P, dtype=np.float64)
    bb = M.bounding_box()
    h = 4.0 * (max(abs(float(v)) for v in bb) + float(np.abs(P).max()) + 1.0)
    n = int(round(360.0 / step))
    ax = mf.Manifold.cylinder(2.0 * h, AXIS_R, AXIS_R, n, True).transform(_frame(P, inf, a, 0.0)[1])
    if not (M ^ ax).is_empty():
        M = M - ax                                                           # die Achse selbst (dort gibt es keinen Winkel); kommt am Ende wieder dazu
    out, todo = [], list(zip(cuts, cuts[1:] + [cuts[0] + 360.0]))
    while todo:
        e0, e1 = todo.pop()
        if e1 - e0 < 0.5 * step:
            continue
        if e1 - e0 > 172.0:
            k = _off_main(step * round(0.5 * (e0 + e1) / step), step, e1)
            todo += [(e0, k), (k, e1)]
            continue
        Q = M
        for w, sg in ((e0, 1.0), (e1, -1.0)):                                # zwischen den beiden Halbebenen
            c, s = math.cos(math.radians(w)), math.sin(math.radians(w))
            m = sg * (c * inf['v'] - s * inf['u'])
            Q = Q.trim_by_plane(tuple(m), float(m @ P))
        if Q.is_empty():
            continue
        A, ci = _from_mf(Q)
        W, cw = _polar_cut(A, ci, P, np.asarray(a, dtype=np.float64), inf, 0.5 * (e0 + e1), step)
        e = W[:, 1:, :2] - W[:, :1, :2]
        n_ = e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0]
        T = W[n_ < 0]
        T = T[np.abs(n_[n_ < 0]) > 1e-9]
        U = mf.CrossSection([t[::-1, :2] for t in T], mf.FillRule.Positive) if len(T) else mf.CrossSection()
        if abs(0.5 * np.abs(n_[n_ < 0]).sum() - U.area()) > 1e-4 * U.area() + 1e-6 and e1 - e0 > 1.5 * step:
            k = _off_main(step * round(0.5 * (e0 + e1) / step), step, e1)                         # mehrere Stuecke auf einem Kreis: Sektor halbieren
            todo += [(e0, k), (k, e1)]
            continue
        out.append((W, cw, U, e0, e1))
    return out


def _solid(A, ci):
    """Dreiecke + Farbnummern -> Manifold in doppelter Genauigkeit (csg.manifold_from_arrays rechnet einfach genau; bei den sehr schmalen
    Dreiecken hier gingen dabei Stuecke verloren) oder None"""
    import manifold3d as mf
    q = np.round(np.asarray(A).reshape(-1, 3) * 1e5).astype(np.int64)
    _u, first, inv = np.unique(np.ascontiguousarray(q).view(np.dtype((np.void, 24))).ravel(), return_index=True, return_inverse=True)
    F = inv.reshape(-1, 3)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    F, ci = F[ok], np.asarray(ci)[ok]
    if not len(F):
        return None
    k, kf, ki = np.unique(F.ravel() * 4096 + np.repeat(ci, 3), return_index=True, return_inverse=True)      # je Farbe ein eigener Punkt
    pos = F.ravel()[kf]
    V = np.column_stack([np.asarray(A).reshape(-1, 3)[first[pos]], (k % 4096).astype(np.float64)])
    lead = np.full(int(pos.max()) + 1, -1, dtype=np.int64)
    lead[pos[::-1]] = np.arange(len(pos))[::-1]
    dup = np.nonzero(lead[pos] != np.arange(len(pos)))[0]
    M = mf.Manifold(mf.Mesh64(vert_properties=V, tri_verts=ki.reshape(-1, 3).astype(np.uint64), merge_from_vert=dup.astype(np.uint64),
                              merge_to_vert=lead[pos][dup].astype(np.uint64)))
    return None if M.status() != mf.Error.NoError or M.is_empty() else M


def _tidy(M, tol):
    """Punkte wegnehmen, die weniger als tol ausmachen; Farbgrenzen bleiben stehen"""
    import manifold3d as mf
    me = M.to_mesh64()
    F, V = np.array(me.tri_verts, dtype=np.int64), np.array(me.vert_properties, dtype=np.float64, order='C')
    c = np.rint(np.nan_to_num(V[F[:, 0], 3])).astype(np.int64)
    k, n = np.unique(c, return_counts=True)
    if len(k) < 2:
        return M.as_original().simplify(tol)
    o = np.argsort(c, kind='stable')                                         # je Farbe ein eigener Abschnitt: darueber hinweg wird nichts vereinfacht
    first = mf.Manifold.reserve_ids(len(k))
    R = mf.Manifold(mf.Mesh64(vert_properties=V, tri_verts=F[o].astype(np.uint64), merge_from_vert=np.array(me.merge_from_vert, dtype=np.uint64),
                              merge_to_vert=np.array(me.merge_to_vert, dtype=np.uint64),
                              run_index=np.concatenate([[0], np.cumsum(n) * 3]).astype(np.uint64), run_original_id=np.arange(first, first + len(k)).astype(np.uint32)))
    return M if R.status() != mf.Error.NoError else R.simplify(tol)


def _flip_slivers(M, h=0.004):
    """Dreiecke, die fast ein Strich sind, haben eine zufaellige Richtung und erschienen als Linie auf der glatten Flaeche: die laengste
    Kante umlegen, dann gehoeren ihre Punkte zu den Nachbarn. Die Form aendert sich um weniger als h mm."""
    import manifold3d as mf
    me = M.to_mesh64()
    V, F = np.array(me.vert_properties, dtype=np.float64, order='C'), np.array(me.tri_verts, dtype=np.int64)
    X = V[:, :3]
    pt = np.arange(len(V))
    pt[np.array(me.merge_from_vert, dtype=np.int64)] = np.array(me.merge_to_vert, dtype=np.int64)

    def shape(t):
        p = X[t]
        e = np.linalg.norm(np.roll(p, -1, axis=-2) - p, axis=-1)
        n = np.cross(p[..., 1, :] - p[..., 0, :], p[..., 2, :] - p[..., 0, :])
        return e, n, np.linalg.norm(n, axis=-1) / np.maximum(e.max(-1), 1e-12)
    e, _n, ht = shape(F)
    todo = np.nonzero((ht < h) & (e.max(1) > 0.05))[0]
    if not len(todo) or len(todo) > 5000:
        return M
    Q = pt[F]
    at = {(int(q[i]), int(q[(i + 1) % 3])): k for k, q in enumerate(Q) for i in range(3)}
    done = 0
    for k in todo[np.argsort(-e[todo].max(1))].tolist():
        ek, _nk, hk = shape(F[k])
        i = int(ek.argmax())
        x, y, c = (int(F[k][(i + j) % 3]) for j in range(3))
        m = at.get((int(pt[y]), int(pt[x])))
        if hk >= h or m is None:
            continue
        j = [int(q) for q in pt[F[m]]].index(int(pt[y]))
        d = int(F[m][(j + 2) % 3])
        if (pt[c], pt[d]) in at or (pt[d], pt[c]) in at or abs(V[c, 3] - V[d, 3]) > 0.5:
            continue                                                         # Farbgrenze oder die neue Kante gibt es schon
        new = np.array([[c, x, d], [d, y, c]])
        _e2, n2, h2 = shape(new)
        n1 = shape(F[m])[1]
        if h2.min() <= hk or (n2 @ n1).min() <= 0.0:
            continue
        for t in (F[k], F[m]):
            for r in range(3):
                at.pop((int(pt[t[r]]), int(pt[t[(r + 1) % 3]])), None)
        F[k], F[m] = new
        for q in (k, m):
            for r in range(3):
                at[int(pt[F[q][r]]), int(pt[F[q][(r + 1) % 3]])] = q
        done += 1
    if not done:
        return M
    R = mf.Manifold(mf.Mesh64(vert_properties=V, tri_verts=F.astype(np.uint64), merge_from_vert=np.array(me.merge_from_vert, dtype=np.uint64),
                              merge_to_vert=np.array(me.merge_to_vert, dtype=np.uint64)))
    return R if R.status() == mf.Error.NoError and abs(R.volume() / M.volume() - 1.0) < 1e-4 else M


def _axis_hits(M, P, a, inf):
    """Hoehen, in denen die Achse die Oberflaeche trifft (sortiert)"""
    me = M.to_mesh64()
    Q = np.asarray(me.vert_properties)[:, :3] - np.asarray(P, dtype=np.float64)
    F = np.asarray(me.tri_verts).astype(np.int64)
    x, y, h = (Q @ np.asarray(w, dtype=np.float64) for w in (inf['u'], inf['v'], a))
    x, y, h = x[F], y[F], h[F]
    k = [x[:, i] * y[:, j] - x[:, j] * y[:, i] for i, j in ((1, 2), (2, 0), (0, 1))]
    s = k[0] + k[1] + k[2]
    ok = np.abs(s) > 1e-9
    b = np.stack(k, 1)[ok] / s[ok][:, None]
    g = b.min(1) > -1e-6
    return np.unique((b[g] * h[ok][g]).sum(1))


def _bend_back(X, P, a, inf, z, turn, hits):
    """Koerper aus (Abstand, Hoehe, Winkel * z) zurueck in den Raum: nur die Punkte wandern, der Aufbau des Netzes bleibt"""
    P, a = np.asarray(P, dtype=np.float64), np.asarray(a, dtype=np.float64)

    def bend(V):
        r, h = V[:, 0].copy(), V[:, 1].copy()
        on = r < 1.05 * AXIS_R                                               # der feine Kanal um die Achse schliesst sich: seine Raender
        if on.any():                                                         # werden je zu einem Punkt auf der Achse
            r[on] = 0.0
            u, inv = np.unique(np.round(h[on], 7), return_inverse=True)
            g = np.concatenate([[0], np.cumsum(np.diff(u) > 0.5 * AXIS_R)])
            first, last = np.nonzero(np.diff(g, prepend=-1))[0], np.nonzero(np.diff(g, append=g[-1] + 1))[0]
            c = 0.5 * (u[first] + u[last])
            if len(hits):                                                    # dorthin, wo die Achse das Teil wirklich trifft
                j = np.clip(np.searchsorted(hits, c), 1, max(1, len(hits) - 1)) if len(hits) > 1 else np.zeros(len(c), dtype=int)
                t = np.where(np.abs(hits[j - 1] - c) < np.abs(hits[j] - c), hits[j - 1], hits[j])
                c = np.where(np.abs(t - c) < 5.0 * AXIS_R, t, c)
            h[on] = c[g][inv.ravel()]
        th = np.round((turn - V[:, 2] / z) * 1e9) / 1e9 % 360.0
        w = np.radians(th)
        co, si = np.where(th % 180.0 == 90.0, 0.0, np.cos(w)), np.where(th % 180.0 == 0.0, 0.0, np.sin(w))      # auf den Hauptebenen ganz genau
        return P + (r * co)[:, None] * inf['u'] + (r * si)[:, None] * inf['v'] + h[:, None] * a
    return X.mirror((0.0, 0.0, 1.0)).warp_batch(bend)                        # (Abstand, Hoehe, Winkel) ist linkshaendig, daher gespiegelt


def sweep(M, P, a, inf, peaks, deg):
    """Der beim Drehen um deg Grad ueberstrichene Koerper als Manifold. In (Abstand, Hoehe, Winkel) ist Drehen ein gerades Schieben: jeder
    Sektor wird dort geschoben und alles vereinigt, erst danach wird zurueckgebogen. Anfang und Ende sind genau die Flaechen des Teils."""
    import manifold3d as mf
    P = np.asarray(P, dtype=np.float64)
    step = 90.0 / math.ceil(arc_steps(360.0, inf['rmax']) / 4.0)              # teilt 90 Grad: spiegelgleiche Seiten ergeben gleiche Boegen
    pk = sorted(peaks)                                                       # geteilt wird zwischen den Gipfeln
    cuts = [0.5 * (x + y) for x, y in zip(pk, pk[1:] + [pk[0] + 360.0])] if len(pk) > 1 else [0.0, 90.0, 180.0, 270.0]
    cuts = sorted({_off_main(round(c / step) * step, step) % 360.0 for c in cuts})
    S = _sectors(M, P, a, inf, cuts, step)
    if not S:
        return M
    if abs(deg) >= 360.0 - 1e-6:                                             # ganz herum: ein reiner Drehkoerper
        U = mf.CrossSection.batch_boolean([x[2] for x in S], mf.OpType.Add)
        U = (U + U.translate((-AXIS_R * 1.05, 0.0))).simplify(0.002)
        return mf.Manifold.revolve(U, int(round(360.0 / step)), 360.0).transform(_frame(P, inf, a, 0.0)[1])
    q = lambda w: round(w * 65536.0) / 65536.0                               # Zweierbrueche: gleiche Winkel sind bitgenau gleich
    L = q(abs(deg))
    dim = 2.0 * max(1.0, max(float(np.abs(x[0][..., :2]).max()) for x in S))
    z = 2.0 ** math.ceil(math.log2(8.0 * dim / step))
    parts, rng = [], []
    for W, ci, _U, _e0, _e1 in S:
        B, cb = _shift_sweep(W, ci, L)
        rng.append((float(B[..., 2].min()), float(B[..., 2].max())))
        B[..., 2] *= z
        T = _solid(B, cb)
        if T is None:
            return None
        parts.append(T)
    ev = sorted({round(w % 360.0, 9) for x in rng for w in x})
    free = [(e1 - e0, 0.5 * (e0 + e1)) for e0, e1 in zip(ev, ev[1:] + [ev[0] + 360.0]) if all((0.5 * (e0 + e1) - lo) % 360.0 > hi - lo for lo, hi in rng)]
    turn = min(0.0, deg)
    c0 = q(max(free)[1]) if free else 0.0 - q(turn)                          # rundum belegt: zwei Haelften, genau auf einer Hauptebene getrennt
    halves, hits = [], _axis_hits(M, P, a, inf)
    for w0, w1 in (((c0, c0 + 360.0),) if free else ((c0, c0 + 180.0), (c0 + 180.0, c0 + 360.0))):
        put = []
        for T, (lo, hi) in zip(parts, rng):                                  # alles in das Fenster w0 .. w1 legen
            k = math.floor((lo - w1) / 360.0)
            while w0 + 360.0 * k < hi:
                x0, x1 = w0 + 360.0 * k, w1 + 360.0 * k
                k += 1
                if x1 <= lo:
                    continue
                X = T
                if lo < x0:
                    X = X.trim_by_plane((0.0, 0.0, 1.0), x0 * z)
                if hi > x1:
                    X = X.trim_by_plane((0.0, 0.0, -1.0), -x1 * z)
                if not X.is_empty():
                    put.append(X.translate((0.0, 0.0, (w0 - x0) * z)))
        X = _tidy(mf.Manifold.batch_boolean(put, mf.OpType.Add), SIMP).refine_to_length(1.01 * step * z)
        R = _bend_back(X, P, a, inf, z, turn if free else q(turn), hits)
        if R.is_empty() or R.volume() <= 0:
            return None
        halves.append(R)
    return _flip_slivers(_tidy(halves[0] if free else halves[0] + halves[1], FINE))


# ---------------------------------------------------------------- Erweitern: fertige Auftraege
def plan_lin(objs, n, end, pattern=True):
    """Alles, was sich beim Ziehen nicht aendert: Schnittstelle, Muster. n = Achse, end = +1 / -1 (gezogenes Ende)"""
    A = np.concatenate([arrays(o)[0] for o in objs])
    n = np.asarray(n, dtype=np.float64)
    pf = profile_lin(A, n)
    c, smooth = best_cut(pf, end)
    pl = dict(kind='lin', n=n, c=c, end=1 if end >= 0 else -1, smooth=smooth, pattern=None, size=pf['m1'] - pf['m0'])
    if pattern and len(objs) == 1:
        try:
            pl['pattern'] = find_pattern(A, n)
        except Exception:   # noqa - Muster ist nur ein Angebot
            pl['pattern'] = None
    return pl


def plan_rot(objs, P, a):
    A = np.concatenate([arrays(o)[0] for o in objs])
    a = np.asarray(a, dtype=np.float64)
    inf = axis_info(A, P, a)
    pl = dict(kind='rot', P=np.asarray(P, dtype=np.float64), a=a, inf=inf, one=bool(inf['one']))
    if inf['one']:
        pf = profile_rot(A, P, a, inf)
        c, _s = best_cut(pf, 1)
        pl['phi'] = inf['phi0'] + c
        d = math.cos(math.radians(pl['phi'])) * inf['u'] + math.sin(math.radians(pl['phi'])) * inf['v']
        pl['m'] = np.cross(a, d)
        pl['phis'] = [pl['phi']]
    return pl


def free_angle(pl):
    """So weit (Grad) laesst sich ein Teil neben der Achse drehen, bis Ende und Anfang sich treffen"""
    return 360.0 - pl['inf']['ext']


def extend_lin(objs, pl, d, periods=None):
    """Auswahl um d mm erweitern (periods = k: stattdessen k ganze Wiederholungen des Musters) -> neue Objekte"""
    n, end = pl['n'], pl['end']
    if periods is not None and pl.get('pattern') and len(objs) == 1:
        o = objs[0]
        A, ci, names = arrays(o)
        r = pattern_insert(A, ci, n, pl['pattern'], int(periods))
        if r is None:
            raise DuplError('Das Muster ließ sich nicht fortsetzen')
        d = pl['pattern']['p'] * int(periods)
        out = [_pattern_group(o, n, pl['pattern'], int(periods), _measure(r[0])) or mesh_like(o, r[0], r[1], names)]
    else:
        d = float(d)
        if d <= 0:
            raise DuplError('Die Länge muss größer als 0 sein')
        f = Lin(n, pl['c'], d)
        out = [_ext(o, f) for o in objs]
    if end < 0:                                                  # am anderen Ende gezogen: alles um d zurueck
        for q in out:
            q.pos = [round(float(q.pos[i] - d * n[i]), 6) + 0.0 for i in range(3)]
            q.touch()
    return out


def sweep_prep(pl, o):
    """Ein Teil, durch das die Drehachse geht: (Manifold, Farbnummern, Farben, Lage zur Achse, Gipfel, Halbschnitte) - einmal je Auftrag"""
    have = pl.setdefault('prep', {})
    r = have.get(id(o))
    if r is None:
        A, ci, names = arrays(o)
        ci, names = _main_first(A, ci, names)
        M = csg.manifold_from_arrays(A, ci, repair=True)
        if M is None:
            raise DuplError('„%s“ ist kein geschlossener Körper', o.name)
        inf = axis_info(A, pl['P'], pl['a'])                     # jedes Teil hat seine eigene Huelle
        pk = sweep_planes(A, pl['P'], pl['a'], inf)
        R = np.linalg.norm(A - pl['P'], axis=2)                  # Kugel um ihre Mitte: alle Ecken und Flaechen gleich weit weg
        ball = len(A) >= 100 and R.min() > 0.999 * R.max() and np.linalg.norm(A.mean(1) - pl['P'], axis=1).min() > 0.93 * R.max()
        r = have[id(o)] = (M, ci, names, inf, pk, None if ball else sweep_sections(M, pl['P'], pl['a'], inf, pk))
    return r


def extend_rot(objs, pl, deg):
    """Auswahl um deg Grad (Vorzeichen = Richtung) weiterdrehen und durchgehend fuellen -> neue Objekte"""
    deg = float(deg)
    if abs(deg) < 1e-9:
        raise DuplError('Der Winkel muss größer als 0 sein')
    deg = max(-360.0, min(360.0, deg))
    P, a = pl['P'], pl['a']
    if pl['one'] and abs(deg) < free_angle(pl) - 0.02:
        f = Rot(P, a, pl['m'], abs(deg), pl['inf']['rmax'])
        out = [_ext(o, f) for o in objs]
        if deg < 0:                                              # andere Richtung: das Ganze zurueckdrehen
            R = tuple(tuple(float(x) for x in r) for r in rot_about(a, deg))
            for q in out:
                sc.rotate_obj(q, R, tuple(float(x) for x in P))
        return out
    out = []
    for o in objs:
        A, ci, names = arrays(o)
        ci, names = _main_first(A, ci, names)
        M = csg.manifold_from_arrays(A, ci, repair=True)
        if M is None:
            raise DuplError('„%s“ ist kein geschlossener Körper', o.name)
        if pl['one']:
            R = wrap(M, pl, abs(deg))
            if deg < 0:
                B = rot_about(a, deg)
                R = R.transform(np.column_stack([B, P - B @ P]))
        else:
            M, ci, names, inf, pk, secs = sweep_prep(pl, o)
            if secs is None:
                if len(objs) == 1:
                    raise DuplError('Um diese Achse ist das Teil schon rundum gleich')
                out.append(o.clone())                            # dieses Teil aendert sich beim Drehen nicht
                continue
            R = sweep(M, P, a, inf, pk, deg)
            if R is None:                                        # Notweg: jeden Halbschnitt einzeln herumfuehren
                import manifold3d as mf
                B, k = rot_about(a, deg), arc_steps(360.0, inf['rmax'])
                R = mf.Manifold.batch_boolean([M, M.transform(np.column_stack([B, P - B @ P]))] + [
                    mf.Manifold.revolve(cs, k, abs(deg)).transform(_frame(P, inf, a, phi if deg > 0 else phi + deg)[1]) for phi, cs in secs], mf.OpType.Add)
        if R.is_empty() or R.volume() <= 0:
            raise DuplError('Das Teil ließ sich so nicht drehen')
        B, cb = _from_mf(R)
        out.append(mesh_like(o, B, np.clip(cb, 0, len(names) - 1), names))
    return out


# ---------------------------------------------------------------- Vorschlag fuer den Winkel
def auto_step(objs, P, a):
    """Winkel je Stueck, mit dem es sauber aussieht: neben der Achse gerade so weit, dass sich nichts ueberdeckt; liegt die Achse im
    Teil, so eng, dass sich die Stuecke aussen beruehren (geschlossene Form). Immer ein Teiler von 360."""
    A = np.concatenate([arrays(o)[0] for o in objs])
    inf = axis_info(A, P, a)
    if inf['one'] and inf['ext'] <= 100.0:
        return float(next((q for q in NICE if q >= inf['ext'] * 0.999), 180))
    if len(A) > 100000:
        A = A[:: len(A) // 100000 + 1]
    V = A - np.asarray(P, dtype=np.float64)
    t = np.linspace(0.0, 1.0, max(3, min(65, 400000 // max(len(V), 1) // 3)))[:-1]
    E = np.concatenate([V[:, i, None, :] + (V[:, (i + 1) % 3] - V[:, i])[:, None, :] * t[None, :, None] for i in range(3)]).reshape(-1, 3)
    x, y = E @ inf['u'], E @ inf['v']
    r = np.hypot(x, y)
    far = r >= 0.93 * inf['rmax']
    if not far.any():
        return 15.0
    ph = np.degrees(np.arctan2(y[far], x[far])) % 360.0
    H = np.zeros(1440, dtype=bool)
    H[np.minimum((ph * 4.0).astype(np.int64), 1439)] = True
    k = int(np.minimum(ph[int(np.argmax(r[far]))] * 4.0, 1439))
    miss, lo, hi = 12, 0, 0                                      # Luecken bis 3 Grad (Netzweite) ueberspringen
    for sg in (1, -1):
        gap = j = last = 0
        while gap <= miss and j < 720:
            j += 1
            if H[(k + sg * j) % 1440]:
                last, gap = j, 0
            else:
                gap += 1
        if sg > 0:
            hi = last
        else:
            lo = last
    w = (lo + hi + 1) / 4.0
    if w >= 170.0:
        return 15.0                                              # rundum gleich: da gibt es keinen besseren Vorschlag
    return float(max([q for q in NICE if q <= max(1.0, w * 1.08)]))
