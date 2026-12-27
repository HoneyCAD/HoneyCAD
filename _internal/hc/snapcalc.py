# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Steckverbinder (seit 0.187.0) - Rechnung ohne Tk fuer den Generator-Baukasten (hc.mechgen, Fenster hc.mechmode).

Neun Bauarten: Rastbolzen, Rasthaken (auch doppelseitig), Steckschnalle, Tannenbaumclip, Spreizniet, Gehaeusestecker, Druckknopf,
Bajonettverschluss, Schiebeverbinder (Schwalbenschwanz, T-Profil, Puzzle).

Gemeinsamer Aufbau: A = Stecker, S = Aussparung (schon um die Toleranz groesser), B = Gegenstueck = Klotz minus S. Damit passt das
Gegenstueck immer, und S laesst sich allein als Loch-Form ablegen, um den Verbinder in eigene Teile einzubauen (parts = 'cut').
Zusammengesteckt liegen A und B in denselben Koordinaten: Fuge bei z = 0, eingesteckt wird nach +z (Steckschnalle, Gehaeusestecker: nach +y).
Toleranz: rundum so viel Luft, laengs der Steckrichtung zusammen einmal (vorn und hinten je die Haelfte).

Alles Federnde ist so gelegt, dass es sich in der Druckebene biegt (Schichten laengs des Arms) - quer zu den Schichten braeche es.
Dehnung: Biegebalken (Dehnung am Fuss, auch bei duenner werdendem Arm), Einsteckkraft ueber Schraege und Reibung - Formeln wie im
Leitfaden "Snap-Fit Joints for Plastics" (Bayer MaterialScience). Grenzwerte: LIMIT, Herkunft in Claude-Context/WISSEN/Steckverbinder.md.
"""
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from . import springcalc as sp
from .gearcalc import MechError
from .i18n import T

STYLES = ('cn_pin', 'cn_hook', 'cn_buckle', 'cn_fir', 'cn_rivet', 'cn_plug', 'cn_button', 'cn_bayonet', 'cn_slide')
LABEL = {'cn_pin': 'Rastbolzen', 'cn_hook': 'Rasthaken', 'cn_buckle': 'Steckschnalle', 'cn_fir': 'Tannenbaumclip', 'cn_rivet': 'Spreizniet',
         'cn_plug': 'Gehäusestecker', 'cn_button': 'Druckknopf', 'cn_bayonet': 'Bajonettverschluss', 'cn_slide': 'Schiebeverbinder'}
LAYOUT = [('print', 'Zum Drucken'), ('open', 'Auseinander'), ('mesh', 'Eingesteckt')]
PARTS = [('both', 'Beide Teile'), ('a', 'Nur Stecker'), ('b', 'Nur Gegenstück'), ('cut', 'Aussparung (Loch)')]
PARTS_CAR = [('a', 'Nur der Clip'), ('both', 'Mit Probeplatte'), ('cut', 'Aussparung (Loch)')]
PARTS_TWO = [('both', 'Beide Teile'), ('a', 'Nur Stecker'), ('b', 'Nur Gegenstück')]
SEATS = [('through', 'Loch geht durch'), ('blind', 'Im Teil versteckt')]
FINGERS = [(2, 'Zwei Finger'), (4, 'Vier Finger')]
ARMS = [(1, 'Einer federt'), (2, 'Beide federn')]
BASES = [('plate', 'Mit Fußplatte'), ('double', 'Nach beiden Seiten')]
STRAPS = [('adj', 'Verstellbar'), ('sewn', 'Fest vernäht')]
PROFILES = [('dove', 'Schwalbenschwanz'), ('tee', 'T-Profil'), ('round', 'Puzzle (rund)')]
MAT_ORDER = ['pla', 'petg', 'abs', 'pa', 'pc', 'tpu']
LIMIT = {'pla': (2.1, 1.3), 'petg': (3.6, 2.1), 'abs': (2.5, 1.5), 'pa': (4.0, 2.4), 'pc': (4.0, 2.4), 'tpu': (25.0, 15.0)}      # Dehnung in %: einmal, oft
MU = 0.45                       # Reibung Kunststoff auf Kunststoff (Leitfaden: 0,3 bis 0,6 je nach Werkstoff)
SEG = (40, 64, 96, 144)         # Ecken eines vollen Kreises nach Feinheit
C45 = math.sqrt(0.5)
_num = gc._num


# ---------------------------------------------------------------- Helfer: Flaechen und Koerper
def _cs(pts):
    return mf.CrossSection([[(float(x), float(y)) for x, y in pts]], mf.FillRule.NonZero)


def _rect(x0, y0, x1, y1):
    return _cs([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _sum(parts):
    return mf.CrossSection.batch_boolean(list(parts), mf.OpType.Add)


def _union(parts):
    return mf.Manifold.batch_boolean(list(parts), mf.OpType.Add)


def _soft(cs, r, seg):
    """Aussenecken einer Flaeche mit Radius r runden"""
    return cs.offset(-r, mf.JoinType.Miter, 4.0).offset(r, mf.JoinType.Round, 2.0, seg) if r > 0.02 else cs


def _rev(pts, seg):
    """Drehkoerper um z aus dem Zug (Radius, z)"""
    return mf.Manifold.revolve(_cs(pts), seg)


def _blade(cs, b, y0=None):
    """Flaeche in (x, z), Dicke b laengs y (von selbst mittig)"""
    y0 = -b / 2.0 if y0 is None else y0
    return mf.Manifold.extrude(cs, b).transform(np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, y0 + b], [0.0, 1.0, 0.0, 0.0]]))


def _lay(M):
    """Hinlegen: was bei y am kleinsten ist, liegt auf der Platte"""
    return M.transform(np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0], [0.0, 1.0, 0.0, 0.0]]))


def _box(x0, x1, y0, y1, z0, z1):
    return mf.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def _inset(P, c):
    """Zug um c nach innen versetzen, Ecke fuer Ecke (gleich viele Ecken)"""
    P = np.asarray(P, dtype=np.float64)
    e = np.roll(P, -1, axis=0) - P
    e /= np.maximum(np.linalg.norm(e, axis=1), 1e-12)[:, None]
    n = np.stack([-e[:, 1], e[:, 0]], axis=1)
    m = np.roll(n, 1, axis=0)
    return P + c * (n + m) / np.maximum(1.0 + (n * m).sum(axis=1), 0.2)[:, None]


def _loft(rings):
    """Koerper zwischen Umrissen mit gleicher Eckenzahl: rings = [(z, [Zug, ...]), ...]; None = nicht aufbaubar"""
    n = sum(len(p) for p in rings[0][1])
    V = np.concatenate([np.column_stack([np.concatenate([np.asarray(p, dtype=np.float64) for p in polys]), np.full(n, float(z))]) for z, polys in rings])
    F = []
    for k in range(len(rings) - 1):
        o = 0
        for p in rings[0][1]:
            i = np.arange(len(p))
            j = (i + 1) % len(p)
            a, b, c, d = k * n + o + i, k * n + o + j, (k + 1) * n + o + j, (k + 1) * n + o + i
            F += [np.stack([a, b, c], axis=1), np.stack([a, c, d], axis=1)]
            o += len(p)
    cap = lambda polys: np.asarray(mf.triangulate([np.asarray(p, dtype=np.float64) for p in polys]))      # noqa: E731
    F += [cap(rings[0][1])[:, ::-1], cap(rings[-1][1]) + (len(rings) - 1) * n]
    M = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(V), tri_verts=np.ascontiguousarray(np.concatenate(F), dtype=np.uint64)))
    return None if M.is_empty() or M.status() != mf.Error.NoError or M.volume() <= 0.0 else M


def _stack(cs, levels):
    """Koerper aus einer Flaeche in mehreren Hoehen, je um c nach innen versetzt: levels = [(z, c), ...] - so entstehen Fasen und
    schraege Waende. Wo eine Fase nicht passt, bleibt sie weg."""
    cs = cs.simplify(2e-3)
    polys = [np.asarray(p) for p in cs.to_polygons()]
    ok = True
    for c in {c for _z, c in levels if abs(c) > 1e-9}:
        q = mf.CrossSection([_inset(p, c) for p in polys], mf.FillRule.Positive)
        ok = ok and abs(q.area() - cs.offset(-c, mf.JoinType.Miter, 4.0).area()) < 0.01 * abs(cs.area()) and q.num_vert() >= 3
    if not ok:
        return mf.Manifold.extrude(cs, levels[-1][0] - levels[0][0]).translate((0.0, 0.0, levels[0][0]))
    M = _loft([(z, [_inset(p, c) for p in polys]) for z, c in levels])
    return M if M is not None else mf.Manifold.extrude(cs, levels[-1][0] - levels[0][0]).translate((0.0, 0.0, levels[0][0]))


def _slab(cs, z0, z1, c=0.0):
    """Platte mit gefasten Kanten oben und unten (c < 0: Loch, das sich nach aussen weitet)"""
    if abs(c) < 1e-9:
        return mf.Manifold.extrude(cs, z1 - z0).translate((0.0, 0.0, z0))
    return _stack(cs, [(z0, c), (z0 + abs(c), 0.0), (z1 - abs(c), 0.0), (z1, c)])


def _corner(x, z, r, sx, sz, n=8):
    """Ausrundung einer Innenecke bei (x, z), sie fuellt nach sx, sz (je +1 oder -1)"""
    a = np.linspace(math.pi, 1.5 * math.pi, n + 1)
    arc = [(x + sx * (r + r * math.cos(t)), z + sz * (r + r * math.sin(t))) for t in a]
    return _cs([(x - sx * 0.05, z - sz * 0.05), (x - sx * 0.05, z + sz * r)] + arc + [(x + sx * r, z - sz * 0.05)])


def _fill(cs, r, x0, x1, z0, z1, seg):
    """Innenecken mit Radius r ausrunden, nur im Fenster x0..x1, z0..z1"""
    return cs + (cs.offset(r, mf.JoinType.Round, 2.0, 2 * seg).offset(-r, mf.JoinType.Round, 2.0, 2 * seg) ^ _rect(x0, z0, x1, z1)) if r > 0.05 else cs


# ---------------------------------------------------------------- Helfer: Biegung
def _section(cs):
    """Querschnitt, der sich in x biegt -> (Flaechentraegheitsmoment, groesster Randabstand vom Schwerpunkt)"""
    A = Sx = Sxx = 0.0
    lo, hi = 1e9, -1e9
    for p in cs.to_polygons():
        p = np.asarray(p)
        q = np.roll(p, -1, axis=0)
        k = p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]
        A += k.sum() / 2.0
        Sx += ((p[:, 0] + q[:, 0]) * k).sum() / 6.0
        Sxx += ((p[:, 0] ** 2 + p[:, 0] * q[:, 0] + q[:, 0] ** 2) * k).sum() / 12.0
        lo, hi = min(lo, p[:, 0].min()), max(hi, p[:, 0].max())
    if A <= 1e-9:
        return 0.0, 1.0
    m = Sx / A
    return Sxx - A * m * m, max(hi - m, m - lo)


def _beam(L, y, E, I, c):
    """Einseitig eingespannter Arm, Ende um y ausgelenkt; I, c = Werte oder Funktionen der Strecke s vom Fuss. -> (Dehnung, Kraft)"""
    s = (np.arange(120) + 0.5) * L / 120.0
    Is = np.array([I(v) for v in s]) if callable(I) else np.full(120, float(I))
    cc = np.array([c(v) for v in s]) if callable(c) else np.full(120, float(c))
    P = y * E / float(((L - s) ** 2 / Is).sum() * L / 120.0)
    return float((P * (L - s) * cc / (E * Is)).max()), P


def _taper(L, y, E, b, h0, h1):
    """Rechteckiger Arm der Breite b, Dicke h0 am Fuss, h1 am Ende"""
    h = lambda s: h0 + (h1 - h0) * s / L       # noqa: E731
    return _beam(L, y, E, lambda s: b * h(s) ** 3 / 12.0, lambda s: h(s) / 2.0)


def bend_line(L, y, z):
    """Biegelinie eines Arms: Auslenkung an der Stelle z, wenn das Ende L um y ausgelenkt ist (dahinter gerade weiter)"""
    z = np.maximum(0.0, np.asarray(z, dtype=np.float64))
    k = np.minimum(z, L)
    return y * (k * k * (3.0 * L - k) / (2.0 * L ** 3) + 1.5 * np.maximum(0.0, z - L) / L)


def _push(P, deg):
    """Kraft laengs der Steckrichtung an einer Schraege deg gegen die Steckrichtung; None = sperrt"""
    t = math.tan(math.radians(min(89.9, deg)))
    k = 1.0 - MU * t
    return None if k < 0.25 else P * (MU + t) / k


NOTCH = 1.2                     # Zuschlag fuer die Kerbe am Fuss des Arms (gegen die Scheibenrechnung hc.hookfem abgeglichen)
SOFT = 45.0                     # N: dicker werden Federarme von selbst nicht, sonst laesst es sich kaum noch von Hand stecken


def _E(d):
    return sp.MAT[d['mat']][1]


def _aim(d):
    """Dehnung, auf die von selbst ausgelegt wird: haelt haeufiges Stecken aus"""
    return 0.0095 * LIMIT[d['mat']][1]


def _judge(d, eps, facts, notes, tip):
    once, often = LIMIT[d['mat']]
    facts.append((T('Dehnung beim Einrasten'), T('%s %% (Richtwert %s: %s %% für oft, %s %% für einmal)')
                  % (_num(100.0 * eps, 1), T(sp.MAT[d['mat']][0]), _num(often, 1), _num(once, 1))))
    if 100.0 * eps > once + 0.05:
        notes.append(T('Zu stark gebogen, das bricht wahrscheinlich beim ersten Stecken.') + ' ' + tip)
    elif 100.0 * eps > often + 0.05:
        notes.append(T('Hält nur wenige Male Stecken aus.') + ' ' + tip)


def _force(facts, F, back=None):
    v = lambda x: _num(x, 0) if x >= 9.5 else _num(x, 1)       # noqa: E731
    s = T('rund %s N') % v(F)
    if back is not None:
        s += T(', Lösen rund %s N') % v(back)
    facts.append((T('Kraft beim Einstecken'), s))


def _catch(lip, tol):
    if lip - tol < 0.1 - 1e-9:
        raise MechError(T('Die Raste steht nicht weit genug über: Sie muss mindestens 0.1 mm größer sein als die Toleranz.'))


def _tone(color, k=0.62):
    """Zweite Farbe fuer die Vorschau: heller, bei hellen Farben dunkler"""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    hell = sum(c) > 480
    return '#%02x%02x%02x' % tuple(int(round(v * k)) if hell else int(round(255 - (255 - v) * k)) for v in c)


def _out(d, A, B, S, facts, notes, names=None, along=(0.0, 0.0, 1.0), apart=None, seen=None, extra=(), flex=None):
    """Ergebnis fuer hc.mechgen. A, B = (eingesteckt, zum Drucken gelegt); seen = Stecker, wie er eingesteckt aussieht (gebogen);
    extra = weitere Teile (Lage eingesteckt, gelegt, Name, gehoert zum Stecker?); flex = Federarme fuer die Pruefung: Achse der Arme,
    Fuss, Laenge, noetiger Weg am Ende, Grenze in x, ab der ein Arm federt, und ob es zwei sind (4 = vier Finger)"""
    mode, lay, tol = d['parts'], d.get('layout', 'print'), float(d['tol'])
    names = names or (T('Steckteil'), T('Gegenstück'))
    if mode == 'cut':
        S = S.rotate((0.0, 180.0, 0.0)) if along[2] else S.rotate((-90.0, 0.0, 0.0))
        parts = [dict(mesh=S, flat=S, color=d['color'], name=T('Aussparung'))]
        notes.append(T('Das ist ein Loch-Objekt: mit der Oberseite bündig an die Fläche deines Teils setzen und beides gruppieren. Die Toleranz ist schon drin.'))
    else:
        bb = A[0].bounding_box()
        k = [bb[i + 3] - bb[i] for i in range(3)]
        far = (sum(a * b for a, b in zip(along, k)) + 6.0) if apart is None else apart
        go = far if lay == 'open' else tol / 2.0
        move = tuple(go * a for a in along)
        c2 = _tone(d['color'])
        parts = []
        if mode in ('both', 'a'):
            parts.append(dict(mesh=seen if seen is not None and lay == 'mesh' else A[0], flat=A[1], color=d['color'], name=names[0]))
            parts += [dict(mesh=m if len(x) < 2 or lay != 'open' else m.translate(tuple(x[1])), flat=f, color=c2, name=n)
                      for m, f, n, own, *x in extra if own]
        if mode in ('both', 'b') and B is not None:
            parts.append(dict(mesh=B[0].translate(move), flat=B[1], color=c2, name=names[1]))
            parts += [dict(mesh=m.translate(tuple(-v for v in move)), flat=f, color=c2, name=n) for m, f, n, own, *_x in extra if not own]
    if lay == 'print':                                           # auch ein einzelnes Teil liegt so, wie es gedruckt wird
        for p in parts:
            p['mesh'] = p['flat']
    return dict(parts=parts, facts=facts, notes=notes, pieces=(A[0], B[0] if B is not None else None, S), flex=flex)


# ---------------------------------------------------------------- Rastbolzen
def _shoulder(L, tol, lip, ret):
    """Hoehe der Rastschulter am Schaft und am Rand. Die Fuge hat laengs zusammen genau einmal die Toleranz Luft."""
    k = 0.0 if ret >= 89.9 else 1.0 / math.tan(math.radians(ret))
    z1 = L + tol - tol * k
    return z1, z1 + lip * k, k


def pin(d):
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    r, L, lip, n, lie = d['d'] / 2.0, float(d['grip']), float(d['lip']), int(d['fingers']), bool(d['lie']) and int(d['fingers']) == 2
    _catch(lip, tol)
    y = lip - tol
    z1, z2, k = _shoulder(L, tol, lip, d['ret'])
    z3 = z2 + max(0.4, 0.04 * r)
    rt = 0.72 * r
    z4 = z3 + (r + lip - rt) / math.tan(math.radians(d['lead']))
    f = C45 * r                                                  # liegend: unten so weit abgeflacht, dass nichts steiler als 45 Grad ueberhaengt
    low = max(1.0, 0.1 * r) if d['base'] else max(1.5, 0.3 * r)
    E = _E(d)

    def finger(s, z0):
        """-> Dehnung, Kraft je Finger, Weg der Spitze"""
        cs = mf.CrossSection.circle(r, seg)
        if lie:
            cs = cs ^ _rect(-2.0 * r, -f, 2.0 * r, 2.0 * r)
        cs = cs ^ (_rect(s / 2.0, -2.0 * r, 2.0 * r, 2.0 * r) if n == 2 else _rect(s / 2.0, s / 2.0, 2.0 * r, 2.0 * r))
        if n == 4:
            cs = cs.rotate(-45.0)
        I, c = _section(cs)
        arm = z2 - z0 - s / 2.0
        if I < 1e-6 or arm < 0.3:
            return 9.9, 0.0, 9.9
        e, P = _beam(arm, y, E, I, c)
        return NOTCH * e, P, y * (1.0 + 1.5 * (z4 - z2) / arm)

    def room(s, z0):
        return s / 2.0 - finger(s, z0)[2] / (1.0 if n == 2 else math.sqrt(2.0)) - 0.1
    want = _aim(d)
    s_max = max(0.8, 2.0 * r - max(2.4, 0.2 * r) if n == 2 else math.sqrt(2.0) * (r - max(1.4, 0.12 * r)))      # die Finger bleiben mindestens 1,2 mm dick
    if d['slot'] > 0.0:
        s = min(float(d['slot']), s_max)
        if s < d['slot'] - 0.05:
            notes.append(T('Der Schlitz ist auf %s mm Breite begrenzt, sonst bleibt von den Fingern nichts übrig.') % _num(s, 1))
    else:
        s = max(0.8, 0.12 * r)
        while s < s_max and (room(s, low) < 0.0 or finger(s, low)[0] > want or _push(n * finger(s, low)[1], d['lead']) > SOFT):
            s += 0.1
        s = min(s, s_max)
    if d['slot_l'] > 0.0:
        z0 = max(low, z4 - float(d['slot_l']))
        if z4 - d['slot_l'] < low - 1e-6:
            notes.append(T('Der Schlitz ist auf %s mm begrenzt.') % _num(z4 - low, 1))
    else:
        z0 = low
        for q in np.linspace(z2 - 0.6 * s - 0.3, low, 60):       # so kurz wie moeglich: der Schaft bleibt unten voll
            if finger(s, q)[0] <= want and room(s, q) >= 0.0 and _push(n * finger(s, q)[1], d['lead']) <= SOFT:
                z0 = max(low, float(q))
                break
    eps, P, tip = finger(s, z0)
    if room(s, z0) < -0.1:
        notes.append(T('Der Schlitz ist zu schmal: Die Finger stoßen aneinander, bevor der Bolzen durchpasst.'))
    edge = min(0.4, 0.1 * r)
    A = _rev([(0.0, 0.0), (r + edge, 0.0), (r, edge), (r, z1), (r + lip, z2), (r + lip, z3), (rt, z4), (0.0, z4)], seg)
    # der Kopf passt nach dem Zusammendruecken auch seitlich durchs Loch: je Finger ein Kreis so gross wie der Schaft, um den Ueberstand versetzt
    way = [(lip, 0.0), (-lip, 0.0)] if n == 2 else [(sx * lip * C45, sy * lip * C45) for sx in (1.0, -1.0) for sy in (1.0, -1.0)]
    lobe = _sum([mf.CrossSection.circle(r, seg).translate(v) ^ (_rect(0.0, -99.0, 99.0, 99.0) if n == 2 else _rect(0.0, 0.0, 99.0, 99.0)).scale(
        (1.0 if v[0] > 0 else -1.0, 1.0 if v[1] >= 0 else -1.0)) for v in way])
    A = A.trim_by_plane((0.0, 0.0, -1.0), -z1) + (A.trim_by_plane((0.0, 0.0, 1.0), z1 - 0.05) ^ _slab(lobe, z1 - 1.0, z4 + 1.0))
    R = max(d['base_d'] / 2.0, r + edge)
    if d['base']:
        t, c = float(d['base_t']), min(0.5, 0.25 * d['base_t'])
        A = _union([A, _rev([(0.0, -t), (R - c, -t), (R, c - t), (R, 0.0), (0.0, 0.0)], seg)])
    for w in ((0.0,) if n == 2 else (0.0, 90.0)):
        cut = _sum([_rect(-s / 2.0, z0 + s / 2.0, s / 2.0, z4 + 1.0), mf.CrossSection.circle(s / 2.0, max(16, seg // 2)).translate((0.0, z0 + s / 2.0))])
        A = A - _blade(cut, 2.4 * (r + lip)).rotate((0.0, 0.0, w))
    if lie:
        A = A.trim_by_plane((0.0, 1.0, 0.0), -f)
    # ---- Aussparung: Loch, Rastkante, Kammer fuer den Kopf
    h, wall = r + tol, float(d['wall'])
    c, rc = min(0.6, 0.3 * L), r + lip + tol
    zc = z3 + 1.5 * tol
    zr = zc + (rc - rt - tol) / math.tan(math.radians(d['lead']))
    zr = max(zr, z4 + 2.0 * tol)
    pts = [(0.0, 0.0), (h + c, 0.0), (h, c), (h, L), (rc, L + lip * k), (rc, zc), (rt + tol, zr)]
    top = zr
    if rt + tol > 3.0:                                           # grosses Dach: Kegel unter 45 Grad statt einer langen Bruecke
        top = zr + rt + tol - 3.0
        pts.append((3.0, top))
    S = _rev(pts + [(0.0, top)], seg)
    if d['seat'] == 'blind':
        B = mf.Manifold.cylinder(top + max(1.0, 0.7 * wall), rc + wall, rc + wall, seg) - S
    else:
        wall = max(wall, lip + 0.4)
        B = mf.Manifold.cylinder(L, h + wall, h + wall, seg) - S
    W = _push(n * P, d['lead'])
    facts += [(T('Loch im Gegenstück'), 'Ø %s mm' % _num(2.0 * h, 2)), (T('Kopf'), T('Ø %s mm, rastet %s mm ein') % (_num(2.0 * (r + lip), 2), _num(y, 2))),
              (T('Schlitz'), T('%s mm breit, %s mm tief') % (_num(s, 1), _num(z4 - z0, 1)))]
    _judge(d, eps, facts, notes, T('Längerer Bolzen, breiterer Schlitz oder kleinerer Überstand helfen.'))
    back = _push(n * P, d['ret'])
    _force(facts, W, back)
    if back is None:
        facts.append((T('Lösen'), T('nur durch Zusammendrücken der Finger')))
    facts.append((T('Drucklage'), T('Bolzen liegt auf der abgeflachten Seite, ohne Stützen') if lie else T('Bolzen steht, die Schichten liegen quer zu den Fingern')))
    if n == 2 and not lie:
        notes.append(T('Stehend gedruckt brechen die Finger leicht zwischen den Schichten ab. Besser liegend drucken.'))
    return _out(d, (A, _lay(A) if lie else A), (B, B), S, facts, notes, (T('Rastbolzen'), T('Hülse')), flex=(2, z0 + s / 2.0, z2 - z0 - s / 2.0, y, 0.0, n))


# ---------------------------------------------------------------- Rasthaken
def hook(d):
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    L, u, b, two, double = float(d['grip']), float(d['lip']), float(d['width']), int(d['count']) == 2, d['base'] == 'double'
    _catch(u, tol)
    y, E = u - tol, _E(d)
    z1, z2, k = _shoulder(L, tol, u, d['ret'])
    z3 = z2 + max(0.5, 0.2 * u)
    zr = min(1.5, 0.25 * L) if double else 0.0                   # Fuss des Arms: Fussplatte oder halber Steg in der Mitte
    arm = z2 - zr

    def calc(h):
        e, P = _taper(arm, y, E, b, h, 0.6 * h)
        return NOTCH * e, P
    h = float(d['arm_t'])
    if h <= 0.0:
        h = 0.8
        while h < min(6.0, arm / 4.0) and calc(h + 0.1)[0] <= _aim(d) and _push((2.0 if two else 1.0) * calc(h + 0.1)[1], d['lead']) <= SOFT:
            h += 0.1
    eps, P = calc(h)
    ht = 0.6 * h
    z4 = z3 + (u + 0.4 * ht) / math.tan(math.radians(d['lead']))
    tip = y * (1.0 + 1.5 * (z4 - z2) / arm)
    g = max(0.8, 2.0 * tip + 0.3 if two else tip + 0.3)          # Platz zum Federn
    X = g / 2.0 + h if two else (h + g + 1.4 * h) / 2.0          # Aussenseite des Arms
    rin, edge = min(0.6 * h, 0.45 * g), 0.0 if double else min(0.4, 0.3 * h)

    def side(zz):
        """Arm auf der Seite +x"""
        p = [(X - h, zz - 0.02), (X, zz - 0.02), (X, z1), (X + u, z2), (X + u, z3), (X - 0.4 * ht, z4), (X - ht, z4), (X - ht, z2)]
        return _sum([_cs(p), _cs([(X - 0.05, zz - 0.02), (X + edge, zz - 0.02), (X, zz + edge), (X - 0.05, zz + edge)])])
    if two:
        body = _sum([side(zr), side(zr).mirror((1.0, 0.0))])
    else:                                                        # starrer Steg im Ruecken: haelt den Haken an der Kante
        w, zp = 1.4 * h, max(zr + 1.0, L - max(0.3, 0.05 * L))
        e = min(0.5, 0.3 * w)
        body = _sum([side(zr), _cs([(-X, zr - 0.02), (w - X, zr - 0.02), (w - X, zp - e), (w - X - e, zp), (e - X, zp), (-X, zp - e)])])
    body = _fill(_sum([body, _rect(-X, zr - 1.0, X, zr)]), rin, 0.1 - X, X - 0.1, zr - 0.5, zr + 3.0 * rin, seg) ^ _rect(-99.0, zr - 0.02, 99.0, 999.0)
    # ---- Aussparung
    c = min(0.6, 0.3 * L)
    xr, xl = X + tol, -X - tol
    zt = z4 + 2.0 * tol
    pr = [(0.0, -0.0), (xr + c, 0.0), (xr, c), (xr, L), (xr + u, L + u * k), (xr + u, zt), (0.0, zt)]
    pl = [(-x, z) for x, z in pr] if two else [(0.0, 0.0), (xl - c, 0.0), (xl, c), (xl, zt), (0.0, zt)]
    S = _blade(_sum([_cs(pr), _cs(pl)]), b + 2.0 * tol)
    wall = float(d['wall'])
    x0, x1 = xl - (u if two else 0.0) - wall, xr + u + wall
    yb = b / 2.0 + tol + wall
    H = zt + max(1.0, 0.7 * wall) if d['seat'] == 'blind' else L
    B = _slab(_soft(_rect(x0, -yb, x1, yb), min(2.0, wall), seg), 0.0, H) - S
    if double:
        up = _sum([body, _rect(-X, -0.02, X, zr)])
        A = _blade(_sum([up, up.mirror((0.0, 1.0))]), b)
        extra = [(B.rotate((180.0, 0.0, 0.0)), B, T('Gegenstück 2'), False)]
    else:
        t, m = float(d['base_t']), float(d['base_m'])
        A = _blade(_sum([body, _rect(-X - m, -t, X + m, 0.0)]), b)
        extra = []
    W = _push((2.0 if two else 1.0) * P, d['lead'])
    back = _push((2.0 if two else 1.0) * P, d['ret'])
    facts += [(T('Öffnung im Gegenstück'), '%s × %s mm' % (_num(xr - xl, 2), _num(b + 2.0 * tol, 2))),
              (T('Federarm'), T('%s mm dick am Fuß, %s mm am Ende, rastet %s mm ein') % (_num(h, 1), _num(ht, 1), _num(y, 2)))]
    _judge(d, eps, facts, notes, T('Längerer oder dünnerer Arm oder kleinerer Überstand helfen.'))
    _force(facts, W, back)
    if back is None:
        facts.append((T('Lösen'), T('nur durch Zurückdrücken der Haken')))
    facts.append((T('Drucklage'), T('Haken liegt flach, ohne Stützen')))
    if d['seat'] == 'blind':
        span = min(xr - xl + u, b + 2.0 * tol)
        facts.append((T('Gegenstück'), T('mit der Öffnung nach unten drucken, die Decke überbrückt %s mm') % _num(span, 1)))
        if span > 15.0:
            notes.append(T('So weite Decken hängen beim Drucken durch: schmaler machen oder „Loch geht durch“ wählen.'))
    if h < 0.8:
        notes.append(T('Unter 0.8 mm druckt der Arm mit nur einer Linie und bricht leicht.'))
    names = (T('Doppelclip') if double else T('Rasthaken'), T('Gegenstück 1') if double else T('Gegenstück'))
    return _out(d, (A, _lay(A)), (B, B), S, facts, notes, names, extra=extra, flex=(2, zr, arm, y, 0.0 if two else X - h - 0.5 * g, 2 if two else 1))


# ---------------------------------------------------------------- Steckschnalle
def buckle(d):
    """Eingesteckt wird nach +y, beide Haelften liegen flach. Zwei Federarme laufen in zwei Kanaelen; der Mittelsteg zwischen ihnen haelt
    Boden und Deckel zusammen, traegt die Decke beim Druck und stoppt die Arme, bevor sie zu weit gedrueckt werden."""
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    W, ts, H, sw, tw, E = float(d['strap']), float(d['strap_t']), float(d['thick']), float(d['wall']), float(d['cover']), _E(d)
    Xi = W / 2.0 + 0.5                                           # Kanaele innen, das Band hat links und rechts 0,5 mm Luft
    Xo = Xi + sw
    u = min(float(d['lip']), sw - 0.2)
    if u < d['lip'] - 1e-6:
        notes.append(T('Die Raste ist auf %s mm begrenzt, mehr verdeckt die Seitenwand nicht.') % _num(u, 1))
    _catch(u, tol)
    g = 4.0                                                      # starrer Fuss: fuehrt den Stecker im Kanal
    out = Xi - tol                                               # Aussenseite der Arme
    travel = u + 0.5                                             # so weit lassen sich die Arme druecken, dann Anschlag

    def plan(La):
        h = float(d['arm_t'])
        if h <= 0.0:
            h = 1.4
            while h < min(4.0, 0.3 * Xi) and _taper(La, travel, E, H, h + 0.1, 0.65 * (h + 0.1))[0] <= _aim(d):
                h += 0.1
        return h, _taper(La, travel, E, H, h, 0.65 * h)
    La = float(d['arm_l'])
    if La <= 0.0:
        La = 14.0
        while La < 45.0 and (plan(La)[0] < min(2.4, 0.22 * Xi) or plan(La)[1][0] > _aim(d)):
            La += 0.5
    h, (eps, P) = plan(La)
    ht = 0.65 * h
    ys = g + La                                                  # Rastschulter
    pad = max(6.0, min(9.0, 0.3 * W))                            # Drueckflaeche
    lead = math.tan(math.radians(30.0))
    drop = min(1.2, 0.5 * ht)
    yt = ys + pad + (u + tol + drop) / lead                      # Spitze
    bw = max(h + 1.6, 0.42 * Xi, ht + float(bend_line(La, u, yt - g)) + 0.3)     # Breite des Fusses: die gebogenen Spitzen passen durch den Mund
    # ---- Mittelsteg: laeuft genau so weit weg, wie sich der Arm biegen darf
    inner = lambda q: out - (h + (ht - h) * np.clip((np.asarray(q) - g) / La, 0.0, 1.0))      # noqa: E731
    yy = np.concatenate([[g + 0.01], np.linspace(g + 1.0, yt + 0.6, 24)])
    isl = np.minimum(out - bw - tol, inner(yy) - bend_line(La, travel, yy - g) - 0.15)
    if isl.min() < 0.8:
        raise MechError(T('Für dieses schmale Band sind die Arme zu lang oder die Raste ist zu groß. Beides kleiner machen oder ein breiteres Band wählen.'))
    m0 = float(out - bw - tol)
    yc = yt + 0.6                                                # Ende der Kanaele
    # ---- Stecker
    head = [(out - ht, ys), (out, ys), (Xi + u - 0.3, ys), (Xi + u, ys + 0.4), (Xi + u, ys + pad - 1.0), (Xi + u - 0.35, ys + pad), (out - drop, yt), (out - ht, yt - 0.3)]
    arm = _sum([_cs([(out - h, g - 0.05), (out, g - 0.05), (out, ys + 0.1), (out - ht, ys + 0.1)]), _cs(head),
                ])
    foot = _cs([(out - bw + 0.4, 0.0), (out - bw, 0.0), (out - bw, g - 0.6), (out - bw + 0.6, g), (out, g), (out, 0.0)])
    side = _fill(_sum([arm, _rect(out - bw, -0.05, out, 0.5), foot]), min(1.5, 0.8 * h), out - bw, out - 0.1, g - 0.3, g + 5.0, seg)
    sl = 2.0 * ts + 1.0                                          # Schlitz fuer das Band
    bar = max(3.5, 0.16 * W)

    def strap(mode, y0, sg):
        """Gurtteil ab y0 in Richtung sg: -> (Laenge, Schlitze)"""
        s1 = y0 + sg * 2.5
        rows = [s1] if mode == 'sewn' else [s1, s1 + sg * (sl + bar)]
        rects = [_soft(_rect(-Xi, min(q, q + sg * sl), Xi, max(q, q + sg * sl)), 0.45 * sl, seg) for q in rows]
        return abs(rows[-1] + sg * (sl + bar) - y0), _sum(rects)
    la, ca = strap(d['strap_a'], 0.0, -1.0)
    base = _soft(_rect(-Xo, -la, Xo, 0.0), min(3.0, sw), seg)
    base = _sum([base, _rect(-Xo + 0.6, -2.0, Xo - 0.6, 0.0)])
    ch = min(0.5, 0.12 * H)
    A = _slab(_sum([base - ca, side, side.mirror((1.0, 0.0))]), 0.0, H, ch)
    A = A - _slab(ca, -0.01, H + 0.01, -min(0.8, 0.2 * H))
    # ---- Gegenstueck
    y0w, y1w = ys - tol, ys + pad + (u + tol) / lead + 0.5       # Fenster
    lb, cb = strap(d['strap_b'], yc + 0.5, 1.0)
    ye = yc + 0.5 + lb
    zlo, zhi = -tol - tw, H + tol + tw
    body = _slab(_soft(_rect(-Xo, 0.0, Xo, ye), min(3.0, sw), seg), zlo, zhi, min(0.8, 0.4 * tw))
    mid = [(m0, -1.0), (m0, g)] + [(float(v), float(q)) for q, v in zip(yy, isl)] + [(float(isl[-1]), yc)]
    e = 0.4                                                      # Einfuehrung am Mund
    room = _cs([(m0 - e, -0.01), (Xi + e, -0.01), (Xi, e), (Xi, yc)] + mid[1:][::-1] + [(m0, e)])
    room = _sum([room, _rect(Xi - 0.02, y0w, Xo + 1.0, y1w)])
    S = _slab(_sum([room, room.mirror((1.0, 0.0))]), -tol, H + tol)
    dip = min(3.5, Xi - float(isl[0]) - 1.0, 0.3 * Xi)           # Griffmulde: die Finger druecken tief genug
    rad = ((y1w - y0w) ** 2 / 4.0 + (sw + dip) ** 2) / (2.0 * (sw + dip))
    ym = 0.5 * (y0w + y1w)
    dent = mf.CrossSection.circle(rad, 2 * seg).translate((Xo - sw - dip + rad, ym)) ^ _rect(0.0, y0w, Xo + 1.0, y1w)
    dent = _sum([dent, _rect(Xo - 0.3, y0w, Xo + 1.0, y1w)])
    # Ueber dem Fenster fehlt aussen die Wand: ein Rest der Decke hinge dort beim Druck frei. Oben ist die Mulde deshalb bis zum Mittelsteg offen
    lid = _sum([_soft((room ^ _rect(0.0, y0w, Xo + 9.0, y1w)).offset(-0.03, mf.JoinType.Miter), 1.0, seg), _rect(Xi, y0w, Xo + 1.0, y1w)])
    B = body - S - _slab(_sum([dent, dent.mirror((1.0, 0.0))]), zlo - 0.01, zhi + 0.01) - _slab(_sum([lid, lid.mirror((1.0, 0.0))]), H, zhi + 0.01) - _slab(cb, zlo - 0.01, zhi + 0.01, -min(1.0, 0.4 * tw))
    facts += [(T('Größe zusammengesteckt'), '%s × %s × %s mm' % (_num(2.0 * Xo, 1), _num(la + ye, 1), _num(zhi - zlo, 1))),
              (T('Schlitz für das Band'), '%s × %s mm' % (_num(2.0 * Xi, 1), _num(sl, 1))),
              (T('Federarme'), T('%s mm lang, %s mm dick am Fuß, rasten %s mm ein') % (_num(La, 1), _num(h, 1), _num(u, 1)))]
    _judge(d, eps, facts, notes, T('Längere oder dünnere Arme oder eine kleinere Raste helfen.'))
    _force(facts, _push(2.0 * P * u / travel, 30.0))
    facts.append((T('Drucklage'), T('beide Hälften liegen flach, ohne Stützen (Decke überbrückt %s mm)') % _num(Xi - float(isl.min()), 1)))
    return _out(d, (A, A), (B, B), S, facts, notes, (T('Schnalle, Stecker'), T('Schnalle, Gegenstück')), along=(0.0, 1.0, 0.0), apart=yt + 5.0, flex=(1, g, La, u + 0.02, 0.0, 2))


# ---------------------------------------------------------------- Tannenbaumclip
def _head(d, f, seg):
    """Kopfscheibe unter der Fuge, unten abgeflacht wie der ganze Clip"""
    R, t = d['head_d'] / 2.0, float(d['head_t'])
    c = min(0.5, 0.3 * t)
    return _rev([(0.0, -t), (R - c, -t), (R, c - t), (R, 0.0), (0.0, 0.0)], seg).trim_by_plane((0.0, 1.0, 0.0), -f)


def _wide(d, R, notes):
    """Kopf mindestens 1,5 mm breiter als das Loch"""
    if d['head_d'] < 2.0 * R + 3.0:
        notes.append(T('Der Kopf ist auf %s mm vergrößert, sonst rutscht er durchs Loch.') % _num(2.0 * R + 3.0, 1))
        return dict(d, head_d=2.0 * R + 3.0)
    return d


def _plate(R, t, m, seg):
    """Probeplatte mit Loch"""
    return _slab(_soft(_rect(-m, -m, m, m), 2.0, seg), 0.0, t) - mf.Manifold.cylinder(t + 2.0, R, R, seg).translate((0.0, 0.0, -1.0))


def fir(d):
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    R, over, t, a, E = d['hole'] / 2.0, float(d['over']), float(d['fin_t']), math.radians(d['fin_a']), _E(d)
    d = _wide(d, R, notes) if d['head'] else d
    p0, p1 = min(d['p_min'], d['p_max']), max(d['p_min'], d['p_max'])
    rs, f, rf = 0.46 * R, 0.55 * R, R + over
    Lf = (rf - rs) / math.sin(a)
    dy = over / math.cos(a)
    eps, P = _taper(Lf, dy, E, 2.0 * f, t, t)
    tv = t / math.sin(a)
    pitch = float(d['pitch'])
    least = (t + 0.35) / math.sin(a)
    if pitch <= 0.0:
        pitch = (t + dy + 0.25) / math.sin(a)
    elif pitch < least:
        notes.append(T('Der Abstand der Lamellen ist auf %s mm vergrößert, sonst wachsen sie zusammen.') % _num(least, 1))
        pitch = least
    half = 0.5 * pitch if d['stagger'] else 0.0
    n = max(2, int(math.ceil((p1 - p0) / pitch)) + 1)
    if d['fins'] > 0:
        n = int(d['fins'])

    def shape(plate):
        """Umriss in (x, z); plate = Dicke der Platte: die Lamellen im Loch liegen dann an"""
        parts, top = [], 0.0
        for sx, z0 in ((1.0, p0 + 0.15), (-1.0, p0 + 0.15 + half)):
            for i in range(n):
                z, x, w = z0 + i * pitch, rf, a
                if plate is not None and z < plate:
                    x = R - 0.03
                    w = math.asin(min(1.0, (x - rs) / Lf))
                    z += Lf * (math.cos(a) - math.cos(w))        # der Fuss bleibt, wo er ist
                run = (x - rs + 0.3) / math.tan(w)
                h = t / math.sin(w)
                parts.append(_cs([(sx * x, z), (sx * x, z + h), (sx * (rs - 0.3), z + run + h), (sx * (rs - 0.3), z + run)]))
                top = max(top, z + run + h)
        zt = top + 0.6
        parts.append(_cs([(-rs, -0.05), (rs, -0.05), (rs, zt), (0.45 * rs, zt + 0.9 * rs), (-0.45 * rs, zt + 0.9 * rs), (-rs, zt)]))
        cs = _sum(parts)
        q = min(0.3, 0.3 * t)
        return cs.offset(q, mf.JoinType.Round, 2.0, 24).offset(-q, mf.JoinType.Round, 2.0, 24), zt + 0.9 * rs

    def clip(plate):
        cs, zt = shape(plate)
        M = _blade(cs, 2.0 * f) ^ mf.Manifold.cylinder(zt + 2.0, rf, rf, seg).translate((0.0, 0.0, -1.0))
        if plate is not None:
            M = M - (mf.Manifold.cylinder(plate + 0.02, rf + 1.0, rf + 1.0, seg) - mf.Manifold.cylinder(plate + 2.0, R - 0.02, R - 0.02, seg).translate((0.0, 0.0, -1.0)))
        return (_union([M, _head(d, f, seg)]) if d['head'] else M.trim_by_plane((0.0, 0.0, 1.0), 0.0)), zt
    A, zt = clip(None)
    S = mf.Manifold.cylinder(zt + 1.0, R, R, seg)
    B = _plate(R, p1, max(R + 4.0, d['head_d'] / 2.0 if d['head'] else 0.0), seg)
    facts += [(T('Loch'), T('Ø %s mm, für %s bis %s mm Materialdicke') % (_num(2.0 * R, 1), _num(p0, 1), _num(p1, 1))),
              (T('Lamellen'), T('%d je Seite, alle %s mm eine Raststufe') % (n, _num(half or pitch, 1))),
              (T('Länge ab der Kopfscheibe'), '%s mm' % _num(zt, 1))]
    _judge(d, eps, facts, notes, T('Dünnere Lamellen oder weniger Übermaß helfen.'))
    _force(facts, _push(2.0 * P, d['fin_a']))
    facts.append((T('Drucklage'), T('liegt auf der flachen Seite, ohne Stützen')))
    if t < 0.8 - 1e-9:
        notes.append(T('Unter 0.8 mm drucken die Lamellen mit nur einer Linie und brechen leicht.'))
    if n * 1.0 * pitch < p1 - p0:
        notes.append(T('Zu wenige Lamellen für diesen Klemmbereich.'))
    return _out(d, (A, _lay(A)), (B, B), S, facts, notes, (T('Tannenbaumclip'), T('Probeplatte')), seen=clip(p1 + tol)[0])


# ---------------------------------------------------------------- Spreizniet
def rivet(d):
    """Zwei Fluegel haengen vorn an der Spitze und stehen hinter dem Material ueber. Beim Eindruecken federn sie nach innen in den leeren
    Kanal; der Stift fuellt ihn danach aus und sperrt sie. Die Laenge der Fluegel haengt damit nicht von der Materialdicke ab."""
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    R, L, b, E = d['hole'] / 2.0, float(d['grip']), float(d['lip']), _E(d)
    if b < 2.0 * tol + 0.2 - 1e-9:
        raise MechError(T('Der Überstand muss mindestens 0.2 mm größer sein als die doppelte Toleranz, sonst hält der Niet nicht.'))
    d = _wide(d, R, notes)
    rb = R - tol
    y = b - tol
    leg = float(d['leg_t']) or max(0.8, min(2.4, 0.31 * rb))
    ci = rb - leg                                                # Innenseite der Fluegel = halbe Breite des Kanals
    f = min(0.6 * rb, math.sqrt(max(0.01, rb * rb - (ci + 0.35 * leg) ** 2)))      # halbe Dicke, liegt flach auf; oben bleibt Wand neben dem Kanal
    a = ci - tol                                                 # halbe Breite des Stifts
    bump = 0.25 + tol                                            # kleine Nase innen am Fluegel haelt den Stift
    q = max(1.0, 0.45 * f)                                       # Dicke der Zugschiene unter dem Stift
    rail = ci - y - 0.25                                         # halbe Breite der Schiene, die Fluegel federn daran vorbei
    if rail < 0.7 or a < 0.9 or 2.0 * f - q - tol < 1.2:
        raise MechError(T('Für dieses Loch ist kein Platz: dünnere Flügel, kleinerer Überstand oder ein größeres Loch.'))
    z1, z2, _k = _shoulder(L, tol, b, 55.0)
    I, c = _section(mf.CrossSection.circle(rb, seg) ^ _rect(ci, -f, 2.0 * R, f))
    Lw = float(d['leg_l'])
    lead = 25.0

    def bend(q):
        e, P = _beam(q - (z2 + 0.4 - z1), y, E, I, c)
        return NOTCH * e, P
    if Lw <= 0.0:
        Lw = 5.0
        while Lw < 25.0 and (bend(Lw)[0] > _aim(d) or _push(2.0 * bend(Lw)[1], lead) > SOFT):
            Lw += 0.25
    Lw = max(Lw, (z2 + 0.4 - z1) + b / math.tan(math.radians(lead)) + 1.0)
    eps, P = bend(Lw)
    zt = z1 + Lw                                                 # hier haengen die Fluegel an der Spitze
    ze = zt + 1.2 + 0.4 * rb
    zc = z1 - 0.5                                                # Kragen, der im Loch fuehrt
    # ---- Umriss: Kragen, Fluegel, Spitze
    zb = z2 + 0.4 + b / math.tan(math.radians(lead))
    wing = _cs([(ci, z1), (rb + b + 1.0, z1), (rb + b + 1.0, zb), (rb, zt + 1.2), (0.55 * rb, ze), (0.0, ze), (0.0, zt), (ci, zt)])
    wing = _fill(wing, min(0.5, 0.4 * ci), 0.0, ci + 0.02, zt - 1.5, zt + 0.2, seg)
    collar = _rect(ci, -0.05, rb, zc)
    half = _sum([wing, collar])
    t = np.linspace(-math.pi / 2.0, math.pi / 2.0, seg // 2 + 1)
    ring = lambda v: [np.concatenate([[(0.0, -rb)], np.column_stack([rb * np.cos(t) + v, rb * np.sin(t)]), [(0.0, rb)]])]      # noqa: E731
    env = _loft([(z, ring(v)) for z, v in ((-0.05, 1e-3), (z1, 1e-3), (z2, b), (z2 + 0.4, b), (zb, 1e-3), (ze + 0.1, 1e-3))])      # Schaft, hinter dem Material ausgewoelbt
    env = _union([env, env.mirror((1.0, 0.0, 0.0))])
    A = _blade(_sum([half, half.mirror((1.0, 0.0))]), 2.0 * f)
    A = _union([A, _blade(_rect(-rail, -0.05, rail, zt + 0.1), q, -f), _blade(_rect(-ci - 0.05, -0.05, ci + 0.05, zc), q, -f)])
    A = A ^ env
    nose = _cs([(ci + 0.05, z1), (ci, z1), (ci - bump, z1 + bump), (ci - bump, z1 + bump + 0.4), (ci, z1 + 2.0 * bump + 0.4), (ci + 0.05, z1 + 2.0 * bump + 0.4)])
    A = _union([A, _blade(_sum([nose, nose.mirror((1.0, 0.0))]), 2.0 * f - q - 0.2, q + 0.2 - f), _head(d, f, seg)])
    th = float(d['head_t'])
    A = A - _box(-ci, ci, q - f, f + tol, -th - 1.0, 0.01)
    # ---- Stift: Kopf auf der Scheibe, Schaft mit Kerben, stumpfe Spitze
    y0 = q - f + tol
    hd, tp = max(0.36 * d['head_d'], a + 0.8), max(1.2, 0.8 * th)
    zm, g = z1 + bump + 0.2 + tol / 2.0, 0.2 + tol
    end = zt - 0.6 - tol
    prof = [(a, -th - 0.05), (a, zm - g - bump), (a - bump, zm - g), (a - bump, zm + g), (a, zm + g + bump), (a, end - 1.6), (a - bump - 0.35, end)]
    N = _blade(_cs(prof + [(-x, z) for x, z in prof[::-1]]), f - y0, y0)
    N = _union([N, _slab(mf.CrossSection.circle(hd, seg) ^ _rect(-99.0, y0, 99.0, 99.0), -th - tp, -th, 0.0)])
    N = N - _blade(_cs([(hd - 1.6, -th + 0.01), (hd + 1.0, -th + 0.01), (hd + 1.0, -th - 0.5 * tp)]), 99.0)      # Kerbe zum Aushebeln
    N = N.translate((0.0, 0.0, -tol / 2.0))
    if zm + g + bump > end - 1.7:
        raise MechError(T('Die Flügel sind zu kurz für den Stift.'))
    B = _plate(R, L, max(R + 4.0, d['head_d'] / 2.0), seg)
    S = mf.Manifold.cylinder(ze + 1.0, R, R, seg)
    facts += [(T('Loch'), T('Ø %s mm, für %s mm Materialdicke') % (_num(2.0 * R, 1), _num(L, 1))),
              (T('Flügel'), T('%s mm dick, %s mm lang') % (_num(leg, 1), _num(Lw, 1))),
              (T('Halt'), T('steht auf jeder Seite %s mm hinter dem Material über, der Stift sperrt die Flügel') % _num(b - 2.0 * tol, 2)),
              (T('Länge ab der Kopfscheibe'), '%s mm' % _num(ze, 1))]
    _judge(d, eps, facts, notes, T('Dünnere oder längere Flügel oder weniger Überstand helfen.'))
    _force(facts, _push(2.0 * P, lead))
    facts.append((T('Drucklage'), T('Hülse und Stift liegen auf der flachen Seite, ohne Stützen')))
    ext = [(N, _lay(N), T('Stift'), True, (0.0, 0.0, -(end + 4.0)))]
    return _out(d, (A, _lay(A)), (B, B), S, facts, notes, (T('Hülse'), T('Probeplatte')), extra=ext, flex=(2, zt, -(Lw - (z2 + 0.4 - z1)), y, 0.0, 2))


# ---------------------------------------------------------------- Gehaeusestecker (Rasthebel wie am Kabelbaum im Auto)
def plug(d):
    """Eingesteckt wird nach +y. Der Hebel sitzt an der Schmalseite (+x) und laeuft von der Nase nach hinten aus der Buchse heraus."""
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    n, p, hd, m, H, E = int(d['pins']), float(d['pitch']), float(d['pin_d']), float(d['rows']), float(d['height']), _E(d)
    w, D, u, L = float(d['wall']), float(d['depth']), float(d['lip']), 0.0
    m = int(m)
    _catch(u, tol)
    pz = min(p, (H - 1.2) / m)
    if hd + 0.8 > min(p, pz) + 1e-6:
        raise MechError(T('Die Löcher für die Kontakte liegen zu dicht: Lochdurchmesser kleiner oder Abstand und Höhe größer.'))
    X = (n - 1) * p / 2.0 + hd / 2.0 + 1.2                       # halbe Breite des Kerns
    La = D - 1.6 - 3.0                                           # Hebel: Fuss an der Nase bis zur Rastschulter
    Lk = La - 0.5                                                # bis zur Kante der Raste, sie muss als Erste durchpassen
    grip = float(d['handle'])
    y = u - tol
    h = float(d['arm_t'])
    if h <= 0.0:
        h = 0.8
        while h < 2.4 and NOTCH * _taper(Lk, y, E, H, h + 0.1, h + 0.1)[0] <= _aim(d):
            h += 0.1
    eps, P = _taper(Lk, y, E, H, h, h)
    eps *= NOTCH
    back = La + 3.0 + grip - 0.5                                 # Hebel bis zu seinem Ende
    gap = max(0.8, float(bend_line(Lk, y, La + 3.0)) + 0.35)     # im Schacht
    gap2 = float(bend_line(Lk, y + 0.25, back)) + 0.4            # hinten, wo der Finger drueckt
    xo = X + gap + h                                             # Aussenseite des Hebels
    ya = D - 1.6                                                 # Fuss des Hebels
    ys = ya - La                                                 # Rastschulter, zeigt nach hinten
    ramp = u / math.tan(math.radians(28.0))
    Xs = X + tol + w                                             # Aussenseite der Buchse links
    core = [_rect(-X, -0.05, X, D), _soft(_rect(-Xs, -grip, X + gap + h - gap2 - h, 0.0), 1.2, seg)]
    if X + gap - gap2 < X * 0.2:
        raise MechError(T('Der Hebel ist für diesen schmalen Stecker zu lang.'))
    lev = _sum([_cs([(X - 0.05, ya), (X - 0.05, D), (xo - 0.5, D), (xo, D - 0.8), (xo, ya - 0.3), (xo, -grip + 0.5), (xo - h, -grip + 0.5), (xo - h, ya)]),
                _corner(xo - h, ya, min(0.45 * gap, 0.8 * h), -1.0, -1.0), _corner(X, ya, min(0.45 * gap, 0.8 * h), 1.0, -1.0),
                _cs([(xo - 0.05, ys), (xo + u, ys), (xo + u, ys + 0.5), (xo - 0.05, ys + 0.5 + ramp)]),
                _cs([(xo - 0.05, -grip + 0.5), (xo + 0.8, -grip + 0.5), (xo + 0.8, -grip + 1.5), (xo - 0.05, -grip + 2.6)]),
                _cs([(xo - 0.05, -grip + 3.2), (xo + 0.8, -grip + 3.2), (xo + 0.8, -grip + 4.0), (xo - 0.05, -grip + 5.1)])])
    A = _slab(_sum(core + [lev]), -H / 2.0, H / 2.0, 0.3)
    dep = D + tol + 0.0                                          # Tiefe des Schachts
    holes = []
    for i in range(n):
        for j in range(m):
            x, z = (i - (n - 1) / 2.0) * p, (j - (m - 1) / 2.0) * pz
            r = hd / 2.0
            q = [(r * math.cos(t), r * math.sin(t)) for t in np.linspace(math.radians(135.0), math.radians(405.0), max(12, seg // 3))] + [(0.0, r / C45)]
            holes.append(_blade(_cs([(x + a, z + b) for a, b in q]), grip + dep + w + 8.0, -grip - 2.0))
    holes = _union(holes)
    A = A - holes
    wb = max(1.6, w)
    S = _slab(_sum([_rect(-X - tol, 0.0, xo + tol, dep), _cs([(-X - tol - 0.5, 0.0), (xo + tol + 0.5, 0.0), (xo + tol, 0.5), (-X - tol, 0.5)])]), -H / 2.0 - tol, H / 2.0 + tol)
    y0, y1 = ys - tol, ys + 0.5 + ramp + 0.5                     # Fenster fuer die Raste
    if y0 < 1.5:
        raise MechError(T('Der Stecker ist zu kurz für den Rasthebel: mindestens %s mm Stecktiefe.') % _num(math.ceil(D + 1.5 - y0), 0))
    S = _union([S, _box(xo, xo + tol + w + 1.0, y0, y1, -H / 2.0 - tol, H / 2.0 + tol)])
    xb, zb, q = xo + tol + w, H / 2.0 + tol + w, 0.6            # Rohling steht: Kanten ringsum senkrecht gefast, unten und oben scharf
    B = _blade(_cs([(-Xs + q, -zb), (xb - q, -zb), (xb, q - zb), (xb, zb - q), (xb - q, zb), (-Xs + q, zb), (-Xs, zb - q), (-Xs, q - zb)]), dep + wb, 0.0)
    B = B - S - holes
    stand = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, -1.0, 0.0, 0.0]])      # Buchse steht auf ihrer Rueckwand, Mund oben
    facts += [(T('Schacht in der Buchse'), '%s × %s × %s mm' % (_num(xo + X + 2.0 * tol, 1), _num(H + 2.0 * tol, 1), _num(dep, 1))),
              (T('Kontakte'), T('%d Löcher Ø %s mm, Abstand %s mm') % (n * m, _num(hd, 2), _num(p, 2))),
              (T('Rasthebel'), T('%s mm dick, rastet %s mm ein') % (_num(h, 1), _num(y, 2)))]
    _judge(d, eps, facts, notes, T('Tieferer Stecker, dünnerer Hebel oder kleinere Raste helfen.'))
    _force(facts, _push(P, 28.0))
    facts.append((T('Drucklage'), T('Stecker liegt flach, Buchse steht mit der Öffnung nach oben, ohne Stützen')))
    return _out(d, (A, A), (B, B.transform(stand)), S, facts, notes, (T('Steckteil'), T('Buchse')), along=(0.0, 1.0, 0.0), apart=D + 6.0,
                flex=(1, ya, -Lk, y, xo - h - 0.5 * min(gap, gap2), 1))


# ---------------------------------------------------------------- Druckknopf
def button(d):
    """Zum Annaehen. Zwei Stege in der Scheibe klemmen den Hals des Knopfs; sie biegen sich in der Druckebene."""
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    R, rk, lip, E = d['disc'] / 2.0, d['knob'] / 2.0, float(d['lip']), _E(d)
    _catch(lip, tol)
    if rk - lip < 1.2:
        raise MechError(T('Der Hals des Knopfs wird zu dünn: Knopf größer oder Überstand kleiner.'))
    y = lip - tol
    xi = rk - lip + tol                                          # Innenseite der Stege
    tz = float(d['spring_z'])                                    # Hoehe der Stege
    room = y + 0.4                                               # Platz dahinter
    rim = 1.6
    bt = float(d['spring_t'])

    def length(b):
        """Laenge der Stege, die in die Scheibe passt"""
        q = xi + b + room + rim
        return 2.0 * (math.sqrt(R * R - q * q) - 0.4) if q < R - 1.0 else 0.0
    strain = lambda b: 12.0 * y * b / max(1e-6, length(b)) ** 2 if length(b) > 1.0 else 9.9      # noqa: E731
    if bt <= 0.0:
        bt = 0.8
        while bt < 2.0 and strain(bt + 0.1) <= _aim(d):
            bt += 0.1
    Lb = length(bt)
    if Lb < 2.0 * rk + 1.5:
        raise MechError(T('Die Scheibe ist zu klein für diesen Knopf.'))
    eps = strain(bt)
    P = 192.0 * E * (tz * bt ** 3 / 12.0) * y / Lb ** 3
    # ---- Scheibe mit Federstegen
    c = min(0.5, 0.2 * d['socket_t'])
    ts = max(float(d['socket_t']), tz + 1.0)
    circ = mf.CrossSection.circle(R, 2 * seg)
    disc = _slab(circ, 0.0, ts, c)
    xa, xb = xi + bt, xi + bt + room
    slot = lambda x0, x1: _soft(_rect(x0, -Lb / 2.0, x1, Lb / 2.0), 0.45 * min(x1 - x0, 2.0), seg)      # noqa: E731
    pw = xi - max(0.8, room)                                     # Fuehrungen vorn und hinten
    pads = _sum([_rect(-pw, rk * 0.3, pw, Lb), _rect(-pw, -Lb, pw, -rk * 0.3)]) - mf.CrossSection.circle(rk + tol, seg) if pw > 0.6 else mf.CrossSection()
    hole = slot(-xi, xi) - pads
    low = _sum([hole, slot(xa, xb), slot(-xb, -xa)])
    pocket = _soft(_rect(-xb, -Lb / 2.0, xb, Lb / 2.0), 0.45 * room, seg)
    S = _union([_slab(low, 0.0, ts + 1.0), _slab(pocket, tz, ts + 1.0)])
    sew = []
    hs = float(d['sew_d']) / 2.0
    xs = 0.5 * (xb + R) + 0.1
    if hs > 0.0 and int(d['holes']) > 0:
        if R - xb < 2.0 * hs + 2.0:
            notes.append(T('Für Nählöcher ist neben den Stegen kein Platz: Scheibe größer machen.'))
        else:
            k = int(d['holes']) // 2
            for i in range(k):
                q = (i - (k - 1) / 2.0) * max(3.4 * hs, 3.2)
                x = min(xs, math.sqrt(max(0.0, (R - hs - 1.0) ** 2 - q * q)))
                if x >= xb + hs + 0.5 or abs(q) >= Lb / 2.0 + hs + 0.5:      # nicht in die Schlitze der Stege
                    sew += [(x, q), (-x, q)]
            if len(sew) < 2 * k:
                notes.append(T('Nur %d Nählöcher haben Platz: Scheibe größer oder Löcher kleiner machen.') % len(sew))
    holes = _sum([mf.CrossSection.circle(hs, 24).translate(v) for v in sew]) if sew else None
    B = disc - S
    if holes is not None:
        B = B - _slab(holes, -0.01, ts + 0.01, -0.4)
    # ---- Knopf: Scheibe, Hals, Wulst
    tb = float(d['base_t'])
    rn = rk - lip
    z1 = tz + tol
    z2 = z1 + lip                                                # Wulst: unter 45 Grad, rastet weich ein und aus
    z3 = z2 + max(0.4, 0.12 * rk)
    z4 = z3 + 0.45 * rk
    q = 0.7 * tol
    K = _rev([(0.0, -0.05), (rn + q, -0.05), (rn + q, 0.0), (rn, q), (rn, z1), (rk, z2), (rk, z3), (rk - 0.45 * rk * math.tan(math.radians(40.0)), z4), (0.0, z4)], seg)
    A = _slab(circ, -tb, 0.0, min(0.5, 0.3 * tb))
    if holes is not None:
        A = A - _slab(holes, -tb - 0.01, 0.01, -min(0.4, 0.3 * tb))
    A = _union([A, K])
    facts += [(T('Höhe geschlossen'), '%s mm' % _num(tb + max(ts, z4), 1)),
              (T('Federstege'), T('%s mm lang, %s mm dick, geben %s mm nach') % (_num(Lb, 1), _num(bt, 1), _num(y, 2)))]
    if z4 > ts + 0.05:
        notes.append(T('Der Knopf schaut hinten %s mm heraus. Die Scheibe mit den Stegen dicker machen, dann verschwindet er.') % _num(z4 - ts, 1))
    _judge(d, eps, facts, notes, T('Größere Scheibe, dünnere Stege oder kleinerer Überstand helfen.'))
    _force(facts, _push(2.0 * P, 40.0), _push(2.0 * P, 45.0))
    facts.append((T('Drucklage'), T('beide Teile liegen flach, ohne Stützen')))
    return _out(d, (A, A), (B, B), S, facts, notes, (T('Knopf'), T('Scheibe mit Federn')))


# ---------------------------------------------------------------- Bajonettverschluss
LEAF_K, LEAF_GAP = 130.0, 0.6                                    # Raste am stehend gedruckten Schieber: Federhaerte in N/mm, Schlitz unter dem Blatt
UPRIGHT = {'dove': 0.10, 'tee': 0.10, 'round': 0.15}             # stehend gedruckt: Umrisse werden aussen dicker und innen enger, so viel ist die Feder schmaler
RING_AIR = 0.10                                                  # dasselbe fuer den Ring des Bajonetts


def _ring_give(n, R, t, b, E):
    """Nachgiebigkeit (mm je N) eines Rings unter n gleich verteilten Kraeften nach aussen (Halbmesser R, Dicke t, Hoehe b)"""
    q = math.pi / n
    c = (q + math.sin(q) * math.cos(q)) / (4.0 * math.sin(q) ** 2) - 1.0 / (2.0 * q)
    return 12.0 * c * R ** 3 / (E * b * t ** 3) + 0.35 / (E * b * 0.25)


def _climb(e, rr):
    """Steigung, mit der eine runde Rippe (Halbmesser rr) ueber eine Kante der Hoehe e steigt"""
    e = min(e, 0.8 * rr)
    return math.sqrt(rr * rr - (rr - e) ** 2) / (rr - e)


def _sector(r, a0, a1, seg):
    """Kreisausschnitt von a0 bis a1 (Grad)"""
    n = max(3, int(math.ceil((a1 - a0) / 360.0 * seg * 1.5)))
    t = np.radians(np.linspace(a0, a1, n + 1))
    k = 1.0 / math.cos(math.radians((a1 - a0) / n / 2.0))        # Sehnen aussen herum: der Ausschnitt ist nie kleiner als verlangt
    return _cs([(0.0, 0.0)] + [(r * k * math.cos(v), r * k * math.sin(v)) for v in t])


def bayonet(d):
    tol, notes, facts = float(d['tol']), [], []
    dip = min(0.012, 0.15 * tol + 0.003)                         # so wenig stehen die Ecken der Kreise vor, sonst klemmt ein grosser Ring beim Drehen
    seg = min(480, max(2 * SEG[int(d['fine'])], 4 * math.ceil(0.25 * math.pi / math.acos(1.0 - dip / (0.5 * d['d'] + d['lug_h'])))))
    r, D, n, lb, lh, lt = d['d'] / 2.0, float(d['depth']), int(d['lugs']), float(d['lug_b']), float(d['lug_h']), float(d['lug_t'])
    wall, turn, e = float(d['wall']), float(d['turn']), float(d['click'])
    kb = RING_AIR
    if lh < tol + kb + 0.4 - 1e-9:
        raise MechError(T('Die Nocken stehen nicht weit genug über: mindestens 0.5 mm mehr als die Toleranz.'))
    z1 = D - lt - lh                                             # Unterseite der Nocke, laeuft unter 45 Grad an
    if z1 < 1.2:
        raise MechError(T('Der Stecker ist zu kurz für diese Nocken: mindestens %s mm Stecktiefe.') % _num(math.ceil(lt + lh + 1.2), 0))
    w = math.degrees(lb / (r + lh))                              # Nocke als Winkel
    air = math.degrees(tol / r)
    rr = 0.9                                                     # Halbmesser der Rastrippe
    need = math.degrees((lb / 2.0 + tol + (rr if e > 0.0 else 0.0) + 0.3) / (r + lh))
    most = 360.0 / n - w - 2.0 * air - math.degrees(3.0 / (r + lh))
    if most < need:
        raise MechError(T('So viele breite Nocken passen nicht auf den Umfang: weniger oder schmalere wählen.'))
    if turn > most or turn < need:
        turn = max(need, min(most, turn))
        notes.append(T('Der Drehwinkel ist auf %s° angepasst, damit Nocken und Raste Platz haben.') % _num(turn, 0))
    sg = 1.0 if d['hand'] == 'r' else -1.0
    ro = r + lh + tol + wall
    c = min(0.5, 0.25 * lt)
    # ---- Stecker: Rohr oder Zapfen mit Nocken, darunter der Rand
    rc, tip = r - kb, r + lh - kb                                # der Stecker ist duenner als die Bohrung minus Toleranz (RING_AIR)
    lug = _rev([(0.0, z1), (rc - 0.5, z1 - 0.5), (rc, z1), (tip, z1 + lh), (tip, D - c), (tip - c, D), (0.0, D)], seg)
    ti = max(0.0, rc - wall)
    core = [_rev([(0.0, 0.0), (rc, 0.0), (rc, D - 0.4), (rc - 0.4, D), (0.0, D)], seg)]
    half = lb / 2.0 - kb                                         # Nocke: halbe Breite am Umfang
    us = math.sqrt(max(0.04, (rr + tol) ** 2 - (rr - e + kb) ** 2))      # halbe Breite der Kerbe
    ub, drop = us + 0.5, min(e + 0.2, 0.45 * lh)                 # Kerbe mit flachen Flanken, davor ein langer Anlauf fuer die Rippe
    ul = max(half - ub - 0.3, 0.3)

    def crest(u):
        """Halbmesser der Nocke an der Stelle u (mm vom Mittelpunkt, dorthin positiv, woher die Rippe kommt)"""
        return tip + 0.001 - (0.0 if e <= 0.0 else max(0.0, (ub - abs(u)) * 0.35, drop * (u - half + ul) / ul))
    us_ = np.unique(np.concatenate([np.linspace(-half, half, max(9, int(math.ceil(2.0 * half / 0.4)))), [q for q in (-ub, -us, 0.0, us, ub, half - ul) if abs(q) < half]]))
    for i in range(n):
        q = math.radians(i * 360.0 / n) + sg * us_ / (r + lh)
        ring_ = [(crest(u) * math.cos(v), crest(u) * math.sin(v)) for u, v in zip(us_, q)]
        core.append(lug ^ _slab(_cs([(0.0, 0.0)] + (ring_ if sg > 0 else ring_[::-1])), 0.0, D + 1.0))
    A = _union(core)
    t = float(d['base_t'])
    A = _union([A, _rev([(0.0, -t), (ro - 0.5, -t), (ro, 0.5 - t), (ro, 0.0), (0.0, 0.0)], seg)])
    if d['open_a'] and ti > 1.0:
        A = A - _rev([(0.0, -t - 1.0), (ti, -t - 1.0), (ti, D + 1.0), (0.0, D + 1.0)], seg)
    elif ti > 1.0:                                               # Deckel: innen hohl, Boden bleibt zu
        A = A - _rev([(0.0, 0.0), (ti, 0.0), (ti, D + 1.0), (0.0, D + 1.0)], seg)
    # ---- Aussparung
    h, k = r + tol, r + lh + tol
    z1b = z1 + tol - math.sqrt(2.0) * tol                        # Unterkante der Bahn: um die Toleranz neben der Schraege der Nocke
    zt = D + tol
    ring = _rev([(h - 1.0, z1b - 1.0 + 0.0), (h, z1b), (k, z1b + lh), (k, zt), (h - 1.0, zt)], seg)
    S = [_rev([(0.0, 0.0), (h + 0.5, 0.0), (h, 0.5), (h, zt), (0.0, zt)], seg)]
    for i in range(n):
        m = i * 360.0 / n
        a0, a1 = m - w / 2.0 - air, m + w / 2.0 + air
        S.append(mf.Manifold.cylinder(zt, k, k, seg) ^ _slab(_sector(k + 2.0, a0, a1, seg), 0.0, zt))
        b0, b1 = (a0, m + turn + w / 2.0 + air) if sg > 0 else (m - turn - w / 2.0 - air, a1)
        S.append(ring ^ _slab(_sector(k + 2.0, b0, b1, seg), -1.0, zt))
    S = _union(S)
    if e > 0.0:                                                  # Raste: Rippe in der Bahn, Kerbe in der Nocke
        rib, slot = [], []
        for i in range(n):
            q = math.radians(i * 360.0 / n + sg * turn)
            at = k + rr - tol - e
            rib.append(mf.Manifold.cylinder(zt + 2.0, rr, rr, 32).translate((at * math.cos(q), at * math.sin(q), -1.0)))
            q = math.radians(i * 360.0 / n)
            slot.append(mf.Manifold.cylinder(D + 2.0, rr + tol, rr + tol, 32).translate((at * math.cos(q), at * math.sin(q), -1.0)))
        A = A - (_union(slot) ^ _rev([(rc, 0.01), (r + lh + 1.0, 0.01), (r + lh + 1.0, D + 1.0), (rc, D + 1.0)], seg))
        S = S - _union(rib)
    Hb = zt + (0.0 if d['open_b'] else max(1.2, float(d['base_t'])))
    B = _rev([(0.0, 0.0), (ro, 0.0), (ro, Hb - 0.5), (ro - 0.5, Hb), (0.0, Hb)], seg) - S
    if d['open_b']:
        B = B - mf.Manifold.cylinder(Hb + 2.0, h, h, seg).translate((0.0, 0.0, -1.0 + 0.0)).trim_by_plane((0.0, 0.0, 1.0), 0.5)
    seat = B.rotate((0.0, 0.0, -sg * turn))                      # eingerastet: das Gegenstueck ist gegen den Stecker gedreht
    facts += [(T('Außendurchmesser'), '%s mm' % _num(2.0 * ro, 1)), (T('Durchgang'), 'Ø %s mm' % _num(2.0 * ti, 1) if ti > 1.0 else T('keiner')),
              (T('Drehen'), T('%s° bis zum Anschlag, %d Nocken') % (_num(turn, 0), n)),
              (T('Tragende Fläche'), T('%s mm² je Nocke') % _num(lb * (lh - tol - kb), 0)),
              (T('Passung'), T('Stecker Ø %s mm, Bohrung Ø %s mm') % (_num(2.0 * rc, 2), _num(2.0 * h, 2)))]
    if e > 0.0:
        _judge(d, e / (r + lh) / 2.0, facts, notes, T('Eine kleinere Raste hilft.'))
        E = _E(d)                                                # drei Rippen druecken gleichzeitig: beide Ringe geben nur wenig nach
        N = e / (_ring_give(n, (k + ro) / 2.0, wall, zt, E) + _ring_give(n, (rc + ti) / 2.0, rc - ti, D, E))
        turnf = lambda s: n * N * (MU + s) / max(0.25, 1.0 - MU * s) * (r + lh) / ro      # noqa: E731
        go, back = turnf(drop / ul), turnf(min(0.35, _climb(e, rr)))
        v = lambda x: _num(x, 0) if x >= 9.5 else _num(x, 1)       # noqa: E731
        facts.append((T('Kraft beim Drehen'), T('rund %s N am Rand') % v(go) + T(', Lösen rund %s N') % v(back)))
        if back > 120.0:
            notes.append(T('Lässt sich nur schwer drehen.') + ' ' + T('Eine kleinere Raste hilft.'))
    facts.append((T('Drucklage'), T('Stecker steht auf dem Rand, Gegenstück mit der Öffnung nach oben, ohne Stützen')))
    lay = d.get('layout', 'print')
    return _out(d, (A, A), (B if lay == 'open' else seat, B.rotate((180.0, 0.0, 0.0))), S, facts, notes)


# ---------------------------------------------------------------- Schiebeverbinder
def slide(d):
    """Profil in (x, z), geschoben wird laengs y. Feder auf Teil A (unter z = 0), Nut in Teil B (darueber)."""
    seg, tol, notes, facts = SEG[int(d['fine'])], float(d['tol']), [], []
    w, h, L, kind, n = float(d['w']), float(d['h']), float(d['length']), d['profile'], int(d['count'])
    grow = 2.0 * L * math.tan(math.radians(d['taper']))          # Keil
    if grow > 0.45 * w:
        grow = 0.45 * w
        notes.append(T('Der Keil ist begrenzt, sonst bliebe vorn nichts übrig.'))

    def prof(W):
        if kind == 'dove':
            q = W - 2.0 * h / math.tan(math.radians(d['angle']))
            if q < 1.2:
                raise MechError(T('Der Hals wird zu dünn: Profil breiter, flacher oder steiler machen.'))
            return [(-q / 2.0, 0.0), (q / 2.0, 0.0), (W / 2.0, h), (-W / 2.0, h)]
        if kind == 'tee':
            q, hh = 0.45 * W, 0.5 * h
            return [(-q / 2.0, 0.0), (q / 2.0, 0.0), (q / 2.0, hh), (W / 2.0, hh), (W / 2.0, h), (-W / 2.0, h), (-W / 2.0, hh), (-q / 2.0, hh)]
        R = W / 2.0                                              # Puzzle: Kreis mit Hals
        nk = 0.62 * R
        zc = math.sqrt(R * R - nk * nk) + 0.12 * R
        a0 = math.asin(nk / R)
        t = np.linspace(-math.pi / 2.0 + a0, 1.5 * math.pi - a0, max(16, seg // 2))
        return [(-nk, 0.0), (nk, 0.0)] + [(R * math.cos(v), zc + R * math.sin(v)) for v in t]
    P0, P1 = prof(w), prof(w - grow)                             # am offenen Ende der Nut breit, am Anschlag schmal
    top = max(z for _x, z in P0)
    wide = max(x for x, _z in P0) * 2.0
    pitch = max(float(d['pitch']), wide + 2.0 * tol + 2.0)
    if n > 1 and pitch > d['pitch'] + 1e-6 and d['pitch'] > 0.0:
        notes.append(T('Der Abstand der Profile ist auf %s mm vergrößert.') % _num(pitch, 1))
    wall = float(d['stop_t']) if d['stop'] else 0.0
    ln = L - (tol / 2.0 if d['stop'] else 0.0)
    ta, tb = float(d['base_t']), top + tol + float(d['cover'])
    flat = kind == 'dove' and n * L > 1.5 * tb and d['angle'] >= 45.0      # liegend: Flanken haengen hoechstens 45 Grad ueber
    air = 0.0 if flat else min(UPRIGHT[kind], 0.05 * w, 0.06 * h if kind != 'round' else 1.0)

    def loft(*rows):
        """Profile laengs y: (y, Profil), ..."""
        M = _loft([(y, [p]) for y, p in rows])
        if M is None:
            raise MechError(T('Dieses Profil ließ sich nicht aufbauen.'))
        return M.transform(np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 1.0, 0.0, 0.0]]))

    def wider(p, k):
        """Nut: Feder rundum um die Toleranz groesser, nach unten offen"""
        q = _inset(p, -k)
        neck = q[1]
        q[0], q[1] = (-neck[0], -1.0), (neck[0], -1.0)
        return [tuple(v) for v in q]
    at = lambda y: [(x0 + (x1 - x0) * y / L, z0 + (z1 - z0) * y / L) for (x0, z0), (x1, z1) in zip(P0, P1)]      # noqa: E731
    sunk = lambda p: [(x, z - (0.05 if abs(z) < 1e-9 else 0.0)) for x, z in p]      # noqa: E731


    def slim(y, c):
        """Feder an der Stelle y rundum um c schmaler; der Hals reicht bis unter die Fuge, die um air tiefer liegt"""
        q = [tuple(v) for v in _inset(at(y), c)]
        (x1, z1), (x2, z2) = q[1], q[2]
        x = x1 + (x2 - x1) / (z2 - z1) * (-air - 0.05 - z1) if kind == 'dove' else x1
        q[0], q[1] = (-x, -air - 0.05), (x, -air - 0.05)
        return q
    if air > 0.0:                                                # stehend gedruckt: vorn angeschraegt, hinten nur gegen den breiteren Fuss auf der Platte
        c0, c1 = min(0.2, air), min(0.5, 0.08 * w, 0.1 * L)
        tongue = loft((0.0, slim(0.0, air + c0)), (0.3, slim(0.3, air)), (ln - c1, slim(ln - c1, air)), (ln, slim(ln, air + 0.6 * c1)))
    else:
        tongue = loft((0.0, sunk(P0)), (ln, sunk(at(ln))))
    far = L + (0.0 if d['stop'] else 1.0)
    groove = loft((-1.0, wider(at(-1.0), tol)), (far, wider(at(far), tol)))
    if d['click'] > 0.0:                                         # Raste: Rippe auf der Feder, Kerbe in der Nut
        slack = tol / math.cos(math.radians(d['angle'])) if kind == 'dove' and d['angle'] < 85.0 else tol       # so weit weicht die Feder aus
        yk, rr, click = min(0.25 * L, 8.0), 1.6, float(d['click'])
        leaf = None
        if air > 0.0:                                            # stehend gedruckt federt ein Blatt unter der Rippe: Decke und Feder selbst sind viel zu steif
            tk = max(z for _x, z in at(yk)) - air
            room = {'tee': 0.5 * h - 2.0 * air, 'dove': h - air - 1.0, 'round': 0.5 * w - air}[kind] - LEAF_GAP - 1.2
            a = min(8.0, ln - 3.0 - yk)                          # Hebel von der Rippe bis zum Fuss des Blatts
            bl = {'tee': w - 2.0 * air, 'dove': w - 2.0 * air - 1.5, 'round': 0.75 * w}[kind] - grow
            if a >= 3.0 and bl > 1.0:
                t = min((LEAF_K * 4.0 * a ** 3 / (_E(d) * bl)) ** (1.0 / 3.0), LIMIT[d['mat']][1] / 100.0 * a * a / (1.5 * NOTCH * click), room)
                leaf = (t, a, bl) if t >= 0.8 else None
            if leaf is None and click > 0.05:
                click = 0.05
                notes.append(T('Für eine federnde Raste ist hier kein Platz, sie ist auf %s mm begrenzt.') % _num(click, 2))
        e = min(click + slack, 1.2)
        tk = max(z for _x, z in at(yk))                          # dort ist ein rundes, keiliges Profil schon niedriger
        zk = tk + tol + e - rr
        bw = P1[1][0] if kind == 'dove' else min(0.3 * w, 0.8 * math.sqrt(0.5 * w)) if kind == 'round' else 0.35 * (w - grow)
        rod = lambda q: mf.Manifold.cylinder(2.0 * bw + 2.0 * (q - rr), q, q, 48).rotate((0.0, 90.0, 0.0)).translate((-bw - (q - rr), yk, zk))      # noqa: E731
        rib = rod(rr) ^ _box(-w, w, 0.0, L, tk - 1.0, tk + 9.0)
        tongue = _union([tongue, rib.translate((0.0, 0.0, -air))])
        if leaf is not None:                                     # Schlitz unter dem Blatt, am Ende rund, zur Platte hin offen
            zs, g = tk - air - leaf[0], LEAF_GAP
            tongue = tongue - _box(-w, w, -1.0, yk + leaf[1], zs - g, zs)
            tongue = tongue - mf.Manifold.cylinder(2.0 * w, g / 2.0, g / 2.0, 24).rotate((0.0, 90.0, 0.0)).translate((-w, yk + leaf[1], zs - g / 2.0))
        groove = _union([groove, rod(rr + tol) ^ _box(-w, w, 0.0, L, tk - 1.0 - 2.0 * tol, tk + 9.0)])
    xs = [(i - (n - 1) / 2.0) * pitch for i in range(n)]
    X = xs[-1] + max(wide / 2.0 + tol + 2.0, wide / 2.0 + float(d['margin']))
    many = lambda M: _union([M.translate((x, 0.0, 0.0)) for x in xs])      # noqa: E731
    A = _union([_box(-X, X, 0.0, L + wall, -ta - air, -air), many(tongue)])
    S = many(groove)
    B = _box(-X, X, 0.0, L + wall, 0.0, tb) - S
    S = S ^ _box(-X, X, 0.0, L + wall, 0.0, tb + 5.0)
    if d['parts'] == 'cut':
        notes.append(T('Die Vorderseite der Nut muss am Rand deines Teils liegen, sonst lässt sich nichts einschieben.'))
    up = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, -1.0, 0.0, 0.0]])       # hochkant: das Profil liegt in der Druckebene
    fa, fb = (A, B.rotate((180.0, 0.0, 0.0))) if flat else (_lay(A), B.transform(up))
    facts += [(T('Profil'), T('%s × %s mm, Nut %s mm breit') % (_num(wide, 1), _num(top, 1), _num(wide + 2.0 * tol, 2))),
              (T('Schieben'), T('%s mm bis zum Anschlag') % _num(L, 1) if d['stop'] else T('%s mm, nach beiden Seiten offen') % _num(L, 1))]
    if air > 0.0:
        facts.append((T('Luft'), T('%s mm rundum, davon %s mm, weil stehend gedruckte Teile etwas dicker werden') % (_num(tol + air, 2), _num(air, 2))))
    if d['click'] > 0.0:
        if air > 0.0 and leaf is not None:
            t, a, bl = leaf
            _judge(d, 1.5 * NOTCH * t * click / (a * a), facts, notes, T('Eine kleinere Raste hilft.'))
            s = _climb(click, rr)
            facts.append((T('Kraft beim Lösen'), T('rund %s N') % _num(_E(d) * bl * t ** 3 / (4.0 * a ** 3) * click * ((MU + s) / max(0.25, 1.0 - MU * s) + MU), 0)))
        else:
            _judge(d, 12.0 * click * float(d['cover']) / (wide + 2.0 * tol) ** 2, facts, notes, T('Eine kleinere Raste oder eine dünnere Decke hilft.'))
    if grow > 0.0:
        facts.append((T('Keil'), T('vorn %s mm schmaler, lässt sich leicht ansetzen') % _num(grow, 2)))
    facts.append((T('Drucklage'), T('beide Teile liegen flach, ohne Stützen') if flat else T('beide Teile stehen auf der Stirnseite, ohne Stützen')))
    return _out(d, (A, fa), (B, fb), S, facts, notes, (T('Teil mit Feder'), T('Teil mit Nut')), apart=top + 8.0)


def connector(d):
    return {'cn_pin': pin, 'cn_hook': hook, 'cn_buckle': buckle, 'cn_fir': fir, 'cn_rivet': rivet, 'cn_plug': plug, 'cn_button': button,
            'cn_bayonet': bayonet, 'cn_slide': slide}[d['style']](d)
