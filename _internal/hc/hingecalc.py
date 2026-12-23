# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Scharniere (seit 0.114.0) - Rechnung ohne Tk fuer den Generator-Baukasten (hc.mechgen, Fenster hc.mechmode).

Vorbild layerling (nur Verhalten und Einstellungen nachgebaut, kein Code) und Recherche: mitgedruckte Gelenke brauchen 0,3-0,4 mm
Spiel (mehr als eine Schichthoehe), Kegel statt Stift drucken liegend ohne Bruecke, Filmscharniere 0,4-0,6 mm / mindestens zwei
Lagen aus PETG, PP, TPU oder PA (PLA bricht schnell), Reibung ueber eine Schraube haelt jede Stellung, Rasten feste Stellungen.

Alle liegen so, wie sie gedruckt werden: Achse entlang x, Blaetter flach auf der Platte (z = 0), Blatt 1 auf -y, Blatt 2 auf +y,
die Knoechel beruehren die Platte. Oeffnungswinkel 180 = flach (Drucklage), 0 = zugeklappt (Blatt 2 liegt auf Blatt 1); mit
durchgehenden Blaettern geht es so weit, bis sich die Blaetter unten treffen (gemessen), mit Fingern ganz herum (360).
 * hg_cone   Knoechel mit Kegeln: jeder zweite Knoechel traegt an beiden Stirnseiten einen 45-Grad-Kegel in einer Mulde des
             Nachbarn - kein Stift, keine Bruecke; ein Stueck.
 * hg_pin    Knoechel mit Stift: mitgedruckt (gehoert zu Blatt 1, tropfenfoermige Loecher in Blatt 2), eigener Stift (Filament,
             Nagel; fest in Blatt 1, mit Spiel in Blatt 2) oder Schraube mit Mutternfalle (Reibung einstellbar); ein Stueck.
 * hg_lift   Aushebescharnier (Fahnenband): unten Knoechel mit Stift, oben Huelse - abnehmbar; zwei Teile, stehend gedruckt.
 * hg_snap   Clip-Scharnier: Stift an Blatt 1, oben offene Klammern an Blatt 2 (schmaler als der Stift); zwei Teile, flach.
 * hg_detent Rastscharnier (seit 0.114.1): wie das Clip-Scharnier, der Stift traegt in der mittleren Klammer Nocken (weiches
             Wellenprofil), die Klammer passende Mulden - zwischen den Stellungen muss sie um (Nocken - Spiel) federn.
 * hg_living Filmscharnier: zwei Platten mit 45-Grad-Fase, unten ein duenner Steg; ein Stueck.
Blaetter durchgehend oder als Finger (seit 0.114.1, wie layerling: jeder Knoechel traegt sein eigenes Stueck, die Finger beider
Seiten wechseln sich ab - so klappt es ganz herum; so dick wie der Knoechel liegt es zugeklappt flach). Schraubenloecher gerade
oder angesenkt auf der Seite, die beim Zuklappen zum anderen Blatt zeigt (oben)."""
import math

import numpy as np

from . import hollow as hw
from .gearcalc import MechError, _num
from .i18n import T

mf = hw.mf
SQ2 = math.sqrt(2.0)
STYLES = ('hg_cone', 'hg_pin', 'hg_lift', 'hg_snap', 'hg_detent', 'hg_living')
LABEL = {'hg_cone': 'Scharnier mit Kegeln', 'hg_pin': 'Scharnier mit Stift', 'hg_lift': 'Aushebescharnier', 'hg_snap': 'Clip-Scharnier',
         'hg_detent': 'Rastscharnier', 'hg_living': 'Filmscharnier'}
PIN_MODES = (('printed', 'Mitgedruckt'), ('own', 'Eigener Stift'), ('screw', 'Schraube'))
SINKS = (('none', 'Gerade'), ('cone', 'Angesenkt'))
LEAF_STYLES = (('plate', 'Durchgehend'), ('fingers', 'Finger'))
STEPS = ((4, 'alle 90°'), (6, 'alle 60°'), (8, 'alle 45°'))
# Schraube fuer das Reibungsscharnier: Gewinde-Ø, Schluesselweite und Hoehe der Mutter (ISO 4032), Kopf-Ø und -Hoehe (ISO 4762)
SCREWS = {'M3': (3.0, 5.5, 2.4, 5.5, 3.0), 'M4': (4.0, 7.0, 3.2, 7.0, 4.0), 'M5': (5.0, 8.0, 4.7, 8.5, 5.0)}
SEGS = (24, 40, 64, 96)
WALL = 0.8          # duennste Wand um Loecher, Mutter, Kopf und Mulden
CONE_WALL = 1.0     # Wand um die Kegel-Mulde im Nachbar-Knoechel


def _de(v, nd=2):
    return _num(v, nd)


def _seg(d):
    return SEGS[max(0, min(3, int(d.get('fine', 1))))]


def _xf(x0=0.0, y=0.0, z=0.0):
    """lokal (u, v, w) -> Welt (y, z, x): Querschnitt in (y, z), Laenge entlang x"""
    return np.array([[0.0, 0.0, 1.0, x0], [1.0, 0.0, 0.0, y], [0.0, 1.0, 0.0, z]])


def _along_x(cs, x0, x1, y=0.0, z=0.0):
    return mf.Manifold.extrude(cs, x1 - x0).transform(_xf(x0, y, z))


def _cyl_x(x0, x1, r, seg, y=0.0, z=0.0, r1=None):
    """Zylinder (oder Kegel bis r1) entlang x von x0 bis x1, Achse bei (y, z)"""
    return mf.Manifold.cylinder(x1 - x0, r, r if r1 is None else r1, seg).transform(_xf(x0, y, z))


def _teardrop(r, seg):
    """Querschnitt eines liegenden Lochs (u = y, v = z): Kreis mit spitzem 45-Grad-Dach oben (haengt beim Druck nicht durch)"""
    n = max(12, int(seg * 0.75))
    pts = [(r * math.cos(a), r * math.sin(a)) for a in np.linspace(math.radians(135.0), math.radians(405.0), n + 1)]
    pts.append((0.0, r * SQ2))
    return mf.CrossSection([pts])


def _waves(r0, h, n, seg):
    """Querschnitt (u = y, v = z) mit n weichen Nocken: Radius r0 + h * (1 + cos(n * Winkel)) / 2 - Nocken bei 0, 360/n, ..."""
    m = max(8 * n, 2 * seg)
    pts = []
    for a in np.linspace(0.0, 2.0 * math.pi, m, endpoint=False):
        r = r0 + h * (1.0 + math.cos(n * a)) / 2.0
        pts.append((r * math.cos(a), r * math.sin(a)))
    return mf.CrossSection([pts])


def _hexagon(s):
    """Sechseck mit Schluesselweite s, Flaechen oben und unten (liegend druckt die Decke als kurze Bruecke)"""
    rc = s / math.sqrt(3.0)
    return mf.CrossSection([[(rc * math.cos(math.radians(60.0 * i)), rc * math.sin(math.radians(60.0 * i))) for i in range(6)]])


def _union(parts):
    parts = [p for p in parts if p is not None and not p.is_empty()]
    if not parts:
        return mf.Manifold()
    return parts[0] if len(parts) == 1 else mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def _leaf(x0, x1, w, t, r, seg, y0=0.0):
    """Blatt auf der +y-Seite: x0..x1, y von y0 bis y0 + w, z 0..t; die aeusseren Ecken (bei y0 + w) mit Radius r gerundet"""
    plate = mf.Manifold.cube((x1 - x0, w, t)).translate((x0, y0, 0.0))
    r = min(r, (x1 - x0) / 2.0 - 0.01, w - 0.01)
    if r > 0.05:
        fp = mf.CrossSection.square((x1 - x0, w + 2.0 * r + 2.0)).translate((x0, y0 - 2.0 * r - 2.0))
        fp = fp.offset(-r, mf.JoinType.Round, 2.0, seg).offset(r, mf.JoinType.Round, 2.0, seg)
        plate = plate ^ hw._extr(fp, -1.0, t + 1.0)
    return plate


def _leaf_holes(d, x0, x1, y0, y1, t, seg, notes):
    """Schraubenloecher eines Blatts auf der +y-Seite in der freien Flaeche y0..y1 (gleichmaessig verteilt, mittig quer)"""
    k = int(d.get('holes', 0))
    if k <= 0:
        return []
    dh = d['hole_d']
    if y1 - y0 < dh + 2.0 * WALL:
        notes.append(T('Für Schraubenlöcher ist das Blatt zu schmal - Blatt breiter oder Loch kleiner.'))
        return []
    k = max(1, min(k, int((x1 - x0) // (dh + 2.0 * WALL))))
    yc = (y0 + y1) / 2.0
    out = []
    for i in range(k):
        x = x0 + (x1 - x0) * (i + 0.5) / k
        out.append(mf.Manifold.cylinder(t + 2.0, dh / 2.0, dh / 2.0, seg).translate((x, yc, -1.0)))
        if d.get('sink') == 'cone':                              # 90-Grad-Senkung fuer Senkkopfschrauben, Kopf ~ 2 x Loch
            depth = min((min(2.0 * dh, y1 - y0 - 0.6) - dh) / 2.0, t - 0.6)
            if depth > 0.1:
                out.append(mf.Manifold.cylinder(depth + 0.01, dh / 2.0, dh / 2.0 + depth + 0.01, seg).translate((x, yc, t - depth)))
    return out


def _finger_holes(d, spans, y0, y1, t, seg, notes):
    """Schraubenloecher fuer Finger: je ein Loch mitten in gleichmaessig ausgewaehlten Fingern, die breit genug sind"""
    k = int(d.get('holes', 0))
    if k <= 0:
        return []
    dh = d['hole_d']
    ok = [(a, b) for a, b in spans if b - a >= dh + 2.0 * WALL]
    if not ok:
        notes.append(T('Für Schraubenlöcher sind die Finger zu schmal - weniger Knöchel oder kleinere Löcher.'))
        return []
    out = []
    for i in sorted({int(round(v)) for v in np.linspace(0, len(ok) - 1, min(k, len(ok)))}):
        a, b = ok[i]
        out += _leaf_holes(dict(d, holes=1), a, b, y0, y1, t, seg, notes)
    return out


def _spans(L, n, c):
    s = L / n
    return [(k * s + (c / 2.0 if k else 0.0), (k + 1) * s - (c / 2.0 if k < n - 1 else 0.0)) for k in range(n)]


def _turn(M, ang, R):
    """Blatt 2 um die Achse (y = 0, z = R) drehen: ang = 180 - Oeffnungswinkel (180 = zugeklappt)"""
    return M.translate((0.0, 0.0, -R)).rotate((ang, 0.0, 0.0)).translate((0.0, 0.0, R))


def free_max(A, B, R, step=5):
    """Groesster Oeffnungswinkel (Grad), bis zu dem Blatt 2 Blatt 1 nicht beruehrt - von flach (180) an in Schritten gemessen."""
    last = 180.0
    for ang in range(180 + step, 361, step):
        X = A ^ _turn(B, 180.0 - ang, R)
        if not X.is_empty() and X.volume() > 1e-3:
            return last
        last = float(ang)
    return 360.0


def _base(d, notes):
    """Knoechel-Scharnier: Blaetter (durchgehend oder Finger) und Knoechel (gerade Nummern = Blatt 1, ungerade = Blatt 2); jedes
    durchgehende Blatt hat Platz um die Knoechel des anderen. -> dict"""
    L, W, t, D, c = d['length'], d['leaf_w'], d['leaf_t'], d['knuckle_d'], d['tol']
    R, seg = D / 2.0, _seg(d)
    n = max(3, int(d['knuckles']))
    n += (n % 2 == 0)
    fingers = d.get('leaf_style') == 'fingers'
    ft = D if (fingers and d.get('finger_full')) else t
    if not fingers and D < 2.0 * t + c - 1e-9:
        raise MechError(T('Die Knöchel sind zu klein: zugeklappt brauchen die Blätter %s mm, der Knöchel hat %s mm. Knöchel '
                          'größer oder Blätter dünner machen.') % (_de(2.0 * t + c), _de(D)))
    if fingers and t > D + 1e-9:
        raise MechError(T('Die Finger sind dicker als der Knöchel - Blätter dünner oder Knöchel größer.'))
    sp = _spans(L, n, c)
    if min(b - a for a, b in sp) < 2.0:
        raise MechError(T('Zu viele Knöchel für diese Länge - jeder braucht mindestens 2 mm.'))
    if W < R + c + 1.0:
        raise MechError(T('Die Blätter sind zu schmal für diese Knöchel - mindestens %s mm.') % _de(R + c + 1.0))
    a_sp = [s for k, s in enumerate(sp) if k % 2 == 0]
    b_sp = [s for k, s in enumerate(sp) if k % 2 == 1]
    r = d.get('corner_r', 0.0)
    my = (0.0, 1.0, 0.0)
    if fingers:
        A = _union([_leaf(a, b, W, ft, r, seg).mirror(my) for a, b in a_sp] + [_cyl_x(a, b, R, seg, 0.0, R) for a, b in a_sp])
        B = _union([_leaf(a, b, W, ft, r, seg) for a, b in b_sp] + [_cyl_x(a, b, R, seg, 0.0, R) for a, b in b_sp])
        hA = _finger_holes(d, a_sp, R + 0.6, W, ft, seg, notes)
        hB = _finger_holes(d, b_sp, R + 0.6, W, ft, seg, notes)
    else:
        leaf = _leaf(0.0, L, W, t, r, seg)
        A = _union([leaf.mirror(my) - _union([_cyl_x(a - c, b + c, R + c, seg, 0.0, R) for a, b in b_sp])]
                   + [_cyl_x(a, b, R, seg, 0.0, R) for a, b in a_sp])
        B = _union([leaf - _union([_cyl_x(a - c, b + c, R + c, seg, 0.0, R) for a, b in a_sp])]
                   + [_cyl_x(a, b, R, seg, 0.0, R) for a, b in b_sp])
        hA = hB = _leaf_holes(d, 0.0, L, R + c + 0.6, W, t, seg, notes)
    if hA:
        A = A - _union(hA).mirror(my)
    if hB:
        B = B - _union(hB)
    return dict(A=A, B=B, a_sp=a_sp, b_sp=b_sp, R=R, c=c, L=L, n=n, seg=seg, t=t, D=D, fingers=fingers, ft=ft)


def _finish(d, k, A, B, extra, notes, label, two=False, names=None, amax=None):
    """Oeffnungsbereich messen (amax: schon gemessen), Blatt 2 in den gewuenschten Winkel drehen, Kennwerte -> Ergebnis wie die
    anderen Generatoren"""
    if amax is None:
        amax = 360.0 if k['fingers'] else free_max(A, B, k['R'])
    ang = float(d.get('angle', 180.0))
    if ang > amax + 1e-9:
        notes.append(T('Öffnungswinkel auf %d° begrenzt - weiter treffen sich die Blätter („Finger“ klappen ganz herum).') % int(amax))
        ang = amax
    Bp = _turn(B, 180.0 - ang, k['R'])
    s = min(b - a for a, b in k['a_sp'] + k['b_sp'])
    facts = [(T('Knöchel'), T('%d, je %s mm lang, Ø %s mm') % (k['n'], _de(s, 1), _de(k['D'], 1))), (T('Spiel'), '%s mm' % _de(k['c']))]
    facts += extra
    facts.append((T('Öffnet'), T('von 0° bis %d°') % int(amax) + (T(' (ganz herum)') if amax >= 360.0 else '')))
    if k['fingers']:
        facts.append((T('Zugeklappt'), T('Finger greifen ineinander, flach (%s mm hoch)') % _de(k['D'], 1)
                      if k['ft'] >= k['D'] - 1e-9 else T('Finger klappen aneinander vorbei')))
    else:
        facts.append((T('Zugeklappt'), T('Blätter %s mm auseinander') % _de(k['D'] - 2.0 * k['t'])))
    if two:
        n1, n2 = names
        parts = [dict(mesh=A, flat=A, color=d['color'], name=n1), dict(mesh=Bp, flat=B, color=d['color'], name=n2)]
    else:
        parts = [dict(mesh=mf.Manifold.compose([A, Bp]), flat=mf.Manifold.compose([A, B]), color=d['color'], name=label)]
    k['amax'] = amax
    return dict(parts=parts, facts=facts, notes=notes, pieces=(A, B), k=k)


def cone_hinge(d):
    notes = []
    k = _base(d, notes)
    R, c, seg = k['R'], k['c'], k['seg']
    rc_max = R - c * (SQ2 - 1.0) - CONE_WALL
    s_a = min(b - a for a, b in k['a_sp'])
    rc_max = min(rc_max, (s_a - WALL) / 2.0 - c * (SQ2 - 1.0))
    rc = d['cone_d'] / 2.0 if d.get('cone_d', 0.0) > 0 else rc_max
    if rc > rc_max + 1e-9:
        notes.append(T('Kegel auf Ø %s mm verkleinert (mehr passt nicht in die Knöchel).') % _de(2.0 * rc_max))
        rc = rc_max
    if rc < 0.8:
        raise MechError(T('Für die Kegel ist kein Platz - Knöchel größer, länger oder weniger Spiel.'))
    cones, sockets = [], []
    g = rc + c * SQ2                                              # Mulde = Kegel um das Spiel vergroessert (45 Grad)
    for a, b in k['b_sp']:
        cones += [_cyl_x(a - rc, a + 0.05, 0.0, seg, 0.0, R, r1=rc + 0.05), _cyl_x(b - 0.05, b + rc, rc + 0.05, seg, 0.0, R, r1=0.0)]
        sockets += [_cyl_x(a - g, a, 0.0, seg, 0.0, R, r1=g), _cyl_x(b, b + g, g, seg, 0.0, R, r1=0.0)]
    A = k['A'] - _union(sockets)
    B = _union([k['B']] + cones)
    return _finish(d, k, A, B, [(T('Kegel'), T('Ø %s mm, 45°') % _de(2.0 * rc))], notes, T(LABEL['hg_cone']))


def pin_hinge(d):
    notes = []
    k = _base(d, notes)
    R, c, seg, L = k['R'], k['c'], k['seg'], k['L']
    mode = d.get('pin_mode', 'printed')
    A, B = k['A'], k['B']
    if mode == 'screw':
        ds, s_nut, m_nut, dk, kh = SCREWS[d.get('screw', 'M3')]
        rh = (ds + 0.3) / 2.0
        if R - rh * SQ2 < WALL:
            raise MechError(T('Die Knöchel sind zu klein für %s - mindestens Ø %s mm.') % (d['screw'], _de(2.0 * (rh * SQ2 + WALL), 1)))
        rn = (s_nut + 0.3) / math.sqrt(3.0)
        rk = (dk + 0.4) / 2.0
        need = 2.0 * (max(rn, rk * SQ2) + 0.6)
        if 2.0 * R < need - 1e-9:
            raise MechError(T('Die Knöchel sind zu klein für Mutter und Kopf von %s - mindestens Ø %s mm.') % (d['screw'], _de(need, 1)))
        a0, a1 = k['a_sp'][0], k['a_sp'][-1]
        if a0[1] - a0[0] < m_nut + 1.3 or a1[1] - a1[0] < kh + 1.2:
            raise MechError(T('Die äußeren Knöchel sind zu kurz für Mutter und Schraubenkopf - weniger Knöchel oder länger.'))
        hole = _along_x(_teardrop(rh, seg), -1.0, L + 1.0, 0.0, R)
        nut = _along_x(_hexagon(s_nut + 0.3), -0.01, m_nut + 0.3, 0.0, R)
        head = _along_x(_teardrop(rk, seg), L - kh - 0.2, L + 0.01, 0.0, R)
        A = A - _union([hole, nut, head])
        B = B - hole
        extra = [(T('Schraube'), T('%s × %s mm (Zylinderkopf), Mutter in der Falle - anziehen, bis es streng genug geht') % (
            d.get('screw', 'M3'), _de(L - kh - 0.2 + 0.5, 0)))]
    else:
        rp = d['pin_d'] / 2.0
        rh = rp + c
        if R - rh * SQ2 < WALL:
            raise MechError(T('Der Stift ist zu dick für die Knöchel - Stift dünner oder Knöchel größer (mindestens Ø %s mm).') % _de(
                2.0 * (rh * SQ2 + WALL), 1))
        B = B - _along_x(_teardrop(rh, seg), -1.0, L + 1.0, 0.0, R)
        if mode == 'own':
            A = A - _along_x(_teardrop(rp + 0.05, seg), -1.0, L + 1.0, 0.0, R)
            extra = [(T('Stift'), T('eigener Stift Ø %s mm, %s mm lang (z. B. Filament oder Nagel): sitzt in Blatt 1 fest, in Blatt 2 '
                                    'mit Spiel') % (_de(2.0 * rp, 2), _de(L, 0)))]
        else:
            A = _union([A, _cyl_x(0.0, L, rp, seg, 0.0, R)])
            extra = [(T('Stift'), T('Ø %s mm, mitgedruckt; Löcher Ø %s mm mit spitzem Dach') % (_de(2.0 * rp), _de(2.0 * rh)))]
    return _finish(d, k, A, B, extra, notes, T(LABEL['hg_pin']))


def lift_hinge(d):
    """Aushebescharnier: zwei Knoechel; unten (Blatt 1) mit Stift nach +x, oben (Blatt 2) Huelse - nach +x abheben."""
    L, W, t, D, c = d['length'], d['leaf_w'], d['leaf_t'], d['knuckle_d'], d['tol']
    R, seg, notes = D / 2.0, _seg(d), []
    rp = d['pin_d'] / 2.0
    if D < 2.0 * t + c - 1e-9:
        raise MechError(T('Die Knöchel sind zu klein: zugeklappt brauchen die Blätter %s mm, der Knöchel hat %s mm. Knöchel '
                          'größer oder Blätter dünner machen.') % (_de(2.0 * t + c), _de(D)))
    if R - (rp + c) < WALL:
        raise MechError(T('Der Stift ist zu dick für die Knöchel - Stift dünner oder Knöchel größer (mindestens Ø %s mm).') % _de(
            2.0 * (rp + c + WALL), 1))
    a1, b0 = L / 2.0 - c / 2.0, L / 2.0 + c / 2.0
    if a1 < 3.0:
        raise MechError(T('Das Scharnier ist zu kurz - mindestens 7 mm.'))
    if W < R + c + 1.0:
        raise MechError(T('Die Blätter sind zu schmal für diese Knöchel - mindestens %s mm.') % _de(R + c + 1.0))
    r = d.get('corner_r', 0.0)
    holes1 = _leaf_holes(d, 0.0, a1, R + c + 0.6, W, t, seg, notes)
    holes2 = _leaf_holes(d, b0, L, R + c + 0.6, W, t, seg, notes)
    A = _union([_leaf(0.0, a1, W, t, r, seg).mirror((0.0, 1.0, 0.0)), _cyl_x(0.0, a1, R, seg, 0.0, R), _cyl_x(1.0, L - 0.6, rp, seg, 0.0, R)])
    B = _union([_leaf(b0, L, W, t, r, seg), _cyl_x(b0, L, R, seg, 0.0, R)]) - _cyl_x(b0 - 1.0, L + 1.0, rp + c, seg, 0.0, R)
    if holes1:
        A = A - _union(holes1).mirror((0.0, 1.0, 0.0))
    if holes2:
        B = B - _union(holes2)
    amax = free_max(A, B, R)
    ang = min(float(d.get('angle', 180.0)), amax)
    Bp = _turn(B, 180.0 - ang, R)
    # zum Drucken: beide stehend, Achse senkrecht - der Stift waechst gerade nach oben, die Huelse steht auf ihrer Stirnseite
    up = np.array([[0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0]])
    parts = [dict(mesh=A, flat=A.transform(up), color=d['color'], name=T('Unterteil mit Stift')),
             dict(mesh=Bp, flat=B.transform(up), color=d['color'], name=T('Oberteil zum Abheben'))]
    facts = [(T('Stift'), T('Ø %s mm, %s mm lang; Hülse Ø %s mm') % (_de(2.0 * rp), _de(L - 0.6 - a1, 1), _de(2.0 * (rp + c)))),
             (T('Spiel'), '%s mm' % _de(c)), (T('Öffnet'), T('von 0° bis %d°') % int(amax))]
    return dict(parts=parts, facts=facts, notes=notes, pieces=(A, B), k=dict(R=R, c=c, L=L, t=t, D=D, amax=amax))


def _clips(k, rp, wo, extra_cut=None):
    """Knoechel von Blatt 2 als oben offene Klammern: Tropfen (Spiel) + Schlitz der Breite wo nach oben"""
    R, c, seg = k['R'], k['c'], k['seg']
    cut = [_along_x(_teardrop(rp + c, seg), a - c - 0.01, b + c + 0.01, 0.0, R) for a, b in k['b_sp']]
    cut += [mf.Manifold.cube((b - a + 2.0 * c + 0.02, wo, R + 1.0)).translate((a - c - 0.01, -wo / 2.0, R)) for a, b in k['b_sp']]
    return k['B'] - _union(cut + (extra_cut or []))


def snap_hinge(d):
    """Clip-Scharnier: Blatt 1 traegt den Stift ueber die ganze Laenge, die Knoechel von Blatt 2 sind oben offene Klammern."""
    notes = []
    k = _base(d, notes)
    R, c, seg, L = k['R'], k['c'], k['seg'], k['L']
    rp = d['pin_d'] / 2.0
    wo = max(0.4, 2.0 * rp - d.get('grip', 0.4))
    if R - (rp + c) * SQ2 < WALL:
        raise MechError(T('Der Stift ist zu dick für die Knöchel - Stift dünner oder Knöchel größer (mindestens Ø %s mm).') % _de(
            2.0 * ((rp + c) * SQ2 + WALL), 1))
    A = _union([k['A'], _cyl_x(0.0, L, rp, seg, 0.0, R)])
    B = _clips(k, rp, wo)
    extra = [(T('Klammern'), T('Öffnung %s mm für einen Stift von %s mm - Blatt mit Stift hineindrücken') % (_de(wo), _de(2.0 * rp)))]
    return _finish(d, k, A, B, extra, notes, '', two=True, names=(T('Blatt mit Stift'), T('Blatt mit Klammern')))


def detent_hinge(d):
    """Rastscharnier: wie das Clip-Scharnier; in der mittleren Klammer traegt der Stift n weiche Nocken (Hoehe h ueber dem
    Stift), die Klammer dieselben Mulden um das Spiel groesser. In den Raststellungen liegen die Nocken in den Mulden (rundum
    Spiel), dazwischen stossen ihre Spitzen an die Klammer - sie muss um h - Spiel federn: es klickt."""
    notes = []
    k = _base(d, notes)
    R, c, seg, L = k['R'], k['c'], k['seg'], k['L']
    rp = d['pin_d'] / 2.0
    h = float(d.get('bump', 0.7))
    n = int(d.get('steps', 4))
    wo = max(0.4, 2.0 * rp - d.get('grip', 0.4))
    if R - (rp + c) * SQ2 < WALL:
        raise MechError(T('Der Stift ist zu dick für die Knöchel - Stift dünner oder Knöchel größer (mindestens Ø %s mm).') % _de(
            2.0 * ((rp + c) * SQ2 + WALL), 1))
    if R - (rp + c + h) < WALL:
        raise MechError(T('Für die Rastmulden ist kein Platz - Knöchel größer, Stift dünner oder flachere Nocken (mindestens Ø %s mm).') % _de(
            2.0 * (rp + c + h + WALL), 1))
    if h <= c + 0.05:
        notes.append(T('Die Nocken sind kaum höher als das Spiel - die Raste ist schwach. Nocken höher oder Spiel kleiner.'))
    a, b = k['b_sp'][len(k['b_sp']) // 2]                       # die mittlere Klammer rastet
    A0 = _union([k['A'], _cyl_x(0.0, L, rp, seg, 0.0, R)])
    B0 = _clips(k, rp, wo)
    amax = 360.0 if k['fingers'] else free_max(A0, B0, R)       # Anschlag der Blaetter (das Einrasten ist kein Anschlag)
    A = _union([A0, _along_x(_waves(rp, h, n, seg), a - c, b + c, 0.0, R)])
    B = B0 - _along_x(_waves(rp + c, h, n, seg), a - c - 0.01, b + c + 0.01, 0.0, R)
    extra = [(T('Raste'), T('%s: Nocken %s mm hoch, die Klammer federt %s mm') % (T(dict(STEPS)[n]), _de(h), _de(max(0.0, h - c)))),
             (T('Klammern'), T('Öffnung %s mm für einen Stift von %s mm - Blatt mit Stift hineindrücken') % (_de(wo), _de(2.0 * rp)))]
    res = _finish(d, k, A, B, extra, notes, '', two=True, names=(T('Blatt mit Stift und Nocken'), T('Blatt mit Klammern')), amax=amax)
    res['k'].update(steps=n, bump=h)
    return res


def living_hinge(d):
    """Filmscharnier: zwei Platten (Staerke leaf_t) mit 45-Grad-Fase zum Steg hin, unten der Steg (web_t dick, web_l lang)."""
    L, W, T_, wt, g = d['length'], d['leaf_w'], d['leaf_t'], d['web_t'], d['web_l']
    seg, notes = _seg(d), []
    if wt > T_ - 0.4:
        raise MechError(T('Der Steg ist zu dick für die Platten - Steg dünner oder Platten dicker.'))
    if W < (T_ - wt) + 2.0:
        raise MechError(T('Die Platten sind zu schmal - mindestens %s mm.') % _de(T_ - wt + 2.0))
    h = g / 2.0
    prof = mf.CrossSection([[(h, 0.0), (h + W, 0.0), (h + W, T_), (h + (T_ - wt), T_), (h, wt)]])
    plate = _along_x(prof, 0.0, L)
    web = mf.Manifold.cube((L, g + 1.0, wt)).translate((0.0, -h - 0.5, 0.0))
    M = _union([plate, plate.mirror((0.0, 1.0, 0.0)), web])
    r = min(d.get('corner_r', 0.0), L / 2.0 - 0.01, W - 0.01)
    if r > 0.05:
        fp = mf.CrossSection.square((L, 2.0 * (h + W))).translate((0.0, -h - W))
        fp = fp.offset(-r, mf.JoinType.Round, 2.0, seg).offset(r, mf.JoinType.Round, 2.0, seg)
        M = M ^ hw._extr(fp, -1.0, T_ + 1.0)
    holes = _leaf_holes(d, 0.0, L, h + (T_ - wt) + 0.6, h + W, T_, seg, notes)
    if holes:
        H = _union(holes)
        M = M - _union([H, H.mirror((0.0, 1.0, 0.0))])
    layers = wt / 0.2
    facts = [(T('Steg'), T('%s mm dick (%s Lagen bei 0,2 mm), %s mm lang') % (_de(wt), _de(layers, 1), _de(g, 1)))]
    if layers < 2.0 - 1e-9:
        notes.append(T('Unter zwei Lagen reißt der Steg leicht - mindestens 0,4 mm bei 0,2-mm-Schichten.'))
    if wt > 0.8 + 1e-9:
        notes.append(T('Über 0,8 mm wird der Steg steif und bricht beim Biegen eher - 0,4 bis 0,6 mm sind üblich.'))
    return dict(parts=[dict(mesh=M, flat=M, color=d['color'], name=T(LABEL['hg_living']))], facts=facts, notes=notes, pieces=(M,),
                k=dict(L=L))


def hinge(d):
    """-> dict(parts, facts, notes) wie die anderen Generatoren (pieces / k: einzelne Blaetter flach, fuer Pruefungen)"""
    st = d['style']
    if st == 'hg_cone':
        return cone_hinge(d)
    if st == 'hg_pin':
        return pin_hinge(d)
    if st == 'hg_lift':
        return lift_hinge(d)
    if st == 'hg_snap':
        return snap_hinge(d)
    if st == 'hg_detent':
        return detent_hinge(d)
    return living_hinge(d)
