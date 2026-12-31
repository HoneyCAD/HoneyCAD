# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Gebogene und verdrehte Formen (parametrisch): Mittellinie, Netz und Huelle. Gilt fuer Roehre ('tube'), Zylinder inkl. Sechskant/Dreieck
('cylinder') und Quader ('box'); die Art steht in params['_k'].

Die Form bleibt, was sie ist (kind unveraendert); Biegungen/Verdrehungen sind Parameter:
    params['d0']    = (dx, dy, H)  Masse der geraden Roehre (mm)
    params['bends'] = ((h, bx, by), ...)  Biegungen: h = Hoehe des Ankers in der geraden Roehre (mm); (bx, by) = Drehvektor in
                      Grad um die lokalen Achsen x/y des Rahmens am Anker (Betrag = Biegewinkel, Richtung = Biegeebene)
    params['twists'] = ((h, grad, laenge), ...)  Verdrehungen: ab der Hoehe h wird der Querschnitt auf der Zonenlaenge (mm)
                      weich um bis zu `grad` Grad um die Roehrenachse gedreht. Standard: nur lokal (Beule: 0 > grad > 0, der Rest
                      bleibt unberuehrt); params['twist_end'] = True: das Ende dreht mit (Smoothstep, darueber bleibt alles gedreht)
    params['bend_r'] = Biegeradius als Vielfaches des mittleren Aussen-Durchmessers
    params['sides'], params['inner']  wie bei der geraden Roehre (bleiben jederzeit aenderbar)
Oberhalb eines Ankers wird die Roehre um einen Drehpunkt neben der Roehre gebogen (Kreisbogenstueck mit unveraendertem
Innen- und Aussenradius); alles darunter bleibt unberuehrt. Mehrere Anker nacheinander sind moeglich."""
import math

BEND_MAX = 360.0
TWIST_MAX = 720.0
_CACHE = {}
_CACHE_MAX = 4000

IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def rodrigues(a, ang):
    c, s = math.cos(ang), math.sin(ang)
    x, y, z = a
    C = 1 - c
    return ((c + x * x * C, x * y * C - z * s, x * z * C + y * s),
            (y * x * C + z * s, c + y * y * C, y * z * C - x * s),
            (z * x * C - y * s, z * y * C + x * s, c + z * z * C))


def mv(M, v):
    return (M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
            M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
            M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2])


def mm(A, B):
    return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def col(F, j):
    return (F[0][j], F[1][j], F[2][j])


def profile(p):
    """Querschnitt (in mm, um die Achse zentriert) als (aussen, innen oder None). Art aus p['_k']: 'tube' (hohl), 'cylinder' (n-Eck/Kreis, massiv
    oder hohl), 'box' (Rechteck). Die n-Ecke sind wie bei den geraden Formen auf die Begrenzungsbox (dx, dy) normiert - Sechskant und
    Dreieck stimmen also mit der geraden Form genau ueberein. Die Roehre behaelt ihr bisheriges Profil (regelmaessiges n-Eck)."""
    kind = p.get('_k', 'tube')
    dx, dy, _h = p['d0']
    if kind == 'box':
        rect = [(dx / 2.0, dy / 2.0), (-dx / 2.0, dy / 2.0), (-dx / 2.0, -dy / 2.0), (dx / 2.0, -dy / 2.0)]
        k = float(p.get('inner', 0.0))
        if k > 0:                                           # hohler Quader (Wanddicke)
            k = max(0.001, min(0.95, k))
            return rect, [(x * k, y * k) for x, y in rect]
        return rect, None
    n = max(3, int(p.get('sides', 32)))
    raw = [(0.5 * math.cos(2 * math.pi * i / n), 0.5 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    if kind == 'tube':                                   # Roehre: Ellipse mit n Ecken (Verhalten wie bisher, regelmaessiges n-Eck)
        outer = [(2 * x * dx / 2.0, 2 * y * dy / 2.0) for x, y in raw]
        k = max(0.001, min(0.95, float(p.get('inner', 0.6))))
        return outer, [(x * k, y * k) for x, y in outer]
    xs = [q[0] for q in raw]
    ys = [q[1] for q in raw]
    cx, cy = (max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0
    wx, wy = max(1e-9, max(xs) - min(xs)), max(1e-9, max(ys) - min(ys))

    def fit(pts):
        return [((x - cx) / wx * dx, (y - cy) / wy * dy) for x, y in pts]
    outer = fit(raw)
    hollow = kind == 'tube' or (kind == 'cylinder' and float(p.get('inner', 0.0)) > 0)
    if not hollow:
        return outer, None
    k = max(0.001, min(0.95, float(p.get('inner', 0.6))))
    return outer, fit([(x * k, y * k) for x, y in raw])


def bend_radius(p, n_local=None):
    """Biegeradius (Achse -> Drehpunkt) in mm; mindestens knapp ueber dem Querschnitt in Biegerichtung, sonst durchdringt sich die
    Innenseite."""
    dx, dy, _h = p['d0']
    rb = float(p.get('bend_r', 1.0)) * (dx + dy) / 2.0
    outer, _inner = profile(p)
    if n_local is not None:
        rmin = max(x * n_local[0] + y * n_local[1] for x, y in outer) * 1.05      # Stuetzfunktion des Querschnitts
    else:
        rmin = max(math.hypot(x, y) for x, y in outer) * 1.05
    return max(rb, rmin, 1e-3)


def twists(p):
    return tuple(sorted((float(h), float(d), max(0.5, float(l))) for (h, d, l) in (p.get('twists') or ())))


def spin(p, h, tw=None):
    """Gesamtverdrehung (Bogenmass) des Querschnitts in der Hoehe h der geraden Roehre."""
    s = 0.0
    end = bool(p.get('twist_end'))
    for hi, d, l in (tw if tw is not None else twists(p)):
        t = (h - hi) / l
        if t <= 0.0:
            continue
        if end:
            t = min(1.0, t)
            s += math.radians(d) * (3 * t * t - 2 * t * t * t)
        elif t < 1.0:
            s += math.radians(d) * math.sin(math.pi * t) ** 2          # lokale Verdrehung: hin und wieder zurueck
    return s


def rz(F, a):
    """Rahmen F um seine eigene z-Achse (Roehrenachse) drehen."""
    if abs(a) < 1e-12:
        return F
    c, s = math.cos(a), math.sin(a)
    X, Y, Z = col(F, 0), col(F, 1), col(F, 2)
    X2 = tuple(c * X[i] + s * Y[i] for i in range(3))
    Y2 = tuple(-s * X[i] + c * Y[i] for i in range(3))
    return tuple((X2[i], Y2[i], Z[i]) for i in range(3))


def line_frame(p, seg, h):
    """(Punkt, Rahmen) in der Hoehe h innerhalb eines 'line'-Abschnitts (Rahmen inkl. Verdrehung)."""
    _, h0, h1, P0, P1, F, Fb, ref = seg
    t = col(Fb, 2)
    P = tuple(P0[i] + t[i] * (h - h0) for i in range(3))
    return P, rz(Fb, spin(p, h) - ref)


def path(p):
    """Mittellinie im lokalen mm-System (Ursprung = Mitte der Grundflaeche, +Z = Roehrenachse). Abschnitte:
       ('line', h0, h1, P0, P1, F)   gerader Teil; h = Hoehe in der geraden Roehre; F = Rahmen (Spalten x, y, z)
       ('arc', h, P0, P1, F0, F1, C, axis, theta, rb)  Biegung am Anker h (theta im Bogenmass)"""
    H = p['d0'][2]
    bends = sorted(p.get('bends') or (), key=lambda b: b[0])
    Fb, ref, P, h = IDENT, 0.0, (0.0, 0.0, 0.0), 0.0
    tw = twists(p)
    out = []
    for (hb, bx, by) in bends:
        hb = max(h, min(H, float(hb)))
        mag = math.hypot(bx, by)
        if mag < 1e-6:
            continue
        mag = min(mag, BEND_MAX)
        if hb > h + 1e-9:
            t = col(Fb, 2)
            P1 = tuple(P[i] + t[i] * (hb - h) for i in range(3))
            out.append(('line', h, hb, P, P1, rz(Fb, spin(p, h, tw) - ref), Fb, ref))
            P, h = P1, hb
        F = rz(Fb, spin(p, h, tw) - ref)                  # Rahmen am Anker (inkl. Verdrehung)
        th = math.radians(mag)
        sx, sy = bx / math.hypot(bx, by), by / math.hypot(bx, by)
        ex, ey, t = col(F, 0), col(F, 1), col(F, 2)
        axis = tuple(sx * ex[i] + sy * ey[i] for i in range(3))
        n = cross(axis, t)
        nloc = (sum(n[i] * ex[i] for i in range(3)), sum(n[i] * ey[i] for i in range(3)))
        rb = bend_radius(p, nloc)
        C = tuple(P[i] + rb * n[i] for i in range(3))
        R = rodrigues(axis, th)
        d = mv(R, tuple(P[k] - C[k] for k in range(3)))
        P1 = tuple(C[i] + d[i] for i in range(3))
        F1 = mm(R, F)
        out.append(('arc', hb, P, P1, F, F1, C, axis, th, rb))
        P, Fb, ref = P1, F1, spin(p, h, tw)
    if H > h + 1e-9:
        t = col(Fb, 2)
        P1 = tuple(P[i] + t[i] * (H - h) for i in range(3))
        out.append(('line', h, H, P, P1, rz(Fb, spin(p, h, tw) - ref), Fb, ref))
    return out


def _breaks(p, h0, h1):
    """Hoehen zwischen h0 und h1, an denen wegen einer Verdrehung zusaetzliche Ringe noetig sind (alle ~5 Grad Drehung)."""
    out = set()
    for hi, d, l in twists(p):
        if hi + l <= h0 + 1e-9 or hi >= h1 - 1e-9:
            continue
        m = max(2, int(math.ceil(abs(d) * (1.5 if p.get('twist_end') else 3.2) / 5.0)))
        for k in range(0, m + 1):
            hh = hi + l * k / m
            if h0 + 1e-6 < hh < h1 - 1e-6:
                out.add(round(hh, 6))
    return sorted(out)


def polys_mm(p):
    """Netz der gebogenen/verdrehten Form in mm (lokales System): Roehre (hohl), Zylinder/Sechskant/Dreieck (massiv oder hohl), Quader."""
    outer, inner = profile(p)
    n = len(outer)
    dx, dy, H = p['d0']
    # Verdrehen/Biegen um den Schwerpunkt des Querschnitts (ungerade n-Ecke wie das Dreieck liegen nicht mittig in ihrer Box -
    # sonst wandert die Form beim Verdrehen seitlich); die Grundflaeche bleibt danach unveraendert an ihrem Platz
    cx_, cy_ = _centroid(outer)
    if abs(cx_) > 1e-9 or abs(cy_) > 1e-9:
        outer = [(x - cx_, y - cy_) for x, y in outer]
        inner = [(x - cx_, y - cy_) for x, y in inner] if inner else inner

    def place(P, F, pts):
        return [(P[0] + F[0][0] * x + F[0][1] * y, P[1] + F[1][0] * x + F[1][1] * y, P[2] + F[2][0] * x + F[2][1] * y)
                for (x, y) in pts]

    rings = []

    def add(P, F):
        o = place(P, F, outer)
        if rings and max(abs(rings[-1][0][0][i] - o[0][i]) for i in range(3)) < 1e-9:
            return
        rings.append((o, place(P, F, inner) if inner else None))

    add((0.0, 0.0, 0.0), IDENT)
    for seg in path(p):
        if seg[0] == 'line':
            _, h0, h1, P0, P1, F0, Fb, ref = seg
            t = col(Fb, 2)
            for hh in _breaks(p, h0, h1):                   # Zwischenringe in den Verdrehzonen
                add(tuple(P0[i] + t[i] * (hh - h0) for i in range(3)), rz(Fb, spin(p, hh) - ref))
            add(P1, rz(Fb, spin(p, h1) - ref))
        else:
            _, hb, P0, P1, Fa, Fb, C, axis, th, rb = seg
            K = max(2, min(90, int(math.ceil(math.degrees(th) / 6.0))))
            for k in range(1, K + 1):
                R = rodrigues(axis, th * k / K)
                d = mv(R, tuple(P0[j] - C[j] for j in range(3)))
                add(tuple(C[i] + d[i] for i in range(3)), mm(R, Fa))
    polys = []
    if inner:
        for i in range(n):
            j = (i + 1) % n
            polys.append([rings[0][1][i], rings[0][1][j], rings[0][0][j], rings[0][0][i]])
            polys.append([rings[-1][0][i], rings[-1][0][j], rings[-1][1][j], rings[-1][1][i]])
    else:
        polys.append(rings[0][0][::-1])
        polys.append(rings[-1][0])
    for i in range(n):
        j = (i + 1) % n
        for (Ao, Ai), (Bo, Bi) in zip(rings[:-1], rings[1:]):
            polys.append([Ao[i], Ao[j], Bo[j], Bo[i]])
            if inner:
                polys.append([Bi[i], Bi[j], Ai[j], Ai[i]])
    if abs(cx_) > 1e-9 or abs(cy_) > 1e-9:
        polys = [[(q[0] + cx_, q[1] + cy_, q[2]) for q in poly] for poly in polys]
    return polys


def _centroid(pts):
    """Flaechenschwerpunkt eines einfachen Polygons [(x, y), ...]."""
    a = cx = cy = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        w = x0 * y1 - x1 * y0
        a += w
        cx += (x0 + x1) * w
        cy += (y0 + y1) * w
    if abs(a) < 1e-12:
        return 0.0, 0.0
    return cx / (3.0 * a), cy / (3.0 * a)


def _key(p):
    return (p.get('_k', 'tube'), p.get('sides'), p.get('inner'), p.get('d0'), p.get('bends'), p.get('bend_r'), p.get('twists'),
            p.get('twist_end'))


def bbox(p):
    """(min, max) der gebogenen Roehre im lokalen mm-System."""
    k = _key(p)
    r = _CACHE.get(k)
    if r is None:
        mn = [1e18] * 3
        mx = [-1e18] * 3
        for poly in polys_mm(p):
            for q in poly:
                for i in range(3):
                    if q[i] < mn[i]:
                        mn[i] = q[i]
                    if q[i] > mx[i]:
                        mx[i] = q[i]
        r = (tuple(mn), tuple(mx))
        while len(_CACHE) >= _CACHE_MAX:                 # der aelteste weicht (0.191.0; vorher alle)
            _CACHE.pop(next(iter(_CACHE)), None)
        _CACHE[k] = r
    return r


def is_bent(params):
    return bool(params.get('bends') or params.get('twists')) and bool(params.get('d0'))


# ---------------------------------------------------------------- Groesse aendern (Griffe, Felder) - seit 0.116.6
# Nutzer 0.116.6: "wenn ich das objekt nun in irgend einer richtung vergroessern moechte, springt und spinnt das objekt voellig ...
# es sollte sich sauber vergroessern lassen". Bis 0.116.5 wurde jede Groessenaenderung gleichmaessig mit der am staerksten
# geaenderten Achse umgesetzt - beim Ziehen an EINER Seite wuchs alles, und von Mausschritt zu Mausschritt schaukelte es sich auf.
# Jetzt waechst nur die gezogene Richtung: die Mittellinie wird gestreckt, Querschnitt, Biegeradius und Kantenabrundung bleiben sauber.
FIT_TOL = 1e-6           # so genau (mm) trifft die Huelle die verlangten Masse
FIT_MIN, FIT_MAX = 1e-3, 1e4


def extents(p):
    """Ausdehnung (dx, dy, dz) der gebogenen Form im lokalen System (mm)."""
    mn, mx = bbox(p)
    return [mx[i] - mn[i] for i in range(3)]


def _frame_end(q):
    """Rahmen (inkl. Verdrehung) am oberen Ende der Mittellinie von q - dort sitzt der naechste Anker (wie in path)."""
    segs = path(q)
    if not segs:
        return rz(IDENT, spin(q, float(q['d0'][2])))
    s = segs[-1]
    if s[0] == 'line':
        return rz(s[6], spin(q, s[2]) - s[7])
    return s[5]


def spine_ext(p):
    """Ausdehnung der Mittellinie (ohne Querschnitt) entlang der lokalen Achsen."""
    pts = [(0.0, 0.0, 0.0)]
    for sg in path(p):
        if sg[0] == 'line':
            pts.append(sg[4])
            continue
        _, _hb, P0, _P1, _Fa, _Fb, C, axis, th, _rb = sg
        K = max(2, min(90, int(math.ceil(math.degrees(th) / 6.0))))
        for k in range(1, K + 1):
            d = mv(rodrigues(axis, th * k / K), tuple(P0[j] - C[j] for j in range(3)))
            pts.append(tuple(C[i] + d[i] for i in range(3)))
    return [max(q[i] for q in pts) - min(q[i] for q in pts) for i in range(3)]


def scaled(p, k):
    """Alles im selben Verhaeltnis k (Umschalt-Ziehen, Prozentfeld): gerade Masse, Anker, Verdrehzonen; Winkel bleiben."""
    q = dict(p)
    q['d0'] = tuple(max(0.05, v * k) for v in p['d0'])
    if p.get('bends'):
        q['bends'] = tuple((h * k, bx, by) for (h, bx, by) in p['bends'])
    if p.get('twists'):
        q['twists'] = tuple((h * k, d, l * k) for (h, d, l) in p['twists'])
    return q


def stretch(p, s, c=(1.0, 1.0)):
    """Biegeparameter einer Form, die aussieht wie entlang der lokalen Achsen um s = (sx, sy, sz) gestreckt - aber ohne Verzerrung:
    gestreckt wird die Mittellinie (Laenge und Richtung jedes geraden Stuecks genau wie bei einer Streckung, die Biegungen folgen den
    neuen Richtungen), der Querschnitt (Breite/Tiefe der geraden Form) nur um c = (cx, cy). Biegeradius, Wand und Kantenabrundung
    bleiben so sauber wie vorher. Biegungen ab 179 Grad (Schleifen) behalten ihren Winkel."""
    S = [float(v) for v in s]
    H = float(p['d0'][2])
    segs = path(p)

    def fac(t):
        return math.sqrt(sum((S[i] * t[i]) ** 2 for i in range(3)))

    lines = [(sg[1], sg[2], fac(col(sg[6], 2))) for sg in segs if sg[0] == 'line']
    f_end = lines[-1][2] if lines else 1.0

    def hmap(h):
        """Hoehe h in der alten geraden Form -> Hoehe in der neuen."""
        out = 0.0
        for h0, h1, f in lines:
            if h <= h0:
                break
            out += (min(h, h1) - h0) * f
        if h > H:
            out += (h - H) * f_end
        return out

    dx, dy, _h = p['d0']
    c = [1.0 if abs(float(v) - 1.0) < 1e-12 else float(v) for v in c]      # Rechenrauschen nicht in die Masse (20 bleibt 20)
    q = dict(p)
    q['d0'] = (max(0.05, dx * c[0]), max(0.05, dy * c[1]), max(0.05, hmap(H)))
    if abs(q['d0'][0] + q['d0'][1] - dx - dy) > 1e-12:
        # Querschnitt breiter/schmaler: der Biegeradius (Vielfaches des mittleren Durchmessers) bleibt in mm gleich - sonst wuerde
        # ein hoeher gezogener Flachstab auch rund um die Biegung groesser und die Schenkel muessten kuerzer werden
        q['bend_r'] = float(p.get('bend_r', 1.0)) * (dx + dy) / (q['d0'][0] + q['d0'][1])
    if p.get('twists'):
        q['twists'] = tuple((hmap(h), d, max(0.5, hmap(h + l) - hmap(h))) for (h, d, l) in p['twists'])
    if not p.get('bends'):
        return q
    old = [b for b in sorted(p['bends'], key=lambda b: b[0]) if math.hypot(b[1], b[2]) >= 1e-6]     # wie path()
    arcs = [sg for sg in segs if sg[0] == 'arc']
    nb = []
    for b, arc in zip(old, arcs):
        hn = hmap(arc[1])
        if math.degrees(arc[8]) >= 179.0:
            nb.append((hn, float(b[1]), float(b[2])))
            continue
        part = dict(q)
        part['bends'] = tuple(nb)
        part['d0'] = (q['d0'][0], q['d0'][1], hn)
        F = _frame_end(part)
        a = col(F, 2)                                       # Richtung der NEUEN Form am Anker
        to = col(arc[5], 2)                                 # Richtung nach der alten Biegung ...
        bt = [S[i] * to[i] for i in range(3)]               # ... gestreckt
        n = math.sqrt(sum(v * v for v in bt))
        bt = [v / n for v in bt]
        ax = cross(a, bt)
        sn = math.sqrt(sum(v * v for v in ax))
        if sn < 1e-12:
            nb.append((hn, float(b[1]), float(b[2])))
            continue
        ang = math.degrees(math.atan2(sn, sum(a[i] * bt[i] for i in range(3))))
        ax = [v / sn for v in ax]
        ex, ey = col(F, 0), col(F, 1)
        nb.append((hn, ang * sum(ax[i] * ex[i] for i in range(3)), ang * sum(ax[i] * ey[i] for i in range(3))))
    q['bends'] = tuple(nb)
    return q


def fit(p, target):
    """Biegeparameter, deren Huelle die Masse target = (dx, dy, dz) hat (lokal, mm). Gleiches Verhaeltnis auf allen Achsen: alles
    skaliert (scaled). Sonst gestreckt (stretch): je Achse der Streckfaktor der Mittellinie - hat die Mittellinie entlang einer Achse
    keine Ausdehnung (eben gebogen, gerade verdreht), aendert sich dort Breite/Tiefe des Querschnitts. Die Faktoren sucht ein
    Newton-Verfahren, bis alle drei Masse stimmen. Die GEAENDERTEN Masse haben Vorrang: sind die Achsen fest gekoppelt (gerader
    Quader um 90 Grad verdreht: Breite = Tiefe = Diagonale), stimmt das gezogene Mass und das andere waechst mit."""
    import numpy as np
    tgt = [max(0.05, float(v)) for v in target]
    e0 = extents(p)
    chg = [abs(tgt[i] - e0[i]) > 1e-9 * max(1.0, e0[i]) for i in range(3)]
    if not any(chg):
        return p
    r = [tgt[i] / e0[i] if e0[i] > 1e-9 else 1.0 for i in range(3)]
    if max(r) - min(r) <= 1e-9 * max(r):
        return scaled(p, sum(r) / 3.0)
    se = spine_ext(p)
    eps = 1e-6 * max(1.0, float(p['d0'][2]))
    mode = ['sp' if (se[i] > eps or i == 2) else 'cs' for i in range(3)]
    W = np.asarray([1000.0 if chg[i] else 1.0 for i in range(3)])

    def build(x, md):
        s = [x[i] if md[i] in ('sp', 'both') else 1.0 for i in range(3)]
        cc = [x[i] if md[i] in ('cs', 'both') else 1.0 for i in range(2)]
        q = stretch(p, s, cc)
        return q, np.asarray([e - t for e, t in zip(extents(q), tgt)])

    def score(f):
        return float(np.max(W * np.abs(f)))

    def solve(md):
        x = [1.0, 1.0, 1.0]
        q, f = build(x, md)
        err = score(f)
        for _it in range(40):
            if float(np.max(np.abs(f))) <= FIT_TOL:
                break
            J = np.zeros((3, 3))
            for j in range(3):
                h = 1e-6 * x[j]
                xj = list(x)
                xj[j] += h
                J[:, j] = (build(xj, md)[1] - f) / h
            # gekoppelte Achsen (Zeilen fast gleich): kleine Singulaerwerte abschneiden, sonst wird der Schritt riesig
            step = np.linalg.lstsq(W[:, None] * J, -W * f, rcond=1e-7)[0]
            big = max(abs(float(step[i])) / (0.5 * x[i]) for i in range(3))
            if big > 1.0:                                   # hoechstens halbieren/um die Haelfte wachsen je Schritt, Richtung bleibt
                step = step / big
            lam, done = 1.0, False
            for _bt in range(12):
                xn = [min(FIT_MAX, max(FIT_MIN, x[i] + lam * float(step[i]))) for i in range(3)]
                qn, fn = build(xn, md)
                en = score(fn)
                if en < err:
                    x, q, f, err, done = xn, qn, fn, en, True
                    break
                lam *= 0.5
            if not done:
                break
        return err, q, f

    return solve(mode)[1]     # nicht erreichbar (kleiner, als die Biegung Platz braucht): so nah wie moeglich, dort bleibt es stehen
