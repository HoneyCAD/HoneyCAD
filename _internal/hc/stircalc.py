# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ruehrbesen (seit 0.173.0) - Rechnung ohne Tk fuer den Generator-Baukasten (hc.mechgen, Fenster hc.mechmode).

Aufbau, gerechnet mit dem Kopf unten (z = 0 ist der Boden der Schaufeln, oben sitzt das Endstueck fuer das Bohrfutter):
  Schaufeln 0 .. blade_h, darueber laeuft ihre Schulter an den Stab; Stab blade_h .. blade_h + shaft_l; Endstueck end_l.
Die Gesamtlaenge ist also immer Schaufeln + Stab + Endstueck, egal wie gross oder steil der Kopf ist.

Der Kopf ist der Schnitt aus zwei Koerpern: einem (verdrehten) Stern aus duennen Streifen und dem Drehkoerper des Seitenrisses.
Beim Drehen ueberstreicht er damit genau diesen Seitenriss - so passt er rundum gleich gut in einen Becher.

Drucken ohne Stuetzen (in einem Stueck, hochkant):
  flacher Boden  steht auf den Schaufeln, Endstueck oben. Die Bodenkante beginnt mit 45 Grad und geht dann rund nach oben.
  Bogen          steht auf dem Endstueck, Schaufeln oben. Die Oeffnung der Buegel laeuft zur Mitte hin spitz zu (45 Grad).
  Die Schulter ist nie flacher als 45 Grad, alle Uebergaenge am Stab sind 45-Grad-Kegel.
Geteilt: laengs durch die Achse. Die Haelften liegen auf ihrer Schnittflaeche, so laufen die Bahnen laengs durch den Stab. Lose
Sechskant-Stecker richten sie aus, ein Ring haelt sie zusammen. Sein Sitz ist ein schlanker Kegel (1:20 im Durchmesser): weiter
unten sitzt der Ring fester. Er muss von oben ueber Endstueck und Stab passen, danach richtet sich sein Durchmesser.
"""
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from .gearcalc import MechError
from .i18n import T

STYLES = ('stir',)
LABEL = {'stir': 'Rührbesen'}
BLADES = [('loop', 'Offene Bügel'), ('solid', 'Volle Blätter')]
BOTTOMS = [('bow', 'Bogen'), ('flat', 'Flach, abgerundet')]
FORMS = [('straight', 'Gerade'), ('twist', 'Verdreht')]
DIRS = [('up', 'Hebt nach oben'), ('down', 'Drückt nach unten')]
ENDS = [('hex', 'Sechskant'), ('square', 'Quadrat'), ('round', 'Rund')]
BUILD = [('one', 'In einem Stück'), ('split', 'Geteilt')]

TAPER = 1.0 / 40.0                               # Kegel des Ringsitzes: Radius je mm Hoehe (Durchmesser 1:20, klemmt von selbst)
FOOT_T = 0.4                                     # Dicke der Standscheibe (zwei Schichten, mit dem Messer abzuschneiden)
MIN_SPLIT_D = 6.0                                # duenner bleibt um die Stecker keine Wand
_num = gc._num


def _cs(pts):
    return mf.CrossSection([[(float(x), float(y)) for x, y in pts]], mf.FillRule.NonZero)


def _rect(x0, z0, x1, z1):
    return _cs([(x0, z0), (x1, z0), (x1, z1), (x0, z1)])


def end_size(d):
    """-> (Radius des Kreises um das Endstueck, Radius des Kreises darin)"""
    s = float(d['end_s'])
    return gc.hole_extent(s, d['end_form']) / 2.0, s / 2.0


def outline(d, seg=24):
    """Seitenriss der Schaufeln (r, z), von der Mitte unten ueber aussen bis zur Achse oben.
    -> (Punkte, Hoehe der Schulter am Stab, wirkliche Bodenrundung)"""
    R, rs, hb = d['head_d'] / 2.0, d['shaft_d'] / 2.0, float(d['blade_h'])
    beta = math.radians(90.0 - float(d['slope']))                # Neigung der Schulter gegen die Senkrechte, hoechstens 45 Grad
    pts, rc = [(0.0, 0.0)], 0.0
    if d['bottom'] == 'flat':
        rc = max(0.0, min(float(d['corner_r']), hb * math.sqrt(2.0), (R - rs - 1.0) / (1.0 - math.sqrt(0.5))))
        if rc > 0.05:                                            # beginnt mit 45 Grad statt flach: druckt ohne Stuetzen
            zc = rc * math.sqrt(0.5)
            pts += [(R - rc + rc * math.cos(a), zc - rc * math.sin(a)) for a in (math.radians(45.0 * (1.0 - i / seg)) for i in range(seg + 1))]
        else:
            pts += [(R, 0.0)]
        rho = 0.35 * R
    else:
        b = min(R, hb)
        pts += [(R * math.sin(a), b * (1.0 - math.cos(a))) for a in (math.radians(90.0 * i / (2 * seg)) for i in range(1, 2 * seg + 1))]
        rho = 0.9 * R
    if pts[-1][1] < hb - 1e-6:
        pts.append((R, hb))
    rho = min(rho, 0.8 * (R - rs) / (1.0 - math.cos(beta)))      # weicher Uebergang von der Seite in die Schulter
    pts += [(R - rho * (1.0 - math.cos(a)), hb + rho * math.sin(a)) for a in (beta * i / seg for i in range(1, seg + 1))]
    r1, z1 = pts[-1]
    pts.append((0.0, z1 + r1 / math.tan(beta)))
    return pts, z1 + (r1 - rs) / math.tan(beta), rc


def window(d, pts, zt, core):
    """Oeffnung eines Buegels im Seitenriss (CrossSection, r >= 0) oder None, wenn dafuer kein Platz ist"""
    w, r0 = float(d['blade_w']), (d['shaft_d'] / 2.0 if core else 0.0)
    W = _cs(pts + [(-x, z) for x, z in reversed(pts[1:-1])]).offset(-w, mf.JoinType.Round, 2.0, 96)
    if W.is_empty():
        return None
    b = W.bounds()
    if d['bottom'] == 'bow':                                     # wird kopfueber gedruckt: das Dach der Oeffnung steigt mit 45 Grad zur Mitte
        S = W ^ _rect(r0, b[1] - 1.0, r0 + 0.02, b[3] + 1.0)
        if S.is_empty():
            return None
        z0, x1 = S.bounds()[1], b[2] + 1.0
        W = W ^ _cs([(-x1, z0 + x1 - r0), (-r0, z0), (r0, z0), (x1, z0 + x1 - r0), (x1, b[3] + x1 + 9.0), (-x1, b[3] + x1 + 9.0)])
    if core:
        W = W ^ _rect(r0, b[1] - 1.0, b[2] + 1.0, b[3] + 1.0)
    else:                                                        # oben bleibt Platz fuer das Ende des Stabs (Kegel, siehe stir)
        za, x1 = neck(d, zt), b[2] + 1.0
        W = W ^ _cs([(-x1, za - x1), (-x1, b[1] - x1), (x1, b[1] - x1), (x1, za - x1), (0.0, za)])
    W = gc.opening(W, min(1.2, 0.3 * w), 32)
    if W.is_empty() or W.area() < 12.0:
        return None
    if core:                                                     # bis knapp in den Stab, damit keine Flaechen aufeinander liegen
        S = (W ^ _rect(r0 - 1.0, b[1] - 1.0, r0 + 0.002, b[3] + 1.0)).bounds()
        return W + _rect(r0 - 0.1, S[1], r0 + 0.01, S[3])
    return W ^ _rect(0.0, W.bounds()[1] - 1.0, W.bounds()[2] + 1.0, W.bounds()[3] + 1.0)


def neck(d, zt):
    """Hoehe, auf der die Buegel ohne durchgehenden Stab zusammenlaufen: tief genug, dass am Stabansatz kein duenner Hals bleibt"""
    return zt - 0.4 * d['shaft_d']


def _star(polys, h, n, full, dr):
    """Umriss (Liste von Punktfolgen) um die z-Achse verdreht hochziehen. Lange Kanten werden in Stuecke bis dr geteilt - so aendert sich
    die Neigung der verdrehten Flaeche in kleinen Schritten von innen nach aussen und die Schaufel sieht glatt aus."""
    loops = []
    for P in polys:
        P = np.asarray(P, dtype=np.float64)
        Q = np.roll(P, -1, axis=0)
        k = np.maximum(1, np.ceil(np.linalg.norm(Q - P, axis=1) / dr).astype(int))
        loops.append(np.concatenate([a + (b - a) * (np.arange(m) / m)[:, None] for a, b, m in zip(P, Q, k)]))
    base = np.concatenate(loops)
    N = len(base)
    cap = np.asarray(mf.triangulate([p.tolist() for p in loops]), dtype=np.int64)
    ang = np.radians(np.linspace(0.0, full, n + 1))
    V = np.concatenate([np.stack([math.cos(a) * base[:, 0] - math.sin(a) * base[:, 1], math.sin(a) * base[:, 0] + math.cos(a) * base[:, 1],
                                  np.full(N, h * i / n)], axis=1) for i, a in enumerate(ang)])
    i0 = np.arange(N)
    i1 = np.concatenate([np.roll(np.arange(len(p)), -1) + s for p, s in zip(loops, np.cumsum([0] + [len(p) for p in loops[:-1]]))])
    F = [cap[:, ::-1], cap + n * N]
    for i in range(n):
        a, b, c, e = i0 + i * N, i1 + i * N, i1 + (i + 1) * N, i0 + (i + 1) * N
        d1, d2 = np.linalg.norm(V[a] - V[c], axis=1), np.linalg.norm(V[b] - V[e], axis=1)
        q = d1 <= d2                                             # Viereck ueber die kuerzere Diagonale teilen
        F += [np.stack([a, b, np.where(q, c, e)], axis=1), np.stack([np.where(q, a, b), c, e], axis=1)]
    return mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(V), tri_verts=np.ascontiguousarray(np.concatenate(F), dtype=np.uint64)))


def angles(n):
    """Winkel der Schaufeln in Grad: die Teilungsebene (y = 0) liegt immer zwischen zwei Schaufeln"""
    return [(i + 0.5) * 360.0 / n for i in range(n)] if n % 2 == 0 else [90.0 + i * 360.0 / n for i in range(n)]


def twist_limits(d, zt):
    """-> (Ueberhang der Schaufelflaechen aussen in Grad, groesste Verdrehung mit 45 Grad, groesste Verdrehung mit ganzen Schaufeln)"""
    R, rs = d['head_d'] / 2.0, d['shaft_d'] / 2.0
    tw = float(d['twist']) if d['form'] == 'twist' else 0.0
    over = math.degrees(math.atan(R * math.radians(tw) / zt))
    near = min(min(a % 180.0, 180.0 - a % 180.0) for a in angles(int(d['blades'])))
    thick = math.degrees(math.asin(min(1.0, d['blade_t'] / 2.0 / (rs + 0.25 * (R - rs)))))      # nahe am Stab sind sie breiter
    return over, math.degrees(zt / R), max(0.0, 2.0 * (near - thick))


def _head(d, pts, zt, core, seg, step, fine):
    """Schaufeln: verdrehter Stern geschnitten mit dem Drehkoerper des Seitenrisses. -> (Koerper, Oeffnung vorhanden?)"""
    R, rs, t = d['head_d'] / 2.0, d['shaft_d'] / 2.0, float(d['blade_t'])
    z_ax = min(pts[-1][1], zt + 0.25 * rs)                       # endet im vollen Stab
    n, rho = int(d['blades']), min(2.0, 0.6 * t)
    strip = _rect(0.0, -t / 2.0, R + 2.0, t / 2.0)
    parts = [strip.rotate(a) for a in angles(n)] + [mf.CrossSection.circle(rs if core else 0.6 * t, 48)]
    star = gc.closing(mf.CrossSection.batch_boolean(parts, mf.OpType.Add), rho, 24)      # Hohlkehlen am Stab
    tw = 0.0
    if d['form'] == 'twist':                                     # rechtsgaengig (oben gegen den Uhrzeigersinn) hebt bei rechtslaufender Maschine
        tw = float(d['twist']) * (1.0 if d['dir'] == 'up' else -1.0)
    full = tw * z_ax / zt
    star = star.rotate(-tw / 2.0)
    if abs(full) < 0.01:
        B = star.extrude(z_ax)
    else:                                                        # Stufen auch nach der Hoehe: hoechstens so lang wie ein Stueck am Umfang
        k = max(2, int(math.ceil(abs(full) / step)), int(math.ceil(z_ax / (0.16 * (R + z_ax / 2.0)))))
        B = _star(star.to_polygons(), z_ax, k, full, max(0.8, R / (6.0 + 2.0 * fine)))
    P = _cs(pts)
    W = window(d, pts, zt, core) if d['blade'] == 'loop' else None
    if W is not None and W.bounds()[2] < (t / 2.0 + rho) / math.sin(math.pi / n) - rho + 0.5:
        W = None                                                 # die Schaufeln stossen so weit aussen aneinander, dass innen nur Hohlraeume blieben
    if W is not None:
        P = P - W
    return B ^ P.revolve(seg), W is not None or d['blade'] == 'solid'


def _end(d, z_e, z_top, seg):
    """Endstueck fuer das Bohrfutter mit Einfuehrfase; ist es dicker als der Stab, waechst es mit 45 Grad heraus"""
    rs = d['shaft_d'] / 2.0
    ro, ri = end_size(d)
    s, form = float(d['end_s']), d['end_form']
    c = min(0.8, 0.12 * s)
    z1 = z_e - max(0.0, ro - rs) - max(0.0, rs - ri)
    cs = gc.hole2d(s, form, seg=seg)
    if form == 'hex':
        cs = cs.rotate(30.0)                                     # Teilungsebene durch zwei Kanten: die Haelfte steht breit auf
    grow = max(0.0, ro - rs)
    q = ro + 0.01 if grow <= 0.0 else rs - 0.02                  # steckt ein Stueck im Stab
    clip = [(0.0, z1 - 0.5), (q, z1 - 0.5)]
    if grow > 0.0:
        clip += [(q, z_e - grow), (ro + 0.01, z_e + 0.03)]
    clip += [(ro + 0.01, z_top - c), (ro + 0.01 - c, z_top), (0.0, z_top)]
    return cs.extrude(z_top - z1 + 0.5).translate((0.0, 0.0, z1 - 0.5)) ^ _cs(clip).revolve(max(seg, 96))


def _pin(s, length):
    """loser Sechskant-Stecker, Achse y, zwei Kanten zeigen laengs des Stabs; Enden gefast"""
    c = min(0.4, 0.15 * s, 0.2 * length)
    pts = []
    for q, y in ((s, length / 2.0 - c), (s - 2.0 * c, length / 2.0)):
        r = q / math.sqrt(3.0)
        for k in range(6):
            a = math.pi / 2.0 + k * math.pi / 3.0
            pts += [(r * math.cos(a), y, r * math.sin(a)), (r * math.cos(a), -y, r * math.sin(a))]
    return mf.Manifold.hull_points(pts)


def _pin_hole(a, depth):
    """Loch fuer einen Stecker, durch die Teilungsebene: Schluesselweite a, je Seite depth tief, Rand 0,4 mm gefast"""
    def hexa(q, y):
        r = q / math.sqrt(3.0)
        return [(r * math.cos(math.pi / 2.0 + k * math.pi / 3.0), y, r * math.sin(math.pi / 2.0 + k * math.pi / 3.0)) for k in range(6)]
    f = 0.4
    H = mf.Manifold.hull_points(hexa(a, -depth) + hexa(a, depth))
    for sg in (1.0, -1.0):
        H = H + mf.Manifold.hull_points(hexa(a + 2.0 * f, 0.0) + hexa(a, sg * f) + hexa(a + 2.0 * f, -sg * 0.01))
    return H


def pin_plan(d, z0, z1):
    """Stecker auslegen. -> (Schluesselweite, Lochtiefe je Haelfte, Steckerlaenge, Hoehen, wie viele gewuenscht waren)"""
    rs, tol = d['shaft_d'] / 2.0, float(d['tol'])
    wall = 1.0 if rs >= 4.0 else 0.8
    s = float(d['pin_s']) or math.floor(min(8.0, max(2.0, 0.8 * rs)) * 10.0 + 1e-6) / 10.0
    q = (rs - wall) ** 2 - ((s + tol) / 2.0) ** 2
    depth = min(math.sqrt(q), 1.5 * s) if q > 0.0 else 0.0
    if depth < 1.2:
        raise MechError(T('Für die Stecker ist der Stab zu dünn: Stab dicker, Stecker schmaler oder weniger Toleranz.'))
    half = (s + tol) / math.sqrt(3.0)
    lo, hi = z0 + half + 1.2, z1 - half - 1.2
    want = int(d['pins'])
    n = min(want, int((hi - lo) / (2.0 * half + 1.6)) + 1) if hi > lo else 0
    if n < 2:
        raise MechError(T('Für zwei Stecker ist der Rührbesen zu kurz: Stab oder Schaufeln länger machen.'))
    return s, depth, math.floor((2.0 * depth - 0.4) * 10.0) / 10.0, [lo + (hi - lo) * i / (n - 1) for i in range(n)], want


def stir(d):
    """-> dict(parts, facts, notes, zt, over, pins, ring) - Lage: so, wie gedruckt wird, oder zusammengesteckt (d['layout'])"""
    fine = int(d.get('fine', 1))
    Q = gc.QUALITY[fine]
    R, rs, hb = d['head_d'] / 2.0, d['shaft_d'] / 2.0, float(d['blade_h'])
    split = d['build'] == 'split'
    if R < rs + 3.0:
        raise MechError(T('Der Kopf muss größer sein als der Stab: mindestens %s mm Durchmesser.') % _num(2.0 * rs + 6.0, 1))
    if split and 2.0 * rs < MIN_SPLIT_D - 1e-9:
        raise MechError(T('Geteilt braucht der Stab mindestens %s mm Dicke, sonst haben die Stecker keinen Platz.') % _num(MIN_SPLIT_D, 1))
    seg = max(Q['ring'], int(math.ceil(2.0 * math.pi * R / (2.4 - 0.5 * fine) / 4.0)) * 4)
    pts, zt, rc = outline(d, Q['seg'] // 4)
    core = split or d['blade'] == 'solid' or bool(d['core'])
    z_e = hb + float(d['shaft_l'])
    z_top = z_e + float(d['end_l'])
    ro, ri = end_size(d)
    z_c = z_e - max(ro - rs, 0.0) - max(rs - ri, 0.0)            # hier endet der volle Stab
    # ---- Ringsitz
    tol, L = float(d['tol']), float(d['ring_l'])
    rt = max(rs, ro)                                             # so weit muss der Ring oben mindestens sein
    travel = 20.0 * tol + 3.0                                    # Weg, bis der Ring klemmt, und etwas Vorrat
    zr0, zr1 = zt + travel, zt + travel + L
    rb = rt + TAPER * (L + travel)
    need = zt - hb + ((travel + L + (rt - rs)) if split else 0.0) + (z_e - z_c) + 0.3 * rs + 2.0
    if d['shaft_l'] < need - 1e-6:
        raise MechError((T('Der Stab ist zu kurz für Schulter und Ring: mindestens %s mm.') if split else
                         T('Der Stab ist zu kurz für die Schulter der Schaufeln: mindestens %s mm.')) % _num(math.ceil(need), 0))
    # ---- Kopf und Stab
    H, opened = _head(d, pts, zt, core, seg, max(1.0, Q['tw'] / 2.0), fine)
    if core or not opened:
        S = (_rect(0.0, 0.0, rs, hb) ^ _cs(pts)) + _rect(0.0, 0.5 * hb, rs, z_c)
    else:                                                        # der Stab beginnt als Kegel dort, wo sich die Buegel treffen
        z_ap = neck(d, zt)
        S = _cs([(0.0, z_ap), (rs, z_ap + rs), (rs, z_c), (0.0, z_c)])
    S = S + _cs([(0.0, z_c - 0.5), (rs, z_c - 0.5), (rs, z_c), (min(rs, ri), z_c + max(0.0, rs - ri)), (0.0, z_c + max(0.0, rs - ri))])
    if split:
        S = S + _cs([(0.0, zt - (rb - rs) - 1.0), (rs, zt - (rb - rs)), (rb, zt), (rt, zr1), (rs, zr1 + (rt - rs)), (0.0, zr1 + (rt - rs) + 1.0)])
    B = mf.Manifold.batch_boolean([H, S.revolve(seg), _end(d, z_e, z_top, Q['ring'])], mf.OpType.Add)
    if B.is_empty() or B.status() != mf.Error.NoError:
        raise MechError(T('Der Rührbesen ließ sich mit diesen Maßen nicht aufbauen.'))
    # ---- Hinweise und Angaben
    over, tw45, tw_whole = twist_limits(d, zt)
    notes = []
    if not opened:
        notes.append(T('Für eine Öffnung ist zwischen Stab und Rand kein Platz - die Schaufeln sind voll. Bügel schmaler, Schaufeln dünner oder Kopf größer machen.'))
    if d['bottom'] == 'flat' and rc < d['corner_r'] - 0.05:
        notes.append(T('Die Rundung am Boden ist auf %s mm begrenzt - mehr passt bei diesen Maßen nicht.') % _num(rc, 1))
    facts = [(T('Gesamtlänge'), _num(z_top, 1) + ' mm'),
             (T('Kopf'), T('Ø %s mm, passt in Becher ab etwa %s mm innen') % (_num(2.0 * R, 1), _num(2.0 * R + 4.0, 0))),
             (T('Endstück'), T('%s %s mm, das Bohrfutter muss %s mm fassen') % (T(dict(ENDS)[d['end_form']]), _num(d['end_s'], 2),
                                                                             _num(2.0 * ro if d['end_form'] == 'square' else d['end_s'], 2)))]
    if ri > rs + 0.5 and not split:
        notes.append(T('Das Endstück ist dicker als der Stab - die schwächste Stelle ist der Stab (%s mm).') % _num(2.0 * rs, 1))
    out = dict(zt=zt, over=over, tw45=tw45, tw_whole=tw_whole, z_top=z_top, z_e=z_e, core=core, rc=rc)
    if not split:
        if over > 50.0:
            notes.append(T('Bei %s° Verdrehung hängen die Schaufeln außen %s° über - ohne Stützen druckt es bis etwa %s°.')
                         % (_num(d['twist'], 0), _num(over, 0), _num(math.floor(tw45), 0)))
        facts.append((T('Drucklage'), T('steht auf dem flachen Boden, ohne Stützen') if d['bottom'] == 'flat' else
                      T('steht auf dem Endstück, Schaufeln oben, ohne Stützen')))
        if over > 50.0:
            facts[-1] = (facts[-1][0], T('steht auf dem flachen Boden, Stützen nötig') if d['bottom'] == 'flat' else
                         T('steht auf dem Endstück, Schaufeln oben, Stützen nötig'))
        if d['bottom'] == 'bow':
            B = B.rotate((180.0, 0.0, 0.0)).translate((0.0, 0.0, z_top))
            if d['foot']:                                        # Standscheibe: haelt den schlanken Turm auf der Platte
                rf = min(40.0, max(15.0, ro + 8.0, 0.11 * z_top))
                B = B.translate((0.0, 0.0, FOOT_T)) + mf.Manifold.cylinder(FOOT_T + 0.02, rf, rf, Q['ring'])
                facts.append((T('Standscheibe'), T('Ø %s mm, %s mm dünn - nach dem Druck abschneiden') % (_num(2.0 * rf, 0), _num(FOOT_T, 1))))
        return dict(out, parts=[dict(mesh=B, color=d['color'], name=T('Rührbesen'))], facts=facts, notes=notes)
    # ---- geteilt
    s, depth, plen, zs, want = pin_plan(d, pts_z(pts, rs), z_c)
    B = B - mf.Manifold.batch_boolean([_pin_hole(s + tol, depth).translate((0.0, 0.0, z)) for z in zs], mf.OpType.Add)
    A1, A2 = B.split_by_plane((0.0, 1.0, 0.0), 0.0)
    if len(A1.decompose()) > 1 or len(A2.decompose()) > 1:       # stark verdrehte Buegel: Stuecke haengen nicht mehr am Stab
        raise MechError(T('Geteilt fallen die Bügel bei dieser Verdrehung auseinander: höchstens %s° verdrehen oder volle Blätter nehmen.')
                        % _num(math.floor(tw_whole), 0))
    c, w = 0.5, float(d['ring_w'])
    g = tol / 2.0
    ring = _cs([(rb_at(rt, zr1, zr0) + g + c, zr0), (rb_at(rt, zr1, zr0) + g + w - c, zr0), (rb_at(rt, zr1, zr0) + g + w, zr0 + c),
                (rt + g + w, zr1 - c), (rt + g + w - c, zr1), (rt + g + c, zr1), (rt + g, zr1 - c), (rb_at(rt, zr1, zr0) + g, zr0 + c)]).revolve(seg)
    pins = [_pin(s, plen).translate((0.0, 0.0, z)) for z in zs]
    if len(zs) < want:
        notes.append(T('Nur %d Stecker haben Platz.') % len(zs))
    if d['form'] == 'twist' and d['twist'] > tw_whole + 0.5:
        notes.append(T('Bei dieser Verdrehung teilt der Schnitt auch Schaufeln. Bis %s° bleibt jede Schaufel ganz.') % _num(math.floor(tw_whole), 0))
    facts += [(T('Stecker'), T('%d Stück, Sechskant %s mm, %s mm lang (Loch %s mm)') % (len(zs), _num(s, 1), _num(plen, 1), _num(s + tol, 2))),
              (T('Ring'), T('innen Ø %s auf %s mm (Kegel), %s mm lang, außen Ø %s mm') % (_num(2.0 * (rt + g), 2), _num(2.0 * (rb_at(rt, zr1, zr0) + g), 2), _num(L, 0),
                                                                                    _num(2.0 * (rb_at(rt, zr1, zr0) + g + w), 1)))]
    col, dark, grey = d['color'], '#3a3f4b', '#9aa0ab'
    names = [T('Hälfte 1'), T('Hälfte 2')]
    if d['layout'] == 'print':
        P1 = A1.rotate((90.0, 0.0, 0.0))                         # y = 0 wird unten; Kopf bei y = 0, Endstueck bei y = -Laenge
        P2 = A2.rotate((-90.0, 0.0, 0.0)).translate((0.0, -z_top, 0.0))      # andersherum: Kopf bei y = -Laenge
        b1, b2 = P1.bounding_box(), P2.bounding_box()
        P1, P2 = P1.translate((0.0, 0.0, -b1[2])), P2.translate((0.0, 0.0, -b2[2]))
        dx = R + max(rb, ro) + 5.0 if 2.0 * zt + 6.0 < z_top else 2.0 * R + 5.0
        P2 = P2.translate((dx, 0.0, 0.0))
        rw = rb_at(rt, zr1, zr0) + g + w
        x = dx + R + 5.0 + rw
        rg = ring.translate((x, -z_top / 2.0 + rw + 4.0, -zr0))
        out_p = [dict(mesh=P1, color=col, name=names[0]), dict(mesh=P2, color=col, name=names[1]), dict(mesh=rg, color=dark, name=T('Ring'))]
        y = -z_top / 2.0 - s / 2.0 - 2.0
        for i, p in enumerate(pins):                             # liegend auf einer Flaeche
            q = _pin(s, plen).rotate((0.0, 90.0, 0.0)).rotate((0.0, 0.0, 90.0)).translate((x, y - i * (s * 1.1547 + 3.0), s / 2.0))
            out_p.append(dict(mesh=q, color=grey, name=T('Stecker')))
    else:
        out_p = [dict(mesh=A1, color=col, name=names[0]), dict(mesh=A2, color=col, name=names[1]), dict(mesh=ring, color=dark, name=T('Ring'))]
        out_p += [dict(mesh=p, color=grey, name=T('Stecker')) for p in pins]
    return dict(out, parts=out_p, facts=facts, notes=notes, halves=(A1, A2), ring=ring, pins=pins, pin=(s, depth, plen, zs), seat=(rt, rb, zr0, zr1))


def rb_at(rt, zr1, z):
    """Radius des Ringsitzes auf der Hoehe z"""
    return rt + TAPER * (zr1 - z)


def pts_z(pts, r):
    """Hoehe des Bodens beim Radius r (Bogen: der Rand liegt hoeher als die Mitte)"""
    for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
        if x0 <= r <= x1 and x1 > x0:
            return z0 + (z1 - z0) * (r - x0) / (x1 - x0)
    return 0.0
