# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Negative Gussform (seit 0.121.0; seit 0.122.0 oben offen, Schale statt Block, Keil-Klemmen): Silikon-Blockform um eine
Figur in einer zweigeteilten Stuetzschale - alle Teile zum Drucken (Schale, Grundplatte, Klemmen und Klammern aus PETG; Figur
mit Sockel z. B. aus Resin).

Ablauf (wie im Video des Nutzers): Figur mit Sockel in die Tasche der Grundplatte (rot), die beiden Schalenhaelften (gruen)
darum, die Klemmen (blau) seitlich auf die Fugenleisten schieben, bis sie fest sitzen (Keil), die Klammern (orange) unten ueber
Bodenflansch und Platte schieben. Silikon OBEN in die offene Form giessen, bis zum Rand. Nach dem Aushaerten: Klemmen und
Klammern ab, Platte ab, Haelften auf, die Figur unten durch die Sockel-Oeffnung herausstuelpen; das Silikon zurueck in die
Haelften, Klemmen drauf, alles umdrehen: die Form steht auf ihrer flachen Oberseite, die Sockel-Oeffnung ist oben - dort wird
Gips (Wachs, Giessharz) eingefuellt.

Ohne Sockel (seit 0.129.0, Einstellung 'socket'): die Figur steht mit ihrem tiefsten Punkt auf der Grundplatte, Noppen auf
der Platte (Lage frei waehlbar, 'knobs'; Vorgabe automatisch je Fuss) greifen in Loecher der Figur - die Loecher kommen als
Loch-Objekt ("Noppen-Loecher"), die Figur selbst bleibt unveraendert.

Rechnung im eigenen System: Zugrichtung der Haelften = y, Trennflaeche y = ys, oben = z (Zug laengs x: vorher 90 Grad um z
gedreht). Hohlraum = Aussenseite des Silikons: Abstandsfeld von Figur + Sockel auf einem Raster, gauss-geglaettet ("unscharfer
Doppelgaenger"), ueberall mindestens MIN_FRAC * Hautdicke, je Haelfte ohne Hinterschnitt in Zugrichtung. OBEN OFFEN wie im
Video: jede Kuppe, unter der sich Luft fangen wuerde, bekommt einen senkrechten Hals bis zur Oberkante (an Evee zwei: Kopf und
Schwanz) - die Schale folgt sonst der Figur (wenig Silikon, wenig Filament). Schale = Hohlraum + Wandstaerke (das Feld steigt
hoechstens 1 je mm), darunter 45-Grad-Stuetzen (stehend ohne Stuetzmaterial druckbar); Stege von den Klemmleisten zur Schale,
Bodenflansch und Grundplatte folgen dem Umriss. Marching Cubes (scikit-image) -> manifold3d.

Seit 0.144.0 nach dem Vorbild Moldboxer (hc.negseal): Dichtleisten an allen Fugen (Feder an Haelfte 1, Nut in Haelfte 2, Ringe
um die Standflaeche auf der Grundplatte), Spaltfueller (grosser Einguss: die Spalten zwischen Figur und Grundplatte bis zu einer
Hoehe gefuellt) und Trennplatte (zweiteiliges Silikon: Mittelstueck = Figur + Platte als ein PETG-Teil; die Figur ist an der
Trennebene um die Plattendicke auseinandergezogen, Haelfte 2 steht beim Silikonguss genauso weit versetzt - beim Abguss
schliessen die Haelften, der Abguss hat die Masse der Figur)."""
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import hollow as hw
from . import negseal as ns
from . import preview3d as p3

mf = hw.mf

SEG = 48
N_CELLS = 2.2e6          # Rasterpunkte fuer das Abstandsfeld (Rasterweite folgt aus der Groesse)
H_MIN, H_MAX = 0.35, 2.0
MIN_FRAC = 0.75          # Silikon ueberall mindestens so dick (Anteil der Hautdicke)
SKIN_PAD = 0.2           # Zuschlag in Rasterweiten, wo die Mindestdicke greift (Netz zwischen den Rasterpunkten, seit 0.130.3)
SMOOTH = 1.0             # Glaettung des Hohlraum-Feldes in Rasterzellen (rundet die Kante Kappe/Seitenwand)
FILLET = 1.5             # Kehlen der Schale aussen so rund (Gauss in Rasterzellen; nur dazu, nie duenner)
SUP_SMOOTH = 1.5         # 45-Grad-Stuetzen nachglaetten (Gauss in Rasterzellen, nur wo Stuetzen entstanden)
NECK_D, NECK_MIN = 0.5, 3.0   # Hals ueber einer Kuppe: Querschnitt so tief unter ihr (Anteil der Haut, mindestens mm)
NECK_PAD = 1.0           # Grundflaeche des Halses so viel groesser (die Stufen des Rasters liegen ausserhalb der Wand)
VENT_R = 1.5             # duenne Entlueftung statt Hals (seit 0.146.0): Radius (mm), wo ein Hals mehr als VENT_WASTE mal so viel
VENT_WASTE = 3.0         # Silikon kostete wie Luft in der Falle ist (Groot mit Trennplatte: 72 mm hohe Saeulen, 40 ml fuer 3 ml
VENT_MIN_ML = 1.0        # Luft) und mehr als VENT_MIN_ML ml
CLEAN = 1e-3             # mm: Splitter-Dreiecke der Schnitte so fein zusammenlegen (Manifold.simplify)
PLATE_T, RIM_H, RIM_W = 3.0, 1.0, 2.0     # Grundplatte (rot): dick, Rand hoch / breit
POCKET = 1.0             # Tasche fuer den Sockel tief
PIN_D, PIN_H = 2.0, 0.5  # Passstifte auf dem Taschenboden (Sockel bekommt Loecher)
EMBED = 0.4              # Sockel ragt so weit in die Figur (zusammen drucken)
FOOT_H = 4.0             # Fussabdruck: Figur bis so hoch ueber ihrem tiefsten Punkt
BASE_MARGIN = 2.0        # Sockel steht so weit ueber den Fussabdruck
BASE_MIN_RATIO = 0.45    # Umfang der Sockel-Oeffnung >= Anteil des Umfangs der Draufsicht (zum Herausstuelpen)
CORNER_R = 3.0           # Ecken von Bodenflansch und Grundplatte gerundet
FLOOR_T = 3.0            # Bodenflansch der Schale (liegt im Rand der Grundplatte)
TRAY_M = 15.0            # Wanne wie im Video: Boden der Haelften = Grundplatte innen, ein Rechteck so weit ueber die breiteste
#                          Stelle der Schale (austretendes Silikon laeuft weit, bevor es den Rand erreicht; Klammern ringsum)
# Fugenleisten (je Haelfte, ueber die ganze Hoehe) und Klemmen (blau): Keil, seitlich aufgeschoben
FIN_T = 2.2              # Leiste je Haelfte an der Kante dick, nach innen je mm um TAPER dicker
TAPER = 0.06             # 3,4 Grad: selbsthemmend (PETG auf PETG reibt mit etwa 0,2 - Grenze 11 Grad; Klemmen-Patente 2-5 Grad)
ZONE = 9.0               # Klemmzone ab der Leistenkante
ZONE_GAP = 1.5           # Klemmzone so weit von der breitesten Stelle der Schale
WEB_S = 0.5              # Steg endet so weit vor dem Hohlraum (tief in der Wand)
WEB_CAP = 1.0            # an der Flaeche des Stegs reicht die runde Kappe hinter einem Hals noch so weit (duenne Wand:
                         # Steg duenner), so steckt sein Ende (WEB_S vor dem Hohlraum) ueberall in der Wand
RESERVE = 2.5            # so weit kann eine Klemme weiter hinein: gleicht 2 * 2,5 * 0,06 = 0,3 mm Druckmass aus
NOTCH_D = 0.6            # Einkerbung der Leiste fuer die Klemme tief (haelt sie in der Hoehe)
CLIP_J, CLIP_S = 3.0, 3.5     # Klemme: Backe an der Spitze dick, Ruecken dick
CLIP_H_MIN, CLIP_H_MAX, CLIP_PITCH = 6.0, 12.0, 20.0
CLIP_GAP = 5.0           # zwischen zwei Klemmen mindestens frei (dort sitzen die Passkegel)
CLIP_PRE = 0.03          # Vorspannung je Seite im Sollsitz
CH = 0.5                 # Fasen (Einfuehrung)
CONE_R, CONE_H = 1.5, 1.5     # Passkegel in der Leiste zwischen den Klemmen
# Klammern (orange): ziehen den Bodenflansch auf die Grundplatte; C-Profil mit Keil, von aussen aufgeschoben
CL_LEN, CL_ZONE, CL_RES = 20.0, 7.0, 2.0
CL_JU, CL_JL, CL_BACK = 2.5, 1.5, 3.0      # obere Backe, untere Backe (buendig in der Plattenunterseite), Ruecken
CL_NOTCH = 0.8           # Aussparung im Bodenflansch an der Kante tief (nach innen um den Keil flacher)
CL_PRE = 0.05
CL_PITCH = 60.0          # Klammern ringsum hoechstens so weit auseinander (Mitte zu Mitte)
CL_END = 8.0             # Bodenflansch an den Enden so weit ueber die Leisten hinaus: dort greift eine Klammer
RIB_T = 3.0              # Stuetzrippe quer zur Fuge dick (umgedreht steht die Form auf Leisten, Stegen und Rippe: ein Kreuz)
RIB_IN = 1.0             # Rippe endet so weit innerhalb der Bodenkante
CL_BAY = 2.0             # groessere Grundplatte: Aussparung an jeder Klammer so viel breiter (je Seite)
TOP_M = 0.0              # Klemme oben an der Rippe: im Sollsitz buendig mit der Oberkante (Daumen drueckt sie bis dahin)
TOP_LIP = 2.0            # Leiste oben an der Rippe: aussen neben der Einkerbung so breit (haelt die Klemme seitlich)
RIB_SHIFT = 0.15         # Rippe rueckt hoechstens so viel der Formlaenge vom Schwerpunkt weg (Platz fuer die Klemmen oben)
# Kleine Klemmen oben in der Fuge (seit 0.129.2, Nutzer an der Form fuer vier Wichtel: „es gibt einen spalt zwischen den wichteln
# der sich auf tut ... Könnten wir für oben evtl. etwas kleinere klipse verbauen?“): Bauart wie an der Rippe, kleiner
TOP_ZONE, TOP_RES, TOP_J, TOP_S = 6.0, 2.0, 2.4, 2.5     # Klemmzone, Reserve (0,24 mm Druckmass), Backe, Ruecken
TOP_W_MIN, TOP_W_MAX = 4.0, 8.0     # so lang laengs der Fuge
TOP_GAP = 0.5            # so viel Luft zur Schale daneben
TOP_PITCH = 30.0         # in langen freien Stuecken hoechstens so weit auseinander
FILL_EXTRA = 10          # Fuellmenge auf der Form: Silikon in g aufgerundet + so viel (sicherer, Nutzer)
TXT_D = 0.4              # Schrift so hoch erhaben (Nutzer: stehend ohne Stuetzen druckbar)
TXT_H_MIN, TXT_H_MAX = 4.0, 14.0   # Hoehe der Schriftzeile (mm)
TXT_M = 1.5              # Schrift so weit von Kanten und Schale
TXT_FONT = 'arial'
LAY_GAP, LAY_GAP_S = 10.0, 6.0     # Ablage: Abstand der grossen Teile, der Klemmen und Klammern
BED = (254.0, 254.0)     # Druckplatte (Breite, Tiefe), wenn das Programm keine nennt; Mitte im Ursprung
# Ohne Sockel (seit 0.129.0, Nutzer: der Sockel machte unter Evoli ein Silikon-Kreuz): die Figur steht auf Noppen der
# Grundplatte, die Figur bekommt passende Loecher (Loch-Objekt). Lage der Noppen frei waehlbar, Vorgabe automatisch.
KNOB_D, KNOB_H = 2.0, 1.0     # Noppe: Durchmesser, Hoehe (ohne Tasche haelt nur die Noppe die Figur - hoeher als die Stifte)
KNOB_CH = 0.2            # Fase oben an der Noppe (rutscht leichter ins Loch)
KNOB_WALL = 0.3          # um das Loch mindestens so viel Figur (sonst "nicht ganz unter der Figur")
KNOB_AUTO = 3            # "Automatisch" setzt hoechstens so viele (wie die drei Stifte im Sockel)
N_KNOBS_MAX = 60          # mehrere Figuren: je Figur bis zu drei automatisch, dazu eigene
HOLE_LOW = 0.2           # Loch-Objekt reicht so weit unter die Platten-Oberseite (schneidet die Unterseite sauber)
# Seit 0.144.0 nach dem Vorbild Moldboxer (Nutzer: „außen 2 rillen verbaut, positiv an der einen seite, negativ an der
# anderen. Das verhindert, das silikon sich ausbreiten kann“; „Die eingussform sieht auch offen aus und hat nicht nur 2 löcher
# wie bei uns“; Trennplatte: „Wir nehmen A. Resin lassen wir mal weg ... Mit petg kein problem.“)
FILL_STEP = 0.25         # Spaltfueller in so hohen Schichten (folgt der Unterseite der Figur)
RILL_D, RILL_GAP, RILL_M = 1.0, 1.0, 1.0   # Rillen der Trennplatte: innen von der Hohlraumkante, zwischen zwei, zur Figur
SPRUE_EMBED = 1.0        # Einguss (Zylinder oben, nur mit Trennplatte) reicht so tief in die Figur
COL_MID, COL_CLIP_P = '#c9a46a', '#1d4ed8'   # Mittelstueck (bronze wie bei Moldboxer), Klemmen fuer den Silikonguss
# Seit 0.154.0 (Nutzer nach dem Probeguss der Anubis-Bueste: „der trichter ist müll. Ich hätte gerne genau so eine offene rundung zum
# eingießen wie bei moldboxer ... eine große, runde öffnung“) - hc.negmold._mouth, _channels
MOUTH_FREE = 0.6         # so viel der mittleren freien Flaeche muss am Boden der Oeffnung je Kammer frei sein
MOUTH_R_MIN = 12.5       # kleinster Halbmesser (Becher und Ruehrstab kommen gut hin)
MOUTH_W = 0.35           # und mindestens dieser Anteil der schmaleren Seite der Figur
MOUTH_GAP = 2.5          # naeher am Nachbar-Hals bliebe nur ein Splitter Wand: die Oeffnung nimmt ihn mit
MOUTH_BIG = 18.0         # ab diesem Halbmesser ist eine Oeffnung gross genug und nimmt keine Nachbarn mehr dazu
MOUTH_JOIN = 1.3         # zwei Stellen teilen sich eine Oeffnung, wenn der gemeinsame Kreis hoechstens so viel groesser ist
MOUTH_RHO, MOUTH_K = 5.0, 3.0      # Rundung am Boden, Uebergang zur Haut
CHAN_SKIN, CHAN_K = 4.5, 2.0       # Kanaele von selbst unter dieser Hautdicke (Moldboxers Vorgabe ist 4,5), Kanten gerundet
NARROW = 40.0            # mm2: engere Stellen meldet die Vorschau

SEAL_WALL = 0.6          # hinter einer Nut der Dichtleiste bleibt mindestens so viel (sonst wird sie flacher, Hinweis)
PLATE_CONE = 0.55        # Trennplatte: zwischen dem Loch des Passkegels (Seite 1) und dem Zapfen (Seite 2) mindestens so viel

# Seit 0.145.0 (Nutzer an der Anubis-Bueste: „der Einguss ... so schmal, das ich ein hilfsmittel nutzen müsste“ - oben war es ein
# Schlitz von 8 x 66 mm; an Groot: „solche lücken wie hier bei der figur mit den armen ... Vielleicht bauen wir sowas auch als
# warnung ein“)
LOCK_R0 = 1.5            # Durchbrueche: Loecher bis etwa 3 mm zaehlen nicht (die Figur wird dafuer so weit geschlossen) - so
#                          duenne Silikon-Bruecken reissen beim Abziehen einfach (Anubis: ein Schmuckdetail am Sockel)

COL_PLATE, COL_H1, COL_H2 = '#e0483e', '#4caf50', '#8bd35f'
COL_CLIP, COL_CLAMP, COL_BASE = '#3b82f6', '#f08c2a', '#f2f2f2'
COL_SIL, COL_FIG = '#7fc8e8', '#c9ccd3'

AXES = ('auto', 'x', 'y')
DEFAULTS = dict(axis='auto', cut=0.0, skin=8.0, top=10.0, blur=3.0, wall=3.0, base_h=3.0,
                tol_base=0.25, tol_rim=0.10, tol_clip=0.12, tol_clamp=0.15, tol_cone=0.15,
                clips=True, n_clips=0, clamps=True, n_clamps=0, rib=True, plate_add=0.0, base_add=0.0, fill_text=True, density=1.10,
                layout='print', socket=True, knobs=None, knob_d=KNOB_D, knob_h=KNOB_H, top_small=True, parts=2,
                seal=True, seal_n=2, seal_w=2.0, seal_h=0.7, seal_d=1.0, tol_seal=0.15,       # Dichtleiste (seit 0.144.0)
                fill=False, fill_h=5.0,                                                     # Spaltfueller
                plate=False, plate_t=2.2, rill_n=2, rill_w=1.6, rill_h=0.8, sprue_n=0, sprue_d=6.0,   # Trennplatte
                mouth='round', mouth_d=0.0, mouth_z=0.0,                                    # Oeffnung oben (0 = von selbst), 0.154.0
                chan='auto', chan_w=6.0, chan_d=6.0)                                        # Fliesskanaele
LIMITS = dict(cut=(-200.0, 200.0), skin=(1.0, 20.0), top=(2.0, 30.0), blur=(0.0, 8.0), wall=(1.6, 8.0),
              base_h=(1.0, 10.0), tol_base=(0.0, 1.0), tol_rim=(0.0, 1.0), tol_clip=(0.0, 1.0), tol_clamp=(0.0, 1.0),
              tol_cone=(0.0, 1.0), density=(0.5, 3.0), plate_add=(0.0, 60.0), base_add=(0.0, 30.0),
              knob_d=(1.0, 6.0), knob_h=(0.3, 3.0),
              seal_w=(1.0, 6.0), seal_h=(0.3, 3.0), seal_d=(0.3, 10.0), tol_seal=(0.0, 1.0), fill_h=(0.5, 50.0),
              plate_t=(2.0, 5.0), rill_w=(0.8, 5.0), rill_h=(0.3, 2.5), sprue_d=(2.0, 20.0),
              mouth_d=(0.0, 150.0), mouth_z=(0.0, 200.0), chan_w=(3.0, 15.0), chan_d=(1.0, 15.0))
INTS = dict(seal_n=(1, 3), rill_n=(0, 3), sprue_n=(0, 4))     # ganze Zahlen (seit 0.144.0)
N_CLIPS_MAX = 12
N_CLAMPS_MAX = 8
KNOB_LIM = 2000.0        # mm: Noppen hoechstens so weit von der Mitte der Figur
FIG_MIN = 0.05           # eigene Figur (eigener Sockel, eigene Noppen): Teil mit mindestens diesem Anteil am groessten Teil


class NegMoldError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


def norm(st):
    """Einstellungen vervollstaendigen und in die Grenzen bringen (getippte Werte werden NICHT gerundet)."""
    d = dict(DEFAULTS)
    if st and 'mouth' not in st and 'funnel' in st:             # Form oder Profil von 0.145.0 bis 0.153.2: statt des Trichters die runde
        d['mouth'], d['chan'] = ('round', 'auto') if st['funnel'] else ('none', 'off')          # Oeffnung; ohne Trichter bleibt es so
    for k, v in (st or {}).items():
        if k in d:
            d[k] = v
    for k, (lo, hi) in LIMITS.items():
        try:
            d[k] = float(min(hi, max(lo, float(d[k]))))
        except (TypeError, ValueError):
            d[k] = DEFAULTS[k]
    for k in ('clips', 'clamps', 'rib', 'fill_text', 'socket', 'top_small', 'seal', 'fill', 'plate'):
        d[k] = bool(d[k])
    for k, (lo, hi) in INTS.items():
        try:
            d[k] = int(min(hi, max(lo, int(round(float(d[k]))))))
        except (TypeError, ValueError):
            d[k] = DEFAULTS[k]
    d['knobs'] = _norm_knobs(d['knobs'])
    try:
        d['n_clips'] = int(min(N_CLIPS_MAX, max(0, int(round(float(d['n_clips']))))))
    except (TypeError, ValueError):
        d['n_clips'] = 0
    try:
        d['n_clamps'] = int(min(N_CLAMPS_MAX, max(0, int(round(float(d['n_clamps']))))))
    except (TypeError, ValueError):
        d['n_clamps'] = 0
    if d['mouth'] not in ('round', 'oval', 'none'):
        d['mouth'] = 'round'
    if d['chan'] not in ('auto', 'on', 'off'):
        d['chan'] = 'auto'
    if 0.0 < d['mouth_d'] < 10.0:                               # 0 = von selbst
        d['mouth_d'] = 10.0
    if d['axis'] not in AXES:
        d['axis'] = 'auto'
    if d['layout'] not in ('print', 'assembled'):
        d['layout'] = 'print'
    try:
        d['parts'] = 4 if int(round(float(d['parts']))) == 4 else 2
    except (TypeError, ValueError):
        d['parts'] = 2
    return d


def _norm_knobs(kn):
    """Noppen: None = automatisch, sonst Liste [dx, dy] ab der Mitte der Figur (Welt, mm; genau wie gezogen/getippt)."""
    if kn is None or isinstance(kn, str):
        return None
    out = []
    try:
        for p in list(kn)[:N_KNOBS_MAX]:
            x, y = float(p[0]), float(p[1])
            if math.isfinite(x) and math.isfinite(y):
                out.append([min(KNOB_LIM, max(-KNOB_LIM, x)), min(KNOB_LIM, max(-KNOB_LIM, y))])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return out


# ------------------------------------------------------------ kleine Bausteine
def _cs(pts):
    """Querschnitt aus einem Linienzug (Richtung egal)."""
    P = np.asarray(pts, dtype=np.float64)
    a = 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))
    if a < 0:
        P = P[::-1]
    return mf.CrossSection([np.ascontiguousarray(P)])


def _extr(cs, z0, z1):
    return mf.Manifold.extrude(cs, float(z1 - z0)).translate((0.0, 0.0, float(z0)))


def _box(x0, x1, y0, y1, z0, z1):
    return mf.Manifold.cube((float(x1 - x0), float(y1 - y0), float(z1 - z0))).translate((float(x0), float(y0), float(z0)))


def _rect(x0, y0, x1, y1):
    return _cs([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _rrect(x0, y0, x1, y1, r):
    cs = mf.CrossSection.square((float(x1 - x0), float(y1 - y0))).translate((float(x0), float(y0)))
    if r > 0:
        cs = cs.offset(-r, mf.JoinType.Miter).offset(r, mf.JoinType.Round, 2.0, SEG)
    return cs


def _cone_z(x, y, z0, z1, r0, r1):
    return mf.Manifold.cylinder(float(z1 - z0), float(r0), float(r1), SEG).translate((float(x), float(y), float(z0)))


def _no_dust(m):
    """Splitter ohne Volumen weglassen (_dust_once). Neu gebaut kann Manifold weitere Splitter freilegen (Dreiecke ohne
    Flaeche, ueber die sie hingen, faellt der Aufbau weg - Groot-Mittelstueck): dann noch einmal, hoechstens dreimal."""
    for _i in range(3):
        out = _dust_once(m)
        if out is m:
            break
        m = out
    return m


def _dust_once(m):
    """Splitter ohne Volumen (Schnitte genau in der Bodenflaeche) weglassen. Seit 0.145.0 mit numpy/scipy statt
    Manifold.decompose - das haelt die GIL am Stueck (Groot-Mittelstueck 3,3 s: das Programm stand still, obwohl im
    Hintergrund gerechnet wurde): Teile wie dort ueber gemeinsame KANTEN mit den Ecken von Manifold selbst (merge_from/to_vert;
    ueber eine Ecke oder nach der Lage zusammengelegt hing an Groot ein Splitter am grossen Teil), Volumen je Teil; neu
    gebaut nur, wenn es Splitter gibt. Innere Schalen (Hohlraeume, negatives Volumen) bleiben."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    mesh = m.to_mesh()
    tv = np.asarray(mesh.tri_verts, dtype=np.int64)
    if len(tv) < 2:
        return m
    VP = np.asarray(mesh.vert_properties, dtype=np.float32)
    n = len(VP)
    canon = np.arange(n, dtype=np.int64)
    mfv = np.asarray(mesh.merge_from_vert, dtype=np.int64)
    if len(mfv):
        canon[mfv] = np.asarray(mesh.merge_to_vert, dtype=np.int64)
    t2 = canon[tv]
    nt = len(t2)
    a, b = t2.T.ravel(), t2[:, [1, 2, 0]].T.ravel()
    key = np.minimum(a, b) * np.int64(n) + np.maximum(a, b)
    o = np.argsort(key)
    ks, ts = key[o], np.tile(np.arange(nt), 3)[o]
    same = ks[1:] == ks[:-1]
    G = coo_matrix((np.ones(int(np.count_nonzero(same)), np.int8), (ts[:-1][same], ts[1:][same])), shape=(nt, nt))
    nc, tl = connected_components(G, directed=False)
    if nc < 2:
        return m
    A = VP[:, :3].astype(np.float64)[t2]
    vol = np.einsum('ij,ij->i', A[:, 0], np.cross(A[:, 1], A[:, 2])) / 6.0
    keep = np.abs(np.bincount(tl, weights=vol, minlength=nc))[tl] > 1e-3
    if keep.all() or not keep.any():
        return m
    out = mf.Manifold(mf.Mesh(np.array(VP[:, :3], dtype=np.float32, order='C'),     # Kopie: nanobind will beschreibbare Felder
                              np.ascontiguousarray(t2[keep].astype(np.uint32))))
    if out.status() == mf.Error.NoError and not out.is_empty():
        return out
    q = m.decompose()                                     # Rueckfall (Ecken verschiedener Teile in derselben Lage)
    if len(q) < 2:
        return m
    keep = [p for p in q if abs(p.volume()) > 1e-3]       # wie der Hauptweg: innere Schalen (Hohlraeume) bleiben
    if not keep:
        return m
    return keep[0] if len(keep) == 1 else mf.Manifold.compose(keep)   # getrennte Stuecke: zusammensetzen, ohne Boolesche
    #                                                                     Rechnung (seit 0.144.0; vereinigt dauerte es an
    #                                                                     der Wichtel-Form 23 s)


def _union(parts):
    parts = [p for p in parts if p is not None and not p.is_empty()]
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def _perim(cs):
    s = 0.0
    for P in cs.to_polygons():
        P = np.asarray(P)
        s += float(np.linalg.norm(P - np.roll(P, -1, axis=0), axis=1).sum())
    return s


def _frame(n2, cx, cy, length):
    """Ortssystem an einer Seite: u = nach aussen (Normale n2), v = z (absolut), w = laengs der Seite 0 .. length, Mitte bei
    (cx, cy). -> 3x4-Matrix fuer transform (rechtshaendig, nichts gespiegelt)"""
    n = np.array([n2[0], n2[1], 0.0])
    t = np.array([n2[1], -n2[0], 0.0])
    o = np.array([cx, cy, 0.0]) - t * (length / 2.0)
    return np.array([[n[0], 0.0, t[0], o[0]], [n[1], 0.0, t[1], o[1]], [0.0, 1.0, 0.0, 0.0]], dtype=np.float64)


def _local_box(F, u0, u1, v0, v1, w0, w1):
    return _box(u0, u1, v0, v1, w0, w1).transform(F)


# ------------------------------------------------------------ Figuren, Sockel
def _figures(M, zf=None):
    """Getrennte Figuren, die unten stehen (seit 0.129.2, Nutzer: vier Wichtel zusammengefuegt, „jeweils einzeln vom silikon
    umschlossen“): zusammenhaengende Teile mit mindestens FIG_MIN des groessten Volumens, deren tiefster Punkt hoechstens
    FOOT_H ueber dem tiefsten Punkt von allem liegt. Kleine lose Teile (Straehnen im Bart) und Teile weiter oben gehoeren zur
    Figur darunter. -> [Manifold] (mindestens eine)"""
    parts = M.decompose()
    if len(parts) < 2:
        return [M]
    zf = float(M.bounding_box()[2]) if zf is None else float(zf)
    vols = [p.volume() for p in parts]
    vmax = max(vols)
    out = [p for p, v in zip(parts, vols) if v >= FIG_MIN * vmax and float(p.bounding_box()[2]) <= zf + FOOT_H]
    return out or [parts[int(np.argmax(vols))]]


def _hull_raw(F):
    """Konvexe Huelle des Fussbereichs EINER Figur (bis FOOT_H ueber ihrem tiefsten Punkt) -> (CrossSection, tiefster Punkt,
    Ecken der Figur, Punkte des Fussbereichs)"""
    V = np.asarray(F.to_mesh().vert_properties, dtype=np.float64)[:, :3]
    zf = float(V[:, 2].min())
    pts = [V[V[:, 2] < zf + FOOT_H][:, :2]]
    for dz in (0.3, 1.0, 2.0, 3.0, FOOT_H):
        for P in F.slice(zf + dz).to_polygons():
            P = np.asarray(P, dtype=np.float64)
            if len(P):
                pts.append(P[:, :2])
    P = np.vstack(pts)
    if len(P) < 3:
        raise NegMoldError('Die Figur hat unten keine Standfläche.')
    return mf.CrossSection.hull_points(np.ascontiguousarray(P)), zf, V, P


def _foot_hull(F):
    """Fussabdruck EINER Figur: konvexe Huelle bis FOOT_H ueber ihrem tiefsten Punkt, mindestens so gross, dass die Figur
    durch die Oeffnung passt (Umfang). -> (CrossSection ohne Rand, tiefster Punkt, vergroessert?)"""
    hull, zf, V, P = _hull_raw(F)
    top = mf.CrossSection.hull_points(np.ascontiguousarray(V[:, :2]))
    need = BASE_MIN_RATIO * _perim(top) - 2.0 * math.pi * BASE_MARGIN
    have = _perim(hull)
    grown = hull.area() < 1.0 or have < need
    if grown:                                              # zu klein zum Herausstuelpen: vergroessern (um die Mitte)
        Q = np.vstack([np.asarray(p) for p in hull.to_polygons()])
        c = Q.mean(0) if len(Q) else P.mean(0)
        f = max(1.0, need / max(have, 1e-6)) if hull.area() >= 1.0 else 1.0
        if hull.area() < 1.0:
            hull = mf.CrossSection.circle(max(6.0, need / (2.0 * math.pi)), SEG).translate((float(c[0]), float(c[1])))
        else:
            hull = hull.translate((-float(c[0]), -float(c[1]))).scale((f, f)).translate((float(c[0]), float(c[1])))
    return hull, zf, grown


def _socket(Mi, V, st, figs=None):
    """Sockel aus dem Fussabdruck + Rand - JEDE Figur ihren eigenen (seit 0.129.2; vorher eine Huelle um alles: die Abguesse
    hingen unten an einer gemeinsamen Platte). Beruehren sich die Sockel zweier Figuren, werden sie einer (Warnung). Die
    Oberkante liegt je Sockel EMBED in seiner Figur, die Platte unter dem tiefsten. Ohne Sockel (st['socket'] aus): cs None,
    die Figuren stehen mit ihrem tiefsten Punkt auf der Platte.
    -> dict(cs (alle), regions [dict(cs, z1)], z0, z1, zp, zf, notes, warn, n_fig)"""
    zf = float(V[:, 2].min())
    figs = _figures(Mi, zf) if figs is None else figs           # (Zerlegen dauert bei 375 000 Dreiecken 1,4 s: nur einmal)
    if not st['socket']:
        return dict(cs=None, regions=[], z0=zf, z1=zf, zp=zf, zf=zf, notes=[], warn=[], n_fig=len(figs))
    feet, notes, warn = [], [], []
    for F in figs:
        hull, zfi, grown = _foot_hull(F)
        feet.append((hull.offset(BASE_MARGIN + st['base_add'], mf.JoinType.Round, 2.0, SEG), zfi + EMBED))  # groesser: rundum
        if grown and not notes:
            notes.append(('Sockel vergrößert, damit die Figur durch die Öffnung passt', ()))
    cs = feet[0][0]
    for c, _z in feet[1:]:
        cs = cs + c
    regions, touch = [], 0
    for reg in (cs.decompose() if len(feet) > 1 else [cs]):
        z1s = [z for c, z in feet if (c ^ reg).area() > 1e-6]
        regions.append(dict(cs=reg, z1=min(z1s) if z1s else zf + EMBED))
        touch += len(z1s) if len(z1s) > 1 else 0
    if touch:
        warn.append(('Die Sockel von %d Figuren berühren sich - ihre Abgüsse hängen unten zusammen (Figuren weiter '
                     'auseinanderstellen oder die Sockel kleiner machen)', (touch,)))
    z1 = min(r['z1'] for r in regions)
    zp = z1 - st['base_h']
    z0 = zp - POCKET
    return dict(cs=cs, regions=regions, z0=z0, z1=z1, zp=zp, zf=zf, notes=notes, warn=warn, n_fig=len(figs))


# ------------------------------------------------------------ Spaltfueller, Eingüsse (seit 0.144.0)
def _fill_regions(Mi, sk, st, figs=None):
    """Spaltfueller (Moldboxer „Mold Base Filler“ / „Master Gap Sealer“): je Figur die konvexe Huelle ihres Fussbereichs, von
    der Platte (mit Sockel: ab seiner Oberkante) bis fill_h ueber ihrem tiefsten Punkt - nie ueber die Unterseite der Figur.
    Die Silikonhaut ist unten dann ueber die ganze Huelle offen (grosser Einguss), das Silikon-Kreuz zwischen den Beinen
    entfaellt. -> [dict(cs, zb, zt)]"""
    if not st['fill']:
        return []
    out = []
    for F in (_figures(Mi, sk['zf']) if figs is None else figs):
        hull, zf = _hull_raw(F)[:2]
        if hull.area() < 1.0:
            continue
        zb = sk['zp']
        for reg in sk['regions']:                                 # mit Sockel: ueber dem Sockel dieser Figur
            if (reg['cs'] ^ hull).area() > 1e-6:
                zb = max(zb, reg['z1'])
        zt = zf + st['fill_h']
        if zt > zb + 0.05:
            out.append(dict(cs=hull, zb=float(zb), zt=float(zt)))
    return out


def _fill_solid(Mi, fr):
    """Spaltfueller als Koerper: Schichten FILL_STEP hoch, je Schicht die Huelle ohne alles, was die Figur in dieser Hoehe
    oder darunter schon bedeckt (so reicht er bis an die Unterseite der Figur, nie darueber; ueberlappt sie hoechstens um eine
    Schicht - mit ihr zusammen drucken). -> Manifold oder None"""
    if not fr:
        return None
    z0, z1 = min(f['zb'] for f in fr), max(f['zt'] for f in fr)
    grid = [float(z) for z in np.arange(z0, z1, FILL_STEP)]
    cache, slabs = {}, []
    for f in fr:
        lev = [f['zb']] + [z for z in grid if f['zb'] + 1e-6 < z < f['zt'] - 1e-6] + [f['zt']]
        U, cur, z_cur, z_end = None, None, None, None
        for a, b in zip(lev, lev[1:]):
            s = cache.get(round(a, 6))
            if s is None:                                            # 0,2 mm in die Figur hinein (fast deckungsgleiche Waende
                s = cache[round(a, 6)] = Mi.slice(float(a)).offset(-0.2, mf.JoinType.Miter, 2.0).simplify(0.02)
                #                                                      machten beim Vereinigen Hunderte Splitter-Stuecke)
            U = s if U is None else U + s
            q = f['cs'] - U
            if q.is_empty() or q.area() < 1e-3:
                break                                                # alles bedeckt: darueber kommt nichts mehr
            if cur is None or abs(q.area() - cur.area()) > 1e-3:     # die Flaeche schrumpft nur: gleich gross = gleich
                if cur is not None:
                    slabs.append(_extr(cur, z_cur - (0.002 if z_cur > f['zb'] else 0.0), a))
                cur, z_cur = q, a
            z_end = b
        if cur is not None:
            slabs.append(_extr(cur, z_cur - (0.002 if z_cur > f['zb'] else 0.0), z_end))
    return _union(slabs)


def _sdf_extra(sd, G, fr, sprues):
    """Spaltfueller und Eingüsse ins Abstandsfeld (wie der Sockel: 2D-Abstand zum Umriss mit z verknuepft). Der Fueller reicht
    je Rastersaeule bis an die Unterseite der Figur (erster Nulldurchgang des Feldes ueber seinem Boden, linear genau)."""
    if not fr and not sprues:
        return sd
    import shapely
    h, org, (nx, ny, nz) = G['h'], G['org'], G['n']
    reach = G['reach'] + 1.0
    zs = org[2] + h * np.arange(nz)

    def block(b):                                                # Rasterbereich um ein Rechteck (x0, y0, x1, y1)
        i0 = int(max(0, math.floor((b[0] - reach - org[0]) / h)))
        i1 = int(min(nx, math.ceil((b[2] + reach - org[0]) / h) + 1))
        j0 = int(max(0, math.floor((b[1] - reach - org[1]) / h)))
        j1 = int(min(ny, math.ceil((b[3] + reach - org[1]) / h) + 1))
        X, Y = np.meshgrid(org[0] + h * np.arange(i0, i1), org[1] + h * np.arange(j0, j1), indexing='ij')
        return i0, i1, j0, j1, X, Y
    for f in fr:
        i0, i1, j0, j1, X, Y = block(f['cs'].bounds())
        if i1 <= i0 or j1 <= j0:
            continue
        poly = _shp(f['cs'])
        inside = shapely.contains_xy(poly, X, Y)
        dist = shapely.distance(poly.boundary, shapely.points(X.ravel(), Y.ravel())).reshape(X.shape)
        d2 = np.where(inside, -dist, dist)
        k0 = int(max(0, min(nz - 1, math.ceil((f['zb'] - org[2]) / h))))
        k1 = int(max(k0, min(nz - 1, math.floor((f['zt'] - org[2]) / h) + 1)))
        kk = int(min(nz, k1 + math.ceil(reach / h) + 2))
        sub = sd[i0:i1, j0:j1, :]
        inn = sub[:, :, k0:k1 + 1] <= 0.0
        has = inn.any(axis=2)
        kf = np.argmax(inn, axis=2) + k0                         # erste Schicht in der Figur
        km = np.maximum(kf - 1, 0)
        a = np.take_along_axis(sub, km[:, :, None], axis=2)[:, :, 0].astype(np.float64)
        bb = np.take_along_axis(sub, kf[:, :, None], axis=2)[:, :, 0].astype(np.float64)
        zc = zs[km] + h * np.clip(a / np.maximum(a - bb, 1e-9), 0.0, 1.0)
        zc = np.where(kf > k0, zc, f['zb'])                       # schon am Boden in der Figur: dort fuellt sie selbst
        zt = np.where(has, np.minimum(f['zt'], zc), f['zt'])
        dz = np.maximum(f['zb'] - zs[None, None, :kk], zs[None, None, :kk] - zt[:, :, None])
        dd = d2[:, :, None]
        pr = np.sqrt(np.maximum(dd, 0.0) ** 2 + np.maximum(dz, 0.0) ** 2) + np.minimum(np.maximum(dd, dz), 0.0)
        np.minimum(sub[:, :, :kk], pr.astype(np.float32), out=sub[:, :, :kk])
    for sp in sprues:                                            # Zylinder nach oben offen (durch die Oberkante)
        r = sp['r']
        i0, i1, j0, j1, X, Y = block((sp['x'] - r, sp['y'] - r, sp['x'] + r, sp['y'] + r))
        if i1 <= i0 or j1 <= j0:
            continue
        k0 = int(max(0, math.floor((sp['zb'] - reach - org[2]) / h)))
        d2 = (np.hypot(X - sp['x'], Y - sp['y']) - r)[:, :, None]
        dz = (sp['zb'] - zs[k0:])[None, None, :]
        pr = np.sqrt(np.maximum(d2, 0.0) ** 2 + np.maximum(dz, 0.0) ** 2) + np.minimum(np.maximum(d2, dz), 0.0)
        np.minimum(sd[i0:i1, j0:j1, k0:], pr.astype(np.float32), out=sd[i0:i1, j0:j1, k0:])
    return sd


def _sprue_pos(Mi, sk, ys, st, figs=None):
    """Eingüsse oben (Moldboxer „Casting Input“, nur mit Trennplatte): je Figur sprue_n Zylinder in der Trennebene auf den
    hoechsten Stellen ihres Schnitts bei y = ys - so liegt jeder Einguss zur Haelfte in beiden Silikonhaelften. Der Platz mit
    der hoechsten Auflage unter dem ganzen Zylinder zuerst, die naechsten mindestens Durchmesser + 3 mm daneben.
    -> [dict(x, y, zb, r)]"""
    n, r = st['sprue_n'], st['sprue_d'] / 2.0
    if not (st['plate'] and n):
        return []
    import shapely
    out = []
    for F in (_figures(Mi, sk['zf']) if figs is None else figs):
        sec = F.rotate((-90.0, 0.0, 0.0)).slice(-ys)              # Schnitt bei y = ys, Koordinaten (x, z)
        if sec.is_empty():
            continue
        poly = _shp(sec)
        b = sec.bounds()
        xs = np.arange(b[0], b[2] + 1e-9, 0.2)
        zz = np.arange(b[1], b[3] + 1e-9, 0.1)
        if len(xs) < 2 or len(zz) < 2:
            continue
        XX, ZZ = np.meshgrid(xs, zz, indexing='ij')
        ins = shapely.contains_xy(poly, XX, ZZ)
        top = np.where(ins.any(axis=1), np.where(ins, ZZ, -1e9).max(axis=1), -1e9)   # Oberkante je x
        k = max(1, int(round(r / 0.2)))
        seat = np.array([top[max(0, i - k):i + k + 1].min() for i in range(len(xs))])
        taken = []
        for _i in range(n):
            ok = seat > -1e8
            for x0 in taken:
                ok &= np.abs(xs - x0) >= 2.0 * r + 3.0
            if not ok.any():
                break
            i = int(np.argmax(np.where(ok, seat, -1e18)))
            taken.append(float(xs[i]))
            out.append(dict(x=float(xs[i]), y=float(ys), zb=float(seat[i] - SPRUE_EMBED), r=float(r)))
    return out


def _fig_gap(figs):
    """Kleinster Abstand zweier Figuren in der Draufsicht (mm) - None bei einer Figur"""
    if len(figs) < 2:
        return None
    G = [_shp(F.project()) for F in figs]
    return min(G[i].distance(G[j]) for i in range(len(G)) for j in range(i + 1, len(G)))


def _pins(cs, st):
    """3 Passstifte: Dreieck mit groesster Flaeche auf dem nach innen versetzten Umriss des Sockels -> (Liste, Hinweise)"""
    r_in = PIN_D / 2.0 + st['tol_base'] + 1.5
    inset = cs.offset(-r_in, mf.JoinType.Round, 2.0, SEG)
    pins = []
    if inset.area() > 1.0:
        Q = np.vstack([np.asarray(p) for p in inset.to_polygons()])
        c = Q.mean(0)
        a = Q[np.argmax(((Q - c) ** 2).sum(1))]
        b = Q[np.argmax(((Q - a) ** 2).sum(1))]
        ar = np.abs((b[0] - a[0]) * (Q[:, 1] - a[1]) - (b[1] - a[1]) * (Q[:, 0] - a[0]))
        e = Q[np.argmax(ar)]
        for p in (a, b, e):
            q = c + (p - c) * 0.85
            if all(np.hypot(q[0] - x[0], q[1] - x[1]) > PIN_D * 2.0 for x in pins):
                pins.append((float(q[0]), float(q[1])))
    notes = [] if len(pins) >= 2 else [('Sockel zu klein für Passstifte - er sitzt nur in der Tasche', ())]
    return pins, notes


# ------------------------------------------------------------ Noppen ohne Sockel (Weltkoordinaten der Figur)
def knob_ref(M):
    """Bezug der Noppen: Mitte der Figur (x, y) und ihr tiefster Punkt z - die Noppen wandern mit der Figur."""
    b = np.asarray(M.bounding_box(), dtype=np.float64)
    return float((b[0] + b[3]) / 2.0), float((b[1] + b[4]) / 2.0), float(b[2])


def stand_cs(M, st, figs=None):
    """Standflaeche: Querschnitt der Figur in Hoehe der Noppen-Oberkante (dort muss die Figur das Loch umschliessen) - mit
    Spaltfueller (seit 0.144.0) auch das Fuellstueck: dort duerfen Noppen ebenso sitzen. figs: einzelne Figuren (figuren), falls bekannt"""
    zf = knob_ref(M)[2]
    cs = M.slice(float(zf + st['knob_h']))
    for h_ in _fill_hulls(M, st, zf, figs):
        cs = cs + h_
    return cs


def _fill_hulls(M, st, zf, figs=None):
    """Spaltfueller in Hoehe der Noppen (Welt): je Figur die Huelle ihres Fussbereichs, wenn der Fueller so hoch reicht"""
    if not st.get('fill') or st['fill_h'] <= st['knob_h'] + 0.05:
        return []
    return [_hull_raw(F)[0] for F in (_figures(M, zf) if figs is None else figs)]


def _shp(cs):
    """CrossSection -> shapely: Ringe gerade-ungerade gefuellt (Inseln in Loechern bleiben erhalten)"""
    from shapely.geometry import Polygon
    g = Polygon()
    for r in cs.to_polygons():
        r = np.asarray(r, dtype=np.float64)
        if len(r) >= 3:
            g = g.symmetric_difference(Polygon(r).buffer(0))
    return g


def knob_state(stand, x, y, st):
    """'ok' (Loch rundum in der Figur), 'part' (nicht ganz unter der Figur) oder 'out' (neben der Figur)"""
    r = st['knob_d'] / 2.0 + st['tol_base']
    c = mf.CrossSection.circle(r + KNOB_WALL, SEG).translate((float(x), float(y)))
    if (c - stand).area() < 1e-3:
        return 'ok'
    c0 = mf.CrossSection.circle(r, SEG).translate((float(x), float(y)))
    return 'out' if (c0 ^ stand).area() < 1e-3 else 'part'


def figuren(M):
    """Die einzelnen Figuren von M (Welt) - aendert sich mit keiner Einstellung, also einmal je Figur"""
    return _figures(M, knob_ref(M)[2])


def auto_knobs(M, st, figs=None):
    """Noppen automatisch (Welt): auf der Standflaeche, so weit innen, dass das Loch mit Wand hineinpasst. Je Teilflaeche
    (Fuss) der Punkt mit dem groessten Abstand zum Rand; sind es mehr als KNOB_AUTO, die mit dem groessten Dreieck. Zwei
    Teilflaechen: ihre Mitten + ein dritter Punkt; eine (Figur mit eigenem Sockel): Dreieck wie die Stifte im Sockel. -> [(x, y)]"""
    zf = knob_ref(M)[2]
    out = []
    for F in figs or figuren(M):                            # jede Figur ihre eigenen (seit 0.129.2: mehrere Figuren)
        stand = F.slice(float(zf + st['knob_h']))
        for h_ in _fill_hulls(F, st, zf, [F]):              # mit Spaltfueller: die ganze Huelle (seit 0.144.0)
            stand = stand + h_
        out += _auto_knobs_one(stand, st)
    return out


def _auto_knobs_one(stand, st):
    """Noppen fuer EINE Figur aus ihrer Standflaeche (Schnitt in Noppenhoehe) -> [(x, y)]"""
    from shapely.ops import polylabel
    r_need = st['knob_d'] / 2.0 + st['tol_base'] + KNOB_WALL
    inset = stand.offset(-r_need, mf.JoinType.Round, 2.0, SEG)
    if inset.area() < 1e-4:
        return []
    comps = []
    for c in inset.decompose():
        g = _shp(c)
        if g.is_empty or g.area < 1e-4:
            continue
        g = max(getattr(g, 'geoms', [g]), key=lambda q: q.area)
        p = polylabel(g, tolerance=0.02)
        comps.append((g, (float(p.x), float(p.y))))
    if not comps:
        return []
    comps.sort(key=lambda c: -c[0].area)
    poles = [p for _g, p in comps[:12]]

    def tri(a, b, c):
        return abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0
    if len(poles) >= KNOB_AUTO:
        import itertools
        best = max(itertools.combinations(range(len(poles)), KNOB_AUTO),
                   key=lambda ix: (round(tri(*[poles[i] for i in ix]), 3),
                                   sum(math.dist(poles[i], poles[j]) for i in ix for j in ix)))
        return [poles[i] for i in sorted(best)]
    # weniger Teilflaechen: Punkte darin (Ecken der Flaeche, etwas zur Mitte geschoben), das Dreieck moeglichst gross - eine
    # Flaeche (Figur mit eigenem Sockel, Nutzer 0.129.0) bekommt ein Dreieck wie die Stifte im Sockel (_pins), nicht eine Linie
    from shapely.geometry import Point
    cand = []
    for g, p in comps[:12]:
        for v in np.asarray(g.exterior.coords)[:-1]:
            q = (p[0] + (v[0] - p[0]) * 0.85, p[1] + (v[1] - p[1]) * 0.85)
            if g.contains(Point(q)):
                cand.append((float(q[0]), float(q[1])))
    gap = 2.0 * st['knob_d'] + 2.0
    if len(poles) == 2:
        pts = list(poles)                                   # zwei Fuesse: je eine Noppe in der Mitte
    else:
        if not cand:
            return poles
        a = max(cand, key=lambda q: math.dist(q, poles[0]))
        b = max(cand, key=lambda q: math.dist(q, a))
        if math.dist(a, b) < gap:
            return poles                                    # zu klein fuer mehrere: eine Noppe in der Mitte
        pts = [a, b]
    e = max(cand, key=lambda q: tri(pts[0], pts[1], q)) if cand else None
    if e is not None and tri(pts[0], pts[1], e) > 1e-6 and min(math.dist(e, p) for p in pts) >= gap:
        pts.append(e)
    return pts


def knob_world(M, st, figs=None):
    """Lage der Noppen (Welt): gesetzte (st['knobs'] ab der Mitte der Figur) oder automatische -> [(x, y)]"""
    if st['knobs'] is None:
        return [tuple(p) for p in auto_knobs(M, st, figs)]
    cx, cy, _zf = knob_ref(M)
    return [(cx + dx, cy + dy) for dx, dy in st['knobs']]


def _knob(x, y, z0, d, h):
    """Noppe auf der Platte (z0 = Oberseite): Zylinder, oben mit kleiner Fase"""
    r = d / 2.0
    ch = min(KNOB_CH, 0.3 * h, 0.3 * r)
    return _cone_z(x, y, z0 - 0.01, z0 + h - ch, r, r) + _cone_z(x, y, z0 + h - ch - 0.001, z0 + h, r, r - ch)


# ------------------------------------------------------------ Abstandsfeld, Hohlraum, Schale
def _grow(lo, hi, st):
    """Raster so viel groesser, dass Fliesskanaele und eine eingestellte Oeffnung hineinpassen (in 5-mm-Stufen: das Abstandsfeld bleibt
    beim Schieben des Reglers im Zwischenspeicher)"""
    g = st['chan_d'] if chan_on(st) else 0.0
    if st['mouth'] != 'none' and st['mouth_d'] > 0.0:
        half = min(hi[0] - lo[0], hi[1] - lo[1]) / 2.0 + st['skin'] + 3.0 * st['blur'] + 3.0
        g = max(g, st['mouth_d'] / 2.0 + 6.0 - half)
    return 5.0 * math.ceil(max(0.0, g) / 5.0 - 1e-9)


def _grid(lo, hi, sk, st):
    reach = st['skin'] + 3.0 * st['blur'] + st['wall'] + 3.0 + _grow(lo, hi, st)      # Silikon + Schale passen hinein
    b = sk['cs'].bounds() if sk['cs'] is not None else (lo[0], lo[1], hi[0], hi[1])
    x0, x1 = min(lo[0], b[0]) - reach, max(hi[0], b[2]) + reach
    y0, y1 = min(lo[1], b[1]) - reach, max(hi[1], b[3]) + reach
    zp = sk['zp']
    ztop = float(hi[2] + st['top'])                                 # Oberkante = Fuellhoehe
    z1 = max(hi[2] + st['skin'] + 3.0 * st['blur'], ztop) + st['wall'] + 2.0
    vol = (x1 - x0) * (y1 - y0) * (z1 - zp + 3.0)
    h = float(min(H_MAX, max(H_MIN, (vol / N_CELLS) ** (1.0 / 3.0))))
    ys = (lo[1] + hi[1]) / 2.0 + st['cut']
    ys = min(hi[1] - 1.0, max(lo[1] + 1.0, ys))
    jb = int(math.ceil((ys - y0) / h))
    ny = jb + int(math.ceil((y1 - ys) / h)) + 1
    kb = int(math.ceil(3.0 / h))                          # Rasterebene k = kb liegt genau auf der Plattenoberseite zp
    nz = kb + int(math.ceil((z1 - zp) / h)) + 1
    nx = int(math.ceil((x1 - x0) / h)) + 1
    org = np.array([x0, ys - jb * h, zp - kb * h])
    kt = min(nz - 2, int(math.ceil((ztop - org[2]) / h)))   # erste Rasterebene auf / ueber der Oberkante
    return dict(h=h, org=org, n=(nx, ny, nz), js=jb, kp=kb, kt=kt, ys=float(ys), reach=reach, ztop=ztop)


def _sdf(T, sk, G):
    """Vorzeichenbehafteter Abstand (innen negativ) zu Figur + Sockel an allen Rasterpunkten -> float32 (nx, ny, nz)"""
    from . import deform
    import shapely
    h, org, (nx, ny, nz) = G['h'], G['org'], G['n']
    reach = G['reach'] + 1.0
    xs = org[0] + h * np.arange(nx)
    ys = org[1] + h * np.arange(ny)
    zs = org[2] + h * np.arange(nz)
    X, Y = np.meshgrid(xs, ys, indexing='ij')
    sd = deform.Field(T).gitter(org, h, (nx, ny, nz), reach)
    if sk['cs'] is None:                                  # ohne Sockel: nur die Figur
        return sd
    # Sockel: je ein Prisma (2D-Abstand zum Umriss, mit z kombiniert) - mehrere Figuren: jede ihren eigenen
    pts2 = shapely.points(X.ravel(), Y.ravel())
    for reg in sk['regions']:
        poly = _shp(reg['cs'])
        inside = shapely.contains_xy(poly, X, Y)
        dist = shapely.distance(poly.boundary, pts2).reshape(X.shape)
        d2 = np.where(inside, -dist, dist)[:, :, None]
        dz = np.maximum(sk['z0'] - zs, zs - reg['z1'])[None, None, :]
        pr = np.sqrt(np.maximum(d2, 0.0) ** 2 + np.maximum(dz, 0.0) ** 2) + np.minimum(np.maximum(d2, dz), 0.0)
        np.minimum(sd, pr.astype(np.float32), out=sd)
    return sd


def _sign_fix(sd, h):
    """Inseln mit falschem Vorzeichen im Abstandsfeld (seit 0.145.0; Pruefer an Groot, 2 Mio. Dreiecke: einzelne Punkte 6 mm
    VOR der Figur als „innen“ - die Schale war bei Haut 2 mm dort nur 0,2 mm dick). Ein echter Teil der Figur (sd <= 0) reicht
    bis an seine Oberflaeche, hat also Zellen mit |sd| nahe 0; eine Insel ohne solche Zelle ist ein Rechenfehler -> Vorzeichen
    umdrehen (der Betrag stimmt). Ebenso „aussen“-Inseln tief in der Figur. -> (Feld, Zahl umgedrehter Zellen)"""
    from scipy import ndimage
    lim = 1.5 * h
    out, n_fix = sd, 0
    for neg in (True, False):
        msk = (out <= 0.0) if neg else (out > 0.0)
        lab, n = ndimage.label(msk)
        if n < 2:
            continue
        nah = np.bincount(lab[np.abs(out) <= lim], minlength=n + 1)     # je Insel: Zellen nahe der Flaeche
        bad = np.nonzero(nah[1:] == 0)[0] + 1
        if not len(bad):
            continue
        if out is sd:
            out = sd.copy()
        m = np.isin(lab, bad)
        out[m] = -out[m]
        n_fix += int(np.count_nonzero(m))
    return out, n_fix


def _demold(g, js):
    """Entformbar: jede Haelfte von der Trennflaeche (Rasterebene js) bis zur aeussersten Stelle gefuellt - laengs der
    Zugrichtung faellt das Feld bis js und steigt danach, also hat die Flaeche keinen Hinterschnitt."""
    a = np.minimum.accumulate(g[:, :js + 1, :], axis=1)
    b = np.minimum.accumulate(g[:, js:, :][:, ::-1, :], axis=1)[:, ::-1, :]
    out = np.empty_like(g)
    out[:, :js, :] = a[:, :js, :]
    out[:, js + 1:, :] = b[:, 1:, :]
    out[:, js, :] = np.minimum(a[:, js, :], b[:, 0, :])
    return out


def _sdist2(f, h):
    """2D-Abstand (mm, innen negativ) zur Nulllinie einer Feld-Schicht, feiner als das Raster: je Randzelle der Fusspunkt auf
    der Nulllinie (lineare Naeherung), dann der Abstand zum Fusspunkt der naechsten Randzelle - glatt, ohne Stufen."""
    from scipy import ndimage
    M = f < 0.0
    if not M.any():
        return np.full(f.shape, 1e3, dtype=np.float32)
    if M.all():
        return np.full(f.shape, -1e3, dtype=np.float32)
    E = np.zeros_like(M)
    a = M[1:, :] != M[:-1, :]
    E[1:, :] |= a
    E[:-1, :] |= a
    a = M[:, 1:] != M[:, :-1]
    E[:, 1:] |= a
    E[:, :-1] |= a
    f = f.astype(np.float64)
    gx, gy = np.gradient(f, h)
    g2 = np.maximum(gx * gx + gy * gy, 1e-12)
    L = np.abs(f) / np.sqrt(g2)
    t = f / g2 * np.where(L > h, h / np.maximum(L, 1e-12), 1.0)     # Fusspunkt hoechstens eine Rasterweite weg
    I = np.arange(f.shape[0])[:, None] * h
    J = np.arange(f.shape[1])[None, :] * h
    px, py = I - t * gx, J - t * gy
    bi, bj = ndimage.distance_transform_edt(~E, return_distances=False, return_indices=True)
    d = np.hypot(I - px[bi, bj], J - py[bi, bj])
    return np.where(M, -d, d).astype(np.float32)


def _traps(f, G, wall=None):
    """Hohlraum-Zellen, aus denen Luft nicht (nur waagrecht oder steigend) bis zur Oberkante kommt - ohne die Figur, also
    nur, was die Schale einschliesst. wall (seit 0.144.0, Trennplatte): Rasterebene in y, durch die nichts geht - jede
    Kammer braucht ihre eigenen Haelse. -> (Label-Feld, Anzahl)"""
    from scipy import ndimage
    kp, kt = G['kp'], G['kt']
    cav = f <= 0.0
    cav[:, :, :kp] = False
    cav[:, :, kt + 1:] = False
    if wall is not None:
        cav[:, wall, :] = False
    exits = np.zeros_like(cav)
    exits[:, :, kt] = True
    return ndimage.label(cav & ~_vented(cav, exits))


def _necks(g, G, st, wall=None, sd=None, vents=None):
    """Oben offen, ohne Luftfallen an der Schale: jede Kuppe des Hohlraums, aus der Luft nicht bis zur Oberkante kommt,
    bekommt einen senkrechten Hals bis oben (wie im Video ueber dem Kopf). Querschnitt = der Hohlraum NECK_D * Haut unter
    ihrem hoechsten Punkt - so folgt der Hals der Form, und die Schulter darunter ist steiler als 45 Grad. Wiederholt, bis
    alles entlueftet ist. Seit 0.146.0 (Nutzer: „Entlüftungen schlanker“): kostete ein Hals mehr als VENT_WASTE mal so viel
    Silikon, wie Luft in seiner Falle ist, wird er eine duenne Entlueftung (Radius VENT_R) an der hoechsten Stelle der Falle -
    dort, wo ueber ihr am wenigsten Figur liegt (sd), mit Trennplatte nahe an ihr (kurzer Weg beim Entformen). vents: Liste,
    in die je duenner Entlueftung ein dict(x, y, z) kommt. -> (Feld, Anzahl neuer Haelse)"""
    from scipy import ndimage
    h, kt = G['h'], G['kt']
    nd = max(1, int(round(max(NECK_MIN, NECK_D * st['skin']) / h)))
    vmin = max(1.0, 3.0 * h ** 3)
    rv = max(VENT_R, 1.2 * h)
    out = g.copy()
    made = 0
    for _it in range(8):
        lab, n = _traps(out, G, wall)
        if not n:
            break
        added = False
        for c, sl in enumerate(ndimage.find_objects(lab), start=1):
            if sl is None:
                continue
            sub = lab[sl] == c
            if float(sub.sum()) * h ** 3 < vmin:
                continue
            ks = np.nonzero(sub.any(axis=(0, 1)))[0]
            kc = max(int(ks.min()) + 1, int(ks.max()) - nd) if ks.max() > ks.min() else int(ks.max())
            fp = np.zeros(out.shape[:2], dtype=bool)
            fp[sl[0], sl[1]] = sub[:, :, kc:].any(axis=2)
            # Hals = Hohlraum ab Schicht K senkrecht hoch, begrenzt auf die Grundflaeche der Kuppe (+ NECK_PAD); als max/min
            # von Feldern, die hoechstens 1 je mm steigen - so bleibt die Wand ueberall mindestens so dick
            dfp = ((ndimage.distance_transform_edt(~fp) - ndimage.distance_transform_edt(fp)) * h - NECK_PAD).astype(np.float32)
            K = sl[2].start + kc
            col = np.minimum.accumulate(out[:, :, K:], axis=2)
            neck = np.maximum(col, dfp[:, :, None])
            v_air = float(sub.sum()) * h ** 3
            v_neck = float(np.count_nonzero((neck[:, :, :kt + 1 - K] <= 0.0) & (out[:, :, K:kt + 1] > 0.0))) * h ** 3
            if v_neck > VENT_WASTE * v_air and v_neck > VENT_MIN_ML * 1000.0:
                top = np.zeros(out.shape[:2], dtype=bool)          # hoechste Schicht der Falle
                top[sl[0], sl[1]] = sub[:, :, int(ks.max())]
                ii, jj = np.nonzero(top)
                score = np.zeros(len(ii))
                if sd is not None:                                # Figur darueber versperrt den Weg der Luft
                    score += 1000.0 * (sd[ii, jj, K:kt + 1] <= 0.0).sum(axis=1)
                if wall is not None:
                    score += np.abs(jj - wall)
                c0 = int(np.argmin(score))
                I = np.arange(out.shape[0])[:, None] - ii[c0]
                J = np.arange(out.shape[1])[None, :] - jj[c0]
                dv = (np.hypot(I, J) * h - rv).astype(np.float32)
                neck = np.maximum(col, dv[:, :, None])
                if vents is not None:
                    o_ = G['org']
                    vents.append(dict(x=float(o_[0] + h * ii[c0]), y=float(o_[1] + h * jj[c0]),
                                      z=float(o_[2] + h * (sl[2].start + int(ks.max()))), ml=v_neck / 1000.0))
            np.minimum(out[:, :, K:], neck, out=out[:, :, K:])
            added = True
            made += 1
        if not added:
            break
    return out, made


def _cavity_field(sd, G, st):
    """Feld der Silikon-Aussenseite (<= 0: Hohlraum): unscharfer Doppelgaenger der Figur (Haut ueberall mindestens
    MIN_FRAC * Hautdicke), Haelse bis zur Oberkante ueber allen Kuppen, je Haelfte entformbar. Flache Decken innen bleiben
    (die Schale druckt sie stehend als Bruecke; die Innenseite formt nur die Aussenseite des Silikons) - 45-Grad-Daecher
    machten aus jeder flachen Kuppe eine Spitze mit eigenem Hals (an Evee 8 statt 2 Oeffnungen). -> (Feld, Anzahl Haelse)"""
    from scipy import ndimage
    kp, js, h = G['kp'], G['js'], G['h']
    wall = js if st['plate'] else None                    # Trennplatte: zwei Kammern, jede mit eigenen Haelsen (seit 0.144.0)
    vents = []                                            # duenne Entlueftungen statt teurer Haelse (seit 0.146.0)
    s = sd.copy()
    for i in range(1, kp + 1):                            # unter der Platte gespiegelt: Haut trifft senkrecht auf die Platte
        s[:, :, kp - i] = s[:, :, min(s.shape[2] - 1, kp + i)]
    bl = ndimage.gaussian_filter(s, st['blur'] / h, mode='nearest') if st['blur'] > 0 else s
    pad = SKIN_PAD * h                                    # Zuschlag: zwischen den Rasterpunkten bleibt es so mindestens MIN_FRAC
    g = _demold(np.minimum(bl, s + st['skin'] * (1.0 - MIN_FRAC) - pad) - st['skin'], js)
    g, n1 = _necks(g, G, st, wall, sd, vents)
    # Kanten im Feld runden (ein Glaetten des fertigen Netzes wellt die Waende), danach wieder exakt entformbar und entlueftet.
    # Das Runden zieht die Wand an spitzen Stellen der Figur (Ohren, Schwanz) zu ihr hin: dort wieder mindestens MIN_FRAC * Haut
    # (seit 0.130.3; bei 1 mm Haut sonst stellenweise 0,03 statt 0,75 mm) - Entformen und Haelse senken das Feld nur, halten das
    g = _demold(np.minimum(_smooth_halves(g, js, SMOOTH), s - MIN_FRAC * st['skin'] - pad), js)
    v1 = len(vents)
    g, n2 = _necks(g, G, st, wall, sd, vents)
    if n2:
        g = _demold(g, js)
    # Entlueftungen aus dem ersten Durchgang: das Glaetten kann sie schliessen, dann kam im zweiten eine neue an ihrer Stelle -
    # gezaehlt wird, was am Ende offen ist (je Lage nur einmal)
    seen, keep = set(), []
    for v in vents[v1:] + vents[:v1]:
        k = (round(v['x'] / (2.0 * VENT_R)), round(v['y'] / (2.0 * VENT_R)))
        if k not in seen:
            seen.add(k)
            keep.append(v)
    return g, n1 + n2, keep


def _smooth_halves(g, js, sigma):
    """Gauss je Haelfte, an der Trennflaeche gespiegelt (die Trennflaeche selbst nur in ihrer Ebene): ueber die Fuge hinweg
    geglaettet bluete ein Hals, der nur in einer Haelfte liegt, in die andere und machte dort die Wand duenn."""
    from scipy import ndimage
    out = np.empty_like(g)
    m = ('nearest', 'reflect', 'nearest')
    out[:, :js, :] = ndimage.gaussian_filter(g[:, :js, :], sigma, mode=m)
    out[:, js + 1:, :] = ndimage.gaussian_filter(g[:, js + 1:, :], sigma, mode=m)
    out[:, js, :] = ndimage.gaussian_filter(g[:, js, :], sigma, mode='nearest')
    return out


def _seam_join(g, js, h):
    """Ueber die Trennflaeche stetig: in jeder Haelfte hoechstens der Abstand zum Hohlraum-Querschnitt IN der Trennflaeche.
    Sonst endet ein Hals, der nur in einer Haelfte liegt, an der Fuge mit einer Wand von einer Rasterweite in der anderen
    Haelfte. Der Hohlraum bleibt gleich (neu ist nur das Feld daneben: die Wand dahinter wird so dick wie ueberall)."""
    d = (np.abs(np.arange(g.shape[1]) - js).astype(np.float32) * np.float32(h))[None, :, None]
    s = g[:, js:js + 1, :]
    e = np.where(s > 0.0, np.sqrt(np.maximum(s, 0.0) ** 2 + d * d), np.maximum(s, d))
    return np.minimum(g, e)


def _outer_field(g, G, st):
    """Aussenseite der Schale (<= 0: innen): Hohlraum + Wandstaerke (das Feld steigt hoechstens 1 je mm - Doppelgaenger,
    Glaetten, Entformen und Haelse erhalten das -, also ist die Wand ueberall mindestens so dick; ein neu berechneter Abstand
    machte die Aussenseite facettig). Kehlen gerundet: wo zwei Flaechen innen zusammenstossen (Kappe hinter einem Hals auf
    einer Kuppe), zeichnete Marching Cubes die scharfe Kehle zackig; min(F, Gauss(F)) fuellt sie aus und laesst alles
    andere, wie es ist. Darunter 45-Grad-Stuetzen: jede Schicht ragt hoechstens eine Rasterweite ueber die darunter
    hinaus - die Haelften drucken stehend ohne Stuetzmaterial. Wo die Schale selbst fast 45 Grad steil ist, sprangen die
    Stuetzen von Schicht zu Schicht an und aus (Treppen bis 0,2 mm, im Bild ein Lambda); dort wird die Stuetzflaeche
    nachgeglaettet - nie duenner als die Wand."""
    from scipy import ndimage
    h, kp, kt = G['h'], G['kp'], G['kt']
    F = (_seam_join(g, G['js'], h) - st['wall']).astype(np.float32)
    np.minimum(F, ndimage.gaussian_filter(F, FILLET, mode='nearest'), out=F)
    F0 = F.copy()
    act = np.zeros(F.shape, dtype=bool)
    for k in range(kt - 1, kp - 1, -1):
        s = _sdist2(F[:, :, k + 1], h) + h
        act[:, :, k] = s < F[:, :, k]
        np.minimum(F[:, :, k], s, out=F[:, :, k])
    if act.any():
        w = ndimage.gaussian_filter(ndimage.binary_dilation(act, iterations=2).astype(np.float32), 1.0)
        Fb = np.minimum(F0, ndimage.gaussian_filter(F, SUP_SMOOTH, mode='nearest'))
        F = (1.0 - w) * F + w * Fb
    return F.astype(np.float32)


def _half_field(g, js, sgn):
    """Hohlraum EINER Haelfte (sgn -1: y < ys), an der Trennflaeche gespiegelt -> (Feld, erste Rasterebene j). In der
    Trennflaeche steht die Vereinigung beider Haelften; hat dort die andere Haelfte mehr Hohlraum, machte Marching Cubes aus
    dem Sprung eine Lippe in diese Haelfte (an Evee 0,6 mm - die Wand dahinter nur 2,4 statt 3 mm). Gespiegelt stehen die
    Waende senkrecht auf der Trennflaeche, und diese Haelfte deckt den Rest der anderen flach ab."""
    if sgn < 0:
        own = g[:, :js, :]
        return np.concatenate([own, own[:, :-4:-1, :]], axis=1), 0
    own = g[:, js + 1:, :]
    return np.concatenate([own[:, 2::-1, :], own], axis=1), js - 2


def _mesh_field(f, G, what, j0=0):
    """Marching Cubes von {f < 0} -> geschlossenes Manifold (f beginnt bei Rasterebene j0 in y)"""
    from skimage.measure import marching_cubes
    h, org = G['h'], G['org'] + np.array([0.0, j0 * G['h'], 0.0])
    V = np.pad(-f, 1, constant_values=-1.0)
    V[V == 0.0] = 1e-6
    verts, faces, _n, _v = marching_cubes(V, level=0.0, spacing=(h, h, h))
    verts = verts + (org - h)
    A = verts[faces]
    vol = float(np.einsum('ij,ij->i', A[:, 0], np.cross(A[:, 1], A[:, 2])).sum()) / 6.0
    if vol < 0:
        faces = faces[:, ::-1]
    M = mf.Manifold(mf.Mesh(np.ascontiguousarray(verts, dtype=np.float32), np.ascontiguousarray(faces, dtype=np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise NegMoldError('%s ließ sich nicht als geschlossenes Netz bauen.' % what)
    return M


def _extents(F, G):
    """Aus dem Schalen-Feld: x-Ausdehnung an der Trennfuge (Breite der Klemmen eingeschlossen) und y-Ausdehnung unten (wo die
    Klammern sitzen) -> (x_lo, x_hi, y_lo, y_hi)"""
    h, org, js, kp, kt = G['h'], G['org'], G['js'], G['kp'], G['kt']
    In = F[:, :, kp:kt + 1] < 0.0
    nj = int(math.ceil((FIN_T + (ZONE + 1.0) * TAPER + CLIP_J + 1.0) / h))
    ii = np.nonzero(In[:, max(0, js - nj):js + nj + 1, :].any(axis=(1, 2)))[0]
    nlow = int(math.ceil((FLOOR_T + CL_JU + 4.0) / h))
    jj = np.nonzero(In[:, :, :nlow + 1].any(axis=(0, 2)))[0]
    if not len(ii) or not len(jj):
        raise NegMoldError('Die Schale ist leer.')
    return (org[0] + h * (ii.min() - 1), org[0] + h * (ii.max() + 1), org[1] + h * (jj.min() - 1), org[1] + h * (jj.max() + 1))


def _extents_x(F, G, xs):
    """4 Teile: y-Ausdehnung der Schale an der zweiten Fuge x = xs (Breite der Klemmen eingeschlossen) ueber die ganze Hoehe -
    wie die x-Ausdehnung an der ersten Fuge (unten gemessen ragte die Schale weiter oben in die Klemmen) -> (y_lo, y_hi) / None"""
    h, org, kp, kt = G['h'], G['org'], G['kp'], G['kt']
    In = F[:, :, kp:kt + 1] < 0.0
    ni = int(math.ceil((FIN_T + (ZONE + 1.0) * TAPER + CLIP_J + 1.0) / h))
    ic = int(round((xs - org[0]) / h))
    jj = np.nonzero(In[max(0, ic - ni):ic + ni + 1, :, :].any(axis=(0, 2)))[0]
    if not len(jj):
        return None
    return org[1] + h * (jj.min() - 1), org[1] + h * (jj.max() + 1)


# ------------------------------------------------------------ Luft
def _vented(liquid, exits):
    """Zellen, aus denen Luft (nur waagrecht oder nach oben) zu einem Ausgang kommt."""
    from scipy import ndimage
    nz = liquid.shape[2]
    vent = np.zeros_like(liquid)
    above = None
    for k in range(nz - 1, -1, -1):
        L = liquid[:, :, k]
        if not L.any():
            above = None
            continue
        seed = exits[:, :, k] & L
        if above is not None:
            seed = seed | (above & L)
        if seed.any():
            lab, n = ndimage.label(L)
            ok = np.unique(lab[seed])
            ok = ok[ok > 0]
            vent[:, :, k] = np.isin(lab, ok)
        above = vent[:, :, k]
    return vent


def _air(gdm, sd, G, wall=None):
    """Stellen, an denen Luft unter der Figur haengen bleibt (an der Schale nie: ueber jeder Kuppe ein Hals, _necks). wall:
    Trennplatte (zwei Kammern). -> Liste (x, y, z, mm3)"""
    from scipy import ndimage
    h, org, kp, kt = G['h'], G['org'], G['kp'], G['kt']
    liquid = (gdm <= 0.0) & (sd > 0.0)
    liquid[:, :, :kp] = False
    liquid[:, :, kt + 1:] = False
    if wall is not None:
        liquid[:, wall, :] = False
    exits = np.zeros_like(liquid)
    exits[:, :, kt] = True
    trapped = liquid & ~_vented(liquid, exits)
    lab, n = ndimage.label(trapped)
    out = []
    vmin = max(2.0, 4.0 * h ** 3)
    for c, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        sub = lab[sl] == c
        vol = float(sub.sum()) * h ** 3
        if vol < vmin:
            continue
        idx = np.argwhere(sub)
        top = idx[idx[:, 2] == idx[:, 2].max()].mean(0) + np.array([sl[0].start, sl[1].start, sl[2].start])
        x, y, z = org + h * top
        out.append((float(x), float(y), float(z), vol))
    return out


def _openings(g, G):
    """Oeffnungen oben (zusammenhaengende Hohlraum-Flaechen in der Oberkante)"""
    from scipy import ndimage
    return int(ndimage.label(g[:, :, G['kt']] <= 0.0)[1])


def _smin(a, b, k):
    """Kleinster Wert zweier Felder mit rundem Uebergang (Breite k mm) - steigt hoechstens 1 je mm wie die Felder selbst"""
    return np.minimum(a, b) - np.maximum(k - np.abs(a - b), 0.0) ** 2 / (4.0 * k)


def _cover(pts, ys):
    """Kleinster Kreis um die Punkte (x, y) mit der Mitte auf der Fuge y = ys -> (cx, R)"""
    x, dy2 = pts[:, 0], (pts[:, 1] - ys) ** 2
    lo, hi = float(x.min()), float(x.max())
    f = lambda c: float(((x - c) ** 2 + dy2).max())          # noqa: E731  (konvex in c)
    for _ in range(40):
        a, b = lo + (hi - lo) / 3.0, hi - (hi - lo) / 3.0
        if f(a) < f(b):
            hi = b
        else:
            lo = a
    c = (lo + hi) / 2.0
    return c, math.sqrt(f(c))


def _land(a, k_top, h):
    """Wie tief die Oeffnung reicht: von oben die erste Schicht, ab der ringsum genug frei ist - je Kammer mindestens MOUTH_FREE mal
    so viel wie im Mittel der Figur, 3 mm lang (darueber sind Ohren, Spitzen, duenne Hoerner: dort klemmte das Silikon). a = freie
    Flaeche (Kammer, Schicht). Hoechstens bis zur halben Hoehe."""
    m = max(1, int(round(3.0 / h)))
    med = np.median(a[:, 1:max(2, k_top)], axis=1)
    for k in range(k_top, max(1, k_top // 2), -1):
        if (a[:, max(0, k - m):k + 1] >= MOUTH_FREE * med[:, None]).all():
            return k
    return max(1, k_top // 2)


def _mouth(g, sd, G, st):
    """Grosse offene Oeffnung oben (seit 0.154.0 statt des Trichters). Vorbild Moldboxer „Funneler“ (Video „Manual Mode“: Objekt
    „deposit“): ein gerader Zylinder, so breit wie das obere Ende der Figur, von der Oberkante bis hinunter in die Silikonhaut - kein
    Trichter, der am Ohr wieder eng wird (Nutzer: „Deswegen muss eine große, runde öffnung rein, kein trichter“; an seiner
    Anubis-Bueste blieben 14 mm2). Mitte auf der Fuge (jede Haelfte ohne Hinterschnitt, mit Trennplatte bekommt jede Kammer die
    Haelfte), Boden gerundet, Uebergang zur Haut rund. 'oval' = Langloch laengs der Fuge (weniger Silikon).
    -> (Feld, [dict(x, y, r, l, z, ml, r_want)] im eigenen System)"""
    if st['mouth'] == 'none':
        return g, []
    from scipy import ndimage
    h, org, js, kp, kt, ztop, ys = G['h'], G['org'], G['js'], G['kp'], G['kt'], G['ztop'], G['ys']
    cav = g[:, :, kp:kt + 1] <= 0.0
    fig = sd[:, :, kp:kt + 1] <= 0.0
    lab, n = ndimage.label(cav)
    nx, ny, nz = g.shape
    out, res = g, []
    for c in range(1, n + 1):
        own = lab == c
        fg = own & fig
        zz = np.nonzero(fg.any(axis=(0, 1)))[0]
        if not len(zz) or not own[:, :, -1].any():
            continue
        k_top = int(zz.max())
        fr = own & ~fig
        ch = [fr[:, :js], fr[:, js + 1:]] if st['plate'] else [fr]
        a = np.array([q.sum(axis=(0, 1)) for q in ch], dtype=np.float64) * h * h
        auto_z = st['mouth_z'] <= 0.0
        k = _land(a, k_top, h) if auto_z else max(1, k_top - int(round(st['mouth_z'] / h)))
        # was ueber dieser Hoehe steht (Ohren, Haelse), je Stueck seine Draufsicht; die Oeffnung gehoert zum groessten Stueck und
        # nimmt jedes mit, das sie beruehrt oder dem weniger als MOUTH_GAP mm Wand bliebe
        up, nu = ndimage.label(own[:, :, k:])
        foot = [(up == i).any(axis=2) for i in range(1, nu + 1)]
        free = [float((fr[:, :, k:min(k + max(1, int(3.0 / h)), k_top + 1)] & f[:, :, None]).sum()) for f in foot]
        ext = np.argwhere(fg.any(axis=2))
        wid = h * float((ext.max(0) - ext.min(0) + 1).min())
        r_min = max(MOUTH_R_MIN, MOUTH_W * wid) if st['mouth'] == 'round' else 0.8 * MOUTH_R_MIN
        P_ = [org[:2] + h * np.argwhere(f) for f in foot]
        todo = sorted(range(nu), key=lambda i: -free[i])
        pts = P_[todo.pop(0)]
        while True:
            cx, r_cov = _cover(pts, ys)
            r = max(r_cov + 0.5 * h, r_min)
            hit = [i for i in todo if np.hypot(P_[i][:, 0] - cx, P_[i][:, 1] - ys).min() < r + MOUTH_GAP]
            for i in todo if not hit and r < MOUTH_BIG else ():       # zwei Ohren nebeneinander: EIN Kreis, wenn er kaum groesser ist
                _c, r2 = _cover(P_[i], ys)                     # als zwei einzelne (Kopf und Schwanz von Evoli bleiben getrennt)
                if _cover(np.concatenate([pts, P_[i]]), ys)[1] ** 2 < MOUTH_JOIN * (r * r + max(r2, r_min) ** 2):
                    hit = [i]
                    break
            if not hit:
                break
            for i in hit:
                pts = np.concatenate([pts, P_[i]])
                todo.remove(i)
        ln = 0.0
        if st['mouth'] == 'oval':                             # Langloch: so breit wie noetig quer, laengs der Fuge ueber alles
            r = max(float(np.abs(pts[:, 1] - ys).max()) + 0.5 * h, r_min)
            cx = float(pts[:, 0].min() + pts[:, 0].max()) / 2.0
        if st['mouth_d'] > 0.0:
            r = st['mouth_d'] / 2.0
        if st['mouth'] == 'oval':
            ln = max(0.0, float((np.abs(pts[:, 0] - cx) - np.sqrt(np.maximum(r * r - (pts[:, 1] - ys) ** 2, 0.0))).max()) + 0.5 * h)
        want = r
        # Platz: Wand bleibt im Raster und von den Hohlraeumen anderer Figuren weg (wie beim Trichter, Pruefer 0.145.0)
        sp = min(cx - ln - org[0], org[0] + h * (nx - 1) - cx - ln, ys - org[1], org[1] + h * (ny - 1) - ys) - st['wall'] - 3.0 * h
        oth = np.argwhere(((lab > 0) & ~own)[:, :, k:].any(axis=2))
        if len(oth):
            q = org[:2] + h * oth
            sp = min(sp, float(np.hypot(np.maximum(np.abs(q[:, 0] - cx) - ln, 0.0), q[:, 1] - ys).min()) - st['wall'])
        for q in res:
            sp = min(sp, math.hypot(max(0.0, abs(cx - q['x']) - ln - q['l']), 0.0) - q['r'] - st['wall'])
        r = min(r, sp)
        if r < 3.0:
            continue
        X, Y, Z = org[0] + h * np.arange(nx), org[1] + h * np.arange(ny), org[2] + h * np.arange(nz)
        d2 = np.hypot(np.maximum(np.abs(X[:, None] - cx) - ln, 0.0), Y[None, :] - ys)
        hole = own[:, :, -1]                                  # schon so offen (flache, breite Figuren): nichts zu tun
        if float((hole & (d2 <= r)).sum()) >= 0.93 * float((d2 <= r).sum()):
            continue
        zf = float(org[2] + h * (kp + k))
        rho = min(0.4 * r, MOUTH_RHO, max(0.5, 0.5 * (ztop - zf)))
        qx, qz = (d2 - r + rho)[:, :, None], (zf + rho - Z)[None, None, :]
        f = (np.minimum(np.maximum(qx, qz), 0.0) + np.hypot(np.maximum(qx, 0.0), np.maximum(qz, 0.0)) - rho).astype(np.float32)
        new = _demold(_smin(out, f, MOUTH_K).astype(np.float32), js)
        wz = np.clip((ztop - (Z - 0.5 * h)) / h, 0.0, 1.0)[None, None, :]
        occ = lambda q: float((np.clip(0.5 - q / h, 0.0, 1.0) * wz)[:, :, kp:].sum())       # noqa: E731
        res.append(dict(x=cx, y=float(ys), r=r, l=ln, z=zf, r_want=want, ml=(occ(new) - occ(out)) * h ** 3 / 1000.0))
        out = new
    return out, res


def chan_on(st):
    """Fliesskanaele: an, aus oder von selbst (duenne Haut: der Spalt bremst mit der dritten Potenz seiner Weite)"""
    return st['chan'] == 'on' or (st['chan'] == 'auto' and st['skin'] < CHAN_SKIN)


def _channels(g, sd, G, st, mouths):
    """Fliesskanaele (seit 0.154.0; Moldboxer „Channels“, dort 6 x 6 mm): vorn und hinten je eine senkrechte Rinne von der Oeffnung bis
    zur Platte - am Silikon eine Rippe. Dort laeuft zaehes Silikon nach unten, statt durch die duenne Haut zu kriechen, und der
    Pegel steigt von unten. Je Haelfte eine, quer zur Fuge (kein Hinterschnitt). -> (Feld, Anzahl, ml)"""
    if not chan_on(st):
        return g, 0, 0.0
    from scipy import ndimage
    h, org, kp, kt, js = G['h'], G['org'], G['kp'], G['kt'], G['js']
    X = org[0] + h * np.arange(g.shape[0])
    if mouths:
        xs = [m['x'] for m in mouths]
    else:
        lab, n = ndimage.label((sd[:, :, kp:kt + 1] <= 0.0).any(axis=2))
        xs = [org[0] + h * float(s[0].start + s[0].stop - 1) / 2.0 for s, i in zip(ndimage.find_objects(lab), range(1, n + 1))
              if (lab == i).sum() * h * h > 25.0]
    w, d = st['chan_w'] / 2.0, st['chan_d']
    was = float((g[:, :, kp:kt + 1] <= 0.0).sum())
    out = g
    for cx in xs:
        s = (np.abs(X - cx) - w)[:, None, None].astype(np.float32)
        box = -_smin(-(g - np.float32(d)), np.broadcast_to(-s, g.shape), CHAN_K)       # Schnitt mit runden Kanten
        out = _smin(out, box, CHAN_K)
    out = _demold(out.astype(np.float32), js)
    return out, 2 * len(xs), (float((out[:, :, kp:kt + 1] <= 0.0).sum()) - was) * h ** 3 / 1000.0


def _narrow(g, sd, G, st):
    """Engste Stelle auf dem Weg des Silikons: kleinste freie Flaeche je Kammer (Silikonraum je Schicht) ueber der halben Hoehe der
    Figur - dort muss das meiste durch. -> (mm2, z)"""
    h, org, kp, kt, js = G['h'], G['org'], G['kp'], G['kt'], G['js']
    fig = np.nonzero((sd[:, :, kp:kt + 1] <= 0.0).any(axis=(0, 1)))[0]
    if not len(fig):
        return 0.0, 0.0
    k0 = kp + int(fig.max()) // 2
    fr = (g[:, :, k0:kt + 1] <= 0.0) & (sd[:, :, k0:kt + 1] > 0.0)
    a = [fr[:, :js].sum(axis=(0, 1)), fr[:, js + 1:].sum(axis=(0, 1))] if st['plate'] else [fr.sum(axis=(0, 1))]
    a = np.min(np.array(a), axis=0) * h * h
    i = int(np.argmin(a))
    return float(a[i]), float(org[2] + h * (k0 + i))


def _close3(X, weg, r, h):
    """Zellmenge um r (mm) geschlossen: erst dicker, dann wieder duenner - fuellt Spalten und Loecher bis etwa 2 r. weg = Abstand
    jeder Zelle zur Menge"""
    from scipy import ndimage
    return (ndimage.distance_transform_edt(weg <= r) * h > r) | X


def _b1(X):
    """Anzahl der Tunnel (erste Betti-Zahl) einer Zellmenge: b0 + b2 - Euler-Charakteristik (Zellen mit 26 Nachbarn,
    Hintergrund mit 6 - so zaehlt skimage)"""
    from scipy import ndimage
    from skimage.measure import euler_number
    b0 = ndimage.label(X, structure=np.ones((3, 3, 3), dtype=bool))[1]
    lab, nb = ndimage.label(~X)
    rim = np.unique(np.concatenate([lab[0].ravel(), lab[-1].ravel(), lab[:, 0].ravel(), lab[:, -1].ravel(),
                                    lab[:, :, 0].ravel(), lab[:, :, -1].ravel()]))
    b2 = nb - int(np.count_nonzero(rim))
    return int(b0 + b2 - euler_number(X, connectivity=3))


def _locks(sd, G, st):
    """Durchbrueche, durch die das Silikon laeuft (seit 0.145.0, Nutzer an Groot: Arm, Hand auf dem Boden und Koerper bilden
    einen Ring - „das ganze zu lösen ist, ohne das silikon zu beschädigen, wohl kaum möglich ... Vielleicht bauen wir sowas
    auch als warnung ein“). Gezaehlt wird, was das Silikon festhaelt: Schleifen um die Figur. Frei ist alles ausser der
    Figur - auch die Schale, die beim Abziehen schon weg ist (zaehlte sie als Hindernis, kamen Schleifen des Silikons um
    Schalenteile dazu: falsche Warnung durch den Trichter zwischen zwei Haelsen, ein Ring doppelt bei duenner Haut -
    Pruefer 0.145.0). Einteilig also b1 des Aeusseren der Figur (= ihre Henkel samt Sockel; was unten unter der Platte
    abgleitet, zaehlt so nicht); mit Trennplatte je Haelfte nur ihre Seite plus Fugenebene (offene Seite) und unten. Loecher
    unter ~2 r0 zaehlen nicht (die Figur ist dafuer geschlossen). Die Zahl sprang mit der Lage des Rasters (Groot 1/3,
    Anubis 0/2, Evoli 2/3): bei 2 Rasterweiten Loecher an der Grenze, bei 3 Bruecken zwischen eng stehenden Teilen -
    darum je Zahl das Kleinere aus beiden Weiten. Den Ort zeigen wir nicht: Versuche (Stopfen durch Schliessen der Figur, Silikon unter
    Bruecken je Zugrichtung) trafen bei Groot nur grosse Bereiche - eine ungenaue rote Marke fuehrte eher in die Irre.
    -> dict(one=Anzahl einteilig, two=(Haelfte 1, Haelfte 2))"""
    from scipy import ndimage
    h, kp, js = G['h'], G['kp'], G['js']
    F0 = sd <= 0.0
    weg = ndimage.distance_transform_edt(~F0) * h

    def frei(k):                                            # zwei Weiten, je die kleinere Zahl: das Schliessen fuellt kleine
        free = ~_close3(F0, weg, max(LOCK_R0, k * h), h)    # Loecher, baut aber auch Bruecken zwischen eng stehenden Teilen
        h1, h2 = free.copy(), free.copy()                   # (kuenstliche Ringe) - beides haengt an der Lage des Rasters
        h1[:, js + 1:, kp:] = False                         # Haelfte 1: ihre Seite, die Fugenebene, unter der Platte alles
        h2[:, :js, kp:] = False
        return free, h1, h2
    with ThreadPoolExecutor(6) as ex:                       # scipy gibt die Sperre frei: auf mehreren Kernen
        n = list(ex.map(_b1, [x for q in ex.map(frei, (2.0, 3.0)) for x in q]))
    one, a, b = (min(q) for q in zip(n[:3], n[3:]))
    return dict(one=one, two=(a, b))


# ------------------------------------------------------------ Plan
def _rot(M, deg):
    return M.rotate((0.0, 0.0, deg)) if deg else M


def plan(M, st, memo=None):
    """Alles ausrechnen, was die Vorschau und das Ergebnis brauchen (Hohlraum, Schale, Masse, Sockel, Klemmen, Luft,
    Silikonmenge). M = Figur als geschlossenes Netz in Weltkoordinaten. memo: Zwischenspeicher fuer Feld und Netze."""
    t0 = time.time()
    st = norm(st)
    memo = {} if memo is None else memo
    if M is None or M.is_empty():
        raise NegMoldError('Die Figur ist leer.')
    wb = np.asarray(M.bounding_box(), dtype=np.float64)
    ext = wb[3:] - wb[:3]
    axis = st['axis'] if st['axis'] in ('x', 'y') else ('y' if ext[1] <= ext[0] else 'x')
    deg = 90.0 if axis == 'x' else 0.0                    # eigenes System: Haelften ziehen in y
    key = (id(M), axis, st['cut'], st['base_h'], st['base_add'], st['skin'], st['blur'], st['top'], st['wall'], st['socket'],
           st['fill'] and st['fill_h'], st['plate'], st['plate'] and (st['sprue_n'], st['sprue_d']), _grow(wb[:3], wb[3:], st))
    base = memo.get('base')
    if base is None or base[0] != key:
        Mi = _rot(M, deg)
        Vi = np.asarray(Mi.to_mesh().vert_properties, dtype=np.float64)[:, :3]
        lo, hi = Vi.min(0), Vi.max(0)
        figs = _figures(Mi, float(Vi[:, 2].min()))
        sk = _socket(Mi, Vi, st, figs)
        G = _grid(lo, hi, sk, st)
        T = hw.arrays_of(Mi)
        sd, n_sign = _sign_fix(_sdf(T, sk, G), G['h'])     # falsche Vorzeichen (Groot) - seit 0.145.0
        fr = _fill_regions(Mi, sk, st, figs)                # Spaltfueller (seit 0.144.0)
        sp = _sprue_pos(Mi, sk, G['ys'], st, figs)          # Eingüsse oben (nur mit Trennplatte)
        sd = _sdf_extra(sd, G, fr, sp)
        neben = ThreadPoolExecutor(1)                       # Durchbrueche suchen: nur fuer eine Warnung, darum neben allem anderen
        locks = neben.submit(_locks, sd, G, st)
        neben.shutdown(wait=False)
        v_base, up = 0.0, None                              # Sockel ueber der Platte (ohne den Teil in der Figur)
        if sk['regions']:
            up = _union([_extr(reg['cs'], sk['zp'], reg['z1']) for reg in sk['regions']])   # ein Schnitt mit der Figur
            v_base = up.volume() - (Mi ^ up).volume()
        fill_s = _fill_solid(Mi, fr)
        sprue_s = _union([_cone_z(q['x'], q['y'], q['zb'], G['ztop'], q['r'], q['r']) for q in sp]) if sp else None
        v_extra = 0.0                                       # Fueller und Eingüsse im Silikonraum (ohne Figur und Sockel)
        ex = _union([m for m in (fill_s, sprue_s) if m is not None])
        if ex is not None:
            ex = ex.trim_by_plane((0.0, 0.0, 1.0), sk['zp']).trim_by_plane((0.0, 0.0, -1.0), -G['ztop']) - Mi
            v_extra = (ex - up).volume() if up is not None else ex.volume()
        gap = _fig_gap(figs) if sk['n_fig'] > 1 else None
        base = (key, dict(Mi=Mi, lo=lo, hi=hi, sk=sk, G=G, sd=sd, v_base=v_base, gap=gap, t_sdf=time.time() - t0,
                          fr=fr, sprues=sp, fill_solid=fill_s, sprue_solid=sprue_s, v_extra=v_extra, locks=locks))
        memo['base'] = base
        memo.pop('cav', None)
    B = base[1]
    G, sd = B['G'], B['sd']
    kw, kst = [], []
    if B['sk']['cs'] is not None:                           # je Sockel drei Stifte (mehrere Figuren: jede ihren)
        pins, pin_notes = [], []
        for reg in B['sk']['regions']:
            p_, n_ = _pins(reg['cs'], st)
            pins += p_
            pin_notes += [q for q in n_ if q not in pin_notes]
    else:                                                   # ohne Sockel: Noppen (Welt) -> eigenes System
        kk = (id(M), st['knob_h'], st['knob_d'], st['tol_base'], st['fill'], st['fill_h'], repr(st['knobs']))
        kc = memo.get('knob')                               # zwischengespeichert: Zerlegen der Figur kostet bei den Wichteln
        if kc is None or kc[0] != kk:                       # 1,4 s je Vorschau (Pruefer 0.144.0)
            if memo.get('figs', (None,))[0] != id(M):
                memo['figs'] = id(M), figuren(M)
            kc = memo['knob'] = (kk, knob_world(M, st, memo['figs'][1]), stand_cs(M, st, memo['figs'][1]))
        kw, stand = kc[1], kc[2]
        kst = [knob_state(stand, x, y, st) for x, y in kw]
        pins = [(-y, x) if deg else (x, y) for x, y in kw]
        pin_notes = [] if kw else [('Keine Noppen: Die Figur steht nur auf der Platte und kann verrutschen', ())]
    sk = dict(B['sk'], pins=pins, notes=list(B['sk']['notes']) + pin_notes)
    zp, ztop = sk['zp'], G['ztop']
    t1 = time.time()
    cav = memo.get('cav')
    ckey = key + (st['mouth'], st['mouth'] != 'none' and (st['mouth_d'], st['mouth_z']), chan_on(st) and (st['chan_w'], st['chan_d']))
    if cav is None or cav[0] != ckey:
        gdm, n_necks, vents = _cavity_field(sd, G, st)
        gdm, mouths = _mouth(gdm, sd, G, st)
        gdm, n_ch, ml_ch = _channels(gdm, sd, G, st, mouths)
        F = _outer_field(gdm, G, st)
        full = _mesh_field(gdm, G, 'Der Hohlraum')
        Mc = full.trim_by_plane((0.0, 0.0, 1.0), zp).trim_by_plane((0.0, 0.0, -1.0), -ztop)
        Mc_sub = []                                             # zum Abziehen je Haelfte: durch Unter- und Oberseite
        for sgn in (-1.0, 1.0):
            f, j0 = _half_field(gdm, G['js'], sgn)
            Mc_sub.append(_mesh_field(f, G, 'Der Hohlraum', j0).trim_by_plane((0.0, 0.0, 1.0), zp - 1.0))
        Mo = _mesh_field(F, G, 'Die Schale')
        wall = G['js'] if st['plate'] else None             # Trennplatte: zwei Kammern (seit 0.144.0)
        air = _air(gdm, sd, G, wall)
        n_cav = sum(1 for c in Mc.decompose() if c.volume() > 1.0) if B['sk']['n_fig'] > 1 else 1
        n_open2 = (_openings(gdm[:, :G['js'], :], G), _openings(gdm[:, G['js'] + 1:, :], G)) if wall is not None else None
        cav = (ckey, dict(gdm=gdm, F=F, Mc=Mc, Mc_sub=Mc_sub, Mo=Mo, ext=_extents(F, G), air=air, n_necks=n_necks,
                          n_open=_openings(gdm, G), n_open2=n_open2, n_cav=n_cav, mouth=mouths, chan=(n_ch, ml_ch), narrow=_narrow(gdm, sd, G, st), vents=vents,
                          merk={}))
        memo['cav'] = cav
    C = cav[1]
    t2 = time.time()
    x_lo, x_hi, y_lo, y_hi = C['ext']
    xe = (x_lo - ZONE_GAP - ZONE, x_hi + ZONE_GAP + ZONE)      # Kanten der Fugenleisten
    ye = (y_lo - ZONE_GAP - ZONE, y_hi + ZONE_GAP + ZONE)      # 4 Teile: Kanten der Leisten der zweiten Fuge (an der Rippe)
    e, m = CL_END + st['plate_add'], TRAY_M + st['plate_add']  # Wanne: Rechteck um die ganze Form (wie im Video)
    blk = (xe[0] - e, xe[1] + e, y_lo - m, y_hi + m, zp, ztop)  # Boden der Haelften = Platte innen (x, y), Platte oben, Oberkante
    warn, notes = list(sk.get('warn', [])), list(sk['notes'])
    n_fig = sk['n_fig']
    if n_fig > 1 and C['n_cav'] < n_fig:                    # mehrere Figuren, die Haeute fliessen zusammen
        notes.append(('Die Silikonhaut umschließt die %d Figuren als einen Block (kleinster Abstand %s mm) - eine eigene '
                      'Haut bekommt jede ab etwa %s mm Abstand', (n_fig, '%.0f' % (B['gap'] or 0.0), '%.0f' % (2.0 * st['skin']))))
    for what, one, many in (('out', 'Noppe %s steht neben der Figur', 'Noppen %s stehen neben der Figur'),
                            ('part', 'Noppe %s steht nicht ganz unter der Figur (zu wenig Wand um das Loch)',
                             'Noppen %s stehen nicht ganz unter der Figur (zu wenig Wand um die Löcher)')):
        bad = [str(i + 1) for i, s in enumerate(kst) if s == what]
        if bad:
            warn.append((one if len(bad) == 1 else many, (', '.join(bad),)))
    lk = B['locks'].result()
    n_lk, n_alt = (sum(lk['two']), lk['one']) if st['plate'] else (lk['one'], sum(lk['two']))
    small = [f for f in C['mouth'] if f['r'] < f['r_want'] - 0.25]
    if small:
        notes.append(('Öffnung oben nur Ø %s mm statt %s: daneben ist kein Platz',
                      ('%.0f' % (2.0 * min(f['r'] for f in small)), '%.0f' % (2.0 * max(f['r_want'] for f in small)))))
    need = max(4.0, st['skin']) + 1.0                       # so viel Silikon ueber der Figur reicht; der Rest kostet nur
    over = sum((math.pi * f['r'] ** 2 + 4.0 * f['r'] * f['l']) * (st['top'] - need) / 1000.0 for f in C['mouth'])
    if over >= 5.0:
        notes.append(('Über der Figur stehen %s mm Silikon in der Öffnung - %s mm reichen und sparen etwa %s ml („Über der Figur“)',
                      (('%.1f' % st['top']).rstrip('0').rstrip('.'), '%.0f' % need, '%.0f' % over)))
    if C['narrow'][0] < NARROW:
        warn.append(('Engstelle: %s mm über der Platte sind nur %s mm² frei - dort läuft das Silikon langsam',
                     ('%.0f' % (C['narrow'][1] - zp), '%.0f' % C['narrow'][0])))
    if n_lk:                                                # Durchbrueche (seit 0.145.0)
        txt = 'Durchbruch: Das Silikon umschließt die Figur an %d Stelle(n) wie ein Ring - dort nur aufgeschnitten abziehbar'
        if not n_alt:
            txt += ' - ohne Trennplatte geht es ohne Schneiden' if st['plate'] else ' - mit Trennplatte geht es ohne Schneiden'
        warn.append((txt, (n_lk,)))
    if C['air']:
        big = max(C['air'], key=lambda b: b[3])
        warn.append(('An %d Stelle(n) kann sich unter der Figur Luft fangen (größte %s mm³) - dort zuerst Silikon dünn '
                     'aufpinseln', (len(C['air']), '%.0f' % big[3])))
    P = dict(d=st, axis=axis, deg=deg, M=M, wb=wb, B=B, sk=sk, G=G, Mc=C['Mc'], Mc_sub=C['Mc_sub'], Mo=C['Mo'],
             gdm=C['gdm'], ys=G['ys'], zp=zp, ztop=ztop, xe=xe, blk=blk, air=C['air'], warn=warn, notes=notes,
             n_open=C['n_open'], F=C['F'], knobs_w=kw, knob_st=kst, ye=ye, parts=st['parts'], n_open2=C['n_open2'],
             tp=max(st['plate_t'], CONE_H + st['tol_cone'] + PLATE_CONE) if st['plate'] else 0.0,
             mouth=C['mouth'], chan=C['chan'], narrow=C['narrow'], locks=lk, vents=C['vents'], merk=C['merk'])
    if st['plate'] and P['tp'] > st['plate_t'] + 1e-9:          # sonst trennte das Loch des Passkegels den Zapfen ab (Pruefer)
        notes.append(('Trennplatte %s mm dick (eingestellt %s): das Loch der Passkegel braucht so viel Platz',
                      ('%.2f' % P['tp'], '%.2f' % st['plate_t'])))
    P['clip_rows'] = _clip_rows(P)
    P['cones'] = _cones(P)
    P['foot'] = _foot(P)
    P['rib_x'] = _rib_x(P)
    blk2 = P['blk']                                             # Block wie bei 2 Teilen (falls 4 Teile hier nicht gehen)
    if P['parts'] == 4:                                         # Leisten der zweiten Fuge ausserhalb der Schale an der Rippe;
        ex = _extents_x(C['F'], G, P['rib_x'])                  # der Boden reicht bis unter sie
        if ex is not None:
            P['ye'] = (ex[0] - ZONE_GAP - ZONE, ex[1] + ZONE_GAP + ZONE)
            bk = list(P['blk'])
            bk[2], bk[3] = min(bk[2], P['ye'][0] - 1.0), max(bk[3], P['ye'][1] + 1.0)
            P['blk'] = tuple(bk)
    P['clamp_pos'] = _clamp_pos(P)
    P['floor'] = _floor_cs(P)
    if P['parts'] == 4 and _rib(P)[0] is None:                 # die Rippe ist die zweite Fuge - ohne Platz fuer sie 2 Teile
        P['parts'], P['blk'] = 2, blk2
        notes.append(('4 Teile gehen hier nicht (für die Rippe als zweite Fuge ist kein Platz) - die Form hat 2 Teile', ()))
        P['clamp_pos'] = _clamp_pos(P)
        P['floor'] = _floor_cs(P)
    if st['plate']:                                             # Silikonguss mit Trennplatte: Haelfte 2 um die Platte versetzt -
        bk = P['blk']                                           # Wanne und Klammern fuer diese Lage
        P['blk'] = (bk[0], bk[1], bk[2], bk[3] + P['tp'], bk[4], bk[5])
        P['clamp_pos_s'] = _clamp_pos(P)
        P['blk'] = bk
    P['vol'] = _volumes(P)
    P['t'] = dict(sdf=B['t_sdf'], cav=t2 - t1, all=time.time() - t0)
    return P


def _socket_solid(P, pocket=True, holes=True):
    """Sockel mit den Loechern fuer die Stifte - ohne Sockel None. pocket False (Trennplatte, seit 0.144.0): er steht ohne
    Tasche auf der Platte; holes False: ohne Loecher (das Mittelstueck bekommt sie in der Lage des Silikongusses)."""
    sk, st = P['sk'], P['d']
    if sk['cs'] is None:
        return None
    z0 = sk['z0'] if pocket else P['zp']
    S = _union([_extr(reg['cs'], z0, reg['z1']) for reg in sk['regions']])     # je Figur einer
    if not holes:
        return S
    hl = [_cone_z(x, y, z0 - 0.01, z0 + PIN_H + st['tol_base'], PIN_D / 2.0 + st['tol_base'],
                  PIN_D / 2.0 + st['tol_base']) for x, y in sk['pins']]
    return S - _union(hl) if hl else S


def _knob_holes(P):
    """Ohne Sockel: Loecher fuer die Noppen in der Figur (wird ein Loch-Objekt; Figur + Loecher zusammen exportieren oder
    gruppieren). Noppe + Spiel rundum und oben, von knapp unter der Platte an. -> Manifold oder None"""
    st, sk = P['d'], P['sk']
    if sk['cs'] is not None or not sk['pins']:
        return None
    r = st['knob_d'] / 2.0 + st['tol_base']
    z0, z1 = P['zp'] - HOLE_LOW, P['zp'] + st['knob_h'] + st['tol_base']
    return _union([_cone_z(x, y, z0, z1, r, r) for x, y in sk['pins']])


def _volumes(P):
    """Silikon (mm3): Hohlraum bis zur Oberkante - Figur - Sockel ueber der Platte."""
    v_cav = P['Mc'].volume()
    v_fig = P['B']['Mi'].volume()
    v_base = P['B']['v_base']
    v_extra = P['B'].get('v_extra', 0.0)                        # Spaltfueller, Eingüsse (seit 0.144.0)
    return dict(cav=v_cav, fig=v_fig, base=v_base, extra=v_extra, sil=v_cav - v_fig - v_base - v_extra)


# ------------------------------------------------------------ Fugenleisten, Klemmen (blau), Passkegel
def _T(u):
    """Leiste je Haelfte dick, u mm innerhalb der Kante (Keil)"""
    return FIN_T + u * TAPER


def _xy(sx, xe, ys, pts, cross=False):
    """(u ab der Kante nach innen, t ab der Trennflaeche) -> (x, y). cross (4 Teile, seit 0.132.0): zweite Fuge x = ys mit der
    Kante bei y = xe (sx = +1: hinten) - dieselben Profile, um 90 Grad gedreht"""
    if cross:
        return [(ys + t, xe - sx * u) for u, t in pts]
    return [(xe - sx * u, ys + t) for u, t in pts]


def _fin_cs(sx, xe, ys, zone=ZONE, cross=False):
    """Querschnitt der Klemmleisten beider Haelften an einer Seite (sx = +1 rechts): zone + 2 breit ab der Kante xe, dort
    gefast. Zur Schale hin geht der Steg weiter (_webs). zone: Klemmzone (kleine Klemmen oben: TOP_ZONE)."""
    U, ti = zone + 2.0, _T(zone + 1.0)
    pts = [(U, ti), (zone + 1.0, ti), (CH, _T(CH)), (0.0, _T(CH) - CH),
           (0.0, -(_T(CH) - CH)), (CH, -_T(CH)), (zone + 1.0, -ti), (U, -ti)]
    return _cs(_xy(sx, xe, ys, pts, cross))


def _notch_cs(sx, xe, ys, sgn, zone=ZONE, cross=False):
    """Einkerbung fuer eine Klemme in der Leiste einer Haelfte (sgn = +1: Haelfte 2, y > ys): NOTCH_D tief, Boden mit dem Keil"""
    ui, ti = zone + 0.3, _T(zone + 1.0) + 2.0
    pts = [(-1.0, _T(-1.0) - NOTCH_D), (ui, _T(ui) - NOTCH_D), (ui, ti), (-1.0, ti)]
    return _cs(_xy(sx, xe, ys, [(u, sgn * t) for u, t in pts], cross))


def _clip_cs(sx, xe, ys, zone=ZONE, res=RESERVE, jaw=CLIP_J, back=CLIP_S, cross=False, spread=0.0):
    """Querschnitt einer Klemme im Sollsitz: C-Profil, die Backen innen genau auf dem Keil der Einkerbungen (minus
    Vorspannung), Spitze mit Einfuehrschraege; Ruecken res + 0,3 vor der Leistenkante (so weit kann sie weiter hinein).
    zone/res/jaw/back: Groesse (kleine Klemmen oben: TOP_ZONE, TOP_RES, TOP_J, TOP_S). spread (seit 0.144.0): Klemme fuer den
    Silikonguss mit Trennplatte - das Paket aus Leiste, Platte, Leiste ist um die Plattendicke breiter, die Mitte um die
    Haelfte versetzt."""
    def a(u):
        return _T(u) - NOTCH_D - CLIP_PRE + spread / 2.0
    ys = ys + spread / 2.0
    ut = zone - res
    us1 = -(res + 0.3)
    us2 = us1 - back
    yo = a(ut) + jaw
    xa, xb = sorted((xe - sx * ut, xe - sx * us2))
    outer = _rrect(ys - yo, xa, ys + yo, xb, 1.0) if cross else _rrect(xa, ys - yo, xb, ys + yo, 1.0)
    slot = _cs(_xy(sx, xe, ys, [(ut + 1.0, a(ut) + CH + 1.0), (ut, a(ut) + CH), (ut - CH, a(ut - CH)), (us1, a(us1)),
                                (us1, -a(us1)), (ut - CH, -a(ut - CH)), (ut, -(a(ut) + CH)), (ut + 1.0, -(a(ut) + CH + 1.0))],
                   cross))
    slot = slot.offset(-0.6, mf.JoinType.Round, 2.0, SEG).offset(0.6, mf.JoinType.Round, 2.0, SEG)   # Kehlen innen
    return outer - slot


def _clip_rows(P):
    """Klemmen je Seite: Liste (z Mitte, Hoehe). Automatisch etwa alle CLIP_PITCH mm, mindestens 2."""
    st = P['d']
    z0, z1 = P['zp'] + FLOOR_T + 1.0, P['ztop'] - 1.0
    H, tc = z1 - z0, st['tol_clip']
    if not st['clips'] or H < CLIP_H_MIN + 2.0 * tc:
        return []
    n = st['n_clips'] or max(2, int(round(H / CLIP_PITCH)))
    n = max(1, min(n, int(H // (CLIP_H_MIN + 2.0 * tc + CLIP_GAP)) or 1))
    pitch = H / n
    hc = H - 2.0 * tc if n == 1 else min(CLIP_H_MAX, pitch - 2.0 * tc - CLIP_GAP)
    return [(z0 + pitch * (i + 0.5), hc) for i in range(n)]


def _cones(P):
    """Passkegel (x, z) in der Klemmzone der Leisten, zwischen den Klemmen (Zapfen an Haelfte 1, Loch in Haelfte 2)"""
    st = P['d']
    rows = P['clip_rows']
    z0, z1 = P['zp'] + FLOOR_T + 1.0, P['ztop'] - 1.0
    if rows:
        gaps = [((a[0] + a[1] / 2.0) + (b[0] - b[1] / 2.0)) / 2.0 for a, b in zip(rows, rows[1:])]
        need = 2.0 * (CONE_R + st['tol_cone'] + st['tol_clip']) + 1.0
        gaps = [z for a, b, z in zip(rows, rows[1:], gaps) if (b[0] - b[1] / 2.0) - (a[0] + a[1] / 2.0) >= need]
        zs = [gaps[0], gaps[-1]] if len(gaps) >= 2 else gaps
    else:
        zs = [z0 + (z1 - z0) * 0.25, z0 + (z1 - z0) * 0.75] if z1 - z0 > 4.0 * CONE_R else []
    P['cone_zs'] = list(zs)                                    # auch fuer die zweite Fuge (4 Teile)
    return [(xe - sx * ZONE / 2.0, z) for sx, xe in ((1.0, P['xe'][1]), (-1.0, P['xe'][0])) for z in zs]


def _webs(P, carve=()):
    """Wand in der Trennflaeche (Nutzer nach dem Giessen: "Ich habe festgestellt, dass silikon auch da oben raus kommt. Liegt
    daran, dass wir an solchen stellen nichts zu gemacht haben" - mit Bild einer durchgehenden Wand): zwischen den
    Klemmleisten ueberall, wo kein Hohlraum ist, vom Boden bis zur Oberkante. Sie endet WEB_S vor dem Hohlraum (dort steckt
    sie tief in der Schalenwand; hinter einem Hals, der nur in einer Haelfte liegt, ist die Wand der anderen eine runde Kappe
    - die Wand reicht an ihrer Flaeche noch WEB_CAP hinein). So treffen sich die Haelften in der ganzen Fuge auf einer breiten
    Flaeche: Silikon, das durch die Fuge der Schale dringt, haette weit bis nach aussen; mit der Rippe steht die Form auf einem
    Kreuz. Dick wie die Leiste innen, bei duenner Wand duenner. carve: Rechtecke (x, z), die frei bleiben (Saeulen der
    Klemmen oben). -> [Koerper]"""
    G = P['G']
    zp, ztop = P['zp'], P['ztop']
    xe0, xe1 = P['xe']
    wall = P['d']['wall']
    ti = min(_T(ZONE + 1.0), math.sqrt(max(wall * wall - WEB_CAP * WEB_CAP, 0.25)))
    cs = _seam_cs(P['gdm'][:, G['js'], :].astype(np.float64) - WEB_S, G)    # ausserhalb des Hohlraums (Trennflaeche)
    if cs is None:
        return []
    cs = cs ^ _rect(xe0 + ZONE + 1.0, zp + FLOOR_T - 0.01, xe1 - ZONE - 1.0, ztop)
    for q in carve:
        cs = cs - q
    if cs.is_empty() or cs.area() < 1.0:
        return []
    return [mf.Manifold.extrude(cs, 2.0 * ti).rotate((90.0, 0.0, 0.0)).translate((0.0, P['ys'] + ti, 0.0))]


def _rib_x(P):
    """Lage der Stuetzrippe (x): Schwerpunkt des Hohlraums - umgedreht liegt dort das Gewicht von Silikon und Gips -, aber
    zwischen den Klemmzonen der Leisten. Mit Klemmen soll oben auf beiden Seiten eine Platz haben (_top_clips): steht ein
    Hals zu nah, rueckt die Rippe zur Seite - so wenig wie noetig, sonst mitten in die Luecke, hoechstens RIB_SHIFT der
    Laenge (Schale und Leisten hier nach dem Feld, genau prueft _top_clips)."""
    G, g = P['G'], P['gdm']
    xe0, xe1 = P['xe']
    m = g[:, :, G['kp']:G['kt'] + 1] <= 0.0
    cnt = m.sum(axis=(1, 2)).astype(np.float64)
    xs = G['org'][0] + G['h'] * np.arange(g.shape[0])
    xc = float((cnt * xs).sum() / cnt.sum()) if cnt.sum() > 0 else (xe0 + xe1) / 2.0
    lo, hi = xe0 + ZONE + 2.0 + RIB_T, xe1 - ZONE - 2.0 - RIB_T
    if not lo < hi:
        return (xe0 + xe1) / 2.0
    xc = float(min(hi, max(lo, xc)))
    st = P['d']
    if not (st['clips'] and rib_on(P) and P['clip_rows']):
        return xc
    h, js = G['h'], G['js']
    need = P['clip_rows'][0][1] + 2.0 * st['tol_clip'] + 0.8
    zt = P['ztop'] - TOP_M - (RESERVE + 0.3 + CLIP_S)
    k = int(math.ceil((_T(ZONE - RESERVE) - NOTCH_D - CLIP_PRE + CLIP_J + 0.5) / h)) + 1
    zs = G['org'][2] + h * np.arange(g.shape[2])
    kz = (zs >= zt - ZONE - 1.0) & (zs <= P['ztop'] + 1.0)
    blk = (P['F'][:, max(0, js - k):js + k + 1, :][:, :, kz] <= 0.0).any(axis=(1, 2))      # Schale in der Klemmzone
    blk |= (xs < xe0 + ZONE + 2.0) | (xs > xe1 - ZONE - 2.0)                                # Leisten (die Wand wird ausgespart)

    def free(sx):
        xf = xc + sx * RIB_T / 2.0
        i = np.nonzero(blk & ((xs - xf) * sx > 0.0))[0]
        return float(np.abs(xs[i] - xf).min()) - h if len(i) else 1e9
    fl, fr = free(-1.0), free(1.0)
    if fl >= need and fr >= need:
        return xc
    if fl + fr >= 2.0 * need:
        d = need - fl if fl < need else fr - need                                    # so wenig wie noetig
    else:
        d = (fr - fl) / 2.0                                                           # mitten in die Luecke
    S = RIB_SHIFT * (xe1 - xe0)
    return float(min(hi, max(lo, xc + max(-S, min(S, d)))))


def rib_on(P):
    """Stuetzrippe da? Bei 4 Teilen immer - sie ist die zweite Fuge (seit 0.132.0)"""
    return bool(P['d']['rib'] or P.get('parts') == 4)


def _rib(P):
    """Stuetzrippe quer zur Trennflaeche (wie im Video): umgedreht - zum Giessen des Gipses steht die Form auf ihrer
    Oberkante - bilden Leisten, Stege und Rippe ein Kreuz; ohne sie kippt die Form quer zur Fuge. Platte RIB_T dick in der
    Ebene x = rib_x, vom Boden bis zur Oberkante, aussen RIB_IN innerhalb der Bodenkante, innen durch die Schale bis in den
    Hohlraum (der wird je Haelfte abgezogen). Sitzt dort eine Klammer (orange), bleibt unten aussen Platz fuer ihre Backe,
    darueber eine 45-Grad-Fase (stehend ohne Stuetzen druckbar). -> (Koerper, Profil in (y, z)) oder (None, None)"""
    st = P['d']
    if not rib_on(P):
        return None, None
    zp, ztop, xc = P['zp'], P['ztop'], P['rib_x']
    t = RIB_T / 2.0
    y0, y1 = -1e9, 1e9
    for x in (xc - t, xc + t):                                   # Boden an der Rippe (die schmalere Stelle)
        b = (P['floor'] ^ _rect(x - 0.01, -1e4, x + 0.01, 1e4)).bounds()
        y0, y1 = max(y0, b[1]), min(y1, b[3])
    if not y1 - y0 > 2.0 * RIB_IN + 2.0:
        return None, None
    zf = zp + FLOOR_T
    z_cl = zf - CL_NOTCH - (-CL_ZONE + CL_RES) * TAPER - CL_PRE + CL_JU + 0.5   # ueber der oberen Backe der Klammer
    d_cl = CL_ZONE + st['tol_clamp'] + 0.5 - RIB_IN                             # so weit von der Kante frei (ganz hinein)
    cl = [0.0, 0.0]
    for n2, cx, cy, L in P['clamp_pos']:
        if n2[1] and abs(cx - xc) < L / 2.0 + st['tol_clamp'] + t + 1.0:
            cl[0 if cy < P['ys'] else 1] = d_cl
    a, b = y0 + RIB_IN, y1 - RIB_IN
    if P.get('parts') == 4:                                     # endet an den Kanten der Leisten der zweiten Fuge (Klemmen davor)
        a, b = max(a, P['ye'][0]), min(b, P['ye'][1])
    pts = [(a + cl[0], zf - 0.01), (b - cl[1], zf - 0.01)]
    pts += [(b - cl[1], z_cl), (b, z_cl + cl[1])] if cl[1] else []
    pts += [(b, ztop), (a, ztop)]
    pts += [(a, z_cl + cl[0]), (a + cl[0], z_cl)] if cl[0] else []
    R = np.array([[0.0, 0.0, 1.0, xc - t], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])   # (y, z, Dicke) -> (x, y, z)
    prof = _cs(pts)
    return mf.Manifold.extrude(prof, RIB_T).transform(R), prof


def _seam_cs(V, G):
    """Gebiet V > 0 eines Feldes in der Trennflaeche (Raster x, z) als CrossSection (x, z) oder None"""
    from skimage.measure import find_contours
    h, org = G['h'], G['org']
    W = np.pad(np.asarray(V, dtype=np.float64), 1, constant_values=-1.0)
    polys = [org[[0, 2]] + h * (c - 1.0) for c in find_contours(W, 0.0) if len(c) >= 4]
    if not polys:
        return None
    return mf.CrossSection([np.ascontiguousarray(q, dtype=np.float64) for q in polys], mf.FillRule.EvenOdd)


def _along_x(cs, xa, xb):
    """Querschnitt (z, y) laengs x von xa bis xb (Leisten, Einkerbungen und Klemmen oben)"""
    lo, hi = sorted((xa, xb))
    T = np.array([[0.0, 0.0, -1.0, hi], [0.0, 1.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]])
    return mf.Manifold.extrude(cs, float(hi - lo)).transform(T)


def _top_small(P, others, avoid=()):
    """Kleine Klemmen oben in der Fuge (seit 0.129.2): ueberall, wo die Trennflaeche oben frei ist - zwischen den Haelsen,
    zwischen Leisten und erstem Hals -, je freies Stueck eine (lange Stuecke: hoechstens TOP_PITCH auseinander). Bauart wie an
    der Rippe (Keil-Leiste in einer ausgesparten Saeule der Wand, von oben aufsetzen und hinunterdruecken, buendig mit der
    Oberkante = Sollsitz), nur kleiner (TOP_ZONE ...). Frei = im Bereich der Klemme (|y - ys| <= Breite/2 + TOP_GAP, oberste
    Zone) weder Schale noch Hals noch Rippe (ein genauer Schnitt), nicht in den Klemmzonen der Leisten und nicht in avoid
    (x-Bereiche: Klemmen an der Rippe). -> dict(fins, notches, clips, carve, n) oder None"""
    st = P['d']
    if not (st['clips'] and st['top_small']):
        return None
    tc = st['tol_clip']
    ys, ztop = P['ys'], P['ztop']
    zt = ztop - TOP_M - (TOP_RES + 0.3 + TOP_S)               # duenne Kante der Leiste (Klemmen-Ruecken darueber)
    z0 = zt - (TOP_ZONE + 2.0)                                 # Unterkante der Leiste, darunter traegt die Wand
    yo = _T(TOP_ZONE - TOP_RES) - NOTCH_D - CLIP_PRE + TOP_J    # Klemme halb breit
    xe0, xe1 = P['xe']
    lo, hi = xe0 + ZONE + 2.0 + TOP_GAP, xe1 - ZONE - 2.0 - TOP_GAP
    if hi - lo < TOP_W_MIN:
        return None
    # nur der Raum der Klemme (Backen bis zur Spitze): darunter beruehren sich die Schalen benachbarter Figuren oft schon - die
    # Leiste und ihre Einkerbung stecken dort in der Wand bzw. Schale, das stoert nicht
    strip = _box(lo - 1.0, hi + 1.0, ys - yo - TOP_GAP, ys + yo + TOP_GAP, zt - (TOP_ZONE - TOP_RES) - 0.5, ztop + 1.0)
    blocked = [(a, b) for a, b in avoid]
    for m in others:
        if m is None:
            continue
        q = strip ^ m
        for c in (q.decompose() if not q.is_empty() else []):
            bb = c.bounding_box()
            blocked.append((bb[0] - TOP_GAP, bb[3] + TOP_GAP))
    blocked.sort()
    free, x = [], lo
    for a, b in blocked:
        if a > x:
            free.append((x, min(a, hi)))
        x = max(x, b)
        if x >= hi:
            break
    if x < hi:
        free.append((x, hi))
    fins, notches, clips, carve, clips_p = [], [], [], [], []
    for a, b in free:
        L = b - a
        if L < TOP_W_MIN + 2.0 * tc:
            continue
        n = max(1, int(math.ceil(L / TOP_PITCH))) if L > TOP_PITCH else 1
        part = L / n
        w = math.floor(min(TOP_W_MAX, part - 2.0 * tc) * 2.0 + 1e-6) / 2.0          # halbe mm (gleiche Klemmen drucken)
        if w < TOP_W_MIN - 1e-6:
            continue
        for i in range(n):
            xc = a + part * (i + 0.5)
            xa, xb = xc - w / 2.0 - tc, xc + w / 2.0 + tc
            fins.append(_along_x(_fin_cs(1.0, zt, ys, TOP_ZONE), xa - TOP_LIP, xb + TOP_LIP))
            for sgn in (1.0, -1.0):
                notches.append(_along_x(_notch_cs(1.0, zt, ys, sgn, TOP_ZONE), xa, xb))
            clips.append(_along_x(_clip_cs(1.0, zt, ys, TOP_ZONE, TOP_RES, TOP_J, TOP_S), xa + tc, xb - tc))
            if st['plate']:                                     # fuer den Silikonguss mit Trennplatte (seit 0.144.0)
                clips_p.append(_along_x(_clip_cs(1.0, zt, ys, TOP_ZONE, TOP_RES, TOP_J, TOP_S, spread=P['tp']),
                                        xa + tc, xb - tc))
            carve.append(_rect(xa, z0, xb, ztop + 1.0))       # Saeule der Klemme: die Wand bleibt dort frei
    return dict(fins=fins, notches=notches, clips=clips, carve=carve, n=len(clips), zt=zt, clips_p=clips_p)


def _top_clips(P, others):
    """Klemmen oben an der Stuetzrippe (Nutzer nach dem Probedruck: oben zwischen den Haelsen hielt nichts die Fuge zu, das
    Silikon waere dort ausgetreten): auf beiden Seiten der Rippe eine kurze Leiste in der Trennflaeche, oben duenn, nach unten
    im Keil dicker. Die Klemme (Profil wie an den Leisten) wird von oben aufgesetzt und hinuntergedrueckt - neben der Rippe
    stehen oft die Haelse, von der Seite kaeme sie nicht hin. Die Einkerbung ist oben offen und haelt sie seitlich (innen
    die Rippe, aussen die Wand bzw. TOP_LIP). Seit 0.127.0 sitzt die Leiste in der durchgehenden Wand (_webs): dort bleibt
    eine Saeule so breit wie die Einkerbung frei (carve), darunter traegt die Wand. Klemme und Einkerbung brauchen Platz
    ohne Schale und Leisten; sonst schmaler (bis CLIP_H_MIN, beide gleich) oder auf der Seite keine.
    -> dict(fins, notches, clips, carve (Rechtecke (x, z) fuer die Wand), obst (Rechtecke (y, z) fuer die Schrift), w)
    oder None"""
    st = P['d']
    if not (st['clips'] and rib_on(P) and P['clip_rows']):
        return None
    tc = st['tol_clip']
    ys, xc, ztop = P['ys'], P['rib_x'], P['ztop']
    zt = ztop - TOP_M - (RESERVE + 0.3 + CLIP_S)              # duenne Kante der Leiste (Klemmen-Ruecken darueber)
    z0 = zt - (ZONE + 2.0)                                     # Unterkante der Leiste, darunter die Stuetze
    yo = _T(ZONE - RESERVE) - NOTCH_D - CLIP_PRE + CLIP_J      # Klemme halb breit (wie _clip_cs)
    ti = _T(ZONE + 1.0)
    hc = P['clip_rows'][0][1]
    found = []
    for sx in (1.0, -1.0):
        xf = xc + sx * RIB_T / 2.0
        reach = hc + 2.0 * tc + 0.3
        x0, x1 = sorted((xf + sx * 0.01, xf + sx * reach))
        probe = _box(x0, x1, ys - yo - 0.5, ys + yo + 0.5, zt - (ZONE + 0.3) - 0.5, ztop + 1.0)
        free = reach
        for m in others:
            q = probe ^ m
            if not q.is_empty():
                b = q.bounding_box()
                free = min(free, (b[0] - xf) if sx > 0 else (xf - b[3]))
        w = math.floor((min(hc, free - 2.0 * tc - 0.3)) * 2.0 + 1e-6) / 2.0
        if w >= CLIP_H_MIN - 1e-6:
            found.append((sx, xf, w))
    if not found:
        return dict(fins=[], notches=[], clips=[], carve=[], obst=[], w=0.0, zt=zt, clips_p=[])
    w = min(f[2] for f in found)                               # oben eine Sorte Klemme
    Lx = w + 2.0 * tc + TOP_LIP

    along = _along_x
    fins, notches, clips, carve, clips_p = [], [], [], [], []
    for sx, xf, _w in found:
        fins.append(along(_fin_cs(1.0, zt, ys), xf - sx * 0.5, xf + sx * Lx))
        for sgn in (1.0, -1.0):
            notches.append(along(_notch_cs(1.0, zt, ys, sgn), xf, xf + sx * (w + 2.0 * tc)))
        clips.append(along(_clip_cs(1.0, zt, ys), xf + sx * tc, xf + sx * (tc + w)))
        if st['plate']:                                         # fuer den Silikonguss mit Trennplatte (seit 0.144.0)
            clips_p.append(along(_clip_cs(1.0, zt, ys, spread=P['tp']), xf + sx * tc, xf + sx * (tc + w)))
        xa, xb = sorted((xf, xf + sx * (w + 2.0 * tc)))
        carve.append(_rect(xa, z0, xb, ztop + 1.0))            # Saeule der Klemme: die Wand bleibt dort frei
    obst = [_rect(ys - yo - 0.5, zt - ZONE - 0.5, ys + yo + 0.5, ztop + 1.0)]
    return dict(fins=fins, notches=notches, clips=clips, carve=carve, obst=obst, w=w, zt=zt, clips_p=clips_p)


def fill_grams(P):
    """Fuellmenge fuer die Schrift: Silikon in g (Dichte der Einstellungen) aufgerundet + FILL_EXTRA (Nutzer: \"besser auch
    10g mehr\") -> int"""
    g = P['vol']['sil'] / 1000.0 * P['d']['density']
    return int(math.ceil(g - 1e-9)) + FILL_EXTRA


def _text_cs(text, H):
    """Schriftzug als Querschnitt (x nach rechts, y nach oben), Zeilenhoehe H mm, Mitte im Ursprung -> (cs, Breite) oder None"""
    from . import textgen
    try:
        loops = textgen.contours(text, TXT_FONT, textgen.DEFAULT_DETAIL)
    except Exception:  # noqa  (Pillow oder Schrift fehlt: dann keine Schrift)
        return None
    if not loops:
        return None
    cs = mf.CrossSection([np.ascontiguousarray(q, dtype=np.float64) for q in loops], mf.FillRule.EvenOdd)
    b = cs.bounds()
    if cs.is_empty() or b[3] - b[1] <= 0:
        return None
    f = H / (b[3] - b[1])
    cs = cs.translate((-(b[0] + b[2]) / 2.0, -(b[1] + b[3]) / 2.0)).scale((f, f)).simplify(0.002)
    return cs, (b[2] - b[0]) * f


def _fit_box(free, aspect):
    """Groesste Schriftzeile (Hoehe H, Laenge aspect * H), die in die freie Flaeche passt - senkrecht (wie beim Nutzer:
    Zeile laengs z) oder waagrecht -, moeglichst mitten in der Flaeche. -> (H, senkrecht, Mitte u, Mitte v) oder None"""
    import shapely
    from shapely.geometry import Polygon
    from scipy import ndimage
    if free.is_empty() or free.area() < aspect * TXT_H_MIN ** 2:
        return None
    poly = Polygon()
    for q in free.to_polygons():
        if len(q) > 2:
            poly = poly.symmetric_difference(Polygon(q).buffer(0))
    res = 0.25
    b = free.bounds()
    gu = np.arange(b[0] + res / 2.0, b[2], res)
    gv = np.arange(b[1] + res / 2.0, b[3], res)
    if len(gu) < 2 or len(gv) < 2:
        return None
    U, V = np.meshgrid(gu, gv, indexing='ij')
    m = shapely.contains_xy(poly, U, V)
    if not m.any():
        return None
    I = np.zeros((m.shape[0] + 1, m.shape[1] + 1), dtype=np.int64)
    I[1:, 1:] = m.astype(np.int64).cumsum(0).cumsum(1)
    d = ndimage.distance_transform_edt(m)
    pi, pj = np.unravel_index(int(np.argmax(d)), d.shape)
    for H in np.arange(TXT_H_MAX, TXT_H_MIN - 1e-9, -0.5):
        for vert in (True, False):
            du, dv = (H, aspect * H) if vert else (aspect * H, H)
            nu, nv = int(math.ceil(du / res)), int(math.ceil(dv / res))
            if nu > m.shape[0] or nv > m.shape[1]:
                continue
            S = I[nu:, nv:] - I[:-nu, nv:] - I[nu:, :-nv] + I[:-nu, :-nv]
            ii, jj = np.nonzero(S == nu * nv)
            if len(ii):
                ci, cj = ii + (nu - 1) / 2.0, jj + (nv - 1) / 2.0
                k = int(np.argmin((ci - pi) ** 2 + (cj - pj) ** 2))
                return float(H), vert, float(gu[0] + ci[k] * res), float(gv[0] + cj[k] * res)
    return None


def _fill_text(P, A, prof, avoid=None):
    """Fuellmenge als erhabene Schrift (TXT_D) auf der Stuetzrippe von Haelfte 1 (wie der Nutzer in
    'evoli_silikonform_test': \"210g\" senkrecht auf der Rippe): auf der Seite und in der Richtung, wo sie am groessten
    passt, mitten im freien Feld (Abstand TXT_M zu Kanten und Schale). -> (Koerper oder None, Gramm)"""
    g = fill_grams(P)
    if not P['d']['fill_text'] or prof is None:
        return None, g
    txt = '%dg' % g
    ref = _text_cs(txt, 10.0)
    if ref is None:
        return None, g
    aspect = ref[1] / 10.0
    ys, xc, t = P['ys'], P['rib_x'], RIB_T / 2.0
    region = (prof ^ _rect(-1e5, -1e5, ys, 1e5)).offset(-TXT_M, mf.JoinType.Round, 2.0, SEG)
    for q in avoid or []:                                         # Klemmen oben an der Rippe (eigene Teile)
        region = region - q.offset(TXT_M, mf.JoinType.Round, 2.0, SEG)
    Ar = A.transform(np.array([[0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0]]))   # x -> Hoehe des Schnitts
    best = None
    for sgn in (1.0, -1.0):
        xf = xc + sgn * t
        face = Ar.slice(xf - sgn * 0.25).offset(-TXT_M, mf.JoinType.Round, 2.0, SEG)   # wo die Rippe wirklich ist (nicht im
        obst = Ar.slice(xf + sgn * 0.25).offset(TXT_M, mf.JoinType.Round, 2.0, SEG)    # Loch des Hohlraums), ohne die Schale
        fit = _fit_box((region ^ face) - obst, aspect)
        if fit is not None and (best is None or fit[0] > best[0][0] + 1e-6):
            best = (fit, sgn, xf)
    if best is None:
        return None, g
    (H, vert, cu, cv), sgn, xf = best
    cs = _text_cs(txt, H)[0]
    N = np.array([sgn, 0.0, 0.0])
    if vert:
        R = np.array([0.0, 0.0, 1.0])
        U = np.cross(N, R)
    else:
        U = np.array([0.0, 0.0, 1.0])
        R = np.cross(U, N)
    o = np.array([xf, cu, cv]) - 0.05 * N
    T = np.column_stack([R, U, N, o])
    label = mf.Manifold.extrude(cs, TXT_D + 0.05).transform(T)
    if any((q ^ A).is_empty() for q in label.decompose()):         # jedes Zeichen muss auf der Rippe sitzen
        return None, g
    return label, g


# ------------------------------------------------------------ Klammern (orange)
def _clamp_pos(P):
    """Klammern ringsum an den geraden Kanten der Wanne (Nutzer: "Diese können wir dann ringsrum befestigen, viel
    einfacher"): an den Laengsseiten n je Seite (0 = automatisch: hoechstens CL_PITCH auseinander; eine allein doppelt so
    lang), an den Enden im selben Abstand - auch mitten auf der Fuge, die Leisten enden CL_END vor der Kante. Die aeusseren
    nahe den Ecken. -> Liste (Normale, Mitte x, Mitte y, Laenge)"""
    st = P['d']
    if not st['clamps']:
        return []
    bx0, bx1, by0, by1 = P['blk'][:4]
    k = max(CORNER_R + 2.0, CL_ZONE + st['tol_clamp'] + 1.0)   # an den Ecken: auch ganz hineingeschoben frei von der Nachbarin

    def fit(avail, n):                                         # so viele passen (Luecke >= 6 mm, Laenge >= 8 mm)
        n = max(1, n)
        while n > 1 and (avail - 6.0 * (n - 1)) / n < 8.0:
            n -= 1
        return n, min(CL_LEN * (2.0 if n == 1 else 1.0), (avail - 6.0 * (n - 1)) / n)

    def spread(a, b, n, L):
        return [(a + b) / 2.0] if n == 1 else [a + L / 2.0 + (b - a - L) * i / (n - 1) for i in range(n)]
    out = []
    a, b = bx0 + k, bx1 - k
    n, L = fit(b - a, st['n_clamps'] or 1 + int(math.ceil(max(0.0, b - a - CL_LEN) / CL_PITCH - 1e-9)))
    pitch = (b - a - L) / (n - 1) if n > 1 else CL_PITCH
    if L >= 8.0:
        segs = [(a, b, n, L)]
        if P.get('parts') == 4:                                 # die zweite Fuge frei lassen (Leiste, Klemmen)
            xs_, w = P['rib_x'], _T(ZONE + 1.0) + CLIP_J + 3.0
            segs = []
            for sa, sb in ((a, xs_ - w), (xs_ + w, b)):
                if sb - sa >= 8.0:
                    segs.append((sa, sb) + fit(sb - sa, max(1, int(round(n * (sb - sa) / max(b - a, 1e-6))))))
        for n2, fy in (((0.0, 1.0), by1), ((0.0, -1.0), by0)):
            for sa, sb, n_s, L_s in segs:
                out += [(n2, x, fy, L_s) for x in spread(sa, sb, n_s, L_s)]
    c, d = by0 + k, by1 - k
    pe = max(pitch, CL_LEN + 6.0) if st['n_clamps'] else CL_PITCH  # Enden: automatisch hoechstens CL_PITCH, sonst wie die Seiten
    ne, Le = fit(d - c, 1 + int(math.ceil(max(0.0, d - c - CL_LEN) / pe - 1e-9)))
    if Le >= 8.0:
        for n2, fx in (((1.0, 0.0), bx1), ((-1.0, 0.0), bx0)):
            out += [(n2, fx, y, Le) for y in spread(c, d, ne, Le)]
    return out


def _foot(P):
    """Umriss der Schale am Boden (x, y) als CrossSection"""
    from skimage.measure import find_contours
    G, F = P['G'], P['F']
    h, org, kp = G['h'], G['org'], G['kp']
    k1 = kp + max(1, int(math.ceil(FLOOR_T / h)))
    W = np.pad(-F[:, :, kp:k1 + 1].min(axis=2).astype(np.float64), 1, constant_values=-1.0)
    polys = [org[:2] + h * (c - 1.0) for c in find_contours(W, 0.0) if len(c) >= 4]
    if not polys:
        raise NegMoldError('Die Schale hat keinen Fuß.')
    return mf.CrossSection([np.ascontiguousarray(q, dtype=np.float64) for q in polys], mf.FillRule.EvenOdd)


def _floor_cs(P):
    """Boden der Haelften (x, y): ein Rechteck um die ganze Form wie im Video (Nutzer: "Die grundplatte ist quadratisch.
    Damit liefert es wesentlich mehr platz für das silikon bis es den rand erreicht") - Silikon, das unter der Schale
    austritt, laeuft zwischen Boden und Platte weit, bevor es den Rand erreicht; ringsum gerade Kanten fuer Klammern (auch
    Foldback-Klammern). Ecken CORNER_R; der Hohlraum wird spaeter je Haelfte abgezogen."""
    bx0, bx1, by0, by1 = P['blk'][:4]
    return _rrect(bx0, by0, bx1, by1, CORNER_R)


def _clamp_geo(P):
    """(Klammern, Aussparungen im Bodenflansch, Taschen unter der Platte). Ortssystem je Klammer: u = nach aussen ab der
    Flanschkante, v = z, w = laengs. Die obere Backe liegt in der Aussparung des Flanschs, deren Boden nach innen steigt (Keil):
    weiter hineingeschoben zieht die Klammer fester. Die untere Backe liegt buendig in einer Tasche der Plattenunterseite (die
    Platte steht weiter flach)."""
    st = P['d']
    tk, zp = st['tol_clamp'], P['zp']
    up = st['tol_rim'] + RIM_W                                 # Aussenkante der Platte ab der Flanschkante
    zb = zp - PLATE_T

    def zf(u):                                                # Boden der Aussparung (u <= 0: auf dem Flansch)
        return zp + FLOOR_T - CL_NOTCH - u * TAPER

    def zu(u):                                                # Unterseite der oberen Backe (Vorspannung)
        return zf(u) - CL_PRE
    ut = -CL_ZONE + CL_RES
    usp = up + CL_RES + 0.3
    ztp = zu(ut) + CL_JU
    prof = _cs([(ut, zb), (usp + CL_BACK, zb), (usp + CL_BACK, ztp), (ut, ztp), (ut, zu(ut) + CH), (ut + CH, zu(ut + CH)),
                (usp, zu(usp)), (usp, zb + CL_JL), (ut + CH, zb + CL_JL), (ut, zb + CL_JL - CH)])
    ui = -CL_ZONE - tk
    notch = _cs([(ui, zf(ui)), (0.5, zf(0.5)), (0.5, zp + FLOOR_T + 1.0), (ui, zp + FLOOR_T + 1.0)])
    clamps, notches, pockets = [], [], []
    for n2, cx, cy, L in P['clamp_pos']:
        F = _frame(n2, cx, cy, L)
        clamps.append(mf.Manifold.extrude(prof, L).transform(F))
        notches.append(mf.Manifold.extrude(notch, L + 2.0 * tk).translate((0.0, 0.0, -tk)).transform(F))
        pockets.append(_local_box(F, ui, up + 0.5, zb - 0.5, zb + CL_JL, -tk, L + tk))   # so weit wie die Aussparung
    return clamps, notches, pockets


def _plate(P, pockets, ridge=None):
    """Grundplatte (rot). ridge (seit 0.144.0): Ringe der Dichtleiste um die Standflaeche. Mit Trennplatte (sk['pocket']
    False) in der Lage des Silikongusses: der Sockel steht ohne Tasche auf der Platte, die Stifte darauf."""
    st, sk = P['d'], P['sk']
    zp = P['zp']
    blk = P['floor']
    outer = blk.offset(st['tol_rim'] + RIM_W, mf.JoinType.Round, 2.0, SEG)   # Wanne: Rand ringsum (groesser: plate_add in blk)
    inner = blk.offset(st['tol_rim'], mf.JoinType.Round, 2.0, SEG) if st['tol_rim'] > 0 else blk
    S = _extr(outer, zp - PLATE_T, zp) + _extr(outer - inner, zp - 0.01, zp + RIM_H)
    if ridge is not None:
        S = S + ridge
    if sk['cs'] is not None and not sk.get('pocket', True):
        if pockets:
            S = S - _union(list(pockets))
        return _union([S] + [_cone_z(x, y, zp - 0.01, zp + PIN_H, PIN_D / 2.0, PIN_D / 2.0) for x, y in sk['pins']])
    if sk['cs'] is None:                                       # ohne Sockel: keine Tasche, Noppen auf der Oberseite
        if pockets:
            S = S - _union(list(pockets))
        return _union([S] + [_knob(x, y, zp, st['knob_d'], st['knob_h']) for x, y in sk['pins']])
    pocket = sk['cs'].offset(st['tol_base'], mf.JoinType.Round, 2.0, SEG) if st['tol_base'] > 0 else sk['cs']
    S = S - _union([_extr(pocket, zp - POCKET, zp + 0.01)] + list(pockets))
    pins = [_cone_z(x, y, zp - POCKET - 0.01, zp - POCKET + PIN_H, PIN_D / 2.0, PIN_D / 2.0) for x, y in sk['pins']]
    return _union([S] + pins)


# ------------------------------------------------------------ Dichtleiste, Trennplatte (seit 0.144.0)
def _spread(P):
    """Lage beim Silikonguss mit Trennplatte: Haelfte 2 (und alles auf ihrer Seite) um die Plattendicke versetzt - Wanne,
    Klammern und die Noppen/Stifte der Grundplatte gelten fuer diese Lage (beim Abguss steht die Form ohne Grundplatte)."""
    tp, ys = P['tp'], P['ys']
    Q = dict(P)
    bx0, bx1, by0, by1, zp, ztop = P['blk']
    Q['blk'] = (bx0, bx1, by0, by1 + tp, zp, ztop)
    Q['floor'] = _rrect(bx0, by0, bx1, by1 + tp, CORNER_R)
    Q['clamp_pos'] = P['clamp_pos_s']
    sk = dict(P['sk'])
    sk['pins'] = [(x, y + tp if y > ys else y) for x, y in sk['pins']]
    sk['pocket'] = False
    Q['sk'] = sk
    return Q


def _seals(P, PS, cols):
    """Dichtleisten (Moldboxer „Sealing Barriers“; Nutzer: „außen 2 rillen verbaut, positiv an der einen seite, negativ an der
    anderen“): Fuge 1 (y = ys) Feder an Haelfte 1, Nut in Haelfte 2, dem Hohlraum-Schnitt in der Trennebene folgend; Ring um
    die Standflaeche: Steg auf der Grundplatte, Nut im Boden der Haelften (Lage des Silikongusses); 4 Teile: Fuge 2 (x = rib_x)
    Feder an 1a/2a, Nut in 1b/2b. Wo sich zwei kreuzen, hat die erste Fuge Vorrang; alle Federn enden ueber der Ring-Nut.
    Ausgespart: Saeulen der Klemmen oben (ab der Leistenkante: dort sitzt der Ruecken der Klemme) und Passkegel.
    -> dict (eigenes System; Eintraege None, wo nichts Platz hat)"""
    st, G = P['d'], P['G']
    w, h, s, d, n = st['seal_w'], st['seal_h'], st['tol_seal'], st['seal_d'], st['seal_n']
    tp, ys, zp, ztop = P.get('tp', 0.0), P['ys'], P['zp'], P['ztop']
    gdm, js, kp, hg, org = P['gdm'], G['js'], G['kp'], G['h'], G['org']
    sw = s * math.sqrt(2.0)
    rc = CONE_R + st['tol_cone'] + 0.8 + sw                    # die Nut ragt um das Spiel ueber das Gebiet (Pruefer)

    def lim(mat):                                              # Nut + Spiel nie tiefer als das Material dahinter - SEAL_WALL
        m_ = min(mat, tp) if tp else mat                       # (mit Trennplatte auch in der Platte)
        return max(0.05, min(h, m_ - SEAL_WALL - s))
    ti = min(_T(ZONE + 1.0), math.sqrt(max(st['wall'] ** 2 - WEB_CAP ** 2, 0.25)))   # Wand in der Fuge je Haelfte (_webs)
    tn = _T(0.0) - NOTCH_D                                     # Leiste unter der Einkerbung einer Klemme (1,6 mm)
    h1, hr, h2 = lim(min(ti, tn)), lim(FLOOR_T), lim(min(RIB_T / 2.0, tn))
    # Fuge 1: Hohlraum in der Trennebene (beide Haelften - weiter weg von ihr wird er nur kleiner, _demold); durch die
    # Klemmleisten hindurch (Pruefer: an Evoli liegen sie nur 3,2 mm vor dem Hohlraum - dort abgeschnitten, liesse sich der
    # aeussere Steg umgehen), darum oben die Tiefe auch unter der Einkerbung begrenzt
    C1 = ns.grid_cs(-gdm[:, js, :], org[[0, 2]], hg)
    xe0, xe1 = P['xe']
    reg = _rect(xe0 + 0.5, zp, xe1 - 0.5, ztop)
    for xa, xb, zt in cols:
        reg = reg - _rect(xa - 0.3 - sw, zt - CH - 0.3 - sw, xb + 0.3 + sw, ztop + 1.0)
    for xc, zc in P['cones']:
        reg = reg - mf.CrossSection.circle(rc, SEG).translate((xc, zc))
    T1, G1, p1 = ns.barrier(C1, reg, ((0.0, ys, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)), w, h1, s, d, n)
    # Ring um die Standflaeche: Hohlraum ueber die Tiefe der Nut (vereinigt), mit Trennplatte auseinandergeschoben
    kd = int(math.ceil((ns.h_eff(w, hr) + s + 0.3) / hg)) + 1
    Cb = ns.grid_cs(-gdm[:, :, kp:kp + kd + 1].min(axis=2), org[[0, 1]], hg)
    if tp:
        Cb = ns.expand_y(Cb, ys, tp)
    bx0, bx1, by0, by1 = PS['blk'][:4]
    m = CL_ZONE + st['tol_clamp'] + 2.0                          # frei von den Aussparungen der Klammern
    regb = _rect(bx0 + m, by0 + m, bx1 - m, by1 - m)
    R, GR, pb = ns.barrier(Cb, regb, ((0.0, 0.0, zp), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), w, hr, s, d, n)
    sw2 = 2.0 * sw
    wide = []                                                  # Stege, die seitlich ueber die Fuge hinausreichen (Pruefer:
    for k in range(int(n)):                                    # Abstand 10, 3 Stege - die aeusseren lagen ausserhalb der Form)
        for q_ in ns.loops(C1, d + sw + w / 2.0 + k * (w + ns.SEAL_GAP + sw2)):
            m_ = (q_[:, 1] > zp + 0.5) & (q_[:, 1] < ztop - 0.5)
            if m_.any() and ((q_[m_, 0] < xe0 + 0.7) | (q_[m_, 0] > xe1 - 0.7)).any():   # Mittellinie draussen: offen
                wide.append(k + 1)
                break
    out = dict(T1raw=T1, G1=G1, R=R, GR=GR, n1=len(p1), nr=len(pb), T2a=None, T2b=None, G2=None, n2=0, wide=wide,
               h=min(ns.h_eff(w, x) for x in ((h1, hr, h2) if P.get('parts') == 4 else (h1, hr))), h_want=ns.h_eff(w, h))
    out['T1'] = ns.nz(T1 - GR) if T1 is not None and GR is not None else T1
    if P.get('parts') == 4:
        xs = P['rib_x']
        ic = int(round((xs - org[0]) / hg))
        kx = int(math.ceil((ns.h_eff(w, h2) + s + 0.2) / hg)) + 1
        C2 = ns.grid_cs(-gdm[max(0, ic - kx):ic + kx + 1, :, :].min(axis=0), org[[1, 2]], hg)
        ye0, ye1 = P['ye']
        reg2 = _rect(ye0 + 0.5, zp, ye1 - 0.5, ztop)
        for z in P.get('cone_zs', []):
            for sy, ye in ((1.0, ye1), (-1.0, ye0)):
                reg2 = reg2 - mf.CrossSection.circle(rc, SEG).translate((ye - sy * ZONE / 2.0, z))
        T2, G2, p2 = ns.barrier(C2, reg2, ((xs, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
                                w, h2, s, d, n)
        if T2 is not None and G1 is not None:
            T2 = ns.nz(T2 - G1)                                  # Kreuzung: die Feder der ersten Fuge hat Vorrang
        if T2 is not None:
            Ta = ns.nz(T2.trim_by_plane((0.0, -1.0, 0.0), -ys))
            Tb = ns.nz(T2.trim_by_plane((0.0, 1.0, 0.0), ys))
            if GR is not None:
                Ta = ns.nz(Ta - GR) if Ta is not None else None
                Tb = ns.nz(Tb - GR.translate((0.0, -tp, 0.0))) if Tb is not None else None
            out.update(T2a=Ta, T2b=Tb)
        out.update(G2=G2, n2=len(p2))
    return out


def _rills(P):
    """Rillen der Trennplatte (Moldboxer: zwei Rillen rundum): rill_n Stege auf Seite 1, an derselben Stelle gleich geformte
    Nuten auf Seite 2 - die Platte bleibt ueberall gleich dick, die Silikonhaelften bekommen Nut und Feder und greifen beim
    Abguss ineinander. Im Silikon nahe der Hohlraumkante (RILL_D innen), nie naeher als RILL_M an Figur, Sockel, Fueller und
    Eingüssen; nur wo beide Haelften ueber die ganze Tiefe Silikon haben. -> (Stege, Nuten) oder (None, None)"""
    st, G = P['d'], P['G']
    n = st['rill_n']
    if not n:
        return None, None
    tp, ys, zp, ztop = P['tp'], P['ys'], P['zp'], P['ztop']
    rw = st['rill_w']
    rh = max(0.05, min(st['rill_h'], tp - 0.6, (rw - 0.2) / 2.0))
    gdm, sd, js, hg, org = P['gdm'], P['B']['sd'], G['js'], G['h'], G['org']
    kr = int(math.ceil((rh + 0.1) / hg)) + 1
    Cin = ns.grid_cs(-gdm[:, max(0, js - kr):js + kr + 1, :].max(axis=1), org[[0, 2]], hg)
    if Cin is None:
        return None, None
    Fs = ns.grid_cs(-sd[:, max(0, js - kr):js + kr + 1, :].min(axis=1), org[[0, 2]], hg)
    reg = Cin.offset(-RILL_D, mf.JoinType.Round, 2.0, SEG)
    if Fs is not None:
        reg = reg - Fs.offset(RILL_M, mf.JoinType.Round, 2.0, SEG)
    reg = reg ^ _rect(-1e4, zp, 1e4, ztop)
    if reg.is_empty():
        return None, None
    paths = []
    for k in range(n):
        paths += ns.loops(Cin, -(RILL_D + rw / 2.0 + k * (rw + RILL_GAP)))
    paths = ns.clip(paths, reg, rw)
    if not paths:
        return None, None
    ax = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))     # Steg/Nut ragen nach -y
    o1, o2 = (0.0, ys, 0.0), (0.0, ys + tp, 0.0)
    ridge = ns.sweep(paths, ns.rings_tongue(rw, rh), o1, *ax)
    groove = ns.sweep(paths, ns.rings_same(rw, rh), o2, *ax)
    if ridge is not None:
        ridge = ns.nz(ridge ^ ns.prism(reg, o1, *ax, -ns.EPS - 0.1, rh + 0.1))
    if groove is not None:
        groove = ns.nz(groove ^ ns.prism(reg, o2, *ax, -ns.EPS - 0.1, rh + 0.1))
    return ridge, groove


def _middle(P, PS, seal, pegs, holes, notches, cols):
    """Mittelstueck (Moldboxer; Nutzer: „Wir nehmen A. Resin lassen wir mal weg ... Mit petg kein problem.“): Figur (+ Sockel
    ohne Tasche, Spaltfueller, Eingüsse) und Trennplatte als EIN PETG-Teil. Die Figur ist an der Trennebene geteilt, ihre
    zweite Haelfte um die Plattendicke tp versetzt; die Platte fuellt die Luecke ueber die ganze Fugenflaeche (Leisten, Wand,
    Boden - an den Saeulen der Klemmen oben ab der Leistenkante frei). So schliessen die Formhaelften beim Abguss um tp, und
    der Abguss hat genau die Masse der Figur. Seite 1 der Platte passt zu Haelfte 1 (Nuten der Dichtleiste, Loecher der
    Passkegel), Seite 2 zu Haelfte 2 (Federn, Zapfen); im Silikon tragen beide Seiten die Rillen. -> Manifold"""
    st, B = P['d'], P['B']
    tp, ys, zp, ztop = P['tp'], P['ys'], P['zp'], P['ztop']
    xe0, xe1 = P['xe']
    bx0, bx1 = P['blk'][0], P['blk'][1]
    reg = _rect(xe0, zp, xe1, ztop) + _rect(bx0, zp, bx1, zp + FLOOR_T)
    for xa, xb, zt in cols:                                      # Saeulen der Klemmen oben: ab der Leistenkante frei
        reg = reg - _rect(xa, zt - CH, xb, ztop + 1.0)
    slab = mf.Manifold.extrude(reg, tp).rotate((90.0, 0.0, 0.0)).translate((0.0, ys + tp, 0.0))
    ex = B.get('_mid_exp')                                       # im Zwischenspeicher der Figur (bleibt bei kleinen Aenderungen)
    if ex is None or ex[0] != tp:
        if B.get('_mid_master') is None:                         # lose Teilchen (Bart-Straehnen) beruehren nichts: weglassen
            q = B['Mi'].decompose()
            big = max(p.volume() for p in q)
            keep = [p for p in q if p.volume() >= max(1.0, 0.002 * big)]
            fig = keep[0] if len(keep) == 1 else mf.Manifold.compose(keep)
            B['_mid_loose'] = len(q) - len(keep)
            B['_mid_master'] = _union([fig, _socket_solid(P, pocket=False, holes=False), B.get('fill_solid'),
                                       B.get('sprue_solid')])
        master = B['_mid_master']
        M1 = master.trim_by_plane((0.0, -1.0, 0.0), -(ys + 0.01))
        M2 = master.trim_by_plane((0.0, 1.0, 0.0), ys - 0.01).translate((0.0, tp, 0.0))
        ex = B['_mid_exp'] = (tp, mf.Manifold.compose([M1, M2]))
    add = [p.translate((0.0, tp, 0.0)) for p in pegs]            # Seite 2: Zapfen wie Haelfte 1
    sub = list(holes) + list(notches)                            # Seite 1: Loecher wie Haelfte 2; Klammern (Lage Silikonguss)
    if seal.get('G1') is not None:
        sub.append(seal['G1'])
    if seal.get('T1raw') is not None:
        f = seal['T1raw'].translate((0.0, tp, 0.0))
        add.append(f - seal['GR'] if seal.get('GR') is not None else f)
    if seal.get('GR') is not None:
        sub.append(seal['GR'])
    ridge, groove = _rills(P)
    if ridge is not None:
        add.append(ridge)
    if groove is not None:
        sub.append(groove)
    plate = _union([slab] + add)
    su = _union(sub)
    if su is not None:
        plate = plate - su
    mid = ex[1] + plate
    tb = st['tol_base']                                          # Noppen- bzw. Stift-Loecher in der Lage des Silikongusses
    if B['sk']['cs'] is None:
        r_, z0, z1 = st['knob_d'] / 2.0 + tb, zp - HOLE_LOW, zp + st['knob_h'] + tb
    else:
        r_, z0, z1 = PIN_D / 2.0 + tb, zp - 0.01, zp + PIN_H + tb
    hl = [_cone_z(x, y, z0, z1, r_, r_) for x, y in PS['sk']['pins']]
    return mid - _union(hl) if hl else mid


def make(P, bed=None, preview=False):
    """Alle Teile. -> dict mit Welt-Koerpern: plate, h1, h2, clips [..], clamps [..], base, cav, fig, 'print' =
    [(Schluessel, Koerper, Farbe)] zum Drucken abgelegt (aufgeraeumt mitten auf der Druckplatte bed = (Breite, Tiefe)),
    'fits' (passt auf die Druckplatte), n_cones, v_print (mm3 der Haelften). Seit 0.144.0: Dichtleisten in Haelften und
    Grundplatte, fill (Spaltfueller: mit der Figur drucken); mit Trennplatte mid (Mittelstueck: Figur + Platte, ein PETG-Teil -
    dann kein eigener Sockel, Fueller oder Loch-Objekt), clips_p (Klemmen fuer den Silikonguss) und asm (zusammengebaut in der
    Lage des Silikongusses: Haelfte 2 um die Plattendicke versetzt). preview: fuer die Vorschau (das Mittelstueck behaelt
    Splitter ohne Volumen - sie aufzuspueren kostet an der Wichtel-Form 1,5 s)."""
    st = P['d']
    zp, ztop = P['zp'], P['ztop']
    ys, tc = P['ys'], st['tol_clip']
    tp = P.get('tp', 0.0)
    PS = _spread(P) if tp else P                               # Lage beim Silikonguss (Wanne, Klammern, Stifte)
    sides = ((1.0, P['xe'][1]), (-1.0, P['xe'][0]))
    if st['clamps']:
        clamps, notches, pockets = _clamp_geo(PS)
    else:
        clamps, notches, pockets = [], [], []
    shell = P['Mo'].trim_by_plane((0.0, 0.0, 1.0), zp).trim_by_plane((0.0, 0.0, -1.0), -ztop)
    floor = _extr(P['floor'], zp, zp + FLOOR_T)
    rib, prof = _rib(P)
    side = [_extr(_fin_cs(sx, xe, ys), zp + FLOOR_T - 0.01, ztop) for sx, xe in sides]
    p4 = P.get('parts') == 4
    xs = P['rib_x']
    sides_y = ((1.0, P['ye'][1]), (-1.0, P['ye'][0]))           # 4 Teile: Leisten der zweiten Fuge hinten / vorn
    if p4:
        side += [_extr(_fin_cs(sy, ye, xs, cross=True), zp + FLOOR_T - 0.01, ztop) for sy, ye in sides_y]
    top = _top_clips(P, [P['Mo']] + side) if rib is not None else None
    avoid = [(q.bounds()[0] - TOP_LIP - 0.5, q.bounds()[2] + TOP_LIP + 0.5) for q in (top['carve'] if top else [])]
    small = _top_small(P, [shell, rib] + side, avoid)          # kleine Klemmen oben, wo die Fuge frei ist (Schale bis zum Rand)
    carve = (top['carve'] if top else []) + (small['carve'] if small else [])
    cols = [(q.bounds()[0], q.bounds()[2], g_['zt']) for g_ in (top, small) if g_ for q in g_['carve']]
    webs = _webs(P, carve)                                     # durchgehende Wand, Saeulen der Klemmen oben frei
    fins = side + webs + [rib] + (top['fins'] if top else []) + (small['fins'] if small else [])
    clips, clips_p = [], []
    cut = (top['notches'] if top else []) + (small['notches'] if small else [])
    for zc, hc in P['clip_rows']:
        for sx, xe in sides:
            clips.append(_extr(_clip_cs(sx, xe, ys), zc - hc / 2.0, zc + hc / 2.0))
            if tp:                                             # Silikonguss: das Paket ist um die Platte breiter
                clips_p.append(_extr(_clip_cs(sx, xe, ys, spread=tp), zc - hc / 2.0, zc + hc / 2.0))
            for sgn in (1.0, -1.0):
                cut.append(_extr(_notch_cs(sx, xe, ys, sgn), zc - hc / 2.0 - tc, zc + hc / 2.0 + tc))
        if p4:
            for sy, ye in sides_y:
                clips.append(_extr(_clip_cs(sy, ye, xs, cross=True), zc - hc / 2.0, zc + hc / 2.0))
                for sgn in (1.0, -1.0):
                    cut.append(_extr(_notch_cs(sy, ye, xs, sgn, cross=True), zc - hc / 2.0 - tc, zc + hc / 2.0 + tc))
    S = _union([shell, floor] + fins)
    cu = _union(cut)                                           # ohne Klemmen und Klammern: nichts abzuziehen (bis 0.131.0 Absturz)
    if cu is not None:
        S = S - cu
    A = (S - P['Mc_sub'][0]).trim_by_plane((0.0, -1.0, 0.0), -ys)
    Bh = (S - P['Mc_sub'][1]).trim_by_plane((0.0, 1.0, 0.0), ys)
    seal = {}                                                  # Dichtleisten (seit 0.144.0)
    if st['seal']:                                             # gemerkt, solange sich nichts aendert, was sie angeht (die halbe Rechnung)
        merk = P.get('merk', {})
        key = repr([st[k] for k in ('seal_w', 'seal_h', 'tol_seal', 'seal_d', 'seal_n', 'tol_cone', 'tol_clamp')] + [tp, P['xe'], P['ye'], P['cones'],
                   P.get('cone_zs'), P.get('parts'), xs, PS['blk'], cols])
        if merk.get('seal', (None,))[0] != key:
            merk['seal'] = key, _seals(P, PS, cols)
        seal = merk['seal'][1]
    if seal.get('T1') is not None:
        A = A + seal['T1']
    if seal.get('G1') is not None:
        Bh = Bh - seal['G1']
    if seal.get('GR') is not None:                             # Nut des Rings im Boden (Haelfte 2 in ihrer eigenen Lage)
        A = A - seal['GR']
        Bh = Bh - (seal['GR'].translate((0.0, -tp, 0.0)) if tp else seal['GR'])
    if notches:                                                # Aussparungen der Klammern (in der Lage des Silikongusses)
        nu = _union(notches)
        A = A - nu
        Bh = Bh - (nu.translate((0.0, -tp, 0.0)) if tp else nu)
    pegs, holes = [], []
    tcn = st['tol_cone']
    for xc, zc in P['cones']:
        pegs.append(mf.Manifold.cylinder(CONE_H + 0.01, CONE_R, CONE_R * 0.5, SEG).rotate((-90.0, 0.0, 0.0))
                    .translate((xc, ys - 0.01, zc)))
        holes.append(mf.Manifold.cylinder(CONE_H + tcn + 0.02, CONE_R + tcn, CONE_R * 0.5 + tcn, SEG)
                     .rotate((-90.0, 0.0, 0.0)).translate((xc, ys - 0.01, zc)))
    label, grams = _fill_text(P, A, prof, top['obst'] if top else None)
    A = _union([A] + pegs + [label])
    if holes:
        Bh = Bh - _union(holes)
    plate = _plate(PS, pockets, seal.get('R'))
    mid = _middle(P, PS, seal, pegs, holes, notches, cols) if tp else None
    base = _socket_solid(P) if not tp else None                # mit Trennplatte steckt das alles im Mittelstueck
    holes_o = _knob_holes(P) if not tp else None               # nur ohne Sockel: Loch-Objekt fuer die Figur
    fill = P['B'].get('fill_solid') if not tp else None        # Spaltfueller: mit der Figur drucken
    if p4:                                                     # an der Rippe teilen; Passkegel der zweiten Fuge (Zapfen links)
        A1, A2 = A.trim_by_plane((-1.0, 0.0, 0.0), -xs), A.trim_by_plane((1.0, 0.0, 0.0), xs)
        B1, B2 = Bh.trim_by_plane((-1.0, 0.0, 0.0), -xs), Bh.trim_by_plane((1.0, 0.0, 0.0), xs)
        peg_x, hole_x = {1.0: [], -1.0: []}, {1.0: [], -1.0: []}
        for sy, ye in sides_y:
            for z in P.get('cone_zs', []):
                yc = ye - sy * ZONE / 2.0
                peg_x[sy].append(mf.Manifold.cylinder(CONE_H + 0.01, CONE_R, CONE_R * 0.5, SEG).rotate((0.0, 90.0, 0.0))
                                 .translate((xs - 0.01, yc, z)))
                hole_x[sy].append(mf.Manifold.cylinder(CONE_H + tcn + 0.02, CONE_R + tcn, CONE_R * 0.5 + tcn, SEG)
                                  .rotate((0.0, 90.0, 0.0)).translate((xs - 0.01, yc, z)))
        A1, B1 = _union([A1] + peg_x[-1.0]), _union([B1] + peg_x[1.0])
        if hole_x[-1.0]:
            A2 = A2 - _union(hole_x[-1.0])
        if hole_x[1.0]:
            B2 = B2 - _union(hole_x[1.0])
        if seal.get('T2a') is not None:                        # Dichtleiste der zweiten Fuge: Feder an 1a/2a, Nut in 1b/2b
            A1 = A1 + seal['T2a']
        if seal.get('T2b') is not None:
            B1 = B1 + seal['T2b']
        if seal.get('G2') is not None:                         # an der Kreuzung bleibt die Feder der ersten Fuge an 1b
            A2 = A2 - (seal['G2'] - seal['T1'] if seal.get('T1') is not None else seal['G2'])
            B2 = B2 - seal['G2']
        quarters = [_no_dust(m.simplify(CLEAN)) for m in (A1, A2, B1, B2)]
        r_cones_x = sum(len(v) for v in peg_x.values())
    else:
        quarters, r_cones_x = None, 0
    # Splitter-Dreiecke der Schnitte zusammenlegen (1 Mikrometer, Form und Spiel unveraendert)
    plate, A, Bh = (_no_dust(m.simplify(CLEAN)) for m in (plate, A, Bh))
    base, fill = (_no_dust(m.simplify(CLEAN)) if m is not None else None for m in (base, fill))
    r_loose = P['B'].get('_mid_loose', 0) if mid is not None else 0
    if mid is not None and not preview:
        mid = _no_dust(mid)
    clips, clamps, clips_p = ([c.simplify(CLEAN) for c in L] for L in (clips, clamps, clips_p))
    tops = [c.simplify(CLEAN) for c in top['clips']] if top else []
    smalls = [c.simplify(CLEAN) for c in small['clips']] if small else []
    tops_p = [c.simplify(CLEAN) for c in top['clips_p']] if top else []
    smalls_p = [c.simplify(CLEAN) for c in small['clips_p']] if small else []
    deg = P['deg']
    back = (lambda m: _rot(m, -deg) if m is not None else None) if deg else (lambda m: m)
    if quarters is not None:
        halves = [('q1a', quarters[0], COL_H1), ('q1b', quarters[1], COL_H1), ('q2a', quarters[2], COL_H2),
                  ('q2b', quarters[3], COL_H2)]
    else:
        halves = [('h1', A, COL_H1), ('h2', Bh, COL_H2)]
    r = dict(plate=back(plate), h1=back(A), h2=back(Bh), clips=[back(c) for c in clips + tops + smalls],
             clamps=[back(c) for c in clamps], base=back(base), holes=back(holes_o), cav=back(P['Mc']), fig=P['M'],
             halves=[(k, back(m), c) for k, m, c in halves], n_cones_x=r_cones_x, fill=back(fill), mid=back(mid),
             clips_p=[back(c) for c in clips_p + tops_p + smalls_p], tp=tp, asm=None,
             seal=dict((k, seal.get(k, 0)) for k in ('n1', 'nr', 'n2', 'h', 'h_want', 'wide')) if seal else None)
    if tp:                                                     # zusammengebaut in der Lage des Silikongusses
        def sh(m):
            return back(m.translate((0.0, tp, 0.0)))
        c1 = P['Mc'].trim_by_plane((0.0, -1.0, 0.0), -(ys + 1.0))        # bis in die Platte: das Mittelstueck schneidet zu
        c2 = P['Mc'].trim_by_plane((0.0, 1.0, 0.0), ys - 1.0)
        dy = (P['blk'][3] - P['blk'][2]) + tp + 15.0           # die normalen Klemmen (fuer den Abguss) liegen vor der Form
        r['asm'] = dict(halves=[(k, back(m) if k[1] == '1' else sh(m), c) for k, m, c in halves], plate=r['plate'],
                        solids=[(r['mid'], COL_MID)], cav=[back(c1), sh(c2)], clips=r['clips_p'],
                        clamps=r['clamps'], spare=[back(c.translate((0.0, -dy, 0.0))) for c in clips + tops + smalls])
    r['print'], r['fits'] = _layout(P, plate, halves, clips + [c.rotate((0.0, 90.0, 0.0)) for c in tops + smalls], clamps,
                                    bed, mid=mid, clips_p=clips_p + [c.rotate((0.0, 90.0, 0.0)) for c in tops_p + smalls_p],
                                    clamp_pos=PS['clamp_pos'])
    r['n_top'], r['top_w'] = len(tops), (top['w'] if tops else 0.0)
    r['n_top_small'] = len(smalls)
    r['n_cones'] = len(pegs)
    r['fill_g'], r['fill_ok'] = grams, label is not None
    r['v_print'] = sum(m.volume() for _k, m, _c in halves)
    r['v_mid'] = mid.volume() if mid is not None else 0.0
    r['mid_loose'] = r_loose
    return r


def _layout(P, plate, halves, clips, clamps, bed=None, mid=None, clips_p=(), clamp_pos=None):
    """Druckfertig und aufgeraeumt mitten auf der Druckplatte, wie der Nutzer es in 'evoli_silikonform_test' angeordnet hat:
    links oben die Grundplatte flach, darunter die Haelften STEHEND wie zusammengebaut (aussen hoechstens 45 Grad Ueberhang,
    innen nur kleine flache Stellen - Bruecken); rechts daneben in Spalten die Klemmen (stehend, Profil auf dem Bett) und die
    Klammern (auf der Seite, alle gleich gedreht). Im eigenen System (Haelften laengs x). bed = (Breite, Tiefe), Mitte im
    Ursprung. -> ([(Schluessel, Koerper, Farbe)], passt auf die Druckplatte)"""
    rows = [[('plate', plate, COL_PLATE)]] + [[h for h in halves if h[0][1] == n] for n in '21']   # Haelfte 2 oben, 1 darunter
    if len(halves) == 2:
        rows = [[('plate', plate, COL_PLATE)], [halves[1]], [halves[0]]]
    if mid is not None:                                          # Trennplatte: Mittelstueck stehend wie zusammengebaut
        rows.append([('mid', mid, COL_MID)])
    small = [('clip', c, COL_CLIP) for c in clips] + [('clipp', c, COL_CLIP_P) for c in clips_p]
    for c, (n2, _x, _y, _L) in zip(clamps, P['clamp_pos'] if clamp_pos is None else clamp_pos):   # laengs x bzw. y ->
        #                                                         senkrecht, Profil gleich gedreht
        small.append(('clamp', c.rotate((0.0, -90.0, 0.0)) if n2[1] else c.rotate((90.0, 0.0, 0.0)).rotate((0.0, 0.0, 90.0)),
                      COL_CLAMP))

    def bb(m):
        return np.asarray(m.bounding_box())
    out, y, wbig = [], 0.0, 0.0
    for row in rows:                                            # links: von oben nach unten (4 Teile: je Haelfte zwei nebeneinander)
        x, dy = 0.0, 0.0
        for k, m, col in row:
            b = bb(m)
            out.append((k, m.translate((x - b[0], y - b[4], -b[2])), col))
            x += (b[3] - b[0]) + LAY_GAP
            dy = max(dy, b[4] - b[1])
        y -= dy + LAY_GAP
        wbig = max(wbig, x - LAY_GAP)
    hcol = max(-y - LAY_GAP, 1.0)
    x, y, colw, last = wbig + LAY_GAP, 0.0, 0.0, None
    for k, m, col in small:                                     # rechts: Spalten so hoch wie links, neue Sorte = neue Spalte
        b = bb(m)
        dy = b[4] - b[1]
        if last is not None and (k != last or -(y - dy) > hcol + 1e-6):
            x, y, colw = x + colw + LAY_GAP_S, 0.0, 0.0
        out.append((k, m.translate((x - b[0], y - b[4], -b[2])), col))
        y -= dy + LAY_GAP_S
        colw, last = max(colw, b[3] - b[0]), k
    B = np.array([bb(m) for _k, m, _c in out])
    lo, hi = B[:, :3].min(axis=0), B[:, 3:].max(axis=0)
    c = (lo + hi) / 2.0
    bed = BED if bed is None else (float(bed[0]), float(bed[1]))
    fits = hi[0] - lo[0] <= bed[0] + 1e-6 and hi[1] - lo[1] <= bed[1] + 1e-6
    return [(k, m.translate((-c[0], -c[1], 0.0)), col) for k, m, col in out], fits


def scene_parts(r):
    """Teile wie zusammengebaut (Vorschau X-Ray/Schnitt, Ablage „Zusammengebaut“). Mit Trennplatte (seit 0.144.0) in der Lage
    des Silikongusses: Haelfte 2 um die Plattendicke versetzt, Mittelstueck, Klemmen fuer den Silikonguss; die normalen
    Klemmen (fuer den Abguss) liegen vor der Form. -> dict(halves, plate, solids [(Koerper, Farbe[, Deckkraft])], cav [..],
    clips, clamps, spare)"""
    if r.get('asm'):
        return r['asm']
    solids = [(r['fig'], COL_FIG)] + [(m, COL_BASE) for m in (r.get('base'), r.get('fill')) if m is not None]
    return dict(halves=r['halves'], plate=r['plate'], solids=solids, cav=[r['cav']], clips=r['clips'], clamps=r['clamps'],
                spare=[])


def xray(P, r):
    """Vorschau "X-Ray": Schale und Platte durchsichtig, Silikon hellblau, Figur, Sockel, Klemmen, Klammern - mit Trennplatte
    das Mittelstueck in der Lage des Silikongusses (deckend seit 0.165.0: Silikon, Haelften und Platte legten sich darueber)."""
    S = scene_parts(r)
    items = list(S['solids']) + [(c, COL_SIL, 0.30) for c in S['cav']] + [(m, c, 0.13) for _k, m, c in S['halves']] + \
        [(S['plate'], COL_PLATE, 0.45)]
    col = COL_CLIP_P if r.get('asm') else COL_CLIP
    items += [(c, col) for c in S['clips']] + [(c, COL_CLAMP) for c in S['clamps']]
    return items


def ansicht(P, r, mode, side):
    """Teile fuer die Vorschau -> [(Netz, Farbe[, Deckkraft])]. mode: 'xray', 'print' (wie zum Drucken abgelegt) oder 'cut' (aufgeschnitten;
    side = Blick-Seite, siehe preview3d.camera_side)"""
    if mode == 'xray':
        return xray(P, r)
    if mode == 'print':
        return [(m, c) for _k, m, c in r['print']]
    S = scene_parts(r)                                         # mit Trennplatte in der Lage des Silikongusses (0.144.0)
    solid = _union([q[0] for q in S['solids']])
    pairs = [(m, c) for _k, m, c in S['halves']] + [(S['plate'], COL_PLATE)] + [(q[0], q[1]) for q in S['solids']] + \
        [(c - solid, COL_SIL) for c in S['cav']] + [(c, COL_CLIP_P if r.get('asm') else COL_CLIP) for c in S['clips']] + \
        [(c, COL_CLAMP) for c in S['clamps']]
    return p3.cut_pairs(pairs, _kasten(S['halves']), side)


def _kasten(teile):
    b = np.array([m.bounding_box() for _k, m, _c in teile])
    return np.concatenate([b[:, :3].min(0), b[:, 3:].max(0)])


def einfuegen(P, r):
    """Was „Gussform machen“ ins Projekt legt -> [(Schluessel, Netz, Farbe)]"""
    if P['d']['layout'] == 'print':
        items = list(r['print'])
    else:                                                      # mit Trennplatte: in der Lage des Silikongusses (0.144.0)
        S = scene_parts(r)
        pm = bool(r.get('asm'))
        items = [('plate', S['plate'], COL_PLATE)] + list(S['halves']) + \
            [('clipp' if pm else 'clip', c, COL_CLIP_P if pm else COL_CLIP) for c in S['clips']] + \
            [('clamp', c, COL_CLAMP) for c in S['clamps']] + [('clip', c, COL_CLIP) for c in S['spare']]
        if r.get('mid') is not None:
            items.append(('mid', r['mid'], COL_MID))
    # Sockel und Spaltfueller bleiben an der Figur (mit ihr drucken), ohne Sockel die Loecher fuer die Noppen (Loch-Objekt)
    return items + [(k, r[k], COL_BASE) for k in ('base', 'fill', 'holes') if r.get(k) is not None]


# ------------------------------------------------------------ Auftraege des Fensters (im Hilfsprozess, hc.rechner; seit 0.191.0)
NETZE = ('M', 'B', 'Mc', 'Mc_sub', 'Mo', 'gdm', 'F', 'merk')     # bleiben hier: das Fenster braucht nur die Zahlen
ZAHLEN = ('tp', 'seal', 'fits', 'n_cones', 'n_cones_x', 'n_top', 'n_top_small', 'fill_g', 'fill_ok', 'v_print', 'mid_loose')
_HIER = {}                                                     # die Figur, ihr Zwischenspeicher und die letzte Rechnung
_SCHLOSS = threading.Lock()


def auftrag(was, key, A, st, bed, sicht=None):
    """Eine Rechnung fuer das Fenster. key = Nummer der Figur, A = ihre Dreiecke (mm) oder None, wenn sie schon hier ist, st = Einstellungen,
    bed = Druckplatte. was: 'bild' (Vorschau, sicht = (Modus, Seite)) oder 'teile' (Gussform machen).
    -> dict(fehlt=True): bitte noch einmal mit A; dict(fehler=Text); sonst P und r (nur Zahlen und Flaechen, siehe _zahlen), dazu
    bild = {sicht: Teile fuer preview3d.Preview} oder teile = [(Schluessel, (Ecken, Dreiecke), Farbe)]"""
    with _SCHLOSS:
        try:
            H = _HIER
            if H.get('key') != key:
                if A is None:
                    return dict(fehlt=True)
                H.clear()
                H.update(M=hw.manifold_from_tris(A), memo={}, letzte=None, key=key)
            genau = was == 'teile' and bool(st['plate'])       # nur das Mittelstueck ist fuer die Vorschau nicht ganz fertig
            frage = (st, bed, genau)
            if H['letzte'] is None or H['letzte'][0] != frage:
                H['letzte'] = None
                P = plan(H['M'], st, H['memo'])
                H['letzte'] = frage, P, make(P, bed=bed, preview=not genau)
            _f, P, r = H['letzte']
            aus = _zahlen(P, r)
            if was == 'teile':
                aus['teile'] = [(k, _netz(m), c) for k, m, c in einfuegen(P, r)]
            else:
                bild = p3.items_of(ansicht(P, r, *sicht), True)
                big = sum(len(q[1]) for q in bild) >= p3.BIG     # dann zeichnet die Grafikkarte: gleich in ihrer Genauigkeit
                aus['bild'] = {sicht: [(q[0].astype(np.float32) if big else q[0], q[1].astype(np.int32)) + q[2:] for q in bild]}
            return aus
        except (NegMoldError, hw.HollowError) as ex:
            return dict(fehler=str(ex))


def vergiss():
    """Speicher frei, falls das Programm selbst gerechnet hat (ohne Hilfsprozess)"""
    if _SCHLOSS.acquire(blocking=False):
        _HIER.clear()
        _SCHLOSS.release()


def _netz(M):
    m = M.to_mesh()
    return np.array(m.vert_properties, np.float32)[:, :3], np.array(m.tri_verts, np.int32)


def _zahlen(P, r):
    """Plan und Teile ohne Netze und Felder: was Texte, Hinweise und Trennebene des Fensters brauchen"""
    B = P['B']
    kasten = _kasten(scene_parts(r)['halves'])
    return dict(P=dict({k: v for k, v in P.items() if k not in NETZE}, B=dict(fr=bool(B.get('fr')), sprues=B.get('sprues'))),
                r=dict({k: r.get(k) for k in ZAHLEN}, v_plate=r['plate'].volume(), n_clips_p=len(r['clips_p']), base=r['base'] is not None,
                       mid=r['mid'] is not None, ext=(kasten[:3], kasten[3:])))
