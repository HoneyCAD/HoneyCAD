# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Loch-Schraube (seit 0.118.0, Ordner "Schrauben"): eine Schraube als LOCH zum Ausschneiden, ohne Gewinde - aufgebaut wie
"Schraube mit Gewinde" (Nutzer: "nur das wir hier kein gewinde verbauen und die schraube als 'Loch' erzeugt wird die wir dann zum
ausschneiden verwenden koennen"). Ersetzt die Kacheln M1 bis M12 (Form 'screw'); Projekte mit diesen Loechern oeffnen weiter.

Aufbau, Kopf oben: Schaft von z = 0 bis zur Kopfauflage, darueber die Aussparung des Kopfs - Zylinder- und Linsenkopf als Zylinder,
Sechskant als Sechskant (die Schraube dreht dann nicht mit), Senkkopf als Kegel. Auf Wunsch geht die Aussparung des Kopfs weiter
nach oben ("Freiraum ueber dem Kopf": der Kopf sitzt tiefer, das Werkzeug passt hinein) und am unteren Ende sitzt eine
Sechskant-Aussparung fuer eine Mutter, die sich ebenso nach unten verlaengern laesst.

Toleranz: auf jeden Durchmesser (Schaft, Kopf, Schluesselweite) - wie bei den alten Kacheln; Laengen ohne Zugabe. Nur die
Mutter-Aussparung wird 0,3 mm hoeher als die Mutter (wie die Mutterfalle des Schraubdoms, hc.bosscalc).

Masse ab M2 aus hc.threadcalc (Zylinderkopf DIN 912 / ISO 4762, Sechskant DIN 933 / ISO 4017, Linse ISO 7045, Senkkopf ISO 10642,
Mutter DIN 934; Quellen in Claude-Context/WISSEN/Mechanik_Generatoren.md). Unter M2 stehen dort keine Werte: die Koepfe werden von
M2 im Verhaeltnis verkleinert (Zylinderkopf M1 = 1,9 x 1 mm wie die alte Kachel), die Mutter kommt aus der Tabelle des
Schraubdoms (Richtwerte)."""
import math

import numpy as np

from . import bosscalc as bsc
from . import gearcalc as gc
from . import threadcalc as tc
from .gearcalc import MechError, _num
from .i18n import T

mf = bsc.mf

ORDER = ['M1'] + list(tc.ORDER)                  # M1 (wie die alte Kachel) und alle Groessen von "Schraube mit Gewinde"
HEADS = tc.HEADS
NUT_EXTRA = 0.3                                  # so viel hoeher als die Mutter wird ihre Aussparung (wie beim Schraubdom)


def size_d(name):
    return 1.0 if name == 'M1' else float(tc.SIZES[name]['d'])


def head_size(d, head):
    """Kopfdurchmesser (Sechskant: Schluesselweite) und Kopfhoehe fuer einen Nenndurchmesser. Ab M2 nach Norm (zwischen den
    Groessen eingepasst), darunter von M2 im Verhaeltnis verkleinert."""
    if d >= 2.0 - 1e-9 or head == 'none':
        return tc.head_size(d, head)
    w, h = tc.head_size(2.0, head)
    f = d / 2.0
    if head == 'cyl':
        return w * f, d                          # Zylinderkopf: Kopfhoehe = d (DIN 912); M1: 1,9 x 1 wie die alte Kachel
    if head == 'csk':
        dk = w * f
        return dk, (dk - d) / 2.0 + 0.05 * d     # Kegel 90 Grad wie in threadcalc
    return w * f, h * f


def nut_size(d):
    """Schluesselweite und Hoehe der Mutter (DIN 934); unter M2 Richtwerte aus der Tabelle des Schraubdoms"""
    rows = [(S['d'], S['nut_s'], S['nut_m']) for S in (bsc.SIZES[n] for n in bsc.ORDER) if S['nut_s'] > 0 and S['d'] < 2.0 - 1e-9]
    rows += [(tc.SIZES[n]['d'], tc.SIZES[n]['s'], tc.SIZES[n]['m']) for n in tc.ORDER]
    xs = [r[0] for r in rows]
    return float(np.interp(d, xs, [r[1] for r in rows])), float(np.interp(d, xs, [r[2] for r in rows]))


def fit_dims(d):
    """Kopf und Mutter passend zu d['d'] und d['head'] eintragen (Normgroesse gewaehlt, Kopfform oder Durchmesser geaendert)"""
    d = dict(d)
    d['head_d'], d['head_h'] = (round(v, 2) for v in head_size(float(d['d']), d.get('head', 'cyl')))
    d['nut_s'], d['nut_h'] = (round(v, 2) for v in nut_size(float(d['d'])))
    return d


def preset(d, name):
    """Normgroesse uebernehmen: Durchmesser, Kopf (fuer die gewaehlte Kopfform) und Mutter; die Laenge bleibt"""
    return fit_dims(dict(d, size=name, d=size_d(name)))


def hole(d):
    """-> dict(parts, facts, notes): die Loch-Schraube als EIN Koerper, Kopf oben (mechgen._arrange stellt sie auf z = 0)"""
    seg = gc.QUALITY[d['fine']]['ring']
    tol = float(d['tol'])
    dn, L, head = float(d['d']), float(d['length']), d.get('head', 'cyl')
    rs = (dn + tol) / 2.0
    dk = k = up = 0.0
    if head != 'none':
        dk, k, up = float(d['head_d']), float(d['head_h']), float(d.get('head_up', 0.0))
        if dk <= dn + 0.05:
            raise MechError(T('Der Kopf muss breiter sein als die Schraube.'))
    shaft = L - k if head == 'csk' else L                        # Senkkopf: die Laenge zaehlt mit Kopf
    if shaft < 0.3:
        raise MechError(T('Die Schraube ist nicht länger als ihr Senkkopf - Länge vergrößern.'))
    nut = bool(d.get('nut'))
    ns = nm = ndn = 0.0
    if nut:
        ns, nm, ndn = float(d['nut_s']), float(d['nut_h']) + NUT_EXTRA, float(d.get('nut_down', 0.0))
        if ns <= dn + 0.05:
            raise MechError(T('Die Mutter muss breiter sein als die Schraube.'))
        if nm >= shaft:
            raise MechError(T('Der Schaft ist zu kurz für die Mutter - Länge vergrößern.'))
    lo = min(0.1, nm / 2.0) if nut else 0.0                      # mit Mutter beginnt der Schaft in ihrer Aussparung (keine Doppelflaeche)
    R = (dk + tol) / 2.0
    top = shaft + k + up
    if head in ('cyl', 'pan'):
        prof = [(0.0, lo), (rs, lo), (rs, shaft), (R, shaft), (R, top), (0.0, top)]
    elif head == 'csk':
        lip = min(0.05 * dn, 0.5 * k)                            # schmaler Rand oben am Senkkopf wie in threadcalc
        prof = [(0.0, lo), (rs, lo), (rs, shaft), (R, shaft + k - lip), (R, top), (0.0, top)]
    elif head == 'hex':
        prof = [(0.0, lo), (rs, lo), (rs, shaft + min(0.1, k / 2.0)), (0.0, shaft + min(0.1, k / 2.0))]
    else:
        prof = [(0.0, lo), (rs, lo), (rs, shaft), (0.0, shaft)]
    parts = [mf.Manifold.revolve(mf.CrossSection([prof]), seg)]
    if head == 'hex':
        parts.append(tc._hexagon(dk + tol).extrude(k + up).translate((0.0, 0.0, shaft)))
    if nut:
        parts.append(tc._hexagon(ns + tol).extrude(nm + ndn).translate((0.0, 0.0, -ndn)))
    M = gc.union3(parts)

    facts = [(T('Loch'), T('Ø %s mm (Schraube %s + Toleranz %s)') % (_num(dn + tol, 2), _num(dn, 1), _num(tol, 2)))]
    if head in ('cyl', 'pan'):
        facts.append((T('Kopf'), T('Ø %s mm, %s mm tief') % (_num(dk + tol, 2), _num(k, 1))))
    elif head == 'hex':
        facts.append((T('Kopf'), T('Sechskant SW %s mm, %s mm tief') % (_num(dk + tol, 2), _num(k, 1))))
    elif head == 'csk':
        ang = 2.0 * math.degrees(math.atan2((dk - dn) / 2.0, max(1e-6, k - min(0.05 * dn, 0.5 * k))))
        facts.append((T('Kopf'), T('Senkung Ø %s mm, %s°') % (_num(dk + tol, 2), _num(ang, 0))))
    if head != 'none' and up > 0.0:
        facts.append((T('Freiraum über dem Kopf'), '%s mm' % _num(up, 1)))
    if nut:
        facts.append((T('Mutter'), T('Sechskant SW %s mm, %s mm hoch') % (_num(ns + tol, 2), _num(nm, 1))
                      + ((' + ' + T('%s mm Freiraum darunter') % _num(ndn, 1)) if ndn > 0.0 else '')))
    notes = []
    if dn < 2.0 - 1e-9:
        notes.append(T('Unter M2 sind Kopf und Mutter nicht genormt - ihre Maße sind von M2 verkleinert bzw. Richtwerte. Mit der '
                       'echten Schraube vergleichen.'))
    if head == 'pan' and dn > 10.5:
        notes.append(T('Linsenköpfe sind nur bis M10 genormt - die Kopfmaße darüber sind hochgerechnet.'))
    return dict(parts=[dict(key='hole', name=T('Loch-Schraube'), mesh=M, color=d['color'])], facts=facts, notes=notes)
