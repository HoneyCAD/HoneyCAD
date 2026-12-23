# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Muster aus aller Welt (seit 0.98.0): Verzierungen fuer die Aussenwand der Vase, in Ordnern nach Herkunft.

Es sind stilisierte, nachempfundene Motive - Baender und Flaechenmuster, wie sie auf Gefaessen, Stoffen und Bauten der genannten
Kulturen vorkommen (Maeander, Lotosfries, Donnermuster, Seigaiha ...), keine Kopien bestimmter Stuecke.

Jedes Muster ist eine Kachel: ein Hoehenbild (0 = Wand, 1 = volle Reliefhoehe) ueber einem Feld von 1 Abstand Breite und `hb`
Abstaenden Hoehe, das sich nach rechts und nach oben nahtlos wiederholt. Rundum auf der Vase schliesst es deshalb bei JEDER Anzahl
von Wiederholungen. Zwei Bauarten:
  * Raster-Motive (eckig: Maeander, Donnermuster, Stufenmuster): ein kleines Bild aus Kaestchen, vergroessert, Kanten angeschraegt;
  * Linien-Motive (rund: Wellen, Spiralen, Blueten): Abstand zu Strecken, Boegen und Flaechen -> Rippe mit flachem Ruecken.
Die Kacheln werden beim ersten Gebrauch gerechnet und gemerkt; value() liest sie mit weicher Zwischenrechnung aus.

Oeffentlich: FOLDERS, PATTERNS, name(), folder_of(), value(), preview_image(), cell_mm(), ORDER.
"""
import math
from functools import lru_cache

import numpy as np

from . import surface as sf

RES = 192                  # Bildpunkte je Abstand (Linien-Motive)
EDGE = 0.03                # so weit sitzt die Mitte einer Rahmenlinie (halbe Breite 0,04) vom Rand ihrer Reihe: gestapelt verschmelzen zwei zu einer
H3 = math.sqrt(3.0) / 2.0


# ---------------------------------------------------------------- Werkzeug: Linien-Motive
def _rib(d, w=0.07):
    """Rippe: flacher Ruecken, steile Flanken (1 bis 0,55 w, 0 ab w)"""
    return sf._flat(d, w)


def _fill(sd, bevel=0.04):
    """Flaeche aus dem Abstand zum Rand (innen negativ), Kante angeschraegt"""
    return np.clip(-sd / bevel, 0.0, 1.0)


def _seg(X, Y, x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    if L2 <= 0.0:
        return np.hypot(X - x0, Y - y0)
    t = np.clip(((X - x0) * dx + (Y - y0) * dy) / L2, 0.0, 1.0)
    return np.hypot(X - x0 - t * dx, Y - y0 - t * dy)


def _path(X, Y, pts, closed=False):
    """Abstand zu einem Linienzug"""
    P = list(pts) + ([pts[0]] if closed else [])
    d = np.full(X.shape, np.inf)
    for (x0, y0), (x1, y1) in zip(P[:-1], P[1:]):
        d = np.minimum(d, _seg(X, Y, x0, y0, x1, y1))
    return d


def _inside(X, Y, pts):
    ins = np.zeros(X.shape, bool)
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        if y0 == y1:
            continue
        c = ((y0 > Y) != (y1 > Y)) & (X < (x1 - x0) * (Y - y0) / (y1 - y0) + x0)
        ins ^= c
    return ins


def _poly(X, Y, pts):
    """Abstand zum Rand eines Vielecks, innen negativ"""
    d = _path(X, Y, pts, True)
    return np.where(_inside(X, Y, pts), -d, d)


def _wrapx(f, X, Y, shifts=(-1.0, 0.0, 1.0)):
    """Motiv, das ueber den Rand des Felds reicht: auch die Nachbarn links und rechts zeichnen (groesster Wert)"""
    out = None
    for s in shifts:
        v = f(X - s, Y)
        out = v if out is None else np.maximum(out, v)
    return out


def _hline(Y, y0, hb):
    """Abstand zu einer waagerechten Linie, die sich alle hb wiederholt"""
    d = np.abs(Y - y0)
    return np.minimum(d, hb - d)


def _leaf(X, Y, x0, y0, ang, length, half):
    """Blatt (spitz an beiden Enden, gewoelbt) ab (x0, y0) in Richtung ang (Grad, 0 = nach rechts)"""
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    u = (X - x0) * ca + (Y - y0) * sa
    v = -(X - x0) * sa + (Y - y0) * ca
    t = np.clip(u / length, 0.0, 1.0)
    wv = half * np.sin(math.pi * t) ** 0.75 + 1e-9
    h = np.sqrt(np.clip(1.0 - (v / wv) ** 2, 0.0, 1.0))
    return np.where((u > 0.0) & (u < length), h, 0.0)


def _tri(x):
    """Dreieckswelle mit Periode 1, Werte -1 ... 1 (bei 0 oben, bei 0,5 unten)"""
    return 4.0 * np.abs(sf._frac(x) - 0.5) - 1.0


def _bary(a, b):
    """Dreiecksgitter (Seite 1): die drei Flaechenkoordinaten l1, l2, l3 des Dreiecks, in dem der Punkt liegt (Summe 1).
    l * H3 ist der Abstand zur jeweiligen Seite."""
    q = b / H3
    p = a - 0.5 * q
    fp, fq = sf._frac(p), sf._frac(q)
    up = fp + fq <= 1.0
    l1 = np.where(up, 1.0 - fp - fq, fp + fq - 1.0)
    l2 = np.where(up, fp, 1.0 - fq)
    l3 = np.where(up, fq, 1.0 - fp)
    return l1, l2, l3


# ---------------------------------------------------------------- Werkzeug: Raster-Motive
def _rows(rows):
    """Zeilen von oben nach unten ('X' = erhaben) -> Feld, Zeile 0 = unten"""
    w = len(rows[0])
    assert all(len(r) == w for r in rows), rows
    return np.array([[1.0 if c == 'X' else 0.0 for c in r] for r in rows[::-1]])


def _blur_wrap(T, r, wrap_rows=True):
    """Mittelwert ueber (2r+1) x (2r+1) - schraegt die Kanten an. Seitlich laeuft das Bild um (rundum nahtlos); nach oben und
    unten ebenfalls, ausser bei wrap_rows=False: dann endet es dort (die Randzeile wird fortgesetzt)."""
    if r < 1:
        return T
    acc = np.zeros_like(T)
    for s in range(-r, r + 1):
        acc += np.roll(T, s, axis=1)
    T = acc / (2 * r + 1)
    if wrap_rows:
        acc = np.zeros_like(T)
        for s in range(-r, r + 1):
            acc += np.roll(T, s, axis=0)
        return acc / (2 * r + 1)
    n = T.shape[0]
    Pd = np.pad(T, ((r, r), (0, 0)), mode='edge')
    acc = np.zeros_like(T)
    for s in range(2 * r + 1):
        acc += Pd[s:s + n]
    return acc / (2 * r + 1)


def _raster(M, res):
    """Kaestchen-Bild -> (Kachel, Kachel fuer den Rand, Hoehe in Abstaenden). Die Kachel wiederholt sich nahtlos; die zweite
    ist an Ober- und Unterkante NICHT mit der Nachbarreihe verrechnet - sie gilt am Rand eines Streifens (siehe value, rows)."""
    h, w = M.shape
    k = max(3, int(round(float(res) / w)))
    T = np.kron(M, np.ones((k, k)))
    r = max(1, int(round(0.17 * k)))
    return _blur_wrap(T, r), _blur_wrap(T, r, False), float(h) / float(w)


# ================================================================ Griechisch
def _gr_meander(res):
    M = _rows(['......',
               'XXXXXX',
               '......',
               '.XXXXX',
               '.X...X',
               '.X.X.X',
               '.X.X.X',
               '.XXX.X',
               '.....X',
               'XXXXXX',
               '......'])
    return _raster(M, res)


def _gr_wave(X, Y):
    hb, cy, R0, turns, k = 1.2, 0.6, 0.36, 1.5, 0.76
    t = np.linspace(0.0, 1.0, 80)
    th = math.pi - t * turns * 2.0 * math.pi                     # im Uhrzeigersinn ab ganz links, nach innen
    r = R0 * (1.0 - k * t)
    rb = R0 * (1.0 - k * 0.75 / turns)                           # Radius am tiefsten Punkt der ersten Windung
    ph = np.linspace(0.0, math.pi / 2.0, 18)
    pts = list(zip(-0.5 + (1.0 - R0) * np.sin(ph), cy - rb * np.cos(ph))) + list(zip(0.5 + r * np.cos(th), cy + r * np.sin(th)))
    d = _wrapx(lambda x, y: -_path(x, y, pts), X, Y) * -1.0
    return np.maximum(_rib(d, 0.058), _rib(np.minimum(np.abs(Y - EDGE), np.abs(Y - hb + EDGE)), 0.04))


def _gr_egg(X, Y):
    hb = 1.3
    cx, cy = 0.34, 0.68
    dx, dy = X - cx, Y - cy
    ay = np.where(dy > 0.0, 0.34, 0.42)                          # unten spitzer
    egg = np.sqrt(np.clip(1.0 - (dx / 0.2) ** 2 - (dy / ay) ** 2, 0.0, 1.0)) ** 0.8
    q = np.sqrt((dx / 0.295) ** 2 + (dy / 0.5) ** 2)
    shell = np.where(Y < hb - 0.05, _rib((q - 1.0) * 0.295, 0.042), 0.0)                          # laeuft oben in das Band hinein
    xd = 0.84
    dart = np.maximum(_rib(_seg(X, Y, xd, 0.36, xd, hb - 0.08), 0.032), _fill(_poly(X, Y, [(xd, 0.14), (xd - 0.085, 0.42), (xd + 0.085, 0.42)]), 0.03))
    band = np.maximum(_rib(np.abs(Y - hb + 0.04), 0.05), _rib(np.abs(Y - EDGE), 0.04))
    return np.maximum(np.maximum(egg, shell), np.maximum(dart, band))


def _gr_laurel(X, Y):
    def one(x, y):                                               # zwei Blattpaare je Feld, alle nach rechts geneigt
        h = np.zeros_like(x)
        for x0 in (0.04, 0.54):
            h = np.maximum(h, np.maximum(_leaf(x, y, x0, 0.47, 40.0, 0.44, 0.08), _leaf(x, y, x0, 0.43, -40.0, 0.44, 0.08)))
        return h
    return np.maximum(_wrapx(one, X, Y), 0.8 * _rib(np.abs(Y - 0.45), 0.035))


# ================================================================ Aegyptisch
def _eg_lotus(X, Y):
    hb = 1.15

    def one(x, y):
        bx, by = 0.32, 0.22
        h = np.zeros_like(x)
        for ang, ln in ((-50.0, 0.5), (-25.0, 0.66), (0.0, 0.78), (25.0, 0.66), (50.0, 0.5)):
            h = np.maximum(h, _leaf(x, y, bx, by - 0.02, 90.0 - ang, ln, 0.075))
        h = np.maximum(h, np.sqrt(np.clip(1.0 - (np.hypot(x - bx, y - by) / 0.08) ** 2, 0.0, 1.0)))       # Kelch
        h = np.maximum(h, _rib(_seg(x, y, bx, EDGE, bx, by), 0.032))                                    # Stiel
        h = np.maximum(h, _leaf(x, y, 0.82, 0.42, 90.0, 0.42, 0.07))                                    # Knospe
        h = np.maximum(h, _rib(_seg(x, y, 0.82, EDGE, 0.82, 0.44), 0.032))
        return h
    return np.maximum(_wrapx(one, X, Y), _rib(np.minimum(np.abs(Y - EDGE), np.abs(Y - hb + EDGE)), 0.04))


def _eg_water(X, Y):
    y0 = 0.25 + 0.105 * _tri(2.0 * X)
    return _rib(np.abs(Y - y0) * 0.766, 0.058)


def _eg_feather(X, Y):
    row = np.floor(Y / 0.5)
    y = sf._frac(Y / 0.5)

    def tip(x):
        return 0.9 * (2.0 * np.abs(x)) ** 1.7

    x = sf._frac(X + 0.5 * np.mod(row, 2)) - 0.5
    s = y - tip(x)
    xb = sf._frac(X + 0.5 * np.mod(row - 1, 2)) - 0.5              # Feder der Reihe darunter
    sb = y + 1.0 - tip(xb)
    own = s >= 0.0
    s2 = np.where(own, s, sb)
    xv = np.where(own, x, xb)
    h = np.clip(s2 / 0.09, 0.0, 1.0) * (1.0 - 0.72 * np.clip(s2 / 1.9, 0.0, 1.0))
    return h * (1.0 - 0.55 * _rib(np.abs(xv), 0.035) * np.clip(s2 / 0.15, 0.0, 1.0))


def _eg_tri(X, Y):
    hb = 0.95

    def one(x, y):
        return _fill(_poly(x, y, [(0.05, 0.17), (0.45, 0.17), (0.25, 0.76)]), 0.045)
    x2 = sf._frac(2.0 * X) / 2.0
    return np.maximum(one(x2, Y), _rib(np.minimum(np.abs(Y - EDGE), np.abs(Y - hb + EDGE)), 0.04))


# ================================================================ Chinesisch
def _cn_leiwen(res):
    M = _rows(['..........',
               'XXXXXXXXX.',
               '........X.',
               'XXXXXXX.X.',
               'X.....X.X.',
               'X.XXX.X.X.',
               'X.X...X.X.',
               'X.XXXXX.X.',
               'X.......X.',
               'XXXXXXXXX.'])
    M2 = np.roll(M[:, ::-1], -1, axis=1)                         # jede zweite Reihe gespiegelt
    return _raster(np.vstack([M, M2]), res)


def _cn_coin(X, Y):
    R = 1.0 / math.sqrt(2.0)
    d = np.full(X.shape, np.inf)
    for i in (-1, 0, 1, 2):
        for j in (-1, 0, 1, 2):
            d = np.minimum(d, np.abs(np.hypot(X - i, Y - j) - R))
    dot = np.minimum(np.hypot(X - 0.5, Y - 0.5), np.hypot(sf._frac(X + 0.5) - 0.5, sf._frac(Y + 0.5) - 0.5))
    return np.maximum(_rib(d, 0.045), _fill(dot - 0.075, 0.03))


def _cn_lattice(res):
    M = _rows(['X...X...',
               'X.XXXXX.',
               'X.X...X.',
               'XXX...XX',
               'X.X...X.',
               'X.XXXXX.',
               'X...X...',
               'XXXXXXXX'])
    return _raster(M, res)


def _cn_cloud(X, Y):
    def one(x, y):
        sd = np.minimum(np.hypot(x - 0.5, y - 0.66) - 0.17, np.minimum(np.hypot(x - 0.32, y - 0.53) - 0.14, np.hypot(x - 0.68, y - 0.53) - 0.14))
        head = np.where(y > 0.44, _rib(np.abs(sd), 0.042), 0.0)
        h = head
        for cx, cy, sg in ((0.32, 0.53, 1.0), (0.68, 0.53, -1.0)):                 # eingerollte Enden
            t = np.linspace(0.0, 1.0, 26)
            ang = math.radians(-90.0) + sg * t * 1.25 * 2.0 * math.pi
            r = 0.14 * (1.0 - 0.72 * t)
            h = np.maximum(h, _rib(_path(x, y, list(zip(cx + r * np.cos(ang), cy + r * np.sin(ang)))), 0.036))
        return h
    wave = 0.2 + 0.07 * np.sin(2.0 * math.pi * (X - 0.25))
    slope = 0.07 * 2.0 * math.pi * np.cos(2.0 * math.pi * (X - 0.25))
    return np.maximum(one(X, Y), _rib(np.abs(Y - wave) / np.sqrt(1.0 + slope * slope), 0.042))


# ================================================================ Japanisch
def _jp_seigaiha(X, Y):
    R, s = 0.5, 0.25
    H = np.zeros_like(X)
    done = np.zeros(X.shape, bool)
    j0 = np.floor(Y / s)
    for dj in range(-3, 4):                                      # von unten nach oben: die untere Reihe liegt obenauf
        j = j0 + dj
        off = 0.5 * np.mod(j, 2)
        cx = np.round(X - off) + off
        r = np.hypot(X - cx, Y - j * s)
        m = (r <= R) & ~done
        dr = np.minimum(np.minimum(np.abs(r - R * 0.96), np.abs(r - R * 0.66)), np.abs(r - R * 0.36))
        H = np.where(m, _rib(dr, 0.036), H)
        done |= m
    return H


def _jp_asanoha(X, Y):
    l1, l2, l3 = _bary(X, Y)
    edge = np.minimum(np.minimum(l1, l2), l3) * H3
    med = np.full(X.shape, np.inf)
    for a, b, c in ((l1, l2, l3), (l2, l3, l1), (l3, l1, l2)):
        med = np.minimum(med, np.where(c >= 1.0 / 3.0 - 1e-9, 0.5 * np.abs(a - b), np.inf))
    return _rib(np.minimum(edge, med), 0.036)


def _jp_kikko(X, Y):
    d1, d2 = sf._hex_two(X, Y)
    e = (d2 * d2 - d1 * d1) / 2.0                                # Abstand zur Kante des Sechsecks
    return np.maximum(_rib(e, 0.04), _rib(np.abs(e - 0.21), 0.034))


def _jp_kagome(X, Y):
    l1, l2, l3 = _bary(X, Y)
    d = np.minimum(np.minimum(np.abs(l1 - 0.5), np.abs(l2 - 0.5)), np.abs(l3 - 0.5)) * H3
    return _rib(d, 0.05)


# ================================================================ Afrikanisch
def _af_kuba(X, Y):
    u, v = X + Y, X - Y
    fu, fv = sf._frac(u) - 0.5, sf._frac(v) - 0.5
    m = np.maximum(np.abs(fu), np.abs(fv))
    even = np.mod(np.floor(u) + np.floor(v), 2) == 0
    k = 1.0 / math.sqrt(2.0)
    border = _rib((0.5 - m) * k, 0.036)
    nest = np.maximum(_rib(np.abs(m - 0.30) * k, 0.034), _fill((m - 0.11) * k, 0.03))
    hatch = np.where(m < 0.36, _rib((np.abs(sf._frac(3.0 * fv + 0.5) - 0.5) / 3.0) * k, 0.036), 0.0)
    return np.maximum(border, np.where(even, nest, hatch))


def _af_bogolan(X, Y):
    row = np.floor(Y / 0.5)
    y = Y - row * 0.5
    r = np.mod(row, 4)
    zig = _rib(np.abs(y - 0.27 - 0.095 * _tri(4.0 * X)) * 0.55, 0.04)
    x4 = sf._frac(4.0 * X) / 4.0
    dots = _fill(np.hypot(x4 - 0.125, y - 0.27) - 0.07, 0.03)
    x2 = sf._frac(2.0 * X) / 2.0
    cross = _rib(np.minimum(_seg(x2, y, 0.15, 0.17, 0.35, 0.37), _seg(x2, y, 0.15, 0.37, 0.35, 0.17)), 0.04)
    x5 = sf._frac(5.0 * X) / 5.0
    bars = _rib(_seg(x5, y, 0.1, 0.15, 0.1, 0.39), 0.038)
    body = np.where(r == 0, zig, np.where(r == 1, dots, np.where(r == 2, cross, bars)))
    return np.maximum(body, _rib(np.abs(y - 0.036), 0.034))      # Trennlinie am Fuss jeder Reihe


def _af_kente(res):
    A = ['XXXXX.', '......', 'XXXXX.', '......', 'XXXXX.', '......']
    D = ['..X...', '.XXX..', 'XXXXX.', '.XXX..', '..X...', '......']
    rows = [a + d for a, d in zip(A, D)] + [d + a for a, d in zip(A, D)]
    return _raster(_rows(rows), res)


# ================================================================ Indianisch (Nordamerika)
def _na_step(res):
    n = 12
    i = np.arange(n)
    L = np.floor(np.abs(i[None, :] - 5.5)) + np.floor(np.abs(i[:, None] - 5.5))
    M = np.where((L <= 1) | (L == 4) | (L == 5) | (L >= 9), 1.0, 0.0)
    return _raster(M, res)


def _na_arrow(X, Y):
    row = np.floor(Y / 0.6)
    y = Y - row * 0.6 - 0.3
    sg = np.where(np.mod(row, 2) == 0, 1.0, -1.0)
    ph = 2.0 * (sg * X + 0.9 * np.abs(y))
    d = np.abs(sf._frac(ph + 0.5) - 0.5) / 2.0 * 0.743
    chev = np.where(np.abs(y) < 0.185, _rib(d, 0.058), 0.0) * np.clip((0.185 - np.abs(y)) / 0.03, 0.0, 1.0)
    return np.maximum(chev, _rib(np.abs(0.3 - EDGE - np.abs(y)), 0.04))  # Linien innen am Rand jeder Reihe


def _na_terrace(res):
    M = _rows(['............',
               'XXXXXXXXXXXX',
               '......XXXXXX',
               '.......XXXX.',
               '........XX..',
               '............',
               '..XX........',
               '.XXXX.......',
               'XXXXXX......',
               'XXXXXXXXXXXX'])
    return _raster(M, res)


# ================================================================ Keltisch
def _ce_braid(X, Y):
    A, w, gap = 0.27, 0.088, 0.04
    ys, ds, ps = [], [], []
    for k in range(3):
        ph = 2.0 * math.pi * (X + k / 3.0)
        yk = 0.5 + A * np.sin(ph)
        sk = A * 2.0 * math.pi * np.cos(ph)
        ys.append(yk)
        ds.append(np.abs(Y - yk) / np.sqrt(1.0 + sk * sk))
        ps.append(-(yk - 0.5) * sk)                              # > 0: der Strang laeuft zur Mitte = liegt obenauf
    H = np.zeros_like(X)
    for k in range(3):
        hk = np.sqrt(np.clip(1.0 - (ds[k] / w) ** 2, 0.0, 1.0))
        for j in range(3):
            if j != k:
                hk = hk * np.where(ps[j] > ps[k], np.clip((ds[j] - w) / gap, 0.0, 1.0), 1.0)
        H = np.maximum(H, hk)
    return H


def _ce_spiral(X, Y):
    s = np.linspace(0.0, 1.0, 90)
    r = 0.5 * s
    ang = (1.0 - s) * 1.5 * 2.0 * math.pi
    a = list(zip(0.5 + r * np.cos(ang), 0.5 + r * np.sin(ang)))
    b = list(zip(0.5 - r * np.cos(ang), 0.5 - r * np.sin(ang)))
    # die Arme laufen an der Feldgrenze senkrecht in die des Nachbarfelds ueber: dessen Arme gehoeren mit ins Bild
    return _wrapx(lambda x, y: _rib(np.minimum(_path(x, y, a), _path(x, y, b)), 0.05), X, Y)


def _ce_triskele(X, Y):
    def one(x, y, cx, cy):
        d = np.full(x.shape, np.inf)
        s = np.linspace(0.0, 1.0, 40)
        for k in range(3):
            ang = math.radians(90.0 + 120.0 * k) + (1.0 - s) * 0.8 * 2.0 * math.pi
            r = 0.4 * s
            d = np.minimum(d, _path(x, y, list(zip(cx + r * np.cos(ang), cy + r * np.sin(ang)))))
        return _rib(d, 0.05)
    h = one(X, Y, 0.5, 0.45)
    for cx in (0.0, 1.0):
        h = np.maximum(h, one(X, Y, cx, 1.35))
    return h


# ================================================================ Orientalisch
def _is_star(X, Y):
    x, y = np.abs(sf._frac(X) - 0.5), np.abs(sf._frac(Y) - 0.5)
    hh = 0.5 / math.sqrt(2.0) * 0.985
    sd = np.minimum(np.maximum(x, y) - hh, (x + y) / math.sqrt(2.0) - hh)
    return np.maximum(_rib(np.abs(sd), 0.04), np.maximum(_rib(np.abs(sd + 0.15), 0.034), _fill(np.hypot(x, y) - 0.06, 0.03)))


def _is_quatre(X, Y):
    x, y = sf._frac(X) - 0.5, sf._frac(Y) - 0.5
    sd = np.minimum(np.minimum(np.hypot(x - 0.25, y), np.hypot(x + 0.25, y)), np.minimum(np.hypot(x, y - 0.25), np.hypot(x, y + 0.25))) - 0.245
    corner = np.hypot(np.abs(x) - 0.5, np.abs(y) - 0.5)
    return np.maximum(np.maximum(_rib(np.abs(sd), 0.045), _fill(np.hypot(x, y) - 0.085, 0.035)), _fill(corner - 0.085, 0.035))


# ================================================================ Mittelamerika
def _mx_fret(res):
    M = _rows(['..........',
               '.XXXXX....',
               '.X...X....',
               '.X.X.X...X',
               '.X.XXX..XX',
               '.X.....XXX',
               '.XXXXXXXXX',
               '..........'])
    return _raster(np.vstack([M[::-1, ::-1], M]), res)           # obere Reihe um 180 Grad gedreht: greift ineinander


def _mx_serpent(X, Y):
    hb = 1.0
    y0 = 0.5 + 0.19 * _tri(X)
    zig = _rib(np.abs(Y - y0) * 0.796, 0.085)
    xx = sf._frac(X)
    dots = np.minimum(np.hypot(sf._frac(X + 0.5) - 0.5, Y - 0.34), np.hypot(xx - 0.5, Y - 0.66)) - 0.07      # in jeder Bucht ein Punkt
    return np.maximum(np.maximum(zig, _fill(dots, 0.03)), _rib(np.minimum(np.abs(Y - EDGE), np.abs(Y - hb + EDGE)), 0.04))


# ---------------------------------------------------------------- Verzeichnis
# Schluessel -> (Name, Hoehe des Felds in Abstaenden (None = Raster-Motiv), sinnvolle Feldbreite in mm, Funktion)
PATTERNS = {
    'gr_meander': ('Mäander', None, 22.0, _gr_meander),
    'gr_wave': ('Laufender Hund', 1.2, 24.0, _gr_wave),
    'gr_egg': ('Eierstab', 1.3, 24.0, _gr_egg),
    'gr_laurel': ('Lorbeer', 0.9, 22.0, _gr_laurel),
    'eg_lotus': ('Lotosfries', 1.15, 30.0, _eg_lotus),
    'eg_water': ('Wasserlinien', 0.5, 20.0, _eg_water),
    'eg_feather': ('Federkleid', 1.0, 16.0, _eg_feather),
    'eg_tri': ('Dreieckband', 0.95, 20.0, _eg_tri),
    'cn_leiwen': ('Donnermuster', None, 26.0, _cn_leiwen),
    'cn_coin': ('Münzmuster', 1.0, 22.0, _cn_coin),
    'cn_lattice': ('Fenstergitter', None, 24.0, _cn_lattice),
    'cn_cloud': ('Wolken', 1.0, 30.0, _cn_cloud),
    'jp_seigaiha': ('Seigaiha (Meereswellen)', 0.5, 26.0, _jp_seigaiha),
    'jp_asanoha': ('Asanoha (Hanfblatt)', 2.0 * H3, 26.0, _jp_asanoha),
    'jp_kikko': ('Kikkō (Schildkröte)', 2.0 * H3, 20.0, _jp_kikko),
    'jp_kagome': ('Kagome (Korbgeflecht)', 2.0 * H3, 20.0, _jp_kagome),
    'af_kuba': ('Kuba-Rauten', 1.0, 26.0, _af_kuba),
    'af_bogolan': ('Bogolan', 2.0, 26.0, _af_bogolan),
    'af_kente': ('Kente-Felder', None, 28.0, _af_kente),
    'na_step': ('Stufenraute', None, 30.0, _na_step),
    'na_arrow': ('Pfeilband', 1.2, 22.0, _na_arrow),
    'na_terrace': ('Wolkentreppen', None, 28.0, _na_terrace),
    'ce_braid': ('Flechtband', 1.0, 28.0, _ce_braid),
    'ce_spiral': ('Spiralband', 1.0, 24.0, _ce_spiral),
    'ce_triskele': ('Triskele', 1.8, 26.0, _ce_triskele),
    'is_star': ('Achtstern', 1.0, 24.0, _is_star),
    'is_quatre': ('Vierpass', 1.0, 22.0, _is_quatre),
    'mx_fret': ('Stufenmäander', None, 28.0, _mx_fret),
    'mx_serpent': ('Schlangenband', 1.0, 22.0, _mx_serpent),
}
# Ordner der Musterauswahl: (Schluessel, Name, Muster). Der erste Ordner (Grundmuster) kommt aus hc.surface und wird in
# vasecalc davorgesetzt.
FOLDERS = [
    ('gr', 'Griechisch', ['gr_meander', 'gr_wave', 'gr_egg', 'gr_laurel']),
    ('eg', 'Ägyptisch', ['eg_lotus', 'eg_water', 'eg_feather', 'eg_tri']),
    ('cn', 'Chinesisch', ['cn_leiwen', 'cn_coin', 'cn_lattice', 'cn_cloud']),
    ('jp', 'Japanisch', ['jp_seigaiha', 'jp_asanoha', 'jp_kikko', 'jp_kagome']),
    ('af', 'Afrikanisch', ['af_kuba', 'af_bogolan', 'af_kente']),
    ('na', 'Indianisch (Nordamerika)', ['na_step', 'na_arrow', 'na_terrace']),
    ('ce', 'Keltisch', ['ce_braid', 'ce_spiral', 'ce_triskele']),
    ('is', 'Orientalisch', ['is_star', 'is_quatre']),
    ('mx', 'Mittelamerika', ['mx_fret', 'mx_serpent']),
]
ORDER = [k for _f, _n, ks in FOLDERS for k in ks]
assert sorted(ORDER) == sorted(PATTERNS), 'jedes Muster steht in genau einem Ordner'
# Baender: Motive, die als EIN Streifen um die Vase gedacht sind (die anderen sind Flaechenmuster)
BANDS = {'gr_meander', 'gr_wave', 'gr_egg', 'gr_laurel', 'eg_lotus', 'eg_tri', 'cn_leiwen', 'cn_cloud', 'na_arrow', 'na_terrace',
         'ce_braid', 'ce_spiral', 'mx_fret', 'mx_serpent'}
assert BANDS <= set(PATTERNS)


def name(key):
    return PATTERNS[key][0]


def folder_of(key):
    """Name des Ordners, in dem das Muster liegt"""
    for _f, nm, ks in FOLDERS:
        if key in ks:
            return nm
    return ''


def cell_mm(key):
    """Sinnvolle Breite eines Felds in mm (fuer den Vorschlag "Wiederholungen rundum")"""
    return PATTERNS[key][2]


@lru_cache(maxsize=128)
def _tiles(key, res):
    _n, hb, _c, fn = PATTERNS[key]
    if hb is None:
        T, E, hb = fn(res)
    else:
        nx = int(res)
        ny = max(8, int(round(hb * res)))
        x = (np.arange(nx) + 0.5) / nx
        y = (np.arange(ny) + 0.5) / ny * hb
        X, Y = np.meshgrid(x, y)
        T = E = fn(X, Y)
    own = E is not T
    T = np.clip(np.asarray(T, dtype=np.float32), 0.0, 1.0)
    T.setflags(write=False)
    if own:
        E = np.clip(np.asarray(E, dtype=np.float32), 0.0, 1.0)
        E.setflags(write=False)
    else:
        E = T
    return T, E, float(hb)


def tile(key, res=RES):
    """Kachel des Musters -> (Hoehenbild [Zeile 0 = unten], Hoehe des Felds in Abstaenden)"""
    T, _e, hb = _tiles(key, int(res))
    return T, hb


tile.cache_clear = _tiles.cache_clear


def tile_edge(key, res=RES):
    """Kachel fuer die unterste und oberste Reihe eines Streifens: an der aeusseren Kante endet das Muster sauber (bei den
    Linien-Motiven dieselbe Kachel)"""
    return _tiles(key, int(res))[1]


def row_height(key, res=RES):
    """Hoehe einer Reihe des Musters in Abstaenden (nach dieser Hoehe wiederholt es sich nach oben)"""
    return tile(key, res)[1]


def value(key, a, b, period=0, res=RES, rows=None):
    """Musterwert in [0, 1] an den Musterkoordinaten (a, b) - Einheit = ein Abstand, wie surface.value. Das Muster wiederholt sich
    in a nach genau 1, schliesst also rundum bei jeder Anzahl. rows: so viele ganze Reihen liegen uebereinander (b von 0 bis
    rows * Reihenhoehe) - am unteren und oberen Rand wird dann NICHT in die Nachbarreihe hineingerechnet (saubere Kanten)."""
    T, hb = tile(key, res)
    ny, nx = T.shape
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    u = sf._frac(a) * nx - 0.5
    i0 = np.floor(u).astype(np.int64)
    fu = u - i0
    i1 = (i0 + 1) % nx
    i0 = i0 % nx
    if rows:
        top = int(rows) * ny - 1
        v = b / hb * ny - 0.5
        jf = np.floor(v)
        fv = v - jf
        j0 = np.clip(jf, 0, top).astype(np.int64) % ny
        j1 = np.clip(jf + 1, 0, top).astype(np.int64) % ny
        E = tile_edge(key, res)
        if E is not T:                                           # aeussere Haelfte der untersten und der obersten Reihe: Rand-Kachel
            outer = (v < 0.5 * ny) | (v > top - 0.5 * ny)
            inner = (T[j0, i0] * (1.0 - fu) + T[j0, i1] * fu) * (1.0 - fv) + (T[j1, i0] * (1.0 - fu) + T[j1, i1] * fu) * fv
            edge = (E[j0, i0] * (1.0 - fu) + E[j0, i1] * fu) * (1.0 - fv) + (E[j1, i0] * (1.0 - fu) + E[j1, i1] * fu) * fv
            return np.where(outer, edge, inner)
    else:
        v = sf._frac(b / hb) * ny - 0.5
        j0 = np.floor(v).astype(np.int64)
        fv = v - j0
        j1 = (j0 + 1) % ny
        j0 = j0 % ny
    return (T[j0, i0] * (1.0 - fu) + T[j0, i1] * fu) * (1.0 - fv) + (T[j1, i0] * (1.0 - fu) + T[j1, i1] * fu) * fv


def preview_image(key, w=88, h=58, cells=None):
    """Kleines Vorschaubild (PIL) wie surface.preview_image: das Muster als beleuchtetes Relief"""
    from PIL import Image
    _n, hb, _c, _fn = PATTERNS[key]
    T, hb = tile(key, 64)
    cells = cells or max(1.6, min(2.6, 1.25 * hb * w / h))       # so viele Felder nebeneinander, dass etwa eine Reihe ganz zu sehen ist
    ss = 3
    x = (np.arange(w * ss) + 0.5) / (w * ss) * cells
    y = (np.arange(h * ss) + 0.5) / (h * ss) * cells * h / w
    A, B = np.meshgrid(x, y[::-1])
    f = value(key, A, B, 0, 64)
    gy, gx = np.gradient(f * (w * ss / cells) * 0.12)
    nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    lx, ly, lz = -0.55, -0.6, 0.58                               # Licht von links oben
    lit = np.clip((-gx * lx - gy * ly + lz) * nz, 0.0, 1.0)
    shade = 0.35 + 0.75 * lit + 0.06 * f
    rgb = np.clip(np.stack([shade * 226, shade * 220, shade * 210], -1), 0, 255).astype(np.uint8)
    return Image.fromarray(rgb, 'RGB').resize((w, h), Image.LANCZOS)
