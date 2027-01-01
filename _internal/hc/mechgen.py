# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Mechanik-Generatoren (ohne Tk): Zahnriemen, Zahnriemenscheibe, Planetengetriebe, Schnecke mit Schneckenrad, Kegelraeder
(Hypoid), Schraubenraeder, Zahnstange, Schraube, Mutter.

Rechnung: hc.gearcalc (Verzahnungen), hc.beltcalc (Riemen), hc.threadcalc (Gewinde). Hier: Vorgaben, die Beschreibung der
Einstellungen fuer das Fenster (FIELDS - das Fenster hc.mechmode baut sich daraus), Anordnung der Teile und die Ablage als EIN
Netz-Objekt (params['mech'] = Einstellungen als JSON; "Generator bearbeiten" oeffnet es wieder).

Jeder Generator kann sein Gegenstueck mitbauen (Riemen <-> Scheiben, Schnecke <-> Rad, Zahnstange <-> Ritzel, Schraube <-> Mutter ...).
Toleranz = Luft zwischen den Teilen, wie in gearcalc / beltcalc / threadcalc beschrieben.
"""
import json
import math
import os
import time

import manifold3d as mf
import numpy as np

from . import beltcalc as bc
from . import bigletter as bgl
from . import braille as br
from . import gearcalc as gc
from . import hingecalc as hgc
from . import hirthcalc as hz
from . import hookcalc as hk
from . import dicecalc as dic
from . import pipecalc as ppc
from . import reliefcalc as rlf
from . import bosscalc as bsc
from . import qrgen as qg
from . import screwhole as sh
from . import springcalc as sp
from . import stircalc as stc
from . import snapcalc as snc
from . import surface as sf
from . import valvecalc as vcap
from . import vasecalc as vc
from . import threadcalc as tc
from .gearcalc import MechError      # noqa: F401  (fuer Aufrufer)
from . import i18n
from .i18n import T

STYLES = [('planet', 'Planetengetriebe'), ('worm', 'Schnecke mit Schneckenrad'), ('hypoid', 'Kegelräder (Hypoid)'),
          ('screwgear', 'Schraubenräder'), ('rack', 'Zahnstange'), ('hirth', 'Hirth-Verzahnung'), ('belt', 'Zahnriemen'), ('pulley', 'Zahnriemenscheibe'),
          ('screw', 'Schraube mit Gewinde'), ('holescrew', 'Loch-Schraube'), ('nut', 'Mutter'), ('boss', 'Schraubdom')] + [(k, sp.LABEL[k]) for k in sp.STYLES] + [('bigletter', 'Text-Großbuchstabe'), ('vase', 'Vase')] + [(k, hk.LABEL[k]) for k in hk.STYLES] + [(k, hgc.LABEL[k]) for k in hgc.STYLES] + [(k, snc.LABEL[k]) for k in snc.STYLES] + [('stir', 'Rührbesen'), ('relief', 'Relief aus Bild'), ('qr', 'QR-Code'), ('valve', 'Ventilkappe'), ('braille', 'Blindenschrift'), ('pipe', 'Rohradapter'), ('dice', 'Würfel')]
SPRINGS = set(sp.STYLES)                         # Federn: ein Teil, kein Gegenstueck
HOOKS = set(hk.STYLES)                           # Haken: ein Teil, Tragkraft als Richtwert unter der Vorschau
HINGES = set(hgc.STYLES)                         # Scharniere (seit 0.114.0)
CONNECTORS = set(snc.STYLES)                     # Steckverbinder (seit 0.187.0)
GROUPED = {'bigletter'}                          # Ablage als Gruppe benannter Teile (3MF-Export: je Teil ein Filament)
MULTICOLOR = {'qr', 'braille', 'dice'} | GROUPED         # Teile behalten ihre Farben im Entwurf (QR/Braille: Platte hell, Code dunkel)
SINGLE = {'pipe'}                                # immer genau ein Teil, trotzdem mit Toleranz (das Gegenstueck ist das Rohr)
SELF_LAYOUT = {'stir', 'dice', 'relief'} | GROUPED                 # legt seine Teile selbst aus (zusammengesteckt oder zum Drucken)
HOLE_STYLES = {'holescrew'}                      # das Ergebnis ist ein Loch (Ausschnitt-Werkzeug), siehe make_obj
NO_TOL = SPRINGS | {'vase'} | HOOKS | {'hg_living', 'qr', 'braille', 'dice', 'relief'}   # Generatoren ohne Toleranz-Regler (nichts muss zusammenpassen)
FINES = [(0, 'Grob'), (1, 'Entwurf'), (2, 'Fein'), (3, 'Sehr fein')]
TOL_MIN, TOL_MAX = 0.0, 1.5
MAX_TRIS = 1500000
HAND = [('r', 'Rechts'), ('l', 'Links')]
PLANET_HAND_HINT = ('Steigungsrichtung der Sonne (bei Pfeil: ihrer unteren Hälfte). Planeten und Hohlrad bekommen von selbst die '
                    'Gegenrichtung, damit alles ineinandergreift.')
TOOTH = [('spur', 'Gerade'), ('helical', 'Schräg'), ('herring', 'Pfeil')]
ALPHA = [(14.5, '14.5°'), (20.0, '20°'), (25.0, '25°'), (30.0, '30°')]
LAYOUT = [('mesh', 'Zusammengebaut'), ('print', 'Nebeneinander zum Drucken')]

COMMON = dict(tol=0.15, fine=1)
DEF = {
    'planet': dict(module=1.25, z_sun=18, z_planet=18, planets=3, tooth='herring', helix=25.0, alpha=20.0, width=10.0, wall=4.0,
                   bore_sun=5.0, flat=0.0, bore_planet=3.0, parts='all', hand='r', color='#f2b632'),
    'worm': dict(module=1.5, starts=1, z_wheel=30, d_worm=15.0, length=30.0, width=10.0, alpha=20.0, hand='r', throat=True,
                 bore=4.0, flat=0.0, bore_wheel=5.0, parts='both', layout='mesh', color='#3b6fd6'),
    'hypoid': dict(z_pinion=10, z_gear=30, module=2.0, width=10.0, spiral=35.0, offset=8.0, alpha=20.0, hand='r', body=3.0,
                   bore_gear=8.0, shaft_len=8.0, shaft_d=0.0, bore=0.0, flat=0.0, parts='both', layout='mesh', color='#9aa0ab'),
    'screwgear': dict(z1=15, z2=15, module=1.5, shaft=90.0, helix=45.0, width=12.0, alpha=20.0, hand='r', mate=True, bore=4.0,
                      flat=0.0, bore2=4.0, layout='mesh', color='#f2b632'),
    'rack': dict(module=2.0, teeth=10, width=10.0, base=6.0, tooth='spur', helix=20.0, alpha=20.0, hand='r', mate=True,
                 z_pinion=18, bore=5.0, flat=0.0, color='#9aa0ab'),
    'belt': dict(profile='GT2', form='round', zb=100, width=6.0, mate=False, z1=20, z2=20, flanges=2, flange_h=1.5, flange_t=1.0,
                 bore=5.0, flat=0.0, bore2=5.0, hub_d=0.0, hub_h=0.0, layout='mesh', color='#3a3f4b'),
    'pulley': dict(profile='GT2', z1=20, width=6.0, flanges=2, flange_h=1.5, flange_t=1.0, bore=5.0, flat=0.5, hub_d=0.0, hub_h=0.0,
                   mate=False, z2=40, zb=100, bore2=5.0, layout='mesh', color='#9aa0ab'),
    'screw': dict(size='M6', d=6.0, pitch=1.0, starts=1, form='iso', length=20.0, thread_len=0.0, head='hex', head_d=10.0, head_h=4.0,
                  drive='none', hand='r', mate=False, nut_s=10.0, nut_h=5.0, layout='mesh', color='#9aa0ab'),
    'nut': dict(size='M6', d=6.0, pitch=1.0, starts=1, form='iso', nut_s=10.0, nut_h=5.0, hand='r', mate=False, length=20.0,
                thread_len=0.0, head='hex', head_d=10.0, head_h=4.0, drive='none', layout='mesh', color='#f2b632'),
    # Federn (Rechnung hc.springcalc). mat / emod: Werkstoff fuer die Kennwerte unter der Vorschau
    'spr_comp': dict(dm=20.0, turns=5.0, length=40.0, section='rect', wire_w=2.4, wire_h=1.6, wire_d=2.0, ends='ring', hand='r',
                     mat='petg', emod=2000.0, color='#e8554e'),
    'spr_cone': dict(dm=26.0, dm2=10.0, turns=5.0, length=30.0, section='rect', wire_w=2.0, wire_h=1.6, wire_d=2.0, ends='ring',
                     hand='r', mat='petg', emod=2000.0, color='#f08c2a'),
    'spr_ext': dict(dm=14.0, turns=8.0, gap=0.6, section='rect', wire_w=2.0, wire_h=1.6, wire_d=1.8, eye='loop', eye_d=8.0,
                    hand='r', mat='petg', emod=2000.0, color='#3b6fd6'),
    'spr_tors': dict(dm=14.0, turns=4, angle=90.0, gap=0.5, leg1=20.0, leg2=20.0, section='rect', wire_w=2.0, wire_h=2.0,
                     wire_d=2.0, hand='r', mat='petg', emod=2000.0, color='#8cc84b'),
    'spr_spiral': dict(thick=1.0, width=6.0, turns=6.0, gap=1.4, hub_d=10.0, bore=5.0, flat=0.0, end='eye', eye_d=3.2, hand='r',
                       mat='petg', emod=2000.0, color='#f2b632'),
    'spr_leaf': dict(form='bow', length=80.0, camber=12.0, thick=2.0, width=10.0, eye_d=4.0, hole_d=0.0, pad=14.0, pad_t=6.0,
                     holes=1, pad_hole=3.2, mat='petg', emod=2000.0, color='#9aa0ab'),
    'spr_wave': dict(dm=30.0, width=4.0, thick=1.0, waves=6, wave_h=5.5, layers=4, flat_ends=True, mat='tpu', emod=26.0,
                     color='#3f8f6b'),
    'spr_meander': dict(beams=8, span=20.0, thick=1.2, gap=2.0, height=6.0, end='eye', hole_d=3.2, mat='petg', emod=2000.0,
                        color='#3b6fd6'),
    'spr_planar': dict(d_out=50.0, ring_w=6.0, hub_d=14.0, bore=5.0, flat=0.0, arms=3, arm_w=3.0, sweep=200.0, thick=1.6,
                       holes=3, hole_d=3.2, mat='petg', emod=2000.0, color='#e8554e'),
    # Vase (Rechnung hc.vasecalc). img = das Bild der Verzierung (PNG, Graustufen, base64) - steckt mit in den Einstellungen
    'vase': dict(dict(shape='classic', curve=50.0, sect='round', sides=6, soft=20.0, lobes=8, lobe_d=12.0, oval=70.0, twist=0.0,
                      wall_mode='hollow', wall=1.6, bottom=2.0, rim='round', drain=0.0,
                      deco='none', pattern='grooves', p_count=24, p_stretch=1.0, p_twist=0.0,
                      depth=1.0, relief='out', invert=False, zone_lo=0.0, zone_hi=100.0, zone_fade=3.0, safe=True, safe_deg=45.0,
                      img='', img_name='', im_mode='fade', im_n=1, im_rows=0, im_cover=80.0, im_fade=12.0, im_turn=0.0, im_fit=True,
                      im_rot=0, im_flip=False, im_crop_l=0.0, im_crop_r=0.0, im_crop_t=0.0, im_crop_b=0.0, im_auto=True,
                      im_bright=0.0, im_contrast=0.0, im_gamma=1.0, im_invert=False, im_levels=0, im_blur=1.0,
                      orn=0, color='#f2b632', **vc.shape_dims('classic')),
                 **{'o%d_%s' % (i, k): v for i in range(1, vc.ORN_MAX + 1)
                    for k, v in dict(kind=('star', 'flower', 'heart', 'sun')[i - 1], ang=90.0 * (i - 1), h=50.0, size=30.0, rot=0.0, depth=1.0, n=1).items()}),
}
HELP = {
    'planet': 'Sonnenrad in der Mitte, Planeten ringsum, außen das Hohlrad im Ring. Mit Pfeilverzahnung in einem Stück druckbar - die Räder halten sich gegenseitig.',
    'worm': 'Schnecke und genau dazu abgewälztes Schneckenrad: große Untersetzung auf kleinem Raum, die Achsen kreuzen sich im rechten Winkel.',
    'hypoid': 'Tellerrad mit Bogenzähnen und dazu abgewälztes Ritzel; mit Achsversatz (Hypoid) sitzt das Ritzel neben der Mitte und wird größer und kräftiger.',
    'screwgear': 'Zwei Schrägzahnräder, deren Achsen sich kreuzen (meist 90°) - für leichte Bewegungen.',
    'rack': 'Zahnstange, auf Wunsch mit passendem Ritzel: macht aus Drehen eine gerade Bewegung.',
    'belt': 'Zahnriemen nach Normprofil - rund, um zwei Scheiben gelegt oder als offenes Stück. Aus biegsamem Material (TPU) drucken.',
    'pulley': 'Zahnriemenscheibe nach Normprofil mit Bordscheiben, Bohrung und Nabe; auf Wunsch mit Gegenscheibe und Riemen.',
    'screw': 'Schraube mit echtem Gewinde: Normgröße wählen oder alle Maße frei einstellen; Kopf und Werkzeugaufnahme nach Wahl.',
    'nut': 'Sechskantmutter mit echtem Gewinde - Normgröße oder freie Maße, auf Wunsch mit passender Schraube.',
    'spr_comp': 'Schraubendruckfeder: drückt zurück, wenn man sie zusammenschiebt. Flache Endringe geben oben und unten eine gerade Auflage.',
    'spr_cone': 'Kegelige Druckfeder: unten weit, oben eng - steht sicher und wird beim Zusammendrücken sehr flach, wenn die Windungen ineinander passen.',
    'spr_ext': 'Zugfeder mit Ösen oder Haken an beiden Enden: zieht zurück, wenn man sie auseinanderzieht.',
    'spr_tors': 'Schenkelfeder (Drehfeder): die beiden Schenkel federn gegeneinander, wie bei einer Wäscheklammer. Sie sitzt auf einem Dorn.',
    'spr_spiral': 'Flache Spiralfeder wie in einer Uhr: die Nabe dreht sich gegen das äußere Ende. Im 3D-Druck die zuverlässigste Feder - sie liegt flach, die Schichten laufen längs des Bands.',
    'spr_leaf': 'Blattfeder: gewölbt mit Augen an beiden Enden (Last in der Mitte) oder gerade mit Befestigungsblock (Last am freien Ende). Bei der gewölbten muss ein Auge wandern können (Langloch oder Schwinge) - sind beide fest, ist sie um ein Vielfaches härter.',
    'spr_wave': 'Wellenfeder: gewellte Ringe übereinander, an den Scheiteln verbunden. Braucht bei gleicher Kraft viel weniger Höhe als eine Schraubenfeder.',
    'spr_meander': 'Flache Zickzack-Feder für Zug und Druck: liegt flach auf der Platte und lässt sich gut in andere Teile einbauen.',
    'spr_planar': 'Scheibe mit Spiralarmen (Membranfeder): die Nabe federt senkrecht zur Scheibe und bleibt dabei genau in der Mitte.',
    'vase': 'Vase aus einer Grundform (Fuß, Bauch, Hals, Öffnung), mit rundem, eckigem oder gewelltem Querschnitt. Die Außenwand trägt auf Wunsch ein Muster, ein Bild als Relief (hell = hoch) oder einzelne Ornamente.',
}
PRINT = {
    'planet': 'So wie es hier liegt, wird es gedruckt - alle Räder in einem Stück, ohne Stützen. Mit Pfeilverzahnung lassen sich die Räder danach nicht mehr auseinandernehmen (und nicht einzeln zusammenstecken).',
    'worm': 'Das Rad liegt flach. Die Schnecke am besten stehend drucken; bei 20° Eingriffswinkel hängen ihre Flanken über - feine Schichten oder 30° wählen.',
    'hypoid': 'Das Tellerrad liegt flach mit den Zähnen nach oben, das Ritzel steht auf seiner großen Stirnseite. „Nebeneinander zum Drucken“ legt beide so hin.',
    'screwgear': 'Beide Räder flach drucken („Nebeneinander zum Drucken“) und dann mit gekreuzten Achsen im angegebenen Achsabstand lagern.',
    'rack': 'So wie es hier liegt, wird es gedruckt: Zahnstange und Ritzel liegen flach, die Zähne stehen senkrecht - ohne Stützen.',
    'belt': 'Der Riemen wird hochkant gedruckt (die Zähne stehen senkrecht). TPU 95A oder weicher; 100 % Füllung.',
    'pulley': 'Die Scheibe liegt auf ihrer Bordscheibe; die schrägen Borde drucken ohne Stützen.',
    'screw': 'Die Schraube steht auf dem Kopf (Gewinde nach oben) und druckt ohne Stützen. Feine Schichten (0.1 bis 0.16 mm) machen das Gewinde sauber; kleine Gewinde unter M5 werden gedruckt schnell schwach.',
    'nut': 'Die Mutter liegt flach und druckt ohne Stützen. Feine Schichten (0.1 bis 0.16 mm) machen das Gewinde sauber.',
    'spr_comp': 'Stehend drucken, auf dem Endring. Die Windungen hängen frei über: mit Stützen drucken. Rechteckiger Draht wird gleichmäßiger als runder. PETG oder Nylon; PLA bricht und setzt sich schnell.',
    'spr_cone': 'Stehend drucken, mit der weiten Seite nach unten. Die Windungen hängen frei über: mit Stützen drucken. PETG oder Nylon.',
    'spr_ext': 'Liegend mit Stützen drucken - so laufen die Schichten durch die Ösen und sie reißen nicht ab. PETG oder Nylon.',
    'spr_tors': 'Stehend mit Stützen oder liegend drucken. Die Schenkel so belasten, dass sich die Feder zuzieht (enger wird).',
    'spr_spiral': 'So wie sie hier liegt, wird sie gedruckt - ohne Stützen. Wände statt Füllung wählen (so viele Umrisslinien, dass das Band massiv wird). PETG; für viel Drehwinkel ein dünnes, langes Band.',
    'spr_leaf': 'So wie sie hier liegt, wird sie gedruckt: auf der Seite, ohne Stützen. Dann laufen die Schichten längs durch das Blatt und es bricht nicht zwischen den Lagen.',
    'spr_wave': 'So wie sie hier liegt, wird sie gedruckt. Mit Endringen liegt sie flach auf. Die Wellen müssen steil genug sein (ab etwa 40°), sonst hängen sie durch. PETG oder TPU.',
    'spr_meander': 'So wie sie hier liegt, wird sie gedruckt - ohne Stützen. Wände statt Füllung wählen, damit die Stege massiv werden.',
    'spr_planar': 'So wie sie hier liegt, wird sie gedruckt - ohne Stützen, 100 % Füllung. Dünne Scheiben federn weit; der Ring wird festgeschraubt, die Nabe bewegt sich.',
    'vase': 'Stehend drucken, ohne Stützen. „Hohl“ druckt wie jedes Teil (Wand ab 1.2 mm wird dicht). „Massiv“ ist für den Vasenmodus des Slicers (Spiralisieren): eine einzige Bahn, sehr schnell und ohne Naht - dann den Boden im Slicer einstellen. Ein Relief bis etwa 1.5 mm druckt sauber; „Druckbar halten“ schrägt seine Unterseiten an.',
}
TOL_HINT = {
    'gear': 'So viel Luft bleibt im Eingriff zwischen zwei Zahnflanken. 0.15 mm passt für einen gut eingestellten Drucker; mehr, wenn die Räder klemmen oder in einem Stück gedruckt verkleben.',
    'belt': 'So viel größer als der Riemenzahn wird die Lücke der Scheibe ringsum. 0.15 mm passt für gekaufte Riemen auf gedruckten Scheiben.',
    'thread': 'So viel Luft bleibt zwischen Schraube und Mutter rundum, auch an den Flanken. 0.15 mm passt für gekaufte Gegenstücke aus Metall; für zwei gedruckte Teile 0.2 bis 0.3 mm.',
}


def _f(t, key=None, **kw):
    return dict(t=t, k=key, **kw)


def _sl(key, label, lo, hi, step, nd=1, unit='mm', **kw):
    return dict(t='slider', k=key, label=label, lo=lo, hi=hi, step=step, nd=nd, unit=unit, **kw)


def _ch(key, items, cols, **kw):
    return dict(t='chips', k=key, items=items, cols=cols, **kw)


def _hd(text, **kw):
    return dict(t='head', text=text, **kw)


def _nt(text, **kw):
    return dict(t='hint', text=text, **kw)


def _ck(key, label, **kw):
    return dict(t='check', k=key, label=label, **kw)


_helix = lambda d: d.get('tooth') != 'spur'      # noqa: E731
_mate = lambda d: bool(d.get('mate'))            # noqa: E731
_BORE = [_sl('bore', 'Bohrung', 0.0, 30.0, 0.5), _sl('flat', 'Abflachung der Bohrung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0)]
_PROF = [(k, bc.PROFILES[k]['name']) for k in bc.ORDER]
_PUL = [_ch('flanges', [(0, 'Keine'), (1, 'Eine'), (2, 'Beide')], 3),
        _sl('flange_h', 'Bordhöhe über dem Riemen', 0.5, 6.0, 0.5, when=lambda d: d.get('flanges', 0) > 0),
        _sl('flange_t', 'Borddicke', 0.6, 4.0, 0.2, when=lambda d: d.get('flanges', 0) > 0)]
_THREAD = [_ch('size', [(n, n.replace(',', '.')) for n in tc.ORDER], 5, rebuild=True),
           _nt('Die Normgröße setzt alle Maße darunter; jedes lässt sich danach einzeln ändern.'),
           _sl('d', 'Gewinde-Durchmesser', 2.0, 40.0, 0.5),
           _sl('pitch', 'Steigung (Abstand der Gänge)', 0.35, 8.0, 0.05, nd=2),
           _sl('starts', 'Gangzahl', 1, 6, 1, nd=0, unit=''),
           _ch('form', tc.FORMS, 2),
           _ch('hand', HAND, 2),
           _nt('Regelgewinde: die Steigung der Normgröße. Feingewinde: kleinere Steigung. Mehrgängig: schnellerer Vorschub bei gleicher Gangtiefe. Links: zieht sich gegen den Uhrzeigersinn an.')]

_MAT = [_hd('Werkstoff'), _ch('mat', [(k, sp.MAT[k][0]) for k in sp.MAT_ORDER], 3, rebuild=True),
        _sl('emod', 'Steifigkeit (E-Modul)', 5.0, 6000.0, 10.0, nd=0, unit='MPa'),
        _nt('Nur für die Kennwerte unter der Vorschau (Federrate, belastbarer Weg) - die Form ändert sich nicht. Richtwerte für massives Material; gedruckte Federn sind weicher und geben unter Dauerlast nach.')]
_rect = lambda d: d.get('section') != 'round'    # noqa: E731
_WIRE = [_hd('Draht'), _ch('section', [('rect', 'Rechteckig'), ('round', 'Rund')], 2, rebuild=True),
         _sl('wire_w', 'Drahtbreite (quer)', 0.8, 12.0, 0.1, when=_rect),
         _sl('wire_h', 'Drahthöhe (in Achsrichtung)', 0.6, 12.0, 0.1, when=_rect),
         _sl('wire_d', 'Drahtdurchmesser', 0.8, 12.0, 0.1, when=lambda d: d.get('section') == 'round'),
         _nt('Rechteckiger Draht druckt gleichmäßiger und liegt flach auf. Breiter macht die Feder viel härter, mehr Windungen oder ein größerer Durchmesser machen sie weicher.')]
_ENDS = [_hd('Enden'), _ch('ends', [('ring', 'Flache Endringe'), ('open', 'Offen')], 2),
         _nt('Mit Endringen steht die Feder gerade und druckt sicher an. Die Länge zählt von Auflage zu Auflage.')]

# ---------------------------------------------------------------- Vase
_deco = lambda d: d.get('deco') != 'none'        # noqa: E731
_pat = lambda d: d.get('deco') == 'pattern'      # noqa: E731
_img = lambda d: d.get('deco') == 'image'        # noqa: E731
_hollow = lambda d: d.get('wall_mode') == 'hollow'   # noqa: E731


def _orn_fields(i):
    on = lambda d, i=i: d.get('orn', 0) >= i     # noqa: E731
    return [_hd('Ornament %d' % i, when=on),
            _ch('o%d_kind' % i, vc.ORNAMENTS, 4, when=on),
            _sl('o%d_ang' % i, 'Stelle rundum (0 = vorn)', 0.0, 360.0, 5.0, nd=0, unit='°', when=on),
            _sl('o%d_h' % i, 'Höhe an der Vase', 0.0, 100.0, 1.0, nd=0, unit='%', when=on),
            _sl('o%d_size' % i, 'Größe', 4.0, 150.0, 1.0, nd=0, when=on),
            _sl('o%d_rot' % i, 'Drehung', -180.0, 180.0, 5.0, nd=0, unit='°', when=on),
            _sl('o%d_depth' % i, 'Höhe (unter 0 = vertieft)', -3.0, 3.0, 0.1, when=on),
            _sl('o%d_n' % i, 'Anzahl rundum (Kranz)', 1, 36, 1, nd=0, unit='', when=on)]


# Bild der Vase: Bearbeitung und Aufteilung rundum - stehen im Fenster "Bild bearbeiten" (hc.vasemode), nicht im Hauptfenster
EXTRA = {'vase': [
    _hd('Relief auf der Vase'),
    _sl('depth', 'Tiefe (Reliefhöhe)', 0.2, 4.0, 0.1),
    _ch('relief', [('out', 'Erhaben'), ('in', 'Vertieft')], 2),
    _ck('im_invert', 'Bild umkehren (hell ↔ dunkel)'),
    _nt('Die Tiefe ist der Weg vom dunkelsten zum hellsten Punkt. Erhaben: das Bild steht aus der Wand heraus. Vertieft: es liegt in der Wand. Umgekehrt wird dunkel hoch und hell tief.'),
    _hd('Zuschnitt'),
    _ch('im_rot', [(0, '0°'), (90, '90°'), (180, '180°'), (270, '270°')], 4), _ck('im_flip', 'Spiegeln (links und rechts tauschen)'),
    _sl('im_crop_l', 'Links abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'), _sl('im_crop_r', 'Rechts abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'),
    _sl('im_crop_t', 'Oben abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'), _sl('im_crop_b', 'Unten abschneiden', 0.0, 45.0, 1.0, nd=0, unit='%'),
    _hd('Helligkeit'),
    _ck('im_auto', 'Kontrast von selbst ausnutzen'),
    _sl('im_bright', 'Helligkeit', -100.0, 100.0, 1.0, nd=0, unit=''), _sl('im_contrast', 'Kontrast', -100.0, 100.0, 1.0, nd=0, unit=''),
    _sl('im_gamma', 'Mitteltöne', 0.3, 3.0, 0.05, nd=2, unit=''),
    _nt('Hell wird hoch, dunkel bleibt tief. Ein flaues Bild nutzt nur einen Teil der Reliefhöhe - mehr Kontrast gibt mehr Tiefe.'),
    _hd('Glätten und Stufen'),
    _sl('im_blur', 'Glätten', 0.0, 10.0, 0.1, unit=''), _sl('im_levels', 'Stufen (0 = stufenlos)', 0, 8, 1, nd=0, unit=''),
    _nt('Glätten nimmt das Rauschen aus Fotos - sonst wird die Wand rau. Stufen machen aus dem Bild wenige klare Ebenen.'),
    _hd('Rundum'),
    _ch('im_mode', vc.IM_MODES, 2, rebuild=True),
    _nt('Ausblenden: ein Bild, das an den Rändern in die glatte Wand übergeht (für Fotos). Überblenden: Ende und Anfang gehen ineinander über. Spiegeln: jedes zweite Bild steht spiegelverkehrt - schließt immer. Kacheln: für Muster, die von sich aus aneinander passen.'),
    _sl('im_n', 'Wiederholungen rundum', 1, 36, 1, nd=0, unit=''),
    _sl('im_rows', 'Reihen (0 = von selbst)', 0, 36, 1, nd=0, unit='', when=lambda d: d.get('im_mode') != 'fade'),
    _sl('im_cover', 'Bildbreite im Feld', 10.0, 100.0, 1.0, nd=0, unit='%', when=lambda d: d.get('im_mode') == 'fade'),
    _ck('im_fit', 'Seitenverhältnis halten', when=lambda d: d.get('im_mode') == 'fade'),
    _sl('im_fade', 'Rand ausblenden', 0.0, 50.0, 1.0, nd=0, unit='%', when=lambda d: d.get('im_mode') == 'fade'),
    _sl('im_fade', 'Breite der Überblendung', 0.0, 50.0, 1.0, nd=0, unit='%', when=lambda d: d.get('im_mode') == 'blend'),
    _sl('im_turn', 'Drehung um die Vase', -180.0, 180.0, 5.0, nd=0, unit='°'),
]}

FIELDS = {
    'vase': [
        _hd('Grundform'), _ch('shape', [(k, vc.SHAPES[k][0]) for k in vc.SHAPE_ORDER], 3, rebuild=True),
        _nt('Die Grundform setzt die Maße darunter; jedes lässt sich danach einzeln ändern.'),
        _sl('height', 'Höhe', 20.0, 400.0, 1.0, nd=0),
        _sl('d_foot', 'Durchmesser Fuß', 10.0, 300.0, 1.0, nd=0), _sl('d_belly', 'Durchmesser Bauch', 10.0, 300.0, 1.0, nd=0),
        _sl('belly_h', 'Bauch sitzt bei', 5.0, 85.0, 1.0, nd=0, unit='%'),
        _sl('d_neck', 'Durchmesser Hals', 8.0, 300.0, 1.0, nd=0), _sl('neck_h', 'Hals sitzt bei', 15.0, 96.0, 1.0, nd=0, unit='%'),
        _sl('d_mouth', 'Durchmesser Öffnung', 8.0, 300.0, 1.0, nd=0),
        _sl('curve', 'Rundung der Kurve', 0.0, 100.0, 5.0, nd=0, unit='%'),
        _nt('0 % = straff: die Kurve geht nie über die eingestellten Durchmesser hinaus. 100 % = weich und bauchig; der Bauch wird dann etwas weiter als eingestellt (der größte Durchmesser steht unter der Vorschau).'),
        _hd('Querschnitt'), _ch('sect', [('round', 'Rund'), ('poly', 'Vieleck'), ('lobe', 'Blüte'), ('oval', 'Oval')], 4, rebuild=True),
        _sl('sides', 'Anzahl der Ecken', 3, 16, 1, nd=0, unit='', when=lambda d: d.get('sect') == 'poly'),
        _sl('soft', 'Ecken abrunden', 0.0, 90.0, 5.0, nd=0, unit='%', when=lambda d: d.get('sect') == 'poly'),
        _sl('lobes', 'Anzahl der Blätter', 2, 24, 1, nd=0, unit='', when=lambda d: d.get('sect') == 'lobe'),
        _sl('lobe_d', 'Tiefe der Wellen', 2.0, 40.0, 1.0, nd=0, unit='%', when=lambda d: d.get('sect') == 'lobe'),
        _sl('oval', 'Schmale Seite', 40.0, 100.0, 1.0, nd=0, unit='%', when=lambda d: d.get('sect') == 'oval'),
        _sl('twist', 'Verdrehung über die Höhe', -360.0, 360.0, 5.0, nd=0, unit='°', when=lambda d: d.get('sect') != 'round'),
        _hd('Wand'), _ch('wall_mode', [('hollow', 'Hohl'), ('solid', 'Massiv (Vasenmodus)')], 2, rebuild=True),
        _sl('wall', 'Wandstärke', 0.8, 10.0, 0.1, when=_hollow), _sl('bottom', 'Bodendicke', 0.6, 20.0, 0.1, when=_hollow),
        _ch('rim', [('round', 'Lippe rund'), ('flat', 'Lippe flach')], 2, when=_hollow),
        _sl('drain', 'Loch im Boden (0 = keins)', 0.0, 30.0, 0.5, when=_hollow),
        _hd('Verzierung der Außenwand'), _ch('deco', [('none', 'Keine'), ('pattern', 'Muster'), ('image', 'Bild')], 3, rebuild=True),
        _ch('pattern', [(k, '%s: %s' % (vc.pattern_folder(k), vc.pattern_name(k))) for k in vc.PATTERN_ORDER], 3, when=_pat, pick='vase_pattern_row'),
        _nt('Ein Band wie Mäander oder Lotosfries setzt sich beim Auswählen als Streifen an den Bauch - „Bereich von“ und „Bereich bis“ verschieben oder verbreitern ihn. Muster aus den Länder-Ordnern erscheinen immer in ganzen Reihen.', when=_pat),
        _sl('p_count', 'Wiederholungen rundum', 1, 120, 1, nd=0, unit='', when=_pat),
        _sl('p_stretch', 'In der Höhe strecken', 0.25, 6.0, 0.05, nd=2, unit='×', when=_pat),
        _sl('p_twist', 'Schrägung (Spirale)', -720.0, 720.0, 5.0, nd=0, unit='°', when=_pat),
        dict(t='button', label='Bild wählen …', act='vase_img_pick', when=_img),
        dict(t='button', label='Bild bearbeiten …', act='vase_img_edit', when=lambda d: _img(d) and bool(d.get('img'))),
        _nt(lambda d: (T('Bild: %s') % d['img_name']) if d.get('img') else T('Noch kein Bild gewählt. Je heller eine Stelle im Bild, desto höher wird sie auf der Wand.'), when=_img),
        _sl('depth', 'Tiefe (Reliefhöhe)', 0.2, 4.0, 0.1, when=_deco),
        _ch('relief', [('out', 'Erhaben'), ('in', 'Vertieft')], 2, when=_deco),
        _nt('Erhaben steht aus der Wand heraus. Vertieft liegt in der Wand: das Höchste ist bündig mit der Oberfläche, nichts steht über. Die Wand wird dafür um die Reliefhöhe dicker, innen bleibt sie glatt.', when=_deco),
        _ck('invert', 'Hoch und tief tauschen', when=_pat),
        _ck('im_invert', 'Bild umkehren (hell ↔ dunkel)', when=_img),
        _sl('zone_lo', 'Bereich von', 0.0, 95.0, 1.0, nd=0, unit='%', when=_deco), _sl('zone_hi', 'Bereich bis', 5.0, 100.0, 1.0, nd=0, unit='%', when=_deco),
        _sl('zone_fade', 'Weicher Übergang', 0.0, 30.0, 0.5, when=_deco),
        _hd('Ornamente'), _sl('orn', 'Anzahl der Ornamente', 0, vc.ORN_MAX, 1, nd=0, unit=''),
        _nt('Einzelne Zeichen an frei gewählter Stelle; mit „Anzahl rundum“ wird daraus ein Kranz. Sie ersetzen an ihrer Stelle das Muster.'),
    ] + [f for i in range(1, vc.ORN_MAX + 1) for f in _orn_fields(i)] + [
        _hd('Druckbar halten'), _ck('safe', 'Überhang der Verzierung begrenzen', rebuild=True),
        _sl('safe_deg', 'Größter Überhang', 20.0, 70.0, 1.0, nd=0, unit='°', when=lambda d: bool(d.get('safe'))),
        _nt('Nach oben darf die Wand je Schicht nur begrenzt nach außen wachsen, sonst hängt sie durch. Die Unterseiten von Relief und Ornamenten werden dafür angeschrägt. 45° druckt fast jeder Drucker.'),
    ],
    'spr_comp': [
        _hd('Feder'),
        _sl('dm', 'Mittlerer Durchmesser', 4.0, 120.0, 0.5), _sl('length', 'Länge (entspannt)', 4.0, 300.0, 0.5),
        _sl('turns', 'Federnde Windungen', 1.0, 30.0, 0.5, unit=''),
    ] + _WIRE + _ENDS + [_hd('Gangrichtung'), _ch('hand', HAND, 2)] + _MAT,
    'spr_cone': [
        _hd('Feder'),
        _sl('dm', 'Durchmesser unten', 4.0, 120.0, 0.5), _sl('dm2', 'Durchmesser oben', 3.0, 120.0, 0.5),
        _sl('length', 'Länge (entspannt)', 4.0, 300.0, 0.5), _sl('turns', 'Federnde Windungen', 1.0, 30.0, 0.5, unit=''),
        _nt('Die Durchmesser zählen von Drahtmitte zu Drahtmitte. Wächst der Durchmesser je Windung um mehr als die Drahtbreite, passen die Windungen ineinander und die Feder lässt sich fast flach drücken.'),
    ] + _WIRE + _ENDS + [_hd('Gangrichtung'), _ch('hand', HAND, 2)] + _MAT,
    'spr_ext': [
        _hd('Feder'),
        _sl('dm', 'Mittlerer Durchmesser', 4.0, 120.0, 0.5), _sl('turns', 'Federnde Windungen', 1.0, 40.0, 0.5, unit=''),
        _sl('gap', 'Luft zwischen Windungen', 0.2, 5.0, 0.05, nd=2),
        _nt('Gekaufte Zugfedern liegen Windung an Windung. Gedruckt würden sie verschmelzen - deshalb bleibt etwas Luft (ab 0.4 mm sicher).'),
    ] + _WIRE + [
        _hd('Enden'), _ch('eye', [('loop', 'Ösen'), ('hook', 'Haken'), ('none', 'Nur Endringe')], 3, rebuild=True),
        _sl('eye_d', 'Innendurchmesser der Öse', 2.0, 60.0, 0.5, when=lambda d: d.get('eye') != 'none'),
        _hd('Gangrichtung'), _ch('hand', HAND, 2)] + _MAT,
    'spr_tors': [
        _hd('Feder'),
        _sl('dm', 'Mittlerer Durchmesser', 4.0, 120.0, 0.5), _sl('turns', 'Volle Windungen', 1, 30, 1, nd=0, unit=''),
        _sl('angle', 'Winkel der Schenkel', 0.0, 345.0, 15.0, nd=0, unit='°'),
        _nt('Winkel zwischen den beiden Schenkeln: 180° = sie zeigen in entgegengesetzte Richtungen, 0° = in dieselbe.'),
        _sl('gap', 'Luft zwischen Windungen', 0.2, 5.0, 0.05, nd=2),
        _hd('Schenkel'), _sl('leg1', 'Länge Schenkel 1 (unten)', 0.0, 150.0, 1.0, nd=0), _sl('leg2', 'Länge Schenkel 2 (oben)', 0.0, 150.0, 1.0, nd=0),
    ] + _WIRE + [_hd('Gangrichtung'), _ch('hand', HAND, 2)] + _MAT,
    'spr_spiral': [
        _hd('Band'),
        _sl('thick', 'Banddicke', 0.6, 6.0, 0.1), _sl('width', 'Bandbreite (Höhe der Feder)', 1.0, 60.0, 0.5),
        _sl('turns', 'Windungen', 1.0, 20.0, 0.25, nd=2, unit=''), _sl('gap', 'Luft zwischen Windungen', 0.2, 10.0, 0.1),
        _nt('Dünn und lang (viele Windungen) gibt viel Drehwinkel; die Dicke macht die Feder am stärksten härter. Die Luft bestimmt, wie weit sie sich aufziehen lässt.'),
        _hd('Nabe'), _sl('hub_d', 'Durchmesser der Nabe', 3.0, 80.0, 0.5), _sl('bore', 'Bohrung', 0.0, 60.0, 0.5),
        _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0),
        _hd('Äußeres Ende'), _ch('end', [('eye', 'Auge'), ('hook', 'Haken'), ('plain', 'Glatt')], 3, rebuild=True),
        _sl('eye_d', 'Loch im Auge', 1.0, 12.0, 0.1, when=lambda d: d.get('end') == 'eye'),
        _hd('Wickelrichtung'), _ch('hand', HAND, 2)] + _MAT,
    'spr_leaf': [
        _hd('Form'), _ch('form', [('bow', 'Gewölbt'), ('flat', 'Gerade mit Block')], 2, rebuild=True),
        _hd('Blatt'),
        _sl('length', 'Länge', 10.0, 300.0, 1.0, nd=0), _sl('thick', 'Dicke', 0.6, 10.0, 0.1),
        _sl('width', 'Breite', 2.0, 80.0, 0.5),
        _sl('camber', 'Wölbung (Pfeilhöhe)', 0.0, 80.0, 0.5, when=lambda d: d.get('form') == 'bow'),
        _nt('Länge: von Auge zu Auge bzw. das freie Stück vor dem Block. Die Dicke geht mit der dritten Potenz ein: doppelt so dick ist achtmal so hart. Die Länge ebenso: doppelt so lang ist achtmal so weich.'),
        _hd('Augen', when=lambda d: d.get('form') == 'bow'),
        _sl('eye_d', 'Loch in den Augen', 0.0, 20.0, 0.1, when=lambda d: d.get('form') == 'bow'),
        _sl('hole_d', 'Loch in der Mitte', 0.0, 12.0, 0.1, when=lambda d: d.get('form') == 'bow'),
        _nt('0 = ohne Augen bzw. ohne Loch in der Mitte.', when=lambda d: d.get('form') == 'bow'),
        _hd('Befestigungsblock', when=lambda d: d.get('form') == 'flat'),
        _sl('pad', 'Länge des Blocks', 4.0, 60.0, 0.5, when=lambda d: d.get('form') == 'flat'),
        _sl('pad_t', 'Dicke des Blocks', 1.0, 30.0, 0.5, when=lambda d: d.get('form') == 'flat'),
        _sl('holes', 'Anzahl der Löcher', 0, 3, 1, nd=0, unit='', when=lambda d: d.get('form') == 'flat'),
        _sl('pad_hole', 'Durchmesser der Löcher', 1.0, 12.0, 0.1, when=lambda d: d.get('form') == 'flat' and d.get('holes', 0) > 0),
    ] + _MAT,
    'spr_wave': [
        _hd('Ring'),
        _sl('dm', 'Mittlerer Durchmesser', 6.0, 150.0, 0.5), _sl('width', 'Breite des Rings (quer)', 1.0, 30.0, 0.5),
        _sl('thick', 'Dicke', 0.4, 5.0, 0.1),
        _hd('Wellen'),
        _sl('waves', 'Wellen je Umfang', 2, 16, 1, nd=0, unit=''), _sl('wave_h', 'Höhe einer Lage', 1.0, 30.0, 0.1),
        _sl('layers', 'Anzahl der Lagen', 1, 20, 1, nd=0, unit=''),
        _nt('Mehr Wellen machen die Feder viel härter (vierte Potenz), mehr Lagen weicher und geben mehr Federweg. Jede zweite Lage ist um eine halbe Welle versetzt.'),
        _ck('flat_ends', 'Flache Endringe oben und unten'),
    ] + _MAT,
    'spr_meander': [
        _hd('Stege'),
        _sl('beams', 'Anzahl der Stege', 1, 40, 1, nd=0, unit=''), _sl('span', 'Breite der Feder', 6.0, 150.0, 0.5),
        _sl('thick', 'Stegdicke', 0.6, 6.0, 0.1), _sl('gap', 'Luft zwischen den Stegen', 0.2, 12.0, 0.1),
        _sl('height', 'Höhe (Druckhöhe)', 1.0, 60.0, 0.5),
        _nt('Breiter oder mehr Stege: weicher. Dickere Stege: viel härter. Die Luft ist zugleich der Federweg auf Druck.'),
        _hd('Enden'), _ch('end', [('eye', 'Laschen mit Loch'), ('plain', 'Glatt')], 2, rebuild=True),
        _sl('hole_d', 'Lochdurchmesser', 1.0, 12.0, 0.1, when=lambda d: d.get('end') == 'eye'),
    ] + _MAT,
    'spr_planar': [
        _hd('Scheibe'),
        _sl('d_out', 'Außendurchmesser', 15.0, 200.0, 0.5), _sl('thick', 'Dicke', 0.4, 8.0, 0.1),
        _sl('ring_w', 'Breite des Außenrings', 1.5, 30.0, 0.5),
        _hd('Arme'),
        _sl('arms', 'Anzahl der Arme', 2, 8, 1, nd=0, unit=''), _sl('arm_w', 'Breite der Arme', 0.8, 15.0, 0.1),
        _sl('sweep', 'Umschlingungswinkel', 30.0, 540.0, 5.0, nd=0, unit='°'),
        _nt('Lange Arme (großer Winkel) und eine dünne Scheibe federn weich und weit. Drei Arme halten die Nabe am besten in der Mitte.'),
        _hd('Nabe'), _sl('hub_d', 'Durchmesser der Nabe', 4.0, 100.0, 0.5), _sl('bore', 'Bohrung', 0.0, 80.0, 0.5),
        _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0),
        _hd('Befestigung'), _sl('holes', 'Löcher im Außenring', 0, 12, 1, nd=0, unit=''),
        _sl('hole_d', 'Lochdurchmesser', 1.0, 12.0, 0.1, when=lambda d: d.get('holes', 0) > 0),
    ] + _MAT,
    'planet': [
        _hd('Zähne'),
        _sl('z_sun', 'Zähne der Sonne', 6, 100, 1, nd=0, unit=''), _sl('z_planet', 'Zähne der Planeten', 6, 60, 1, nd=0, unit=''),
        _sl('planets', 'Anzahl der Planeten', 2, 20, 1, nd=0, unit=''),
        _nt('Das Hohlrad bekommt Sonne + 2 × Planet Zähne. Gleichmäßig sitzen die Planeten, wenn (Sonne + Hohlrad) durch ihre Anzahl teilbar ist.'),
        _hd('Verzahnung'),
        _sl('module', 'Modul (Zahngröße)', 0.5, 6.0, 0.25, nd=2), _ch('tooth', TOOTH, 3, rebuild=True),
        _nt('Pfeil: zwei gegenläufige Schrägverzahnungen übereinander - läuft ruhig und hält die Räder in ihrer Lage.'),
        _sl('helix', 'Schrägungswinkel', 5.0, 45.0, 1.0, nd=0, unit='°', when=_helix), _ch('hand', HAND, 2, when=_helix),
        _nt(PLANET_HAND_HINT, when=_helix),
        _ch('alpha', ALPHA, 4), _nt('Eingriffswinkel: 20° ist üblich; 25° macht den Zahnfuß kräftiger und erlaubt weniger Zähne.'),
        _sl('width', 'Breite', 3.0, 60.0, 0.5),
        _hd('Außenring'), _sl('wall', 'Wandstärke um das Hohlrad', 1.0, 30.0, 0.5),
        _hd('Bohrungen'), _sl('bore_sun', 'Bohrung der Sonne', 0.0, 30.0, 0.5), _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore_sun', 0) > 0),
        _sl('bore_planet', 'Bohrung der Planeten', 0.0, 20.0, 0.5),
        _hd('Teile'), _ch('parts', [('all', 'Ganzes Getriebe'), ('sun', 'Nur Sonne'), ('planet', 'Nur Planet'), ('ring', 'Nur Hohlrad')], 2),
    ],
    'worm': [
        _hd('Schnecke'),
        _sl('module', 'Modul (Zahngröße)', 0.5, 6.0, 0.25, nd=2), _sl('starts', 'Gangzahl', 1, 4, 1, nd=0, unit=''),
        _sl('d_worm', 'Teilkreis-Durchmesser', 5.0, 80.0, 0.5), _sl('length', 'Länge', 5.0, 150.0, 1.0, nd=0),
        _ch('hand', HAND, 2),
        _nt('Übersetzung = Zähne des Rads : Gangzahl. Ein kleiner Teilkreis oder mehr Gänge machen den Steigungswinkel größer; unter etwa 6° hemmt das Getriebe selbst.'),
        _hd('Schneckenrad'),
        _sl('z_wheel', 'Zähne', 12, 120, 1, nd=0, unit=''), _sl('width', 'Breite', 3.0, 60.0, 0.5),
        _ck('throat', 'Kehle (das Rad umschließt die Schnecke)'),
        _hd('Verzahnung'), _ch('alpha', ALPHA, 4),
        _hd('Bohrungen'), _sl('bore', 'Bohrung der Schnecke', 0.0, 30.0, 0.5), _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0),
        _sl('bore_wheel', 'Bohrung des Rads', 0.0, 40.0, 0.5),
        _hd('Teile'), _ch('parts', [('both', 'Schnecke und Rad'), ('worm', 'Nur Schnecke'), ('wheel', 'Nur Rad')], 3, rebuild=True),
        _ch('layout', LAYOUT, 2, when=lambda d: d.get('parts') == 'both'),
    ],
    'hypoid': [
        _hd('Zähne'),
        _sl('z_pinion', 'Zähne des Ritzels', 6, 40, 1, nd=0, unit=''), _sl('z_gear', 'Zähne des Tellerrads', 10, 90, 1, nd=0, unit=''),
        _sl('module', 'Modul (am Außenrand)', 0.75, 6.0, 0.25, nd=2), _sl('width', 'Zahnbreite', 3.0, 40.0, 0.5),
        _hd('Achsen'),
        _sl('offset', 'Achsversatz', 0.0, 40.0, 0.5),
        _nt('0 = Spiralkegelräder (die Achsen schneiden sich). Mit Versatz läuft die Ritzelachse an der Radachse vorbei - das Ritzel wird größer; höchstens knapp die Hälfte des mittleren Radius.'),
        _sl('spiral', 'Spiralwinkel der Zähne', 0.0, 50.0, 1.0, nd=0, unit='°'), _ch('hand', HAND, 2),
        _ch('alpha', ALPHA, 4),
        _hd('Tellerrad'), _sl('body', 'Dicke unter den Zähnen', 1.0, 20.0, 0.5), _sl('bore_gear', 'Bohrung', 0.0, 60.0, 0.5),
        _hd('Ritzel'), _sl('shaft_len', 'Wellenstumpf: Länge', 0.0, 60.0, 1.0, nd=0),
        _sl('shaft_d', 'Wellenstumpf: Durchmesser (0 = von selbst)', 0.0, 40.0, 0.5, when=lambda d: d.get('shaft_len', 0) > 0),
        _sl('bore', 'Bohrung', 0.0, 20.0, 0.5), _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0),
        _hd('Teile'), _ch('parts', [('both', 'Beide'), ('pinion', 'Nur Ritzel'), ('gear', 'Nur Tellerrad')], 3, rebuild=True),
        _ch('layout', LAYOUT, 2, when=lambda d: d.get('parts') == 'both'),
    ],
    'screwgear': [
        _hd('Räder'),
        _sl('z1', 'Zähne Rad 1', 6, 80, 1, nd=0, unit=''), _sl('z2', 'Zähne Rad 2', 6, 80, 1, nd=0, unit='', when=_mate),
        _sl('module', 'Modul (Zahngröße, im Normalschnitt)', 0.5, 6.0, 0.25, nd=2), _sl('width', 'Breite', 3.0, 60.0, 0.5),
        _hd('Achsen'),
        _sl('shaft', 'Achswinkel', 30.0, 120.0, 5.0, nd=0, unit='°'), _sl('helix', 'Schrägungswinkel von Rad 1', 5.0, 85.0, 1.0, nd=0, unit='°'),
        _nt('Rad 2 bekommt den Rest bis zum Achswinkel (bei 90° und 45° also ebenfalls 45°). Beide Räder haben dieselbe Gangrichtung.'),
        _ch('hand', HAND, 2), _ch('alpha', ALPHA, 4),
        _hd('Bohrungen'), _sl('bore', 'Bohrung Rad 1', 0.0, 30.0, 0.5), _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: d.get('bore', 0) > 0),
        _sl('bore2', 'Bohrung Rad 2', 0.0, 30.0, 0.5, when=_mate),
        _hd('Gegenstück'), _ck('mate', 'Rad 2 dazu', rebuild=True), _ch('layout', LAYOUT, 2, when=_mate),
    ],
    'rack': [
        _hd('Zahnstange'),
        _sl('module', 'Modul (Zahngröße)', 0.5, 6.0, 0.25, nd=2), _sl('teeth', 'Anzahl der Zähne', 2, 120, 1, nd=0, unit=''),
        _sl('width', 'Breite', 3.0, 60.0, 0.5), _sl('base', 'Höhe unter den Zähnen', 1.0, 40.0, 0.5),
        _hd('Verzahnung'), _ch('tooth', TOOTH, 3, rebuild=True),
        _sl('helix', 'Schrägungswinkel', 5.0, 45.0, 1.0, nd=0, unit='°', when=_helix), _ch('hand', HAND, 2, when=_helix),
        _ch('alpha', ALPHA, 4),
        _hd('Gegenstück'), _ck('mate', 'Ritzel dazu', rebuild=True),
        _sl('z_pinion', 'Zähne des Ritzels', 6, 80, 1, nd=0, unit='', when=_mate),
        _sl('bore', 'Bohrung des Ritzels', 0.0, 30.0, 0.5, when=_mate),
        _sl('flat', 'Abflachung (D-Welle)', 0.0, 5.0, 0.1, when=lambda d: _mate(d) and d.get('bore', 0) > 0),
    ],
    'belt': [
        _hd('Profil'), _ch('profile', _PROF, 3, rebuild=True),
        _hd('Form'), _ch('form', [('round', 'Rund'), ('two', 'Um zwei Scheiben'), ('open', 'Offenes Stück')], 3, rebuild=True),
        _sl('zb', 'Anzahl der Zähne', 10, 600, 1, nd=0, unit=''), _sl('width', 'Breite', 2.0, 60.0, 0.5),
        _sl('z1', 'Zähne Scheibe 1', 10, 120, 1, nd=0, unit='', when=lambda d: d.get('form') == 'two'),
        _sl('z2', 'Zähne Scheibe 2', 10, 120, 1, nd=0, unit='', when=lambda d: d.get('form') == 'two'),
        _nt('Länge = Zähne × Teilung. Für „Um zwei Scheiben“ ergibt sich der Achsabstand aus der Riemenlänge; er steht unter der Vorschau.', when=lambda d: d.get('form') == 'two'),
        _hd('Gegenstück', when=lambda d: d.get('form') == 'two'),
        _ck('mate', 'Beide Scheiben dazu', rebuild=True, when=lambda d: d.get('form') == 'two'),
    ] + [dict(f, when=lambda d: d.get('form') == 'two' and bool(d.get('mate'))) for f in _PUL] + [
        _sl('bore', 'Bohrung Scheibe 1', 0.0, 30.0, 0.5, when=lambda d: d.get('form') == 'two' and bool(d.get('mate'))),
        _sl('bore2', 'Bohrung Scheibe 2', 0.0, 30.0, 0.5, when=lambda d: d.get('form') == 'two' and bool(d.get('mate'))),
        _ch('layout', LAYOUT, 2, when=lambda d: d.get('form') == 'two' and bool(d.get('mate'))),
    ],
    'pulley': [
        _hd('Profil'), _ch('profile', _PROF, 3, rebuild=True),
        _hd('Scheibe'),
        _sl('z1', 'Anzahl der Zähne', 10, 120, 1, nd=0, unit=''), _sl('width', 'Riemenbreite', 2.0, 60.0, 0.5),
        _nt('Der Zahnbereich wird 1 mm breiter als der Riemen.'),
        _hd('Bordscheiben'), _PUL[0], _PUL[1], _PUL[2],
        _hd('Bohrung und Nabe'), _BORE[0], _BORE[1],
        _sl('hub_d', 'Nabe: Durchmesser (0 = keine)', 0.0, 60.0, 0.5), _sl('hub_h', 'Nabe: Höhe', 0.0, 30.0, 0.5, when=lambda d: d.get('hub_d', 0) > 0),
        _hd('Gegenstück'), _ck('mate', 'Gegenscheibe und Riemen dazu', rebuild=True),
        _sl('z2', 'Zähne der Gegenscheibe', 10, 120, 1, nd=0, unit='', when=_mate),
        _sl('zb', 'Zähne des Riemens', 10, 600, 1, nd=0, unit='', when=_mate),
        _sl('bore2', 'Bohrung der Gegenscheibe', 0.0, 30.0, 0.5, when=_mate),
        _ch('layout', LAYOUT, 2, when=_mate),
    ],
    'screw': [_hd('Gewinde')] + _THREAD + [
        _hd('Länge'),
        _sl('length', 'Länge (unter dem Kopf; Senkkopf: mit Kopf)', 2.0, 200.0, 1.0, nd=0),
        _sl('thread_len', 'Gewindelänge (0 = ganz)', 0.0, 200.0, 1.0, nd=0),
        _hd('Kopf'), _ch('head', tc.HEADS, 2, rebuild=True),
        _sl('head_d', 'Schlüsselweite / Kopfdurchmesser', 2.0, 80.0, 0.5, when=lambda d: d.get('head') != 'none'),
        _sl('head_h', 'Kopfhöhe', 0.8, 40.0, 0.1, when=lambda d: d.get('head') != 'none'),
        _hd('Werkzeug'), _ch('drive', tc.DRIVES, 2),
        _hd('Gegenstück'), _ck('mate', 'Mutter dazu', rebuild=True),
        _sl('nut_s', 'Mutter: Schlüsselweite', 3.0, 80.0, 0.5, when=_mate), _sl('nut_h', 'Mutter: Höhe', 1.0, 40.0, 0.1, when=_mate),
        _ch('layout', [('mesh', 'Aufgeschraubt'), ('print', 'Nebeneinander zum Drucken')], 2, when=_mate),
    ],
    'nut': [_hd('Gewinde')] + _THREAD + [
        _hd('Mutter'),
        _sl('nut_s', 'Schlüsselweite', 3.0, 80.0, 0.5), _sl('nut_h', 'Höhe', 1.0, 40.0, 0.1),
        _hd('Gegenstück'), _ck('mate', 'Schraube dazu', rebuild=True),
        _sl('length', 'Schraube: Länge', 2.0, 200.0, 1.0, nd=0, when=_mate),
        _ch('head', tc.HEADS, 2, rebuild=True, when=_mate), _ch('drive', tc.DRIVES, 2, when=_mate),
        _ch('layout', [('mesh', 'Aufgeschraubt'), ('print', 'Nebeneinander zum Drucken')], 2, when=_mate),
    ],
}
TOL_KIND = {'belt': 'belt', 'pulley': 'belt', 'screw': 'thread', 'nut': 'thread'}

# ------------------------------------------------------------------ Hirth-Verzahnung und QR-Code (seit 0.115.0)
DEF.update({
    'hirth': dict(teeth=24, profile='sym', steep=3.0, reverse=False, tooth_h=2.6, d_out=40.0, d_in=20.0, base=4.0, bore=6.0, mate=True,
                  layout='mesh', color='#f2b632'),
    'qr': dict(text='HoneyCAD', escape=False, ecc='M', qr_style='raised', size_by='width', width=40.0, module=1.5, quiet=True, code_h=1.0, plate_t=2.0,
               depth=0.8, corner_r=2.0, color='#2b2b2b'),
})
HELP.update({
    'hirth': 'Hirth-Verzahnung: Stirnzähne, die zur Mitte zusammenlaufen - zwei gleiche Scheiben greifen ineinander, zentrieren sich selbst und übertragen Drehmoment. Für Gelenke, die in Stufen einrasten, Kupplungen und Verstellungen.',
    'qr': 'QR-Code aus Text oder Webadresse - nur der Code, erhaben auf einer Platte (zweifarbig für den Mehrfarbdruck) oder in die Platte graviert.',
})
PRINT.update({
    'hirth': 'Mit den Zähnen nach oben drucken, ohne Stützen. Beide Scheiben sind gleich - einfach zweimal drucken; das Gegenstück wird umgedreht aufgesetzt. Eine Schraube durch die Bohrung hält sie zusammen.',
    'qr': 'Flach drucken. Erhaben: Platte hell, Code dunkel - beim Mehrfarbdruck den Code als eigenes Teil abtrennen („Objekte separieren“) oder ab der Codehöhe einen Filamentwechsel einstellen. Graviert: die Vertiefung ausmalen oder per Filamentwechsel füllen. Danach mit dem Handy testen.',
})
TOL_KIND['hirth'] = 'hirth'
TOL_HINT['hirth'] = ('So viel Luft bleibt senkrecht zu den Flanken zwischen den beiden Scheiben. 0.1 bis 0.2 mm: sie sitzen ohne Wackeln, '
                     'wenn eine Schraube sie zusammenzieht.')
_HZ_SAW = lambda d: d.get('profile') == 'saw'          # noqa: E731
_QS = lambda *v: (lambda d: d.get('qr_style') in v)    # noqa: E731
FIELDS.update({
    'hirth': [_hd('Verzahnung'), _sl('teeth', 'Zähne', 6, 120, 1, nd=0, unit=''), _ch('profile', list(hz.PROFILES), 2, rebuild=True),
              _sl('steep', 'Neigung der steilen Flanke', 0.0, 30.0, 1.0, nd=0, unit='°', when=_HZ_SAW),
              _ck('reverse', 'Steile Flanke auf der anderen Seite', when=_HZ_SAW),
              _sl('tooth_h', 'Zahnhöhe am Rand', 0.3, 20.0, 0.1),
              _nt('Die Zähne werden nach außen höher, alle Flanken haben dieselbe Neigung. Den Flankenwinkel zeigt die Vorschau. '
                  'Sägezahn: wie eine Ratsche - in die eine Richtung rastet es über, in die andere sperrt es.'),
              _hd('Scheibe'), _sl('d_out', 'Außendurchmesser', 10.0, 400.0, 0.5), _sl('d_in', 'Innendurchmesser der Zähne', 0.0, 390.0, 0.5),
              _sl('base', 'Dicke unter den Zähnen', 0.6, 40.0, 0.1), _sl('bore', 'Bohrung', 0.0, 300.0, 0.5),
              _hd('Gegenstück'), _ck('mate', 'Gegenstück dazu', rebuild=True),
              _ch('layout', LAYOUT, 2, when=lambda d: d.get('mate'))],
    'qr': [_hd('Inhalt'), dict(t='text', k='text', label='Text oder Adresse', lines=3, max=2000),
           _nt('Webadresse, Text, WLAN-Zugang (WIFI:T:WPA;S:Name;P:Passwort;;) oder Kontakt - so, wie ihn das Handy lesen soll. Die '
               'Vorschau zeigt, wie viele Bytes passen.'),
           _ck('escape', 'Escape-Sequenzen berücksichtigen', rebuild=True),
           _nt('\\F für FNC1, \\t für TAB, \\n für ENTER (\\\\ für einen Backslash)', when=lambda d: d.get('escape')),
           _hd('Fehlerkorrektur'), _ch('ecc', [('L', 'L (7 %)'), ('M', 'M (15 %)'), ('Q', 'Q (25 %)'), ('H', 'H (30 %)')], 4),
           _nt('Eine höhere Stufe wird noch gelesen, wenn ein Teil des Codes verschmutzt oder beschädigt ist, braucht aber mehr Module.'),
           _hd('Bauart'), _ch('qr_style', list(qg.STYLES), 3, rebuild=True),
           _hd('Größe'), _ch('size_by', [('width', 'Breite'), ('module', 'Modulgröße')], 2, rebuild=True),
           _sl('width', 'Breite des Codes', 8.0, 400.0, 0.5, when=lambda d: d.get('size_by') == 'width'),
           _sl('module', 'Modulgröße', 0.3, 10.0, 0.05, nd=2, when=lambda d: d.get('size_by') == 'module'),
           _ck('quiet', 'Ruhezone (4 Module Rand)', when=_QS('raised', 'engraved')),
           _nt('Scanner brauchen rundum einen leeren Rand von 4 Modulen - hier der Rand der Platte.', when=_QS('raised', 'engraved')),
           _hd('Höhen'), _sl('code_h', 'Höhe des Codes', 0.2, 10.0, 0.1, when=_QS('code', 'raised')),
           _sl('plate_t', 'Plattendicke', 0.6, 20.0, 0.1, when=_QS('raised', 'engraved')),
           _sl('depth', 'Gravurtiefe', 0.2, 10.0, 0.1, when=_QS('engraved')),
           _sl('corner_r', 'Eckenradius der Platte', 0.0, 20.0, 0.5, when=_QS('raised', 'engraved'))],
})

# ------------------------------------------------------------------ Schraubdom und Ventilkappe (seit 0.116.0)
DEF.update({
    'boss': dict(size='M3', fix='insert', ins_d=0.0, ins_l=0.0, nut_s=0.0, nut_h=0.0, depth=0.0, od=0.0, height=12.0, chamfer=0.6,
                 fillet=1.5, ribs=0, rib_t=1.2, rib_l=4.0, rib_h=70.0, plate=False, plate_w=24.0, plate_t=2.0, color='#3b6fd6'),
    'valve': dict(valve='av', own_d=8.0, own_p=0.8, thread_l=0.0, depth=0.0, od=0.0, grip='knurl', top='flat', tol=0.15,
                  color='#2b2b2b'),
})
HELP.update({
    'boss': 'Schraubdom: ein runder Dom für eine Schraube M1 bis M12 - mit gedrucktem Gewinde, Bohrung für einen Gewindeeinsatz, '
            'Kernloch für eine selbstschneidende Schraube, eingelegter Mutter oder als Durchgangsloch. Hohlkehle, Rippen und '
            'Grundplatte machen ihn stabil.',
    'valve': 'Ventilkappe mit echtem Gewinde für Autoventil (Schrader), Dunlop- oder Presta-Ventil. Eine Ventilkappe in eine '
             'Figur einbauen: Figur wählen und die Kachel „Ventilkappe in Figur“ anklicken.',
})
PRINT.update({
    'boss': 'Aufrecht drucken (Loch oben), ohne Stützen. Gewindeeinsätze mit dem Lötkolben gerade einschmelzen (bei PLA etwa '
            '220 °C). Mutter: von unten einlegen, bevor das Teil montiert wird.',
    'valve': 'Flache Kappe mit dem Deckel nach unten drucken (die Öffnung zeigt nach oben, das Gewinde steht senkrecht), gewölbte '
             'auf der Öffnung. Feines Gewinde: 0.1 bis 0.12 mm Schichthöhe. Erst eine Kappe zur Probe drucken und am Ventil '
             'ausprobieren.',
})
TOL_KIND['boss'] = 'boss'
TOL_HINT['boss'] = ('So viel größer werden gedrucktes Gewinde, Kernloch, Durchgangsloch und Mutterfalle (im Durchmesser). Die '
                    'Bohrung für Gewindeeinsätze bleibt beim Tabellenmaß - der Einsatz braucht Übermaß.')
TOL_KIND['valve'] = 'valve'
TOL_HINT['valve'] = ('So viel größer als das Ventilgewinde wird das Gewinde der Kappe gedruckt (im Durchmesser). Vorgabe 0.15 mm '
                     'wie bei den anderen Gewinden; klemmt die Probe, mehr Spiel geben.')
_BF = lambda *v: (lambda d: d.get('fix') in v)        # noqa: E731
_RB = lambda d: int(d.get('ribs') or 0) > 0           # noqa: E731
_PL = lambda d: bool(d.get('plate'))                  # noqa: E731
_VO = lambda d: d.get('valve') == 'own'               # noqa: E731
FIELDS.update({
    'boss': [_hd('Schraube'), _ch('size', [(n, n.replace(',', '.')) for n in bsc.ORDER], 4, rebuild=True),
             _hd('Befestigung'), _ch('fix', list(bsc.FIXES), 3, rebuild=True),
             _nt('Gewinde gedruckt: die Schraube greift direkt (ab M3, besser ab M4). Gewindeeinsatz: Messinghülse mit dem '
                 'Lötkolben einschmelzen - hält am besten. Kernloch: die Schraube schneidet sich ihr Gewinde selbst. Mutter: '
                 'wird von unten eingelegt. Durchgangsloch: die Schraube geht hindurch.'),
             _sl('ins_d', 'Bohrung für den Einsatz (0 = Tabelle)', 0.0, 20.0, 0.05, nd=2, when=_BF('insert')),
             _sl('ins_l', 'Tiefe für den Einsatz (0 = Tabelle)', 0.0, 30.0, 0.1, when=_BF('insert')),
             _sl('nut_s', 'Schlüsselweite der Mutter (0 = Tabelle)', 0.0, 30.0, 0.1, when=_BF('nut')),
             _sl('nut_h', 'Höhe der Mutter (0 = Tabelle)', 0.0, 15.0, 0.1, when=_BF('nut')),
             _sl('depth', 'Lochtiefe (0 = 2 × Schraube)', 0.0, 80.0, 0.5, when=_BF('thread', 'core')),
             _hd('Dom'), _sl('od', 'Außendurchmesser (0 = von selbst)', 0.0, 60.0, 0.5), _sl('height', 'Höhe', 2.0, 100.0, 0.5),
             _sl('chamfer', 'Fase oben', 0.0, 3.0, 0.1), _sl('fillet', 'Hohlkehle am Fuß', 0.0, 8.0, 0.1),
             _hd('Rippen'), _ch('ribs', list(bsc.RIBS), 4, rebuild=True),
             _sl('rib_t', 'Rippendicke', 0.6, 6.0, 0.1, when=_RB), _sl('rib_l', 'Rippenlänge', 1.0, 40.0, 0.5, when=_RB),
             _sl('rib_h', 'Rippenhöhe', 10.0, 100.0, 5.0, nd=0, unit='%', when=_RB),
             _hd('Grundplatte'), _ck('plate', 'Grundplatte', rebuild=True),
             _sl('plate_w', 'Breite der Platte', 4.0, 200.0, 0.5, when=_PL),
             _sl('plate_t', 'Dicke der Platte', 0.6, 20.0, 0.1, when=_PL)],
    'valve': [_hd('Ventil'), _ch('valve', list(vcap.VALVES), 2, rebuild=True),
              _sl('own_d', 'Gewinde-Durchmesser', 3.0, 20.0, 0.05, nd=2, when=_VO),
              _sl('own_p', 'Steigung', 0.3, 2.0, 0.01, nd=3, when=_VO),
              _nt(vcap.HINT),
              _hd('Innen'), _sl('thread_l', 'Gewindelänge (0 = Richtwert)', 0.0, 15.0, 0.5),
              _sl('depth', 'Innentiefe (0 = Richtwert)', 0.0, 30.0, 0.5),
              _hd('Außen'), _ch('grip', list(vcap.GRIPS), 3), _sl('od', 'Außendurchmesser (0 = von selbst)', 0.0, 40.0, 0.5),
              _ch('top', list(vcap.TOPS), 2),
              _nt('Eine Ventilkappe in eine Figur einbauen: Figur wählen und im Ordner „Ventilkappen“ die Kachel „Ventilkappe in '
                  'Figur“ anklicken.')],
})

# ------------------------------------------------------------------ Ruehrbesen (seit 0.173.0, Rechnung hc.stircalc)
DEF['stir'] = dict(blades=6, blade='loop', head_d=45.0, blade_h=32.0, bottom='bow', corner_r=6.0, form='straight', twist=60.0, dir='up',
                   blade_t=2.4, blade_w=4.0, core=False, slope=60.0, shaft_l=90.0, shaft_d=10.0, end_form='hex', end_s=8.0, end_l=25.0,
                   build='one', foot=True, pins=3, pin_s=0.0, ring_l=30.0, ring_w=2.4, layout='print', color='#3b6fd6')
HELP['stir'] = ('Rührbesen für Bohrmaschine und Akkuschrauber: Schaufeln als offene Bügel wie beim Schneebesen oder als volle Blätter, gerade oder '
                'verdreht, unten als Bogen oder flach für kleine Becher. In einem Stück ohne Stützen druckbar oder längs geteilt mit '
                'Sechskant-Steckern und Ring.')
PRINT['stir'] = ('In einem Stück: hochkant, so wie es hier steht, ohne Stützen - am besten mit Rand (Brim). Geteilt: die Hälften liegen auf der '
                 'Schnittfläche, mit Stützen; der Stab wird so viel fester, weil die Bahnen längs laufen. PETG, 4 Wände oder mehr. Erst eintauchen, '
                 'dann langsam anlaufen lassen - das hält Luftblasen klein. Für Lebensmittel nur mit dafür zugelassenem Material.')
TOL_KIND['stir'] = 'stir'
TOL_HINT['stir'] = ('So viel größer sind die Löcher der Stecker (von Fläche zu Fläche) und der Ring (im Durchmesser). Der Ring sitzt auf einem '
                    'schlanken Kegel: nach unten schieben, bis er klemmt.')
_SR_SPLIT = lambda d: d.get('build') == 'split'  # noqa: E731
_SR_ONE = lambda d: d.get('build') != 'split'    # noqa: E731
_SR_LOOP = lambda d: d.get('blade') == 'loop'    # noqa: E731
_SR_TW = lambda d: d.get('form') == 'twist'      # noqa: E731
_SR_FLAT = lambda d: d.get('bottom') == 'flat'   # noqa: E731
FIELDS['stir'] = [
    _hd('Schaufeln'), _sl('blades', 'Anzahl der Schaufeln', 2, 12, 1, nd=0, unit=''), _ch('blade', stc.BLADES, 2, rebuild=True),
    _sl('head_d', 'Durchmesser des Kopfs', 12.0, 150.0, 0.5), _sl('blade_h', 'Höhe der Schaufeln', 5.0, 150.0, 0.5),
    _sl('blade_t', 'Dicke der Schaufeln', 1.2, 8.0, 0.1), _sl('blade_w', 'Breite der Bügel', 2.0, 20.0, 0.1, when=_SR_LOOP),
    _sl('slope', 'Steilheit der Schulter', 45.0, 80.0, 1.0, nd=0, unit='°'),
    _nt('Die Höhe zählt vom Boden bis zur Schulter; die Schulter läuft darüber schräg an den Stab.'),
    _hd('Boden der Schaufeln'), _ch('bottom', stc.BOTTOMS, 2, rebuild=True),
    _sl('corner_r', 'Rundung am Rand', 0.0, 40.0, 0.5, when=_SR_FLAT),
    _nt('Bogen: wie beim Schneebesen, für runde Schüsseln. Flach: reicht im kleinen Becher bis an Boden und Rand - gut für Resin und '
        'Silikon.'),
    _hd('Form der Schaufeln'), _ch('form', stc.FORMS, 2, rebuild=True),
    _sl('twist', 'Verdrehung', 5.0, 360.0, 5.0, nd=0, unit='°', when=_SR_TW), _ch('dir', stc.DIRS, 2, when=_SR_TW),
    _nt('Bei rechts laufender Maschine: „Hebt nach oben“ zieht sich in zähe Massen hinein, „Drückt nach unten“ spritzt bei dünnen '
        'Flüssigkeiten weniger.', when=_SR_TW),
    _hd('Stab'), _sl('shaft_l', 'Länge des Stabs', 15.0, 300.0, 1.0), _sl('shaft_d', 'Dicke des Stabs', 4.0, 30.0, 0.1),
    _ck('core', 'Stab bis zum Boden durchgehend', when=lambda d: _SR_LOOP(d) and _SR_ONE(d)),
    _hd('Endstück für das Bohrfutter'), _ch('end_form', stc.ENDS, 3, rebuild=True),
    _sl('end_s', 'Schlüsselweite', 3.0, 20.0, 0.05, nd=2, when=lambda d: d.get('end_form') != 'round'),
    _sl('end_s', 'Durchmesser', 3.0, 20.0, 0.05, nd=2, when=lambda d: d.get('end_form') == 'round'),
    _sl('end_l', 'Länge des Endstücks', 8.0, 80.0, 1.0),
    _nt('Sechskant hält im üblichen Bohrfutter mit drei Backen am besten (6.35 mm = 1/4 Zoll, 8 oder 10 mm). Rund kann durchrutschen, '
        'ein Quadrat greifen drei Backen nur schlecht - es passt besser in ein Futter mit vier Backen.'),
    _hd('Aufteilung'), _ch('build', stc.BUILD, 2, rebuild=True),
    _ck('foot', 'Standscheibe unter dem Endstück', when=lambda d: _SR_ONE(d) and not _SR_FLAT(d)),
    _nt('Der Bogen wird auf dem Endstück stehend gedruckt. Die dünne Scheibe hält ihn auf der Platte und wird danach abgeschnitten.',
        when=lambda d: _SR_ONE(d) and not _SR_FLAT(d)),
    _nt('Zwei gleich lange Hälften, längs durch die Achse. Zusammenbauen: Stecker in die eine Hälfte, die andere daraufdrücken, dann den Ring mit '
        'der weiten Seite voran über das Endstück schieben, bis er klemmt. Der Stab geht dabei immer bis zum Boden durch.', when=_SR_SPLIT),
    _sl('pins', 'Anzahl der Stecker', 2, 10, 1, nd=0, unit='', when=_SR_SPLIT),
    _sl('pin_s', 'Schlüsselweite der Stecker (0 = von selbst)', 0.0, 12.0, 0.1, when=_SR_SPLIT),
    _sl('ring_l', 'Länge des Rings', 10.0, 120.0, 1.0, when=_SR_SPLIT), _sl('ring_w', 'Wanddicke des Rings', 1.2, 8.0, 0.1, when=_SR_SPLIT),
    _ch('layout', [('print', 'Zum Drucken'), ('mesh', 'Zusammengesteckt')], 2, when=_SR_SPLIT),
]

# ------------------------------------------------------------------ Rohradapter (seit 0.182.0, Rechnung hc.pipecalc)
DEF['pipe'] = dict(a_fit='over', a_d=40.0, a_w=2.4, b_fit='in', b_d=32.0, b_w=2.4, length=80.0, pos=50.0, cone=0.0, stop=True,
                   bend='none', angle=60.0, bend_at='b', bend_r=10.0, color='#2fb36b')
HELP['pipe'] = ('Verbindet zwei Rohre oder Schläuche mit verschiedenen Maßen, auf Wunsch mit Biegung. An jedem Ende gibst du das Maß deines Rohrs '
                'ein, der Adapter sitzt außen darüber oder steckt innen darin.')
PRINT['pipe'] = ('Stehend drucken, Ende 1 auf der Platte. Unter der Vorschau steht, ob Stützen nötig sind. Am günstigsten ist die Biegung an Ende 2 mit '
                 'höchstens 45°. Mit 4 Wänden oder mehr wird er dicht genug für Luft und Staub. Nicht für Gas oder Leitungen unter Druck.')
TOL_KIND['pipe'] = 'pipe'
TOL_HINT['pipe'] = ('So viel Luft bleibt rundum zwischen Adapter und Rohr, im Durchmesser also das Doppelte. Weniger sitzt fester, mehr geht '
                    'leichter. Unter der Vorschau stehen die fertigen Maße des Adapters.')
_PP_BEND = lambda d: d.get('bend') != 'none'     # noqa: E731


def _pp_end(e, title):
    over = lambda d: d.get(e + '_fit') == 'over'     # noqa: E731
    return [_hd(title), _ch(e + '_fit', ppc.FITS, 2, rebuild=True),
            _sl(e + '_d', 'Außendurchmesser des Rohrs', 4.0, 250.0, 0.5, nd=2, when=over),
            _sl(e + '_d', 'Innendurchmesser des Rohrs', 4.0, 250.0, 0.5, nd=2, when=lambda d: not over(d)),
            _sl(e + '_w', 'Wanddicke des Adapters', 0.8, 15.0, 0.1, nd=2)]


FIELDS['pipe'] = _pp_end('a', 'Ende 1 (unten)') + [
    _nt('Außenmaß: Der Adapter sitzt außen über dem Rohr. Innenmaß: Er steckt innen im Rohr. Einfach das Rohr messen, die Toleranz '
        'kommt von selbst dazu. HT-Abflussrohre haben außen 32, 40, 50, 75, 90 oder 110 mm.')] + _pp_end('b', 'Ende 2 (oben)') + [
    _hd('Länge und Verjüngung'), _sl('length', 'Länge', 15.0, 400.0, 1.0, when=lambda d: not _PP_BEND(d)),
    _sl('length', 'Länge ohne den Bogen', 15.0, 400.0, 1.0, when=_PP_BEND),
    _sl('pos', 'Stelle der Verjüngung', 0.0, 100.0, 1.0, unit='%'),
    _sl('cone', 'Länge der Verjüngung (0 = von selbst)', 0.0, 200.0, 0.5),
    _nt('0 % = ganz unten an Ende 1, 100 % = ganz oben an Ende 2. Wie tief die Rohre dann sitzen, steht unter der Vorschau. „Von selbst“ macht die '
        'Verjüngung so lang, dass ihre Schräge gerade nach oben ohne Stützen druckt.'),
    _ck('stop', 'Anschlag für das Rohr'),
    _nt('Ein Ring oder Absatz im Adapter, an dem das Rohr sicher anstößt. Er entsteht nur dort, wo die Verjüngung das Rohr nicht schon aufhält.'),
    _hd('Biegung'), _ch('bend', ppc.BENDS, 3, rebuild=True), _sl('angle', 'Winkel', 5.0, 180.0, 5.0, nd=1, unit='°', when=lambda d: d.get('bend') == 'own'),
    _nt('Stelle der Biegung', when=_PP_BEND), _ch('bend_at', ppc.PLACES, 3, when=_PP_BEND), _sl('bend_r', 'Radius an der Innenseite der Biegung', 1.0, 200.0, 0.5, when=_PP_BEND),
    _nt('Der Bogen kommt zur Länge dazu, die geraden Stücke für die Rohre bleiben gleich lang.', when=_PP_BEND),
]

# ------------------------------------------------------------------ Steckverbinder (seit 0.187.0, Rechnung hc.snapcalc)
_CN = dict(parts='both', layout='print', mat='petg')
DEF.update({
    'cn_pin': dict(_CN, d=12.0, grip=16.0, lip=0.65, ret=45.0, lead=25.0, fingers=2, slot=0.0, slot_l=0.0, lie=True, base=True, base_d=18.0,
                   base_t=3.0, seat='through', wall=3.0, color='#f2b632'),
    'cn_hook': dict(_CN, count=2, base='plate', grip=14.0, width=8.0, lip=1.2, arm_t=0.0, ret=60.0, lead=28.0, base_t=3.0, base_m=5.0,
                    seat='through', wall=3.0, color='#3b6fd6'),
    'cn_buckle': dict(_CN, strap=25.0, strap_t=1.5, strap_a='adj', strap_b='sewn', thick=5.0, wall=2.8, cover=1.8, lip=2.0, arm_l=0.0, arm_t=0.0,
                      color='#3f8f6b'),
    'cn_fir': dict(_CN, parts='a', hole=8.0, p_min=2.0, p_max=6.0, over=0.4, fin_t=0.8, fin_a=30.0, pitch=0.0, fins=0, stagger=True, head=True,
                   head_d=18.0, head_t=2.0, color='#9aa0ab'),
    'cn_rivet': dict(_CN, parts='a', hole=8.0, grip=4.0, lip=0.9, leg_t=0.0, leg_l=0.0, head_d=18.0, head_t=2.0, color='#9aa0ab'),
    'cn_plug': dict(_CN, pins=4, rows=1, pitch=4.0, pin_d=2.2, height=9.0, depth=18.0, handle=8.0, wall=1.8, lip=1.2, arm_t=0.0, color='#e8554e'),
    'cn_button': dict(_CN, disc=22.0, knob=7.0, lip=0.6, spring_t=0.0, spring_z=1.6, socket_t=5.5, base_t=1.6, holes=4, sew_d=1.8, color='#8cc84b'),
    'cn_bayonet': dict(_CN, d=30.0, depth=12.0, lugs=3, lug_b=8.0, lug_h=2.0, lug_t=2.5, wall=2.4, turn=45.0, click=0.15, hand='r', base_t=3.0,
                       open_a=True, open_b=True, color='#27b5b0'),
    'cn_slide': dict(_CN, profile='dove', w=16.0, h=6.0, angle=60.0, length=30.0, count=1, pitch=0.0, taper=0.0, stop=True, stop_t=2.4, click=0.18,
                     base_t=3.0, cover=2.4, margin=4.0, color='#f08c2a'),
})
HELP.update({
    'cn_pin': 'Ein geschlitzter Bolzen, der in einem runden Loch einrastet. Die Finger federn beim Einstecken zusammen und schnappen dahinter wieder auf.',
    'cn_hook': 'Federnde Haken, wie sie Gehäuse und Deckel zusammenhalten. Mit Fußplatte zum Anbauen an ein Teil oder als Doppelclip, der zwei Teile verbindet.',
    'cn_buckle': 'Die Schnalle vom Rucksack: zusammenstecken, bis es klickt, und zum Öffnen beide Seiten drücken. Wähle einfach die Breite deines Gurtbands.',
    'cn_fir': 'Der Befestigungsclip aus der Autoverkleidung: Einfach ins Loch drücken, die schrägen Lamellen halten ihn darin fest. Passt für verschiedene Materialdicken.',
    'cn_rivet': 'Zweiteiliger Niet wie an Stoßstange und Radhaus: Hülse ins Loch stecken, Stift eindrücken. Der Stift sperrt die Flügel hinter dem Material. Mit herausgezogenem Stift geht er wieder ab.',
    'cn_plug': 'Gehäuse für einen Kabelstecker mit Rasthebel, wie am Kabelbaum im Auto. Er passt nur in einer Richtung hinein und geht erst wieder ab, wenn du den Hebel drückst.',
    'cn_button': 'Druckknopf zum Annähen für Taschen, Hüllen und Kostüme. Zwei Stege in der Scheibe halten den Knopf fest.',
    'cn_bayonet': 'Einstecken, drehen, fest: wie beim Objektiv einer Kamera. Als Deckel, Rohrkupplung oder Halter, der sich ohne Schrauben lösen lässt.',
    'cn_slide': 'Zwei Teile, die ineinandergeschoben werden: Schwalbenschwanz, T-Profil oder rund wie ein Puzzleteil. Gut für Schienen, Halter und große Teile, die nicht auf die Druckplatte passen.',
})
_CN_SAG = ' Was federt, liegt dabei in den Schichten und bricht nicht so leicht ab. PETG, ABS oder Nylon halten länger als PLA. Drucke zuerst eine Probe, jeder Drucker ist etwas anders.'
PRINT.update({
    'cn_pin': 'So drucken, wie es liegt, ohne Stützen.' + _CN_SAG,
    'cn_hook': 'So drucken, wie es liegt, ohne Stützen.' + _CN_SAG,
    'cn_buckle': 'Beide Hälften flach drucken, ohne Stützen. Nicht für Klettern, Sicherung von Personen oder schwere Lasten.' + _CN_SAG,
    'cn_fir': 'Liegend drucken, ohne Stützen.' + _CN_SAG,
    'cn_rivet': 'Hülse und Stift liegend drucken, ohne Stützen.' + _CN_SAG,
    'cn_plug': 'Stecker liegend, Buchse mit der Öffnung nach oben drucken, ohne Stützen. Nur für kleine Spannungen (bis 24 V), nie für Netzstrom.' + _CN_SAG,
    'cn_button': 'Beide Scheiben flach drucken, ohne Stützen.' + _CN_SAG,
    'cn_bayonet': 'So drucken, wie es steht, ohne Stützen. PLA geht hier gut, weil kaum etwas federt.',
    'cn_slide': 'So drucken, wie es liegt, ohne Stützen. PLA geht hier gut, weil kaum etwas federt.',
})
TOL_KIND.update({k: 'snap' for k in snc.STYLES})
TOL_HINT['snap'] = ('So viel Luft bleibt rundum zwischen Stecker und Gegenstück. 0.15 mm passt für gut eingestellte Drucker. Klemmt es, nimm 0.2 bis 0.3 mm. '
                    'Wackelt es, nimm weniger.')
_cn2 = lambda d: d.get('parts') in ('both', 'b')     # noqa: E731
_cnp = lambda d: d.get('parts') != 'cut'             # noqa: E731


def _cn_parts(items, cols=2):
    return [_hd('Teile'), _ch('parts', items, cols, rebuild=True), _ch('layout', snc.LAYOUT, 3, when=_cnp),
            _nt('„Aussparung“ legt ein fertiges Loch für den Stecker ab. So baust du die Verbindung in eigene Teile ein.', when=lambda d: any(k == 'cut' for k, _t in items))]


def _cn_mat(note='Danach richtet sich, wie weit sich die Arme biegen dürfen. Unter der Vorschau steht, ob es hält.'):
    return [_hd('Werkstoff'), _ch('mat', [(k, sp.MAT[k][0]) for k in snc.MAT_ORDER], 3), _nt(note)]


_cn_auto = _nt('0 = von selbst: so dick, wie es der Werkstoff verträgt und die Hand noch schafft.')
FIELDS['cn_pin'] = _cn_parts(snc.PARTS) + [
    _hd('Bolzen'), _sl('d', 'Durchmesser', 4.0, 60.0, 0.5, nd=2), _sl('grip', 'Länge im Gegenstück', 4.0, 100.0, 0.5, nd=2),
    _ch('fingers', snc.FINGERS, 2, rebuild=True), _sl('slot', 'Breite des Schlitzes (0 = von selbst)', 0.0, 40.0, 0.1),
    _sl('slot_l', 'Tiefe des Schlitzes (0 = von selbst)', 0.0, 100.0, 0.5), _ck('lie', 'Liegend drucken (Seite abgeflacht)', when=lambda d: d.get('fingers') == 2),
    _hd('Raste'), _sl('lip', 'Überstand der Raste', 0.3, 3.0, 0.05, nd=2), _sl('lead', 'Einführschräge', 15.0, 45.0, 1.0, nd=0, unit='°'),
    _sl('ret', 'Winkel der Raste', 30.0, 90.0, 1.0, nd=0, unit='°'), _nt('45° lässt sich wieder herausziehen. Ab etwa 60° hält die Raste fest, bis du die Finger zusammendrückst.'),
    _hd('Fuß und Gegenstück'), _ck('base', 'Fußscheibe', rebuild=True), _sl('base_d', 'Durchmesser der Scheibe', 5.0, 100.0, 0.5, when=lambda d: d.get('base')),
    _sl('base_t', 'Dicke der Scheibe', 1.0, 20.0, 0.5, when=lambda d: d.get('base')), _ch('seat', snc.SEATS, 2),
    _nt('Versteckt: Die Raste liegt unsichtbar im Gegenstück und lässt sich nur herausziehen, nicht zusammendrücken.', when=lambda d: d.get('seat') == 'blind'),
    _sl('wall', 'Wand der Hülse', 1.0, 15.0, 0.1, when=_cn2)] + _cn_mat()
FIELDS['cn_hook'] = _cn_parts(snc.PARTS) + [
    _hd('Haken'), _ch('base', snc.BASES, 2, rebuild=True), _ch('count', snc.ARMS, 2), _sl('grip', 'Länge im Gegenstück', 4.0, 100.0, 0.5, nd=2),
    _sl('width', 'Breite', 3.0, 60.0, 0.5), _sl('arm_t', 'Dicke am Fuß (0 = von selbst)', 0.0, 8.0, 0.1), _cn_auto,
    _hd('Raste'), _sl('lip', 'Überstand der Raste', 0.3, 4.0, 0.05, nd=2), _sl('lead', 'Einführschräge', 15.0, 45.0, 1.0, nd=0, unit='°'),
    _sl('ret', 'Winkel der Raste', 30.0, 90.0, 1.0, nd=0, unit='°'), _nt('45° lässt sich wieder herausziehen. Ab etwa 60° hält der Haken fest, bis du ihn zurückdrückst.'),
    _hd('Fuß und Gegenstück'), _sl('base_t', 'Dicke der Fußplatte', 1.0, 20.0, 0.5, when=lambda d: d.get('base') == 'plate'),
    _sl('base_m', 'Rand der Fußplatte', 0.0, 40.0, 0.5, when=lambda d: d.get('base') == 'plate'), _ch('seat', snc.SEATS, 2),
    _sl('wall', 'Wand des Gegenstücks', 1.0, 15.0, 0.1, when=_cn2)] + _cn_mat()
FIELDS['cn_buckle'] = _cn_parts(snc.PARTS_TWO, 3) + [
    _hd('Gurtband'), _sl('strap', 'Breite des Gurtbands', 15.0, 80.0, 1.0), _nt('Üblich sind 15, 20, 25, 30, 38, 40 und 50 mm.'),
    _sl('strap_t', 'Dicke des Gurtbands', 0.5, 4.0, 0.1), _nt('Gurt am Stecker'), _ch('strap_a', snc.STRAPS, 2), _nt('Gurt am Gegenstück'), _ch('strap_b', snc.STRAPS, 2),
    _hd('Schnalle'), _sl('thick', 'Dicke des Steckers', 3.0, 12.0, 0.5), _sl('cover', 'Dicke von Boden und Deckel', 1.0, 5.0, 0.1),
    _sl('wall', 'Dicke der Seitenwand', 1.6, 6.0, 0.1), _sl('lip', 'Raste (Überstand)', 0.8, 4.0, 0.1),
    _sl('arm_l', 'Länge der Federarme (0 = von selbst)', 0.0, 45.0, 0.5), _sl('arm_t', 'Dicke am Fuß (0 = von selbst)', 0.0, 5.0, 0.1), _cn_auto] + _cn_mat()
FIELDS['cn_fir'] = _cn_parts(snc.PARTS_CAR, 3) + [
    _hd('Loch und Material'), _sl('hole', 'Durchmesser des Lochs', 4.0, 25.0, 0.1), _nt('Im Auto üblich sind 6 bis 10 mm. Am besten das Loch mit dem Messschieber messen.'),
    _sl('p_min', 'Dünnste Materialdicke', 0.5, 30.0, 0.5), _sl('p_max', 'Größte Materialdicke', 0.5, 40.0, 0.5),
    _hd('Lamellen'), _sl('over', 'Übermaß gegenüber dem Loch', 0.1, 1.5, 0.05, nd=2), _sl('fin_t', 'Dicke der Lamellen', 0.4, 2.0, 0.05, nd=2),
    _sl('fin_a', 'Winkel zur Achse', 20.0, 50.0, 1.0, nd=0, unit='°'), _sl('fins', 'Anzahl je Seite (0 = von selbst)', 0, 20, 1, nd=0, unit=''),
    _sl('pitch', 'Abstand der Lamellen (0 = von selbst)', 0.0, 10.0, 0.1), _ck('stagger', 'Links und rechts versetzt'),
    _hd('Kopf'), _ck('head', 'Kopfscheibe', rebuild=True), _sl('head_d', 'Durchmesser des Kopfs', 6.0, 50.0, 0.5, when=lambda d: d.get('head')),
    _sl('head_t', 'Dicke des Kopfs', 0.8, 8.0, 0.1, when=lambda d: d.get('head'))] + _cn_mat()
FIELDS['cn_rivet'] = _cn_parts(snc.PARTS_CAR, 3) + [
    _hd('Loch und Material'), _sl('hole', 'Durchmesser des Lochs', 6.0, 25.0, 0.1), _sl('grip', 'Dicke aller Teile zusammen', 1.0, 40.0, 0.1),
    _nt('Alles messen, was zusammengehalten werden soll, zum Beispiel Verkleidung und Blech.'),
    _hd('Flügel'), _sl('lip', 'Überstand hinter dem Material', 0.5, 3.0, 0.05, nd=2), _sl('leg_t', 'Dicke der Flügel (0 = von selbst)', 0.0, 3.0, 0.05, nd=2),
    _sl('leg_l', 'Länge der Flügel (0 = von selbst)', 0.0, 30.0, 0.5),
    _hd('Kopf'), _sl('head_d', 'Durchmesser des Kopfs', 8.0, 50.0, 0.5), _sl('head_t', 'Dicke des Kopfs', 1.0, 8.0, 0.1)] + _cn_mat()
FIELDS['cn_plug'] = _cn_parts(snc.PARTS) + [
    _hd('Kontakte'), _sl('pins', 'Kontakte je Reihe', 1, 16, 1, nd=0, unit=''), _sl('rows', 'Reihen', 1, 4, 1, nd=0, unit=''), _sl('pitch', 'Abstand', 2.0, 15.0, 0.1, nd=2),
    _sl('pin_d', 'Durchmesser der Löcher', 0.8, 10.0, 0.05, nd=2), _nt('Gedruckt wird nur das Gehäuse. Die Metallkontakte steckst oder klebst du ein.'),
    _hd('Stecker'), _sl('height', 'Höhe des Steckers', 4.0, 60.0, 0.5), _sl('depth', 'Stecktiefe', 12.0, 60.0, 0.5), _sl('handle', 'Griff hinter der Buchse', 5.0, 30.0, 0.5),
    _sl('wall', 'Wand der Buchse', 1.0, 6.0, 0.1), _hd('Rasthebel'), _sl('lip', 'Überstand der Raste', 0.4, 3.0, 0.05, nd=2),
    _sl('arm_t', 'Dicke des Hebels (0 = von selbst)', 0.0, 4.0, 0.1), _cn_auto] + _cn_mat()
FIELDS['cn_button'] = _cn_parts(snc.PARTS_TWO, 3) + [
    _hd('Knopf'), _sl('disc', 'Durchmesser der Scheiben', 14.0, 60.0, 0.5), _sl('knob', 'Durchmesser des Knopfs', 4.0, 20.0, 0.1),
    _sl('lip', 'Überstand der Raste', 0.3, 1.5, 0.05, nd=2), _sl('base_t', 'Dicke der Knopfscheibe', 0.8, 5.0, 0.1), _sl('socket_t', 'Dicke der Scheibe mit Federn', 2.6, 12.0, 0.1),
    _hd('Federstege'), _sl('spring_t', 'Dicke der Stege (0 = von selbst)', 0.0, 3.0, 0.05, nd=2), _sl('spring_z', 'Höhe der Federstege', 0.8, 5.0, 0.1),
    _hd('Nählöcher'), _sl('holes', 'Anzahl', 0, 8, 2, nd=0, unit=''), _sl('sew_d', 'Durchmesser der Nählöcher', 1.0, 4.0, 0.1, when=lambda d: d.get('holes', 0) > 0)] + _cn_mat()
FIELDS['cn_bayonet'] = _cn_parts(snc.PARTS) + [
    _hd('Maße'), _sl('d', 'Außendurchmesser des Steckers', 10.0, 200.0, 0.5, nd=2), _sl('depth', 'Stecktiefe', 6.0, 60.0, 0.5), _sl('wall', 'Wanddicke', 1.2, 12.0, 0.1),
    _sl('base_t', 'Dicke von Rand und Boden', 1.0, 20.0, 0.5), _ck('open_a', 'Stecker offen (Rohr)'), _ck('open_b', 'Gegenstück offen (Rohr)'),
    _hd('Nocken'), _sl('lugs', 'Anzahl', 2, 6, 1, nd=0, unit=''), _sl('lug_b', 'Breite', 3.0, 40.0, 0.5), _sl('lug_h', 'Überstand', 0.8, 6.0, 0.1), _sl('lug_t', 'Dicke', 1.0, 10.0, 0.1),
    _hd('Drehen'), _sl('turn', 'Drehwinkel', 15.0, 150.0, 5.0, nd=0, unit='°'), _ch('hand', HAND, 2), _sl('click', 'Raste am Ende (0 = keine)', 0.0, 1.0, 0.01, nd=2)] + _cn_mat(
    'Beim Einrasten gibt der Ring ein wenig nach. Unter der Vorschau steht, ob es hält.')
_cn_r = lambda d: d.get('profile') != 'round'     # noqa: E731
FIELDS['cn_slide'] = _cn_parts(snc.PARTS) + [
    _hd('Profil'), _ch('profile', snc.PROFILES, 3, rebuild=True), _sl('w', 'Breite', 4.0, 80.0, 0.5, nd=2), _sl('h', 'Höhe', 2.0, 40.0, 0.5, nd=2, when=_cn_r),
    _sl('angle', 'Winkel der Flanken', 45.0, 80.0, 1.0, nd=0, unit='°', when=lambda d: d.get('profile') == 'dove'),
    _sl('length', 'Länge', 5.0, 200.0, 1.0), _sl('count', 'Anzahl nebeneinander', 1, 12, 1, nd=0, unit=''),
    _sl('pitch', 'Abstand (0 = so eng wie möglich)', 0.0, 120.0, 0.5, when=lambda d: d.get('count', 1) > 1),
    _hd('Halt'), _ck('stop', 'Anschlag am Ende', rebuild=True), _sl('stop_t', 'Dicke des Anschlags', 1.0, 15.0, 0.1, when=lambda d: d.get('stop')),
    _sl('taper', 'Keil (läuft leichter ein)', 0.0, 5.0, 0.1, unit='°'), _sl('click', 'Raste (0 = keine)', 0.0, 0.5, 0.01, nd=2),
    _hd('Grundkörper'), _sl('base_t', 'Dicke an der Feder', 1.0, 40.0, 0.5), _sl('cover', 'Dicke über der Nut', 1.0, 40.0, 0.1), _sl('margin', 'Rand an den Seiten', 2.0, 60.0, 0.5)] + _cn_mat(
    'Zählt nur für die Raste. Ohne Raste ist jeder Werkstoff recht.')

# ------------------------------------------------------------------ Scharniere (seit 0.114.0, Rechnung hc.hingecalc)
_HG = dict(length=40.0, leaf_w=15.0, leaf_t=2.4, knuckle_d=6.4, knuckles=5, angle=180.0, corner_r=2.0, holes=2, hole_d=3.4,
           sink='cone', tol=0.35, leaf_style='plate', finger_full=False)
DEF.update({
    'hg_cone': dict(_HG, cone_d=0.0, color='#f2b632'),
    'hg_pin': dict(_HG, knuckle_d=7.0, pin_mode='printed', pin_d=3.0, screw='M3', color='#3b6fd6'),
    'hg_lift': dict(_HG, knuckle_d=7.0, pin_d=3.0, layout='print', color='#9aa0ab'),
    'hg_snap': dict(_HG, knuckle_d=7.0, pin_d=3.0, grip=0.4, layout='print', color='#3f8f6b'),
    'hg_detent': dict(_HG, knuckle_d=7.0, pin_d=3.0, grip=0.4, steps=4, bump=0.7, layout='print', color='#8cc84b'),
    'hg_living': dict(length=40.0, leaf_w=15.0, leaf_t=2.0, web_t=0.5, web_l=2.0, corner_r=2.0, holes=2, hole_d=3.4, sink='cone',
                      color='#e8554e'),
})
HELP.update({
    'hg_cone': 'Knöchelscharnier ohne Stift: jeder zweite Knöchel trägt an beiden Seiten einen Kegel, der in einer Mulde des Nachbarn sitzt. Druckt in einem Stück liegend - ohne Brücke, ohne Stützen - und bewegt sich gleich.',
    'hg_pin': 'Knöchelscharnier mit Stift: mitgedruckt (ein Stück), mit eigenem Stift (Filament, Nagel) oder mit einer Schraube samt Mutter - dann lässt sich die Reibung einstellen und das Scharnier hält jede Stellung.',
    'hg_lift': 'Aushebescharnier (Fahnenband): unten ein Knöchel mit Stift, oben eine Hülse. Die Tür lässt sich nach oben abheben.',
    'hg_detent': 'Rastscharnier: wie das Clip-Scharnier, aber der Stift trägt in der mittleren Klammer weiche Nocken, die in Mulden einrasten - es hält in festen Stellungen (alle 90°, 60° oder 45°) und klickt dazwischen.',
    'hg_snap': 'Clip-Scharnier: das eine Blatt trägt den Stift, das andere oben offene Klammern, etwas schmaler als der Stift. Beide flach drucken, dann einrasten - zum Zerlegen wieder abziehen.',
    'hg_living': 'Filmscharnier: zwei Platten, verbunden durch einen dünnen Steg, der sich biegt - ein Teil, ohne Spalt, für Klappdeckel und Dosen. Braucht zähes Material (PETG, PP, TPU, Nylon); PLA bricht schnell.',
})
PRINT.update({
    'hg_cone': 'So wie es liegt drucken: flach (180°), ohne Stützen. Geht es nach dem Druck schwer, ein paar Mal hin und her bewegen; klebt es zusammen, das Spiel erhöhen (0.4 bis 0.5 mm).',
    'hg_pin': 'Flach drucken, ohne Stützen - die Löcher haben ein spitzes Dach, damit nichts durchhängt. Eigener Stift oder Schraube kommen nach dem Druck hinein.',
    'hg_lift': '„Nebeneinander zum Drucken“ stellt beide Teile auf: der Stift wächst gerade nach oben (stabil und rund), die Hülse steht auf ihrer Stirnseite.',
    'hg_detent': 'Beide Teile flach drucken, ohne Stützen, dann das Blatt mit dem Stift in die Klammern drücken. Die mittlere Klammer federt bei jedem Klick - PETG oder ein zähes PLA nehmen.',
    'hg_snap': 'Beide Teile flach drucken, ohne Stützen (die Klammern haben ein 45°-Dach). Dann das Blatt mit dem Stift in die Klammern drücken.',
    'hg_living': 'Flach drucken, der Steg liegt unten. Im Slicer die Linien quer zur Biegelinie legen (z. B. 90°) und den Steg mindestens zwei Lagen dick - dann hält er viele Biegungen.',
})
TOL_KIND.update({k: 'hinge' for k in hgc.STYLES})
TOL_HINT['hinge'] = ('Der Spalt rund um alles, was sich bewegt (Knöchel, Stift, Kegel). 0.3 bis 0.4 mm passt für mitgedruckte Scharniere '
                     'auf den meisten Druckern; mehr, wenn sie zusammenkleben, weniger, wenn sie wackeln.')
_HG_SIZE = [_hd('Größe'), _sl('length', 'Länge (Achse)', 10.0, 400.0, 0.5), _sl('leaf_w', 'Blattbreite (je Seite)', 4.0, 120.0, 0.5),
            _sl('leaf_t', 'Blattstärke', 0.8, 10.0, 0.1), _sl('corner_r', 'Eckenradius', 0.0, 20.0, 0.5)]
_HG_KN = [_hd('Knöchel'), _sl('knuckle_d', 'Knöcheldurchmesser', 2.0, 40.0, 0.1), _sl('knuckles', 'Knöchel', 3, 41, 2, nd=0, unit='')]
_HG_LEAF = [_hd('Blätter'), _ch('leaf_style', list(hgc.LEAF_STYLES), 2, rebuild=True),
            _ck('finger_full', 'Finger so dick wie der Knöchel (zugeklappt flach)', when=lambda d: d.get('leaf_style') == 'fingers'),
            _nt('Finger: jeder Knöchel trägt sein eigenes Stück Blatt, die Finger beider Seiten wechseln sich ab wie zwei Kämme - so '
                'klappt das Scharnier ganz herum (360°).', when=lambda d: d.get('leaf_style') == 'fingers')]
_HG_ANG = [_sl('angle', 'Öffnungswinkel (180° = flach)', 0.0, 360.0, 5.0, nd=0, unit='°'),
           _nt('Der Winkel ist nur zum Ansehen - gedruckt wird flach (180°).')]
_HG_HOLES = [_hd('Schraubenlöcher'), _sl('holes', 'Löcher je Blatt', 0, 8, 1, nd=0, unit='', rebuild=True),
             _sl('hole_d', 'Lochdurchmesser', 1.5, 10.0, 0.1, when=lambda d: d.get('holes', 0) > 0),
             _ch('sink', list(hgc.SINKS), 2, when=lambda d: d.get('holes', 0) > 0),
             _nt('Angesenkt: für Senkkopfschrauben, auf der Seite, die beim Zuklappen zum anderen Blatt zeigt. Lochdurchmesser für M3: '
                 '3.4 mm, für M4: 4.5 mm.', when=lambda d: d.get('holes', 0) > 0)]
_HG_PIN = [_sl('pin_d', 'Stiftdurchmesser', 1.0, 15.0, 0.05, nd=2)]
FIELDS.update({
    'hg_cone': _HG_SIZE + _HG_KN + _HG_LEAF + [_sl('cone_d', 'Kegeldurchmesser (0 = so groß wie es passt)', 0.0, 30.0, 0.1)] + _HG_ANG + _HG_HOLES,
    'hg_pin': _HG_SIZE + _HG_KN + _HG_LEAF + [
        _hd('Stift'), _ch('pin_mode', list(hgc.PIN_MODES), 3, rebuild=True),
        _sl('pin_d', 'Stiftdurchmesser', 1.0, 15.0, 0.05, nd=2, when=lambda d: d.get('pin_mode') != 'screw'),
        _ch('screw', [('M3', 'M3'), ('M4', 'M4'), ('M5', 'M5')], 3, when=lambda d: d.get('pin_mode') == 'screw'),
        _nt('Mitgedruckt: der Stift gehört zu Blatt 1 und läuft mit Spiel durch Blatt 2. Eigener Stift: z. B. 1.75-mm-Filament oder ein Nagel - '
            'sitzt in Blatt 1 fest, in Blatt 2 mit Spiel. Schraube: Zylinderkopf in der Senkung, Mutter in der Falle; je fester '
            'angezogen, desto mehr Reibung - das Scharnier hält dann jede Stellung.')] + _HG_ANG + _HG_HOLES,
    'hg_lift': _HG_SIZE + [_hd('Knöchel und Stift'), _sl('knuckle_d', 'Knöcheldurchmesser', 2.0, 40.0, 0.1)] + _HG_PIN + _HG_ANG
               + [_ch('layout', LAYOUT, 2)] + _HG_HOLES,
    'hg_detent': _HG_SIZE + _HG_KN + _HG_LEAF + [
        _hd('Raste'), _ch('steps', list(hgc.STEPS), 3), _sl('bump', 'Höhe der Nocken', 0.3, 1.5, 0.05, nd=2),
        _nt('Die Nocken am Stift greifen in Mulden der mittleren Klammer. Sind sie höher als das Spiel, rastet es spürbar ein - '
            'je höher, desto fester hält es.'), _hd('Stift und Klammern')] + _HG_PIN + [
        _sl('grip', 'Halt der Klammern', 0.1, 1.5, 0.05, nd=2)] + _HG_ANG + [_ch('layout', LAYOUT, 2)] + _HG_HOLES,
    'hg_snap': _HG_SIZE + _HG_KN + _HG_LEAF + [_hd('Stift und Klammern')] + _HG_PIN + [
        _sl('grip', 'Halt der Klammern', 0.1, 1.5, 0.05, nd=2),
        _nt('So viel schmaler als der Stift ist die Öffnung der Klammern. Mehr hält fester, braucht aber mehr Kraft beim Einrasten.')]
               + _HG_ANG + [_ch('layout', LAYOUT, 2)] + _HG_HOLES,
    'hg_living': [_hd('Größe'), _sl('length', 'Länge (Achse)', 10.0, 400.0, 0.5), _sl('leaf_w', 'Plattenbreite (je Seite)', 4.0, 120.0, 0.5),
                  _sl('leaf_t', 'Plattenstärke', 1.0, 10.0, 0.1), _sl('corner_r', 'Eckenradius', 0.0, 20.0, 0.5),
                  _hd('Steg'), _sl('web_t', 'Stegdicke', 0.2, 1.5, 0.05, nd=2), _sl('web_l', 'Steglänge', 0.5, 8.0, 0.1),
                  _nt('Üblich sind 0.4 bis 0.6 mm (mindestens zwei Lagen). Dünner bricht er, dicker wird er steif. Ein längerer Steg '
                      'biegt sich sanfter.')] + _HG_HOLES,
})

# ---------------------------------------------------------------- Haken (seit 0.99.0, Rechnung hc.hookcalc)
_HK_ARM_DEF = dict(reach=30.0, arm_t=5.0, width=16.0, angle=0.0, tip='up', tip_h=16.0, bend_r=6.0, knob_d=12.0, fillet=3.0,
                   brace='none', brace_l=60.0, brace_h=25.0, brace_t=4.0, count=1, arm_gap=50.0)
_HK_FIX_DEF = dict(screw_d=4.0, sink='cone', head_d=8.0, mags=2, mag_d=10.0, mag_h=3.0)
_HK_END_DEF = dict(mat='petg', pose='lie')
DEF.update({
    'hk_wall': dict(_HK_ARM_DEF, plate_t=5.0, plate_up=28.0, plate_dn=14.0, mount='screw', screws=2, color='#3b6fd6', **_HK_FIX_DEF, **_HK_END_DEF),
    'hk_ceil': dict(plate_w=60.0, plate_t=5.0, drop=24.0, reach=22.0, arm_t=5.0, width=16.0, tip_h=17.0, fillet=3.0, brace='none', brace_l=60.0,
                    brace_h=12.0, brace_t=4.0, mount='screw', color='#9aa0ab', **_HK_FIX_DEF, **_HK_END_DEF),
    'hk_door': dict(_HK_ARM_DEF, reach=28.0, width=22.0, door_t=40.0, play=0.5, band_t=2.4, leg_t=3.2, front_len=70.0, back_len=30.0,
                    arm_y=40.0, mount='hang', grip=0.8, screw_d=3.0, color='#f2b632', **_HK_END_DEF),
    'hk_shelf': dict(board_t=18.0, depth=40.0, leg_t=5.0, mount='clamp', grip=0.3, screw_d=3.5, sink='cone', head_d=7.0, drop=18.0, reach=20.0,
                     arm_t=5.0, width=20.0, tip_h=15.0, fillet=2.5, brace='none', color='#3f8f6b', **_HK_END_DEF),
    'hk_peg': dict(_HK_ARM_DEF, width=12.0, tip_h=14.0, bend_r=5.0, system='euro', pitch=38.0, hole=10.0, hole_form='square', board_t=1.5,
                   lock=6.0, plate_t=4.0, arm_y=12.0, color='#e8554e', **_HK_END_DEF),
    'hk_s': dict(d_top=25.0, d_bot=20.0, length=42.0, arm_t=5.0, width=10.0, top='open', wrap_top=30.0, wrap_bot=30.0, clip=80.0, fillet=1.0,
                 color='#f08c2a', **_HK_END_DEF),
})
_HK_LOAD = ('Unter der Vorschau steht die Tragkraft als Richtwert für eine Dauerlast: gerechnet am Profil, mit vierfacher Sicherheit gegen '
            'Bruch, für liegend gedruckte Haken mit 4 bis 5 Wandlinien. Kunststoff gibt unter Last langsam nach, PLA wird ab etwa 55 °C weich '
            '(Auto, Fensterbank) - für schwere Dinge PETG. Oft hält die Befestigung weniger als der Haken.')
HELP.update({
    'hk_wall': 'Platte an der Wand, Arm mit aufgebogener Spitze, Knauf oder geradem Ende. Befestigt mit Schrauben, Schlüsselloch, Klebestreifen oder Magneten. Eine Stütze unter dem Arm macht ihn um ein Mehrfaches tragfähiger.',
    'hk_ceil': 'Platte an der Decke, Stiel nach unten, Bogen und Spitze. Die Last hängt mittig unter der Platte.',
    'hk_door': 'Wird über das Türblatt gehängt - ohne Bohren. Der dünne Steg liegt auf der Türkante, hinten hält ein Schenkel dagegen.',
    'hk_shelf': 'Klammer, die auf ein Brett, einen Regalboden oder eine Tischplatte geschoben wird; der Haken hängt darunter - für Taschen, Kopfhörer, Kabel.',
    'hk_peg': 'Haken für Lochwände: der obere Zapfen wird schräg durch das Loch geführt und greift hinter die Platte, der untere stützt ab.',
    'hk_s': 'S-Haken zum Einhängen über Stangen, Rohre und Körbe; oben offen, als Klemme, die auf der Stange einrastet, oder als geschlossene Öse.',
})
_HK_PRINT = ('So wie er hier liegt, wird er gedruckt: auf der Seite, ohne Stützmaterial. Dann laufen die Bahnen durch Arm und Spitze durch, die '
             'Last reißt keine Schichten auseinander. 4 bis 5 Wandlinien bringen mehr als viel Füllung. Mit „Stehend“ zeigt die Vorschau ihn, '
             'wie er hängt - gedruckt wird trotzdem liegend.')
PRINT.update({k: _HK_PRINT for k in hk.STYLES})
_brace = lambda d: d.get('brace', 'none') != 'none'      # noqa: E731
_tipup = lambda d: d.get('tip') == 'up'                  # noqa: E731
_BRACES = [('none', 'Keine'), ('strut', 'Strebe'), ('truss', 'Verstärkt'), ('web', 'Voll')]


def _hk_arm(reach_label='Ausladung (lichte Tiefe)'):
    return [_hd('Haken'), _sl('reach', reach_label, 6.0, 160.0, 1.0, nd=0), _sl('arm_t', 'Dicke', 2.0, 20.0, 0.5),
            _sl('width', 'Breite', 5.0, 80.0, 1.0, nd=0), _sl('angle', 'Neigung des Arms nach oben', 0.0, 45.0, 1.0, nd=0, unit='°'),
            _ch('tip', [('up', 'Aufgebogen'), ('ball', 'Knauf'), ('none', 'Gerade')], 3, rebuild=True),
            _sl('tip_h', 'Höhe der Spitze', 4.0, 90.0, 1.0, nd=0, when=_tipup), _sl('bend_r', 'Innenradius der Biegung', 1.0, 30.0, 0.5, when=_tipup),
            _sl('knob_d', 'Durchmesser des Knaufs', 5.0, 40.0, 0.5, when=lambda d: d.get('tip') == 'ball'),
            _sl('fillet', 'Ausrundung der Ecken', 1.0, 10.0, 0.5),
            _nt('Runde Ecken tragen mehr als scharfe: an einer scharfen Innenecke reißt ein Haken zuerst.')]


def _hk_brace(l_label, h_label):
    return [_hd('Stütze'), _ch('brace', _BRACES, 4, rebuild=True),
            _nt('Die Stütze leitet die Last als Druckstrebe in die Platte. „Strebe“ ist ein schräger Stab, „Verstärkt“ ein Fachwerk aus dickerer Strebe und Pfosten, „Voll“ ein geschlossenes Dreieck. Sie soll mindestens bis zur Mitte des Arms reichen.'),
            _sl('brace_l', l_label, 20.0, 95.0, 5.0, nd=0, unit='%', when=_brace), _sl('brace_h', h_label, 4.0, 150.0, 1.0, nd=0, when=_brace),
            _sl('brace_t', 'Dicke der Stütze', 1.6, 15.0, 0.2, when=lambda d: d.get('brace') in ('strut', 'truss'))]


def _hk_screw(on):
    return [_sl('screw_d', 'Schraube (Durchmesser)', 2.5, 8.0, 0.5, when=on),
            _ch('sink', [('cone', 'Senkkopf'), ('flat', 'Zylinderkopf'), ('none', 'Ohne')], 3, when=on),
            _sl('head_d', 'Kopfdurchmesser', 4.0, 18.0, 0.5, when=lambda d, on=on: on(d) and d.get('sink') != 'none')]


def _hk_mag(on):
    return [_sl('mags', 'Anzahl der Magnete', 1, 6, 1, nd=0, unit='', when=on), _sl('mag_d', 'Magnet: Durchmesser', 4.0, 30.0, 0.5, when=on),
            _sl('mag_h', 'Magnet: Höhe', 1.0, 10.0, 0.5, when=on)]


_HK_END = [_hd('Werkstoff und Lage'), _ch('mat', [(k, sp.MAT[k][0]) for k in hk.MAT_ORDER], 3), _nt(_HK_LOAD),
           _ch('pose', [('lie', 'Liegend (Druck)'), ('stand', 'Stehend (hängend)')], 2)]
_m = lambda v: (lambda d: d.get('mount') == v)           # noqa: E731
_COUNT = [_sl('count', 'Haken übereinander', 1, 3, 1, nd=0, unit='', rebuild=True),
          _sl('arm_gap', 'Abstand der Haken', 20.0, 200.0, 1.0, nd=0, when=lambda d: d.get('count', 1) > 1)]
FIELDS.update({
    'hk_wall': _hk_arm() + _COUNT + _hk_brace('Stütze reicht am Arm bis', 'Höhe der Stütze') + [
        _hd('Wandplatte'), _sl('plate_t', 'Dicke der Platte', 2.0, 15.0, 0.5), _sl('plate_up', 'Platte über dem Arm', 0.0, 150.0, 1.0, nd=0),
        _sl('plate_dn', 'Platte unter dem Arm', 0.0, 150.0, 1.0, nd=0),
        _hd('Befestigung'), _ch('mount', [('screw', 'Schrauben'), ('keyhole', 'Schlüsselloch'), ('tape', 'Kleben'), ('magnet', 'Magnete')], 2, rebuild=True),
        _nt('Schrauben: ein Loch über der Hakenspitze (so lässt sich der Schraubendreher gerade ansetzen - die Platte wächst dafür nach oben mit), das zweite unter dem Arm. Ohne zweite Schraube stützt sich die Platte unten an der Wand ab.', when=_m('screw')),
        _ch('screws', [(1, 'Eine Schraube'), (2, 'Zwei Schrauben')], 2, when=_m('screw')),
        _nt('Schlüsselloch: der Haken wird auf eine Schraube gehängt, die aus der Wand vorsteht, und nach unten geschoben - abnehmbar ohne Werkzeug.', when=_m('keyhole')),
    ] + _hk_screw(lambda d: d.get('mount') in ('screw', 'keyhole')) + [
        _nt('Kleben: glatte Rückseite für doppelseitiges Klebeband oder Klebestreifen. Die Platte so groß wählen wie den Streifen (z. B. 20 × 50 mm).', when=_m('tape')),
        _nt('Magnete: runde Taschen in der Rückseite; die Magnete einkleben. An einer senkrechten Fläche rutschen Magnete früh.', when=_m('magnet')),
    ] + _hk_mag(_m('magnet')) + _HK_END,
    'hk_ceil': [_hd('Haken'), _sl('reach', 'Öffnung (lichte Weite)', 6.0, 120.0, 1.0, nd=0), _sl('drop', 'Länge des Stiels', 6.0, 250.0, 1.0, nd=0),
                _sl('tip_h', 'Höhe der Spitze', 4.0, 120.0, 1.0, nd=0), _sl('arm_t', 'Dicke', 2.0, 20.0, 0.5), _sl('width', 'Breite', 5.0, 80.0, 1.0, nd=0),
                _sl('fillet', 'Ausrundung der Ecken', 1.0, 10.0, 0.5),
                _hd('Stütze'), _ch('brace', _BRACES, 4, rebuild=True),
                _nt('Bei einem hängenden Haken bricht zuerst der Stiel. „Strebe“ und „Voll“ versteifen den Ansatz an der Platte; „Verstärkt“ macht zusätzlich Stiel und Rücken des Bogens anderthalbmal so dick - das bringt die Tragkraft.'),
                _sl('brace_l', 'Länge der Stütze', 20.0, 100.0, 5.0, nd=0, unit='%', when=_brace),
                _sl('brace_h', 'Höhe der Stütze', 4.0, 150.0, 1.0, nd=0, when=_brace),
                _sl('brace_t', 'Dicke der Stütze', 1.6, 15.0, 0.2, when=lambda d: d.get('brace') == 'strut'),
                _hd('Deckenplatte'), _sl('plate_w', 'Länge der Platte', 20.0, 250.0, 1.0, nd=0), _sl('plate_t', 'Dicke der Platte', 2.0, 15.0, 0.5),
        _hd('Befestigung'), _ch('mount', [('screw', 'Schrauben'), ('tape', 'Kleben'), ('magnet', 'Magnete')], 3, rebuild=True),
    ] + _hk_screw(_m('screw')) + _hk_mag(_m('magnet')) + _HK_END,
    'hk_door': [_hd('Tür'), _sl('door_t', 'Dicke der Tür', 15.0, 70.0, 0.5), _sl('play', 'Spiel', 0.0, 2.0, 0.01, nd=2),
                _sl('band_t', 'Dicke über der Tür', 1.2, 5.0, 0.2), _sl('leg_t', 'Dicke der Schenkel', 2.0, 8.0, 0.2),
                _sl('front_len', 'Länge vorn', 20.0, 300.0, 1.0, nd=0), _sl('back_len', 'Länge hinten', 10.0, 150.0, 1.0, nd=0),
                _sl('arm_y', 'Haken unter der Türkante', 8.0, 280.0, 1.0, nd=0),
                _hd('Befestigung'), _ch('mount', [('hang', 'Einhängen'), ('clamp', 'Klemmnase'), ('screw', 'Schraube')], 3, rebuild=True),
                _sl('grip', 'Klemmnase drückt', 0.2, 2.0, 0.1, when=_m('clamp')),
                _sl('screw_d', 'Schraube (Durchmesser)', 2.5, 5.0, 0.5, when=_m('screw'))]
    + _hk_arm() + _COUNT + _hk_brace('Stütze reicht am Arm bis', 'Höhe der Stütze') + _HK_END,
    'hk_shelf': [_hd('Brett'), _sl('board_t', 'Dicke des Bretts', 6.0, 60.0, 0.5), _sl('depth', 'Tiefe der Klammer', 15.0, 150.0, 1.0, nd=0),
                 _sl('leg_t', 'Dicke der Klammer', 2.4, 10.0, 0.2),
                 _hd('Befestigung'), _ch('mount', [('clamp', 'Klemmen'), ('fit', 'Lose'), ('screw', 'Schraube')], 3, rebuild=True),
                 _sl('grip', 'Klemmung (Öffnung enger)', 0.1, 1.5, 0.1, when=_m('clamp'))]
    + _hk_screw(_m('screw')) + [
        _hd('Haken'), _sl('reach', 'Öffnung (lichte Weite)', 6.0, 120.0, 1.0, nd=0), _sl('drop', 'Länge des Stiels', 6.0, 250.0, 1.0, nd=0),
        _sl('tip_h', 'Höhe der Spitze', 4.0, 120.0, 1.0, nd=0), _sl('arm_t', 'Dicke', 2.0, 20.0, 0.5), _sl('width', 'Breite', 5.0, 80.0, 1.0, nd=0),
        _sl('fillet', 'Ausrundung der Ecken', 1.0, 10.0, 0.5),
        _hd('Verstärkung'), _ch('brace', [('none', 'Normal'), ('truss', 'Verstärkt')], 2),
        _nt('Hier bricht zuerst die Ecke der Klammer unter dem Brett. „Verstärkt“ macht Steg und unteren Schenkel der Klammer sowie den Rücken des Hakens dicker. Für eine Stütze ist unter dem Brett kein Platz.')]
    + _HK_END,
    'hk_peg': [_hd('Lochwand'), _ch('system', [('euro', 'Euro 38'), ('inch', 'Zoll 25.4'), ('own', 'Eigene')], 3, rebuild=True),
               _nt('Euro: Werkstatt-Lochwand aus Blech mit quadratischen Löchern 10 × 10 mm im Abstand 38 mm. Zoll: Platten mit runden Löchern (1/4 Zoll) im Abstand 25.4 mm.'),
               _sl('pitch', 'Lochabstand', 10.0, 80.0, 0.1), _sl('hole', 'Lochgröße', 3.0, 20.0, 0.1),
               _ch('hole_form', [('square', 'Viereckige Löcher'), ('round', 'Runde Löcher')], 2),
               _sl('board_t', 'Dicke der Lochwand', 0.5, 12.0, 0.1), _sl('lock', 'Zapfen hinter der Platte', 2.0, 15.0, 0.5),
               _sl('plate_t', 'Dicke der Platte am Haken', 2.0, 10.0, 0.5), _sl('arm_y', 'Haken unter oberem Loch', 4.0, 120.0, 1.0, nd=0)]
    + _hk_arm() + _hk_brace('Stütze reicht am Arm bis', 'Höhe der Stütze') + _HK_END,
    'hk_s': [_hd('S-Haken'), _sl('d_top', 'Obere Öffnung (Stange)', 4.0, 100.0, 0.5), _sl('d_bot', 'Untere Öffnung', 4.0, 100.0, 0.5),
             _sl('length', 'Abstand der beiden Mitten', 10.0, 300.0, 1.0, nd=0), _sl('arm_t', 'Dicke', 2.0, 20.0, 0.5),
             _sl('width', 'Breite', 3.0, 60.0, 1.0, nd=0), _sl('fillet', 'Ausrundung der Ecken', 0.5, 6.0, 0.5),
             _hd('Befestigung'), _ch('top', [('open', 'Offen'), ('clip', 'Klemme'), ('ring', 'Öse')], 3, rebuild=True),
             _sl('wrap_top', 'Umgriff oben', 0.0, 80.0, 5.0, nd=0, unit='°', when=lambda d: d.get('top') == 'open'),
             _sl('clip', 'Öffnung der Klemme', 55.0, 95.0, 1.0, nd=0, unit='%', when=lambda d: d.get('top') == 'clip'),
             _nt('Klemme: die Öffnung ist kleiner als die Stange - der Haken rastet beim Aufdrücken ein. 80 % hält gut und lässt sich noch aufdrücken.', when=lambda d: d.get('top') == 'clip'),
             _sl('wrap_bot', 'Umgriff unten', 0.0, 80.0, 5.0, nd=0, unit='°')] + _HK_END,
})

# ---------------------------------------------------------------- Lochformen (seit 0.97.0)
# Jede Bohrung / jedes Loch bekommt: Form (rund, Sechskant, Quadrat, Dreieck, Schlitz), Schlitzlaenge und Drehung.
# Stil -> [(Schluessel der Groesse, Schluessel der Abflachung oder None)]
HOLES = {'planet': [('bore_sun', 'flat'), ('bore_planet', None)], 'worm': [('bore', 'flat'), ('bore_wheel', None)],
         'hypoid': [('bore_gear', None), ('bore', 'flat')], 'screwgear': [('bore', 'flat'), ('bore2', None)], 'rack': [('bore', 'flat')],
         'belt': [('bore', None), ('bore2', None)], 'pulley': [('bore', 'flat'), ('bore2', None)],
         'spr_spiral': [('bore', 'flat'), ('eye_d', None)], 'spr_planar': [('bore', 'flat'), ('hole_d', None)],
         'spr_meander': [('hole_d', None)], 'hirth': [('bore', None)], 'spr_leaf': [('eye_d', None), ('hole_d', None), ('pad_hole', None)]}
HOLE_HINT = 'Rund: Durchmesser. Sechskant und Quadrat: Schlüsselweite (von Fläche zu Fläche). Dreieck: Kantenlänge. Schlitz: Breite. Eine eckige Form oder ein Schlitz hält das Teil gegen Verdrehen.'


def _add_holes():
    """Zu jedem Regler einer Bohrung die Felder fuer ihre Form einfuegen (und die Vorgaben dazu)"""
    for st, lst in HOLES.items():
        first = True
        for key, flat_key in lst:
            DEF[st].update({key + '_f': 'round', key + '_l': 0.0, key + '_r': 0.0})
            F = FIELDS[st]
            i = next(n for n, f in enumerate(F) if f.get('k') == key)
            base = F[i].get('when')
            on = lambda d, base=base, key=key: (base(d) if base else True) and d.get(key, 0) > 0        # noqa: E731
            add = [_ch(key + '_f', gc.HOLE_FORMS, 3, when=on, rebuild=True)]
            if first:
                add.append(_nt(HOLE_HINT, when=on))
                first = False
            tail = [_sl(key + '_l', 'Schlitzlänge', 0.0, 4.0 * F[i]['hi'], 0.5, when=lambda d, on=on, key=key: on(d) and d.get(key + '_f') == 'slot'),
                    _sl(key + '_r', 'Loch drehen', 0.0, 360.0, 5.0, nd=0, unit='°', when=lambda d, on=on, key=key: on(d) and d.get(key + '_f') != 'round')]
            j = i + 1
            if flat_key and j < len(F) and F[j].get('k') == flat_key:                # Abflachung gibt es nur beim runden Loch
                old = F[j].get('when')
                F[j] = dict(F[j], when=lambda d, old=old, key=key: (old(d) if old else True) and d.get(key + '_f', 'round') == 'round')
                j += 1
            F[j:j] = tail
            F[i + 1:i + 1] = add


_add_holes()

# ------------------------------------------------------------------ Loch-Schraube (seit 0.118.0, Rechnung: hc.screwhole)
# Ersetzt die Kacheln M1 bis M12 (Form 'screw'): dieselbe Schraube wie "Schraube mit Gewinde", aber ohne Gewinde und als Loch.
_HS_HEAD = lambda d: d.get('head') != 'none'     # noqa: E731
_HS_NUT = lambda d: bool(d.get('nut'))           # noqa: E731
DEF['holescrew'] = dict(size='M3', d=3.0, length=10.0, head='cyl', head_d=5.5, head_h=3.0, head_up=0.0, nut=False, nut_s=5.5, nut_h=2.4,
                        nut_down=0.0, color='#9aa0ab')
HELP['holescrew'] = ('Loch für eine Schraube zum Ausschneiden - ohne Gewinde: Normgröße M1 bis M24 wählen oder alle Maße frei '
                     'einstellen, Kopf nach Wahl, auf Wunsch mit Aussparung für eine Mutter. Das Teil ist ein Loch: ins Teil schieben, '
                     'beides wählen und gruppieren.')
PRINT['holescrew'] = ('Der Kopf zeigt nach oben. Für einen versenkten Kopf die Loch-Schraube so weit hineinschieben, dass der Kopf '
                      'bündig mit der Oberfläche abschließt (oder „Freiraum über dem Kopf“ nutzen). Waagerechte Löcher drucken etwas '
                      'kleiner - dort eher mehr Toleranz geben.')
TOL_KIND['holescrew'] = 'hole'
TOL_HINT['hole'] = ('So viel größer als die Schraube wird das Loch im Durchmesser - am Schaft, am Kopf und an der Mutter. 0.15 mm passt '
                    'für einen gut eingestellten Drucker; klemmt die Schraube, mehr geben. Wird für die nächste Loch-Schraube gemerkt.')
FIELDS['holescrew'] = [
    _hd('Schraube'), _ch('size', [(n, n.replace(',', '.')) for n in sh.ORDER], 5, rebuild=True),
    _nt('Die Normgröße setzt alle Maße darunter; jedes lässt sich danach einzeln ändern.'),
    _sl('d', 'Schraubendurchmesser', 1.0, 40.0, 0.1),
    _sl('length', 'Länge (unter dem Kopf; Senkkopf: mit Kopf)', 1.0, 300.0, 0.5),
    _hd('Kopf'), _ch('head', tc.HEADS, 2, rebuild=True),
    _sl('head_d', 'Schlüsselweite / Kopfdurchmesser', 1.0, 80.0, 0.1, when=_HS_HEAD),
    _sl('head_h', 'Kopfhöhe', 0.3, 40.0, 0.1, when=_HS_HEAD),
    _sl('head_up', 'Freiraum über dem Kopf', 0.0, 100.0, 0.5, when=_HS_HEAD),
    _nt('Freiraum: die Aussparung des Kopfs geht so viel weiter nach oben - dann sitzt der Kopf tiefer im Teil, und Schraubendreher '
        'oder Schlüssel passen hinein.', when=_HS_HEAD),
    _hd('Mutter'), _ck('nut', 'Aussparung für eine Mutter am Ende', rebuild=True),
    _sl('nut_s', 'Mutter: Schlüsselweite', 1.0, 80.0, 0.1, when=_HS_NUT),
    _sl('nut_h', 'Mutter: Höhe', 0.3, 40.0, 0.1, when=_HS_NUT),
    _sl('nut_down', 'Freiraum unter der Mutter', 0.0, 100.0, 0.5, when=_HS_NUT),
    _nt('Sechskant am unteren Ende (Schlüsselweite + Toleranz, 0.3 mm höher als die Mutter): die Mutter wird von unten eingelegt und '
        'dreht nicht mit. Mit Freiraum sitzt sie tiefer im Teil.', when=_HS_NUT),
]

# ------------------------------------------------------------------ Blindenschrift (seit 0.117.0, Rechnung und Regeln: hc.braille)
_BR_PLATE = lambda d: bool(d.get('plate'))       # noqa: E731
_BR_LANG = lambda *v: (lambda d: d.get('lang') in v)    # noqa: E731
DEF['braille'] = dict(text='Braille', lang='de', de_caps='normal', fr_digits='antoine', size_std='sign', max_cells=0, align='left',
                      plate=True, plate_t=2.0, margin=4.0, corner_r=2.0, color='#2b2b2b', **br.SIZES['sign'])
HELP['braille'] = ('Blindenschrift (Braille) aus Text: sieben Sprachen nach ihren amtlichen Regeln, 6-Punkt-Schrift ohne Kürzungen. Die '
                   'Punkte sitzen als runde Kuppen in Normgröße auf einer hellen Platte - für Schilder, Türen, Schalter und Dosen.')
PRINT['braille'] = ('Flach mit den Punkten nach oben drucken, mit feiner Schichthöhe (etwa 0.1 mm), damit die Kuppen rund werden. '
                    'Mehrfarbig: Platte hell, Punkte dunkel - die Punkte als eigenes Teil abtrennen („Objekte separieren“) oder ab der '
                    'Plattenhöhe die Farbe wechseln. Wichtige Schilder vor dem Anbringen von jemandem prüfen lassen, der Braille liest.')
FIELDS['braille'] = [
    _hd('Inhalt'), _ch('lang', list(br.LANGS), 2, rebuild=True), _nt(br.lang_hint),
    _ch('de_caps', [('normal', 'Großbuchstaben: üblich'), ('all', 'Alle kennzeichnen')], 2, rebuild=True, when=_BR_LANG('de')),
    _nt(br.NO_CAPS['de'], when=_BR_LANG('de')),
    _ch('fr_digits', [('antoine', 'Ziffern: Antoine'), ('louis', 'Louis Braille')], 2, rebuild=True, when=_BR_LANG('fr')),
    dict(t='text', k='text', label='Text', lines=3, max=500),
    dict(t='readout', label='Blindenschrift (nur zum Lesen)', text=br.readout, lines=3),
    _hd('Zeilen'), _sl('max_cells', 'Zeichen je Zeile (0 = nur Zeilenwechsel)', 0, 60, 1, nd=0, unit=''),
    _ch('align', [('left', 'Linksbündig'), ('center', 'Mittig')], 2),
    _hd('Größe der Punkte'), _ch('size_std', [('sign', 'Schild'), ('paper', 'Papier'), ('own', 'Eigene Maße')], 3, rebuild=True),
    _nt('Schild: Punkte Ø 1.5 mm, 0.7 mm hoch, Abstand 2.5 mm, Zeichen 6.2 mm, Zeilen 10 mm - in den Bereichen der US-Norm ADA '
        '(Tabelle 703.3.1) und der australischen Braille-Behörde für Schilder. Papier: 0.5 mm hoch, Zeichen 6 mm (Braille-Autorität '
        'Niederlande/Flandern, UKAAF). Alle Abstände von Mitte zu Mitte.'),
    _sl('dot_d', 'Punktdurchmesser', 1.0, 2.5, 0.05, nd=2), _sl('dot_h', 'Punkthöhe', 0.2, 1.5, 0.05, nd=2),
    _sl('dot_a', 'Punktabstand in der Zelle', 2.0, 3.5, 0.05, nd=2), _sl('cell_b', 'Abstand der Zeichen', 5.0, 9.0, 0.05, nd=2),
    _sl('line_c', 'Abstand der Zeilen', 8.0, 16.0, 0.1),
    _hd('Platte'), _ck('plate', 'Platte darunter', rebuild=True),
    _sl('plate_t', 'Plattendicke', 0.6, 20.0, 0.1, when=_BR_PLATE), _sl('margin', 'Rand um die Schrift', 0.0, 50.0, 0.5, when=_BR_PLATE),
    _sl('corner_r', 'Eckenradius der Platte', 0.0, 20.0, 0.5, when=_BR_PLATE),
]


# ------------------------------------------------------------------ Text-Großbuchstabe (seit 0.153.0, Rechnung: hc.bigletter)
_BL = lambda *v: (lambda d: d.get('join') in v)          # noqa: E731
_BL_PIN = lambda d: d.get('join') == 'pins' and bool(d.get('pins_on'))          # noqa: E731
_BL_MAG = lambda d: bool(d.get('mag_on'))        # noqa: E731
_BL_EDGE = lambda d: d.get('edge') != 'none'     # noqa: E731
# Vorgaben = Profil „test_profil_01“ des Nutzers (2026-12-20); statt Arial Black und Comic Sans MS (Microsoft) die freien Schriften, die ihnen
# gleichen und HoneyCAD beiliegen (Nutzer: „ersetze sie durch ähnliche frei verfügbare“)
DEF['bigletter'] = dict(text='Honey', letter='', l_font='Archivo Black', l_size=90.0, l_thick=10.0, s_font='Comic Relief', s_size=32.0, s_thick=3.0, s_gap=0.0, s_bold=0.0,
                        bold_auto=True, s_rot=0.0, join='on', sink=0.0, face='up', s_face='down', layout='print', pos='best', dx=-3.0, dy=9.0,
                        edge='none', l_edge=1.5, s_edge=0.8, link=True, link_w=1.2, pins_on=True, pin_mode='auto', pin_s=1.6, pin_max=2,
                        pin_wall=0.8, pin_in=4.0, mag_on=False, mag_form='round', mag_a=10.0, mag_b=5.0, mag_h=2.0, mag_tol=0.12, mag_n=2,
                        color='#8b5a2b', color2='#f5c542')
HELP['bigletter'] = ('Ein großer Anfangsbuchstabe und darüber der ganze Name in einer zweiten Schrift und Farbe - aufgesetzt, bündig eingelassen oder '
                     'getrennt gedruckt und mit Sechskant-Stiften zusammengesteckt. Die Vorschau „Halt“ zeigt, welcher Buchstabe gut aufliegt.')
PRINT['bigletter'] = ('Auf dem Buchstaben: mit Stützen drucken, wo die Schrift übersteht. Bündig: mit der Vorderseite nach unten drucken - ohne Stützen, '
                      'eine Effektplatte prägt beide Farben. Getrennt: nichts braucht Stützen; alles liegt so, wie es gedruckt wird. '
                      '„Export als 3MF“ gibt Großbuchstabe, Schrift und Stifte als eigene Teile mit ihrer Farbe weiter.')
_BL_JOIN_HINT = {
    'on': 'Die Schrift liegt auf der Vorderseite. Was über den großen Buchstaben hinausragt, braucht beim Drucken Stützen.',
    'in': 'Die Schrift sitzt im großen Buchstaben, beide Vorderseiten liegen in einer Ebene und schließen ohne Fuge aneinander. Im Slicer (oder hier mit '
          '„Vorderseite unten“) umgedreht, liegt alles flach auf der Druckplatte.',
    'pins': 'Buchstabe und Schrift sind eigene Teile und liegen nebeneinander. Die Schrift liegt mit der Vorderseite auf der Platte (darum gespiegelt), '
            'die Löcher zeigen nach oben. Nach dem Druck die Stifte einstecken und beides zusammendrücken.',
}
FIELDS['bigletter'] = [
    _hd('Text'), dict(t='text', k='text', label='Name oder Wort', lines=1, max=40),
    dict(t='text', k='letter', label='Großbuchstabe (leer = erster Buchstabe des Namens)', lines=1, max=3),
    _hd('Großbuchstabe'), dict(t='font', k='l_font', label='Schriftart', pick='L'),
    _sl('l_size', 'Höhe', 15.0, 400.0, 0.5), _sl('l_thick', 'Dicke', 2.0, 80.0, 0.1), dict(t='color', k='color', label='Farbe'),
    _hd('Schrift'), dict(t='font', k='s_font', label='Schriftart', pick='S'),
    _sl('s_size', 'Größe (Höhe der Großbuchstaben)', 4.0, 200.0, 0.5),
    _sl('s_gap', 'Buchstabenabstand (− zusammen, + auseinander)', -50.0, 100.0, 0.1, nd=2), _sl('s_thick', 'Dicke', 0.6, 40.0, 0.1), dict(t='color', k='color2', label='Farbe'),
    _sl('s_bold', 'Striche kräftiger (je Seite)', 0.0, 3.0, 0.05, nd=2), _ck('bold_auto', 'Zu dünne Striche von selbst verstärken'),
    _nt('Nur so viel, wie der Druck braucht: keine Haarlinie unter 0.8 mm, und mit Stiften genug Strichbreite für jedes Loch.'),
    _hd('Verbindung'),
    _ch('join', [('on', 'Auf dem Buchstaben'), ('in', 'Im Buchstaben, bündig'), ('pins', 'Getrennt, zum Zusammenstecken')], 1, rebuild=True),
    _nt(lambda d: T(_BL_JOIN_HINT[d['join']])),
    _sl('sink', 'Schrift einlassen (0 = liegt nur auf)', 0.0, 30.0, 0.1, when=_BL('on', 'pins')),
    _ch('face', [('up', 'Vorderseite oben'), ('down', 'Vorderseite unten')], 2, when=_BL('in')),
    _hd('Ablage auf der Druckplatte', when=_BL('pins')),
    _ch('layout', [('print', 'Nebeneinander zum Drucken'), ('mesh', 'Zusammengesteckt')], 1, rebuild=True, when=_BL('pins')),
    _ch('s_face', [('down', 'Schrift: Vorderseite unten'), ('up', 'Schrift: Vorderseite oben')], 1, when=lambda d: d.get('join') == 'pins' and d.get('layout') == 'print'),
    _hd('Sechskant-Stifte', when=_BL('pins')), _ck('pins_on', 'Löcher und lose Stifte', when=_BL('pins')),
    _ch('pin_mode', [('auto', 'Größe von selbst'), ('own', 'Eigene Größe')], 2, rebuild=True, when=_BL_PIN),
    _sl('pin_s', 'Schlüsselweite der Stifte', 0.8, 12.0, 0.05, nd=2, when=lambda d: _BL_PIN(d) and d.get('pin_mode') == 'own'),
    _sl('pin_max', 'Höchstens je Buchstabe', 1, 5, 1, nd=0, unit='', when=_BL_PIN),
    _sl('pin_wall', 'Wand um das Loch (0.8 = 2 Linien)', 0.8, 5.0, 0.05, nd=2, when=_BL_PIN),
    _sl('pin_in', 'Lochtiefe im Großbuchstaben', 1.5, 40.0, 0.1, when=_BL_PIN),
    _hd('Lage der Schrift'), _ch('pos', [('best', 'Bester Halt (von selbst)'), ('free', 'Von Hand')], 2, rebuild=True),
    _sl('dx', 'Nach rechts / links', -250.0, 250.0, 0.5, when=lambda d: d.get('pos') == 'free'),
    _sl('dy', 'Nach oben / unten', -250.0, 250.0, 0.5, when=lambda d: d.get('pos') == 'free'),
    _sl('s_rot', 'Drehung', -90.0, 90.0, 1.0, unit='°'),
    _hd('Kante'), _ch('edge', [('none', 'Keine'), ('round', 'Rund'), ('chamfer', 'Fase')], 3, rebuild=True),
    _sl('l_edge', 'Größe am Großbuchstaben', 0.0, 20.0, 0.05, nd=2, when=lambda d: _BL_EDGE(d) and d.get('join') != 'in'),
    _sl('l_edge', 'Größe (gemeinsame Außenkante)', 0.0, 20.0, 0.05, nd=2, when=lambda d: _BL_EDGE(d) and d.get('join') == 'in'),
    _sl('s_edge', 'Größe an der Schrift', 0.0, 10.0, 0.05, nd=2, when=lambda d: _BL_EDGE(d) and d.get('join') != 'in'),
    _nt('Schmale Striche werden oben voll rund, breite bekommen eine runde Kante. Liegt die Vorderseite auf der Druckplatte, druckt eine Fase '
        'sauberer als eine Rundung.', when=_BL_EDGE),
    _hd('Lose Teile'), _ck('link', 'Lose Teile verbinden (i-Punkt, Umlaute, einzelne Buchstaben)', rebuild=True),
    _sl('link_w', 'Breite der Stege', 0.8, 8.0, 0.05, nd=2, when=lambda d: bool(d.get('link'))),
    _hd('Magnete (Rückseite)'), _ck('mag_on', 'Aussparungen für Magnete', rebuild=True),
    dict(t='button', label='Magnet wählen …', act='_mech_magnet', when=_BL_MAG),
    _ch('mag_form', [('round', 'Rund'), ('square', 'Quadrat'), ('bar', 'Balken')], 3, rebuild=True, when=_BL_MAG),
    _sl('mag_a', 'Länge / Durchmesser', 1.0, 80.0, 0.1, nd=2, when=_BL_MAG), _sl('mag_b', 'Breite', 1.0, 80.0, 0.1, nd=2, when=lambda d: _BL_MAG(d) and d.get('mag_form') == 'bar'),
    _sl('mag_h', 'Höhe des Magneten', 0.3, 30.0, 0.1, nd=2, when=_BL_MAG), _sl('mag_tol', 'Toleranz der Aussparung (je Seite)', 0.0, 1.0, 0.01, nd=2, when=_BL_MAG),
    _sl('mag_n', 'Anzahl', 1, 12, 1, nd=0, unit='', when=_BL_MAG),
]
TOL_KIND['bigletter'] = 'pin'
TOL_HINT['pin'] = ('Um so viel ist das Loch weiter als der Stift (Schlüsselweite) und die Vertiefung für die Schrift weiter als die Schrift. 0.15 mm passt für '
                   'einen gut eingestellten Drucker; mehr, wenn sich die Stifte nicht eindrücken lassen.')


# ------------------------------------------------------------------ Wuerfel (seit 0.183.0, Rechnung hc.dicecalc)
DEF['dice'] = dict(kind='d6', size=20.0, round=1.5, form='edge', face6='pips', ten='0', hand='west', pip_d=0.0, pip_a=0.0, num_s=85.0, depth=0.0, ink='deep',
                   load=False, fav=6, power=100.0, color='#27b5b0', color2='#f0f0f0')
HELP['dice'] = ('Spielwürfel mit Augen oder Zahlen und die Würfel für Rollenspiele: W4 bis W30 oder gleich der ganze Satz. Auf Wunsch gezinkt für '
                'Zaubertricks: dann fällt eine Zahl deiner Wahl häufiger.')
PRINT['dice'] = ('Ohne Stützen drucken, so wie er auf der Platte liegt. Gezinkte Würfel immer mit 100 % Füllung, sonst wirkt der Hohlraum nicht; dunkles '
                 'Material verrät ihn weniger. Mehrere Würfel in einem Teil trennt „Objekte separieren“.')
_DI = lambda *k: (lambda d: d.get('kind') in k)     # noqa: E731
_DI_PIPS = lambda d: d.get('kind') in ('d6', 'set') and d.get('face6') == 'pips'     # noqa: E731
_DI_NUM = lambda d: d.get('kind') != 'd6' or d.get('face6') not in ('pips', 'blank')     # noqa: E731
_DI_MARK = lambda d: d.get('kind') != 'd6' or d.get('face6') != 'blank'     # noqa: E731
_DI_LOAD = lambda d: dic.can_load(d) and bool(d.get('load'))     # noqa: E731
FIELDS['dice'] = [
    _hd('Würfel'), _ch('kind', dic.KINDS, 4, rebuild=True, first=True), _nt(lambda d: T(dic.ABOUT[d['kind']])),
    _sl('size', 'Größe (von Fläche zu Fläche)', 8.0, 120.0, 0.5, nd=2, when=lambda d: d.get('kind') not in ('d4', 'set')),
    _sl('size', 'Höhe', 8.0, 120.0, 0.5, nd=2, when=_DI('d4')),
    _sl('size', 'Größe des W6 (die anderen passend dazu)', 8.0, 120.0, 0.5, nd=2, when=_DI('set')),
    _ch('form', dic.FORMS, 2, rebuild=True, when=_DI('d6')),
    _sl('round', 'Rundung der Kanten', 0.0, 12.0, 0.1, nd=2),
    _hd('Beschriftung'),
    _ch('face6', dic.FACE6, 3, rebuild=True, when=_DI('d6')),
    _ch('ten', dic.TENS, 2, rebuild=True, when=_DI('d10', 'set')),
    _ch('hand', dic.HANDS, 2, rebuild=True, when=lambda d: d.get('kind') == 'd6' and d.get('face6') in ('pips', 'num')),
    _nt('Westlich: 1, 2 und 3 laufen gegen den Uhrzeigersinn um ihre gemeinsame Ecke. Asiatisch: im Uhrzeigersinn.',
        when=lambda d: d.get('kind') == 'd6' and d.get('face6') in ('pips', 'num')),
    _sl('pip_d', 'Durchmesser der Augen (0 = von selbst)', 0.0, 40.0, 0.1, nd=2, when=_DI_PIPS),
    _sl('pip_a', 'Abstand der äußeren Augen, Mitte zu Mitte (0 = von selbst)', 0.0, 100.0, 0.1, nd=2, when=_DI_PIPS),
    _sl('num_s', 'Größe der Zahlen', 40.0, 100.0, 1.0, nd=0, unit='%', when=_DI_NUM),
    _sl('depth', 'Tiefe (0 = von selbst)', 0.0, 5.0, 0.05, nd=2, when=_DI_MARK),
    _ch('ink', dic.INKS, 2, rebuild=True, when=_DI_MARK),
    _hd('Gezinkt (für Zaubertricks)', when=dic.can_load),
    _ck('load', 'Eine Zahl fällt häufiger', rebuild=True, when=dic.can_load),
    _sl('fav', 'Diese Zahl bevorzugen', 0, 90, 1, nd=0, unit='', when=_DI_LOAD, range=dic.fav_range,
        note='Muss auf dem Würfel stehen (W10 (00-90): Zehnerschritte)'),
    _sl('power', 'Stärke', 10.0, 100.0, 5.0, nd=0, unit='%', when=_DI_LOAD),
    _nt('Unter dieser Zahl entsteht ein Hohlraum, also ist die Seite leichter und liegt öfter oben. Er wird auf dieser Zahl gedruckt; mit „X-Ray“ siehst du '
        'hinein. Ein Trick für Freunde, nicht zum Betrügen.', when=_DI_LOAD),
    _hd('Farben'), dict(t='color', k='color', label='Farbe des Würfels'),
    dict(t='color', k='color2', label='Farbe der Augen und Zahlen', when=lambda d: _DI_MARK(d) and d.get('ink') == 'fill'),
]


# ------------------------------------------------------------------ Relief aus Bild (seit 0.184.0, Rechnung hc.reliefcalc)
DEF['relief'] = dict(kind='pos', img='', img_name='', width=100.0, look='form', rise=15.0, puff=50.0, close=True, carve=1.0, near=0.0, brim=6.0, ink=1.0, faint=40.0, back=2.0, depth=3.0, bg='flat', bg_tol=12.0, bg_in=False, speck=2.0, lift=25.0, smooth=0.4,
                     detail=30.0, steep=70.0, outline='rect', corner=0.0, margin=3.0, stand='plate', thick=5.0, foot=25.0, lean=3.0, lay_p='one', lay_n='flat',
                     wall=5.0, floor=2.0, wall_n=3.0, sil_wall=8.0, sil_floor=8.0, mark=2.0, fill_text=True, density=1.1, draft=5.0, color='#f2b632', fine=2,
                     im_rot=0, im_flip=False, im_crop_l=0.0, im_crop_r=0.0, im_crop_t=0.0, im_crop_b=0.0, im_auto=True, im_bright=0.0, im_contrast=0.0,
                     im_gamma=1.0, im_invert=False, im_levels=0, im_blur=0.0)
SLOW = {'relief'}                               # rechnet laenger: beim Einfuegen kommt erst ein grobes Teil (quick_obj)
# bei manchen Einstellungen 0.1 - 4.5 s: rechnet im Fenster von Anfang an der Hilfsprozess, die uebrigen erst, wenn es sich lohnt (hc.mechmode)
SCHWER = SLOW | {'worm', 'hypoid', 'bigletter', 'screw', 'nut', 'planet', 'screwgear', 'rack', 'belt', 'pulley', 'dice', 'vase', 'stir'}
HELP['relief'] = ('Aus einem Bild wird ein Relief zum Gießen. Die Figur steht räumlich heraus, alles dahinter bleibt flach. „Positive Form“ gießt du direkt mit Gips aus, mit der '
                  '„Negativen Form“ machst du dir zuerst eine biegsame Form aus Silikon.')
PRINT['relief'] = ('Liegend drucken, ohne Stützen, mit 0.08 bis 0.12 mm Schichthöhe: So werden die Stufen im Relief fein. Zum Gießen auf „Info“ '
                   'klicken. Form und Keil trennt „Objekte separieren“.')
_RL = lambda *k: (lambda d: d.get('kind') in k)     # noqa: E731
_RL_FORM = _RL('pos', 'neg')
_RL_LOOK = lambda *k: (lambda d: d.get('look') in k)     # noqa: E731
_RL_FIG = lambda d: d.get('bg') == 'flat' or d.get('outline') == 'motif'     # noqa: E731
_RL_RECT = lambda d: d.get('outline') == 'rect'     # noqa: E731
_RL_STAND = lambda d: d.get('outline') == 'rect' and d.get('stand') == 'stand'     # noqa: E731
FIELDS['relief'] = [
    _hd('Art der Form'), _ch('kind', rlf.KINDS, 3, rebuild=True), _nt(lambda d: T(rlf.ABOUT[d['kind']])),
    _hd('Bild'),
    dict(t='button', label='Bild wählen …', act='vase_img_pick'),
    dict(t='button', label='Bild bearbeiten …', act='vase_img_edit', when=lambda d: bool(d.get('img'))),
    dict(t='button', label='Leeren Rand abschneiden', act='relief_trim', when=lambda d: bool(d.get('img')) and d.get('bg') == 'flat'),
    _nt(lambda d: (T('Bild: %s') % d['img_name']) if d.get('img') else T('Noch kein Bild gewählt, darum zeigt das Beispiel die HoneyCAD-Biene.')),
    _nt('Das Bild ist zugeschnitten. Ändern kannst du das unter „Bild bearbeiten“.',
        when=lambda d: bool(d.get('img')) and any(d.get('im_crop_' + s) for s in 'lrtb')),
    _sl('width', 'Breite des Bildes', 20.0, 400.0, 1.0, nd=1),
    _hd('Relief'), _ch('look', rlf.LOOKS, 3, rebuild=True), _nt(lambda d: T(rlf.ABOUT_LOOK[d['look']])),
    _nt(rlf.ai_text, when=_RL_LOOK('form', 'scene')),
    _ck('close', 'Die KI sieht genauer hin (mehr echte Einzelheiten)', when=_RL_LOOK('form', 'scene')),
    _nt(rlf.CLOSE_TEXT, when=_RL_LOOK('form', 'scene')),
    _sl('rise', 'Figur steht heraus um', 2.0, 60.0, 0.5, nd=2, when=_RL_LOOK('form')),
    _sl('rise', 'Höhe des Reliefs', 2.0, 60.0, 0.5, nd=2, when=_RL_LOOK('scene')),
    _sl('depth', 'Tiefe (Reliefhöhe)', 0.4, 15.0, 0.1, nd=2, when=_RL_LOOK('tone')),
    _sl('carve', 'Feine Formen herausheben', 0.0, 8.0, 0.1, nd=2, when=lambda d: d.get('look') in ('form', 'scene') and d.get('close')),
    _sl('ink', 'Details herausheben', 0.0, 6.0, 0.1, nd=2, when=_RL_LOOK('form', 'scene')),
    _sl('faint', 'Schwache Details verstärken', 0.0, 100.0, 5.0, nd=0, unit='%', when=_RL_LOOK('form', 'scene')),
    _nt(rlf.size_text, when=lambda d: rlf.size_text(d) != ''),
    dict(t='button', label='Details an die Breite anpassen', act='relief_fit', when=lambda d: d.get('look') in ('form', 'scene')),
    _nt('Viele kleine Einzelheiten im Bild? 8 bis 10 mm Höhe und 1.5 bis 2.5 mm Details zeigen dann mehr als eine hohe Figur.',
        when=_RL_LOOK('form', 'scene')),
    _sl('puff', 'Wölbung', 0.0, 200.0, 5.0, nd=0, unit='%', when=_RL_LOOK('form', 'scene')),
    _nt('0 % = so, wie die KI es schätzt. Mehr hebt Rundungen wie Nase, Wangen und Arme stärker heraus und macht große Stufen kleiner.',
        when=_RL_LOOK('form', 'scene')),
    _sl('brim', 'Kanten der Figur abrunden', 0.0, 25.0, 0.5, nd=1, when=_RL_LOOK('form')),
    _sl('back', 'Flaches Relief rundherum', 0.0, 10.0, 0.1, nd=2, when=_RL_LOOK('form')),
    _sl('near', 'Grenze der Figur (minus = mehr gehört dazu)', -100.0, 100.0, 5.0, nd=0, unit='%', when=_RL_LOOK('form')),
    _sl('lift', 'Motiv hebt sich ab um', 0.0, 90.0, 5.0, nd=0, unit='%', when=lambda d: d.get('look') == 'tone' and d.get('bg') == 'flat'),
    _sl('detail', 'Feine Zeichnung betonen', 0.0, 100.0, 5.0, nd=0, unit='%', when=_RL_LOOK('tone')),
    _ck('im_invert', 'Dunkel wird hoch (statt hell)'),
    _sl('smooth', 'Rauschen glätten', 0.0, 3.0, 0.05, nd=2),
    _hd('Hintergrund'),
    _ch('bg', rlf.BG, 2, rebuild=True),
    _nt('Der einfarbige oder durchsichtige Hintergrund wird zur glatten Platte, und das Motiv steht davor. Gut für Figuren und Logos.', when=lambda d: d.get('bg') == 'flat'),
    _nt('Auch der Hintergrund wird zum Relief. Gut für Fotos und Landschaften.', when=lambda d: d.get('bg') != 'flat'),
    _sl('bg_tol', 'Hintergrund: erlaubter Farbunterschied', 1.0, 50.0, 1.0, nd=0, unit='%', when=_RL_FIG),
    _ck('bg_in', 'Auch eingeschlossene Stellen sind Hintergrund', when=_RL_FIG),
    _sl('speck', 'Kleine Flecken weglassen bis', 0.0, 100.0, 0.5, nd=1, unit='mm²', when=_RL_FIG),
    _hd('Umriss'), _ch('outline', rlf.OUTLINES, 3, rebuild=True),
    _sl('corner', 'Ecken abrunden', 0.0, 100.0, 0.5, nd=1, when=lambda d: _RL_RECT(d) and not _RL_STAND(d)),
    _sl('margin', 'Rand um das Motiv', 0.5, 40.0, 0.5, nd=1, when=lambda d: d.get('outline') == 'motif'),
    _hd('Platte hinter dem Relief'), _ch('stand', rlf.STANDS, 2, rebuild=True, when=_RL_RECT),
    _sl('thick', 'Dicke der Platte (Rand über dem Bild)', 1.0, 60.0, 0.5, nd=2, when=lambda d: not _RL_STAND(d)),
    _sl('thick', 'Dicke oben', 1.0, 60.0, 0.5, nd=2, when=_RL_STAND),
    _sl('foot', 'Dicke unten (Standfläche)', 5.0, 120.0, 0.5, nd=2, when=_RL_STAND),
    _sl('lean', 'Neigung nach hinten', 0.0, 20.0, 0.5, nd=1, unit='°', when=_RL_STAND),
    _nt('Unten dicker als oben: So steht das fertige Bild von selbst. Ab wann es kippt, steht unter der Vorschau.', when=_RL_STAND),
    _ch('lay_p', rlf.LAYS, 2, rebuild=True, when=lambda d: _RL_STAND(d) and d.get('kind') == 'pos'),
    _ch('lay_n', rlf.LAYS, 2, rebuild=True, when=lambda d: _RL_STAND(d) and d.get('kind') == 'neg'),
    _nt('Boden schräg: ein Teil, das beim Gießen gerade steht. Mit Keil: Das Bild wird waagerecht gedruckt und dadurch glatter; zum Gießen kommt die Form auf '
        'den Keil, mit der flachen Seite an den Anschlag.', when=lambda d: _RL_STAND(d) and d.get('kind') == 'pos'),
    _nt('Mit Keil brauchst du deutlich weniger Silikon: Es ist dann überall gleich dick. Zum Gießen kommt die Silikonform auf den Keil, damit der Gips '
        'gerade steht.', when=lambda d: _RL_STAND(d) and d.get('kind') == 'neg'),
    _hd('Kasten', when=_RL_FORM),
    _sl('wall', 'Breite des Rahmens', 1.2, 40.0, 0.5, nd=2, when=_RL('pos')),
    _sl('wall_n', 'Wand des Kastens', 1.2, 20.0, 0.2, nd=2, when=_RL('neg')),
    _sl('floor', 'Boden an der dünnsten Stelle', 0.8, 20.0, 0.2, nd=2, when=_RL_FORM),
    _sl('sil_wall', 'Silikon am Rand', 3.0, 40.0, 0.5, nd=1, when=_RL('neg')),
    _sl('sil_floor', 'Silikon über dem Bild', 3.0, 40.0, 0.5, nd=1, when=_RL('neg')),
    _nt('Der Hersteller Smooth-On rät zu rund 1 cm. 8 mm sparen Silikon und reichen, wenn die Form flach aufliegt.', when=_RL('neg')),
    _hd('Füllmenge', when=_RL_FORM),
    _sl('mark', 'Markierung innen: so weit unter dem Rand', 0.0, 10.0, 0.5, nd=2, when=_RL_FORM),
    _nt('Innen läuft eine kleine Stufe rundherum: höchstens bis dorthin gießen, dann hat die Platte genau ihre eingestellte Dicke. 0 = ohne Stufe, bis zum Rand.',
        when=_RL_FORM),
    _ck('fill_text', 'Füllmenge außen aufdrucken', when=_RL_FORM),
    _nt('Steht vorn auf der Seite, 0.4 mm erhaben, mit etwas Reserve für Reste im Becher.', when=_RL('pos')),
    _nt('Außen steht das Silikon in Gramm. Innen steht, wie viel später in die Silikonform kommt: Die Zahl drückt sich in ihre Seite ein.', when=_RL('neg')),
    _sl('density', 'Dichte des Silikons', 0.5, 3.0, 0.01, nd=2, unit='g/cm³', when=_RL('neg')),
    _hd('Aus der Form lösen'),
    _sl('draft', 'Schräge der Seiten', 0.0, 20.0, 0.5, nd=1, unit='°'),
    _sl('steep', 'Steilste Flanke im Relief', 45.0, 85.0, 1.0, nd=0, unit='°'),
    _nt('Aus einer starren Form kommt der Guss nur heraus, wenn sich alles nach oben öffnet: 3 bis 5° an den Seiten. Weniger steile Flanken lösen sich '
        'leichter, das Bild wird dafür weicher.'),
]
EXTRA['relief'] = [f for f in EXTRA['vase'] if f.get('k') in ('im_rot', 'im_flip', 'im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b', 'im_auto', 'im_bright', 'im_contrast',
                                                             'im_gamma', 'im_levels') or f.get('text') in ('Zuschnitt', 'Helligkeit')]
EXTRA['relief'].insert(-1, _nt('Bei den Details und im flachen Relief wird Helles hoch, Dunkles bleibt tief. Mit „Mitteltöne“ bekommen dunkle oder helle Bereiche mehr Tiefe.'))
EXTRA['relief'].append(_nt('Stufen machen aus dem Bild wenige klare Ebenen.'))


class _TooBig(Exception):
    pass


# ------------------------------------------------------------------ Generatoren aus Add-ons (AddonAPI.add_generators, seit 0.193.0)
# Stil -> Beschreibung. Pflicht: style, label, defaults, help, print, fields, calc(d) -> wie _calc. Frei: extra (Felder des Bild-Fensters), sets (Namen aus
# _MENGEN), tol_used(d), with_image(d, Datei), on_change(d, Schluessel, Wert, vorher) -> (d, neu aufbauen?), norm(d), image_fields (Bild-Fenster),
# view_keys (Werte, die nur die Anzeige aendern, z. B. das Licht), views [(Schluessel, Text)], scene(res, Ansicht) -> dict wie mechmode._mech_show, info
EXTERN = {}
_MENGEN = dict(grouped=GROUPED, multicolor=MULTICOLOR, self_layout=SELF_LAYOUT, no_tol=NO_TOL, slow=SLOW, heavy=SCHWER, single=SINGLE)


def anmelden(spec, addon, quelle=None):
    """Generator eines Add-ons aufnehmen. addon = Ordnername (steht in jedem Teil: so findet HoneyCAD es wieder), quelle = (Ordner, Modul)
    fuer den Hilfsprozess"""
    st = spec['style']
    if st in DEF and st not in EXTERN:
        raise ValueError('Generator "%s" gibt es schon' % st)
    abmelden(st)
    EXTERN[st] = dict(spec, addon=addon, quelle=quelle)
    DEF[st], HELP[st], PRINT[st], FIELDS[st] = dict(spec['defaults'], addon=addon), spec['help'], spec['print'], spec['fields']
    EXTRA[st] = spec.get('extra') or []
    STYLES.append((st, spec['label']))
    for k in spec.get('sets') or ():
        _MENGEN[k].add(st)


def abmelden(style):
    if EXTERN.pop(style, None) is None:
        return
    for w in (DEF, HELP, PRINT, FIELDS, EXTRA):
        w.pop(style, None)
    STYLES[:] = [s for s in STYLES if s[0] != style]
    for m in _MENGEN.values():
        m.discard(style)
    _LAST.clear()


def fremd(o):
    """Teil eines Generators, den es gerade nicht gibt (Add-on aus oder fehlt) -> (Stil, Ordnername des Add-ons oder ''), sonst None"""
    try:
        d = json.loads(o.params['mech'])
        return None if d['style'] in DEF else (str(d['style']), str(d.get('addon') or ''))
    except Exception:   # noqa
        return None


def quelle(style):
    return (EXTERN.get(style) or {}).get('quelle')


def _schluessel(d):
    """Woran ein Ergebnis wiedererkannt wird: alle Einstellungen ausser denen, die nur die Anzeige betreffen"""
    nur = (EXTERN.get(d['style']) or {}).get('view_keys')
    return json.dumps({k: v for k, v in d.items() if k not in nur} if nur else d, sort_keys=True)


def default(style):
    return dict(COMMON, style=style, **DEF[style])


def all_fields(st):
    """Alle Einstellungen eines Generators: die des Hauptfensters und die weiterer Fenster (EXTRA, z. B. das Bild der Vase)"""
    return FIELDS[st] + EXTRA.get(st, [])


def limits(f, d):
    """Grenzen und Schritt eines Reglers; f['range'] = sie haengen von anderen Einstellungen ab (Wuerfel: die Zahlen, die darauf stehen)"""
    return f['range'](d) if f.get('range') else (f['lo'], f['hi'], f['step'])


def norm(defn):
    """Einstellungen vervollstaendigen und auf die erlaubten Bereiche bringen"""
    st = (defn or {}).get('style', 'planet')
    if st not in DEF:
        st = 'planet'
    o = default(st)
    if st == 'relief' and 'faint' in defn and 'close' not in defn:        # gespeichert vor 0.188.0: soll so bleiben, wie es ist
        o['close'] = False
    o.update({k: v for k, v in (defn or {}).items() if k in o})
    if 'img' in o:
        o['img'] = o['img'] if isinstance(o['img'], str) else ''
        o['img_name'] = str(o['img_name'])[:80] if o['img'] else ''
    for f in all_fields(st):
        if f['t'] == 'slider':
            try:
                v = float(o[f['k']])
            except Exception:   # noqa
                v = float(default(st)[f['k']])
            lo, hi, step = limits(f, o)
            v = max(lo, min(hi, v))
            if f.get('range'):                                   # nur Werte, die es wirklich gibt
                v = lo + round((v - lo) / step) * step
            o[f['k']] = int(round(v)) if f['nd'] == 0 and f['unit'] == '' else float(v)
        elif f['t'] == 'chips':
            if f['k'] == 'size' and isinstance(o['size'], str):     # Schraubengroesse: M2.5 gilt wie der gespeicherte Name M2,5
                o['size'] = o['size'].replace('.', ',')
            if o[f['k']] not in [i[0] for i in f['items']]:
                o[f['k']] = default(st)[f['k']]
        elif f['t'] == 'check':
            o[f['k']] = bool(o[f['k']])
        elif f['t'] == 'text':                                   # Textfeld (QR-Code): Zeichenkette, begrenzt
            o[f['k']] = str(o[f['k']] if o[f['k']] is not None else '')[:f.get('max', 2000)]
        elif f['t'] == 'font':                                   # Name einer Schrift; leer = die erste vorhandene der Vorschlaege
            o[f['k']] = str(o[f['k']] or '')[:120]
        elif f['t'] == 'color':
            v = str(o[f['k']] or '').lower()
            o[f['k']] = v if len(v) == 7 and v[0] == '#' and all(x in '0123456789abcdef' for x in v[1:]) else DEF[st][f['k']]
    o['tol'] = float(max(TOL_MIN, min(TOL_MAX, float(o['tol']))))
    o['fine'] = int(max(0, min(3, int(o['fine']))))
    if not (isinstance(o.get('color'), str) and o['color'].startswith('#') and len(o['color']) == 7):
        o['color'] = DEF[st]['color']
    if st in EXTERN:
        o['addon'] = EXTERN[st]['addon']
        if EXTERN[st].get('norm'):
            o = EXTERN[st]['norm'](o)
    return o


def with_image(d, path):
    """Bilddatei in die Einstellungen legen (Vase, Relief aus Bild). MechError, wenn sie sich nicht lesen laesst."""
    d = norm(d)
    if d['style'] in EXTERN:
        return norm(EXTERN[d['style']]['with_image'](d, path))
    more = dict(img=vc.image_load(path, alpha=d['style'] == 'relief')[0], img_name=os.path.basename(path))
    if d['style'] == 'vase':
        more['deco'] = 'image'
    else:                                                        # neues Bild: Zuschnitt und Drehung des alten passen nicht mehr
        more.update({k: DEF['relief'][k] for k in ('im_rot', 'im_flip', 'im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b')})
        more['bg'] = 'flat' if rlf.has_background(more['img']) else 'keep'
        al = vc.image_alpha(more['img'])
        if al is not None and float(np.min(al)) < 0.5:           # freigestellt: leerer Rand kostet nur Platz, die Figur wuerde winzig
            more.update(rlf.trim(norm(dict(d, **more))) or {})
    return norm(dict(d, **more))


def preset_size(d, name):
    """Normgroesse uebernehmen: Gewinde, Kopf und Mutter"""
    s = tc.SIZES[name]
    d = dict(d, size=name, d=s['d'], pitch=s['pitch'], nut_s=s['s'], nut_h=s['m'], starts=1, form='iso')
    d['head_d'], d['head_h'] = tc.head_size(s['d'], d.get('head', 'hex'))
    return d


def on_change(d, key, value):
    """Eine Einstellung setzen und abhaengige mitziehen. -> (neue Einstellungen, Fenster neu aufbauen?)"""
    st = d['style']
    again = False
    old = d
    if st in EXTERN:
        d = dict(d, **{key: value})
        if EXTERN[st].get('on_change'):
            d, again = EXTERN[st]['on_change'](d, key, value, old)
        return norm(d), again
    if st == 'holescrew':
        if key == 'size':
            return norm(sh.preset(d, value)), True
        d = dict(d, **{key: value})
        if key in ('head', 'd'):                                  # Kopfform oder freier Durchmesser: Kopf und Mutter passend
            d = sh.fit_dims(d)
            again = True
        return norm(d), again
    if st in ('screw', 'nut'):
        if key == 'size':
            return norm(preset_size(d, value)), True
        d = dict(d, **{key: value})
        if key == 'head':
            d['head_d'], d['head_h'] = tc.head_size(d['d'], value)
            again = True
        if key == 'd':                                           # freier Durchmesser: Kopf und Mutter wachsen mit
            d['head_d'], d['head_h'] = tc.head_size(value, d.get('head', 'hex'))
            d['nut_s'], d['nut_h'] = tc.head_size(value, 'hex')[0], float(round(0.8 * value, 1))
            again = True
        if key == 'form' and value == 'trap' and d['pitch'] < 1.5:
            d['pitch'] = 1.5
            again = True
        return norm(d), again
    d = dict(d, **{key: value})
    if key.endswith('_f') and value == 'slot' and key[:-2] + '_l' in d:         # Schlitz gewaehlt: sinnvolle Laenge vorschlagen
        if float(d[key[:-2] + '_l']) < 1.5 * float(d[key[:-2]]):
            d[key[:-2] + '_l'] = round(2.0 * float(d[key[:-2]]) * 2.0) / 2.0
        again = True
    if st == 'braille':
        if key == 'size_std' and value in br.SIZES:              # Normgroesse gewaehlt: ihre Masse eintragen
            d.update(br.SIZES[value])
            again = True
        elif key in br.SIZE_KEYS and d.get('size_std') in br.SIZES:
            if any(abs(float(d[k]) - br.SIZES[d['size_std']][k]) > 1e-6 for k in br.SIZE_KEYS):
                d['size_std'] = 'own'                            # von Hand geaendert: "Eigene Maße"
                again = True
        return norm(d), again
    if st == 'vase':
        if key == 'shape':                                       # Grundform gewaehlt: ihre Masse eintragen
            d.update(vc.shape_dims(value))
            again = True
        if key == 'pattern' and value != old.get('pattern') and (value in vc.wp.PATTERNS or old.get('pattern') in vc.wp.PATTERNS):
            # Muster aus aller Welt brauchen groessere Felder als die feinen Grundmuster: passende Anzahl rundum vorschlagen
            world = value in vc.wp.PATTERNS
            d['p_count'] = vc.pattern_count(value, d['d_belly']) if world else DEF['vase']['p_count']
            d['p_stretch'], d['p_twist'] = 1.0, 0.0
            d['zone_fade'] = 0.0 if world else DEF['vase']['zone_fade']      # ganze Reihen brauchen keinen weichen Rand
            # Bereich: steht er noch auf "alles" oder auf dem Vorschlag des alten Musters, bekommt ein Band seinen Streifen am Bauch
            was = vc.pattern_band(old.get('pattern'), old) if old.get('pattern') in vc.wp.PATTERNS else None
            untouched = (float(old['zone_lo']) <= 0.01 and float(old['zone_hi']) >= 99.99) or (
                was is not None and abs(float(old['zone_lo']) - was[0]) < 0.6 and abs(float(old['zone_hi']) - was[1]) < 0.6)
            if untouched:
                d['zone_lo'], d['zone_hi'] = (vc.pattern_band(value, d) if world else None) or (0.0, 100.0)
            again = True
        return norm(d), again
    if st == 'pipe':
        if key == 'bend' and value == 'own' and old.get('bend') not in ('none', 'own'):      # weiter vom bisherigen Winkel aus
            d['angle'] = ppc.angle_of(old)
        return norm(d), again
    if st == 'dice':
        if key == 'kind' and value != old['kind']:               # Groesse wie im Satz mitnehmen (W6 20 mm -> W20 25 mm), hoechste Zahl bleibt hoechste
            d['size'] = round(float(old['size']) * dic.REC[value] / dic.REC[old['kind']], 4)
            if float(old['fav']) >= dic.fav_range(old)[1]:
                d['fav'] = dic.fav_range(d)[1]
        if key == 'ten' and value != old['ten'] and int(old['fav']) in (0, 10):
            d['fav'] = 10 if value == '1' else 0
        return norm(d), again
    if st in HOOKS:
        if key == 'screw_d':                                     # Schraube gewaehlt: ueblicher Kopf (doppelter Durchmesser)
            d['head_d'] = round(2.0 * float(value) * 2.0) / 2.0
            again = True
        if key == 'system' and value in hk.PEG_SYSTEMS:          # Lochwand-System: seine Masse eintragen
            d['pitch'], d['hole'], d['hole_form'], d['board_t'] = hk.PEG_SYSTEMS[value]
            again = True
        elif key in ('pitch', 'hole', 'hole_form', 'board_t') and st == 'hk_peg' and d.get('system') != 'own':
            if (d['pitch'], d['hole'], d['hole_form'], d['board_t']) != hk.PEG_SYSTEMS[d['system']]:
                d['system'] = 'own'                              # von Hand geaendert: "Eigene Maße"
                again = True
        return norm(d), again
    if st in SPRINGS:
        if key == 'mat' and value != 'own':                      # Werkstoff gewaehlt: seine Steifigkeit eintragen
            d['emod'] = sp.MAT[value][1]
            again = True
        elif key == 'emod' and d.get('mat') != 'own' and abs(value - sp.MAT[d['mat']][1]) > 0.5:
            d['mat'] = 'own'                                     # von Hand geaendert: "Eigener Wert"
            again = True
        return norm(d), again
    if st == 'bigletter':
        same = ergebnis(old, False)                              # was der letzte Aufbau dieses Teils von selbst gefunden hat
        raw = same['raw'] if same else {}
        if key == 'pos' and value == 'free' and old.get('pos') == 'best':
            d['dx'], d['dy'] = raw['shift'] if same else bgl.found_shift(norm(old))
            again = True
        if key == 'pin_mode' and value == 'own' and old.get('pin_mode') == 'auto' and same and raw.get('pin_size'):
            d['pin_s'] = raw['pin_size']
            again = True
        return norm(d), again
    if st == 'worm' and key == 'module':
        d['d_worm'] = max(d['d_worm'], 4.0 * value)
        again = True
    return norm(d), again


def _calc(d):
    st = d['style']
    if st in EXTERN:
        return EXTERN[st]['calc'](d)
    if st in SPRINGS:
        return sp.spring(d)
    if st in HOOKS:
        return hk.hook(d)
    if st in HINGES:
        return hgc.hinge(d)
    if st in CONNECTORS:
        return snc.connector(d)
    if st == 'hirth':
        return hz.hirth(d)
    if st == 'stir':
        return stc.stir(d)
    if st == 'pipe':
        return ppc.pipe(d)
    if st == 'dice':
        return dic.dice(d)
    if st == 'relief':
        return rlf.relief(d)
    if st == 'bigletter':
        return bgl.build(d)
    if st == 'qr':
        return qg.qr(d)
    if st == 'braille':
        return br.braille(d)
    if st == 'boss':
        return bsc.boss(d)
    if st == 'holescrew':
        return sh.hole(d)
    if st == 'valve':
        return vcap.cap(d)
    if st == 'vase':
        return vc.vase(d)
    if st == 'planet':
        return gc.planetary(dict(d, helix=0.0 if d['tooth'] == 'spur' else d['helix'], herring=d['tooth'] == 'herring'))
    if st == 'rack':
        return gc.rack(dict(d, helix=0.0 if d['tooth'] == 'spur' else d['helix'], herring=d['tooth'] == 'herring'))
    if st == 'screwgear':
        return gc.screwgears(d)
    if st == 'worm':
        return gc.worm(d)
    if st == 'hypoid':
        return gc.hypoid(d)
    if st in ('belt', 'pulley'):
        return bc.drive(d)
    return tc.fastener(d)


def _arrange(parts, layout):
    """-> Liste (Manifold, Farbe, Name): auf z = 0 gestellt, Mitte bei x = y = 0"""
    out = []
    if layout == 'print' and len(parts) > 1:
        x = 0.0
        for p in parts:
            M = p.get('flat') or p['mesh']
            bb = M.bounding_box()
            out.append((M.translate((x - bb[0], -(bb[1] + bb[4]) / 2.0, -bb[2])), p['color'], p['name']))
            x += (bb[3] - bb[0]) + 4.0
    else:
        zmin = min(p['mesh'].bounding_box()[2] for p in parts)
        out = [(p['mesh'].translate((0.0, 0.0, -zmin)), p['color'], p['name']) for p in parts]
    lo = [min(m.bounding_box()[i] for m, _c, _n in out) for i in range(3)]
    hi = [max(m.bounding_box()[i + 3] for m, _c, _n in out) for i in range(3)]
    sx, sy = -(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0
    return [(m.translate((sx, sy, 0.0)), c, n) for m, c, n in out], (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])


_LAST = {}                                                       # das letzte Ergebnis 'hier' (build) und 'neben' (uebernimm): (Schluessel, Ergebnis)
DAUER = {}                                                       # Generator -> so lange (s) brauchte sein letzter Aufbau hier
KANTEN = 20000                                                   # bis zu so vielen Dreiecken zeigt die Vorschau Kanten


def build(defn=None):
    """-> dict(mesh, n (Dreiecke), parts [(Manifold, Farbe, Name)], size, notes, facts, defn, fine_used, raw)"""
    d = norm(defn)
    key = _schluessel(d)
    alt = _LAST.get('hier')
    if alt is not None and alt[0] == key:                        # Vorschau und Entwurf fragen dasselbe nacheinander ab
        return alt[1]
    t0 = time.perf_counter()
    res = None
    for fine in range(d['fine'], -1, -1):
        r = _calc(dict(d, fine=fine))
        if not r['parts']:
            raise MechError(T('Es ist kein Teil gewählt.'))
        if sum(p['mesh'].num_tri() for p in r['parts']) <= MAX_TRIS or fine == 0:
            res = r
            res['fine_used'] = fine
            break
    for p in res['parts']:
        if p['mesh'].is_empty() or p['mesh'].status() != mf.Error.NoError:
            raise MechError(T('Das Teil „%s“ ließ sich mit diesen Maßen nicht aufbauen.') % p['name'])
    parts, size = _arrange(res['parts'], 'mesh' if d['style'] in SELF_LAYOUT else d.get('layout', 'mesh'))
    notes = list(res.get('notes') or [])
    if res['fine_used'] < d['fine']:
        notes.append(T('Feinheit auf „%s“ gesenkt (sonst über %d Dreiecke).') % (T(dict(FINES)[res['fine_used']]), MAX_TRIS))
    mesh = mf.Manifold.compose([m for m, _c, _n in parts])
    out = dict(mesh=mesh, n=mesh.num_tri(), parts=parts, size=size, notes=notes, facts=res.get('facts') or [],
               defn=d, fine_used=res['fine_used'], raw=res)
    _LAST['hier'] = key, out
    DAUER[d['style']] = time.perf_counter() - t0
    return out


# ---------------------------------------------------------------- im Hilfsprozess rechnen (hc.rechner, seit 0.191.0)
class Leicht(tuple):
    """Ein Teil aus dem Hilfsprozess: (Ecken, Dreiecke), E = seine Kanten fuer die Vorschau. Einen Manifold daraus zu machen kostete im
    Fenster 25 ms je 100 000 Dreiecke, und dort braucht ihn niemand."""
    E = None

    def bounding_box(self):
        return tuple(self[0].min(0).tolist() + self[0].max(0).tolist())


def _leicht(x, kanten):
    from . import preview3d as p3
    if isinstance(x, mf.Manifold):
        r = Leicht(p3.mesh_of(x))
        r.E = p3.feature_edges(*r) if kanten else None
        return r
    if isinstance(x, dict):
        return {k: _leicht(v, kanten) for k, v in x.items()}
    return type(x)(_leicht(v, kanten) for v in x) if isinstance(x, (list, tuple)) else x


def auftrag(d, sprache, woher=None):
    """Im Hilfsprozess: wie build, Koerper als Leicht, dazu das Netz fuer den Entwurf (netze). Geht es nicht: die Meldung (Text).
    woher = quelle() eines Generators aus einem Add-on: sein Rechenteil wird beim ersten Auftrag geladen"""
    if i18n.LANG != sprache:
        i18n.setze(sprache)
    if woher is not None and d['style'] not in DEF:
        from . import addons
        addons.load_generators(*woher)
    try:
        res = build(d)
    except MechError as ex:
        return str(ex)
    netze(res)
    return _leicht(dict(res, mesh=None, raw={k: res['raw'][k] for k in ('asm', 'grip3d', 'shift', 'pin_size', 'licht') if k in res['raw']}), res['n'] < KANTEN)


def uebernimm(res):
    """Ergebnis des Hilfsprozesses: make_obj nimmt es, statt noch einmal zu rechnen. None: vergessen"""
    if res is None:
        _LAST.pop('neben', None)
    else:
        _LAST['neben'] = _schluessel(res['defn']), res


def ergebnis(defn=None, rechnen=True):
    """Wie build, auch aus dem Hilfsprozess. rechnen=False: nur, was schon da ist, sonst None"""
    key = _schluessel(norm(defn))
    for k, res in list(_LAST.values()):
        if k == key:
            return res
    return build(defn) if rechnen else None


def tri_array(M):
    """Dreiecksfeld (n, 3, 3) des Netzes fuer die Ablage. Wo sich facettierte Flaechen schneiden (Fase am Sechskant, Gewindeende),
    bleiben vereinzelt Dreiecke, deren Ecken in einfacher Genauigkeit - so schreibt eine STL - zusammenfallen. Die Ecken werden
    deshalb auf einfache Genauigkeit gebracht und verschweisst; Dreiecke ohne Flaeche fallen weg. Das Netz bleibt geschlossen."""
    from .bigmesh import uniq_f32
    m = M.to_mesh()
    V, F = np.asarray(m.vert_properties, dtype=np.float32)[:, :3], np.asarray(m.tri_verts, dtype=np.int64)
    first, inv = uniq_f32(V)
    F = inv[F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    U = V[first].astype(np.float64)
    return U[_no_flat(U, F)]


def _no_flat(U, F, eps=2e-7, rounds=8):
    """Dreiecke ohne Flaeche, deren drei Ecken auf einer Geraden liegen (entstehen, wo vereinigte Koerper genau aufeinander liegende
    Flaechen hatten - Ring und Wendel einer Feder - und beim Runden auf einfache Genauigkeit): die lange Kante wird umgeklappt.
    Aus dem flachen Dreieck (a, b, c) mit b zwischen a und c und seinem Nachbarn (a, c, d) werden (a, b, d) und (b, c, d).
    Sonderfaelle: liegt d auf b, fallen beide weg (Ruecken an Ruecken); haengt a oder c nur an drei Dreiecken, faellt diese Ecke
    weg. Das Netz bleibt geschlossen, die Form unveraendert."""
    n = len(U)
    neu = np.arange(len(F))                                      # noch zu pruefen: erst alle, dann nur, was sich geaendert hat
    for _ in range(rounds):
        Pt = U[F[neu]]
        flat = np.linalg.norm(np.cross(Pt[:, 1] - Pt[:, 0], Pt[:, 2] - Pt[:, 0]), axis=1) < eps
        if not flat.any():
            break
        bad, Pt = neu[flat], Pt[flat]
        # Nadeln: zwei Ecken liegen (fast) aufeinander, die dritte weit weg -> die kurze Kante zusammenziehen
        E3 = np.linalg.norm(Pt[:, [1, 2, 0]] - Pt, axis=2)       # Kantenlaengen 0-1, 1-2, 2-0
        kmin = np.argmin(E3, axis=1)
        needle = E3[np.arange(len(bad)), kmin] < 1e-5
        if needle.any():
            remap = np.arange(n)
            for t, k in zip(bad[needle], kmin[needle]):
                u, v = int(F[t][k]), int(F[t][(k + 1) % 3])
                while remap[u] != u:
                    u = int(remap[u])
                while remap[v] != v:
                    v = int(remap[v])
                remap[max(u, v)] = min(u, v)
            for _i in range(8):
                remap = remap[remap]
            G = remap[F]
            da = (G[:, 0] != G[:, 1]) & (G[:, 1] != G[:, 2]) & (G[:, 0] != G[:, 2])
            anders = (G != F).any(1)
            anders[bad] = True
            F, neu = G[da], np.nonzero(anders[da])[0]
            continue
        ecke = np.zeros(n, bool)
        ecke[F[bad]] = True
        rings = np.nonzero(ecke[F].any(1))[0]                    # nur diese koennen an einer Kante der flachen liegen
        Fr = F[rings]
        keys = (Fr.astype(np.int64) * n + Fr[:, [1, 2, 0]]).ravel()       # gerichtete Kante von Ecke k nach k + 1
        order = np.argsort(keys, kind='stable')
        ks = keys[order]
        dead = np.zeros(len(F), bool)
        new, new_e = [], set()

        def find(u, v):
            """lebendes Dreieck mit der gerichteten Kante u -> v -> (Nummer, dritte Ecke) oder (-1, -1)"""
            key = u * n + v
            q = int(np.searchsorted(ks, key))
            while q < len(ks) and ks[q] == key:
                t2 = int(rings[int(order[q]) // 3])
                if not dead[t2]:
                    return t2, int(F[t2][(int(order[q]) % 3 + 2) % 3])
                q += 1
            return -1, -1

        def add(*tris):
            for x, y, z in tris:
                new.append((x, y, z))
                new_e.update(((x, y), (y, z), (z, x)))

        for t in bad:
            if dead[t]:
                continue
            tri = F[t]
            ln = [float(np.linalg.norm(U[tri[(k + 1) % 3]] - U[tri[k]])) for k in range(3)]
            k = int(np.argmax(ln))
            c, a, b = int(tri[k]), int(tri[(k + 1) % 3]), int(tri[(k + 2) % 3])     # lange Kante c -> a, b liegt dazwischen
            if any(e in new_e for e in ((a, c), (b, a), (c, b))):        # ein Nachbar wurde in dieser Runde schon umgebaut
                continue
            nt, d = find(a, c)                                           # der Nachbar an der langen Kante: (a, c, d)
            if nt < 0 or nt == t:
                continue
            n1, e1 = find(b, a)                                          # Nachbarn an den beiden kurzen Kanten
            n2, e2 = find(c, b)
            if d == b:                                                   # zwei flache Dreiecke Ruecken an Ruecken
                dead[t] = dead[nt] = True
            elif n1 >= 0 and n2 >= 0 and e1 == d and e2 == d and len({t, nt, n1, n2}) == 4:
                dead[[t, nt, n1, n2]] = True                             # flache geschlossene Tasche
            elif n1 >= 0 and e1 == d and n1 not in (t, nt):              # a haengt nur an drei Dreiecken
                dead[[t, nt, n1]] = True
                add((b, c, d))
            elif n2 >= 0 and e2 == d and n2 not in (t, nt):              # c haengt nur an drei Dreiecken
                dead[[t, nt, n2]] = True
                add((a, b, d))
            elif find(b, d)[0] >= 0 or find(d, b)[0] >= 0 or (b, d) in new_e or (d, b) in new_e:
                continue                                                 # die neue Kante gaebe es doppelt - stehen lassen
            else:
                dead[t] = dead[nt] = True
                add((a, b, d), (b, c, d))
        if not dead.any():
            break
        anders = np.zeros(len(F), bool)
        anders[bad] = True
        neu = np.concatenate([np.nonzero(anders[~dead])[0], int((~dead).sum()) + np.arange(len(new))])
        F = np.vstack([F[~dead], np.asarray(new, dtype=F.dtype).reshape(-1, 3)])
    return F


def label(style):
    return dict(STYLES).get(style, 'Generator')


def tol_used(d):
    """Wirkt die Toleranz bei diesen Einstellungen? (sonst zeigt das Fenster sie nicht)"""
    if (EXTERN.get(d['style']) or {}).get('tol_used'):
        return bool(EXTERN[d['style']]['tol_used'](d))
    return d['style'] not in NO_TOL and (d['style'] != 'bigletter' or d['join'] == 'pins') and (d['style'] != 'stir' or d['build'] == 'split')


def is_hole(d):
    """Ist das Ergebnis ein Loch-Objekt (Ausschnitt-Werkzeug)?"""
    return d['style'] in HOLE_STYLES or (d['style'] in CONNECTORS and d['parts'] == 'cut')


def keep_hole(new, old_defn, old_hole):
    """Beim Bearbeiten: ein Loch bleibt ein Loch und ein festes Teil fest (Wahl des Nutzers), ausser die Einstellung selbst wechselt es"""
    return is_hole(new) if is_hole(new) != is_hole(old_defn) else old_hole


def grouped(d):
    """Ablage als Gruppe benannter Teile? (3MF-Export: je Teil ein Filament)"""
    return d['style'] in GROUPED or (d['style'] == 'dice' and d['ink'] == 'fill')


def netze(res):
    """Dreiecke fuer den Entwurf (n, 3, 3), einmal je Ergebnis gerechnet. Liste je Teil, wenn die Teile eigene Objekte werden (grouped) oder
    ihre Farben behalten"""
    if 'tris' not in res:
        d, parts, raw = res['defn'], res['parts'], res['raw']['parts']
        if len(raw) == 1 and raw[0].get('tris') is not None:     # Netz direkt aus einem Raster (Vase): ohne Umweg ueber das Verschweissen
            b0, b1 = raw[0]['mesh'].bounding_box(), parts[0][0].bounding_box()
            res['tris'] = raw[0]['tris'] + np.array([b1[0] - b0[0], b1[1] - b0[1], b1[2] - b0[2]])
        elif len(parts) > 1 and (d['style'] in MULTICOLOR or grouped(d)):
            res['tris'] = [tri_array(m) for m, _c, _n in parts]
        else:
            res['tris'] = tri_array(res['mesh'])
    return res['tris']


def _make_group(res, name):
    """Jedes Teil als eigenes, benanntes Netz in seiner Farbe, zusammen eine Gruppe (params['mech'] wie bei den anderen Generatoren).
    params['mech_c'] = Mitte des ersten Teils von der Gruppenmitte aus: es bleibt beim Bearbeiten an seiner Stelle."""
    from . import scene as sc
    kids = [sc.mesh_from_array(A, c, n) for A, (_m, c, n) in zip(netze(res), res['parts'])]
    frei = (EXTERN.get(res['defn']['style']) or {}).get('frei')
    g = sc.make_group(kids, frei=bool(frei and frei(res['defn'])))
    if g is None:
        raise MechError(T('Das Teil ließ sich nicht aufbauen.'))
    b = res['parts'][0][0].bounding_box()
    g.name = name or label(res['defn']['style'])
    if res['defn']['style'] == 'dice':                           # bleibt mit seiner Mitte stehen, wie als einzelnes Netz
        g.params = dict(g.params or {}, mech=json.dumps(res['defn']))
        g.pos = [0.0, 0.0, float(g.pos[2])]
        g.touch()
        return g
    g.params = dict(g.params or {}, mech=json.dumps(res['defn']),
                    mech_c='%.5f,%.5f' % ((b[0] + b[3]) / 2.0 - float(g.pos[0]), (b[1] + b[4]) / 2.0 - float(g.pos[1])))
    g.pos = [0.0, 0.0, float(g.pos[2])]
    g.touch()
    return g


def place_like(g, o):
    """Neu gebautes Teil g an die Stelle des alten o: gleiche Drehung und Kippung, die Unterseite des Teils bleibt stehen; bei Gruppen das
    erste Teil (nicht die Mitte der Huelle). Aussparungen (Steckverbinder) behalten ihre Oberseite, die buendig an einer Flaeche sitzt,
    Nuten auch ihr vorderes Ende."""
    def off(q):
        try:
            x, y = (q.params or {}).get('mech_c', '0,0').split(',')
            return float(x), float(y)
        except Exception:   # noqa
            return 0.0, 0.0
    (ox, oy), (nx, ny) = off(o), off(g)
    d, old = get(g), get(o)
    cut = bool(d and old and d['style'] in CONNECTORS and is_hole(d) and is_hole(old))
    s = 0.5 if cut else -0.5
    e = [ox - nx, oy - ny, s * (o.size[2] - g.size[2])]
    if cut and d['style'] == 'cn_slide':
        e[1] = -0.5 * (o.size[1] - g.size[1])
    R = np.asarray(o.rot_mat(), dtype=float)[:3, :3]
    g.pos = [float(p + q) for p, q in zip(o.pos, R @ np.array(e))]
    g.rot = [float(v) for v in o.rot]


def make_obj(defn=None, name=None):
    """Als EIN Netz-Objekt (alle Teile lose darin), Unterseite auf z = 0, Mitte bei x = y = 0. -> (Objekt, ergebnis)"""
    from . import scene as sc
    res = ergebnis(defn)
    if d_anzeige(defn, res['defn']):                             # dieselbe Form, nur anderes Licht
        res = dict(res, defn=norm(defn))
    d = res['defn']
    if grouped(d) and len(res['parts']) > 1:
        return _make_group(res, name), res
    A, farben = netze(res), None
    if isinstance(A, list):                                      # jedes Teil in seiner Farbe (QR: Platte hell, Code dunkel)
        farben = [c for a, (_m, c, _n) in zip(A, res['parts']) for _i in range(len(a))]
        A = np.concatenate(A)
    o = sc.mesh_from_array(A, d['color'], name or label(d['style']), farben)
    o.params = dict(o.params or {}, mech=json.dumps(d))
    o.hole = is_hole(d)                                          # Loch-Schraube, Aussparung eines Steckverbinders: Ausschnitt-Werkzeug
    o.pos = [0.0, 0.0, o.size[2] / 2.0]
    o.touch()
    return o, res


def d_anzeige(defn, alt):
    """Unterscheiden sich die Einstellungen nur in dem, was die Anzeige betrifft?"""
    return alt['style'] in EXTERN and norm(defn) != alt


def quick_obj(defn=None, name=None):
    """Fuer Generatoren in SLOW: sofort ein grobes Teil mit den richtigen Einstellungen; das Fenster rechnet es im Hintergrund fertig
    (params['mech_draft'], siehe hc.mechmode.cmd_mech)."""
    d = norm(defn)
    o, _res = make_obj(dict(d, **((EXTERN.get(d['style']) or {}).get('grob') or dict(look='tone')), fine=0), name)
    o.params = dict(o.params, mech=json.dumps(d), mech_draft=True)
    return o


def is_mech(o):
    return o is not None and getattr(o, 'kind', None) in ('mesh', 'group') and isinstance((o.params or {}).get('mech'), str)


def get(o):
    """Einstellungen eines Generator-Teils (vorher fremd(o) fragen: einen unbekannten Generator kann niemand deuten)"""
    try:
        return norm(json.loads(o.params['mech']))
    except Exception:   # noqa
        return default('planet')
