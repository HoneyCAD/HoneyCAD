# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Stempel (seit 0.130.0): Silikon-Stempel aus Schrift, Logo oder SVG - nach der Vorlage des Nutzers
'stempelkissen_vorlage' (vermessen 2026-12-09, Masse in WISSEN/Stempel.md).

Teile (Farben wie in der Vorlage):
- Giesskasten (rot): Boden und vier Waende. Innen an beiden Stirnwaenden eine Fuellkerbe (0,5 x 0,5 mm, bis zu ihrer Unterkante
  giessen), unten an jeder Wand eine Rastkugel fuer die Motivplatte, oben im Rand Schlitze fuer die Stifte (Fixierkerben),
  aussen die Fuellmenge (Silikon in g aufgerundet + 4, Nutzer) als Schrift; mittig im Boden ein Loch (seit 0.130.1, Nutzer:
  "loch in der mitte ... das ich die platte mit der schrift wieder raus bekomme", vor dem Giessen unten abgeklebt).
- Motivplatte (gelb): liegt im Kasten auf dem Boden; das Motiv (Umriss der gewaehlten Objekte von oben) ist eingraviert, so tief
  wie die Buchstaben des Stempels hoch werden; Mulden fuer die Rastkugeln. Von oben gesehen liest sich die Gravur wie das Motiv -
  so liest sich auch der Abdruck (das Silikon ist der Abguss der Gravur und wird so benutzt, wie es gegossen wurde).
- Stempel (gruen): Platte als Pyramide mit dem Knopf (Profil der Vorlage); unten Grate aus gleichseitigen Dreiecken, 1 mm hoch
  abgeschnitten - unten breiter (Schwalbenschwanz), das Silikon haelt in den Rillen; waagrechte Tunnel fuer die Stifte.
- Stifte (braun): halbrund (flach auf dem Bett gedruckt) und durchgehend (Nutzer: "dann dürften diese auch durchgehend verlaufen
  das man sie reinschieben kann"): durch die Tunnel geschoben liegen sie auf beiden Laengswaenden in den Schlitzen, der Stempel
  haengt so in der Luft ueber der Motivplatte (Graten-Unterkante 'gap' ueber ihr).
- Stempelkissen (grau): nur zum Vergleich (Vorgabe 90 x 50 mm wie das Kissen des Nutzers, Trodat 9051 / Imprint 9071).

Spiel wie in der Vorlage: Unterschied der Masse (Teil kleiner als die Oeffnung, je Seite die Haelfte) - Motivplatte 0,12,
Stempel 0,2 (Vorlage 78,8 in 79), Kugeln 0,2, Stifte 0,2 (Vorlage 3,3 in 3,5).

Seit 0.131.0 zwei Arten (d['kind']): 'parts' = "Verschiedene Teile" (oben, zum Giessen in Silikon) und 'full' = "Vollstaendig"
(zwei Teile direkt gedruckt, z. B. das Unterteil in TPU - ohne Silikon): Unterteil = Trapez mit dem Motiv als Relief unten,
oben eine 45-Grad-Senkung und darunter ein Innengewinde (8 mm, Nutzer); Kopf = groesser und rundlich, 45-Grad-Kegel unten (sitzt
in der Senkung) und Gewindezapfen. Gewinde grob (Steigung 4 mm), Flanken 45 Grad, Grat und Grund flach, Spiel einstellbar.
Fuer beide Arten: Duesen-Info (feinste Stelle des Motivs: reicht 0,4 mm, knapp, braucht 0,2 mm, wie viel groesser).
Eigenes System = Welt beim Zusammenbau: Mitte des Motivs im Ursprung, Kastenboden z = 0."""
import math

import numpy as np

from . import hollow as hw
from . import negmold as nm

mf = hw.mf

SEG = 64
KNOB_SEG = 128
RIDGE_W, RIDGE_H, RIDGE_P = 5.0, 1.0, 7.0   # Grate: unten 5 mm breit, 1 mm hoch, alle 7 mm (Vorlage, gleichseitig)
RIDGE_M = 1.9            # aeusserer Grat so weit vom Rand der Platte (Vorlage)
RIDGE_Y = 0.15           # Grate enden so weit vor den Laengskanten (Vorlage 24,5 von 24,8)
PIN_E = 6.0              # Unterkante der Stifte so hoch ueber der Platte des Stempels (Vorlage)
SLOT_D = 1.0             # so tief liegen die Stifte im Rand des Kastens (Fixierkerben)
PIN_OUT = 1.5            # Stifte ragen so weit ueber die Aussenwand (Vorlage)
PIN_PAIR = 10.0          # Stifte eines Paars so weit auseinander (Vorlage: 11,5 und 21,5 neben der Mitte)
PIN_KNOB = 1.5           # innerster Stift so weit neben dem Knopf (Vorlage)
PIN_COUNTS = (2, 4, 6)
MARK_W = 0.5             # Fuellkerbe 0,5 x 0,5 mm (Vorlage)
MARK_END = 6.0           # Kerbe endet so weit vor den Ecken (Vorlage: 13 von 25 mm)
FILL_EXTRA = 4           # Fuellmenge: Silikon in g aufgerundet + 4 g (Nutzer)
TXT_D = 0.4              # Fuellmenge aussen so hoch erhaben (wie bei der negativen Gussform)
TXT_H_MAX, TXT_H_MIN = 6.0, 2.5
TXT_M = 1.5              # Schrift so weit von Kanten und Schlitzen
MIN_INNER = 12.0         # Kasten innen mindestens so gross (Knopf und Stifte brauchen Platz)
KNOB_CLR = 1.0           # Knopf mindestens so weit von den Waenden
DEPTH_MAX = 6.0
FINE = 0.4               # feinere Stellen des Motivs druckt eine 0,4-mm-Duese nicht sauber
LAY_GAP, LAY_GAP_PIN = 8.0, 4.0
CH_PLATE, CH_PIN = 0.4, 0.3   # Fasen unten an Motivplatte und Stiften (erste Schicht quillt; Platte gleitet ueber die Kugeln)
CH_HOLE = 0.4            # Loch im Boden unten gefast (erste Schicht quillt nicht ins Loch)
HOLE_RIM = 2.0           # um das Loch bleibt so viel Boden bis zur Wand - die Motivplatte liegt ringsum auf
PADS = (('9051', 90.0, 50.0), ('9052', 110.0, 70.0), ('9053', 160.0, 90.0))   # Trodat Classic (Herstellerseite)
COL_BOX, COL_MOTIF, COL_STAMP = '#e8554e', '#f5c542', '#8cc84b'
COL_PIN, COL_PAD, COL_SIL = '#8b5a2b', '#9aa0ab', '#7fc8e8'
COL_HEAD = '#d9a441'
KINDS = ('parts', 'full')
# Vollstaendiger Stempel (seit 0.131.0). Nutzer: "1. Untere seite inklusive trapez aber mit negativem schraubgewinde oben, ca. 8mm
# tiefe. 2. Vergrößerter und ründlicher stempel kopf mit positivem schraubgewinde." - "Das gewinde bitte größer gestalten, nicht
# zu fein, etwas steiler und nicht scharfkantig, damit es keine probleme gibt beim drucken."
TH_LEN = 8.0             # Innengewinde im Unterteil so tief (Nutzer: ca. 8 mm)
TH_FLANK = 45.0          # Flanken gegen die Querebene: senkrecht gedruckt ohne Stuetzen (Recherche: 45 Grad am zuverlaessigsten)
TH_CREST = 0.5           # Grat und Grund flach, nicht scharfkantig
CS_D = 2.0               # Senkung oben im Unterteil (45 Grad): der Kegel des Kopfs sitzt darin - zentriert und liegt auf
SOCK_WALL = 2.5          # so viel Unterteil bleibt mindestens um die Senkung
SOCK_FLOOR = 2.0         # unter der Spitze des Gewindelochs bis zur Stempelflaeche
STUD_SHORT = 0.5         # Gewindezapfen so viel kuerzer als das Innengewinde (es liegt der Kegel auf, nicht der Zapfen)
BASE_CH = 0.4            # Fase an der Druckplatte (Unterteil liegt kopfueber, Oberseite auf dem Bett)
HEAD_ROUND = 0.5         # Rundung vom Kegel in die Kuppel des Kopfs (Anteil des Kegels)
NECK_WAIST = 2.0         # Hals: Taille fuer die Finger hoechstens so tief (Bogen, an den Enden hoechstens ~33 Grad - druckbar)
# Duese (beide Arten, seit 0.131.0). Nutzer: "als info sichtbar hinzufügen, falls eine 0,2mm nozzle benötigt wird ... die
# svg/schrift/text usw.. bemessen ob gedruckt werden kann oder größer muss."
NOZZLES = (0.4, 0.2)
NOZ_LOSS = 0.02          # so viel Flaeche darf beim Oeffnen/Schliessen mit halber Duesenbreite wegfallen (Spitzen, Ecken)
NOZ_TIGHT = 0.75         # ab diesem Anteil der Duesenbreite geht es noch knapp
DEFAULTS = dict(kind='parts', depth=2.0, same_h=True, mirror=False, margin=1.5, m_floor=2.0, gap=2.0, wall=2.0, floor=2.0,
                base_h=23.0, head_d=36.0, head_h=26.0, neck_h=12.0, thread_d=20.0, pitch=4.0, tol_thread=0.4, round_r=1.5,
                hole=True, hole_d=4.0, fill_text=True, density=1.10, fill_mark=True, balls=True, ball_d=2.0, ball_out=0.3,
                knob_d=20.0, knob_h=40.0, n_pins=4, pin_w=3.3,
                tol_m=0.12, tol_s=0.20, tol_ball=0.20, tol_pin=0.20, pad='9051', pad_add=False, layout='print')
LIMITS = dict(depth=(0.3, DEPTH_MAX), margin=(0.5, 20.0), m_floor=(1.0, 5.0), gap=(0.5, 8.0), wall=(1.2, 5.0),
              floor=(1.0, 5.0), hole_d=(2.0, 20.0), density=(0.5, 3.0), base_h=(10.0, 60.0), head_d=(20.0, 70.0),
              head_h=(15.0, 70.0), neck_h=(0.0, 40.0), thread_d=(12.0, 30.0), pitch=(3.0, 6.0), tol_thread=(0.0, 1.0),
              round_r=(0.0, 5.0),
              ball_d=(1.0, 4.0), ball_out=(0.1, 1.5), knob_d=(8.0, 40.0),
              knob_h=(20.0, 80.0), pin_w=(2.0, 6.0), tol_m=(0.0, 1.0), tol_s=(0.0, 1.0), tol_ball=(0.0, 1.0),
              tol_pin=(0.0, 1.0))


class StampError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


def norm(st):
    """Einstellungen vervollstaendigen und in die Grenzen bringen (getippte Werte werden NICHT gerundet)."""
    d = dict(DEFAULTS)
    for k, v in (st or {}).items():
        if k in d:
            d[k] = v
    for k, (lo, hi) in LIMITS.items():
        try:
            d[k] = float(min(hi, max(lo, float(d[k]))))
        except (TypeError, ValueError):
            d[k] = DEFAULTS[k]
    for k in ('same_h', 'mirror', 'hole', 'fill_text', 'fill_mark', 'balls', 'pad_add'):
        d[k] = bool(d[k])
    try:
        n = int(round(float(d['n_pins'])))
    except (TypeError, ValueError):
        n = DEFAULTS['n_pins']
    d['n_pins'] = n if n in PIN_COUNTS else DEFAULTS['n_pins']
    if d['pad'] not in [p[0] for p in PADS]:
        d['pad'] = DEFAULTS['pad']
    if d['layout'] not in ('print', 'assembled'):
        d['layout'] = 'print'
    if d['kind'] not in KINDS:
        d['kind'] = 'parts'
    d['ball_out'] = min(d['ball_out'], d['ball_d'] / 2.0 - 0.05)     # Kugel steht hoechstens fast zur Haelfte vor
    return d


def pad_size(key):
    """Stempelkissen (Breite, Tiefe) in mm"""
    return next(((w, h) for k, w, h in PADS if k == key), (PADS[0][1], PADS[0][2]))


# ------------------------------------------------------------ Motiv
def motif_part(name, M):
    """Ein gewaehltes Objekt als Teil des Motivs: Umriss von oben (Welt), Hoehe, flach? (oben und unten eben: Volumen =
    Umriss x Hoehe, Nutzer: \"oben und unten flach sollten sie natürlich sein\")"""
    if M is None or M.is_empty():
        raise StampError('„%s“ ist kein geschlossener Körper.' % name)
    b = np.asarray(M.bounding_box(), dtype=np.float64)
    cs = M.project()
    A = float(cs.area())
    h = float(b[5] - b[2])
    if A < 1e-6 or h < 1e-6:
        raise StampError('„%s“ hat von oben gesehen keine Fläche.' % name)
    flat = abs(float(M.volume()) - A * h) <= 0.03 * A * h + 1e-6
    return dict(name=name, cs=cs, h=h, flat=flat, area=A)


_FINE_CACHE = {}


def _thin(cs, w):
    """Anteil der Flaeche, die schmaler als w ist: Striche (verschwinden beim Oeffnen mit w/2) und Luecken (laufen beim
    Schliessen zu) -> (Striche, Luecken)"""
    A = float(cs.area())
    if A <= 0:
        return 0.0, 0.0
    J = mf.JoinType.Round
    op = cs.offset(-w / 2.0, J, 2.0, 24).offset(w / 2.0, J, 2.0, 24)
    cl = cs.offset(w / 2.0, J, 2.0, 24).offset(-w / 2.0, J, 2.0, 24)
    return max(0.0, (A - float(op.area())) / A), max(0.0, (float(cl.area()) - A) / A)


def fine_width(cs):
    """Feinste Stelle des Motivs (Strich oder Luecke) in mm: die groesste Breite w, bei der hoechstens NOZ_LOSS der Flaeche
    wegfiele oder zuliefe - einzelne Spitzen und Ecken zaehlen so nicht (gemessen: Mustardo 19,8 mm hoch 0,71; Script MT Bold
    10 mm 0,39; 5 mm 0,20; Arial 3 mm 0,22). Bis 5 mm, auf 0,01 genau; je Umriss zwischengespeichert."""
    b = cs.bounds()
    key = (round(float(cs.area()), 6), tuple(round(float(v), 4) for v in b), cs.num_vert())
    w = _FINE_CACHE.get(key)
    if w is not None:
        return w
    lo, hi = 0.0, 5.0
    if max(_thin(cs, hi)) > NOZ_LOSS:
        while hi - lo > 0.01:
            mid = (lo + hi) / 2.0
            if max(_thin(cs, mid)) <= NOZ_LOSS:
                lo = mid
            else:
                hi = mid
        w = lo
    else:
        w = hi
    if len(_FINE_CACHE) > 64:
        _FINE_CACHE.clear()
    _FINE_CACHE[key] = w
    return w


def nozzle_note(w):
    """Duese fuer die feinste Stelle w (mm) -> (Text, Argumente, Warnung?). Reicht ab der Duesenbreite, knapp ab 3/4 davon."""
    d4, d2 = NOZZLES

    def pct(dz):
        return max(1, int(math.ceil((dz / max(w, 1e-3) - 1.0) * 100.0 - 1e-6)))
    if w >= 5.0 - 1e-9:
        return ('Düse: 0,4 mm reicht (feinste Stellen über 5 mm)', (), False)
    if w >= d4 - 1e-9:
        return ('Düse: 0,4 mm reicht (feinste Stellen etwa %s mm)', (_num(w),), False)
    if w >= NOZ_TIGHT * d4:
        return ('Feinste Stellen etwa %s mm: mit einer 0,4-mm-Düse knapp - eine 0,2-mm-Düse druckt sie sauber, oder das Motiv %d %% '
                'größer machen', (_num(w), pct(d4)), False)
    if w >= NOZ_TIGHT * d2:
        return ('Feinste Stellen etwa %s mm: braucht eine 0,2-mm-Düse - oder das Motiv mindestens %d %% größer machen (dann reicht '
                'eine 0,4-mm-Düse)', (_num(w), pct(d4)), True)
    return ('Feinste Stellen etwa %s mm: zu fein, auch für eine 0,2-mm-Düse - das Motiv mindestens %d %% größer machen (0,2 mm) '
            'bzw. %d %% (0,4 mm)', (_num(w), pct(d2), pct(d4)), True)


def plan(parts, st):
    """Masse des ganzen Stempels aus dem Motiv (Liste von motif_part) und den Einstellungen. -> dict"""
    d = norm(st)
    if not parts:
        raise StampError('Kein Motiv: zuerst Schrift, Logo oder SVG wählen.')
    warn, notes = [], []
    lo = np.array([1e18, 1e18])
    hi = -lo
    for p in parts:
        b = p['cs'].bounds()
        lo = np.minimum(lo, b[:2])
        hi = np.maximum(hi, b[2:])
    c = (lo + hi) / 2.0
    motif, depths = [], []
    for p in parts:
        cs = p['cs'].translate((-float(c[0]), -float(c[1])))
        if d['mirror']:
            cs = cs.mirror((1.0, 0.0))
        dep = d['depth'] if d['same_h'] else min(d['depth'], p['h'])
        motif.append((cs, dep))
        depths.append(dep)
        if not p['flat']:
            warn.append(('„%s“ ist oben oder unten nicht flach – für den Stempel zählt nur sein Umriss von oben', (p['name'],)))
    if not d['same_h'] and max(depths) - min(depths) > 0.01:
        warn.append(('Die Motiv-Teile sind verschieden tief (%s mm): Flachere Teile liegen im Stempel zurück und drucken nicht '
                     'mit – Haken „Höhe angleichen“ setzen', (' / '.join(_num(v) for v in sorted(set(round(x, 2) for x in depths))),)))
    if not d['same_h']:
        for p in parts:
            if p['h'] > d['depth'] + 1e-6:
                notes.append(('„%s“ ist %s mm hoch – graviert wird es %s mm tief (Tiefe oben)', (p['name'], _num(p['h']),
                                                                                          _num(d['depth']))))
    allcs = mf.CrossSection.batch_boolean([m for m, _d in motif], mf.OpType.Add) if len(motif) > 1 else motif[0][0]
    w_fine = fine_width(allcs)
    txt, args, bad = nozzle_note(w_fine)
    (warn if bad else notes).append((txt, args))
    if w_fine < NOZZLES[0] - 1e-9:                               # Nutzer: "dass es mit Resin Druck kein problem ist mit den details"
        notes.append(('Mit Resin-Druck (SLA/MSLA) sind so feine Details kein Problem', ()))
        if d['kind'] == 'parts':                                 # Smooth-On, Formlabs: nicht ganz ausgehaertetes Resin hemmt Platin-Silikon
            notes.append(('Resin-Drucke vor dem Gießen ganz nachhärten (rundum belichten) oder mit Acryl versiegeln (sprühen, '
                          'pinseln oder tauchen) - sonst kann Platin-Silikon an ihnen klebrig bleiben', ()))
    if bad and d['kind'] == 'full':
        notes.append(('Falls in TPU: dafür wird eine 0,2-mm-Düse nicht empfohlen (verstopft leicht) - dann lieber das Motiv größer '
                      'machen oder PLA/PETG nehmen', ()))
    mw, mh = float(hi[0] - lo[0]), float(hi[1] - lo[1])
    Lx = max(MIN_INNER, mw + 2.0 * d['margin'])
    Ly = max(MIN_INNER, mh + 2.0 * d['margin'])
    if d['kind'] == 'full':
        return _plan_full(d, motif, warn, notes, mw, mh, Lx, Ly, c, w_fine)
    hole = 0.0
    if d['hole']:
        hole = min(d['hole_d'], min(Lx, Ly) - 2.0 * HOLE_RIM)
        if hole < d['hole_d'] - 1e-9:
            notes.append(('Loch im Boden Ø %s mm (kleiner, damit die Motivplatte ringsum aufliegt)', (_num(hole),)))
    dmax = max(depths)
    t_m = dmax + d['m_floor']
    z_f = d['floor']
    z_m = z_f + t_m
    z_r = z_m + d['gap']
    z_p = z_r + RIDGE_H
    z_pb = z_p + PIN_E
    z_top = z_pb + SLOT_D
    gx, gy = Lx - d['tol_s'], Ly - d['tol_s']
    R = min(d['knob_d'] / 2.0, min(gx, gy) / 2.0 - KNOB_CLR)
    if R < d['knob_d'] / 2.0 - 1e-6:
        notes.append(('Knopf Ø %s mm (kleiner, damit er in den Kasten passt)', (_num(2.0 * R, 1),)))
    H = d['knob_h']
    rp, dl = d['pin_w'] / 2.0, d['tol_pin'] / 2.0
    wt = rp + dl
    h_top = PIN_E + CH_PIN + rp                                  # Scheitel der Stifte ueber der Platte des Stempels
    H_pyr = max(H / 2.0, h_top + 2.0)                            # Pyramide (Vorlage: halbe Knopfhoehe), ueber den Tunneln >= 2 mm
    hx = gx / 2.0 * max(0.0, 1.0 - h_top / H_pyr)                # halbe Laenge der Pyramide dort
    U = max(hx - wt - 0.45, R - wt - 0.45)                       # Vorlage: aeussere Stifte bei 21,5 (0,49 mm Wand)
    pins = _pin_xs(d['n_pins'], R + PIN_KNOB, U, 2.0 * wt)
    if len(pins) < d['n_pins']:
        notes.append(('%d statt %d Stifte (mehr passen nicht in den Stempel)', (len(pins), d['n_pins'])))
    rb = d['ball_d'] / 2.0
    ball = d['balls'] and rb <= t_m / 2.0 - 0.2
    if d['balls'] and not ball:
        notes.append(('Keine Rastkugeln: die Motivplatte ist für Ø %s mm zu dünn', (_num(d['ball_d'], 1),)))
    pw, pl = pad_size(d['pad'])
    fits_pad = (mw <= pw + 1e-6 and mh <= pl + 1e-6) or (mw <= pl + 1e-6 and mh <= pw + 1e-6)
    return dict(kind='parts', d=d, motif=motif, warn=warn, notes=notes, mw=mw, mh=mh, Lx=Lx, Ly=Ly, dmax=dmax, t_m=t_m, z_f=z_f,
                z_m=z_m, z_r=z_r, z_p=z_p, z_pb=z_pb, z_top=z_top, gx=gx, gy=gy, R=R, H=H, H_pyr=H_pyr, h_top=h_top, rp=rp, dl=dl, wt=wt,
                pins=pins, hole=hole,
                ball=ball,
                rb=rb, pad=(pw, pl), fits_pad=fits_pad, center=(float(c[0]), float(c[1])), fine=w_fine)


def _plan_full(d, motif, warn, notes, mw, mh, Lx, Ly, c, w_fine):
    """Masse des vollstaendigen Stempels (zwei Teile). Unterteil: Stempelflaeche Lx x Ly bei z = 0 (Relief darunter), Trapez bis
    z = Hb; Seiten hoechstens 45 Grad (kopfueber gedruckt ohne Stuetzen), oben mindestens so breit wie die Senkung + Wand. Das
    Gewindeloch endet als 45-Grad-Kegel (kopfueber eine Decke ohne Bruecke) - daraus folgt die Mindesthoehe."""
    dmax = max(dep for _cs, dep in motif)
    g = d['tol_thread'] / 2.0                                    # Spiel je Seite (Unterschied der Masse wie ueberall)
    pitch = d['pitch']
    td = hw.thread_depth(pitch)
    r_maj = d['thread_d'] / 2.0
    r_root = r_maj - td
    r_cs = r_maj + g + CS_D                                      # Senkung oben (Rand)
    half = r_cs + SOCK_WALL
    hb_min = CS_D + TH_LEN + (r_maj + g) + SOCK_FLOOR
    Hb = max(d['base_h'], hb_min)
    if Hb > d['base_h'] + 1e-6:
        notes.append(('Unterteil %s mm hoch - so viel braucht das Gewindeloch', (_num(Hb, 1),)))
    # oben breit genug fuer Senkung + Wand, Seiten hoechstens 45 Grad (kopfueber), und das Trapez umschliesst das Gewindeloch bis
    # zu seinem Ende mit SOCK_WALL (bei kleiner Stempelflaeche und dickem Gewinde brach es sonst seitlich durch)
    z_t0 = Hb - CS_D - TH_LEN
    wn = 2.0 * (r_maj + g + SOCK_WALL)
    Tx = max(2.0 * half, Lx - 2.0 * Hb, Lx + (wn - Lx) * Hb / z_t0)
    Ty = max(2.0 * half, Ly - 2.0 * Hb, Ly + (wn - Ly) * Hb / z_t0)
    # Kopf: Sitzkegel in der Senkung bis r_c, darueber der Hals (Nutzer: "der stempel sollte auch einen hals haben", wie der Schaft
    # des Knopfs der Vorlage; leichte Taille fuer die Finger), dann 45 Grad hinaus bis zur Rundung, Kuppel
    r_c = r_maj + CS_D
    hn = d['neck_h']
    waist = min(NECK_WAIST, 0.15 * hn) if hn >= 4.0 else 0.0
    R = d['head_d'] / 2.0
    if R < r_c + 3.0:
        R = r_c + 3.0
        notes.append(('Kopf Ø %s mm (größer, damit er über den Hals reicht)', (_num(2.0 * R, 1),)))
    cone = R - r_c
    rho = HEAD_ROUND * cone
    ze = cone - rho * (1.0 - 1.0 / math.sqrt(2.0)) + rho / math.sqrt(2.0)     # Aequator ueber dem Halsende
    Hd = max(0.45 * R, d['head_h'] - ze)
    if d['head_h'] - ze < 0.45 * R - 1e-6:
        notes.append(('Kopf %s mm hoch (niedriger geht bei diesem Durchmesser nicht rund)', (_num(ze + Hd, 1),)))
    zc = CS_D + hn + ze                                          # Aequator ueber dem Sitzbeginn z_seat
    pw, pl = pad_size(d['pad'])
    fits_pad = (mw <= pw + 1e-6 and mh <= pl + 1e-6) or (mw <= pl + 1e-6 and mh <= pw + 1e-6)
    return dict(kind='full', d=d, motif=motif, warn=warn, notes=notes, mw=mw, mh=mh, Lx=Lx, Ly=Ly, dmax=dmax, Hb=Hb, Tx=Tx,
                Ty=Ty, g=g, pitch=pitch, td=td, r_maj=r_maj, r_root=r_root, r_cs=r_cs, R=R, rho=rho, zc=zc, Hd=Hd, r_c=r_c,
                neck=hn, waist=waist,
                z_seat=Hb - CS_D, stud=TH_LEN - STUD_SHORT, pad=(pw, pl), fits_pad=fits_pad,
                center=(float(c[0]), float(c[1])), fine=w_fine,
                # Rundung (seit 0.134.1, Nutzer: "hat unser trapez scharfe kanten und ecken ... standartmäßig etwas abgerundet,
                # damit man damit nicht das kissen zerstört"): Unterkante rr, Ecken rc - neben dem Motiv bleibt der Rand
                rr=max(0.0, min(d['round_r'], d['margin'] - 0.3, (Hb - BASE_CH) / 3.0)),
                rc=max(0.0, min(2.0 * d['round_r'], 3.5 * d['margin'], min(Lx, Ly) / 4.0)))


def _num(v, nd=2):
    s = ('%.*f' % (nd, v)).replace('.', ',')
    return s.rstrip('0').rstrip(',') if ',' in s else s


def _pin_xs(n, a, U, w):
    """Lage der Stifte (x ab der Mitte): Paare bei a, a + 10, a + 20 (Vorlage), hoechstens bei U; zu eng = weniger."""
    xs = []
    for k in range(max(1, n // 2)):
        x = min(a + PIN_PAIR * k, U)
        if xs and x - xs[-1] < w + 1.0 - 1e-9:
            break
        if x < w / 2.0 + 0.5:                                   # die beiden eines Paars beruehrten sich: einer in der Mitte
            return [0.0]
        xs.append(x)
    return sorted([-x for x in xs] + xs)


# ------------------------------------------------------------ Bausteine
def _along_y(pts, y0, y1):
    """Profil (x, z) entlang y von y0 bis y1"""
    return mf.Manifold.extrude(nm._cs(pts), float(y1 - y0)).rotate((90.0, 0.0, 0.0)).translate((0.0, float(y1), 0.0))


def _dshape(xc, zc, r, floor, n=32):
    """D-Form (x, z): oben Halbkreis um (xc, zc), darunter gerade bis floor (floor <= zc)"""
    pts = [(xc - r, floor), (xc + r, floor)] if floor < zc - 1e-9 else []
    pts += [(xc + r * math.cos(math.pi * i / n), zc + r * math.sin(math.pi * i / n)) for i in range(n + 1)]
    return pts


def _knob(R, H, z0):
    """Knopf der Vorlage (R = 10, H = 40): Schaft bis 2/3 H, Kopf als Halb-Ellipsoid (Halbachsen R, H/3), Fingerrille als
    Torus-Loch mit elliptischem Schnitt um r = 1,554 R, h = 0,55 H (Halbachsen 0,954 R, 0,2 H) - gemessen. -> (Koerper, Rille)"""
    hs, hc = H * 2.0 / 3.0, H / 3.0
    n = 48
    pts = [(0.0, 0.0), (R, 0.0), (R, hs)] + [(R * math.cos(0.5 * math.pi * i / n), hs + hc * math.sin(0.5 * math.pi * i / n))
                                            for i in range(1, n)] + [(0.0, H)]
    body = mf.Manifold.revolve(nm._cs(pts), KNOB_SEG).translate((0.0, 0.0, z0))
    rc, a, hg, b = 1.554 * R, 0.954 * R, 0.55 * H, 0.2 * H
    ell = [(rc + a * math.cos(2.0 * math.pi * i / 96), hg + b * math.sin(2.0 * math.pi * i / 96)) for i in range(96)]
    groove = mf.Manifold.revolve(nm._cs(ell), KNOB_SEG).translate((0.0, 0.0, z0))
    return body, groove


def _union(ms):
    ms = [m for m in ms if m is not None and not m.is_empty()]
    if not ms:
        return mf.Manifold()
    return mf.Manifold.batch_boolean(ms, mf.OpType.Add) if len(ms) > 1 else ms[0]


def _ball_centers(P):
    """Mitten der Rastkugeln (eine je Wand, in der Mitte der Wand, halbe Hoehe der Motivplatte) mit Richtung nach innen"""
    Lx, Ly, rb, out = P['Lx'], P['Ly'], P['rb'], P['d']['ball_out']
    z = P['z_f'] + P['t_m'] / 2.0
    e = rb - out
    return [((-(Lx / 2.0 + e), 0.0, z), 0), ((Lx / 2.0 + e, 0.0, z), 0), ((0.0, -(Ly / 2.0 + e), z), 1),
            ((0.0, Ly / 2.0 + e, z), 1)]


def _balls(P):
    """Rastkugeln (Teil des Kastens): nur der Teil vor der Wand"""
    if not P['ball']:
        return []
    Lx, Ly, rb = P['Lx'], P['Ly'], P['rb']
    out = []
    for (x, y, z), ax in _ball_centers(P):
        s = mf.Manifold.sphere(rb, 32).translate((x, y, z))
        if ax == 0:
            lo, hi = (-Lx / 2.0 - 0.01, Lx / 2.0 + 0.01)
            keep = nm._box(lo, hi, -Ly, Ly, z - rb - 1, z + rb + 1)
        else:
            lo, hi = (-Ly / 2.0 - 0.01, Ly / 2.0 + 0.01)
            keep = nm._box(-Lx, Lx, lo, hi, z - rb - 1, z + rb + 1)
        out.append(s ^ keep)
    return out


def _sockets(P):
    if not P['ball']:
        return []
    r = P['rb'] + P['d']['tol_ball'] / 2.0
    return [mf.Manifold.sphere(r, 32).translate(c) for c, _ax in _ball_centers(P)]


def motif_plate(P):
    """Motivplatte (gelb): Innenmass - Spiel, Gravur von oben, Mulden fuer die Rastkugeln"""
    d = P['d']
    mx, my = (P['Lx'] - d['tol_m']) / 2.0, (P['Ly'] - d['tol_m']) / 2.0
    c = CH_PLATE                                                 # Fase unten: gegen den Elefantenfuss, gleitet ueber die Kugeln
    foot = mf.Manifold.extrude(nm._rect(c - mx, c - my, mx - c, my - c), c, 0, 0.0, (mx / (mx - c), my / (my - c)))
    plate = foot.translate((0.0, 0.0, P['z_f'])) + nm._box(-mx, mx, -my, my, P['z_f'] + c, P['z_m'])
    cut =_union([nm._extr(cs, P['z_m'] - dep, P['z_m'] + 0.5) for cs, dep in P['motif']] + _sockets(P))
    return plate - cut


def stamp_body(P):
    """Stempel (gruen): Pyramide + (Knopf - Fingerrille) + Grate - Tunnel fuer die Stifte. Die Rille formt nur den Knopf (in der
    Vorlage beruehrt sie die Pyramide nicht; bei grossen Platten oder flachem Knopf oeffnete sie sonst die Tunnel)."""
    gx, gy, z_p, z_r, H = P['gx'], P['gy'], P['z_p'], P['z_r'], P['H']
    pyr = mf.Manifold.extrude(nm._rect(-gx / 2.0, -gy / 2.0, gx / 2.0, gy / 2.0), P['H_pyr'], 0, 0.0, (0.0, 0.0))
    pyr = pyr.translate((0.0, 0.0, z_p))
    knob, groove = _knob(P['R'], H, z_p)
    groove = groove - nm._box(-1e4, 1e4, -1e4, 1e4, z_p - 1.0, z_p + P['h_top'] + 2.0)   # Schaft um die Tunnel bleibt ganz
    body = pyr + (knob - groove)
    k = 1.0 / math.tan(math.radians(60.0))                       # gleichseitig: je mm Hoehe 0,577 mm schmaler je Seite
    ht = RIDGE_H + 0.01
    wtop = RIDGE_W - 2.0 * k * ht
    n = int(math.floor((gx - 2.0 * RIDGE_M - RIDGE_W) / RIDGE_P + 0.01)) + 1   # Rand darf 0,07 mm knapper sein (Vorlage: 11)
    ridges = []
    if gx >= RIDGE_W + 1.0:
        n = max(1, n)
        y1 = gy / 2.0 - RIDGE_Y
        for i in range(n):
            xc = (i - (n - 1) / 2.0) * RIDGE_P
            ridges.append(_along_y([(xc - RIDGE_W / 2.0, z_r), (xc + RIDGE_W / 2.0, z_r), (xc + wtop / 2.0, z_r + ht),
                                    (xc - wtop / 2.0, z_r + ht)], -y1, y1))
    body = _union([body] + ridges)
    zc = P['z_pb'] + CH_PIN - P['dl']                            # eingehaengt: Scheitel des Tunnels liegt auf dem des Stifts
    tun = [_along_y(_dshape(x, zc, P['wt'], P['z_pb'] - 2.0 * P['dl']), -gy / 2.0 - 1.0, gy / 2.0 + 1.0) for x in P['pins']]
    return body - _union(tun), len(ridges)


def pins(P):
    """Stifte (braun): halbrund, flach unten (auf den Schlitzen im Rand), ueber die ganze Breite des Kastens"""
    L = P['Ly'] / 2.0 + P['d']['wall'] + PIN_OUT
    r, c, z0 = P['rp'], CH_PIN, P['z_pb']
    out = []
    for x in P['pins']:                                          # Halbkreis auf 0,3 mm Sockel, dessen Ecken unten 45 Grad
        pts = [(x - r + c, z0), (x + r - c, z0)] + _dshape(x, z0 + c, r, z0 + c)   # gefast (Elefantenfuss)
        out.append(_along_y(pts, -L, L))
    return out


def silicone(P, stamp):
    """Silikon (Stempel eingehaengt): ueber der Motivplatte bis unter die Platte des Stempels, um die Grate, dazu die Gravur.
    Die Fuge um die Motivplatte zaehlt nicht (Vaseline, enger Sitz). -> (Silikon, Volumen der Gravur)"""
    Lx, Ly = P['Lx'], P['Ly']
    top = nm._box(-Lx / 2.0, Lx / 2.0, -Ly / 2.0, Ly / 2.0, P['z_m'], P['z_p']) - stamp
    eng = _union([nm._extr(cs, P['z_m'] - dep, P['z_m']) for cs, dep in P['motif']])
    return top + eng, float(eng.volume())


def fill_grams(P, V):
    """Fuellmenge: Silikon in g (Dichte der Einstellungen) aufgerundet + FILL_EXTRA (Nutzer: \"genaue befüllmenge +4 Gramm\")"""
    return int(math.ceil(V / 1000.0 * P['d']['density'] - 1e-9)) + FILL_EXTRA


def _fill_label(P, grams):
    """Fuellmenge als erhabene Schrift aussen auf der vorderen Laengswand (unter den Schlitzen), so gross wie passt"""
    txt = '%dg' % grams
    ox = P['Lx'] / 2.0 + P['d']['wall']
    oy = P['Ly'] / 2.0 + P['d']['wall']
    zt = P['z_top'] - SLOT_D - TXT_M
    H = min(TXT_H_MAX, zt - TXT_M)
    ref = nm._text_cs(txt, 10.0)
    if ref is None or H < TXT_H_MIN:
        return None
    H = min(H, (2.0 * ox - 2.0 * TXT_M) / (ref[1] / 10.0))
    if H < TXT_H_MIN:
        return None
    cs = nm._text_cs(txt, H)[0]
    T = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, -oy + 0.05], [0.0, 1.0, 0.0, (TXT_M + zt) / 2.0]])
    return mf.Manifold.extrude(cs, TXT_D + 0.05).transform(T)


def box(P, z_fill, grams, balls):
    """Giesskasten (rot): Boden, Waende, Rastkugeln, Fuellkerben, Schlitze, Loch im Boden, Fuellmenge"""
    d = P['d']
    Lx, Ly, w = P['Lx'], P['Ly'], d['wall']
    ox, oy = Lx / 2.0 + w, Ly / 2.0 + w
    B = nm._box(-ox, ox, -oy, oy, 0.0, P['z_top']) - nm._box(-Lx / 2.0, Lx / 2.0, -Ly / 2.0, Ly / 2.0, P['z_f'],
                                                              P['z_top'] + 1.0)
    B = _union([B] + balls)
    cut = []
    if d['fill_mark']:
        gl = max(min(4.0, Ly - 2.0), Ly - 2.0 * MARK_END)
        for s in (-1.0, 1.0):
            x0, x1 = sorted((s * (Lx / 2.0 - 0.01), s * (Lx / 2.0 + MARK_W)))
            cut.append(nm._box(x0, x1, -gl / 2.0, gl / 2.0, z_fill, z_fill + MARK_W))
    sw = 2.0 * P['wt']
    for x in P['pins']:
        for s in (-1.0, 1.0):
            y0, y1 = sorted((s * (Ly / 2.0 - 0.01), s * (oy + 0.01)))
            cut.append(nm._box(x - sw / 2.0, x + sw / 2.0, y0, y1, P['z_top'] - SLOT_D, P['z_top'] + 1.0))
    if P['hole'] > 0.0:                                         # mittig unter der Motivplatte, unten 45 Grad gefast
        rh = P['hole'] / 2.0
        cut.append(mf.Manifold.cylinder(P['z_f'] + 2.0, rh, rh, SEG).translate((0.0, 0.0, -1.0)))
        cut.append(mf.Manifold.cylinder(1.0 + CH_HOLE, rh + 1.0 + CH_HOLE, rh, SEG).translate((0.0, 0.0, -1.0)))
    B = B - _union(cut)
    label = _fill_label(P, grams) if d['fill_text'] else None
    if label is not None:
        B = B + label
    return B, label is not None


def pad_plate(P):
    pw, pl = P['pad']
    return nm._box(-pw / 2.0, pw / 2.0, -pl / 2.0, pl / 2.0, 0.0, 1.0)


# ------------------------------------------------------------ Vollstaendiger Stempel: Teile (zusammengebaut, Stempelflaeche z = 0)
def _cone(z0, h, r0, r1, seg=SEG):
    """Kegelstumpf um die z-Achse von z0 (Radius r0) bis z0 + h (Radius r1)"""
    return mf.Manifold.cylinder(float(h), float(r0), float(r1), seg).translate((0.0, 0.0, float(z0)))


def _rr_ring(hx, hy, r, m):
    """Gerundetes Rechteck um die Mitte (halbe Masse hx, hy, Eckradius r) gegen den Uhrzeigersinn, je Ecke m + 1 Punkte - auf
    jeder Hoehe gleich viele, damit die Streifen dazwischen regelmaessig verbunden sind."""
    r = max(0.02, min(r, hx - 1e-3, hy - 1e-3))
    pts = []
    for j, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        cx, cy = sx * (hx - r), sy * (hy - r)
        for i in range(m + 1):
            a = 0.5 * math.pi * (j + i / float(m))
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _round_body(Lx, Ly, ax, ay, zc, Hb, rr, rc, nb=24, m=24):
    """Unterteil (0.134.1): Unterkante als Viertelkreis rr (nb Streifen, 3,75 Grad), Ecken rc (m Punkte, ebenso fein) (wachsen mit dem Trapez), oben
    45-Grad-Fase BASE_CH. Ringe gleicher Punktzahl, dazwischen Vierecke - glatt und regelmaessig (eine Huelle duenner Scheiben
    verschmolz einzelne Streifen zu sichtbar breiten Baendern)."""
    def half(z):
        f = z / zc
        w, h = Lx + (ax - Lx) * f, Ly + (ay - Ly) * f
        return w / 2.0, h / 2.0, rc * min(w / Lx, h / Ly)
    rings = []
    for k in range(nb + 1):
        th = 0.5 * math.pi * k / float(nb)
        z, ins = rr * (1.0 - math.cos(th)), rr * (1.0 - math.sin(th))
        hx, hy, r = half(z)
        rings.append((z, _rr_ring(hx - ins, hy - ins, r - ins, m)))
    hx, hy, r = half(zc)
    rings.append((zc, _rr_ring(hx, hy, r, m)))
    rings.append((Hb, _rr_ring(hx - BASE_CH, hy - BASE_CH, r - BASE_CH, m)))
    N = len(rings[0][1])
    V = [(x, y, z) for z, pts in rings for x, y in pts]
    F = []
    for k in range(len(rings) - 1):
        for i in range(N):
            a, b = k * N + i, k * N + (i + 1) % N
            F += [(a, b, b + N), (a, b + N, a + N)]
    cb, ct, t0 = len(V), len(V) + 1, (len(rings) - 1) * N
    V += [(0.0, 0.0, 0.0), (0.0, 0.0, Hb)]
    for i in range(N):
        F += [(cb, (i + 1) % N, i), (ct, t0 + i, t0 + (i + 1) % N)]
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(V, dtype=np.float32), tri_verts=np.asarray(F, dtype=np.uint32)))


def base_full(P):
    """Unterteil: Trapez von der Stempelflaeche (Lx x Ly, z = 0) bis Tx x Ty (z = Hb, dort 0,4 mm Fase - liegt beim Druck auf
    dem Bett), das Motiv als Relief darunter; oben Senkung (45 Grad), Innengewinde und am Ende ein 45-Grad-Kegel."""
    Lx, Ly, Tx, Ty, Hb = P['Lx'], P['Ly'], P['Tx'], P['Ty'], P['Hb']
    zc = Hb - BASE_CH
    ax, ay = Lx + (Tx - Lx) * zc / Hb, Ly + (Ty - Ly) * zc / Hb
    rr, rc = P.get('rr', 0.0), P.get('rc', 0.0)

    if rr > 0.01:                                                # Unterkante als Viertelkreis, Ecken gerundet, oben Fase
        parts = [_round_body(Lx, Ly, ax, ay, zc, Hb, rr, rc)]
    else:
        parts = [mf.Manifold.extrude(nm._rect(-Lx / 2.0, -Ly / 2.0, Lx / 2.0, Ly / 2.0), zc, 0, 0.0, (ax / Lx, ay / Ly)),
                 mf.Manifold.extrude(nm._rect(-ax / 2.0, -ay / 2.0, ax / 2.0, ay / 2.0), BASE_CH, 0, 0.0,
                                     ((ax - 2.0 * BASE_CH) / ax, (ay - 2.0 * BASE_CH) / ay)).translate((0.0, 0.0, zc))]
    relief = [mf.Manifold.extrude(cs, dep + 0.01).translate((0.0, 0.0, -dep)) for cs, dep in P['motif']]
    g = P['g']
    rM = P['r_maj'] + g
    zs = P['z_seat']
    z_t0 = zs - TH_LEN
    hole = _union([hw._thread(P['r_root'] + g, P['td'], P['pitch'], z_t0, zs + 0.5, 0.0, 0.0, TH_FLANK, TH_CREST, zref=Hb),
                   _cone(z_t0 - rM, rM + 0.01, 0.0, rM, KNOB_SEG),
                   _cone(zs, CS_D + 0.02, rM, rM + CS_D + 0.02, KNOB_SEG)])     # wie der Kopf (gleiche Facetten)
    return _union(parts + relief) - hole


def head_full(P):
    """Kopf (zusammengebaut): Gewindezapfen (unten 45 Grad angefast) unter z_seat, Sitzkegel 45 Grad in der Senkung, Hals mit
    leichter Taille, 45 Grad hinaus bis zur Rundung, Rundung bis senkrecht, Kuppel (halbes Ellipsoid) - gedruckt steht er auf dem
    Zapfen, ohne Stuetzen (Taille an den Enden hoechstens ~33 Grad)."""
    zs, R, rho, zc, Hd = P['z_seat'], P['R'], P['rho'], P['zc'], P['Hd']
    r_maj, r_root = P['r_maj'], P['r_root']
    z0 = zs - P['stud']
    # dieselbe Strecke wie das Innengewinde (gleiche Facetten - bei Spiel 0 liegen die Flanken genau aufeinander), dann gekuerzt
    stud = hw._thread(r_root, P['td'], P['pitch'], zs - TH_LEN, zs + 0.5, 0.0, 0.0, TH_FLANK, TH_CREST, zref=P['Hb'])
    L = zs + 1.5 - z0
    stud = stud ^ _cone(z0, L, r_root, r_root + L)
    s2 = 1.0 / math.sqrt(2.0)
    r_c, hn, wd = P['r_c'], P['neck'], P['waist']
    pts = [(0.0, 0.0), (r_maj, 0.0), (r_c, CS_D)]
    if hn > 1e-6:
        if wd > 1e-6:                                            # Taille: Kreisbogen durch Anfang, Mitte (wd tiefer), Ende
            rr = (hn * hn / 4.0 + wd * wd) / (2.0 * wd)
            a0 = math.asin(min(1.0, hn / 2.0 / rr))
            for k in range(1, 24):
                a = -a0 + 2.0 * a0 * k / 24.0
                pts.append((r_c - wd + rr - rr * math.cos(a), CS_D + hn / 2.0 + rr * math.sin(a)))
        pts.append((r_c, CS_D + hn))
    pts.append((R - rho + rho * s2, zc - rho * s2))
    for k in range(1, 9):
        ph = math.radians(-45.0 + 45.0 * k / 8.0)
        pts.append((R - rho + rho * math.cos(ph), zc + rho * math.sin(ph)))
    for k in range(1, 33):
        th = math.radians(90.0 * k / 32.0)
        pts.append((max(0.0, R * math.cos(th)), zc + Hd * math.sin(th)))
    pts[-1] = (0.0, zc + Hd)
    Q = np.asarray(pts, dtype=np.float64)
    if float(np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1])) < 0:
        Q = Q[::-1]
    body = mf.Manifold.revolve(mf.CrossSection([Q]), KNOB_SEG).translate((0.0, 0.0, zs))
    return stud + body


def make_full(P, bed=None):
    """Vollstaendiger Stempel: Unterteil und Kopf (zusammengebaut) + Ablage. Gedruckt: Unterteil kopfueber (Motiv oben, keine
    Bruecken - TPU kann sie schlecht), Kopf auf dem Gewindezapfen."""
    base = base_full(P)
    head = head_full(P)
    pad = pad_plate(P) if P['d']['pad_add'] else None
    r = dict(base=base, head=head, pad=pad, base_print=base.rotate((180.0, 0.0, 0.0)))
    r['print'], r['fits'] = layout(P, r, bed)
    return r


def make(P, bed=None):
    """Alle Teile. -> dict(box, plate, stamp, pins, pad, sil, V_sil, z_fill, fill_g, grip, print, fits, ...)"""
    if P.get('kind') == 'full':
        return make_full(P, bed)
    plate = motif_plate(P)
    stamp, n_ridges = stamp_body(P)
    balls = _balls(P)
    sil, below = silicone(P, stamp)
    V = float(sil.volume())
    z_fill = P['z_m'] + (V - below) / (P['Lx'] * P['Ly'])          # so hoch giessen, dann den Stempel einhaengen
    g = fill_grams(P, V)
    B, labeled = box(P, z_fill, g, balls)
    pp = pins(P)
    pad = pad_plate(P) if P['d']['pad_add'] else None
    r = dict(box=B, plate=plate, stamp=stamp, pins=pp, pad=pad, sil=sil, V_sil=V, z_fill=z_fill, fill_g=g, labeled=labeled,
             n_ridges=n_ridges, grip=(P['d']['ball_out'] - P['d']['tol_m'] / 2.0) if P['ball'] else 0.0)
    r['print'], r['fits'] = layout(P, r, bed)
    return r


def layout(P, r, bed=None):
    """Ablage: 'print' = druckfertig nebeneinander mitten auf der Druckplatte (Kasten stehend, Motivplatte flach, Stempel auf
    den Graten, Stifte flach); 'assembled' = zusammengebaut mitten auf der Platte. -> ([(Schluessel, Koerper, Farbe)], passt)"""
    bed = nm.BED if bed is None else (float(bed[0]), float(bed[1])) if isinstance(bed, (tuple, list)) else (float(bed),) * 2
    if P.get('kind') == 'full':
        if P['d']['layout'] == 'assembled':                      # steht auf dem Relief
            dz = P['dmax']
            items = [('base', r['base'].translate((0.0, 0.0, dz)), COL_STAMP), ('head', r['head'].translate((0.0, 0.0, dz)), COL_HEAD)]
        else:                                                    # Unterteil kopfueber, Kopf auf dem Zapfen
            items = [('base', r['base_print'], COL_STAMP), ('head', r['head'], COL_HEAD)]
    else:
        items = [('box', r['box'], COL_BOX), ('plate', r['plate'], COL_MOTIF), ('stamp', r['stamp'], COL_STAMP)] + \
            [('pin', m, COL_PIN) for m in r['pins']]
    if P['d']['layout'] == 'assembled':
        out = list(items)
        if r['pad'] is not None:
            b = np.asarray(items[0][1].bounding_box())
            pb = np.asarray(r['pad'].bounding_box())
            out.append(('pad', r['pad'].translate((0.0, b[4] + LAY_GAP - pb[1], 0.0)), COL_PAD))
    else:
        flat = []
        for k, m, col in items + ([('pad', r['pad'], COL_PAD)] if r['pad'] is not None else []):
            b = np.asarray(m.bounding_box())
            flat.append((k, m.translate((0.0, 0.0, -b[2])), col))
        out, x, y, rowh = [], 0.0, 0.0, 0.0
        maxw = bed[0] - 10.0
        last = None
        for k, m, col in flat:
            b = np.asarray(m.bounding_box())
            gap = LAY_GAP_PIN if (k == 'pin' and last == 'pin') else LAY_GAP
            w = b[3] - b[0]
            if x > 0 and x + gap + w > maxw:
                x, y, rowh = 0.0, y - rowh - LAY_GAP, 0.0
                gap = 0.0
            if x > 0:
                x += gap
            out.append((k, m.translate((x - b[0], y - b[4], 0.0)), col))
            x += w
            rowh = max(rowh, b[4] - b[1])
            last = k
    B = np.array([np.asarray(m.bounding_box()) for _k, m, _c in out])
    lo, hi = B[:, :3].min(axis=0), B[:, 3:].max(axis=0)
    c = (lo + hi) / 2.0
    fits = hi[0] - lo[0] <= bed[0] + 1e-6 and hi[1] - lo[1] <= bed[1] + 1e-6
    return [(k, m.translate((-c[0], -c[1], 0.0)), col) for k, m, col in out], fits


def xray(P, r):
    """Vorschau "X-Ray": Kasten durchsichtig, Silikon hellblau, Stempel halb durchsichtig, Motivplatte und Stifte fest.
    Vollstaendig: Unterteil durchsichtig - Gewinde und Zapfen sichtbar."""
    if P.get('kind') == 'full':
        return [(r['head'], COL_HEAD), (r['base'], COL_STAMP, 0.35)]
    return [(r['plate'], COL_MOTIF), (r['sil'], COL_SIL, 0.55), (r['stamp'], COL_STAMP, 0.45), (r['box'], COL_BOX, 0.22)] + \
        [(m, COL_PIN) for m in r['pins']]


def assembled(P, r):
    """Alle Teile zusammengebaut (Paare Koerper, Farbe) - fuer die Schnittansicht"""
    if P.get('kind') == 'full':
        return [(r['base'], COL_STAMP), (r['head'], COL_HEAD)]
    return [(r['box'], COL_BOX), (r['plate'], COL_MOTIF), (r['sil'], COL_SIL), (r['stamp'], COL_STAMP)] + \
        [(m, COL_PIN) for m in r['pins']]
