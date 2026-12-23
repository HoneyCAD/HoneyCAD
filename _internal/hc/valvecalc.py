# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ventilkappen (seit 0.116.0): die Kappe als eigenes Teil (Generator, Ordner "Ventilkappen") und fuer ein Objekt (Figur)
wahlweise ein Sechskant-Einsatz zum Einkleben samt passendem Loch oder das Gewinde direkt im Objekt - auf Wunsch mit Sockel,
auf eine Hoehe gebracht und in zwei Haelften geteilt (Schnitt durch die Achse der Kappe).

Gewinde - die Kappe wird auf das Aussengewinde des Ventils geschraubt. Masse nach ISO 4570-1:1977 (inhaltsgleich IS 9449-1:1980,
Tabelle 1), Groesstmasse des Ventils: Aussen- / Flanken- / Kern-Durchmesser x Steigung:
  Autoventil (Schrader, AV, auch Motorrad/MTB): 8V1 = 7,747 / 7,239 / 6,909 x 0,794 mm (0,305 Zoll x 32 Gaenge/Zoll, wie UNEF).
  Presta/Sclaverand (SV): die Kappe sitzt auf dem Gewinde am Schaft, 6V1 = 6,03 / 5,67 / 5,385 x 0,8 mm - so auch die Kappe
      "Presta_Valve_Cap_V2", die beim Nutzer passt (gemessen: Steigung 0,800, 60 Grad, Kern 5,75 mm). Ventile ohne Gewinde am
      Schaft haben nur die Spitze 5V2 ("Presta glatt").
  Dunlop/Blitzventil (DV): die Kappe sitzt auf dem Aussengewinde oben am Ventileinsatz, 5V2 = 5,22 / 4,705 / 4,2 x 1,058 mm
      (en.wikipedia "Presta valve": dieselbe Groesse wie die Spitze des Dunlop-Ventils).
Die Ventilgewinde sind flach (6V1: 0,32 mm tief, metrisch M6 x 0,8 waere 0,43 mm): mit dem metrischen Profil stossen die Spitzen
der Kappe auf den Gewindegrund des Ventils. Bis 0.116.3 war es so - und Presta hatte 5V2 statt 6V1: die Kappe ging nicht auf.
Flanken 60 Grad; Spiel tol im Durchmesser ringsum (threadcalc), der Gewindegrund der Kappe ROOT_FREE tiefer (Luft fuer den Druck).
Quellen: IS 9449-1:1980 (archive.org), en.wikipedia "Schrader valve" / "Presta valve" / "Dunlop valve", de.wikipedia
"Fahrradventil", nuxx.net (Presta-Kappe gedruckt: 6,5 / 6,0 / 5,5 mm). Gewindelaenge und Innentiefe: Presta nach der passenden
Kappe des Nutzers (5,5 / 19 mm), sonst Richtwerte - einstellbar."""
import math

import numpy as np

from . import gearcalc as gc
from . import hollow as hw
from . import threadcalc as tc
from .gearcalc import MechError, _num
from .i18n import T

mf = hw.mf
INCH = 25.4
VALVES = (('av', 'Autoventil (AV)'), ('dv', 'Dunlop (DV)'), ('sv', 'Presta (SV)'), ('svt', 'Presta glatt (5V2)'), ('own', 'Eigenes'))
NAMES = {'av': 'Autoventil (Schrader)', 'dv': 'Dunlop-/Blitzventil', 'sv': 'Presta-/Sclaverand-Ventil',
         'svt': 'Presta-Ventil ohne Gewinde am Schaft', 'own': 'Eigenes Gewinde'}
ISO4570 = {'8V1': dict(d=7.747, d2=7.239, d1=6.909, p=INCH / 32.0),          # Ventil (Aussengewinde), Groesstmasse
           '6V1': dict(d=6.030, d2=5.670, d1=5.385, p=0.8),
           '5V2': dict(d=5.220, d2=4.705, d1=4.200, p=INCH / 24.0)}
SPEC = {'av': dict(iso='8V1', length=7.0, depth=9.0),
        'dv': dict(iso='5V2', length=4.0, depth=10.0),
        'sv': dict(iso='6V1', length=5.5, depth=19.0),
        'svt': dict(iso='5V2', length=4.0, depth=13.0)}
TA = math.tan(math.radians(30.0))  # halber Flankenwinkel (60 Grad)
ROOT_FREE = 0.15                  # so viel tiefer (im Radius) wird der Gewindegrund der Kappe: beruehrt nichts, gibt dem Druck Luft
TOP = 1.6                         # Deckel ueber dem Hohlraum
WALL = 1.2                        # duennste Wand um das Gewinde (Kappe, Einsatz)
WALL_OBJ = 1.6                    # so viel Objekt soll mindestens um das Loch stehen bleiben
GRIPS = (('knurl', 'Geriffelt'), ('hex', 'Sechskant'), ('round', 'Glatt'))
TOPS = (('flat', 'Flach'), ('dome', 'Gewölbt'))
MODES = (('thread', 'Gewinde direkt'), ('insert', 'Kappe separat'))
SPLITS = (('none', 'Ganz'), ('x', 'Quer zu X'), ('y', 'Quer zu Y'))
HINT = ('Autoventil: Auto, Motorrad, Mountainbike. Dunlop: Blitzventil am Holland- und Stadtrad. Presta: Rennrad '
        '(Sclaverand, französisches Ventil) - die Kappe sitzt auf dem Gewinde am Schaft; „Presta glatt“ für Ventile ohne '
        'Gewinde am Schaft (Kappe auf der Spitze). Ein anderes Ventil: „Eigenes“ und Gewinde messen.')
VALVE_COLOR = '#c9a227'           # Ventil (nur zum Ansehen in der Vorschau)
INSERT_COLOR = '#f2b632'
FINE = 2                          # Feinheit der Gewinde im Werkzeug
LAY_GAP = 10.0
LAY_SIDE = 15.0
SEG = 64


def valve(d):
    """Gewinde des Ventils (Groesstmass) -> dict(d, d2, p, prof=(tan halber Flankenwinkel, Anteil des flachen Kopfes, Tiefe),
    iso): ISO 4570 aus der Tabelle (flaches Profil), "Eigenes" metrisch (threadcalc)"""
    if d.get('valve') == 'own':
        dia, p = float(d['own_d']), float(d['own_p'])
        return dict(d=dia, d2=dia - 0.6495 * p, p=p, prof=tc.profile('iso', p), iso='')
    iso = SPEC[d.get('valve') if d.get('valve') in SPEC else 'av']['iso']
    t = ISO4570[iso]
    crest = t['p'] / 2.0 - (t['d'] - t['d2']) * TA              # am Flankendurchmesser sind Zahn und Luecke gleich breit
    return dict(d=t['d'], d2=t['d2'], p=t['p'], prof=(TA, crest / t['p'], (t['d'] - t['d1']) / 2.0), iso=iso)


def thread(d):
    """-> (Durchmesser, Steigung, ISO-Kennung oder '') des Ventilgewindes"""
    V = valve(d)
    return V['d'], V['p'], V['iso']


def cap_profile(V, tol):
    """Muttergewinde der Kappe: das Profil des Ventils, ringsum tol/2 Spiel (threadcalc versetzt Radius und Flanken), der
    Gewindegrund ROOT_FREE tiefer (soweit der flache Grund breit genug bleibt). -> (Durchmesser, Profil, Versatz, Vertiefung)"""
    ta, cf, dep = V['prof']
    p, dr = V['p'], tol / 2.0
    ca = 1.0 / math.sqrt(1.0 + ta * ta)
    root = cf * p + 2.0 * dr * (1.0 - ta * ca) / ca               # Breite des Gewindegrunds der Kappe (wie threadcalc)
    e = max(0.0, min(ROOT_FREE, (root - 0.05) / (2.0 * ta)))
    return V['d'] + 2.0 * e, (ta, cf - 2.0 * e * ta / p, dep + e), dr, e


def cap_dims(d):
    """-> (Kern-, Flanken-, Grund-Durchmesser) des Muttergewindes der Kappe. Spiel dr ringsum: Kern und Grund wachsen um 2 dr,
    die 60-Grad-Flanken liegen dr weiter weg - im Flankendurchmesser macht das 4 dr (= 2 x Spiel)."""
    V = valve(d)
    _dm, _pr, dr, e = cap_profile(V, d['tol'])
    return V['d'] - 2.0 * V['prof'][2] + 2.0 * dr, V['d2'] + 4.0 * dr, V['d'] + 2.0 * (dr + e)


def sizes(d):
    """-> (Gewindelaenge, Innentiefe); 0 in den Einstellungen = Richtwert des Ventils"""
    s = SPEC.get(d.get('valve'), dict(length=6.0, depth=9.0))
    tl = float(d.get('thread_l') or s['length'])
    return tl, max(float(d.get('depth') or s['depth']), tl + 0.5)


def _n(v, nd):
    """Zahl ohne Nullen am Ende (6,03 statt 6,030; 0,8 statt 0,800)"""
    return _num(v, nd).rstrip('0').rstrip(',')


def thread_text(d):
    dia, p, iso = thread(d)
    if iso:
        return T('%s (ISO 4570): Ø %s mm, Steigung %s mm') % (iso, _n(dia, 3), _n(p, 3))
    return T('%s mm, Steigung %s mm') % (_n(dia, 2), _n(p, 3))


def cavity(V, tl, depth, tol, fine, roof=False):
    """Hohlraum einer Kappe, Oeffnung bei z = 0, nach oben: Muttergewinde des Ventils V (valve(); Spiel tol im Durchmesser,
    Grund ROOT_FREE tiefer) auf tl, darueber glatte Bohrung bis depth (so weit wie der Gewindegrund - das Ventil stoesst
    nirgends an), unten eine Einfuehrfase. roof: Decke als 45-Grad-Kegel (stuetzfrei, wenn die Oeffnung beim Drucken unten
    liegt). -> (Manifold, r aussen, r innen)"""
    dm, prof, dr, _e = cap_profile(V, tol)
    tap, r_out, r_in = tc.thread_body(dm, V['p'], 1, prof, dr, tl + 2.0, 1, fine, outside=True)
    seg = max(gc.QUALITY[fine]['ring'], SEG)
    big = r_out + 2.0
    parts = [tap.translate((0.0, 0.0, tl / 2.0)) ^ mf.Manifold.cylinder(tl + 1.0, big, big, seg).translate((0.0, 0.0, -1.0)),
             mf.Manifold.cylinder(depth - tl + 0.02, r_out, r_out, seg).translate((0.0, 0.0, tl - 0.01))]
    if roof:
        parts.append(mf.Manifold.cylinder(r_out, r_out, 0.0, seg).translate((0.0, 0.0, depth - 0.01)))
    cs = min(r_out - r_in + 0.15, 0.3 * tl)
    parts.append(mf.Manifold.cylinder(cs + 0.01, r_out + 0.15, r_out + 0.15 - cs - 0.01, seg).translate((0.0, 0.0, -0.01)))
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add), r_out, r_in


def stem(d, fine=FINE):
    """Ventil-Ende zum Ansehen und Pruefen (Groesstmass ohne Spiel, Oeffnung der Kappe bei z = 0): Aussengewinde von z = -1 bis
    zur Gewindelaenge; Presta darueber die Spitze (5V2, hier glatt mit ihrem Aussenmass) und der Ventilstift bis knapp unter
    die Decke, Presta glatt nur der Stift. Gebaut wie das Gewinde in cavity (gleiche Laenge und Lage), sonst liefen die Gaenge
    versetzt."""
    V = valve(d)
    tl, dp = sizes(d)
    body, r_out, _ri = tc.thread_body(V['d'], V['p'], 1, V['prof'], 0.0, tl + 2.0, 1, fine)
    S = body.translate((0.0, 0.0, tl / 2.0)) ^ mf.Manifold.cylinder(tl + 1.0, r_out + 1.0, r_out + 1.0, SEG).translate((0.0, 0.0, -1.0))
    tip = 3.5 if d.get('valve') == 'sv' else 0.0
    if tip and dp - tl > tip + 1.5:
        S = S + mf.Manifold.cylinder(tip + 0.01, ISO4570['5V2']['d'] / 2.0, ISO4570['5V2']['d'] / 2.0, 32).translate((0.0, 0.0, tl - 0.01))
    if d.get('valve') in ('sv', 'svt') and dp - tl - tip > 1.5:
        S = S + mf.Manifold.cylinder(dp - tl - tip - 0.6, 1.0, 1.0, 24).translate((0.0, 0.0, tl + tip - 0.01))
    return S


def _grip(grip, od, h, seg):
    if grip == 'hex':
        return mf.Manifold.extrude(tc._hexagon(od), h)                 # od = Schluesselweite
    cs = mf.CrossSection.circle(od / 2.0, seg)
    if grip == 'knurl':                                              # Rillen etwa alle 1,6 mm
        n = max(12, int(round(math.pi * od / 1.6)))
        for i in range(n):
            a = 2.0 * math.pi * i / n
            cs = cs - mf.CrossSection.circle(0.45, 16).translate((od / 2.0 * math.cos(a), od / 2.0 * math.sin(a)))
    return mf.Manifold.extrude(cs, h)


def _dome(r, h, seg):
    """gewoelbter Deckel (Viertel-Ellipse, Hoehe 0,45 r) auf z = h"""
    hd = 0.45 * r
    pts = [(0.0, h - 0.01), (r, h - 0.01)] + [(r * math.cos(t), h + hd * math.sin(t)) for t in [math.pi / 2.0 * i / 12 for i in range(1, 12)]] + [(0.0, h + hd)]
    return mf.Manifold.revolve(mf.CrossSection([pts]), seg)


def cap(d):
    """Ventilkappe als eigenes Teil (Generator). Flach: liegt auf dem Deckel, Oeffnung oben (das Gewinde steht senkrecht, keine
    Bruecke); gewoelbt: steht auf der Oeffnung, Decke innen als 45-Grad-Kegel. -> dict(parts, facts, notes)"""
    V = valve(d)
    p = V['p']
    tl, dp = sizes(d)
    fine = int(d.get('fine', 1))
    seg = max(gc.QUALITY[fine]['ring'], SEG)
    dome = d.get('top') == 'dome'
    C, r_out, _r_in = cavity(V, tl, dp, d['tol'], fine, roof=dome)
    groove = 0.45 if d['grip'] == 'knurl' else 0.0
    od_min = 2.0 * (r_out + WALL + groove)
    od = float(d['od']) if d['od'] else math.ceil((od_min + 0.5) * 2.0 - 1e-9) / 2.0
    if od < od_min - 1e-6:
        raise MechError(T('Der Außendurchmesser ist zu klein: mindestens %s mm (%s mm Wand um das Gewinde).') % (_num(od_min, 1), _num(WALL, 1)))
    h = dp + TOP
    B = _grip(d['grip'], od, h, seg)
    if dome:
        B = B + _dome(od / 2.0 - groove if d['grip'] != 'hex' else od / 2.0, h, seg)
    P = B - C
    if not dome:
        P = P.mirror((0.0, 0.0, 1.0)).translate((0.0, 0.0, h))
    notes = []
    if p < 0.9:
        notes.append(T('Feines Gewinde (Steigung %s mm): mit 0,1 bis 0,12 mm Schichthöhe drucken.') % _num(p, 2))
    if d['tol'] < 0.15:
        notes.append(T('Weniger als 0,15 mm Spiel: gedruckte Feingewinde klemmen leicht - erst eine Kappe zur Probe drucken.'))
    if d.get('valve') == 'own':
        notes.append(T('Eigenes Gewinde: Durchmesser und Steigung am Ventil messen (Gewindelehre oder Messschieber).'))
    elif d.get('valve') == 'dv':
        notes.append(T('Dunlop: die Kappe sitzt oben auf dem Ventileinsatz (wie bei Presta, 5V2) - an deinem Ventil nachprüfen.'))
    elif d.get('valve') == 'svt':
        notes.append(T('Presta ohne Gewinde am Schaft: die Kappe sitzt auf der Spitze (5V2) - an deinem Ventil nachprüfen.'))
    k1, k2, k3 = cap_dims(d)
    facts = [(T('Ventil'), T(NAMES[d.get('valve', 'av')])), (T('Gewinde'), thread_text(d)),
             (T('Gewinde der Kappe'), T('Kern Ø %s · Flanken Ø %s · Grund Ø %s mm') % (_num(k1, 2), _num(k2, 2), _num(k3, 2))),
             (T('Kappe'), T('Ø %s × %s mm, innen %s mm tief, Gewinde %s mm lang') % (_num(od, 1), _num(P.bounding_box()[5], 1), _num(dp, 1), _num(tl, 1)))]
    return dict(parts=[dict(mesh=P, color=d['color'], name=T('Ventilkappe'))], facts=facts, notes=notes)


# ------------------------------------------------------------------ fuer ein Objekt (Werkzeug, hc/valvemode.py)
DEFAULTS = dict(valve='av', own_d=8.0, own_p=0.8, mode='insert', thread_l=0.0, depth=0.0, tol=0.15, gap=0.15, socket=False,
                height=0.0, split='none', cut=0.0, hexpins=False, pin_s=3.0, pin_tol=0.15, dx=0.0, dy=0.0)          # jede Figur startet so
LIMITS = dict(own_d=(3.0, 20.0), own_p=(0.3, 2.0), thread_l=(0.0, 15.0), depth=(0.0, 30.0), tol=(0.0, 0.8), gap=(0.0, 0.5),
              height=(0.0, 400.0), cut=(-200.0, 200.0), pin_s=(2.0, 8.0), pin_tol=(0.0, 0.5), dx=(-200.0, 200.0), dy=(-200.0, 200.0))


def norm(d):
    o = dict(DEFAULTS)
    o.update({k: v for k, v in (d or {}).items() if k in DEFAULTS})
    for k, (lo, hi) in LIMITS.items():
        try:
            o[k] = min(hi, max(lo, float(o[k])))
        except (TypeError, ValueError):
            o[k] = DEFAULTS[k]
    if o['valve'] not in dict(VALVES):
        o['valve'] = 'av'
    if o['mode'] not in dict(MODES):
        o['mode'] = 'insert'
    if o['split'] not in dict(SPLITS):
        o['split'] = 'none'
    o['socket'] = bool(o['socket'])
    o['hexpins'] = bool(o['hexpins'])
    return o


def insert_solid(d, fine=FINE):
    """Einsatz: Sechskant (Wand WALL um den Gewindegrund), Oeffnung bei z = 0 unten, Deckel oben. -> (Manifold, s, Hoehe)"""
    tl, dp = sizes(d)
    C, r_out, _r_in = cavity(valve(d), tl, dp, d['tol'], fine)
    s = math.ceil(2.0 * (r_out + WALL) * 2.0 - 1e-9) / 2.0
    h = dp + TOP
    return mf.Manifold.extrude(tc._hexagon(s), h) - C, s, h


def insert_hole(s, h, gap):
    """Loch fuer den Einsatz (Spalt gap ringsum fuer den Kleber), ab z = -1 bis h + gap, darueber eine Sechskant-Pyramide mit
    45 Grad (stuetzfrei, wenn das Objekt aufrecht gedruckt wird). -> (Manifold, Eckradius, Hoehe samt Decke)"""
    sg = s + 2.0 * gap
    e = sg / math.sqrt(3.0)
    hole = mf.Manifold.extrude(tc._hexagon(sg), h + gap + 1.0).translate((0.0, 0.0, -1.0))
    roof = mf.Manifold.cylinder(e, e, 0.0, 6).translate((0.0, 0.0, h + gap - 0.01))
    return hole + roof, e, h + gap + e


def _vol(X):
    return float(X.volume()) if not X.is_empty() else 0.0


def _spot(M, z0, H, r_need, cx, cy):
    """Stelle an der Unterseite fuer das Loch: dort, wo das Objekt ueber die ganze Lochhoehe Material hat - moeglichst die
    Mitte (cx, cy), sonst der Punkt mit der dicksten Wand. -> ((x, y) oder None, groesster moeglicher Radius)"""
    top = M.bounding_box()[5]
    R = None
    for z in sorted({z0 + 0.3, z0 + H * 0.5, min(z0 + H, top - 0.3)}):
        cs = M.slice(z)
        R = cs if R is None else R ^ cs
    if R is None or R.is_empty():
        return None, 0.0
    probe = mf.CrossSection.square((0.02, 0.02), True).translate((cx, cy))
    inner = R.offset(-r_need, mf.JoinType.Round)
    if not inner.is_empty() and (inner ^ probe).area() > 1e-6:
        return (cx, cy), r_need
    if inner.is_empty():                                         # nirgends genug Material: Mitte (fuer einen Sockel)
        return None, _deepest(R)[1]

    def near(p):
        b = p.bounds()
        return ((b[0] + b[2]) / 2.0 - cx) ** 2 + ((b[1] + b[3]) / 2.0 - cy) ** 2
    piece = min(inner.decompose(), key=near)                     # das Stueck, das der Mitte am naechsten liegt
    return _deepest(piece)[0], r_need


def _deepest(R):
    """dickste Stelle einer Flaeche: so weit schrumpfen, bis fast nichts bleibt; bei mehreren Stuecken das groesste.
    -> ((x, y), Abstand zum Rand)"""
    lo, hi = 0.0, max(R.bounds()[2] - R.bounds()[0], R.bounds()[3] - R.bounds()[1])
    for _i in range(14):
        mid = (lo + hi) / 2.0
        if R.offset(-mid, mf.JoinType.Round).is_empty():
            hi = mid
        else:
            lo = mid
    rest = max(R.offset(-lo, mf.JoinType.Round).decompose(), key=lambda p: p.area())
    b = rest.bounds()
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), lo


def plan(M, d):
    """Alles fuer die Vorschau und das Ergebnis. M: Objekt in Weltkoordinaten. -> dict"""
    d = norm(d)
    if M is None or M.is_empty():
        raise MechError(T('Das Objekt ist leer.'))
    b = M.bounding_box()
    z0, h0 = b[2], b[5] - b[2]
    k = 1.0
    if d['height'] > 0.0 and h0 > 1e-6:
        k = d['height'] / h0
        cx0, cy0 = (b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0
        M = M.translate((-cx0, -cy0, -z0)).scale((k, k, k)).translate((cx0, cy0, z0))
        b = M.bounding_box()
    tl, dp = sizes(d)
    if d['mode'] == 'insert':
        I, s, hI = insert_solid(d)
        cut, e, H = insert_hole(s, hI, d['gap'])
        r_hole = e
    else:
        cut, r_out, _r_in = cavity(valve(d), tl, dp, d['tol'], FINE, roof=True)
        I, s, hI, r_hole, H = None, 0.0, 0.0, r_out + 0.15, dp + r_out
    r_need = r_hole + WALL_OBJ
    cx, cy = (b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0
    spot, r_max = _spot(M, z0, H, r_need, cx, cy)
    if spot is None:
        spot = (cx, cy)
    px, py = spot[0] + d['dx'], spot[1] + d['dy']
    warn = []
    sock = None
    if d['socket']:
        rs = r_need + 0.6
        col = mf.Manifold.cylinder(b[5] - z0 + 2.0, rs, rs, SEG).translate((px, py, z0 - 1.0))
        touch = M ^ col
        if touch.is_empty():
            raise MechError(T('Über dieser Stelle ist kein Material für den Sockel - Lage verschieben.'))
        top = max(z0 + H + TOP, touch.bounding_box()[2] + 1.5)
        sock = mf.Manifold.cylinder(top - z0, rs, rs, SEG).translate((px, py, z0))
        M = M + sock
    need = mf.Manifold.cylinder(H, r_need, r_need, SEG).translate((px, py, z0))
    miss = _vol(need - M) / max(_vol(need), 1e-9)
    if miss > 0.01:
        warn.append(('Um das Loch fehlt Material (%d %% der Wand) - Sockel einschalten oder Lage verschieben.', (int(round(100.0 * miss)),)))
    if b[5] - z0 < H + 0.5:
        warn.append(('Das Objekt ist niedriger als das Loch (%s mm) - Höhe vergrößern oder Sockel einschalten.', (_num(H, 1),)))
    return dict(d=d, M=M, k=k, z0=z0, px=px, py=py, H=H, r_need=r_need, r_max=r_max, insert=I, s=s, h_ins=hI,
                cut=cut.translate((px, py, z0)), sock=sock, warn=warn, miss=miss)


def _frame(axis):
    """Drehung, die die Normale der Schnittebene auf +Z bringt, und ihre Umkehrung. x: (x, y, z) -> (-z, y, x);
    y: (x, y, z) -> (x, -z, y) - die Ebene x = a bzw. y = a liegt danach bei z = a."""
    if axis == 'x':
        return (0.0, -90.0, 0.0), (0.0, 90.0, 0.0)
    return (90.0, 0.0, 0.0), (-90.0, 0.0, 0.0)


def plane_at(P):
    """Lage der Schnittebene: durch die Achse der Kappe, verschoben um 'Lage des Schnitts'"""
    d = P['d']
    return (P['px'] if d['split'] == 'x' else P['py']) + d['cut']


def _halves(F, d, at):
    """Objekt an der Ebene x = at (bzw. y = at) teilen. -> ([Haelfte 1, 2] wie sie stehen, [dieselben mit der Schnittflaeche unten])"""
    if d['split'] == 'x':
        A, B = F.trim_by_plane((-1.0, 0.0, 0.0), -at), F.trim_by_plane((1.0, 0.0, 0.0), at)       # x <= at, x >= at
        return [A, B], [A.rotate((0.0, 90.0, 0.0)), B.rotate((0.0, -90.0, 0.0))]
    A, B = F.trim_by_plane((0.0, -1.0, 0.0), -at), F.trim_by_plane((0.0, 1.0, 0.0), at)           # y <= at, y >= at
    return [A, B], [A.rotate((-90.0, 0.0, 0.0)), B.rotate((90.0, 0.0, 0.0))]


def plane_sheet(P, at):
    """duenne Platte in der Schnittebene (nur fuer die Vorschau)"""
    b = P['M'].bounding_box()
    if P['d']['split'] == 'x':
        return mf.Manifold.cube((0.3, b[4] - b[1] + 4.0, b[5] - b[2] + 4.0), True).translate((at, (b[1] + b[4]) / 2.0, (b[2] + b[5]) / 2.0))
    return mf.Manifold.cube((b[3] - b[0] + 4.0, 0.3, b[5] - b[2] + 4.0), True).translate(((b[0] + b[3]) / 2.0, at, (b[2] + b[5]) / 2.0))


PIN_WALL = 1.2                    # so viel Figur bleibt mindestens um ein Stiftloch


def pin_spec(d):
    """Sechskant-Passstifte -> dict(s, s_hole, depth, length) oder None (nur bei Haelften und eingeschaltet)"""
    if d.get('split', 'none') == 'none' or not d.get('hexpins'):
        return None
    s = float(d['pin_s'])
    depth = max(3.0, 1.2 * s)
    return dict(s=s, s_hole=s + 2.0 * float(d['pin_tol']), depth=depth, length=2.0 * depth - 0.4)


def _inside(polys, P):
    """gerade-ungerade-Regel: liegen die Punkte P (n, 2) in den Umrissen?"""
    inside = np.zeros(len(P), bool)
    px, py = P[:, 0:1], P[:, 1:2]
    for poly in polys:
        q = np.asarray(poly, float)
        x1, y1 = q[:, 0], q[:, 1]
        x2, y2 = np.roll(x1, -1), np.roll(y1, -1)
        cut = (y1 > py) != (y2 > py)
        xi = x1 + (py - y1) * (x2 - x1) / np.where(y2 == y1, 1e-12, y2 - y1)
        inside ^= (cut & (px < xi)).sum(1) % 2 == 1
    return inside


def pin_plan(F, d, at):
    """Wo die Passstifte hinkommen (u, v im gedrehten Rahmen) und wie tief ihre Loecher sind: nur dort, wo das Loch samt PIN_WALL
    Wand auf BEIDEN Seiten ganz in der Figur steckt - geprueft an Schnitten parallel zur Ebene und danach je Stift genau
    (Boolesch). Mindestens zwei, wenn Platz ist, so weit auseinander wie moeglich; reicht der Platz nicht, werden die Loecher
    flacher (bis 2 mm). -> ([(u, v)], Lochtiefe)"""
    spec = pin_spec(d)
    if spec is None:
        return [], 0.0
    Fr = F.rotate(_frame(d['split'])[0])
    best = ([], spec['depth'])
    for dep in sorted({spec['depth'], 3.0, 2.5, 2.0}, reverse=True):
        if dep > spec['depth']:
            continue
        pins = _pins_at(Fr, spec, at, dep)
        if len(pins) > len(best[0]):
            best = (pins, dep)
        if len(pins) >= 2:
            break
    return best


def _pins_at(Fr, spec, at, dep):
    reach = dep + PIN_WALL
    R = None
    for o in (-reach, -dep, -dep / 2.0, -0.2, 0.2, dep / 2.0, dep, reach):
        cs = Fr.slice(at + o)
        R = cs if R is None else R ^ cs
        if R.is_empty():
            return []
    e = spec['s_hole'] / math.sqrt(3.0) + PIN_WALL                 # Eckradius des Lochs + Wand
    R = R.offset(-e, mf.JoinType.Round)
    if R.is_empty():
        return []
    b = R.bounds()
    us, vs = np.meshgrid(np.arange(b[0], b[2] + 0.25, 0.5), np.arange(b[1], b[3] + 0.25, 0.5))
    G = np.stack([us.ravel(), vs.ravel()], 1)
    G = G[_inside(R.to_polygons(), G)]
    sw = spec['s_hole'] + 2.0 * PIN_WALL

    def solid(u, v):                                             # Loch + Wand, muss ganz in der Figur liegen
        env = mf.Manifold.extrude(tc._hexagon(sw), 2.0 * reach).translate((u, v, at - reach))
        return _vol(env - Fr) < 1e-3
    chosen = []
    for _try in range(6):
        if not len(G) or len(chosen) >= 2:
            break
        if not chosen:
            pick = G[np.argmax(((G - G.mean(0)) ** 2).sum(1))]
        else:
            dmin = np.min([((G - c) ** 2).sum(1) for c in chosen], axis=0)
            if dmin.max() < (2.0 * e) ** 2:                      # kein zweiter Platz ohne Ueberschneidung
                break
            pick = G[np.argmax(dmin)]
        if solid(*pick):
            chosen.append(tuple(float(x) for x in pick))
        G = G[((G - pick) ** 2).sum(1) > 1.0]                    # diesen Punkt (und die naechsten) nicht noch einmal
    return chosen


def _pin_holes(pins, d, at, dep):
    spec = pin_spec(d)
    one = mf.Manifold.extrude(tc._hexagon(spec['s_hole']), 2.0 * dep)
    holes = mf.Manifold.batch_boolean([one.translate((u, v, at - dep)) for u, v in pins], mf.OpType.Add)
    return holes.rotate(_frame(d['split'])[1])


def pin_part(d, dep):
    """Sechskant-Passstift (zweimal die Lochtiefe weniger 0,4 mm): liegt zum Drucken auf einer Flaeche (laengs X)"""
    spec = pin_spec(d)
    hexa = mf.Manifold.extrude(tc._hexagon(spec['s']).rotate(30.0), 2.0 * dep - 0.4).rotate((0.0, 90.0, 0.0))
    return hexa.translate((0.0, 0.0, -hexa.bounding_box()[2]))


def make(P):
    """-> dict(fig: Objekt mit Loch/Gewinde (und Stift-Loechern) wie es steht, halves_at: die Haelften wie sie stehen (fuer die
    Vorschau), at: Lage der Schnittebene oder None, pieces: [(Netz, Rolle)] - die Figur bleibt an ihrem Platz, Haelften liegen
    dort mit der Schnittflaeche unten; Kappe und Stifte rechts daneben -, insert_at, pins: (u, v) der Stifte, warn: Hinweise)"""
    d, F = P['d'], P['M'] - P['cut']
    if F.is_empty() or F.status() != mf.Error.NoError:
        raise MechError(T('Das Loch ließ sich nicht in das Objekt schneiden.'))
    ins_at = None
    if P['insert'] is not None:
        ins_at = P['insert'].translate((P['px'], P['py'], P['z0']))
    at, pins, dep, warn, halves_at = None, [], 0.0, [], []
    bb = P['M'].bounding_box()
    yc = (bb[1] + bb[4]) / 2.0
    out = []
    if d['split'] == 'none':
        out.append((F, 'fig'))                                   # bleibt, wo die Figur steht
        x = bb[3] + LAY_SIDE
    else:
        at = plane_at(P)
        if pin_spec(d) is not None:
            pins, dep = pin_plan(F, d, at)
            if pins:
                F = F - _pin_holes(pins, d, at, dep)
            if len(pins) < 2:
                warn.append(('Nur %d Passstift(e) passen, ohne die Figur zu durchstoßen - Schnitt verschieben oder kleinere Stifte.', (len(pins),)))
        halves_at, lying = _halves(F, d, at)
        if any(X.is_empty() for X in halves_at):
            raise MechError(T('Der Schnitt liegt neben der Figur - „Lage des Schnitts“ ändern.'))
        x = bb[0]
        for i, X in enumerate(lying):
            X = X.translate((0.0, 0.0, -X.bounding_box()[2]))
            xb = X.bounding_box()
            out.append((X.translate((x - xb[0], yc - (xb[1] + xb[4]) / 2.0, 0.0)), 'half%d' % (i + 1)))
            x += xb[3] - xb[0] + LAY_GAP
    extra = []
    if P['insert'] is not None:
        extra.append((P['insert'].mirror((0.0, 0.0, 1.0)).translate((0.0, 0.0, P['h_ins'])), 'insert'))   # Deckel unten
    extra += [(pin_part(d, dep), 'pin%d' % (i + 1)) for i in range(len(pins))]
    for X, role in extra:
        xb = X.bounding_box()
        out.append((X.translate((x - xb[0], yc - (xb[1] + xb[4]) / 2.0, -xb[2])), role))
        x += xb[3] - xb[0] + LAY_GAP
    return dict(fig=F, halves_at=halves_at, at=at, pieces=out, insert_at=ins_at, pins=pins, pin_depth=dep, warn=warn)


def info(P, r=None):
    d = P['d']
    lines = [thread_text(d)]
    tl, dp = sizes(d)
    if d['mode'] == 'insert':
        lines.append(T('Kappe: Sechskant %s mm, %s mm hoch - Form in der Figur %s mm (Spiel %s mm)') % (
            _num(P['s'], 1), _num(P['h_ins'], 1), _num(P['s'] + 2.0 * d['gap'], 2), _num(d['gap'], 2)))
    else:
        lines.append(T('Gewinde direkt in der Figur: %s mm lang, Hohlraum %s mm tief') % (_num(tl, 1), _num(dp, 1)))
    if abs(P['k'] - 1.0) > 1e-6:
        lines.append(T('Objekt auf %s %% skaliert') % _num(100.0 * P['k'], 0))
    lines.append(T('Wand um das Loch: %s') % (T('reicht') if P['miss'] <= 0.01 else T('zu dünn')))
    if r is not None and r.get('at') is not None:
        lines.append(T('Schnitt quer zu %s bei %s mm (%s mm neben der Kappe)') % (d['split'].upper(), _num(r['at'], 1), _num(d['cut'], 1)))
        spec = pin_spec(d)
        if spec is not None and r['pins']:
            lines.append(T('Passstifte: %d × Sechskant SW %s mm, %s mm lang - Löcher SW %s mm, je %s mm tief') % (
                len(r['pins']), _num(spec['s'], 1), _num(2.0 * r['pin_depth'] - 0.4, 1), _num(spec['s_hole'], 2), _num(r['pin_depth'], 1)))
    return lines


def demo():
    """Kachelbild "Figur als Ventilkappe": eine runde Figur mit Sechskant-Loch und daneben der Einsatz. -> [(Netz, Farbe)]"""
    d = norm({})
    I, s, hI = insert_solid(d, fine=0)
    cut, _e, _H = insert_hole(s, hI, d['gap'])
    body = mf.Manifold.sphere(11.0, 48).translate((0.0, 0.0, 9.0)) + mf.Manifold.cylinder(6.0, 8.0, 8.0, 48)
    fig = body.trim_by_plane((0.0, 0.0, 1.0), 0.0) - cut
    ins = I.translate((17.0, 0.0, 0.0))
    return [(fig, '#7d8590'), (ins, INSERT_COLOR)]
