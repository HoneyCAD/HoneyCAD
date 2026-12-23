# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Schrauben und Muttern mit echtem Gewinde rechnen (ohne Tk; manifold3d + numpy).

Gewinde: metrisches ISO-Spitzgewinde (60 Grad, Grundprofil nach ISO 68-1: Kopf P/8 flach, Grund P/4 flach, Tiefe 0,5413 P) oder
Trapezgewinde (30 Grad, DIN 103). Der Stirnschnitt des Gewindes wird schraubenfoermig hochgezogen (hc.gearcalc.helix_body).
Toleranz: das Gewinde der Schraube wird rundum (Kopf, Grund UND Flanken) um die halbe Toleranz zurueckgesetzt, das Muttergewinde
um die halbe groesser - zusammen bleibt ueberall die Toleranz als Luft.

Normmasse (Kopf, Schluesselweite, Mutternhoehe ...): SIZES; Quellen in Claude-Context/WISSEN/Mechanik_Generatoren.md
"""
import math

import manifold3d as mf
import numpy as np

from . import gearcalc as gc
from .gearcalc import MechError, PI, _num
from .i18n import T

# Name: d, Steigung P, Schluesselweite s und Kopfhoehe k (Sechskant DIN 933 / ISO 4017), Mutterhoehe m (DIN 934),
#       dk Zylinderkopf (DIN 912; Kopfhoehe = d), Innensechskant key, Linsenkopf dkp / kp (ISO 7045), Senkkopf dks (ISO 10642),
#       Schlitzbreite n (ISO 1207), Kreuzschlitz-Spannweite ph (ISO 4757, Form H)
_T = [('M2', 2.0, 0.4, 4.0, 1.4, 1.6, 3.8, 1.5, 4.0, 1.6, 4.0, 0.5, 2.0),
      ('M2,5', 2.5, 0.45, 5.0, 1.7, 2.0, 4.5, 2.0, 5.0, 2.1, 5.0, 0.6, 2.6),
      ('M3', 3.0, 0.5, 5.5, 2.0, 2.4, 5.5, 2.5, 5.6, 2.4, 6.0, 0.8, 3.0),
      ('M4', 4.0, 0.7, 7.0, 2.8, 3.2, 7.0, 3.0, 8.0, 3.1, 8.0, 1.2, 4.4),
      ('M5', 5.0, 0.8, 8.0, 3.5, 4.0, 8.5, 4.0, 9.5, 3.7, 10.0, 1.2, 4.9),
      ('M6', 6.0, 1.0, 10.0, 4.0, 5.0, 10.0, 5.0, 12.0, 4.6, 12.0, 1.6, 6.9),
      ('M8', 8.0, 1.25, 13.0, 5.3, 6.5, 13.0, 6.0, 16.0, 6.0, 16.0, 2.0, 9.0),
      ('M10', 10.0, 1.5, 17.0, 6.4, 8.0, 16.0, 8.0, 20.0, 7.5, 20.0, 2.5, 10.1),
      ('M12', 12.0, 1.75, 19.0, 7.5, 10.0, 18.0, 10.0, 24.0, 9.0, 24.0, 3.0, 12.0),
      ('M14', 14.0, 2.0, 22.0, 8.8, 11.0, 21.0, 12.0, 28.0, 10.5, 27.0, 3.0, 13.0),
      ('M16', 16.0, 2.0, 24.0, 10.0, 13.0, 24.0, 14.0, 32.0, 12.0, 30.0, 4.0, 14.0),
      ('M20', 20.0, 2.5, 30.0, 12.5, 16.0, 30.0, 17.0, 40.0, 15.0, 36.0, 5.0, 16.0),
      ('M24', 24.0, 3.0, 36.0, 15.0, 19.0, 36.0, 19.0, 48.0, 18.0, 39.0, 5.0, 18.0)]
_K = ('d', 'pitch', 's', 'k', 'm', 'dk', 'key', 'dkp', 'kp', 'dks', 'slot', 'ph')
SIZES = {r[0]: dict(zip(_K, r[1:])) for r in _T}
ORDER = [r[0] for r in _T]
HEADS = [('hex', 'Sechskant'), ('cyl', 'Zylinder (rund)'), ('pan', 'Linse (rund, flach)'), ('csk', 'Senkkopf'), ('none', 'Ohne Kopf')]
DRIVES = [('none', 'Keiner'), ('hexsocket', 'Innensechskant'), ('cross', 'Kreuzschlitz'), ('slot', 'Schlitz')]
FORMS = [('iso', 'Metrisch (60°)'), ('trap', 'Trapez (30°)')]


def head_size(d, head):
    """Kopfdurchmesser (bzw. Schluesselweite) und Kopfhoehe fuer einen Nenndurchmesser, zwischen den Normgroessen eingepasst"""
    xs = [SIZES[n]['d'] for n in ORDER]

    def ip(key):
        return float(np.interp(d, xs, [SIZES[n][key] for n in ORDER]))
    if head == 'hex':
        return ip('s'), ip('k')
    if head == 'cyl':
        return ip('dk'), d
    if head == 'pan':
        return ip('dkp'), ip('kp')
    if head == 'csk':
        dk = ip('dks')
        return dk, (dk - d) / 2.0 + 0.05 * d
    return 0.0, 0.0


def profile(form, pitch):
    """-> (halber Flankenwinkel als tan, Anteil der flachen Zahnkoepfe an der Teilung, Gewindetiefe); form darf auch so ein
    fertiges Profil sein (Ventilgewinde nach ISO 4570, hc/valvecalc.py)"""
    if isinstance(form, tuple):
        return form
    if form == 'trap':
        ac = 0.15 if pitch <= 1.5 else (0.25 if pitch <= 5.0 else 0.5)
        return math.tan(math.radians(15.0)), 0.366, 0.5 * pitch + ac
    return math.tan(math.radians(30.0)), 0.125, 0.5413 * pitch


def thread_section(d_major, pitch, starts, form, dr, per_turn, grow=1.0):
    """Stirnschnitt eines Gewindes (Bolzenform): Aussendurchmesser d_major, im Radius um dr verschoben; grow streckt die Ecken
    nach aussen (fuer das Muttergewinde: die Sehnen der Facetten liegen dann nie innerhalb des Sollmasses)"""
    ta, crest, depth = profile(form, pitch)
    fl = depth * ta / pitch                                      # Flanke als Anteil der Teilung
    ca = 1.0 / math.sqrt(1.0 + ta * ta)                          # die Flanke um denselben Betrag wie den Radius versetzen: der Gang
    crest = max(0.02, crest + 2.0 * dr * (1.0 - ta * ca) / ca / pitch)   # wird laengs der Achse duenner (Schraube) bzw. dicker (Mutter)
    if crest / 2.0 + fl > 0.5:
        raise MechError(T('Diese Steigung ist für die Gewindeform zu klein.'))
    r_out = d_major / 2.0 + dr
    r_in = r_out - depth
    if r_in < 0.3:
        raise MechError(T('Die Steigung ist für diesen Durchmesser zu groß (das Gewinde reicht bis zur Mitte).'))
    u = np.unique(np.concatenate([np.arange(per_turn) / float(per_turn), [crest / 2.0, crest / 2.0 + fl, 1.0 - crest / 2.0 - fl, 1.0 - crest / 2.0]]))
    w = np.minimum(u, 1.0 - u)
    r = np.where(w <= crest / 2.0, r_out, np.where(w >= crest / 2.0 + fl, r_in, r_out - (w - crest / 2.0) * pitch / ta))
    pts = []
    for i in range(starts):
        th = 2.0 * PI * (i + u) / starts
        pts += list(zip((grow * r * np.cos(th)).tolist(), (grow * r * np.sin(th)).tolist()))
    return mf.CrossSection([pts]), r_out, r_in


SAG = {0: 0.04, 1: 0.02, 2: 0.01, 3: 0.005}                     # groesste Abweichung der Facetten vom runden Gewinde (mm)


def thread_body(d_major, pitch, starts, form, dr, length, hand, fine, outside=False):
    """Gewindebolzen der Laenge 'length', Mitte bei z = 0, Bezugslage in halber Laenge. outside: Facetten aussen um das
    Sollmass (Muttergewinde), sonst innen (Schraube) - so bleibt die Toleranz trotz Facetten erhalten.
    -> (Manifold, Aussenradius, Kernradius)"""
    r = d_major / 2.0
    per = max(int(round(360.0 / gc.QUALITY[fine]['helix'])), int(math.ceil(PI / math.acos(max(0.0, 1.0 - SAG[fine] / r)))))
    per = max(12, per + per % 2)
    lobe = max(per // max(1, starts), 10)
    grow = 1.0 / math.cos(PI / (lobe * starts)) ** 2 if outside else 1.0
    cs, r_out, r_in = thread_section(d_major, pitch, starts, form, dr, lobe, grow)
    return gc.helix_body(cs, length, pitch * starts, hand, fine, step=360.0 / (lobe * starts)), r_out, r_in


def _hexagon(s):
    r = s / math.sqrt(3.0)
    return mf.CrossSection([[(r * math.cos(math.radians(60.0 * i)), r * math.sin(math.radians(60.0 * i))) for i in range(6)]])


def _hex_prism(s, h, seg):
    """Sechskant mit Fase 30 Grad an beiden Stirnseiten (Schluesselweite s)"""
    e = 2.0 * s / math.sqrt(3.0)
    c = (e - 0.94 * s) / 2.0 * math.tan(math.radians(30.0))
    c = min(c, h * 0.2)
    rr = 0.47 * s
    ro = e / 2.0 + 0.05                                          # Huelle etwas groesser als das Eckmass: beruehrte sie die Ecken genau,
    co = c * (ro - rr) / (e / 2.0 - rr)                          # entstuenden dort Dreiecke ohne Flaeche
    env = mf.Manifold.revolve(mf.CrossSection([[(0.0, 0.0), (rr, 0.0), (ro, co), (ro, h - co), (rr, h), (0.0, h)]]), seg)
    return _hexagon(s).extrude(h) ^ env


def _drive(kind, d, dk, k, tol, size):
    """Aussparung fuer das Werkzeug, von z = 0 nach oben in den Kopf"""
    if kind == 'slot':
        n = size.get('slot', 0.25 * d) + tol
        t = min(0.45 * k, 0.6 * d)
        return mf.Manifold.cube((dk + 2.0, n, t + 0.01), True).translate((0.0, 0.0, t / 2.0))
    if kind == 'cross':
        m = min(size.get('ph', 1.1 * d), 0.9 * dk) + tol
        t = min(0.5 * m, 0.75 * k)
        th = 0.2 * m + tol
        wing = mf.Manifold.batch_hull([mf.Manifold.cube((m, th, 0.02), True).translate((0.0, 0.0, 0.0)),
                                       mf.Manifold.cube((0.35 * m, 0.5 * th, 0.02), True).translate((0.0, 0.0, t))])
        return wing + wing.rotate((0.0, 0.0, 90.0))
    if kind == 'hexsocket':
        key = min(size.get('key', 0.8 * d), 0.7 * dk) + tol
        t = min(0.55 * d, 0.7 * k)
        return _hexagon(key).extrude(t + 0.01).translate((0.0, 0.0, -0.01))
    return None


def _size_of(d):
    xs = [SIZES[n]['d'] for n in ORDER]
    return {key: float(np.interp(d, xs, [SIZES[n][key] for n in ORDER])) for key in ('slot', 'ph', 'key')}


def screw_body(d):
    """Schraube: Kopf unten (z = 0 ist die Werkzeugseite), Gewinde nach oben. -> (Manifold, Kopfhoehe, Mitte des Gewindes z, Laenge des Gewindes)"""
    q = gc.QUALITY[d['fine']]
    dn, pitch, starts, tol = d['d'], d['pitch'], int(d.get('starts', 1)), d['tol']
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    head = d.get('head', 'hex')
    dk, k = d.get('head_d', 0.0), d.get('head_h', 0.0)
    if head == 'none':
        dk = k = 0.0
    L = d['length']
    if head == 'csk':
        L = max(L - k, pitch)
    lt = d.get('thread_len', 0.0)
    lt = L if lt <= 0.01 or lt >= L else lt
    ls = L - lt
    seg = q['ring']
    T_, r_out, r_in = thread_body(dn, pitch, starts, d.get('form', 'iso'), -tol / 2.0, lt + 0.2, hand, d['fine'])
    ch = min(r_out - r_in + 0.15 * pitch, r_out * 0.6)
    z0 = k + ls
    lo = -0.2 if (k > 0.0 or ls > 0.0) else 0.0                 # in Kopf oder Schaft hineinragen; ohne beides: glatte Stirn
    env = mf.Manifold.revolve(mf.CrossSection([[(0.0, lo), (r_out + 0.1, lo), (r_out + 0.1, lt - ch), (r_out - ch, lt), (0.0, lt)]]), seg)
    thr = (T_.translate((0.0, 0.0, lt / 2.0 - 0.1)) ^ env).translate((0.0, 0.0, z0))
    parts = [thr]
    if ls > 0.01:
        parts.append(mf.Manifold.cylinder(ls + 0.1, r_out, r_out, seg).translate((0.0, 0.0, k - 0.05)))
    if head == 'hex':
        parts.append(_hex_prism(dk, k, seg))
    elif head == 'cyl':
        c = min(0.06 * dk, 0.2 * k)
        parts.append(mf.Manifold.revolve(mf.CrossSection([[(0.0, 0.0), (dk / 2.0 - c, 0.0), (dk / 2.0, c), (dk / 2.0, k), (0.0, k)]]), seg))
    elif head == 'pan':
        pts = [(0.0, 0.0), (0.3 * dk, 0.0)]
        pts += [(0.3 * dk + 0.2 * dk * math.sin(a), 0.65 * k * (1.0 - math.cos(a))) for a in np.linspace(0.0, PI / 2.0, 10)[1:]]
        pts += [(dk / 2.0, k), (0.0, k)]
        parts.append(mf.Manifold.revolve(mf.CrossSection([pts]), seg))
    elif head == 'csk':
        lip = 0.05 * dn
        parts.append(mf.Manifold.revolve(mf.CrossSection([[(0.0, 0.0), (dk / 2.0, 0.0), (dk / 2.0, lip), (r_out, k), (0.0, k)]]), seg))
    M = gc.union3(parts)
    cut = _drive(d.get('drive', 'none'), dn, dk, k, tol, _size_of(dn)) if head != 'none' else None
    if head == 'none' and d.get('drive', 'none') != 'none':          # Gewindestift: Werkzeug in der Stirn
        cut = _drive(d['drive'], dn, 2.0 * r_in, min(0.8 * dn, L / 2.0), tol, {kk: v * 0.55 for kk, v in _size_of(dn).items()})
    if cut is not None:
        M = M - cut
    return M, k, z0 + lt / 2.0 - 0.1, lt


def nut_body(d):
    """Sechskantmutter, liegt auf z = 0. -> (Manifold, Hoehe)"""
    q = gc.QUALITY[d['fine']]
    dn, pitch, starts, tol = d['d'], d['pitch'], int(d.get('starts', 1)), d['tol']
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    s, m = d['nut_s'], d['nut_h']
    if s < dn + 2.0 * 0.8:
        raise MechError(T('Die Schlüsselweite ist für dieses Gewinde zu klein.'))
    tap, r_out, r_in = thread_body(dn, pitch, starts, d.get('form', 'iso'), tol / 2.0, m + 2.0, hand, d['fine'], outside=True)
    N = _hex_prism(s, m, q['ring']) - tap.translate((0.0, 0.0, m / 2.0))
    cs = min(r_out - r_in + 0.1, 0.3 * m)                        # Ansenkung an beiden Seiten
    for z_, sg in ((0.0, 1.0), (m, -1.0)):
        cone = mf.Manifold.revolve(mf.CrossSection([[(0.0, -0.01), (r_out + 0.05, -0.01), (r_in, cs), (0.0, cs)]]), q['ring'])
        if sg < 0:
            cone = cone.mirror((0.0, 0.0, 1.0))
        N = N - cone.translate((0.0, 0.0, z_))
    return N, m


def fastener(d):
    """d['style'] 'screw' oder 'nut' (+ 'mate' = Gegenstueck dazu). -> dict(parts, notes, facts)"""
    is_screw = d['style'] == 'screw'
    want_s, want_n = is_screw or bool(d.get('mate')), (not is_screw) or bool(d.get('mate'))
    parts, notes = [], []
    pitch, starts = d['pitch'], int(d.get('starts', 1))
    hand = 1 if d.get('hand', 'r') == 'r' else -1
    ta, crest, depth = profile(d.get('form', 'iso'), pitch)
    S = N = None
    zmid = lt = k = 0.0
    if want_s:
        S, k, zmid, lt = screw_body(d)
        if d.get('head') == 'pan' and d['d'] > 10.5:
            notes.append(T('Linsenköpfe sind nur bis M10 genormt - die Kopfmaße darüber sind hochgerechnet.'))
    if want_n:
        N, m = nut_body(d)
    if S is not None:
        parts.append(dict(key='screw', name=T('Schraube'), mesh=S, color='#9aa0ab', flat=S))
    if N is not None:
        if S is not None:                                        # aufgeschraubt: Gewinde beider Teile in Deckung
            zn = max(k + 0.5, k + d['length'] - (k if d.get('head') == 'csk' else 0.0) - m - 2.0 * pitch)
            ang = 360.0 * ((zn + m / 2.0) - zmid) / (pitch * starts) * hand
            parts.append(dict(key='nut', name=T('Mutter'), mesh=N.rotate((0.0, 0.0, ang)).translate((0.0, 0.0, zn)), color='#f2b632', flat=N))
        else:
            parts.append(dict(key='nut', name=T('Mutter'), mesh=N, color='#f2b632', flat=N))
    lead = pitch * starts
    facts = [(T('Gewinde'), '%s × %s%s' % (_num(d['d'], 1), _num(pitch, 2), (' ' + T('(%d-gängig)') % starts) if starts > 1 else '')),
             (T('Kern-Ø'), _num(d['d'] - 2.0 * depth) + ' mm'),
             (T('Steigungswinkel'), _num(math.degrees(math.atan(lead / (PI * (d['d'] - depth)))), 1) + '°')]
    if want_s and d.get('head', 'hex') != 'none':
        facts.append((T('Kopf'), '%s × %s mm' % (_num(d.get('head_d', 0.0), 1), _num(d.get('head_h', 0.0), 1))))
    if want_n:
        facts.append((T('Mutter'), T('Schlüsselweite %s, Höhe %s mm') % (_num(d['nut_s'], 1), _num(d['nut_h'], 1))))
    return dict(parts=parts, notes=notes, facts=facts, zmid=zmid, k=k)
