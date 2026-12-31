# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Scharfe Kanten grosser Dreiecksnetze als Felder (fuer die dezente Umrisslinie in der 3D-Ansicht) und die Linienfarbe,
die sich nach der Helligkeit der angrenzenden Flaechen richtet (auf Schwarz hell, auf hellen Farben dunkel).
Kleine Formen laufen weiter ueber fillet.find_sharp_edges (kennt Vielecke und T-Stoesse); hier geht es um Tempo."""
import math

import numpy as np

from . import rustcore

DARK = 0.30                       # Helligkeit (0..1), unter der eine Flaeche als dunkel gilt
ON_DARK = (0.50, 0.57, 0.68)      # Linie auf dunklen Flaechen: helles Graublau
ON_MIXED = (0.36, 0.42, 0.52)     # an der Grenze dunkel / hell: mittleres Graublau (auf beiden Seiten zu sehen)


def luminance(rgb):
    c = np.asarray(rgb, dtype=np.float64)
    return c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114


def edge_colors(lo, hi, edge_rgb):
    """Linienfarbe je Kante aus der dunkelsten (lo) und hellsten (hi) angrenzenden Flaeche. -> (m, 3) float32."""
    lo, hi = np.asarray(lo, dtype=np.float64), np.asarray(hi, dtype=np.float64)
    out = np.empty((len(lo), 3), dtype='f4')
    out[:] = np.asarray(edge_rgb, dtype='f4')
    out[lo < DARK] = ON_MIXED
    out[hi < DARK] = ON_DARK
    return out


def feature_edges(tris, colors=None, min_deg=28.0, max_edges=250000, tol=1e-5, size=(1.0, 1.0, 1.0), dicht=False):
    """tris (n, 3, 3) mal size, colors (n, 3) Werte 0..1 oder None -> (A (m,3), B (m,3), lo (m,), hi (m,)) oder None.
    Eine Kante zaehlt, wenn sich an ihr Flaechen um mehr als min_deg abknicken oder verschiedene Farben treffen.
    Offene Raender (nur eine Flaeche) zaehlen nicht - an T-Stoessen gaebe das Striche mitten in ebenen Flaechen.
    None, wenn es mehr als max_edges waeren (z. B. Reliefs: lauter Striche, langsam), und mit dicht auch bei offenen Raendern (dort
    fehlten an T-Stoessen Kanten). Seit 0.191.0 rechnet hc_rust.crease (dieselben
    Zahlen, 600 000 Dreiecke in 52 statt 1320 ms); der Rest dieser Funktion gilt ohne das Modul."""
    if hasattr(rustcore.R, 'crease'):
        t = np.asarray(tris)
        t = np.ascontiguousarray(t, dtype=np.float32 if t.dtype == np.float32 else np.float64).reshape(-1, 3, 3)
        c = None if colors is None or len(colors) != len(t) else np.ascontiguousarray(colors, dtype=np.float64).reshape(-1, 3)
        return rustcore.R.crease(t, tuple(float(x) for x in size), c, math.cos(math.radians(min_deg)), max_edges, tol, dicht)
    from . import deform as df
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3) * np.asarray(size, dtype=np.float64)
    if len(tris) == 0:
        return None
    v, f, ok = df.weld(tris, tol)
    if len(f) == 0:
        return None
    p = v[f]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    ln = np.sqrt((n * n).sum(1))
    good = ln > 1e-14
    n[good] /= ln[good][:, None]
    nf = len(f)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e.sort(axis=1)
    key = e[:, 0].astype(np.int64) * (len(v) + 1) + e[:, 1]
    fidx = np.tile(np.arange(nf), 3)
    order = np.argsort(key, kind='stable')
    ks, fs = key[order], fidx[order]
    starts = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    cnt = np.diff(np.r_[starts, len(ks)])
    if dicht and (cnt < 2).any():
        return None
    first = np.repeat(fs[starts], cnt)
    # haarfeine Dreiecke (Splitter und winzige Stufen boolescher Rechnungen, 0.185.1) stehen oft quer und gaeben Striche mitten in glatten
    # Flaechen: knicken sie gegen ihren Nachbarn an der laengsten Seite ab, bekommen sie dessen Richtung
    lang = np.sqrt(((v[e[:, 0]] - v[e[:, 1]]) ** 2).sum(1)).reshape(3, nf)
    seite, lang = lang.argmax(0), lang.max(0)
    fein = ln < np.minimum(2.5e-2 * lang, 5e-2 * lang * lang)
    if fein.any():
        wo = np.empty(len(ks), dtype=np.int64)
        wo[order] = np.repeat(np.arange(len(starts)), cnt)                              # Seite -> Nummer der Kante
        s = np.flatnonzero(fein)
        k = wo[seite[s] * nf + s]
        a, b = fs[starts[k]], fs[starts[k] + np.minimum(1, cnt[k] - 1)]
        nb = np.where(a == s, b, a)
        for _ in range(4):
            q = ~good[s] | ((n[s] * n[nb]).sum(1) < math.cos(math.radians(min_deg)))
            n[s[q]] = n[nb[q]]
        good[s] = True
    d = (n[fs] * n[first]).sum(1)
    d[~good[fs] | ~good[first]] = 1.0
    d[d < -0.9995] = 1.0                                   # Wand an Wand (zwei Teile beruehren sich): kein Knick
    sharp = (cnt >= 2) & (np.minimum.reduceat(d, starts) < math.cos(math.radians(min_deg)))
    if colors is not None and len(colors) == len(ok):
        c = np.asarray(colors, dtype=np.float64).reshape(-1, 3)[ok]
        lum = luminance(c)
        cid = (np.rint(c * 255.0).astype(np.int64) * np.array([65536, 256, 1])).sum(1)
        sharp |= (cnt >= 2) & (np.maximum.reduceat((cid[fs] != cid[first]).astype(np.int8), starts) > 0)
        lo, hi = np.minimum.reduceat(lum[fs], starts), np.maximum.reduceat(lum[fs], starts)
    else:
        lo = hi = np.full(len(starts), 0.5)
    m = int(sharp.sum())
    if m > max_edges:
        return None
    ev = e[order][starts[sharp]]
    return v[ev[:, 0]], v[ev[:, 1]], lo[sharp], hi[sharp]
