# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Wandloecher - Muster: Lage der Lochmitten (Gitter) und Lochform in 2D auf der Flaeche (u waagerecht, v nach oben).

Massstab: size = Weite eines Lochs (Durchmesser, Schluesselweite, Seitenlaenge ...), strut = Steg zwischen zwei Nachbarloechern
(aussen). Der Abstand der Mitten folgt daraus (Waben: size + strut). Alles in mm.
Jede Lochform ist eine Liste KONVEXER Teile (Punktlisten gegen den Uhrzeigersinn) - daraus baut holes.py die Schneidkoerper
als Huelle (konisch, wenn die Stege innen anders sind als aussen).
cells(...) -> [Loch] mit Loch = dict(c=(u, v), parts=[(k, 2) um (0, 0)], cs=CrossSection um (0, 0))
"""
import math

import numpy as np

SQ3 = math.sqrt(3.0)

# Schluessel -> (Name, Kurzbeschreibung)
PATTERNS = {
    'hex': ('Waben', 'Sechsecke im Wabengitter - überall gleich breite Stege, sehr stabil'),
    'circle': ('Kreise versetzt', 'runde Löcher, jede zweite Reihe versetzt (dichteste Packung)'),
    'circle_grid': ('Kreise in Reihen', 'runde Löcher in geraden Reihen und Spalten'),
    'teardrop': ('Tropfen', 'rund mit Spitze oben - druckt an senkrechten Wänden ohne Stütze'),
    'square': ('Quadrate', 'quadratische Löcher in geraden Reihen'),
    'diamond': ('Rauten', 'Quadrate über Eck - nur 45°-Kanten, druckt ohne Stütze'),
    'triangle': ('Dreiecke', 'Dreiecke abwechselnd mit Spitze oben und unten'),
    'slot': ('Langlöcher', 'waagerechte Langlöcher, Reihen versetzt'),
    'slot_v': ('Schlitze senkrecht', 'senkrechte Langlöcher nebeneinander'),
    'brick': ('Ziegel', 'Rechtecke im Ziegelverband'),
    'cross': ('Kreuze', 'Plus-Zeichen, versetzt'),
    'star': ('Sterne', 'fünfzackige Sterne'),
    'clover': ('Vierpass', 'vier Bögen wie ein Kleeblatt'),
    'octagon': ('Achteck und Quadrat', 'Achtecke, in den Lücken kleine Rauten'),
    'dots2': ('Kreise groß und klein', 'große Kreise, kleine in den Lücken'),
    'wave': ('Wellen', 'wellenförmige Schlitze'),
    'voronoi': ('Voronoi (organisch)', 'unregelmäßige Zellen wie Schaum oder Knochen'),
    'kagome': ('Kagome', 'Sechsecke mit kleinen Dreiecken dazwischen (Korbflecht-Muster)'),
    'grecian': ('Geteilte Quadrate', 'Quadrate mit Diagonalkreuz – je vier Dreiecke'),
    'sunflower': ('Sonnenblume', 'Kreise auf einer Spirale wie Sonnenblumenkerne – schön auf runden Deckeln'),
}
ORDER = ['hex', 'circle', 'circle_grid', 'teardrop', 'square', 'diamond', 'triangle', 'slot', 'slot_v', 'brick', 'cross',
         'star', 'clover', 'octagon', 'dots2', 'wave', 'kagome', 'grecian', 'voronoi', 'sunflower']


# ------------------------------------------------------------------ Formen: Listen konvexer Teile um (0, 0)
def _ccw(p):
    p = np.asarray(p, dtype=np.float64)
    a = 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))
    return p if a >= 0 else p[::-1].copy()


def ngon(n, r, rot_deg=0.0):
    a = math.radians(rot_deg) + np.arange(n) * 2 * math.pi / n
    return _ccw(np.column_stack([r * np.cos(a), r * np.sin(a)]))


def _seg(d):
    return int(max(20, min(64, round(d * 8))))


def circle(d):
    return [ngon(_seg(d), d / 2.0)]


def hexagon(d, pointy=True):
    """regelmaessiges Sechseck, Schluesselweite d; pointy = Spitze oben (druckt an senkrechten Waenden ohne Stuetze)"""
    return [ngon(6, d / SQ3, 90.0 if pointy else 0.0)]


def teardrop(d):
    """Kreis mit 45-Grad-Spitze oben (Mitte des Kreises bei 0, 0)"""
    r = d / 2.0
    a = np.radians(np.linspace(135.0, 405.0, _seg(d)))     # von links oben unten herum nach rechts oben
    pts = list(np.column_stack([r * np.cos(a), r * np.sin(a)]))
    pts.append((0.0, r * math.sqrt(2.0)))
    return [_ccw(pts)]


def _dedup(pts):
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > 1e-9 or abs(p[1] - out[-1][1]) > 1e-9:
            out.append(p)
    if len(out) > 2 and abs(out[0][0] - out[-1][0]) < 1e-9 and abs(out[0][1] - out[-1][1]) < 1e-9:
        out.pop()
    return out


def rect(w, h, rnd=0.0):
    if rnd <= 1e-9:
        return [_ccw([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])]
    r = min(rnd, w / 2.0, h / 2.0)
    pts = []
    for cx, cy, a0 in ((w / 2 - r, -h / 2 + r, -90.0), (w / 2 - r, h / 2 - r, 0.0), (-w / 2 + r, h / 2 - r, 90.0),
                       (-w / 2 + r, -h / 2 + r, 180.0)):
        for k in range(11):
            t = math.radians(a0 + 9.0 * k)
            pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return [_ccw(_dedup(pts))]


def rot(parts, deg):
    if not deg:
        return parts
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    M = np.array([[c, -s], [s, c]])
    return [p @ M.T for p in parts]


def star(d, k=5, inner=0.42):
    R, r = d / 2.0, d / 2.0 * inner
    a_out = np.radians(90.0 + np.arange(k) * 360.0 / k)
    a_in = a_out + math.pi / k
    parts = [_ccw(np.column_stack([r * np.cos(a_in), r * np.sin(a_in)]))]
    for i in range(k):
        p0 = (r * math.cos(a_in[i - 1]), r * math.sin(a_in[i - 1]))
        p1 = (R * math.cos(a_out[i]), R * math.sin(a_out[i]))
        p2 = (r * math.cos(a_in[i]), r * math.sin(a_in[i]))
        parts.append(_ccw([p0, p1, p2]))
    return parts


def cross(d):
    t = d / 3.0
    return rect(d, t) + rect(t, d)


def clover(d):
    r = 0.3 * d
    c = d / 2.0 - r
    return [ngon(_seg(2 * r), r) + (c * math.cos(a), c * math.sin(a)) for a in (0.0, math.pi / 2, math.pi, 1.5 * math.pi)]


def wave(w, L, amp, n=24):
    """wellenfoermiger Schlitz (Breite w, Laenge L, Ausschlag amp) als Kette konvexer Vierecke + runde Enden"""
    x = np.linspace(-L / 2 + w / 2, L / 2 - w / 2, n + 1)
    y = amp * np.sin((x - x[0]) / max(x[-1] - x[0], 1e-9) * 2 * math.pi)
    dx, dy = np.gradient(x), np.gradient(y)
    ln = np.hypot(dx, dy)
    nx, ny = -dy / ln, dx / ln
    top = np.column_stack([x + nx * w / 2, y + ny * w / 2])
    bot = np.column_stack([x - nx * w / 2, y - ny * w / 2])
    parts = [_ccw([bot[i], bot[i + 1], top[i + 1], top[i]]) for i in range(n)]
    for i in (0, n):
        parts.append(ngon(_seg(w), w / 2.0) + (x[i], y[i]))
    return parts


def cs_of(parts):
    """Teile -> CrossSection (Vereinigung)"""
    import manifold3d as m
    return m.CrossSection([np.asarray(p, dtype=np.float64) for p in parts], m.FillRule.NonZero)


def extent(parts):
    P = np.concatenate(parts)
    return P.min(0), P.max(0)


# ------------------------------------------------------------------ Gitter
def lattice(key, h, w, aspect=2.5, printfit=True):
    """-> (Formen {Name: Teile}, Gittervektor a1, a2, Motiv [((dx, dy), Formname)])"""
    p = h + w
    if key == 'hex':
        # flach oben: an senkrechten Waenden oben nur eine kurze Bruecke (Seitenlaenge), Flanken 30 Grad zur Senkrechten -
        # druckt ohne Stuetze (BOSL2 warnt vor "Spitze oben": 60-Grad-Ueberhang). Spitze oben = Drehung 30 Grad.
        return {'a': hexagon(h, False)}, (p * SQ3, 0.0), (p * SQ3 / 2.0, p / 2.0), [((0.0, 0.0), 'a')]
    if key in ('circle', 'voronoi'):
        return {'a': circle(h)}, (p, 0.0), (p / 2.0, p * SQ3 / 2.0), [((0.0, 0.0), 'a')]
    if key == 'circle_grid':
        return {'a': circle(h)}, (p, 0.0), (0.0, p), [((0.0, 0.0), 'a')]
    if key == 'teardrop':
        tip = h / 2.0 * math.sqrt(2.0)                          # Spitze ueber der Kreismitte
        sh = [q - (0.0, (tip - h / 2.0) / 2.0) for q in teardrop(h)]
        return {'a': sh}, (p, 0.0), (p / 2.0, _rise(sh, p / 2.0, w, p * SQ3 / 2.0)), [((0.0, 0.0), 'a')]
    if key == 'square':
        return {'a': rect(h, h)}, (p, 0.0), (0.0, p), [((0.0, 0.0), 'a')]
    if key == 'diamond':
        e = h / math.sqrt(2.0)                                 # Seite der Raute; h = Breite ueber Eck
        q = (h + w * math.sqrt(2.0)) / 2.0                     # Nachbarn schraeg: Steg zwischen den Seiten = w
        return {'a': rot(rect(e, e), 45.0)}, (2 * q, 0.0), (q, q), [((0.0, 0.0), 'a')]
    if key == 'triangle':
        A = h + w * SQ3                                        # Kachel-Seite: Loch (Seite h) + Steg w ringsum
        ht = A * SQ3 / 2.0
        up = [ngon(3, h / SQ3, 90.0)]
        dn = [ngon(3, h / SQ3, -90.0)]
        return {'u': up, 'd': dn}, (A, 0.0), (A / 2.0, ht), [((0.0, -ht / 6.0), 'u'), ((A / 2.0, ht / 6.0), 'd')]
    if key in ('slot', 'brick', 'wave'):
        L = h * aspect
        if key == 'slot':
            sh = rect(L, h, rnd=h / 2.0)
        elif key == 'brick':
            sh = rect(L, h)
        else:
            sh = wave(h * 0.5, L, h * 0.25)
        return {'a': sh}, (L + w, 0.0), ((L + w) / 2.0, h + w), [((0.0, 0.0), 'a')]
    if key == 'slot_v':
        L = h * aspect
        return {'a': rect(h, L, rnd=h / 2.0)}, (h + w, 0.0), (0.0, L + w), [((0.0, 0.0), 'a')]
    if key == 'cross':
        t = h / 3.0
        return {'a': cross(h)}, (h + t + 2 * w, 0.0), ((h + t) / 2.0 + w, (h + t) / 2.0 + w), [((0.0, 0.0), 'a')]
    if key == 'star':
        return {'a': star(h)}, (p, 0.0), (p / 2.0, p * SQ3 / 2.0), [((0.0, 0.0), 'a')]
    if key == 'clover':
        return {'a': clover(h)}, (p, 0.0), (0.0, p), [((0.0, 0.0), 'a')]
    if key == 'octagon':
        sh = {'o': [ngon(8, (h / 2.0) / math.cos(math.pi / 8), 22.5)]}
        motif = [((0.0, 0.0), 'o')]
        # Luecke zwischen vier Achtecken: Raute, ihre Seiten parallel zu den schraegen Achteck-Seiten, Steg w ringsum
        sq = p * math.sqrt(2.0) - h - 2 * w
        if sq > 0.4:
            sh['s'] = rot(rect(sq, sq), 45.0)
            motif.append(((p / 2.0, p / 2.0), 's'))
        return sh, (p, 0.0), (0.0, p), motif
    if key == 'kagome':
        # drei Scharen von Stegen (0, 60, 120 Grad), Abstand D = Sechseck + Steg; die dritte Schar um D/2 versetzt
        D = h + w
        a1, a2 = (2 * D / SQ3, 0.0), (D / SQ3, D)
        return _from_lines([(0.0, D, 0.0), (60.0, D, 0.0), (120.0, D, 0.5)], w, a1, a2)
    if key == 'grecian':
        D = h + w
        return _from_lines([(0.0, D, 0.0), (90.0, D, 0.0), (45.0, D / math.sqrt(2.0), 0.0), (135.0, D / math.sqrt(2.0), 0.0)],
                           w, (D, 0.0), (0.0, D))
    if key == 'dots2':
        small = p * math.sqrt(2.0) - h - 2 * w
        sh = {'a': circle(h)}
        motif = [((0.0, 0.0), 'a')]
        if small > 0.5:
            sh['b'] = circle(small)
            motif.append(((p / 2.0, p / 2.0), 'b'))
        return sh, (p, 0.0), (0.0, p), motif
    return None, None, None, None


def _from_lines(fams, w, a1, a2):
    """Loecher zwischen Scharen gerader Stege (Winkel, Abstand, Versatz in Abstaenden; Stegbreite w) -> Formen, Gitter, Motiv.
    Jedes Feld zwischen den Stegen ist konvex; genommen werden die Felder, deren Mitte in der Grundzelle (a1, a2) liegt."""
    import manifold3d as m
    R = 3.0 * (math.hypot(*a1) + math.hypot(*a2))
    strips = []
    for ang, D, off in fams:
        t = math.radians(ang)
        d = (math.cos(t), math.sin(t))                         # Richtung der Stege
        nrm = (-d[1], d[0])
        k = int(math.ceil(R / D)) + 1
        for i in range(-k, k + 1):
            c = (i + off) * D
            q = np.array([[-R, -w / 2.0], [R, -w / 2.0], [R, w / 2.0], [-R, w / 2.0]])
            M = np.array([[d[0], nrm[0]], [d[1], nrm[1]]])
            strips.append(q @ M.T + np.array(nrm) * c)
    S = m.CrossSection(strips, m.FillRule.NonZero)
    box = m.CrossSection.square((2 * R, 2 * R)).translate((-R, -R))
    holes = (box - S).decompose()
    inv = np.linalg.inv(np.array([[a1[0], a2[0]], [a1[1], a2[1]]]))
    shapes, motif = {}, []
    for hc in holes:
        polys = hc.to_polygons()
        if not polys:
            continue
        P = _ccw(max(polys, key=lambda q: abs(_area2(q))))
        A_ = _area2(P)
        if A_ < 1e-6:
            continue
        cx = float(np.sum((P[:, 0] + np.roll(P[:, 0], -1)) * (P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))) / (6 * A_)
        cy = float(np.sum((P[:, 1] + np.roll(P[:, 1], -1)) * (P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))) / (6 * A_)
        uv = inv @ np.array([cx, cy])
        if -1e-6 <= uv[0] < 1 - 1e-6 and -1e-6 <= uv[1] < 1 - 1e-6:
            name = 'f%d' % len(shapes)
            shapes[name] = [P - (cx, cy)]
            motif.append(((cx, cy), name))
    if not motif:
        return None, None, None, None
    return shapes, a1, a2, motif


def _area2(p):
    p = np.asarray(p)
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def _sunflower(h, w, D, s, box, whole):
    """Kreise auf der Vogel-Spirale (goldener Winkel), Abstand etwa h + w, um die Mitte der Flaeche"""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0 + float(s.get('shift_u', 0.0)), (y0 + y1) / 2.0 + float(s.get('shift_v', 0.0))
    p = h + w
    c = p / 1.546                                              # kleinster Nachbarabstand der Spirale (bei r = c*sqrt(n+0.5)) = p
    Rmax = math.hypot(x1 - x0, y1 - y0) / 2.0 + h
    rect_dom = abs(D.area() - (x1 - x0) * (y1 - y0)) < 1e-6 * max(1.0, D.area())
    out = []
    g = float(s.get('grad', 0.0))
    n = 0
    while True:
        r = c * math.sqrt(n + 0.5)
        if r > Rmax:
            break
        th = n * math.radians(137.50776)
        X, Y = cx + r * math.cos(th), cy + r * math.sin(th)
        n += 1
        fac = _gradient(X, Y, box, g)
        if fac * h < 0.4:
            continue
        hole = _fit([q * fac for q in circle(h)], X, Y, D, box, whole, None, rect_dom)
        if hole is not None:
            out.append(hole)
    return out


def _rise(parts, dx, w, lo):
    """kleinster Reihenabstand (>= lo), bei dem die um (dx, dy) versetzte Form ueberall mindestens w Abstand hat"""
    import manifold3d as m
    A = cs_of(parts).offset(w / 2.0 - 1e-4, m.JoinType.Round, 2.0, 32)

    def free(dy):
        return (A ^ A.translate((dx, dy))).area() < 1e-9
    if free(lo):
        return lo
    a, b = lo, lo * 3.0
    for _i in range(40):
        c = 0.5 * (a + b)
        a, b = (a, c) if free(c) else (c, b)
    return b


def _gradient(X, Y, box, g):
    """Verlauf: g > 0 Loecher zum Rand hin kleiner, g < 0 zur Mitte hin kleiner -> Faktor 0..1"""
    if abs(g) < 1e-9:
        return 1.0
    x0, y0, x1, y1 = box
    half = max(min(x1 - x0, y1 - y0) / 2.0, 1e-6)
    t = min(X - x0, x1 - X, Y - y0, y1 - Y) / half             # 0 am Rand, 1 in der Mitte
    t = min(1.0, max(0.0, t))
    return 1.0 - g * (1.0 - t) if g > 0 else 1.0 + g * t


def cells(key, h, w, D, s, up=True, wrap=None):
    """Loecher des Musters key in der Flaeche D (CrossSection, schon um den Rand verkleinert).
    up: Flaeche steht (v zeigt nach oben) - nur dann gilt "druckfreundlich".
    wrap = Umfang (Zylinder ganz rundum): Gitter in u periodisch mit ganzer Zahl rundum (ohne Naht); "ganz drin" zaehlt dann
    nur in der Hoehe."""
    b = D.bounds()
    box = (b[0], b[1], b[2], b[3])
    cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
    ang = float(s.get('angle', 0.0))
    printfit = True
    whole = bool(s.get('whole', True))
    sh0 = (float(s.get('shift_u', 0.0)), float(s.get('shift_v', 0.0)))
    g = float(s.get('grad', 0.0))
    if key == 'voronoi':
        return _voronoi(h, w, D, s, box, wrap)
    if key == 'sunflower':
        return _sunflower(h, w, D, s, box, whole)
    aspect = float(s.get('aspect', 2.5))
    shapes, a1, a2, motif = lattice(key, h, w, aspect, printfit)
    if shapes is None:
        return []
    if wrap is not None:
        # rundum: Gitter samt Drehung so, dass ein Gittervektor waagerecht liegt (geht der Winkel nicht auf, gilt der naechste
        # passende), und eine ganze Zahl rundum - ohne Naht. Die Stege bleiben genau; dafuer wird die LOCHGROESSE ein wenig
        # angepasst (s['_wrap_h'] = (neue Groesse, Zahl rundum) fuer den Hinweis).
        def period(hh):
            sh_, b1, b2, mo = lattice(key, hh, w, aspect, printfit)
            return _wrap_lattice(sh_, b1, b2, mo, ang)
        t0 = period(h)
        P1 = t0[1][0]
        n = max(1, int(round(wrap / P1)))
        alpha = period(h + 1.0)[1][0] - P1                     # Gitterabstand waechst linear mit der Lochgroesse
        h2 = h
        while alpha > 1e-9:
            h2 = h + (wrap / n - P1) / alpha
            if h2 >= 0.5 * h or n <= 1:
                break
            n -= 1
        if abs(h2 - h) > 1e-9 and h2 > 0.05:
            t0 = period(h2)
            s['_wrap_h'] = (h2, n)
        ang, a1, a2, motif, shapes = t0
        f = wrap / (n * a1[0])                                 # Rest (Rundung): praktisch 1
        a1, a2 = (a1[0] * f, a1[1]), (a2[0] * f, a2[1])
        motif = [((o[0] * f, o[1]), sh) for o, sh in motif]
        h = h2
        ang_used = 0.0                                         # Formen und Gitter sind schon gedreht
    else:
        ang_used = ang
    rect_dom = abs(D.area() - (b[2] - b[0]) * (b[3] - b[1])) < 1e-6 * max(1.0, D.area())
    # Lage des Gitters: mittig - oder um ein halbes Gitter versetzt, wenn dann mehr ganze Loecher passen (nur ohne eigene
    # Verschiebung)
    shifts = [(0.0, 0.0)]
    if whole and abs(sh0[0]) < 1e-9 and abs(sh0[1]) < 1e-9:
        shifts += [(a2[0] / 2.0, a2[1] / 2.0)] if wrap is not None else \
            [(a1[0] / 2.0, a1[1] / 2.0), (a2[0] / 2.0, a2[1] / 2.0), ((a1[0] + a2[0]) / 2.0, (a1[1] + a2[1]) / 2.0)]
    best = None
    for sh in shifts:
        res = _place(shapes, a1, a2, motif, sh, h, w, D, box, cx + sh0[0], cy + sh0[1], ang_used, g, whole, wrap, rect_dom)
        if best is None or len(res) > len(best):
            best = res
    return best


def _wrap_lattice(shapes, a1, a2, motif, ang):
    """Gitter und Formen um ang drehen und einen waagerechten Gittervektor als a1 nehmen -> (Winkel, a1, a2, Motiv, Formen).
    Findet sich keiner (Winkel passt nicht zum Gitter), den naechsten Winkel mit waagerechtem Gittervektor."""
    best = None
    for k in range(0, 360 * 4):
        for sg in (1, -1):
            t = ang + sg * k * 0.25
            c, s_ = math.cos(math.radians(t)), math.sin(math.radians(t))
            r1 = (c * a1[0] - s_ * a1[1], s_ * a1[0] + c * a1[1])
            r2 = (c * a2[0] - s_ * a2[1], s_ * a2[0] + c * a2[1])
            scale = max(math.hypot(*r1), math.hypot(*r2))
            for i in range(-4, 5):
                for j in range(-4, 5):
                    if i == 0 and j == 0:
                        continue
                    x = i * r1[0] + j * r2[0]
                    y = i * r1[1] + j * r2[1]
                    if abs(y) < 1e-7 * scale and x > 1e-9 and (best is None or x < best[0] - 1e-9):
                        best = (x, i, j)
            if best is not None:
                x, i, j = best
                # zweiter Vektor: der mit kleinster Hoehe > 0 (Reihen)
                cand = None
                for i2 in range(-4, 5):
                    for j2 in range(-4, 5):
                        y2 = i2 * r1[1] + j2 * r2[1]
                        if y2 > 1e-7 * scale and (cand is None or y2 < cand[1] - 1e-9 or
                                                  (abs(y2 - cand[1]) < 1e-9 and abs(i2 * r1[0] + j2 * r2[0]) < abs(cand[0]))):
                            cand = (i2 * r1[0] + j2 * r2[0], y2)
                mot = [(((c * o[0] - s_ * o[1]), (s_ * o[0] + c * o[1])), shn) for o, shn in motif]
                shp = {kk: rot(v, t) for kk, v in shapes.items()}
                return t, (x, 0.0), cand, mot, shp
    return 0.0, a1, a2, motif, shapes


def _place(shapes, a1, a2, motif, shift, h, w, D, box, cx, cy, ang, g, whole, wrap, rect_dom):
    b = box
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    span = math.hypot(b[2] - b[0], b[3] - b[1]) / 2.0 + 2 * (h + w) + abs(a1[0]) + abs(a2[1])
    det = abs(a1[0] * a2[1] - a1[1] * a2[0])
    step = max(min(det / max(math.hypot(*a2), 1e-9), det / max(math.hypot(*a1), 1e-9)), 1e-6)
    nmax = int(math.ceil(span / step)) + 1
    out, seen = [], set()
    for j in range(-nmax, nmax + 1):
        for i in range(-nmax, nmax + 1):
            for (ox, oy), shn in motif:
                x = i * a1[0] + j * a2[0] + ox + shift[0]
                y = i * a1[1] + j * a2[1] + oy + shift[1]
                if abs(x) > span or abs(y) > span:
                    continue
                X = cx + ca * x - sa * y
                Y = cy + sa * x + ca * y
                if wrap is not None:
                    X = cx + ((X - cx + wrap / 2.0) % wrap) - wrap / 2.0
                    kk = (shn, round(X, 3), round(Y, 3))
                    if kk in seen:
                        continue
                    seen.add(kk)
                elif X < box[0] - 2 * h or X > box[2] + 2 * h:
                    continue
                if Y < box[1] - 2 * h or Y > box[3] + 2 * h:
                    continue
                fac = _gradient(X, Y, box, g) if wrap is None else _gradient(cx, Y, (cx - 1e9, box[1], cx + 1e9, box[3]), g)
                if fac * h < 0.4:
                    continue
                parts = [q * fac for q in shapes[shn]] if fac != 1.0 else shapes[shn]
                parts = rot(parts, ang)
                hole = _fit(parts, X, Y, D, box, whole, wrap, rect_dom)
                if hole is not None:
                    out.append(hole)
    return out


def _fit(parts, X, Y, D, box, whole, wrap, rect_dom):
    """Loch an der Stelle X, Y gegen die Flaeche pruefen -> dict oder None (clip=True: am Rand angeschnitten)"""
    lo, hi = extent(parts)
    if wrap is None:
        inside_box = X + lo[0] >= box[0] - 1e-9 and X + hi[0] <= box[2] + 1e-9 and Y + lo[1] >= box[1] - 1e-9 and \
            Y + hi[1] <= box[3] + 1e-9
        if whole:
            if not inside_box:
                return None
            cs = cs_of(parts)
            if not rect_dom:
                rest = cs.translate((X, Y)) - D
                if not rest.is_empty() and rest.area() > 1e-6:
                    return None
            return dict(c=(X, Y), parts=parts, cs=cs, clip=False)
        cs = cs_of(parts)
        if not inside_box or not rect_dom:
            cut = cs.translate((X, Y)) ^ D
            if cut.is_empty() or cut.area() < 0.05:
                return None
            clip = abs(cut.area() - cs.area()) > 1e-6
            return dict(c=(X, Y), parts=parts, cs=cut.translate((-X, -Y)), clip=clip)
        return dict(c=(X, Y), parts=parts, cs=cs, clip=False)
    if whole:
        if Y + lo[1] < box[1] - 1e-9 or Y + hi[1] > box[3] + 1e-9:
            return None
        return dict(c=(X, Y), parts=parts, cs=cs_of(parts), clip=False)
    if Y + hi[1] <= box[1] or Y + lo[1] >= box[3]:
        return None
    clip = Y + lo[1] < box[1] or Y + hi[1] > box[3]
    cs = cs_of(parts)
    if clip:
        import manifold3d as m
        strip = m.CrossSection.square((1e4, box[3] - box[1])).translate((-5e3, box[1] - Y))
        cs = cs ^ strip
        if cs.is_empty() or cs.area() < 0.05:
            return None
    return dict(c=(X, Y), parts=parts, cs=cs, clip=clip)


def _voronoi(h, w, D, s, box, wrap):
    """unregelmaessige Zellen: Saatpunkte = versetztes Gitter mit Zufallsversatz (fest je 'seed'), Zellen um w/2 nach innen"""
    import manifold3d as m
    from scipy.spatial import Voronoi
    p = h + w
    rng = np.random.default_rng(int(s.get('seed', 1)))
    x0, y0, x1, y1 = box
    whole = bool(s.get('whole', True))
    rect_dom = abs(D.area() - (x1 - x0) * (y1 - y0)) < 1e-6 * max(1.0, D.area())
    pad = 2 * p
    if wrap is not None:
        n = max(3, int(round(wrap / p)))
        px = wrap / n
        xs = (x0 + x1) / 2.0 - wrap / 2.0
    else:
        px = p
        n = int(math.ceil((x1 - x0 + 2 * pad) / px)) + 1
        xs = x0 - pad
    rows = int(math.ceil((y1 - y0 + 2 * pad) / (p * SQ3 / 2.0))) + 1
    pts = []
    for j in range(rows):
        for i in range(n):
            x = xs + i * px + (px / 2.0 if j % 2 else 0.0)
            y = y0 - pad + j * p * SQ3 / 2.0
            pts.append((x + rng.uniform(-0.34, 0.34) * px, y + rng.uniform(-0.34, 0.34) * p))
    P = np.asarray(pts)
    own = np.ones(len(P), dtype=bool)
    if wrap is not None:                                       # periodisch: Punkte links/rechts wiederholen
        P = np.vstack([P, P - [wrap, 0.0], P + [wrap, 0.0]])
        own = np.concatenate([own, np.zeros(2 * len(pts), dtype=bool)])
    vor = Voronoi(P)
    out = []
    for k, reg_i in enumerate(vor.point_region):
        if not own[k]:
            continue
        reg = vor.regions[reg_i]
        if not reg or -1 in reg:
            continue
        X, Y = float(P[k, 0]), float(P[k, 1])
        if wrap is not None:
            X = (x0 + x1) / 2.0 + ((X - (x0 + x1) / 2.0 + wrap / 2.0) % wrap) - wrap / 2.0
        if Y < y0 - p or Y > y1 + p or (wrap is None and (X < x0 - p or X > x1 + p)):
            continue
        cell = m.CrossSection([_ccw(vor.vertices[reg] - [float(P[k, 0]), float(P[k, 1])])], m.FillRule.NonZero)
        hole = cell.offset(-w / 2.0, m.JoinType.Round, 2.0, 24)
        if hole.is_empty() or hole.area() < 0.3:
            continue
        polys = hole.to_polygons()
        if not polys:
            continue
        part = _ccw(max(polys, key=lambda q: len(q)))
        res = _fit([part], X, Y, D, box, whole, wrap, rect_dom)
        if res is not None:
            out.append(res)
    return out


# ------------------------------------------------------------------ Vorschaubild (Mustertafel)
def thumb(key, w=104, h=70, bg=(46, 50, 58), fg=(232, 168, 48)):
    """kleines Bild des Musters (PIL): Wand in Honig, Loecher dunkel"""
    import manifold3d as m
    from PIL import Image, ImageDraw
    k = 3
    W, H = 30.0, 30.0 * h / w
    D = m.CrossSection.square((W, H)).translate((-W / 2, -H / 2))
    s = dict(angle=0.0, printfit=True, aspect=2.5, grad=0.0, whole=False, seed=3)
    try:
        holes = cells(key, 5.0, 1.4, D, s, up=True)
    except Exception:   # noqa
        holes = []
    im = Image.new('RGB', (w * k, h * k), fg)
    dr = ImageDraw.Draw(im)
    sc = w * k / W
    for hh in holes:
        X, Y = hh['c']
        for ring in hh['cs'].to_polygons():
            pts = [((x + X + W / 2) * sc, (H / 2 - (y + Y)) * sc) for x, y in ring]
            if len(pts) >= 3:
                dr.polygon(pts, fill=bg)
    return im.resize((w, h), Image.LANCZOS)
