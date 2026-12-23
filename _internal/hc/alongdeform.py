# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Gefaelle in der Laenge, abgesenkte Seiten und Zulaufen in der Laenge (seit 0.100.0; Vorbild: layerling "Gefaelle in der Laenge" /
"Zulaufen in der Laenge", dort lib/slopeAlong.ts - nachgelesen, eigener Code).

  Gefaelle   : die Oberseite laeuft von der vollen Hoehe an einem Ende zu einer niedrigeren am anderen - gerade oder gewoelbt.
               Jeder Punkt behaelt seinen Platz in X und Y; seine Hoehe ueber der Unterseite wird mit dem Anteil gestreckt, den
               die Oberkante an seiner Stelle hat. Ein rundes Dach behaelt so ueberall seinen Querschnitt, nur niedriger.
  Seiten     : die beiden laengeren Seiten sinken gleichmaessig ab, die Mitte behaelt die volle Hoehe (quer zur kuerzeren Richtung).
               Zusammen mit einem Gefaelle addieren sich die Absenkungen.
  Zulaufen   : von oben gesehen laufen die beiden langen Seiten gleichmaessig auf ein Ende zu (es bleibt in der Mitte); ab einer
               waehlbaren Stelle der Laenge, gerade, bauchig (Bootsbug) oder eingezogen.

Die Linie (Oberkante bzw. halbe Breite) ist eine quadratische Bezier-Kurve von (0, voll) nach (Laenge, Ende). Bei "Woelbung" 0 liegt
ihr Kontrollpunkt auf der Mitte der Sehne (gerade Linie); ein Wert ueber 0 schiebt ihn zur Ecke (Laenge, voll) - die Linie bleibt
erst oben und faellt spaet -, ein Wert unter 0 zur Ecke (0, Ende) - sie faellt sofort und laeuft flach aus. Die Kurve bleibt im
Rechteck ihrer Punkte: die Huelle des Koerpers aendert sich nicht.

Parameter einer Form (nur gesetzt, wenn eingestellt; Hoehen und Breiten als ANTEIL, damit sie beim Skalieren mitwachsen):
    params['slope']  = (Seite, Anteil der Hoehe am tiefen Ende 0..1, Woelbung -1..1, Beginn 'end' | 'middle' | 'arch')
    params['sdrop']  = (Anteil der Hoehe, um den die Seiten sinken 0..1, Woelbung -1..1)
    params['narrow'] = (Seite, Anteil der Breite am schmalen Ende 0..1, Beginn 0..0.95 der Laenge, Woelbung -1..1)
Seiten: 'back' hinten (+Y), 'front' vorn (-Y), 'left' links (-X), 'right' rechts (+X) - das TIEFE bzw. SCHMALE Ende.

Angewendet wird das auf die gerade Form in mm (hc.formdeform), vor Verjuengung/Verdrehung/Neigung und vor dem Biegen."""
import math

import numpy as np

KEYS = ('slope', 'sdrop', 'narrow')
SIDES = ('back', 'front', 'left', 'right')
SIDE_LABEL = {'back': 'Hinten', 'front': 'Vorne', 'left': 'Links', 'right': 'Rechts'}
FROMS = ('end', 'middle', 'arch')
FROM_LABEL = {'end': 'Einem Ende', 'middle': 'Mitte (symmetrisch)', 'arch': 'Gewölbt aus der Mitte'}
MIN_END = 0.2             # mm: so viel Hoehe bleibt am tiefen Ende mindestens - der Koerper bleibt ein Koerper
NARROW_MIN = 0.01         # mm: schmalste Breite (gezeichnet als Spitze, aber mit einer Flaeche)
START_MAX = 0.95
FINE = 24                 # Abschnitte, wenn schraege Flaechen sonst in langen Dreiecken knicken wuerden
MAX_SECTIONS = 96
SAG = 0.01                # mm: so genau folgt eine gewoelbte Linie der Kurve


def _f(v, lo, hi, dflt):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return dflt
    if v != v:
        return dflt
    return min(hi, max(lo, v))


# ---------------------------------------------------------------- Parameter
def slope_raw(p):
    """(Seite, Anteil am Ende, Woelbung, Beginn) - eingestellte Werte oder die neutralen."""
    v = p.get('slope') or ()
    side = v[0] if len(v) > 0 and v[0] in SIDES else 'back'
    frm = v[3] if len(v) > 3 and v[3] in FROMS else 'end'
    return (side, _f(v[1] if len(v) > 1 else 1.0, 0.0, 1.0, 1.0), _f(v[2] if len(v) > 2 else 0.0, -1.0, 1.0, 0.0), frm)


def sdrop_raw(p):
    v = p.get('sdrop') or ()
    return (_f(v[0] if len(v) > 0 else 0.0, 0.0, 1.0, 0.0), _f(v[1] if len(v) > 1 else 0.0, -1.0, 1.0, 0.0))


def narrow_raw(p):
    v = p.get('narrow') or ()
    side = v[0] if len(v) > 0 and v[0] in SIDES else 'back'
    return (side, _f(v[1] if len(v) > 1 else 1.0, 0.0, 1.0, 1.0), _f(v[2] if len(v) > 2 else 0.0, 0.0, START_MAX, 0.0),
            _f(v[3] if len(v) > 3 else 0.0, -1.0, 1.0, 0.0))


def slope_of(p):
    """Wirksames Gefaelle oder None."""
    if not p.get('slope'):
        return None
    s = slope_raw(p)
    return s if s[1] < 1.0 - 1e-9 else None


def sdrop_of(p):
    if not p.get('sdrop'):
        return None
    s = sdrop_raw(p)
    return s if s[0] > 1e-9 else None


def narrow_of(p):
    if not p.get('narrow'):
        return None
    s = narrow_raw(p)
    return s if s[1] < 1.0 - 1e-9 else None


def has(p):
    """Hat die Form ein Gefaelle, abgesenkte Seiten oder laeuft sie zu?"""
    return slope_of(p) is not None or sdrop_of(p) is not None or narrow_of(p) is not None


def set_params(o, slope=None, sdrop=None, narrow=None):
    """Werte setzen (None = unveraendert). Neutrale Werte bleiben stehen, solange Seite/Woelbung/Beginn vom Standard abweichen
    (damit das Feld sie nicht vergisst), sonst wird der Parameter entfernt."""
    p = o.params
    if slope is not None:
        s = slope_raw({'slope': tuple(slope)})
        if s == ('back', 1.0, 0.0, 'end'):
            p.pop('slope', None)
        else:
            p['slope'] = s
    if sdrop is not None:
        s = sdrop_raw({'sdrop': tuple(sdrop)})
        if s == (0.0, 0.0):
            p.pop('sdrop', None)
        else:
            p['sdrop'] = s
    if narrow is not None:
        s = narrow_raw({'narrow': tuple(narrow)})
        if s == ('back', 1.0, 0.0, 0.0):
            p.pop('narrow', None)
        else:
            p['narrow'] = s
    o.touch()


def along_x(side):
    """Laeuft die Linie entlang X (links/rechts) statt entlang Y?"""
    return side in ('left', 'right')


def end_mm(frac, full, least):
    """Mass am Ende in mm aus dem Anteil - mindestens `least` (bzw. das volle Mass, wenn das kleiner ist)."""
    return min(full, max(min(least, full), frac * full))


def slope_run(side, frm, size):
    """Strecke (mm), ueber die das Gefaelle laeuft: die ganze Laenge, von der Mitte aus die halbe."""
    L = float(size[0] if along_x(side) else size[1])
    return L / 2.0 if frm == 'middle' else L


def slope_angle(p, size):
    """Gefaelle in Grad (Hoehenunterschied ueber die Strecke)."""
    side, e, _c, frm = slope_raw(p)
    H = float(size[2])
    return math.degrees(math.atan2(H - end_mm(e, H, MIN_END), max(1e-6, slope_run(side, frm, size))))


def end_for_angle(angle, side, frm, size):
    """Anteil der Hoehe am tiefen Ende fuer ein Gefaelle in Grad."""
    H = max(1e-9, float(size[2]))
    drop = math.tan(math.radians(min(89.9, max(0.0, float(angle))))) * slope_run(side, frm, size)
    return end_mm(max(0.0, H - drop) / H, H, MIN_END) / H


def sdrop_across_x(size):
    """Die abgesenkten Seiten liegen quer zur kuerzeren Richtung: quer zu X, wenn die Form in X schmaler ist als in Y."""
    return float(size[0]) < float(size[1])


# ---------------------------------------------------------------- Linie
class Line:
    """Quadratische Bezier-Linie von (0, keep) nach (length, end) mit Kontrollpunkt (cs, cy)."""

    def __init__(self, length, keep, end, curve, arch=False):
        self.length = max(1e-9, float(length))
        self.keep, self.end = float(keep), float(end)
        c = min(1.0, max(-1.0, float(curve)))
        ms, my = self.length / 2.0, (self.keep + self.end) / 2.0
        if arch:                                          # gleichmaessig um die Mitte gebogen: Kontrollpunkt nur hoch oder runter
            self.cs, self.cy = ms, my + c * (self.keep - self.end) / 2.0
        else:
            ks, ky = (self.length, self.keep) if c >= 0 else (0.0, self.end)
            self.cs, self.cy = ms + (ks - ms) * abs(c), my + (ky - my) * abs(c)

    def straight(self):
        return abs(self.cs - self.length / 2.0) < 1e-9 and abs(self.cy - (self.keep + self.end) / 2.0) < 1e-9

    def at(self, s):
        """Wert der Linie bei der Strecke s (Zahl oder Feld) ab dem vollen Ende."""
        s = np.clip(np.asarray(s, dtype=np.float64), 0.0, self.length)
        a, b = self.length - 2.0 * self.cs, 2.0 * self.cs
        if abs(a) < 1e-9 * self.length:
            t = s / b if b > 1e-12 else s / self.length
        else:
            disc = np.sqrt(np.maximum(0.0, b * b + 4.0 * a * s))
            t = (-b + disc) / (2.0 * a)
            bad = ~((t >= -1e-9) & (t <= 1.0 + 1e-9))
            t = np.where(bad, (-b - disc) / (2.0 * a), t)
        t = np.clip(t, 0.0, 1.0)
        return (1.0 - t) ** 2 * self.keep + 2.0 * (1.0 - t) * t * self.cy + t * t * self.end

    def levels(self, fine, start=0.0):
        """Strecken (ab dem vollen Ende), an denen geschnitten wird: dicht, wo die Linie stark kruemmt (nach dem Parameter der
        Kurve verteilt); eine gerade Linie braucht nur dann Abschnitte, wenn schraege Flaechen sonst knicken wuerden (fine)."""
        n = (FINE if fine else 1) if self.straight() else max(FINE if fine else 8, min(MAX_SECTIONS, int(math.ceil(math.sqrt(abs(self.keep - self.end) / SAG)))))
        out = []
        for k in range(1, n):
            t = k / float(n)
            out.append(start + 2.0 * (1.0 - t) * t * self.cs + t * t * self.length)
        return out


# ---------------------------------------------------------------- Netz
def _flat(q, eps=1e-7):
    """Liegt das Vieleck in einer Ebene quer zu einer Achse? -> Achse (0, 1, 2) oder None"""
    for ax in (0, 1, 2):
        v0 = q[0][ax]
        if all(abs(v[ax] - v0) < eps for v in q):
            return ax
    return None


def _upright(q, eps=1e-7):
    """Steht das Vieleck senkrecht (Normale ohne Z-Anteil)?"""
    n = [0.0, 0.0, 0.0]
    for i in range(len(q)):
        a, b = q[i], q[(i + 1) % len(q)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    ln = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
    return ln < 1e-12 or abs(n[2]) < eps * ln + 1e-9 * ln


def apply(polys, p, tags=None, cut=True):
    """Vielecke (Listen von 3-Tupeln in mm, konvex) mit Gefaelle / abgesenkten Seiten / Zulaufen aus den Parametern p verformen.
    Erst wird geschnitten, wo eine Linie knickt oder sich woelbt, dann jeder Punkt aus seiner URSPRUENGLICHEN Lage verformt.
    tags: je Vieleck ein Wert, der mitgefuehrt wird (Farbe). cut=False: nicht schneiden (sehr feine Netze).
    -> Vielecke (und tags, wenn uebergeben)"""
    from . import formdeform as fd
    sl, sd, na = slope_of(p), sdrop_of(p), narrow_of(p)
    if not polys or (sl is None and sd is None and na is None):
        return polys if tags is None else (polys, tags)
    V = np.asarray([v for q in polys for v in q], dtype=np.float64)
    mn, mx = V.min(0), V.max(0)
    ext = np.maximum(mx - mn, 1e-9)
    cen = (mn + mx) / 2.0
    H = float(ext[2])

    def coord(side, s, length):                           # Strecke ab dem vollen Ende -> Koordinate auf der Achse
        f = s / max(1e-9, length)
        if side == 'back':
            return mn[1] + f * ext[1]
        if side == 'front':
            return mx[1] - f * ext[1]
        if side == 'left':
            return mx[0] - f * ext[0]
        return mn[0] + f * ext[0]

    def dist(side, P):                                    # Koordinaten -> Strecke ab dem vollen Ende
        if side == 'back':
            return P[:, 1] - mn[1]
        if side == 'front':
            return mx[1] - P[:, 1]
        if side == 'left':
            return mx[0] - P[:, 0]
        return P[:, 0] - mn[0]

    flat = [_flat(q) for q in polys]
    # schraege Flaechen werden zu Regelflaechen: kurze Abschnitte, damit lange Dreiecke nicht knicken
    fine_h = any(f is None and not _upright(q) for f, q in zip(flat, polys))      # fuer die Hoehe (Gefaelle, Seiten)
    fine_w = any(f is None for f in flat)                                       # fuer die Breite (Zulaufen)
    cuts = {0: [], 1: []}
    sline = dline = nline = None
    if sl is not None:
        side, e, curve, frm = sl
        sax = 0 if along_x(side) else 1
        L = float(ext[sax])
        low = end_mm(e, H, MIN_END)
        if frm == 'middle':
            sline = Line(L / 2.0, H, low, curve)
            cuts[sax].append(float(cen[sax]))
            for s in sline.levels(fine_h):
                cuts[sax] += [float(cen[sax] - s), float(cen[sax] + s)]
        else:
            sline = Line(L, H, low, curve, arch=(frm == 'arch'))
            cuts[sax] += [float(coord(side, s, L)) for s in sline.levels(fine_h)]
    if sd is not None:
        dax = 0 if sdrop_across_x(ext) else 1
        drop = min(max(0.0, H - min(MIN_END, H)), sd[0] * H)
        dline = Line(float(ext[dax]) / 2.0, H, H - drop, sd[1])
        cuts[dax].append(float(cen[dax]))
        for s in dline.levels(fine_h):
            cuts[dax] += [float(cen[dax] - s), float(cen[dax] + s)]
    if na is not None:
        nside, ne, nstart, ncurve = na
        nax = 0 if along_x(nside) else 1
        total = float(ext[nax])
        W = float(ext[1 - nax])
        start = total * nstart
        nline = Line(total - start, W / 2.0, end_mm(ne, W, NARROW_MIN) / 2.0, ncurve)
        if start > 1e-9:
            cuts[nax].append(float(coord(nside, start, total)))
        cuts[nax] += [float(coord(nside, s, total)) for s in nline.levels(fine_w, start)]
    if cut:
        for ax in (0, 1):
            lv = sorted(v for v in cuts[ax] if mn[ax] + 1e-6 < v < mx[ax] - 1e-6)
            lv = [v for i, v in enumerate(lv) if i == 0 or v - lv[i - 1] > 1e-6]
            if lv:
                if tags is None:
                    polys = fd.slice_polys(polys, lv, ax=ax)
                else:
                    polys, tags = fd.slice_polys(polys, lv, ax=ax, tags=tags)
        V = np.asarray([v for q in polys for v in q], dtype=np.float64)
    X, Y, Z = V[:, 0].copy(), V[:, 1].copy(), V[:, 2].copy()
    top = None
    if sline is not None:
        s = np.abs(V[:, sax] - cen[sax]) if sl[3] == 'middle' else dist(sl[0], V)
        top = sline.at(s)
    if dline is not None:
        dtop = dline.at(np.abs(V[:, dax] - cen[dax]))
        top = dtop if top is None else top + dtop - H     # Gefaelle und Seiten: die Absenkungen addieren sich
    if top is not None:
        top = np.maximum(min(MIN_END, H), top)
        Z = mn[2] + (V[:, 2] - mn[2]) * (top / max(1e-9, H))
    if nline is not None:
        s = dist(na[0], V)
        half = np.where(s <= start, nline.keep, nline.at(s - start))
        f = half / max(1e-9, nline.keep)
        if nax == 0:
            Y = cen[1] + (V[:, 1] - cen[1]) * f
        else:
            X = cen[0] + (V[:, 0] - cen[0]) * f
    out, i = [], 0
    xs, ys, zs = X.tolist(), Y.tolist(), Z.tolist()
    for q in polys:
        n = len(q)
        out.append([(xs[i + k], ys[i + k], zs[i + k]) for k in range(n)])
        i += n
    return out if tags is None else (out, tags)


# ---------------------------------------------------------------- Griffe (Punkte am tiefen / schmalen Ende)
def slope_handle(p, size):
    """Punkt oben am tiefen Ende, in mm im System der Form (Mitte = Ursprung): dort laesst sich die Hoehe am Ende ziehen."""
    side, e, _c, _f2 = slope_raw(p)
    hx, hy, H = float(size[0]) / 2.0, float(size[1]) / 2.0, float(size[2])
    z = -H / 2.0 + end_mm(e, H, MIN_END)
    return {'back': (0.0, hy, z), 'front': (0.0, -hy, z), 'left': (-hx, 0.0, z), 'right': (hx, 0.0, z)}[side]


def narrow_handle(p, size):
    """Punkt an der Seite des schmalen Endes (unten), in mm im System der Form: dort laesst sich die Breite am Ende ziehen.
    -> (Punkt, Achse quer zum Zulaufen 0 | 1)"""
    side, e, _s, _c = narrow_raw(p)
    hx, hy, H = float(size[0]) / 2.0, float(size[1]) / 2.0, float(size[2])
    if along_x(side):
        w = end_mm(e, 2.0 * hy, NARROW_MIN) / 2.0
        return ((-hx if side == 'left' else hx), w, -H / 2.0), 1
    w = end_mm(e, 2.0 * hx, NARROW_MIN) / 2.0
    return (w, (hy if side == 'back' else -hy), -H / 2.0), 0
