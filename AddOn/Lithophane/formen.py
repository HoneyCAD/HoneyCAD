# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Netze der Lithophane (ohne Tk): Platte, Bogen, Lampenschirm, Kugel. Koordinaten in mm, z nach oben, vorn ist -y.

Alle Formen sind gleich gebaut: ein Raster aus Punkten auf der glatten Seite, dazu je Punkt die Richtung, in die die Wand waechst, und die Dicke aus dem
Bild. So entsteht das Netz direkt und ist von selbst geschlossen (schale)."""
import math

import manifold3d as mf
import numpy as np

from hc.gearcalc import MechError
from hc.i18n import T

PI = math.pi
GLATT = 1.5                                      # Reihenabstand (mm) auf der glatten Seite: dort ist nichts zu sehen
CELL = {0: 0.7, 1: 0.35, 2: 0.22, 3: 0.14}       # Rasterweite (mm) je Feinheit; eine 0.4er Duese loest waagerecht kaum feiner auf
MAX_CELLS = 640000                               # hoechstens so viele Felder (je zwei Dreiecke)


def raster(breite, hoehe, fine, zellen=MAX_CELLS):
    """-> (Spalten, Reihen, Weite)"""
    c = max(CELL[int(fine)], math.sqrt(breite * hoehe / zellen))
    return max(8, int(math.ceil(breite / c))), max(8, int(math.ceil(hoehe / c))), c


def _quads(a, b, c, e, S=None):
    """Vierecke a b c e (gegen den Uhrzeiger) zu Dreiecken. S = Dicke je Ecke: die Diagonale liegt so, dass Kanten im Bild glatt laufen"""
    a, b, c, e = a.ravel(), b.ravel(), c.ravel(), e.ravel()
    if S is None:
        return np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, e], 1)])
    gut = np.abs(S[a] - S[c]) <= np.abs(S[b] - S[e])
    return np.concatenate([np.where(gut[:, None], np.stack([a, b, c], 1), np.stack([a, b, e], 1)),
                           np.where(gut[:, None], np.stack([a, c, e], 1), np.stack([b, c, e], 1))])


def _gitter(n0, nz, n, ring):
    """Nummern der vier Ecken aller Felder eines Rasters mit nz Reihen und n Spalten ab Ecke n0 (Spalten nach rechts von aussen gesehen)"""
    j = np.arange(n if ring else n - 1)
    j1 = (j + 1) % n
    i = np.arange(nz - 1)[:, None] * n + n0
    return i + j, i + j1, i + n + j1, i + n + j


def _seite(ka, kb, za, zb):
    """Streifen zwischen zwei Punktreihen ka, kb (Nummern), die beide von unten nach oben laufen (za, zb = Lage). Blick: a links, b rechts"""
    i = j = 0
    out = []
    while i < len(ka) - 1 or j < len(kb) - 1:
        if j == len(kb) - 1 or (i < len(ka) - 1 and za[i + 1] <= zb[j + 1]):
            out.append((ka[i], kb[j], ka[i + 1]))
            i += 1
        else:
            out.append((ka[i], kb[j], kb[j + 1]))
            j += 1
    return np.array(out, dtype=np.int64)


def schale(A, I, ring, S=None, deckel=None, innen=False):
    """Geschlossener Koerper aus der Aussenflaeche A (Reihen von unten nach oben, Spalten gegen den Uhrzeiger von oben gesehen, 3) und der Innenflaeche I
    (gleich viele Spalten). ring: laeuft rundum. deckel = ((x, y, z) aussen, (x, y, z) innen): oben zu, sonst offen. S = Dicken zu A bzw. I (innen)
    -> (Ecken, Dreiecke)"""
    na, n = A.shape[:2]
    ni = I.shape[0]
    V = [A.reshape(-1, 3), I.reshape(-1, 3)]
    oI = na * n
    sa = si = None
    if S is not None:
        sa = np.concatenate([S.ravel(), np.zeros(ni * n)]) if not innen else None
        si = np.concatenate([np.zeros(na * n), S.ravel()]) if innen else None
    a, b, c, e = _gitter(0, na, n, ring)
    F = [_quads(a, b, c, e, sa)]
    a, b, c, e = _gitter(oI, ni, n, ring)
    F.append(_quads(b, a, e, c, si))
    j = np.arange(n if ring else n - 1)
    j1 = (j + 1) % n
    F.append(_quads(oI + j, oI + j1, j1, j))                     # unten
    la, li = (na - 1) * n, oI + (ni - 1) * n
    if deckel is None:
        F.append(_quads(la + j, la + j1, li + j1, li + j))
    else:
        V.append(np.asarray(deckel, dtype=float).reshape(2, 3))
        m = oI + ni * n
        F.append(np.stack([la + j, la + j1, np.full(len(j), m)], 1))
        F.append(np.stack([li + j1, li + j, np.full(len(j), m + 1)], 1))
    if not ring:
        ka, ki = np.arange(na) * n, oI + np.arange(ni) * n
        za, zi = A[:, 0, 2], I[:, 0, 2]
        F.append(_seite(ki, ka, zi, za))
        F.append(_seite(ka + n - 1, ki + n - 1, za, zi))
    return np.concatenate(V), np.concatenate(F)


def koerper(V, F, was):
    M = mf.Manifold(mf.Mesh(vert_properties=np.ascontiguousarray(V, dtype=np.float32), tri_verts=np.ascontiguousarray(F, dtype=np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise MechError(T('Das Teil „%s“ ließ sich mit diesen Maßen nicht aufbauen.') % T(was))
    return M


def flaeche(P, ring, S=None):
    """Nur die sichtbare Haut (fuer die Licht-Vorschau) -> Dreiecke zu P.reshape(-1, 3)"""
    return _quads(*_gitter(0, P.shape[0], P.shape[1], ring), None if S is None else S.ravel())


# ------------------------------------------------------------------ Querschnitt rundum
class Rundum:
    """Querschnitt eines Lampenschirms: rund (ecken 0) oder ein Vieleck mit runden Ecken. a = Abstand Mitte - Seite (bei rund der Radius).
    u = Lage entlang des Umfangs in mm ab der Mitte vorn, gegen den Uhrzeiger von oben gesehen"""

    def __init__(self, ecken, rund, n, a):
        self.ecken, self.rc = int(ecken), 0.0
        t = np.arange(n) / float(n)
        if self.ecken < 3:
            th = 2.0 * PI * t - PI / 2.0
            self.N = np.stack([np.cos(th), np.sin(th)], 1)
            self.M = np.zeros((n, 2))
            self.rund, self.umfang = True, 2.0 * PI * a
        else:
            k = self.ecken
            self.rund = False
            self.rc = rc = min(max(0.3, float(rund)), 0.9 * a)
            halb = (a - rc) * math.tan(PI / k)                   # halbe gerade Seite
            seg, bog = 2.0 * halb, rc * 2.0 * PI / k
            self.umfang = k * (seg + bog)
            s = t * self.umfang + halb                           # u = 0 liegt mitten auf Seite 0
            i = np.floor(s / (seg + bog)).astype(int)
            r = s - i * (seg + bog)
            gerade = r < seg
            phi = -PI / 2.0 + i * 2.0 * PI / k + np.where(gerade, 0.0, (r - seg) / max(rc, 1e-9))
            self.N = np.stack([np.cos(phi), np.sin(phi)], 1)
            p0 = -PI / 2.0 + i * 2.0 * PI / k
            n0, t0 = np.stack([np.cos(p0), np.sin(p0)], 1), np.stack([-np.sin(p0), np.cos(p0)], 1)
            q = np.where(gerade, r - halb, halb) / max(a - rc, 1e-9)
            self.M = n0 + t0 * q[:, None]                        # Mitte der Rundung, auf a - rc = 1 bezogen
        self.u = t * self.umfang
        self.u = np.where(self.u > self.umfang / 2.0, self.u - self.umfang, self.u)

    def punkte(self, a):
        """a (Reihen,) oder (Reihen, n) -> (Reihen, n, 2)"""
        a = np.asarray(a, dtype=float)
        a = a[:, None] if a.ndim == 1 else a
        if self.rund:
            return a[..., None] * self.N[None]
        return np.maximum(a - self.rc, 0.0)[..., None] * self.M[None] + np.minimum(self.rc, a)[..., None] * self.N[None]

    def polygon(self, a, teil=1):
        """Umriss als Flaeche (CrossSection)"""
        P = self.punkte(np.array([float(a)]))[0]
        return mf.CrossSection([P[::teil]], mf.FillRule.Positive)


# ------------------------------------------------------------------ Umrisse der Platten
OUTLINES = [('rect', 'Rechteck'), ('round', 'Rund'), ('heart', 'Herz'), ('hex', 'Sechseck'), ('star', 'Stern')]


def umriss(art, W, H, r=0.0, n=160):
    """Umriss der Platte als Punkte gegen den Uhrzeiger, Breite W und Hoehe H, Mitte bei 0"""
    if art == 'rect':
        r = min(float(r), 0.49 * min(W, H))
        if r < 0.05:
            return np.array([(-W / 2, -H / 2), (W / 2, -H / 2), (W / 2, H / 2), (-W / 2, H / 2)])
        out = []
        for cx, cy, a0 in ((W / 2 - r, -H / 2 + r, -90), (W / 2 - r, H / 2 - r, 0), (-W / 2 + r, H / 2 - r, 90), (-W / 2 + r, -H / 2 + r, 180)):
            a = np.radians(a0 + np.linspace(0, 90, 17))
            out.append(np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1))
        return np.concatenate(out)
    t = np.linspace(0.0, 2.0 * PI, n, endpoint=False)
    if art == 'heart':
        t = np.linspace(0.0, 2.0 * PI, 2 * n, endpoint=False)
        P = np.stack([16.0 * np.sin(t) ** 3, 13.0 * np.cos(t) - 5.0 * np.cos(2 * t) - 2.0 * np.cos(3 * t) - np.cos(4 * t)], 1)[::-1]
    elif art == 'hex':
        a = np.radians(np.arange(6) * 60.0)
        P = np.stack([np.cos(a), np.sin(a)], 1)
    elif art == 'star':
        a = np.radians(np.arange(10) * 36.0 - 90.0 + 36.0)
        P = np.stack([np.cos(a), np.sin(a)], 1) * np.where(np.arange(10) % 2 == 0, 1.0, 0.52)[:, None]
    else:
        P = np.stack([np.cos(t), np.sin(t)], 1)
    lo, hi = P.min(0), P.max(0)
    return (P - (lo + hi) / 2.0) / (hi - lo) * np.array([W, H])


def rand_abstand(P, x, y):
    """Abstand jedes Rasterpunkts (x (n,), y (m,)) zum Umriss P, innen positiv (mm) -> (m, n)"""
    X = np.stack(np.meshgrid(x, y), -1).reshape(-1, 2)
    Q = np.roll(P, -1, 0)
    best = np.full(len(X), 1e18)
    innen = np.zeros(len(X), dtype=bool)
    for a, b in zip(P, Q):
        d = b - a
        t = np.clip((X - a) @ d / max(float(d @ d), 1e-12), 0.0, 1.0)
        q = X - a - t[:, None] * d
        np.minimum(best, (q * q).sum(1), out=best)
        kreuz = (a[1] > X[:, 1]) != (b[1] > X[:, 1])
        if kreuz.any():
            innen ^= kreuz & (X[:, 0] < a[0] + (X[:, 1] - a[1]) * d[0] / (d[1] if d[1] else 1e-12))
    return (np.sqrt(best) * np.where(innen, 1.0, -1.0)).reshape(len(y), len(x))
