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
_AB = {'back': (0, (0.0, 1.0, 0.0)), 'front': (1, (0.0, -1.0, 0.0)), 'left': (1, (-1.0, 0.0, 0.0)), 'right': (0, (1.0, 0.0, 0.0))}      # volles Ende (0 kleinste, 1 groesste Ecke), Richtung


class Formung:
    """Gefaelle, abgesenkte Seiten und Zulaufen aus den Parametern p fuer eine Form mit der Huelle mn bis mx (mm). Erst zerlegen (schneiden,
    wo eine Linie knickt oder sich woelbt), dann punkte: jeder Punkt aus seiner URSPRUENGLICHEN Lage"""

    def __init__(self, p, mn, mx):
        self.sl, self.sd, self.na = slope_of(p), sdrop_of(p), narrow_of(p)
        self.mn, self.mx = np.asarray(mn, dtype=np.float64), np.asarray(mx, dtype=np.float64)
        self.ext = np.maximum(self.mx - self.mn, 1e-9)
        self.cen = (self.mn + self.mx) / 2.0
        self.H = H = float(self.ext[2])
        self.sline = self.dline = self.nline = None
        if self.sl is not None:
            side, e, curve, frm = self.sl
            self.sax = 0 if along_x(side) else 1
            L, low = float(self.ext[self.sax]), end_mm(e, H, MIN_END)
            self.sline = Line(L / 2.0, H, low, curve) if frm == 'middle' else Line(L, H, low, curve, arch=(frm == 'arch'))
        if self.sd is not None:
            self.dax = 0 if sdrop_across_x(self.ext) else 1
            drop = min(max(0.0, H - min(MIN_END, H)), self.sd[0] * H)
            self.dline = Line(float(self.ext[self.dax]) / 2.0, H, H - drop, self.sd[1])
        if self.na is not None:
            nside, ne, nstart, ncurve = self.na
            self.nax = 0 if along_x(nside) else 1
            total, W = float(self.ext[self.nax]), float(self.ext[1 - self.nax])
            self.start = total * nstart
            self.nline = Line(total - self.start, W / 2.0, end_mm(ne, W, NARROW_MIN) / 2.0, ncurve)

    def _coord(self, side, s):
        """Strecke ab dem vollen Ende -> Koordinate auf der Achse"""
        ax = 0 if along_x(side) else 1
        f = s / max(1e-9, float(self.ext[ax]))
        return float(self.mx[ax] - f * self.ext[ax] if _AB[side][0] else self.mn[ax] + f * self.ext[ax])

    def _schraeg(self, V, F):
        """(gibt es schraege Flaechen ohne die senkrechten?, ueberhaupt schraege?): sie werden zu Regelflaechen und brauchen kurze Abschnitte,
        damit lange Dreiecke nicht knicken - die ersten fuer die Hoehe (Gefaelle, Seiten), die zweiten fuer die Breite (Zulaufen)"""
        eben = (np.maximum.reduceat(np.abs(V - np.repeat(V[F[:-1]], np.diff(F), axis=0)), F[:-1], axis=0) < 1e-7).any(1)      # quer zu einer Achse
        nach = np.arange(1, len(V) + 1)
        nach[F[1:] - 1] = F[:-1]
        W = V[nach]
        n = np.add.reduceat((V[:, [1, 2, 0]] - W[:, [1, 2, 0]]) * (V[:, [2, 0, 1]] + W[:, [2, 0, 1]]), F[:-1], axis=0)
        ln = np.sqrt((n * n).sum(1))
        return not (eben | (ln < 1e-12) | (np.abs(n[:, 2]) < 1.01e-7 * ln)).all(), not eben.all()

    def zerlegen(self, V, F, Q):
        """Vielecke (Felder wie in hc.formdeform) schneiden -> (V, F, Q)"""
        from . import formdeform as fd
        fine_h, fine_w = self._schraeg(V, F)
        cen, cuts = self.cen, {0: [], 1: []}
        if self.sline is not None:
            c = cuts[self.sax]
            if self.sl[3] == 'middle':
                m = float(cen[self.sax])
                c.append(m)
                for s in self.sline.levels(fine_h):
                    c += [m - s, m + s]
            else:
                c += [self._coord(self.sl[0], s) for s in self.sline.levels(fine_h)]
        if self.dline is not None:
            c, m = cuts[self.dax], float(cen[self.dax])
            c.append(m)
            for s in self.dline.levels(fine_h):
                c += [m - s, m + s]
        if self.nline is not None:
            if self.start > 1e-9:
                cuts[self.nax].append(self._coord(self.na[0], self.start))
            cuts[self.nax] += [self._coord(self.na[0], s) for s in self.nline.levels(fine_w, self.start)]
        for ax in (0, 1):
            lv = sorted(v for v in cuts[ax] if self.mn[ax] + 1e-6 < v < self.mx[ax] - 1e-6)
            V, F, Q = fd.schneiden(V, F, Q, [v for i, v in enumerate(lv) if i == 0 or v - lv[i - 1] > 1e-6], ax)
        return V, F, Q

    def punkte(self, P, lage=None):
        """Punkte P (n, 3) verformen; lage (3 x 4) bringt sie vorher in mm -> (n, 3) in mm. Die Rechnung steht in hc/biti/kerne/form.biti"""
        from . import biti
        H, quer = self.H, ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))

        def linie(k, l, ab, zu):
            return {k + '_ab': ab, k + '_zu': zu, k + '_lang': l.length, k + '_ende': l.end, k + '_ks': l.cs, k + '_kh': l.cy}

        def seite(k, l, side):
            return linie(k, l, (self.mn, self.mx)[_AB[side][0]], _AB[side][1])
        fest = Line(1.0, 1.0, 1.0, 0.0)                               # unbenutzt
        d = dict(boden=self.mn[2], hoch=H, mindest=min(MIN_END, H), z_mitte=self.cen)
        mitte = self.sl is not None and self.sl[3] == 'middle'
        d.update(linie('g', self.sline, self.cen, quer[self.sax]) if mitte else seite('g', self.sline or fest, self.sl[0] if self.sl else 'right'))
        d.update(linie('s', self.dline or fest, self.cen, quer[self.dax if self.dline else 0]))
        d.update(seite('z', self.nline or fest, self.na[0] if self.na else 'right'))
        return biti.kern('laengs')(ecken=P, lage=np.eye(3, 4) if lage is None else lage, gefaelle=self.sline is not None, mitte_zu=mitte, seiten=self.dline is not None,
                                   zulauf=self.nline is not None, laengs_x=self.nline is not None and self.nax == 0, z_beginn=self.start if self.nline else 0.0,
                                   z_voll=(self.nline or fest).keep, **d).form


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
