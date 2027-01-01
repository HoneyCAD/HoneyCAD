# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Farbige Lithophane (ohne Tk): dünne Schichten Cyan, Magenta und Gelb in einer weißen Platte, flach gedruckt.

Je Farbpunkt (px mm) liegen unten die Farbschichten übereinander, erst Cyan, dann Magenta, dann Gelb, der Rest bis zur gemeinsamen Höhe ist Weiß. Jede
Farbe wird ein eigener Körper: Der Slicer gibt ihm sein Filament. So braucht ein Bild nur rund 20 Filamentwechsel, egal wie groß es ist."""
import manifold3d as mf
import numpy as np

from hc.i18n import T

from . import optik
from .formen import koerper
from .halter import gross, prisma

BASE = 0.2                                       # weiße Grundschicht
FUGE = 0.002                                     # so viel kleiner ist jede Farbfläche: Ecken, die sich nur in einem Punkt berühren, bleiben getrennt
ROLLEN = ('C', 'M', 'Y')
NAMEN = {'C': 'Cyan', 'M': 'Magenta', 'Y': 'Gelb', 'W': 'Weiß'}
_ST = {}
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]])
MIX = 0.10                                       # Hub des Mischrasters (sRGB 0 .. 1)


def stapel(d):
    key = (d['fset'], int(d['n_col']), round(float(d['lh']), 3))
    if key not in _ST:
        if len(_ST) > 6:
            _ST.clear()
        _ST[key] = optik.Stapel(*key)
    return _ST[key]


def hoehe(d):
    """Dicke von Grundschicht und Farbzone zusammen"""
    return BASE + int(d['n_col']) * float(d['lh'])


def punkte(x0, x1, y0, y1, px):
    """Farbpunkte über einem Rechteck -> (Kanten x, Kanten y, Mitten x, Mitten y)"""
    nx, ny = max(1, int(round((x1 - x0) / px))), max(1, int(round((y1 - y0) / px)))
    ex, ey = np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1)
    return ex, ey, (ex[1:] + ex[:-1]) / 2.0, (ey[1:] + ey[:-1]) / 2.0


def _rechtecke(B, ex, ey):
    """Felder einer Ja/Nein-Karte (Reihen, Spalten) als wenige Rechtecke"""
    offen, out = {}, []
    for i in range(B.shape[0] + 1):
        neu = {}
        if i < B.shape[0]:
            z = np.diff(np.concatenate([[0], B[i].astype(np.int8), [0]]))
            for a, b in zip(np.nonzero(z == 1)[0].tolist(), np.nonzero(z == -1)[0].tolist()):
                neu[a, b] = offen.pop((a, b), i)
        for (a, b), i0 in offen.items():
            x0, x1, y0, y1 = ex[a], ex[b], ey[i0], ey[i]
            out.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        offen = neu
    return out


def flaechen(B, ex, ey, rand):
    R = _rechtecke(B, ex, ey)
    if not R:
        return None
    C = mf.CrossSection(R, mf.FillRule.Positive)
    return C if rand is None else C ^ rand


def farbkoerper(idx, ex, ey, rand, st, z0=BASE):
    """idx = Stapel je Farbpunkt (Reihen von unten, Spalten). rand = bis hierhin reicht die Farbe (CrossSection).
    -> ({Rolle: Körper}, Aussparung im Weiß, Zahl der Filamentwechsel)"""
    Q = st.combos[idx]                                           # (Reihen, Spalten, 3)
    oben = np.cumsum(Q, axis=2)
    unten = oben - Q
    teile, hohl, wechsel = {r: [] for r in ROLLEN}, [], 0
    for k in range(st.n):
        a, b = z0 + k * st.lh, z0 + (k + 1) * st.lh
        voll, zahl = np.zeros(idx.shape, dtype=bool), 0
        for i, r in enumerate(ROLLEN):
            B = (unten[..., i] <= k) & (k < oben[..., i])
            if not B.any():
                continue
            C = flaechen(B, ex, ey, rand).offset(-FUGE, mf.JoinType.Miter, 2.0)
            if C.is_empty():                                     # nur ein Hauch am Rand
                continue
            zahl += 1
            voll |= B
            teile[r].append(prisma(C, a, b))
        if voll.any():
            hohl.append(prisma(flaechen(voll, ex, ey, rand).offset(FUGE, mf.JoinType.Miter, 2.0), a, b))
        wechsel += zahl
    add = mf.OpType.Add
    return {r: mf.Manifold.batch_boolean(t, add) for r, t in teile.items() if t}, mf.Manifold.batch_boolean(hohl, add) if hohl else None, wechsel


def folie(d, umriss, farbe, st=None, weiss=None, wo=None):
    """Farbige Platte: umriss (CrossSection), farbe(X, Y) -> sRGB (.., 3) an diesen Stellen. weiss = Körper aus Weiß (None: glatte Folie in der Höhe der
    Farbzone). wo(X, Y) -> hier darf Farbe hin (sonst überall bis knapp vor den Rand). -> (Liste (Körper, Rolle), Wechsel, (idx, ex, ey))"""
    st = st or stapel(d)
    x0, y0, x1, y1 = umriss.bounds()
    ex, ey, mx, my = punkte(x0, x1, y0, y1, float(d['px']))
    X, Y = np.meshgrid(mx, my)
    F = farbe(X, Y)
    if d.get('mix'):                                             # Farbverläufe: benachbarte Punkte wechseln sich ab, das Auge mischt sie
        n, m = X.shape
        R = (np.tile(BAYER, (n // 4 + 1, m // 4 + 1))[:n, :m] + 0.5) / 16.0 - 0.5
        F = np.clip(F + (MIX * R)[..., None], 0.0, 1.0)
    idx = st.waehle(F.reshape(-1, 3), span(d), float(d['sat']) / 100.0).reshape(X.shape)
    if wo is not None:
        idx[~wo(X, Y)] = 0
    K, hohl, wechsel = farbkoerper(idx, ex, ey, gross(umriss, -0.8), st)
    W = prisma(umriss, 0.0, hoehe(d)) if weiss is None else weiss
    if hohl is not None:
        W = W - hohl
    return [(W, 'W')] + [(K[r], r) for r in ROLLEN if r in K], wechsel, (idx, ex, ey)


def span(d):
    """So viel dicker als an der hellsten Stelle darf das Weiß werden"""
    return max(0.4, float(d['dmax']) - float(d['dmin']))


def nachschlagen(karte, werte, x, y, weich=0.35):
    """Werte je Stapel (n[, 3]) an den Stellen x, y (mm) der Karte (idx, ex, ey), an den Kanten der Farbpunkte etwas weich: das Licht streut dort auch"""
    from scipy.ndimage import gaussian_filter, map_coordinates
    idx, ex, ey = karte
    A = werte[idx]
    px = ex[1] - ex[0], ey[1] - ey[0]
    fein = 3
    A = np.repeat(np.repeat(A, fein, 0), fein, 1)
    s = (weich / px[1] * fein, weich / px[0] * fein)
    q = [(np.asarray(y) - ey[0]) / px[1] * fein - 0.5, (np.asarray(x) - ex[0]) / px[0] * fein - 0.5]
    if A.ndim == 3:
        return np.stack([map_coordinates(gaussian_filter(A[..., i], s, mode='nearest'), q, order=1, mode='nearest') for i in range(A.shape[2])], -1)
    return map_coordinates(gaussian_filter(A, s, mode='nearest'), q, order=1, mode='nearest')


def zusammen(listen):
    """Mehrere Folien: je Rolle ein Körper -> Liste (Körper, Rolle)"""
    out = {}
    for L in listen:
        for M, r in L:
            out.setdefault(r, []).append(M)
    return [(mf.Manifold.compose(out[r]) if len(out[r]) > 1 else out[r][0], r) for r in ('W',) + ROLLEN if r in out]


def teile(d, paare, wo=''):
    """(Körper, Rolle) -> Teile mit Filamentfarbe und Namen"""
    f = optik.set_fils(d['fset'])
    return [dict(mesh=M, color=f[r]['hex'], name=(wo + ' ' if wo else '') + T(NAMEN[r])) for M, r in paare]


__all__ = ['BASE', 'folie', 'farbkoerper', 'flaechen', 'hoehe', 'koerper', 'nachschlagen', 'span', 'stapel', 'teile', 'zusammen']
