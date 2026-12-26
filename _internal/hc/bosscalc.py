# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Schraubdom (seit 0.116.0, Ordner "Schrauben"): ein Dom fuer eine Schraube M1 bis M12 - mit gedrucktem Gewinde, Bohrung fuer
einen Gewindeeinsatz (Einschmelzmutter), Kernloch fuer eine selbstschneidende Schraube, eingelegter Mutter oder als
Durchgangsloch; Hohlkehle am Fuss, Fase oben, Rippen und Grundplatte.

Masse (Quellen auch in Claude-Context/WISSEN/Ventilkappe_Schraubdom.md):
  Steigung (Regelgewinde): ISO 261/262 (en.wikipedia "ISO metric screw thread", Tabelle der bevorzugten Groessen).
  Kernloch: DIN 336 fuer M2-M12 (Paradur, Baustoffshop); kleinere und Zwischengroessen d - P (ISO 724, Faustregel).
  Durchgangsloch: ISO 273 Reihe "mittel" - aus Nachschlagetabellen (zwei uebereinstimmende), die Norm selbst nicht eingesehen.
  Mutter: DIN 934 (Schluesselweite / Hoehe; M3-M12 aus Haendlerdatenblaettern bestaetigt, kleinere Groessen Richtwerte).
  Gewindeeinsatz: ruthex-Tabelle der TU Dresden fuer M2-M5 (Bohrung D, Mindestlaenge L, Wand T), M6 aus dem Datenblatt eines
      Haendlers (Bohrung 8,0, Laenge 12,7, Wand 3,3); fuer andere Groessen keine Herstellerangabe - Masse selbst eintragen.
  Dom: Aussendurchmesser etwa 2 bis 2,4 x Schraube (Kunststoff-Richtlinien), Hoehe hoechstens 3 x Aussendurchmesser."""
import math

from . import gearcalc as gc
from . import hollow as hw
from . import threadcalc as tc
from .gearcalc import MechError, _num
from .i18n import T

mf = hw.mf

# Groesse: d, Steigung, Kernloch, Durchgang fein, mittel, Mutter s, m (0 = keine Angabe), Einsatz (D, L, T) oder None
_T = [('M1', 1.0, 0.25, 0.75, 1.1, 1.2, 2.5, 0.8, None),
      ('M1,2', 1.2, 0.25, 0.95, 1.3, 1.4, 3.0, 1.0, None),
      ('M1,4', 1.4, 0.3, 1.1, 1.5, 1.6, 3.0, 1.2, None),
      ('M1,6', 1.6, 0.35, 1.25, 1.7, 1.8, 3.2, 1.3, None),
      ('M1,8', 1.8, 0.35, 1.45, 2.0, 2.1, 0.0, 0.0, None),
      ('M2', 2.0, 0.4, 1.6, 2.2, 2.4, 4.0, 1.6, (3.2, 5.0, 1.3)),
      ('M2,5', 2.5, 0.45, 2.05, 2.7, 2.9, 5.0, 2.0, (4.0, 6.7, 1.6)),
      ('M3', 3.0, 0.5, 2.5, 3.2, 3.4, 5.5, 2.4, (4.0, 6.7, 1.6)),
      ('M3,5', 3.5, 0.6, 2.9, 3.7, 3.9, 6.0, 2.8, None),
      ('M4', 4.0, 0.7, 3.3, 4.3, 4.5, 7.0, 3.2, (5.6, 9.1, 2.1)),
      ('M5', 5.0, 0.8, 4.2, 5.3, 5.5, 8.0, 4.0, (6.4, 10.5, 2.6)),
      ('M6', 6.0, 1.0, 5.0, 6.4, 6.6, 10.0, 5.0, (8.0, 12.7, 3.3)),
      ('M7', 7.0, 1.0, 6.0, 7.4, 7.6, 11.0, 5.5, None),
      ('M8', 8.0, 1.25, 6.8, 8.4, 9.0, 13.0, 6.5, None),
      ('M10', 10.0, 1.5, 8.5, 10.5, 11.0, 17.0, 8.0, None),
      ('M12', 12.0, 1.75, 10.2, 13.0, 13.5, 19.0, 10.0, None)]
_K = ('d', 'pitch', 'core', 'clr_f', 'clr_m', 'nut_s', 'nut_m', 'ins')
SIZES = {r[0]: dict(zip(_K, r[1:])) for r in _T}
ORDER = [r[0] for r in _T]
FIXES = (('thread', 'Gewinde gedruckt'), ('insert', 'Gewindeeinsatz'), ('core', 'Kernloch'), ('nut', 'Mutter'),
         ('through', 'Durchgangsloch'))
RIBS = ((0, 'Keine'), (3, 'Drei'), (4, 'Vier'), (6, 'Sechs'))


def _gr(d):
    """Groesse fuer die Anzeige: M2.5 (gespeichert ist der Name M2,5)"""
    return str(d['size']).replace(',', '.')


def hole_spec(d):
    """-> dict(r = Lochradius oben, depth = Tiefe ab Oberkante (None = durch), wall = empfohlene Wand, text = Kennwert,
    nut = (s, m) oder None, thread = True fuer das gedruckte Gewinde)"""
    S = SIZES[d['size']]
    dn, tol, fix = S['d'], d['tol'], d['fix']
    auto = max(2.0 * dn, 4.0)                                    # Einschraubtiefe fuer Kunststoff etwa 2 x d
    if fix == 'thread':
        dep = d['depth'] or auto
        return dict(r=dn / 2.0 + tol / 2.0, depth=dep, wall=max(1.2, 0.4 * dn), nut=None, thread=True,
                    text=T('gedrucktes Gewinde %s × %s, %s mm tief') % (_gr(d), _num(S['pitch'], 2), _num(dep, 1)))
    if fix == 'insert':
        ins = S['ins']
        D = d['ins_d'] or (ins[0] if ins else 0.0)
        L = d['ins_l'] or (ins[1] if ins else 0.0)
        if not D or not L:
            raise MechError(T('Für %s sind keine Maße für Gewindeeinsätze hinterlegt - Bohrung und Tiefe aus dem Datenblatt '
                              'deines Einsatzes eintragen.') % _gr(d))
        src = T(' (ruthex)') if ins and not d['ins_d'] and not d['ins_l'] else ''
        return dict(r=D / 2.0, depth=L, wall=ins[2] if ins else max(1.6, 0.3 * D), nut=None, thread=False,
                    text=T('Bohrung für den Einsatz Ø %s × %s mm%s') % (_num(D, 2), _num(L, 1), src))
    if fix == 'core':
        dep = d['depth'] or auto
        return dict(r=S['core'] / 2.0 + tol / 2.0, depth=dep, wall=max(1.2, 0.5 * dn), nut=None, thread=False,
                    text=T('Kernloch Ø %s mm (+ Spiel), %s mm tief') % (_num(S['core'], 2), _num(dep, 1)))
    if fix == 'nut':
        s = d['nut_s'] or S['nut_s']
        m = d['nut_h'] or S['nut_m']
        if not s or not m:
            raise MechError(T('Für %s ist keine Mutter hinterlegt - Schlüsselweite und Höhe deiner Mutter eintragen.') % _gr(d))
        return dict(r=S['clr_m'] / 2.0 + tol / 2.0, depth=None, wall=1.2, nut=(s + tol, m + 0.3), thread=False,
                    text=T('Mutter SW %s × %s mm von unten, Durchgang Ø %s mm') % (_num(s, 1), _num(m, 1), _num(S['clr_m'], 1)))
    return dict(r=S['clr_m'] / 2.0 + tol / 2.0, depth=None, wall=max(1.2, 0.4 * dn), nut=None, thread=False,
                text=T('Durchgangsloch Ø %s mm (ISO 273 mittel)') % _num(S['clr_m'], 1))


def od_auto(d, H=None):
    """Aussendurchmesser von selbst: Wand um das Loch (bzw. die Mutter), mindestens 2,2 x Schraube, auf 0,5 mm gerundet"""
    H = H or hole_spec(d)
    dn = SIZES[d['size']]['d']
    need = 2.0 * (H['r'] + H['wall'])
    if H['nut'] is not None:
        need = max(need, 2.0 * (H['nut'][0] / math.sqrt(3.0) + 1.2))
    return math.ceil(max(need, 2.2 * dn) * 2.0 - 1e-9) / 2.0


def _body(r, h, ch, rf, seg):
    """Dom als Drehkoerper: Hohlkehle (Radius rf) am Fuss, Fase ch oben"""
    pts = [(0.0, 0.0)]
    if rf > 0.0:
        pts += [(r + rf + rf * math.cos(math.radians(a)), rf + rf * math.sin(math.radians(a))) for a in range(-90, -181, -10)]
    else:
        pts.append((r, 0.0))
    ch = min(ch, r * 0.4, h * 0.3)
    pts += [(r, h - ch), (r - ch, h), (0.0, h)] if ch > 0.0 else [(r, h), (0.0, h)]
    return mf.Manifold.revolve(mf.CrossSection([pts]), seg)


def _ribs(n, r, t, length, hr):
    if n <= 0 or length <= 0.0 or hr <= 0.0:
        return None
    tri = mf.CrossSection([[(r - 0.3, 0.0), (r + length, 0.0), (r - 0.3, hr)]])
    one = mf.Manifold.extrude(tri, t).translate((0.0, 0.0, -t / 2.0)).rotate((90.0, 0.0, 0.0))
    return mf.Manifold.batch_boolean([one.rotate((0.0, 0.0, 360.0 * i / n + 45.0)) for i in range(n)], mf.OpType.Add)


def boss(d):
    """-> dict(parts, facts, notes)"""
    S = SIZES[d['size']]
    dn = S['d']
    fine = int(d.get('fine', 1))
    seg = max(gc.QUALITY[fine]['ring'], 48)
    H = hole_spec(d)
    od = float(d['od']) or od_auto(d, H)
    r = od / 2.0
    h = float(d['height'])
    if r - H['r'] < 0.8 - 1e-9 or (H['nut'] is not None and r < H['nut'][0] / math.sqrt(3.0) + 0.8):
        raise MechError(T('Der Außendurchmesser ist zu klein für das Loch: mindestens %s mm.') % _num(od_auto(d, H), 1))
    base = float(d['plate_t']) if d['plate'] else 0.0
    rib = _ribs(int(d['ribs']), r, float(d['rib_t']), float(d['rib_l']), h * float(d['rib_h']) / 100.0)
    B = _body(r, h, float(d['chamfer']), float(d['fillet']), seg)
    if rib is not None:
        B = B + rib
    B = B.translate((0.0, 0.0, base))
    if d['plate']:
        w = max(float(d['plate_w']), od + 2.0)
        rc = min(2.0, w / 4.0)
        sq = mf.CrossSection.square((w - 2.0 * rc, w - 2.0 * rc), True).offset(rc, mf.JoinType.Round)
        B = B + mf.Manifold.extrude(sq, base + 0.01)
    top = base + h
    dep = H['depth']
    through = dep is None or dep >= top - 0.6
    z_lo = -1.0 if through else top - dep
    cuts = []
    if H['thread']:
        L = top - z_lo + 1.0
        try:
            tap, r_out, r_in = tc.thread_body(dn, S['pitch'], 1, 'iso', d['tol'] / 2.0, L + 1.0, 1, fine, outside=True)
        except MechError:
            raise MechError(T('Für %s lässt sich kein Gewinde drucken - nimm ein Kernloch, eine Mutter oder ein Durchgangsloch.') % _gr(d))
        cuts.append(tap.translate((0.0, 0.0, z_lo + L / 2.0)))
        cs = min(r_out - r_in + 0.2, 0.3 * (top - z_lo))          # Einfuehrfase oben
        cuts.append(mf.Manifold.cylinder(cs + 0.01, r_in, r_out + 0.2, seg).translate((0.0, 0.0, top - cs)))
    else:
        rh = H['r']
        cuts.append(mf.Manifold.cylinder(top - z_lo + 1.0, rh, rh, seg).translate((0.0, 0.0, z_lo)))
        ce = min(0.5, 0.25 * rh)
        cuts.append(mf.Manifold.cylinder(ce + 0.01, rh, rh + ce + 0.01, seg).translate((0.0, 0.0, top - ce)))
    if H['nut'] is not None:                                     # Mutterfalle von unten
        s, m = H['nut']
        cuts.append(mf.Manifold.extrude(tc._hexagon(s), m + 1.0).translate((0.0, 0.0, -1.0)))
    P = B - mf.Manifold.batch_boolean(cuts, mf.OpType.Add)
    if P.is_empty() or P.status() != mf.Error.NoError:
        raise MechError(T('Der Schraubdom ließ sich mit diesen Maßen nicht aufbauen.'))
    notes = []
    wall = r - (H['r'] if H['nut'] is None else max(H['r'], H['nut'][0] / math.sqrt(3.0)))
    if wall < H['wall'] - 1e-6:
        notes.append(T('Die Wand um das Loch ist nur %s mm dick (empfohlen %s mm) - Außendurchmesser vergrößern.') % (_num(wall, 1), _num(H['wall'], 1)))
    if H['thread'] and dn < 3.0 - 1e-9:
        notes.append(T('Gedruckte Gewinde unter M3 halten kaum - nimm einen Gewindeeinsatz oder ein Kernloch.'))
    elif H['thread'] and S['pitch'] < 0.75:
        notes.append(T('Feines Gewinde (Steigung %s mm): mit 0.1 bis 0.12 mm Schichthöhe drucken.') % _num(S['pitch'], 2))
    if d['fix'] == 'core':
        notes.append(T('Die Schraube schneidet sich ihr Gewinde selbst - am besten eine Kunststoff- oder Blechschraube; eine '
                       'metrische Schraube hält in PLA/PETG für wenige Male Ein- und Ausschrauben.'))
    if not through and dep > h + base - 0.6:
        notes.append(T('Das Loch ist tiefer als der Dom hoch ist - es geht ganz durch.'))
    if h > 3.0 * od + 1e-6:
        notes.append(T('Sehr schlanker Dom (höher als 3 × sein Durchmesser) - Rippen geben Halt.'))
    facts = [(T('Schraube'), T('%s × %s (Regelgewinde)') % (_gr(d), _num(S['pitch'], 2))), (T('Loch'), H['text']),
             (T('Dom'), T('Ø %s × %s mm, Wand %s mm') % (_num(od, 1), _num(h, 1), _num(wall, 1)))]
    return dict(parts=[dict(mesh=P, color=d['color'], name=T('Schraubdom'))], facts=facts, notes=notes)
