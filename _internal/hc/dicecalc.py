# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Wuerfel (seit 0.183.0) - Rechnung ohne Tk fuer den Generator-Baukasten (hc.mechgen, Fenster hc.mechmode).

Alle Koerper sind durch ihre Flaechenrichtungen beschrieben und liegen mit jeder Flaeche gleich weit von der Mitte: W4, W6, W8, W12, W20
(die fuenf regelmaessigen Koerper), W10 und W14 (Trapezoeder aus Drachenvierecken), W16 (Doppelpyramide), W24 (Deltoid-Ikositetraeder),
W30 (Rhomben-Triakontaeder). Jede Flaeche ist gleich, also ist jede Zahl gleich wahrscheinlich.

Rundung: eine Kugel rollt ueber den um den Radius kleineren Koerper. Gebaut als konvexe Huelle der Kugelstuecke an den Ecken - genau und
ohne Bool'sche Rechnung. "Kugelform" (nur W6): Wuerfel geschnitten mit einer Kugel, die Flaechen werden Kreise.

Zahlen: eigene Strichziffern mit runden Enden (von keiner Schrift abhaengig), Augen: Kugelmulden, deren Rand hoechstens 45 Grad steil ist.
Beides druckt auch an den Seitenflaechen ohne Stuetzen.

Gezinkt: ein Hohlraum an der gewuenschten Zahl. Diese Seite ist leichter und liegt haeufiger oben. Der Wuerfel wird auf dieser Zahl
gedruckt; der Hohlraum hat eine Decke mit 45 Grad. Die Chance ist gerechnet (KAPPA, siehe chances) und gilt nur fuer 100 % Fuellung.
"""
import functools
import itertools
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from .gearcalc import MechError
from .i18n import T

_num = gc._num
KINDS = [('d4', 'W4'), ('d6', 'W6'), ('d8', 'W8'), ('d10', 'W10'), ('d100', 'W10 (00–90)'), ('d12', 'W12'), ('d20', 'W20'), ('d14', 'W14'),
         ('d16', 'W16'), ('d24', 'W24'), ('d30', 'W30'), ('set', 'Satz (7 Stück)')]
FACE6 = [('pips', 'Augen 1–6'), ('num', 'Zahlen 1–6'), ('d3', '1–3 doppelt (W3)'), ('fudge', '+ / − / leer'), ('double', '2–64 (Verdoppler)'), ('blank', 'Leer')]
FORMS = [('edge', 'Runde Kanten'), ('ball', 'Kugelform')]
HANDS = [('west', 'Westlich'), ('east', 'Asiatisch')]
TENS = [('0', '0–9'), ('1', '1–10')]
INKS = [('deep', 'Vertieft'), ('fill', 'Bündig in zweiter Farbe')]
ABOUT = {
    'd4': 'Vier Dreiecke. Es zählt die Zahl, die an der oberen Spitze steht.',
    'd6': 'Der normale Spielwürfel. Gegenüberliegende Seiten ergeben zusammen 7.',
    'd8': 'Acht Dreiecke. Gegenüberliegende Seiten ergeben zusammen 9.',
    'd10': 'Zehn Drachenvierecke. Die 0 zählt meist als 10.',
    'd100': 'Zehnerwürfel für Prozent: zusammen mit einem W10 ergibt er 1 bis 100.',
    'd12': 'Zwölf Fünfecke. Gegenüberliegende Seiten ergeben zusammen 13.',
    'd20': 'Zwanzig Dreiecke, der bekannteste Rollenspiel-Würfel. Gegenüberliegende Seiten ergeben zusammen 21.',
    'd14': 'Vierzehn Drachenvierecke. Gegenüberliegende Seiten ergeben zusammen 15.',
    'd16': 'Doppelpyramide mit sechzehn Seiten. Gegenüberliegende Seiten ergeben zusammen 17.',
    'd24': 'Vierundzwanzig Drachenvierecke. Gegenüberliegende Seiten ergeben zusammen 25.',
    'd30': 'Dreißig Rauten. Gegenüberliegende Seiten ergeben zusammen 31.',
    'set': 'Der übliche Satz für Rollenspiele: W4, W6, W8, W10, W10 (00–90), W12 und W20.',
}
SET = (('d20', 'd12', 'd10', 'd100'), ('d8', 'd6', 'd4'))
REC = dict(d4=16.0, d6=16.0, d8=15.0, d10=16.0, d100=16.0, d12=18.0, d20=20.0, d14=20.0, d16=20.0, d24=24.0, d30=28.0, set=16.0)      # Groessen im Satz
COUNT = dict(d4=4, d6=6, d8=8, d10=10, d100=10, d12=12, d20=20, d14=14, d16=16, d24=24, d30=30)
# Zahl je Flaeche in der Reihenfolge von normals(). W20: uebliche Nachbarn (1 neben 7, 13, 19); W10, W14, W16: ungerade um die eine Spitze,
# gerade um die andere; sonst so verteilt, dass um jede Ecke moeglichst gleich viel zusammenkommt. Gegenseiten: immer Anzahl + 1
NUMBERS = {
    'd8': [8, 4, 6, 2, 3, 7, 1, 5],
    'd10': [1, 7, 5, 3, 9, 8, 2, 10, 4, 6],
    'd12': [9, 10, 2, 1, 6, 8, 7, 5, 12, 11, 3, 4],
    'd14': [1, 7, 13, 5, 3, 11, 9, 12, 4, 6, 14, 8, 2, 10],
    'd16': [1, 9, 7, 13, 3, 11, 5, 15, 14, 6, 12, 2, 16, 8, 10, 4],
    'd20': [20, 8, 2, 14, 16, 10, 12, 6, 18, 4, 3, 17, 15, 9, 5, 11, 19, 7, 13, 1],
    'd24': [1, 22, 4, 23, 18, 16, 12, 5, 17, 15, 11, 6, 8, 10, 14, 19, 7, 9, 13, 20, 21, 2, 24, 3],
    'd30': [11, 10, 25, 7, 28, 13, 5, 30, 15, 23, 17, 9, 4, 19, 2, 12, 29, 22, 27, 8, 14, 1, 16, 18, 26, 24, 3, 21, 6, 20],
}
BALL = 0.02                                      # Kugelform: so viel (mal halbe Kantenlaenge) bleibt zwischen den Kreisflaechen; unten rund 46 Grad steil
STEP = {0: 15.0, 1: 9.0, 2: 6.0, 3: 4.0}         # Winkel je Stueck der Rundungen (Grad)
SEG = {0: 32, 1: 56, 2: 80, 3: 120}              # Ecken am Rand eines Auges
STROKE = 0.18                                    # Strichbreite / Hoehe der Ziffern
SKIN = 0.9                                       # Wand und Boden, die ein Slicer immer voll druckt (2 Linien, 4 bis 5 Schichten)
THIN = 0.15                                      # uebliche Fuellung, wenn man nichts umstellt
STEEP = 45.0
KAPPA = dict(d4=1.2, d6=1.8, d8=2.5, d10=3.2, d100=3.2, d12=4.6, d20=4.2, d14=6.8, d16=6.0, d24=6.8, d30=7.5)      # siehe chances()


# ------------------------------------------------------------------ Koerper
def _signs(vs):
    return {tuple(a * b + 0.0 for a, b in zip(v, s)) for v in vs for s in itertools.product((1, -1), repeat=3)}


def _cyc(v):
    return [(v[0], v[1], v[2]), (v[2], v[0], v[1]), (v[1], v[2], v[0])]


def _order(vs):
    A = np.array(sorted(vs, key=lambda v: (-round(v[2], 6), round(math.atan2(v[1], v[0]) % (2.0 * math.pi), 6))))
    return A / np.linalg.norm(A, axis=1)[:, None]


def _caps(n, twist, e):
    """zwei Kappen aus n Flaechen, die untere um eine halbe Teilung verdreht (Trapezoeder) oder nicht (Doppelpyramide)"""
    out = []
    for s in (1.0, -1.0):
        for k in range(n):
            a = 2.0 * math.pi * k / n + (math.pi / n if s < 0.0 and twist else 0.0)
            out.append((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), s * math.sin(e)))
    return np.array(out)


@functools.lru_cache(maxsize=None)
def normals(kind):
    """Richtungen der Flaechen (Laenge 1), Reihenfolge wie in NUMBERS"""
    p = (1.0 + math.sqrt(5.0)) / 2.0
    if kind == 'd4':
        return np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]) / math.sqrt(3.0)
    if kind == 'd6':                                             # Reihenfolge = Zahl 1..6 (westlich: 1-2-3 gegen den Uhrzeigersinn um ihre Ecke)
        return np.array([(0, 0, 1), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, -1)], dtype=float)
    if kind == 'd8':
        return _order(_signs([(1, 1, 1)]))
    if kind == 'd12':
        return _order(_signs(_cyc((0, 1, p))))
    if kind == 'd20':
        return _order(_signs([(1, 1, 1)] + _cyc((0, 1 / p, p))))
    if kind == 'd24':
        q = 1.0 + math.sqrt(2.0)
        return _order(_signs([(1, 1, q), (1, q, 1), (q, 1, 1)]))
    if kind == 'd30':
        return _order(_signs(_cyc((0, 0, 2 * p)) + _cyc((1, p, p * p))))
    if kind == 'd16':
        return _caps(8, False, math.radians(36.0))
    n = 5 if kind in ('d10', 'd100') else 7
    return _caps(n, True, math.atan(math.sqrt(math.cos(math.pi / n))))      # Seitenflaechen der beiden Kappen stehen senkrecht aufeinander


@functools.lru_cache(maxsize=None)
def corners(kind):
    """-> (Ecken fuer Abstand 1, je Ecke die Flaechen reihum)"""
    N = normals(kind)
    I = np.array(list(itertools.combinations(range(len(N)), 3)))
    A = N[I]
    ok = np.abs(np.linalg.det(A)) > 1e-6
    X = np.linalg.solve(A[ok], np.ones((int(ok.sum()), 3, 1)))[:, :, 0]
    X = X[(X @ N.T <= 1.0 + 1e-7).all(axis=1)]
    V = []
    for x in X:
        if all(np.linalg.norm(x - y) > 1e-4 for y in V):
            V.append(x)
    F = []
    for v in V:
        f = np.nonzero(np.abs(N @ v - 1.0) < 1e-4)[0]
        z = v / np.linalg.norm(v)
        a = np.cross(z, (1.0, 0.0, 0.0) if abs(z[0]) < 0.8 else (0.0, 1.0, 0.0))
        a /= np.linalg.norm(a)
        b = np.cross(z, a)
        F.append(f[np.argsort(np.arctan2(N[f] @ b, N[f] @ a))])
    return np.array(V), F


@functools.lru_cache(maxsize=64)
def _patches(kind, step):
    """je Ecke die Richtungen ihres Kugelstuecks: Raender auf den Grosskreisen zwischen den Flaechen, innen ein Dreiecksnetz"""
    N = normals(kind)
    V, F = corners(kind)
    out = []
    for f in F:
        m = N[f]
        c = m.sum(axis=0)
        c /= np.linalg.norm(c)
        U = []
        for i in range(len(f)):
            a, b = m[i], m[(i + 1) % len(f)]
            k = max(2, int(math.ceil(math.degrees(math.acos(float(np.clip(a @ b, -1.0, 1.0)))) / step)))
            for s in range(k + 1):
                for t in range(k + 1 - s):
                    U.append(((k - s - t) * a + t * b + s * c) / k)
        U = np.array(U)
        out.append(np.unique((U / np.linalg.norm(U, axis=1)[:, None]).round(12), axis=0))
    return V, out


def _hull(P):
    M = mf.Manifold.hull_points(np.ascontiguousarray(P, dtype=np.float64))
    if M.is_empty() or M.status() != mf.Error.NoError:
        raise MechError(T('Der Würfel ließ sich mit diesen Maßen nicht aufbauen.'))
    return M


def solid(kind, d, r, fine=1, ball=0.0):
    """Koerper mit dem Flaechenabstand d (Mitte bis Flaeche) und runden Kanten vom Radius r; ball > 0: dazu mit der Kugel dieses Radius geschnitten"""
    if ball > 0.0:
        return _ball_solid(d, r, ball, fine)
    if r <= 1e-6:
        return _hull(corners(kind)[0] * d)
    V, U = _patches(kind, STEP[fine])
    return _hull(np.concatenate([v * (d - r) + r * u for v, u in zip(V, U)]))


def _ball_solid(d, r, R, fine):
    """Wuerfel (halbe Kante d) geschnitten mit der Kugel R, alle Kanten mit r gerundet. Braucht R <= Wurzel(2) d, dann sind die Flaechen Kreise"""
    r = max(0.0, r)
    di, Ri = d - r, R - r
    rho = math.sqrt(max(0.0, Ri * Ri - di * di))                 # Kreis, an dem die ebene Flaeche aufhoert
    n = SEG[fine] * 2
    a = 2.0 * np.pi * (np.arange(n) + 0.5) / n
    q = np.stack([rho * np.cos(a), rho * np.sin(a), np.full(n, di)], axis=1)
    P = []
    top = math.atan2(rho, di)
    k = max(1, int(math.ceil(math.degrees(top) / STEP[fine]))) if r > 1e-6 else 0
    ring = [np.stack([math.sin(top * i / k) * np.cos(a), math.sin(top * i / k) * np.sin(a), np.full(n, math.cos(top * i / k))], axis=1)
            for i in range(k + 1)] if k else [np.zeros((n, 3))]
    one = np.concatenate([q + r * u for u in ring])
    for ax in range(3):
        for s in (1.0, -1.0):
            P.append(np.roll(one, ax + 1, axis=1) * s)
    m = int(math.ceil(90.0 / STEP[fine])) * 2                    # Kugel dazwischen: Gitter auf den Wuerfelflaechen, nach aussen geworfen
    g = np.tan(np.linspace(-math.pi / 4.0, math.pi / 4.0, m + 1))
    x, y = np.meshgrid(g, g)
    G = np.stack([x.ravel(), y.ravel(), np.ones(x.size)], axis=1)
    G /= np.linalg.norm(G, axis=1)[:, None]
    G = np.concatenate([np.roll(G, ax, axis=1) * s for ax in range(3) for s in (1.0, -1.0)])
    P.append(G[np.abs(G).max(axis=1) < math.cos(top + math.radians(0.35 * STEP[fine]))] * R)
    return _hull(np.concatenate(P))


def moments(M):
    """-> (Volumen, Schwerpunkt) des Netzes; Hohlraeume sind dabei abgezogen"""
    m = M.to_mesh64()
    Q = np.asarray(m.vert_properties)[:, :3][np.asarray(m.tri_verts).astype(np.int64)]
    v = np.einsum('ij,ij->i', Q[:, 0], np.cross(Q[:, 1], Q[:, 2])) / 6.0
    V = float(v.sum())
    return V, (Q.sum(axis=1) / 4.0 * v[:, None]).sum(axis=0) / max(V, 1e-12)


# ------------------------------------------------------------------ Ziffern: Striche mit runden Enden
def _arc(cx, cy, rx, ry, a0, a1, n=9):
    a = np.radians(np.linspace(a0, a1, n))
    return [(cx + rx * math.cos(x), cy + ry * math.sin(x)) for x in a]


# je Zeichen: Breite, Linienzuege (Mitte des Strichs) in einem Feld mit der Hoehe 1
GLYPH = {
    '0': (0.56, [_arc(0.28, 0.70, 0.28, 0.30, 0, 180) + _arc(0.28, 0.30, 0.28, 0.30, 180, 360) + [(0.56, 0.70)]]),
    '1': (0.24, [[(0.0, 0.76), (0.24, 1.0), (0.24, 0.0)]]),
    '2': (0.54, [_arc(0.27, 0.73, 0.27, 0.27, 165, -28, 11) + [(0.0, 0.0), (0.54, 0.0)]]),
    '3': (0.54, [_arc(0.26, 0.76, 0.24, 0.24, 150, -90, 11) + _arc(0.26, 0.26, 0.28, 0.26, 90, -150, 12)[1:]]),
    '4': (0.60, [[(0.40, 0.0), (0.40, 1.0), (0.0, 0.28), (0.60, 0.28)]]),
    '5': (0.54, [[(0.48, 1.0), (0.09, 1.0), (0.04, 0.54)] + _arc(0.25, 0.31, 0.29, 0.31, 125, -145, 13)]),
    '6': (0.56, [_arc(0.56, 0.30, 0.56, 0.70, 112, 180, 7) + _arc(0.28, 0.29, 0.28, 0.29, 180, 540, 19)[1:]]),
    '7': (0.54, [[(0.0, 1.0), (0.54, 1.0), (0.17, 0.0)]]),
    '8': (0.56, [_arc(0.28, 0.77, 0.23, 0.23, -90, 270, 17), _arc(0.28, 0.27, 0.28, 0.27, 90, 450, 19)]),
    '+': (0.66, [[(0.33, 0.17), (0.33, 0.83)], [(0.0, 0.5), (0.66, 0.5)]]),
    '-': (0.66, [[(0.0, 0.5), (0.66, 0.5)]]),
}
GLYPH['9'] = (0.56, [[(0.56 - x, 1.0 - y) for x, y in GLYPH['6'][1][0]]])
GAP = 0.15                                       # Luft zwischen zwei Ziffern
LINE = 0.13                                      # Luft zwischen Ziffer und Strich darunter (6 und 9)


def label_box(s, under):
    """Breite, Unterkante und Oberkante einer Beschriftung in Vielfachen der Ziffernhoehe"""
    k = 1.0 - STROKE
    w = sum(GLYPH[c][0] * k + STROKE for c in s) + GAP * (len(s) - 1)
    return w, (-(LINE + STROKE) if under else 0.0), 1.0


@functools.lru_cache(maxsize=512)
def _label(s, under, h, depth, draft, n):
    """Schneidkoerper einer Beschriftung: Mitte bei x = 0, Unterkante der Ziffern bei y = 0, Oberflaeche bei z = 0"""
    k, w = 1.0 - STROKE, STROKE * h
    a = 2.0 * np.pi * (np.arange(n) + 0.5) / n
    ring = np.stack([np.cos(a), np.sin(a)], axis=1)
    rt = 0.5 * w
    rb = max(0.3 * rt, rt - draft * depth)
    tool = np.concatenate([np.column_stack([ring * rb, np.full(n, -depth)]), np.column_stack([ring * rt, np.zeros(n)]), np.column_stack([ring * rt, np.full(n, 0.4)])])
    total, _lo, _hi = label_box(s, under)
    lines, x = [], -0.5 * total
    for c in s:
        gw, ls = GLYPH[c]
        lines += [[(x + 0.5 * STROKE + p * k, 0.5 * STROKE + q * k) for p, q in ln] for ln in ls]
        x += gw * k + STROKE + GAP
    if under:
        e = 0.5 * total - 0.5 * STROKE
        lines.append([(-e, -LINE - 0.5 * STROKE), (e, -LINE - 0.5 * STROKE)])
    out = []
    for ln in lines:
        for p, q in zip(ln[:-1], ln[1:]):
            out.append(mf.Manifold.hull_points(np.ascontiguousarray(np.concatenate([tool + (p[0] * h, p[1] * h, 0.0), tool + (q[0] * h, q[1] * h, 0.0)]))))
    return mf.Manifold.batch_boolean(out, mf.OpType.Add)


@functools.lru_cache(maxsize=64)
def _pip(r, depth, straight, n):
    """Schneidkoerper eines Auges: Kugelmulde mit dem Rand r (straight: gerade Wand, fuer die zweite Farbe)"""
    if straight:
        P = [(0.0, -depth), (r, -depth), (r, 0.4), (0.0, 0.4)]
    else:
        R = (r * r + depth * depth) / (2.0 * depth)
        a = math.asin(min(1.0, r / R)) if depth <= r else math.pi / 2.0
        k = max(5, n // 8)
        P = [(R * math.sin(a * i / k), R - depth - R * math.cos(a * i / k)) for i in range(k + 1)]
        P[-1] = (r, 0.0)
        P += [(r, 0.4), (0.0, 0.4)]
    return mf.CrossSection([P]).revolve(n)


def _clean(M):
    """Rechenkruemel (unter 0,001 mm3, sie entstehen selten an den Kreuzungen sehr flacher Ziffern) weglassen"""
    P = M.decompose()
    good = [p for p in P if abs(p.volume()) > 1e-3]
    return M if len(good) == len(P) or not good else mf.Manifold.compose(good)


# ------------------------------------------------------------------ Beschriftung auf die Flaechen setzen
def faces(kind):
    """je Flaeche: Richtung, Vieleck (fuer Abstand 1, reihum) als Ecken im Raum"""
    N = normals(kind)
    V, F = corners(kind)
    out = []
    for i, n in enumerate(N):
        P = V[[k for k, f in enumerate(F) if i in f]]
        a = P[0] - n
        a /= np.linalg.norm(a)
        b = np.cross(n, a)
        out.append((n, P[np.argsort(np.arctan2(P @ b, P @ a))]))
    return out


def _frame(n, up):
    up = up / np.linalg.norm(up)
    return np.stack([np.cross(up, n), up, n])                    # Zeilen: rechts, oben, heraus


def _best(Q, w, lo, hi, m):
    """groesste Ziffernhoehe h und Lage y der Ziffern-Unterkante, sodass das Feld (Breite w h, von lo h bis hi h) im Vieleck Q (gegen den
    Uhrzeigersinn) liegt und m vom Rand wegbleibt. Je Kante: a x + b y <= c"""
    E = np.roll(Q, -1, axis=0) - Q
    nn = np.stack([E[:, 1], -E[:, 0]], axis=1)
    nn /= np.linalg.norm(nn, axis=1)[:, None]
    c = (nn * Q).sum(axis=1) - m
    k = np.abs(nn[:, 0]) * w / 2.0 + np.maximum(nn[:, 1] * hi, nn[:, 1] * lo)

    def h_at(y):                                                 # y = Unterkante der Ziffern
        free = c[:, None] - nn[:, 1:2] * y[None, :]
        with np.errstate(divide='ignore', invalid='ignore'):
            v = np.where(k[:, None] > 1e-9, free / k[:, None], np.where(free >= 0.0, 1e9, -1.0))
        return v.min(axis=0)
    y0, y1 = float(Q[:, 1].min()), float(Q[:, 1].max())
    for _ in range(3):
        y = np.linspace(y0, y1, 161)
        h = h_at(y)
        i = int(np.argmax(h))
        s = (y1 - y0) / 160.0
        y0, y1 = y[i] - s, y[i] + s
    return float(h[i]), float(y[i]), h_at


@functools.lru_cache(maxsize=256)
def _place(kind, flat, labels, unders, m):
    """Ziffernhoehe und Lage je Flaeche; flat = Flaechenabstand des Vielecks, auf dem Platz ist (ohne die runden Kanten).
    -> (Hoehe, [(Drehung 3x3, y der Unterkante, Text, Strich darunter)])"""
    spots = []
    fs = faces(kind)
    boxes = {(s, u): label_box(s, u) for s, u in zip(labels, unders) if s}
    wide = max(boxes.values(), key=lambda b: b[0]) if boxes else (1.0, 0.0, 1.0)
    for i, (n, P) in enumerate(fs):
        P = P * flat
        c = P.mean(axis=0) if kind != 'd4' else n * flat
        if kind == 'd4':                                         # drei Zahlen je Flaeche, jede an ihrer Ecke
            for k in range(3):
                B = _frame(n, P[k] - c)
                Q = np.array([c, 0.5 * (P[k] + P[k - 1]), P[k], 0.5 * (P[k] + P[(k + 1) % 3])]) @ B.T
                corner = int(np.argmin(normals('d4') @ P[k]))    # die Ecke gegenueber dieser Flaeche traegt ihre Zahl
                spots.append((B, Q[:, :2], corner))
            continue
        foot = n * flat
        cand = []
        for q in [p for p in P] + [0.5 * (P[k] + P[(k + 1) % len(P)]) for k in range(len(P))]:
            up = q - foot
            if np.linalg.norm(up) < 1e-6:
                continue
            B = _frame(n, up)
            Q = (P @ B.T)[:, :2]
            mir = Q * (-1.0, 1.0)
            if not all(np.linalg.norm(mir - z, axis=1).min() < 1e-6 * flat for z in Q):       # nur Spiegelachsen des Vielecks
                continue
            cand.append((round(_best(Q, *wide, m)[0], 4), round(float(np.linalg.norm(up)), 4), -len(cand), B, Q))
        _h, _r, _k, B, Q = max(cand, key=lambda z: z[:3])
        spots.append((B, Q, i))
    h = 1e9
    for B, Q, i in spots:
        if labels[i]:
            h = min(h, _best(Q, *label_box(labels[i], unders[i]), m)[0])
    out = []
    for B, Q, i in spots:
        s, u = labels[i], unders[i]
        if s:
            w, lo, hi = label_box(s, u)
            _hh, y, h_at = _best(Q, w, lo, hi, m)
            _hw, yw, _f = _best(Q, *wide, m)
            y2 = yw + 0.5 * (_hw - h)                            # gleiche Mitte wie die breiteste Zahl, wenn das passt
            out.append((B, y2 + 0.5 * h if h_at(np.array([y2]))[0] >= h - 1e-6 else y + 0.5 * _hh, s, u))
    return h, out


def label_of(kind, i, d):
    """Beschriftung der Flaeche i (W4: der Ecke gegenueber der Flaeche i). -> (Text, Zahl, Strich darunter)"""
    if kind == 'd4':
        return str(i + 1), i + 1, False
    if kind == 'd6':
        v = i + 1
        if d['hand'] == 'east' and v in (3, 4):                  # asiatisch: gespiegelt
            v = 7 - v
        q = min(v, 7 - v)
        s = {'num': str(v), 'pips': str(v), 'd3': str(q), 'fudge': '+-'[q - 1] if q < 3 else '', 'double': str(2 ** v), 'blank': ''}[d['face6']]
        return s, v, False
    v = NUMBERS['d10' if kind == 'd100' else kind][i]
    if kind == 'd100':
        return '%02d' % (10 * (v - 1)), 10 * (v - 1), False
    if kind == 'd10' and d['ten'] == '0':
        v -= 1
    return str(v), v, v in (6, 9) and kind != 'd8'


def values(kind, d=None):
    """alle Zahlen eines Wuerfels, aufsteigend"""
    d = d or dict(hand='west', face6='num', ten='0')
    return sorted(label_of(kind, i, d)[1] for i in range(COUNT[kind]))


def can_load(d):
    """laesst sich dieser Wuerfel zinken? (jede Zahl nur einmal, nicht der ganze Satz)"""
    return d.get('kind') != 'set' and (d.get('kind') != 'd6' or d.get('face6') in ('pips', 'num'))


def fav_range(d):
    """Bereich des Reglers "Diese Zahl bevorzugen": (kleinste, groesste, Schritt)"""
    k = d.get('kind', 'd6')
    if k not in COUNT:
        return 1.0, 6.0, 1.0
    v = values(k, dict(hand='west', face6='num', ten=d.get('ten', '0')))
    return float(v[0]), float(v[-1]), float(v[1] - v[0])


# ------------------------------------------------------------------ Schwerpunkt, Hohlraum, Chancen
def chances(kind, c, d):
    """Wahrscheinlichkeit je Flaeche, unten zu liegen, bei Schwerpunkt c und Flaechenabstand d.
    Eine Lage ist um so haeufiger, je tiefer der Schwerpunkt in ihr liegt: P ~ exp(-KAPPA * Hoehe / d) ("Boltzmann-artig"). So fanden es
    eine Studie mit ueber 500 000 Wuerfen gewichteter Wuerfel aus dem 3D-Drucker (arXiv 2611.13149); aus ihren Werten folgt fuer den W6
    KAPPA = 1,6 bis 1,8. Fuer die anderen Arten stammt KAPPA aus einer eigenen Wurf-Rechnung, die am W6 geeicht ist (WISSEN/Wuerfel.md) -
    dort ist es eine Schaetzung."""
    e = np.exp(KAPPA[kind] * (normals(kind) @ np.asarray(c)) / d)
    return e / e.sum()


def _cut(M, planes):
    for n, o in planes:
        M = M.trim_by_plane((-float(n[0]), -float(n[1]), -float(n[2])), -float(o))
        if M.is_empty():
            break
    return M


class _Cavity:
    """Hohlraum eines Wuerfels in Drucklage (Mitte im Ursprung, z nach oben). q von 0 bis 1 = wie weit er reicht"""

    def __init__(self, base, kind, B, d, wall):
        self.kind, self.d = kind, d
        self.lo, self.hi = -(d - wall), (d - wall)               # Boden ueber der Druckplatte; hoechste Spitze der Decke
        self.base = base
        if kind == 'd4':                                         # oben hohl: die Waende laufen von selbst steil zusammen
            z = base.bounding_box()
            self.lo, self.hi = z[2], z[5]
            return
        N = normals(kind) @ B.T
        k = int(np.argmin(N[:, 2]))
        near = np.sort(N @ N[k])[::-1]
        edges = [n for i, n in enumerate(N) if i != k and n @ N[k] > near[min(len(near) - 1, len(faces(kind)[k][1]))] - 1e-6]
        az = [n[:2] / np.linalg.norm(n[:2]) for n in edges if np.linalg.norm(n[:2]) > 1e-6]
        s = math.sqrt(0.5)
        self.roof = [np.array([a[0] * s, a[1] * s, s]) for a in az]

    def planes(self, q, grow=0.0):
        if self.kind == 'd4':
            z = self.hi - q * (self.hi - self.lo) - grow
            return [(np.array([0.0, 0.0, -1.0]), -z)]
        h = self.lo + q * (self.hi - self.lo)
        return [(n, h * math.sqrt(0.5) + grow) for n in self.roof]

    def body(self, q, base=None, grow=0.0):
        return _cut(self.base if base is None else base, self.planes(q, grow))


# ------------------------------------------------------------------ ein Wuerfel
def _inner(d):
    """halber Abstand der Flaechen; W4: die Hoehe zaehlt bis zur runden Spitze"""
    s, r = float(d['size']), float(d['round'])
    if d['kind'] == 'd4':
        return (s + 2.0 * min(r, 0.15 * s)) / 4.0
    return s / 2.0


def one(d, notes):
    """Ein Wuerfel in Drucklage. -> dict(body, marks (Manifold oder None), ...)"""
    kind, fine = d['kind'], int(d.get('fine', 1))
    h0 = _inner(d)
    r = float(d['round'])
    rmax = 0.6 * h0
    if r > rmax:
        r = rmax
        notes.append(T('Die Rundung ist auf %s mm begrenzt.') % _num(math.floor(r * 100.0) / 100.0, 2))
        h0 = _inner(dict(d, round=r))
    ball = 0.0
    if kind == 'd6' and d['form'] == 'ball':
        r = min(r, 0.35 * h0)                                    # die Kreise duerfen sich auch nach dem Runden nicht ueberschneiden:
        ball = (math.sqrt(2.0) - BALL) * h0 - (math.sqrt(2.0) - 1.0) * r         # Kugel - r <= Wurzel(2) (h0 - r)
    body = solid(kind, h0, r, fine, ball)
    fill = d['ink'] == 'fill'
    N = normals(kind)
    labs = [label_of(kind, i, d) for i in range(len(N))]
    pips = kind == 'd6' and d['face6'] == 'pips'
    flat = h0 - r                                                # Abstand, mit dem das Vieleck der ebenen Flaeche entsteht
    room = math.sqrt(max(0.0, (ball - r) ** 2 - flat ** 2)) if ball else 0.0      # Kugelform: Radius der Kreisflaeche
    tools, facts, depth, ups = [], [], 0.0, {}
    m = 0.02 * h0
    if pips:
        rp = 0.5 * float(d['pip_d']) if d['pip_d'] > 0.0 else 0.09 * d['size']
        a = 0.5 * float(d['pip_a']) if d['pip_a'] > 0.0 else 0.25 * d['size']
        cap = (lambda x: (room - x - m) / math.sqrt(2.0)) if ball else (lambda x: flat - x - m)      # so weit darf die Mitte hinaus
        lim = max(0.3, (0.5 * (room / math.sqrt(2.0)) if ball else flat / 3.05) - m)
        if rp > lim:
            rp = lim
            if d['pip_d'] > 0.0:
                notes.append(T('Die Augen sind auf Ø %s mm begrenzt, sonst berühren sie sich.') % _num(2.0 * rp, 2))
        a0 = a
        a = max(min(a, cap(rp)), 2.0 * rp + 0.1)
        if abs(a - a0) > 1e-6 and d['pip_a'] > 0.0:
            notes.append(T('Der Abstand der Augen ist auf %s mm begrenzt.') % _num(2.0 * a, 2))
        depth = min(float(d['depth']), rp) if d['depth'] > 0.0 else (0.6 if fill else math.tan(math.pi / 8.0) * rp)
        tool = _pip(round(rp, 6), round(depth, 6), fill, SEG[fine])
        spots = {1: [(0, 0)], 2: [(-1, 1), (1, -1)], 4: [(-1, 1), (1, 1), (-1, -1), (1, -1)], 6: [(x, y) for x in (-1, 1) for y in (-1, 0, 1)]}
        spots[3], spots[5] = spots[2] + spots[1], spots[4] + spots[1]
        for i, (n, P) in enumerate(faces(kind)):
            B = ups[i] = _frame(n, 0.5 * (P[0] + P[1]) - n)
            for x, y in spots[labs[i][1]]:
                tools.append(tool.transform(np.column_stack([B.T, B.T @ np.array([x * a, y * a, h0])])))
        facts.append((T('Würfelaugen'), T('Ø %s mm, %s mm tief, außen %s mm auseinander') % (_num(2.0 * rp, 2), _num(depth, 2), _num(2.0 * a, 2))))
    elif any(s for s, _v, _u in labs):
        depth = float(d['depth']) if d['depth'] > 0.0 else max(0.4, min(0.8, 0.03 * d['size']))
        k = room / (math.sqrt(2.0) * flat) * 1.12 if ball else 1.0
        h, spots = _place(kind, round(flat * k, 9), tuple(s for s, _v, _u in labs), tuple(u for _s, _v, u in labs), round(m, 9))
        h = min(h, 0.55 * d['size'])                             # auf dem W6 waere sonst die ganze Flaeche ausgefuellt
        h *= float(d['num_s']) / 100.0
        depth = min(depth, 0.3 * h0)
        for B, y, s, u in spots:
            t = _label(s, u, round(h, 6), round(depth, 6), 0.0 if fill else 0.5, (10, 12, 16, 24)[fine])
            tools.append(t.transform(np.column_stack([B.T, B.T @ np.array([0.0, y - 0.5 * h, h0])])))
        w = STROKE * h
        facts.append((T('Zahlen'), T('%s mm hoch, Strich %s mm breit, %s mm tief') % (_num(h, 1), _num(w, 2), _num(depth, 2))))
        if w < 0.6:
            notes.append(T('Die Striche der Zahlen sind sehr fein (%s mm). Größerer Würfel oder feinere Düse.') % _num(w, 2))
    # ---- Drucklage: auf der kleinsten Zahl (wenigste Augen auf der Platte), gezinkt auf der bevorzugten; W4 auf einer Flaeche
    vals = [v for _s, v, _u in labs]
    load = bool(d['load']) and can_load(d)
    fav = None
    if load:
        fav = min(vals, key=lambda v: (abs(v - float(d['fav'])), v))
    if kind == 'd4':                                             # die Ecke mit der Zahl oben <-> ihre Flaeche unten
        down = vals.index(fav if load else 4)
        nz = -N[down]
        B = _frame(nz, np.cross(nz, N[(down + 1) % 4]))
    else:
        down = vals.index(fav if load else min(vals))
        top = int(np.argmin(N @ N[down]))
        if pips or not tools:
            B = ups.get(top)
            if B is None:
                n, P = faces(kind)[top]
                B = _frame(n, 0.5 * (P[0] + P[1]) - n)
        else:
            B = next((b for b, _y, _s, _u in spots if b[2] @ N[top] > 0.999), None)
            if B is None:
                n, P = faces(kind)[top]
                B = _frame(n, P[0] - n)
    R = np.column_stack([B, np.zeros(3)])
    body = body.transform(R)
    marks = None
    if tools:
        marks = mf.Manifold.compose(tools).transform(R)
        if fill:
            marks, body = body.split(marks)
        else:
            body, marks = body - marks, None
        body = _clean(body)
    out = dict(kind=kind, body=body, marks=marks, facts=facts, down=down, vals=vals, fav=fav, B=B, h0=h0, r=r, ball=ball, depth=depth)
    if load:
        _load(out, d)
    return out


def _load(o, d):
    """den Hohlraum einbauen und die Chancen ausrechnen"""
    kind, h0, r, B = o['kind'], o['h0'], o['r'], o['B']
    wall = max(1.2, o['depth'] + 0.8)
    R = np.column_stack([B, np.zeros(3)])

    def shell(t):                                                # der um t kleinere Koerper
        return solid(kind, h0 - t, max(0.0, r - t), 0, (o['ball'] - t) if o['ball'] else 0.0).transform(R)
    if h0 - wall < 2.0:
        raise MechError(T('Der Würfel ist zu klein für einen Hohlraum.'))
    whole = o['body'] if o['marks'] is None else o['body'] + o['marks']
    V0, C0 = moments(whole)
    cav = _Cavity(shell(wall), kind, B, h0, wall)
    up = np.array([0.0, 0.0, 1.0 if kind != 'd4' else -1.0])     # dahin soll der Schwerpunkt

    def shift(q):
        Q = cav.body(q)
        if Q.is_empty():
            return 0.0
        v, c = moments(Q)
        return float(((V0 * C0 - v * c) / (V0 - v) - C0) @ up)
    qs = np.linspace(0.0, 1.0, 17)[1:]
    sh = [shift(q) for q in qs]
    i = int(np.argmax(sh))
    a, b = float(qs[i - 1]) if i else 0.0, float(qs[min(i + 1, len(qs) - 1)])
    for _ in range(12):                                          # die staerkste Stelle genau suchen
        x, y = a + (b - a) / 3.0, b - (b - a) / 3.0
        a, b = (x, b) if shift(x) < shift(y) else (a, y)
    q1 = 0.5 * (a + b)
    want = shift(q1) * float(d['power']) / 100.0
    if d['power'] < 99.99:
        a, b = 0.0, q1
        for _ in range(24):
            x = 0.5 * (a + b)
            a, b = (x, b) if shift(x) < want else (a, x)
        q1 = 0.5 * (a + b)
    hole = cav.body(q1)
    if hole.is_empty() or hole.volume() < 1.0:
        raise MechError(T('Der Würfel ist zu klein für einen Hohlraum.'))
    o['body'] = o['body'] - hole
    v, c = moments(hole)
    C = (V0 * C0 - v * c) / (V0 - v)
    o['hole'], o['com'], o['com0'] = hole, C, C0
    # ---- was bleibt davon bei der ueblichen Fuellung uebrig? Aussen und um den Hohlraum bleibt eine volle Haut stehen
    core = shell(SKIN) - cav.body(q1, shell(max(0.0, wall - SKIN)), SKIN)
    vk, ck = moments(core)
    m = V0 - v - (1.0 - THIN) * vk
    C15 = ((V0 * C0 - v * c) - (1.0 - THIN) * vk * ck) / m
    rest = o['down'] if kind == 'd4' else int(np.argmin(normals(kind) @ normals(kind)[o['down']]))       # liegt die unten, ist die Zahl oben
    o['chance'], o['chance15'] = (float(chances(kind, B.T @ x, h0)[rest]) for x in (C, C15))
    o['hole_v'], o['com15'] = v, C15


# ------------------------------------------------------------------ alles zusammen
def _pct(x):
    return _num(100.0 * x, 0 if x >= 0.0995 else 1) + ' %'


def steepest(kind, B):
    """steilster Ueberhang der ebenen Flaechen in Drucklage (Grad gegen die Senkrechte), ohne die Flaeche auf der Platte"""
    nz = (normals(kind) @ B.T)[:, 2]
    nz = np.sort(nz)[1:]
    return max(0.0, math.degrees(math.asin(float(np.clip(-nz[0], -1.0, 1.0)))))


def dice(d):
    """-> dict(parts, facts, notes, ...)"""
    notes, name = [], dict(KINDS)
    mark = T('Würfelaugen') if d['kind'] == 'd6' and d['face6'] == 'pips' else T('Zahlen')
    if d['kind'] == 'set':
        parts, y, k = [], 0.0, float(d['size']) / REC['set']
        for row in SET:
            x, deep = 0.0, 0.0
            got = [one(dict(d, kind=q, size=k * REC[q], load=False, face6='num' if q == 'd6' and d['face6'] not in ('pips', 'num') else d['face6']), notes) for q in row]
            for o in got:
                b = o['body'].bounding_box()
                mv = (x - b[0], y - 0.5 * (b[1] + b[4]), -b[2])
                x += b[3] - b[0] + 5.0
                deep = max(deep, b[4] - b[1])
                for key, col, nm in (('body', d['color'], '%s'), ('marks', d['color2'], T('%s Zahlen'))):
                    if o[key] is not None:
                        parts.append(dict(mesh=o[key].translate(mv), color=col, name=nm % T(name[o['kind']]), row=y))
            y -= deep + 7.0
        for yy in {p['row'] for p in parts}:                     # jede Reihe fuer sich in die Mitte
            ps = [p for p in parts if p['row'] == yy]
            mid = 0.5 * (min(p['mesh'].bounding_box()[0] for p in ps) + max(p['mesh'].bounding_box()[3] for p in ps))
            for p in ps:
                p['mesh'] = p['mesh'].translate((-mid, 0.0, 0.0))
        facts = [(T('Größen'), ', '.join('%s %s mm' % (T(name[q]), _num(k * REC[q], 1)) for q in SET[1] + SET[0]))]
        facts.append((T('Drucklage'), T('ohne Stützen, jeder Würfel liegt auf einer Fläche')))
        return dict(parts=parts, facts=facts, notes=sorted(set(notes)))
    o = one(d, notes)
    kind = o['kind']
    parts = [dict(mesh=o['body'], color=d['color'], name=T(name[kind]))]
    if o['marks'] is not None and not o['marks'].is_empty():
        parts.append(dict(mesh=o['marks'], color=d['color2'], name=mark))
    facts = list(o['facts'])
    over = steepest(kind, o['B'])
    s = T('ohne Stützen') if over <= 50.0 else T('ohne Stützen, die unteren Schrägen langsam drucken (%s° Überhang)') % _num(over, 0)
    if o['r'] > 2.0 + 1e-9 and not o['ball']:
        s += ', ' + T('über 2 mm Rundung wird die Unterkante etwas rau')
    facts.append((T('Drucklage'), s))
    if o['fav'] is not None:
        t = '%02d' % o['fav'] if kind == 'd100' else str(o['fav'])
        facts.append((T('Chance auf die %s') % t, T('geschätzt %s statt %s, nur mit 100 %% Füllung') % (_pct(o['chance']), _pct(1.0 / COUNT[kind]))))
        facts.append((T('Mit üblichen 15 % Füllung'), T('geschätzt %s, also unbedingt 100 %% einstellen') % _pct(o['chance15'])))
        facts.append((T('Hohlraum'), T('%s cm³, der Schwerpunkt liegt %s mm neben der Mitte') % (_num(o['hole_v'] / 1000.0, 2), _num(float(np.linalg.norm(o['com'])), 2))))
    else:
        whole = o['body'] if o['marks'] is None else o['body'] + o['marks']
        off = float(np.linalg.norm(moments(whole)[1]))
        facts.append((T('Schwerpunkt'), T('%s mm neben der Mitte') % _num(off, 2)))
    return dict(parts=parts, facts=facts, notes=notes, dice=o)
