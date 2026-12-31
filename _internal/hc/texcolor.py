# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Farben aus Texturen (seit 0.151.0): je Dreieck eine Farbe - fuer den Import "Mit Textur" (GLB/glTF) und den CYMK Mischer.

HoneyCAD speichert und zeichnet Netze mit einer Farbe je Dreieck. Eine Textur wird darum beim Import auf die Dreiecke uebertragen:
sample() liest sie an mehreren Stellen je Dreieck; refine() teilt Dreiecke, ueber die ein Farbwechsel laeuft, bis sie fein genug
sind (gemeinsame Kanten werden auf beiden Seiten gleich geteilt - das Netz bleibt dicht); quantize() fasst aehnliche Farben zu
hoechstens K zusammen (CIELAB); clean() entfernt Farb-Sprenkel. Ohne Tk, nur numpy/scipy."""
import numpy as np

from . import bigmesh, kerne
from .colorplate import lab

DIFF = 30.0              # Farbunterschied (groesster Kanal, 0..255) innerhalb eines Dreiecks, ab dem es geteilt wird
BARY4 = np.array([[1, 1, 1], [4, 1, 1], [1, 4, 1], [1, 1, 4]], dtype=np.float64)
BARY4 = BARY4 / BARY4.sum(1, keepdims=True)
BARY7 = np.array([[1, 1, 1], [8, 1, 1], [1, 8, 1], [1, 1, 8], [1, 1, 0.1], [0.1, 1, 1], [1, 0.1, 1]], dtype=np.float64)
BARY7 = BARY7 / BARY7.sum(1, keepdims=True)
BARYN = np.array([[i, j, 12 - i - j] for i in range(13) for j in range(13 - i)], dtype=np.float64) / 12.0     # grosse Dreiecke: 91 Stellen
PORTION = 30000          # so viele Dreiecke auf einmal beim Ablesen der Textur (passt in den schnellen Speicher eines Kerns)
LINE = 0.35              # mm: so fein werden Farbgrenzen geteilt (eine Druckbahn mit 0,4-mm-Duese ist 0,42 mm breit)


def to_lin(c):
    c = np.asarray(c, dtype=np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float32), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


class Material:
    """Grundfarbe (linear) und Textur eines Materials. tex = (H, W, 3) uint8 sRGB oder None; mat = 2x3 (Textur-Verschiebung,
    KHR_texture_transform); wrap = (S, T): 'r' wiederholen, 'c' Rand festhalten, 'm' spiegeln."""

    def __init__(self, factor=(1, 1, 1), tex=None, mat=None, wrap=('r', 'r')):
        self.factor = np.asarray(factor, dtype=np.float32)[:3]
        self.tex, self.mat, self.wrap = tex, mat, wrap

    def _wrap(self, v, n, mode):
        if mode == 'c':
            return np.clip(v, 0, n - 1)
        if mode == 'm':
            v = np.mod(v, 2 * n)
            return np.where(v >= n, 2 * n - 1 - v, v)
        return np.mod(v, n)

    def place(self, UV):
        """Ecken (n, 3, 2) -> Texturstellen (Verschiebung eingerechnet). Liegt der rechte/untere Rand eines Dreiecks genau auf einer
        Kachelgrenze (u = 1), zaehlt er noch zu dieser Kachel - sonst holte das Wiederholen dort die Farbe vom anderen Ende."""
        if self.mat is not None:
            UV = UV @ self.mat[:, :2].T + self.mat[:, 2]
        hi = UV.max(1, keepdims=True)
        flat0 = (np.abs(hi) < 1e-7) & (hi - UV.min(1, keepdims=True) < 1e-7)     # ganz auf u = 0: erste Spalte
        edge = (np.abs(hi - np.round(hi)) < 1e-7) & (np.abs(UV - hi) < 1e-7) & ~flat0
        return np.where(edge, UV - 1e-5, UV)

    def color(self, uv, vc=None, placed=False):
        """sRGB 0..1 (n, 3) an den Texturstellen uv (n, 2) - der Bildpunkt selbst, nicht gemittelt: an Farbgrenzen entstuenden sonst
        schmale Streifen aus Mischfarben; vc = Eckfarbe (linear) oder None"""
        n = len(uv) if uv is not None else len(vc)
        if self.tex is None or uv is None:
            c = np.tile(self.factor, (n, 1))
            if vc is not None:
                c = c * vc
            return to_srgb(c)
        if self.mat is not None and not placed:
            uv = uv @ self.mat[:, :2].T + self.mat[:, 2]
        H, W = self.tex.shape[:2]
        x = self._wrap(np.floor(uv[:, 0] * W).astype(np.int64), W, self.wrap[0])
        y = self._wrap(np.floor(uv[:, 1] * H).astype(np.int64), H, self.wrap[1])
        c = self.tex[y, x].astype(np.float32) / 255.0
        if vc is not None or (np.abs(self.factor - 1) > 1e-4).any():
            c = to_lin(c) * self.factor
            if vc is not None:
                c = c * vc
            c = to_srgb(c)
        return c.astype(np.float32)


def _points(UV, VC, b):
    """Stelle b (baryzentrisch) aller Dreiecke -> (uv, vc)"""
    uv = None if UV is None else UV[:, 0] * b[0] + UV[:, 1] * b[1] + UV[:, 2] * b[2]
    vc = None if VC is None else VC[:, 0] * b[0] + VC[:, 1] * b[1] + VC[:, 2] * b[2]
    return uv, vc


def sample(mats, M, UV, VC, bary=BARY4):
    """Farben (n, Stellen, 3) sRGB 0..1: mats = Liste Material, M = Material je Dreieck, UV/VC = Ecken (n, 3, 2/3) oder None"""
    out = np.empty((len(M), len(bary), 3), dtype=np.float32)
    for mi in np.unique(M):
        sel = slice(None) if (M == mi).all() else np.nonzero(M == mi)[0]
        u, v = None if UV is None else mats[mi].place(UV[sel]), None if VC is None else VC[sel]
        for k, b in enumerate(bary):
            uv, vc = _points(u, v, b)
            if uv is None and vc is None:
                out[sel, k] = to_srgb(mats[mi].factor)
            else:
                out[sel, k] = mats[mi].color(uv, vc, True)
    return out


def _teile(fn, n):
    """fn(a, b) fuer alle n Zeilen in Stuecken von PORTION, auf allen Kernen -> Ergebnisse der Reihe nach"""
    return kerne.map_ordered(lambda a: fn(a, min(n, a + PORTION)), range(0, n, PORTION))


def mitte(mats, M, UV, VC):
    """Farbe je Dreieck (n, 3) 0..255: die mittigste seiner vier Stellen, kein Mittelwert (saubere Farbkanten)"""
    rgb = np.empty((len(M), 3), dtype=np.float32)

    def stueck(a, b):
        q = slice(a, b)
        S = sample(mats, M[q], None if UV is None else UV[q], None if VC is None else VC[q])
        d = np.stack([np.abs(S - S[:, k:k + 1]).sum((1, 2)) for k in range(S.shape[1])], 1)
        rgb[q] = S[np.arange(len(S)), np.argmin(d, 1)] * 255.0
    _teile(stueck, len(M))
    return rgb


def weld_ids(A):
    """Nummer je Ecke (n, 3) - gleiche Lage (Raster 1e-6 der Groesse) = gleiche Nummer; -> (ids, Anzahl)"""
    V = np.asarray(A, dtype=np.float64).reshape(-1, 3)
    lo, hi = zip(*_teile(lambda a, b: (V[a:b].min(0), V[a:b].max(0)), len(V)))
    mn = np.min(lo, axis=0)
    span = max(float((np.max(hi, axis=0) - mn).max()), 1e-12)
    key = np.empty(len(V), np.int64)

    def stueck(a, b):
        q = ((V[a:b] - mn) / span * 1048575.0).round().astype(np.int64)
        key[a:b] = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
    _teile(stueck, len(V))
    u, _first, inv = bigmesh.uniq(key)
    return inv.reshape(-1, 3), len(u)


def refine(A, mats, M, UV, VC, lmin, max_tris=1500000, rounds=14):
    """Dreiecke teilen, ueber die ein Farbwechsel laeuft, bis ihre Kanten hoechstens lmin lang sind. -> (A, M, UV, VC)"""
    for _ in range(rounds):
        E = np.linalg.norm(A[:, [1, 2, 0]] - A, axis=2)                  # Kante k: Ecke k -> k+1
        long_ = E.max(1) > lmin
        if not long_.any() or len(A) >= max_tris:
            break
        idx = np.nonzero(long_)[0]
        hot = []
        for sel, b in ((E[idx].max(1) > 3 * lmin, BARYN), (E[idx].max(1) <= 3 * lmin, BARY7)):     # grosse dichter abtasten: auch
            q = idx[sel]                                                 # eine Ecke in anderer Farbe zaehlt
            if len(q):
                S = sample(mats, M[q], None if UV is None else UV[q], None if VC is None else VC[q], b)
                hot.append(q[((S.max(1) - S.min(1)).max(1) * 255.0) > DIFF])
        hot = np.concatenate(hot)
        if not len(hot):
            break
        ids, nv = weld_ids(A)
        a, b = ids, ids[:, [1, 2, 0]]
        key = np.minimum(a, b).astype(np.int64) * nv + np.maximum(a, b)
        mark = np.zeros(E.shape, bool)
        mark[hot] = E[hot] > np.minimum(lmin, E[hot].max(1, keepdims=True) * 0.999)
        split = np.isin(key, np.unique(key[mark]))                       # beide Seiten einer Kante gleich
        A, M, UV, VC = _split(A, M, UV, VC, split)
    return A, M, UV, VC


def _split(A, M, UV, VC, sp):
    """Dreiecke an den markierten Kanten (Mitte) teilen: 1 Kante -> 2, 2 -> 3, 3 -> 4 Dreiecke"""
    n = sp.sum(1)
    parts = [np.nonzero(n == 0)[0]]
    arrs = [x for x in (A, UV, VC) if x is not None]
    out = [[x[parts[0]]] for x in arrs]
    MO = [M[parts[0]]]

    def emit(idx, rot, tris):
        """rot: je Dreieck die Ecke, die nach vorn kommt; tris: Dreiecke aus 0,1,2 (Ecken) und 3,4,5 (Mitten 01, 12, 20)"""
        if not len(idx):
            return
        o = (rot[:, None] + np.arange(3)) % 3
        for q, x in enumerate(arrs):
            P = x[idx[:, None], o]
            Q = np.concatenate([P, (P + P[:, [1, 2, 0]]) * 0.5], axis=1)
            for t in tris:
                out[q].append(Q[:, t])
        for _t in tris:
            MO.append(M[idx])
    i1 = np.nonzero(n == 1)[0]
    emit(i1, np.argmax(sp[i1], axis=1), ([0, 3, 2], [3, 1, 2]))
    i2 = np.nonzero(n == 2)[0]
    emit(i2, (np.argmin(sp[i2], axis=1) + 1) % 3, ([0, 3, 2], [3, 1, 4], [3, 4, 2]))       # ungeteilt ist Kante 20
    i3 = np.nonzero(n == 3)[0]
    emit(i3, np.zeros(len(i3), np.int64), ([0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]))
    res = [np.concatenate(o) for o in out]
    it = iter(res)
    return next(it), np.concatenate(MO), (next(it) if UV is not None else None), (next(it) if VC is not None else None)


def areas(A):
    return np.concatenate(_teile(lambda a, b: np.linalg.norm(np.cross(A[a:b, 1] - A[a:b, 0], A[a:b, 2] - A[a:b, 0]), axis=1) * 0.5, len(A)) or [np.zeros(0)])


def quantize(rgb, w, k=96, iters=14):
    """Aehnliche Farben zusammenfassen: rgb (n, 3) 0..255, w = Flaeche -> (Nummer je Dreieck, Farben (m, 3) uint8), m <= k"""
    c = np.clip(np.asarray(rgb, dtype=np.float32).round(), 0, 255).astype(np.int64)
    key = ((c[:, 0] >> 2) << 12) | ((c[:, 1] >> 2) << 6) | (c[:, 2] >> 2)
    u, inv = np.unique(key, return_inverse=True)
    inv = inv.ravel()
    wb = np.maximum(np.bincount(inv, weights=w, minlength=len(u)), 1e-12)
    mean = np.stack([np.bincount(inv, weights=w * c[:, i], minlength=len(u)) / wb for i in range(3)], 1)
    L = lab(mean)
    if len(u) <= k:
        lb, cen = np.arange(len(u)), mean
    else:
        C = [int(np.argmax(wb))]                                         # Start: haeufigste, dann weit entfernte, haeufige Farben
        d = ((L - L[C[0]]) ** 2).sum(1)
        sw = wb ** 0.5
        for _ in range(k - 1):
            j = int(np.argmax(d * sw))
            C.append(j)
            d = np.minimum(d, ((L - L[j]) ** 2).sum(1))
        cl = L[C].copy()
        for _ in range(iters):
            lb = np.argmin(((L[:, None, :] - cl[None]) ** 2).sum(2), axis=1)
            s = np.bincount(lb, weights=wb, minlength=len(cl))
            for i in range(3):
                cl[:, i] = np.where(s > 0, np.bincount(lb, weights=wb * L[:, i], minlength=len(cl)) / np.maximum(s, 1e-12), cl[:, i])
        s = np.bincount(lb, weights=wb, minlength=len(cl))
        cen = np.stack([np.bincount(lb, weights=wb * mean[:, i], minlength=len(cl)) / np.maximum(s, 1e-12) for i in range(3)], 1)
        used = np.nonzero(s > 0)[0]
        re = np.zeros(len(cl), np.int64)
        re[used] = np.arange(len(used))
        lb, cen = re[lb], cen[used]
    return lb[inv], np.clip(cen.round(), 0, 255).astype(np.uint8)


def neighbours(A):
    """Nachbar-Dreiecke ueber gemeinsame Kanten -> (t1, t2, Laenge der Kante); nur Kanten mit genau zwei Dreiecken"""
    ids, nv = weld_ids(A)
    key = np.empty(ids.shape, np.int64)

    def stueck(i, j):
        a, b = ids[i:j], ids[i:j][:, [1, 2, 0]]
        key[i:j] = np.minimum(a, b).astype(np.int64) * nv + np.maximum(a, b)
    _teile(stueck, len(ids))
    key = key.ravel()
    o = bigmesh.argsort(key)
    ks = key[o]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    ok = np.ones(len(same), bool)
    ok &= (same == 0) | (ks[np.maximum(same - 1, 0)] != ks[same])
    ok &= (same + 2 >= len(ks)) | (ks[np.minimum(same + 2, len(ks) - 1)] != ks[same])
    same = same[ok]
    e1, e2 = o[same], o[same + 1]
    P, t1 = A.reshape(-1, 3), e1 // 3
    ln = np.empty(len(e1))

    def lang(i, j):
        e, t = e1[i:j], t1[i:j]
        ln[i:j] = np.linalg.norm(P[np.where(e == 3 * t + 2, e - 2, e + 1)] - P[e], axis=1)
    _teile(lang, len(e1))
    return t1, e2 // 3, ln


def clean(lb, nb, ar, min_area, rounds=8):
    """Farb-Sprenkel entfernen: zusammenhaengende Flecken unter min_area gehen an den Nachbarn mit der laengsten gemeinsamen
    Grenze. lb = Nummer je Dreieck, nb = neighbours(A), ar = areas(A). -> neue Nummern"""
    lb = np.asarray(lb, dtype=np.int64)
    a, b, ln = nb
    if min_area <= 0 or not len(a):
        return lb.copy()
    fleck, first = None, lb                                               # Fleck je Dreieck, Farbnummer je Fleck
    for _ in range(rounds):
        # Jede Runde arbeitet nur noch mit den Flecken der vorigen und den Kanten zwischen ihnen: was zusammengehoert, bleibt zusammen
        same = first[a] == first[b]
        nc, comp = bigmesh.comps(len(first), a[same], b[same])
        fleck = comp if fleck is None else comp[fleck]
        alt, first = first, np.zeros(nc, np.int64)
        first[comp] = alt
        ca = np.bincount(fleck, weights=ar, minlength=nc)
        d = ~same
        a, b, ln = comp[a[d]], comp[b[d]], ln[d]
        x, y, w = np.concatenate([a, b]), np.concatenate([b, a]), np.concatenate([ln, ln])
        m = (ca[x] < min_area) & ((ca[y] > ca[x]) | ((ca[y] == ca[x]) & (y > x)))
        if not m.any():
            break
        K = int(first.max()) + 1
        uk, _first, ui = bigmesh.uniq(x[m].astype(np.int64) * K + first[y[m]])
        sw = np.bincount(ui.ravel(), weights=w[m])
        src, dst = np.divmod(uk, K)                                       # aufsteigend: je Fleck stehen seine Nachbarfarben beisammen
        ab = np.flatnonzero(np.r_[True, src[1:] != src[:-1]])
        gr = np.repeat(np.arange(len(ab)), np.diff(np.r_[ab, len(src)]))
        top = np.flatnonzero(sw == np.maximum.reduceat(sw, ab)[gr])      # laengste Grenze; bei Gleichstand gilt die letzte
        last = np.empty(len(ab), np.int64)
        last[gr[top]] = top
        new = first.copy()
        new[src[last]] = dst[last]
        if (new == first).all():
            break
        first = new
    return first[fleck]


def bake(A, mats, M, UV, VC, k=96, lmin=None, min_area=None):
    """Alles zusammen -> (A, Nummer je Dreieck, Farben (m, 3) uint8)"""
    lmin = lmin or LINE
    A, M, UV, VC = refine(A, mats, M, UV, VC, lmin)
    rgb = mitte(mats, M, UV, VC)
    ar = areas(A)
    lb, pal = quantize(rgb, ar, k)
    if len(pal) > 1:
        lb = clean(lb, neighbours(A), ar, (lmin * 0.5) ** 2 if min_area is None else min_area)
    return A, lb, pal
