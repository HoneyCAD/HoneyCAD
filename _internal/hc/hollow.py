# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aushoehlen und Deckel (Vorbild: layerling - nur das Verhalten nachgebaut, kein Code uebernommen).

Alles rechnet auf geschlossenen Netzen (manifold3d), z nach oben. Seiten: oben/unten = +z/-z, vorne/hinten = -y/+y,
links/rechts = -x/+x (wie die Ansichten "Vorne"/"Rechts").

Aushoehlen: die Waende wachsen nach innen, aussen bleibt alles. Der Hohlraum ist der um die Wandstaerke geschrumpfte
Koerper; an offenen Seiten wird der Koerper vorher um eine Platte verlaengert, damit der Hohlraum durch die Seite reicht.
 - gerader Koerper (ueberall gleicher Querschnitt entlang einer Achse): Umriss in 2D nach innen versetzt (genau, schnell)
 - alles andere: Schrumpfen mit einer Kugel (Minkowski-Differenz)
Deckel: der Koerper wird knapp unter dem Rand geschnitten; aus Umriss und Oeffnung entstehen Platte, Lippe und Rand.
"""
import math

import numpy as np

from . import csg, npmesh

try:
    import manifold3d as mf
except Exception:   # noqa
    mf = None

SIDES = ('top', 'bottom', 'front', 'back', 'left', 'right')
SIDE_NAMES = {'top': 'Oben', 'bottom': 'Unten', 'front': 'Vorne', 'back': 'Hinten', 'left': 'Links', 'right': 'Rechts'}
_AX = {'top': (2, 1), 'bottom': (2, -1), 'front': (1, -1), 'back': (1, 1), 'left': (0, -1), 'right': (0, 1)}
MIN_WALL = 0.2
MINK_MAX_TRIS = 60000            # darueber dauert das Schrumpfen mit der Kugel zu lange
SEG = 96                         # Kreisteilung fuer Rundungen in 2D
# Stapelbar: Kragen aussen auf dem Rand, Nut unter der Wand
STACK_PLAY, STACK_EXTRA, STACK_MIN_WALL = 0.2, 1.0, 1.2
STACK_MIN_H, STACK_MAX_H, STACK_H = 1.0, 10.0, 3.0
# Deckel
LID_TYPES = ('plug', 'cap', 'both', 'flat', 'screw', 'screwin', 'bayonet', 'slide')
LID_TYPE_NAMES = {'plug': 'Eingesteckt', 'cap': 'Übergestülpt', 'both': 'Beidseitig', 'flat': 'Flach',
                  'screw': 'Aufgeschraubt', 'screwin': 'Eingeschraubt', 'bayonet': 'Bajonett', 'slide': 'Eingeschoben'}
LID_TYPE_HINTS = {
    'bayonet': 'Ein Deckel, der über Nocken außen oben am Körper gesteckt und zum Verriegeln gedreht wird, wie ein '
               'Bajonettverschluss. Für runde Körper: Zylinder, Rohr, runder Topf.',
    'slide': 'Eine Platte, die durch eine Wand hineingeschoben wird und mit ihren Kanten in Nuten in den drei anderen '
             'Wänden läuft, wie bei einem hölzernen Federkasten. Für eine Kiste mit geraden Wänden.',
    'plug': 'Eine Platte so groß wie der Körper, darunter eine Lippe, die in die Öffnung greift.',
    'cap': 'Eine Platte eine Wand breiter als der Körper, darunter ein Rand, der außen herum greift.',
    'both': 'Platte eine Wand breiter als der Körper, darunter eine Lippe in die Öffnung und ein Rand außen herum: '
            'die Wand des Körpers sitzt dazwischen in einer Nut, wie bei einer Frischhaltedose.',
    'flat': 'Nur eine Platte so groß wie der Körper, zum Auflegen oder Ankleben.',
    'screw': 'Deckel mit Gewinde innen im Rand, der auf dasselbe Gewinde außen oben am Körper geschraubt wird, '
             'wie bei einem Schraubglas. Für runde Körper.',
    'screwin': 'Platte auf dem Rand mit einem Gewindezapfen darunter, der in dasselbe Gewinde innen in der Öffnung '
               'geschraubt wird. Für runde Körper mit runder Öffnung.'}
LID_DEFAULTS = dict(type='plug', thickness=2.0, gap=0.2, depth=4.0, wall=1.6, magnets=False, magnet_d=6.0, magnet_h=2.0,
                    magnet_gap=0.1, bumps=False, bump_h=0.4, handle='none', pitch=3.0, turns=2.0, lugs=3, bdepth=8.0,
                    hinge=False, hinge_pin=1.75, latches=0, hinge_style='outside', hinge_side='back', slide_side='front',
                    slide_frame=0.0, latch_back=False, detent=0.3, tether=False, flip=False, flip_d=8.0, thread_std='own')
LID_BOOLS = ('magnets', 'bumps', 'hinge', 'latch_back', 'tether', 'flip')
HINGE_STYLES = (('outside', 'Außen'), ('flush', 'Bündig'), ('pivot', 'Drehzapfen'))
HINGE_STYLE_HINTS = {'outside': 'Hinter der Seite: der Deckel klappt ganz auf, die Knöchel stehen über.',
                     'flush': 'In der Wand: die Kiste behält ihr Maß, der Deckel öffnet bis etwa 140°.',
                     'pivot': 'Der Deckel liegt auf einer Auflage in der Öffnung und dreht sich auf zwei Stiften durch die '
                              'Seitenwände, bis etwa 95°.'}
HINGE_SIDES = (('back', 'Hinten'), ('right', 'Rechts'), ('front', 'Vorne'), ('left', 'Links'))
SLIDE_SIDES = (('front', 'Vorne'), ('right', 'Rechts'), ('back', 'Hinten'), ('left', 'Links'))
# Norm-Gewinde: Name, Durchmesser ueber das Gewinde (T), Hals unter dem Gewinde (E), lichte Weite fuer die Grate der Kappe,
# Steigung, Flankenwinkel gegen die Querebene, Gratbreite, Beginn unter dem Rand, Umdrehungen am Hals, Tiefe der Kappe.
# Zahlen wie layerling sie nennt (dort mit Quellen: ISBT/BOSL2 fuer PCO, DIN 168-1 fuer GL 45, gemessene Glaeser fuer Mason);
# die Normzeichnungen selbst sind nicht frei - Naeherungen, vor dem Gebrauch an einem echten Hals pruefen.
THREAD_STDS = {'pco1881': ('PCO 1881', 27.4, 24.94, 25.07, 2.7, 15.0, 1.02, 1.7, 650.0 / 360.0, 10.0),
               'pco1810': ('PCO 1810', 27.43, 24.51, 25.07, 3.18, 20.0, 1.06, 1.7, 810.0 / 360.0, 13.0),
               'gl45': ('GL 45', 45.0, 42.3, 42.3, 4.0, 30.0, 1.14, 3.0, 2.0, 20.0),
               'mason70': ('Mason 70', 69.85, 66.25, 67.25, 6.35, 30.0, 1.52, 3.0, 1.0, 13.0),
               'mason86': ('Mason 86', 85.85, 82.25, 83.25, 6.35, 30.0, 1.52, 3.0, 1.0, 13.0)}
THREAD_STD_NAMES = (('own', 'Frei'),) + tuple((k, v[0]) for k, v in THREAD_STDS.items())
THREAD_STD_HINTS = {'pco1881': 'der 28-mm-Hals der meisten Wasser- und Limoflaschen', 'pco1810': 'der ältere, höhere 28-mm-Flaschenhals',
                    'gl45': 'Laborflaschen (DIN 168-1)', 'mason70': 'Einmachglas, normale Öffnung', 'mason86': 'Einmachglas, weite Öffnung'}
NECK_SMALLER, NECK_LARGER = 1.0, 0.2
LID_CHOICES = dict(hinge_style=tuple(k for k, _n in HINGE_STYLES), hinge_side=tuple(k for k, _n in HINGE_SIDES),
                   slide_side=tuple(k for k, _n in SLIDE_SIDES), thread_std=('own',) + tuple(THREAD_STDS))
LID_FITS = (('Stramm', 0.1), ('Normal', 0.2), ('Locker', 0.3))
LID_LIMITS = dict(thickness=(0.4, 10.0), gap=(0.0, 1.0), depth=(1.0, 50.0), wall=(0.4, 10.0), magnet_d=(2.0, 25.0),
                  magnet_h=(0.5, 10.0), magnet_gap=(0.0, 0.5), bump_h=(0.2, 0.8), pitch=(2.0, 8.0), turns=(1.0, 8.0),
                  lugs=(2, 4), bdepth=(3.0, 30.0), hinge_pin=(1.0, 8.0), latches=(0, 4), detent=(0.0, 0.5), slide_frame=(0.0, 5.0),
                  flip_d=(4.0, 40.0))
# Bajonett: Nocke steht LUG_P heraus, gerades Stueck LUG_H hoch, darunter 45 Grad; Spalt in der Hoehe BAY_AXIAL
LUG_P, LUG_H, LUG_TOP, BAY_AXIAL, BAY_LEDGE = 1.5, 2.0, 1.0, 0.3, 1.0
# Schiebedeckel: Nut hoechstens SLIDE_GROOVE tief, SLIDE_KEEP der Wand bleibt stehen
SLIDE_GROOVE, SLIDE_KEEP, SLIDE_MIN_HOLD = 1.5, 0.8, 0.4
# Rahmen: so viel Wand bleibt ueber dem Schlitz; Griffrillen: Zahl, Tiefe, Laenge, Abstand vom Ende
SLIDE_FRAME_KEEP, SLIDE_GRIP_N, SLIDE_GRIP_D, SLIDE_GRIP_W, SLIDE_GRIP_START = 1.0, 4, 0.6, 24.0, 2.0
DETENT_R = 3.0                   # Radius der Rastnase am Bajonett, von oben gesehen
PIVOT_LEDGE, PIVOT_PIN_DEPTH, PIVOT_MIN_WALL = 1.2, 6.0, 0.8
# Halteband: Ringbreite und -hoehe, Steg (Breite, Dicke), Halt des Wulstes, gerade Flanke, Kragen, Schlitz, Anheben, Zugabe
TETHER_RING_W, TETHER_RING_H, TETHER_STRAP_W, TETHER_STRAP_T = 1.2, 2.0, 5.0, 0.6
TETHER_HOLD, TETHER_FACE, TETHER_COLLAR, TETHER_SLOT, TETHER_LIFT, TETHER_SLACK = 0.5, 0.4, 1.0, 1.5, 1.0, 3.0
# Klappverschluss: Sitz (45 Grad), Schnappen, halber Winkel der Rastkante, Steg (Dicke, Laenge), Rille, Lage der Rille
FLIP_SEAT, FLIP_SNAP, FLIP_CATCH, FLIP_HINGE_T, FLIP_HINGE_L, FLIP_GROOVE, FLIP_GROOVE_AT = 0.6, 0.2, 40.0, 0.4, 3.0, 0.8, 0.4
# Scharnier: Knoechelwand, Spiel zwischen den Knoecheln, Spiel des Stifts im Deckel / Halt im Koerper
HINGE_WALL, HINGE_GAP, HINGE_PLAY, HINGE_GRIP, HINGE_MIN_W = 1.6, 0.3, 0.2, 0.05, 3.0
# Verschluss: Stiftradius, Clip-Breite, Clip-Wand, Spiel um den Stift, Halt (Maul enger als der Stift), Stift unter dem Rand
LATCH_R, LATCH_W, LATCH_WALL, LATCH_PLAY, LATCH_GRIP, LATCH_DROP, LATCH_CHEEK = 1.5, 12.0, 1.6, 0.15, 0.3, 6.0, 2.0
MAGNET_SIZES = ((6.0, 2.0), (8.0, 3.0), (10.0, 3.0))
MAGNET_EXTRA, MAGNET_SKIN, MAGNET_WALL = 0.2, 0.6, 1.2
BUMP_R, DIMPLE_PLAY, DIMPLE_SKIN = 1.5, 0.1, 0.4
TAB_W, TAB_REACH, TAB_R = 20.0, 6.0, 3.0
NOTCH_R, NOTCH_W, NOTCH_SKIN = 5.0, 16.0, 0.8
THREAD_MAX_DEPTH, SCREW_MIN_WALL = 1.5, 0.8
MIN_OPENING = 1.0                # mm2: kleiner ist keine Oeffnung
LID_SIDE_GAP = 10.0              # so weit neben dem Koerper liegt der Deckel


class HollowError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


def _de(v):
    """Zahl deutsch, ohne ueberfluessige Nullen."""
    return ('%.2f' % v).rstrip('0').rstrip('.')


# ------------------------------------------------------------------ Merker fuer die Werkzeug-Fenster (0.191.0)
# Deckel, Aushoehlen, Gussform, Stempel und Ventilkappe rechnen alle mit dem geschlossenen Netz der Figur. Es zu bauen dauert bei einer
# Million Dreiecke 0.4 s; beim Deckel und beim Aushoehlen war das bei jedem Reglerschritt faellig. Gemerkt wird nur, solange eines dieser
# Fenster offen ist (hollowmode._ToolWin ruft merken), und je Art nur das letzte: So ein Netz belegt weit ueber 100 MB.
_NETZ = {}
_MERKEN = [False]


def merken(an):
    """Netze der Figur merken (ein Werkzeug-Fenster ist offen) oder vergessen"""
    _MERKEN[0] = bool(an)
    if not an:
        _NETZ.clear()


def _gemerkt(art, key, grund, bauen):
    """Netz der Art mit diesem Schluessel, gebaut aus dem Grundnetz grund (genau dieses Objekt), sonst bauen()"""
    c = _NETZ.get(art)
    if c is not None and c[0] == key and c[1] is grund:
        return c[2]
    M = bauen()
    if _MERKEN[0]:
        _NETZ[art] = (key, grund, M)
    return M


# ------------------------------------------------------------------ Hilfen
OFFEN = 'Der Körper ist nicht geschlossen. Schließe oder repariere ihn zuerst.'


def _netz(A):
    """Dreiecksfeld (n, 3, 3) in mm -> geschlossenes Netz oder None"""
    return csg.manifold_from_arrays(A, np.zeros(len(A), dtype=np.int64)) if len(A) else None


def manifold_of(o):
    """Objekt -> geschlossenes Netz in Weltkoordinaten (oder HollowError)."""
    from . import scene as sc
    if mf is None:
        raise HollowError('manifold3d fehlt')
    key = (o.id, o.version, tuple(o.pos), tuple(o.size), tuple(o.rot), tuple(o.flip))
    M = _gemerkt('welt', key, o.base_polys(), lambda: _netz(np.asarray(sc.world_tri_array(o)[0], dtype=np.float64)))
    if M is None:
        raise HollowError(OFFEN)
    return M


def manifold_from_tris(A):
    """Dreiecksfeld (n, 3, 3) in mm -> geschlossenes Netz (oder HollowError). Ohne Objekt und ohne Tk, also auch in einem
    Hilfsfaden (seit 0.145.0: die negative Gussform rechnet die Vorschau im Hintergrund - Groot, 2 Mio. Dreiecke: 2,6 s)."""
    if mf is None:
        raise HollowError('manifold3d fehlt')
    M = _netz(A)
    if M is None:
        raise HollowError(OFFEN)
    return M


def arrays_of(M):
    """Netz -> Dreiecksfeld (n, 3, 3) in mm."""
    mesh = M.to_mesh()
    vp = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    return vp[np.asarray(mesh.tri_verts, dtype=np.int64)]


_PERM = {2: ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 0: ((0, 1, 0), (0, 0, 1), (1, 0, 0)), 1: ((0, 0, 1), (1, 0, 0), (0, 1, 0))}


def _to_z(M, ax, sign=1):
    """Koerper so drehen, dass die Achse ax (Richtung sign) nach +z zeigt. -> (gedreht, Rueckweg)"""
    R = np.array(_PERM[ax], dtype=np.float64)
    if sign < 0:
        R = np.diag([1.0, -1.0, -1.0]) @ R              # halbe Drehung um x: z -> -z, nichts gespiegelt
    T = np.hstack([R, np.zeros((3, 1))])
    Tb = np.hstack([R.T, np.zeros((3, 1))])
    return M.transform(T), (lambda X: X.transform(Tb))


def _extr(cs, lo, hi):
    return mf.Manifold.extrude(cs, hi - lo).translate((0.0, 0.0, lo))


def _parts(cs):
    """Querschnitt -> (Aussenumrisse ohne Loecher, Loecher als Flaechen)."""
    outer, holes = [], []
    for p in cs.to_polygons():
        p = np.asarray(p, dtype=np.float64)
        if len(p) < 3:
            continue
        a = 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))
        if a > 0:
            outer.append(p)
        elif -a >= MIN_OPENING:
            holes.append(p[::-1])
    return mf.CrossSection(outer), mf.CrossSection(holes)


def _xor_area(a, b):
    return float((a - b).area()) + float((b - a).area())


def _prism_section(M):
    """Ist M entlang z ueberall gleich (gerader Koerper)? -> Querschnitt oder None."""
    b = M.bounding_box()
    z0, z1 = b[2], b[5]
    h = z1 - z0
    if h <= 1e-6:
        return None
    e = min(0.01, h * 1e-3)
    mid = M.slice(z0 + h * 0.5)
    a = float(mid.area())
    if a <= 1e-9 or abs(a * h - float(M.volume())) > 2e-4 * a * h + 1e-6:
        return None
    for z in (z0 + e, z0 + h * 0.25, z0 + h * 0.75, z1 - e):
        if _xor_area(M.slice(z), mid) > 2e-4 * a + 1e-6:
            return None
    return mid


def _shrunk(M, wall, edges):
    """Der um wall geschrumpfte Koerper (leer, wenn nichts bleibt)."""
    for ax in (2, 0, 1):
        R, back = _to_z(M, ax)
        cs = _prism_section(R)
        if cs is None:
            continue
        b = R.bounding_box()
        lo, hi = b[2] + wall, b[5] - wall
        if hi - lo <= 1e-6:
            return mf.Manifold()
        inner = cs.offset(-wall, mf.JoinType.Round if edges == 'round' else mf.JoinType.Miter, 6.0, SEG)
        if inner.is_empty() or inner.area() <= 1e-9:
            return mf.Manifold()
        return back(_extr(inner, lo, hi))
    if M.num_tri() > MINK_MAX_TRIS:
        raise HollowError('Dieser Körper hat zu viele Flächen (%d) zum Aushöhlen. Vereinfache ihn zuerst.' % M.num_tri())
    return M.minkowski_difference(mf.Manifold.sphere(wall, 24))


def max_wall(size, sides):
    """Dickste Wand, die der Regler anbietet (size = Breite x, Tiefe y, Hoehe z)."""
    def along(length, a, b):
        n = (a in sides) + (b in sides)
        return float('inf') if n == 2 else (length - MIN_WALL if n == 1 else length / 2.0)
    lim = min(along(size[2], 'top', 'bottom'), along(size[0], 'left', 'right'), along(size[1], 'front', 'back'))
    if lim == float('inf'):
        lim = min(size) / 2.0
    return max(MIN_WALL, lim)


# ------------------------------------------------------------------ Aushoehlen
def _flat_slab(M, side, wall, grown=None):
    """Platte, die den Koerper an der offenen Seite verlaengert (damit der Hohlraum durch die Seite reicht). Geprueft wird die
    ebene Flaeche am Koerper M selbst; verlaengert wird der schon gewachsene Koerper (so fuellen die Platten zweier
    benachbarter offener Seiten auch ihre gemeinsame Kante - sonst bliebe dort ein duenner Steg stehen)."""
    ax, sg = _AX[side]
    R, back = _to_z(M, ax, sg)
    top = R.bounding_box()[5]
    s1, s2 = R.slice(top - 0.002), R.slice(top - 0.02)
    if grown is not None:
        s1 = _to_z(grown, ax, sg)[0].slice(top - 0.002)
    a1, a2 = float(s1.area()), float(s2.area())
    if a1 < 1e-3 or a1 < 0.5 * a2:
        if side in ('top', 'bottom'):
            raise HollowError('Dieser Körper hat %s keine ebene Fläche, die geöffnet werden kann. Kugeln und freie Formen '
                              'können so nicht ausgehöhlt werden.' % ('oben' if side == 'top' else 'unten'))
        raise HollowError('Dieser Körper hat auf der Seite „%s“ keine ebene Fläche, die geöffnet werden kann.' % SIDE_NAMES[side])
    return back(_extr(s1, top - 0.002, top + wall + 1.0))


def hollow(M, wall, sides=('top',), edges='round', stack=None):
    """Koerper M aushoehlen. sides = offene Seiten (leer = rundum geschlossen, Hohlraum innen), edges = 'round' | 'sharp',
    stack = Hoehe des Stapel-Kragens oder None. -> ausgehoehlter Koerper (oder HollowError)."""
    wall = float(wall)
    sides = [s for s in SIDES if s in sides]
    if wall < MIN_WALL - 1e-9:
        raise HollowError('Die Wand muss mindestens %.1f mm dick sein.' % MIN_WALL)
    if stack is not None and sides != ['top']:
        raise HollowError('Stapeln geht nur bei einem Körper, der nur oben offen ausgehöhlt ist.')
    grown = M
    for s in sides:
        grown = grown + _flat_slab(M, s, wall, grown)
    cav = _shrunk(grown, wall, edges)
    if cav.is_empty() or cav.volume() <= 1e-6:
        raise HollowError('Die Wände können für diesen Körper nicht so dick sein. Bitte eine dünnere Wandstärke wählen.')
    out = M - cav
    v0, v1 = float(M.volume()), float(out.volume())
    if out.is_empty() or v1 <= 1e-6 or v1 >= v0 - 1e-6:
        raise HollowError('Der Körper konnte nicht ausgehöhlt werden. Bitte eine andere Wandstärke oder Öffnung wählen.')
    if sides and len(out.decompose()) > len(M.decompose()):
        # der Hohlraum ist innen geblieben: die Seite hat keine ebene Flaeche, durch die er hinausreicht
        raise HollowError('Dieser Körper hat auf der Seite „%s“ keine ebene Fläche, die geöffnet werden kann.'
                          % ', '.join(SIDE_NAMES[s] for s in sides))
    if stack is not None:
        out = _stack(out, float(stack), wall)
    return out


def _stack(M, height, wall):
    """Kragen rund um den oberen Rand (aeussere Wandhaelfte) und passende Nut unter der Wand."""
    height = min(STACK_MAX_H, max(STACK_MIN_H, height))
    if wall < STACK_MIN_WALL - 1e-9:
        raise HollowError('Die Wand ist zu dünn zum Stapeln: mindestens %.1f mm.' % STACK_MIN_WALL)
    b = M.bounding_box()
    bot, top = b[2], b[5]
    tot = top - bot
    if tot < 2 * height + STACK_EXTRA + wall + 1.0:
        raise HollowError('Der Körper ist zu niedrig für Kragen und Nut. Wähle einen niedrigeren Kragen oder schalte das Stapeln aus.')
    d = min(0.3, tot * 0.02)
    outer, holes = _parts(M.slice(top - d))
    if outer.is_empty() or holes.is_empty():
        raise HollowError('Stapeln geht nur bei einem Körper, der nur oben offen ausgehöhlt ist.')
    foot = _parts(M.slice(bot + d))[0]
    if abs(float(foot.area()) - float(outer.area())) > 0.01 * float(outer.area()):
        raise HollowError('Die Wände stehen nicht gerade: unten ist der Körper nicht so breit wie oben, eine Box würde '
                          'nicht auf die nächste passen. Schalte das Stapeln aus.')
    cin, gin = wall / 2.0 - STACK_PLAY / 2.0, wall / 2.0 + STACK_PLAY / 2.0
    collar = _extr(outer - outer.offset(-cin, mf.JoinType.Round, 2.0, SEG), top - 0.5, top + height)
    groove = _extr(outer.offset(1.0, mf.JoinType.Round, 2.0, SEG) - outer.offset(-gin, mf.JoinType.Round, 2.0, SEG),
                   bot - 1.0, bot + height + STACK_EXTRA)
    out = (M + collar) - groove
    if out.is_empty() or len(out.decompose()) != 1:
        raise HollowError('Kragen und Nut ließen sich an diesem Körper nicht bauen. Schalte das Stapeln aus oder wähle eine andere Wand.')
    return out


# ------------------------------------------------------------------ Aushoehlung als Merkmal (params['shell'])
_BCACHE = npmesh.Vorrat()
LAST = {}


def norm_shell(v):
    """(Wand, offene Seiten, Kanten, Kragenhoehe oder 0) hashbar und gueltig - oder None. Seiten im System des Objekts."""
    try:
        wall = float(v[0])
        sides = tuple(s for s in SIDES if s in tuple(v[1]))
        edges = v[2] if v[2] in ('round', 'sharp') else 'round'
        stack = float(v[3]) if len(v) > 3 and v[3] else 0.0
    except (TypeError, ValueError, IndexError):
        return None
    if wall < MIN_WALL - 1e-9:
        return None
    return (round(wall, 4), sides, edges, round(stack, 4))


def base_polys(o, base, strict=False):
    """Einheits-Netz des Objekts mit Aushoehlung (gecacht je Grundnetz, Groesse und Einstellungen). Geht es nicht (z. B. Wand nach
    dem Verkleinern zu dick): None - der Koerper bleibt dann voll; mit strict die Meldung als HollowError."""
    from . import npmesh, roundfeat
    s = o.params.get('shell')
    if not s or mf is None:
        return None
    key = (tuple(round(float(v), 6) for v in o.size), s)
    c = _BCACHE.get(id(base))
    if c is not None and c[0] == key and c[1] is base:
        if strict and c[3]:
            raise HollowError(c[3])
        return c[2]
    m, msg = None, ''
    try:
        size = np.asarray([float(v) for v in o.size], dtype=np.float64)
        if roundfeat.PREVIEW and not strict and len(npmesh.tri_array(base)) > 2500:
            return None                                  # beim Ziehen an Griffen: grosse freie Formen erst beim Loslassen
        cols = npmesh.tri_colors(base)
        col = None
        if cols:
            cs_ = [x for x in cols if x is not None]
            col = max(set(cs_), key=cs_.count) if cs_ else None
        M = _gemerkt('grund', tuple(size), base, lambda: _netz(np.asarray(npmesh.tri_array(base), dtype=np.float64).reshape(-1, 3, 3) * size))
        if M is None:
            raise HollowError(OFFEN)
        Rm = hollow(M, s[0], s[1], s[2], s[3] or None)
        U = (arrays_of(Rm) / size).astype(np.float32)
        m = npmesh.LazyBase(U, [col] * len(U) if col is not None else None)
    except HollowError as ex:
        msg = str(ex)
    except Exception as ex:   # noqa - lieber voll zeigen als abstuerzen
        msg = 'Der K\u00f6rper konnte nicht ausgeh\u00f6hlt werden (%s).' % repr(ex)[:120]
    LAST['error'] = msg
    _BCACHE.merken(id(base), (key, base, m, msg), m if m is not None else base)
    if strict and msg:
        raise HollowError(msg)
    return m


def _map_sides(o, sides, to_world):
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    fl = np.asarray([float(f) for f in o.flip], dtype=np.float64)
    out = []
    for s in sides:
        ax, sg = _AX[s]
        d = np.zeros(3)
        d[ax] = sg
        v = (R @ (d * fl)) if to_world else ((R.T @ d) * fl)
        k = int(np.argmax(np.abs(v)))
        if abs(v[k]) < 0.9999:
            return None
        out.append(next(n for n, (a, g) in _AX.items() if a == k and g == (1 if v[k] > 0 else -1)))
    return tuple(s for s in SIDES if s in out)


def local_sides(o, sides):
    """Seiten in der Welt (oben = +z ...) -> Seiten im System des Objekts; None, wenn das Objekt schraeg gedreht ist."""
    return _map_sides(o, sides, False)


def world_sides(o, sides):
    """Umkehrung von local_sides (fuer die Anzeige im Fenster); None bei schraeger Drehung."""
    r = _map_sides(o, sides, True)
    return None if r is None else list(r)


# ------------------------------------------------------------------ Deckel
def hollow_norm(s):
    """Einstellungen "Aushoehlen" pruefen und ergaenzen (seit 0.133.0 auch fuer Profile) -> neues dict"""
    s = s or {}
    try:
        wall = float(s.get('wall', 2.0))
    except (TypeError, ValueError):
        wall = 2.0
    try:
        stack_h = float(s.get('stack_h', STACK_H))
    except (TypeError, ValueError):
        stack_h = STACK_H
    sides = s.get('sides', ['top'])
    sides = [x for x in SIDES if x in (sides if isinstance(sides, (list, tuple)) else [])]
    return dict(wall=max(MIN_WALL, wall), sides=sides, edges=s.get('edges') if s.get('edges') in ('round', 'sharp') else 'round',
                stack=bool(s.get('stack', False)), stack_h=stack_h)


def hollow_defaults():
    return hollow_norm({})


def lid_norm(opts):
    """Einstellungen vervollstaendigen und in ihre Grenzen bringen."""
    d = dict(LID_DEFAULTS)
    d.update({k: v for k, v in (opts or {}).items() if k in LID_DEFAULTS})
    if d['type'] not in LID_TYPES:
        d['type'] = 'plug'
    if d['handle'] not in ('none', 'tab', 'notch'):
        d['handle'] = 'none'
    for k, allowed in LID_CHOICES.items():
        if d[k] not in allowed:
            d[k] = LID_DEFAULTS[k]
    for k, (lo, hi) in LID_LIMITS.items():
        try:
            d[k] = min(hi, max(lo, float(d[k])))
        except (TypeError, ValueError):
            d[k] = LID_DEFAULTS[k]
    for k in LID_BOOLS:
        d[k] = bool(d[k])
    d['lugs'], d['latches'] = int(round(d['lugs'])), int(round(d['latches']))
    return d


def lid_clean(opts):
    """Wie lid_norm, aber Einstellungen, die es fuer die gewaehlte Art nicht gibt (das Fenster zeigt sie dann nicht), sind aus:
    so stoert ein Haken aus einer anderen Deckel-Art nicht."""
    o = lid_norm(opts)
    typ = o['type']
    if typ in ('screw', 'screwin', 'bayonet'):
        o.update(magnets=False, bumps=False, handle='none', hinge=False, latches=0)
    if typ == 'slide':
        o.update(magnets=False, hinge=False, latches=0, handle='notch' if o['handle'] == 'notch' else 'none')
    if typ not in ('screw', 'bayonet'):
        o.update(tether=False, flip=False)
    if typ not in ('plug', 'flat'):
        o.update(hinge=False, latches=0)
    if typ == 'flat':
        o['bumps'] = False
    if o['hinge'] and o['hinge_style'] == 'pivot':
        o.update(bumps=False, handle='none', latches=0, magnets=False)
    if o['hinge'] and o['hinge_style'] == 'flush':
        o['magnets'] = False
    if typ in ('cap', 'both') and o['handle'] == 'notch':
        o['handle'] = 'none'
    if o['latches']:
        o['handle'] = 'none'
    return o


def thread_depth(pitch):
    """Gewindetiefe: Flanken 45 Grad (druckt ohne Stuetzen), hoechstens THREAD_MAX_DEPTH."""
    return min(THREAD_MAX_DEPTH, pitch / 2.0)


def _thread(r_root, depth, pitch, z_lo, z_hi, cx, cy, flank=45.0, crest=0.0, zref=None):
    """Gewindekoerper (Kern r_root, Grat bis r_root + depth, rechtsgaengig) zwischen z_lo und z_hi um (cx, cy).
    Querschnitt = Scheibe, deren Radius ueber den Umfang einmal an- und absteigt; verdreht hochgezogen wird daraus die Wendel.
    flank = Winkel jeder Flanke gegen die Ebene quer zur Achse (45: eigenes Gewinde), crest = Breite des Grats entlang der Achse.
    zref: Hoehe, auf die sich die Lage der Wendel bezieht - zwei Gewinde mit gleichem zref greifen ineinander."""
    n = 144
    t = np.arange(n) / float(n)
    fr = max(1e-3, depth * math.tan(math.radians(flank)) / pitch)      # Anteil des Umfangs je Flanke
    cr = max(0.0, crest / pitch)
    if 2 * fr + cr > 0.98:
        k = 0.98 / (2 * fr + cr)
        fr, cr = fr * k, cr * k
    u = np.minimum(t, 1.0 - t)                           # 0 .. 0.5, Mitte = Grat
    r = r_root + depth * np.clip((u - (0.5 - cr / 2.0 - fr)) / fr, 0.0, 1.0)
    ang = 2 * math.pi * t
    cs = mf.CrossSection([np.stack([r * np.cos(ang), r * np.sin(ang)], 1)])
    h = z_hi - z_lo
    turns = h / pitch
    m = mf.Manifold.extrude(cs, h, max(8, int(math.ceil(turns * 48))), 360.0 * turns)
    if zref is not None:
        m = m.rotate((0.0, 0.0, (360.0 * (z_lo - zref) / pitch) % 360.0))
    return m.translate((cx, cy, z_lo))


def _circle_of(cs):
    """Ist der Querschnitt ein Kreis? -> (cx, cy, r) oder None."""
    if cs.is_empty():
        return None
    x0, y0, x1, y1 = cs.bounds()
    r = (x1 - x0 + y1 - y0) / 4.0
    if r <= 0 or abs((x1 - x0) - (y1 - y0)) > 0.02 * r + 0.02:
        return None
    if abs(float(cs.area()) - math.pi * r * r) > 0.02 * math.pi * r * r:
        return None
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0, r


def _rect_of(cs):
    """Ist der Querschnitt ein Rechteck (Kiste von oben)? -> (x0, y0, x1, y1) oder None"""
    if cs.is_empty():
        return None
    b = cs.bounds()
    full = (b[2] - b[0]) * (b[3] - b[1])
    return b if full > 0 and float(cs.area()) > 0.985 * full else None


def _box(x0, y0, z0, x1, y1, z1):
    return mf.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def _cyl_x(x0, x1, y, z, r, seg=48):
    """Zylinder entlang x."""
    return mf.Manifold.cylinder(x1 - x0, r, r, seg).rotate((0.0, 90.0, 0.0)).translate((x0, y, z))


def _wedge(profile, a0, a1, cx, cy):
    """Profil (Radius, Hoehe) um die Achse durch (cx, cy) gedreht, nur zwischen den Winkeln a0 und a1 (Grad)."""
    P = np.asarray(profile, dtype=np.float64)
    if float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) < 0:
        P = P[::-1]
    cs = mf.CrossSection([P])
    return mf.Manifold.revolve(cs, 144, a1 - a0).rotate((0.0, 0.0, a0)).translate((cx, cy, 0.0))


def _rev(profile, cx, cy):
    """Profil (Radius, Hoehe) ganz um die Achse durch (cx, cy) gedreht."""
    P = np.asarray(profile, dtype=np.float64)
    if float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) < 0:
        P = P[::-1]
    return mf.Manifold.revolve(mf.CrossSection([P]), 144).translate((cx, cy, 0.0))


def _prism_x(yz, x0, x1):
    """Vieleck in (y, z) entlang x von x0 bis x1 gezogen."""
    P = np.asarray(yz, dtype=np.float64)
    if float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) < 0:
        P = P[::-1]                                              # gegen den Uhrzeigersinn, sonst waere der Koerper leer
    cs = mf.CrossSection([P])
    return mf.Manifold.extrude(cs, x1 - x0).transform(np.array([[0.0, 0, 1, x0], [1.0, 0, 0, 0], [0, 1.0, 0, 0]]))


def _disc(cx, cy, r):
    return mf.CrossSection.circle(r, SEG).translate((cx, cy))


def _reach(cs, cx, cy, dx, dy):
    """Wie weit reicht der Querschnitt von (cx, cy) aus in Richtung (dx, dy)? (schmaler Streifen) -> Weg oder None"""
    x0, y0, x1, y1 = cs.bounds()
    far = (x1 - x0) + (y1 - y0) + 10.0
    w = 0.25
    if dx:
        strip = mf.CrossSection.square((far, 2 * w)).translate((cx if dx > 0 else cx - far, cy - w))
    else:
        strip = mf.CrossSection.square((2 * w, far)).translate((cx - w, cy if dy > 0 else cy - far))
    hit = cs ^ strip
    if hit.is_empty():
        return None
    b = hit.bounds()
    return (b[2] - cx) if dx > 0 else (cx - b[0]) if dx < 0 else (b[3] - cy) if dy > 0 else (cy - b[1])


def lid_turn(o):
    """Drehung um z (Grad), die die gewaehlte Seite dorthin bringt, wo gerechnet wird: das Scharnier nach hinten (+y),
    die Einschubseite nach vorn (-y)."""
    if o['type'] == 'slide':
        return {'front': 0.0, 'right': -90.0, 'back': 180.0, 'left': 90.0}[o['slide_side']]
    if o['hinge'] and o['type'] in ('plug', 'flat'):
        return {'back': 0.0, 'right': 90.0, 'front': 180.0, 'left': -90.0}[o['hinge_side']]
    return 0.0


def lid(M, opts):
    """Deckel fuer den Koerper M. -> dict(lid=Netz (umgedreht, neben dem Koerper auf dessen Boden), body=geaenderter
    Koerper oder None, notes=[Hinweise], closed=Deckel in Schliesslage, extra=[(Name, Netz zum Drucken)],
    extra_closed=[(Name, Netz an seinem Platz)]) - oder HollowError."""
    o = lid_norm(opts)
    turn = lid_turn(o)
    b0 = M.bounding_box()
    c = ((b0[0] + b0[3]) / 2.0, (b0[1] + b0[4]) / 2.0)

    def spin(X, ang):
        return X.translate((-c[0], -c[1], 0.0)).rotate((0.0, 0.0, ang)).translate((c[0], c[1], 0.0)) if ang else X

    r = _lid_core(spin(M, turn), o)
    o, bot = r['opts'], r['bot']
    closed = spin(r['closed'], -turn)
    body = spin(r['body'], -turn) if r['body'] is not None else None
    if o.get('hinge_axis') is not None:                          # Achse des Scharniers in der Welt: (Punkt, Richtung)
        ya, za = o['hinge_axis']
        a = math.radians(-turn)
        px, py = c[0], ya
        dx, dy = px - c[0], py - c[1]
        o['hinge_line'] = ((c[0] + dx * math.cos(a) - dy * math.sin(a), c[1] + dx * math.sin(a) + dy * math.cos(a), za),
                           (math.cos(a), math.sin(a), 0.0))
    # umdrehen (halbe Drehung um x: nichts gespiegelt), neben den Koerper auf dessen Boden legen
    L = closed.transform(np.array([[1.0, 0, 0, 0], [0, -1.0, 0, 0], [0, 0, -1.0, 0]]))
    lb = L.bounding_box()
    bb = (body if body is not None else M).bounding_box()
    L = L.translate((bb[3] + LID_SIDE_GAP - lb[0], (bb[1] + bb[4]) / 2.0 - (lb[1] + lb[4]) / 2.0, bot - lb[2]))
    # Zubehoer (Clips, Halteband): so gedreht, wie es gedruckt wird, in einer Reihe hinter dem Deckel
    placed, xoff = [], L.bounding_box()[0]
    yrow = L.bounding_box()[4] + LID_SIDE_GAP
    for name, _m, f in r['extra']:
        fb = f.bounding_box()
        placed.append((name, f.translate((xoff - fb[0], yrow - fb[1], bot - fb[2]))))
        xoff += (fb[3] - fb[0]) + 4.0
    return dict(lid=L, body=body, notes=r['notes'], opts=o, closed=closed, extra=placed,
                extra_closed=[(n, spin(m, -turn)) for n, m, _f in r['extra']])


def _lid_core(M, o):
    """Rechnung im eigenen Rahmen: Scharnier hinten (+y), Einschub / Griff / Verschluesse vorn (-y)."""
    o = dict(o)
    typ, th, gap, depth, wall = o['type'], o['thickness'], o['gap'], o['depth'], o['wall']
    notes = []
    b = M.bounding_box()
    bot, top = b[2], b[5]
    height = top - bot
    rim = top - min(0.3, height * 0.02)
    outer, holes = _parts(M.slice(rim))
    if outer.is_empty():
        raise HollowError('Der Deckel wäre leer.')
    std = THREAD_STDS.get(o['thread_std']) if typ == 'screw' else None
    if typ != 'flat' and holes.is_empty() and std is None:
        raise HollowError('Der Körper hat oben keine Öffnung. Höhle ihn zuerst mit offener Oberseite aus, oder nimm einen flachen Deckel.')
    screw = typ in ('screw', 'screwin')
    own = typ in ('screw', 'screwin', 'bayonet', 'slide')        # halten von selbst
    hinge = o['hinge'] and not own
    style = o['hinge_style'] if hinge else None
    pivot = style == 'pivot'
    if typ == 'slide':
        if o['magnets'] or o['hinge'] or o['latches'] or o['handle'] == 'tab':
            raise HollowError('Ein Schiebedeckel hält in seinen Nuten: Magnete, Scharnier, Verschlüsse und Grifflasche gehen damit nicht '
                              '(Rastnoppe und Griffrillen schon).')
    elif own and (o['magnets'] or o['bumps'] or o['handle'] != 'none' or o['hinge'] or o['latches']):
        raise HollowError(('Ein Bajonettdeckel hält mit seinen Nocken' if typ == 'bayonet' else 'Ein Schraubdeckel hält mit seinem Gewinde')
                          + ': Magnete, Scharnier, Verschlüsse, Rastnoppen und Griff gehen damit nicht.')
    if (o['tether'] or o['flip']) and typ not in ('screw', 'bayonet'):
        raise HollowError('Halteband und Klappverschluss gibt es für den aufgeschraubten Deckel und den Bajonettdeckel.')
    if o['hinge'] and typ not in ('plug', 'flat'):
        raise HollowError('Ein Scharnier geht nur mit eingestecktem oder flachem Deckel: ein Rand außen herum würde beim Aufklappen an die Rückwand stoßen.')
    if o['latches'] and typ not in ('plug', 'flat'):
        raise HollowError('Verschlüsse gehen an einen Deckel „Eingesteckt“ oder „Flach“, der auf dem Rand liegt.')
    if o['latches'] and pivot:
        raise HollowError('Verschlüsse gehen an einen Deckel, der auf dem Rand liegt, nicht an einen Deckel mit Drehzapfen.')
    if o['latches'] and o['handle'] != 'none':
        raise HollowError('Verschlüsse sitzen dort, wo der Griff wäre: wähle Verschlüsse oder einen Griff.')
    if pivot and (o['bumps'] or o['handle'] != 'none'):
        raise HollowError('Ein Deckel mit Drehzapfen liegt in der Öffnung: Rastnoppen und Griff gehen damit nicht.')
    if style in ('flush', 'pivot') and o['magnets']:
        raise HollowError('Magnete gehen nur mit dem Scharnier außen: ein bündiges Scharnier oder ein Drehdeckel sitzt dort, wo ihre Taschen wären.')
    if o['bumps'] and typ == 'flat':
        raise HollowError('Rastnoppen brauchen eine Lippe oder einen Rand: nimm einen eingesteckten, übergestülpten oder beidseitigen Deckel.')
    if o['handle'] == 'notch' and typ in ('cap', 'both'):
        raise HollowError('Eine Griffmulde sitzt unter der Deckelkante - bei einem Rand außen herum wäre sie verdeckt. Nimm die Grifflasche.')
    if not own and typ != 'flat' and not pivot and depth > height - 0.2:
        raise HollowError('Lippe oder Rand reichen tiefer, als der Körper hoch ist. Mach sie kürzer.')
    J = mf.JoinType.Round
    if typ in ('plug', 'cap', 'both') and not pivot:
        # Lippe und Rand muessen ueber ihre ganze Tiefe passen: engste Oeffnung, breitester Umriss (z. B. Stapel-Kragen)
        for z in (top - depth * 0.5, top - depth + 0.05):
            o2, h2 = _parts(M.slice(z))
            holes = holes ^ h2
            outer = outer + o2
        if typ != 'cap' and (holes.is_empty() or holes.area() < MIN_OPENING):
            raise HollowError('Lippe oder Rand reichen tiefer als die Öffnung. Mach sie kürzer.')
    body = M
    changed = False
    parts, cuts, late = [], [], []
    extra = []                                                   # (Name, Netz an seinem Platz, Netz zum Drucken gedreht)
    hb = holes.bounds() if not holes.is_empty() else None
    ob = outer.bounds()
    # ---------------- Scharnier: Lage und Knoechel (gebaut wird weiter unten; Platte und Lippe richten sich danach)
    HP = None
    if hinge:
        ro = _rect_of(outer)
        if ro is None:
            raise HollowError('An der Scharnierseite ist kein Platz für drei Knöchel: sie ist zu kurz oder zu stark gekrümmt '
                              '(das Scharnier braucht eine gerade Seite).')
        pin = o['hinge_pin']
        rk = pin / 2.0 + HINGE_PLAY + HINGE_WALL
        back, Lx = ro[3], ro[2] - ro[0]
        if pivot:
            rh = _rect_of(holes) if hb is not None else None
            if rh is None or rh[0] - ro[0] < PIVOT_MIN_WALL - 1e-9 or ro[2] - rh[2] < PIVOT_MIN_WALL - 1e-9:
                raise HollowError('Ein Drehdeckel braucht an den Enden der Scharnierseite gerade Seitenwände, mindestens 0.8 mm dick, für seine Stifte.')
            ya, za = rh[3] - HINGE_GAP - rk, top - rk
            x0, x1 = rh[0] + HINGE_GAP, rh[2] - HINGE_GAP
            if x1 - x0 < 4 * rk or (rh[3] - rh[1]) < 4 * rk + 4.0:
                raise HollowError('Die Öffnung ist für einen Drehdeckel zu klein. Nimm einen dünneren Stift oder das Scharnier außen.')
            if za - rk < bot + 0.4 + PIVOT_LEDGE + 0.6 or top - th - PIVOT_LEDGE - 0.6 < bot + 0.4:
                raise HollowError('Der Körper ist für das Scharnier zu niedrig. Nimm einen dünneren Stift oder einen höheren Körper.')
            HP = dict(style=style, ya=ya, za=za, rk=rk, pin=pin, ro=ro, rh=rh, x0=x0, x1=x1)
        else:
            flush = style == 'flush'
            ya = back - rk if flush else back + HINGE_GAP + rk
            za = top + min(0.0, th - rk)                         # Knoechel schliessen oben mit der Platte ab (Deckel druckt flach)
            marg = 0.0 if flush else 0.5
            if height < 3.5 * rk + 2.0:
                raise HollowError('Der Körper ist für das Scharnier zu niedrig: unter den Knöcheln braucht es Platz für ihre Schräge. '
                                  'Nimm einen dünneren Stift oder einen höheren Körper.')
            n = int(round(Lx / 12.0))
            n = max(3, min(15, n + (1 - n % 2)))
            kw = (Lx - 2 * marg - (n - 1) * HINGE_GAP) / n
            while kw < HINGE_MIN_W and n > 3:
                n -= 2
                kw = (Lx - 2 * marg - (n - 1) * HINGE_GAP) / n
            if kw < HINGE_MIN_W:
                raise HollowError('An der Scharnierseite ist kein Platz für drei Knöchel: sie ist zu kurz.')
            segs = [(ro[0] + marg + i * (kw + HINGE_GAP), ro[0] + marg + i * (kw + HINGE_GAP) + kw) for i in range(n)]
            HP = dict(style=style, ya=ya, za=za, rk=rk, pin=pin, ro=ro, segs=segs, back=back, yedge=ya - rk - HINGE_GAP,
                      yin=hb[3] if hb is not None else back - 2 * rk)
    # ---------------- Magnete: Taschen in den Ecken von Koerper und Deckel, Pfeiler in den Ecken des Hohlraums
    posts = None
    if o['magnets']:
        if hb is None:
            raise HollowError('Magnete brauchen einen oben offenen Körper mit Ecken.')
        rp = o['magnet_d'] / 2.0 + o['magnet_gap']
        need = o['magnet_h'] + MAGNET_EXTRA + MAGNET_SKIN
        if th < need - 1e-9:
            th = round(need + 0.049, 1)
            notes.append('Deckeldicke auf %.1f mm erhöht, damit die Magnete Platz haben.' % th)
        if height < o['magnet_h'] + MAGNET_EXTRA + 1.0:
            raise HollowError('Der Körper ist für diese Magnete zu niedrig.')
        cen = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                px = (hb[0] if sx < 0 else hb[2]) - sx * rp
                py = (hb[1] if sy < 0 else hb[3]) - sy * rp
                cen.append((px, py))
        if (hb[2] - hb[0]) < 4 * rp + 2.0 or (hb[3] - hb[1]) < 4 * rp + 2.0:
            raise HollowError('In den Ecken des Körpers ist kein Platz für vier Magnete dieser Größe. Nimm kleinere Magnete oder einen größeren Körper.')
        probe = mf.CrossSection.batch_boolean([_disc(px, py, rp * 0.5) for px, py in cen], mf.OpType.Add)
        if float((probe - holes).area()) > 0.05 * float(probe.area()):
            raise HollowError('Magnete in den Ecken brauchen einen Körper mit Ecken (eine Kiste). Bei einem runden Körper ist dort kein Platz.')
        posts = mf.CrossSection.batch_boolean([_disc(px, py, rp + MAGNET_WALL) for px, py in cen], mf.OpType.Add)
        pockets = mf.CrossSection.batch_boolean([_disc(px, py, rp) for px, py in cen], mf.OpType.Add)
        pd = o['magnet_h'] + MAGNET_EXTRA
        # Pfeiler vom Boden bis zum Rand (drucken ohne Stuetzen), nur im Hohlraum; dann die Taschen von oben hinein
        body = body + (_extr(posts, bot + 0.01, top) ^ _extr(outer, bot, top))
        body = body - _extr(pockets, top - pd, top + 1.0)
        cuts.append(_extr(pockets, top - 1.0, top + pd))
        changed = True
    # ---------------- Platte
    cap_only = False
    if typ in ('cap', 'both') or (typ == 'screw' and std is None):
        grow = gap + wall + (thread_depth(o['pitch']) if typ == 'screw' else 0.0)
        plate = outer.offset(grow, J, 2.0, SEG)
    else:
        plate = outer
    if HP is not None and HP['style'] == 'flush':                # die Platte endet vor den Knoecheln in der Wand
        far = (ob[2] - ob[0]) + 20.0
        plate = plate - mf.CrossSection.square((far, far)).translate((ob[0] - 10.0, HP['yedge']))
    if o['handle'] == 'tab':
        pb = plate.bounds()
        w = min(TAB_W, 0.6 * (pb[2] - pb[0]))
        if w < 8.0:
            raise HollowError('Die Seite für den Griff ist zu kurz: eine Grifflasche braucht 16 mm.')
        r = min(TAB_R, w / 4.0)
        inn = min(4.0, 0.25 * (pb[3] - pb[1]))
        tab = mf.CrossSection.square((w - 2 * r, TAB_REACH + inn - 2 * r)).offset(r, J, 2.0, 48)
        tb = tab.bounds()
        plate = plate + tab.translate(((pb[0] + pb[2]) / 2.0 - (tb[0] + tb[2]) / 2.0, pb[1] - TAB_REACH - tb[1]))
    if typ not in ('bayonet', 'slide') and std is None and not pivot:
        parts.append(_extr(plate, top, top + th))
    # ---------------- Rand aussen herum
    if typ in ('cap', 'both'):
        ring = outer.offset(gap + wall, J, 2.0, SEG) - outer.offset(gap, J, 2.0, SEG)
        parts.append(_extr(ring, top - depth, top + 0.01))
    # ---------------- Lippe in die Oeffnung
    lip = None
    if typ in ('plug', 'both') and not pivot:
        lip = holes.offset(-gap, J, 2.0, SEG)
        if lip.is_empty() or lip.area() < MIN_OPENING:
            raise HollowError('Die Öffnung ist für eine Lippe mit diesem Spalt zu klein. Nimm einen kleineren Spalt oder einen flachen Deckel.')
        inner = holes.offset(-(gap + wall), J, 2.0, SEG)
        ring = lip - inner if (not inner.is_empty() and inner.area() >= MIN_OPENING) else lip
        if posts is not None:
            ring = ring - posts.offset(gap, J, 2.0, SEG)
        if HP is not None and HP['style'] == 'flush':            # hinten ragen die Knoechel des Koerpers in die Oeffnung
            far = (ob[2] - ob[0]) + 20.0
            ring = ring - mf.CrossSection.square((far, far)).translate((ob[0] - 10.0, HP['yedge']))
        parts.append(_extr(ring, top - depth, top + 0.01))
    # ---------------- Gewinde
    cap_R = cap_from = None                                      # Aussenradius und Unterkante einer runden Kappe
    ccx = ccy = bodyR = None
    if screw and std is None:
        pitch = o['pitch']
        td = thread_depth(pitch)
        tl = pitch * o['turns']
        if gap > td / 2.0 + 1e-9:
            raise HollowError('Der Spalt ist zu groß für dieses Gewinde: höchstens %.2f mm, die halbe Gewindetiefe, sonst halten die Gewinde kaum.' % (td / 2.0))
        if tl > height - 1.0:
            raise HollowError('Der Körper ist zu niedrig für dieses Gewinde, das %.1f mm vom Rand hinunterreicht. Nimm weniger Umdrehungen oder eine kleinere Steigung.' % tl)
        co = _circle_of(outer)
        low = _circle_of(_parts(M.slice(top - tl))[0])
        if co is None or low is None or abs(low[2] - co[2]) > 0.02 * co[2] + 0.05:
            raise HollowError('Ein Schraubdeckel braucht einen runden Körper: von oben gesehen muss er außen ein Kreis sein '
                              '(Zylinder, Rohr, runder Topf), vom Rand hinunter, so weit das Gewinde reicht.')
        cx, cy, R = co
        ch = _circle_of(holes)
        if typ == 'screw':
            if ch is not None and R - ch[2] < SCREW_MIN_WALL - 1e-9:
                raise HollowError('Die Wand des Körpers ist zu dünn für das Gewinde eines Schraubdeckels: sie muss mindestens %.1f mm dick sein.' % SCREW_MIN_WALL)
            # Koerper: Gewindegrate aussen (0.2 mm unter dem Rand beginnend); Deckel: dasselbe Gewinde innen im Rand
            ridge = _thread(R - 0.05, td + 0.05, pitch, top - tl, top - 0.2, cx, cy) - _extr(_disc(cx, cy, R - 0.1), top - tl - 1, top + 1)
            body = body + ridge
            changed = True
            rimring = _extr(_disc(cx, cy, R + gap + td + wall), top - tl, top + 0.01)
            parts.append(rimring - _thread(R + gap, td, pitch, top - tl - 0.01, top + 0.02, cx, cy))
            cap_R, cap_from, ccx, ccy, bodyR = R + gap + td + wall, top - tl, cx, cy, R
        else:
            if ch is None or math.hypot(ch[0] - cx, ch[1] - cy) > 0.05 * R + 0.05:
                raise HollowError('Ein eingeschraubter Deckel braucht einen runden Körper mit runder Öffnung: Außenseite und '
                                  'Öffnung müssen Kreise um dieselbe Mitte sein.')
            Ro = ch[2]
            if R - Ro < td + SCREW_MIN_WALL - 1e-9:
                raise HollowError('Die Wand des Körpers ist zu dünn für dieses Gewinde: sie muss mindestens %.1f mm dick sein.' % (td + SCREW_MIN_WALL))
            lowh = _circle_of(_parts(M.slice(top - tl))[1])
            if lowh is None or abs(lowh[2] - Ro) > 0.02 * Ro + 0.05:
                raise HollowError('Die Öffnung ist nicht tief genug für diesen Zapfen, der %.1f mm vom Rand hinunterreicht. Nimm weniger Umdrehungen oder eine kleinere Steigung.' % tl)
            if Ro - gap < 4.0:
                raise HollowError('Die Öffnung ist zu klein für dieses Gewinde.')
            body = body - (_thread(Ro - 0.05, td + 0.05, pitch, top - tl, top + 0.01, cx, cy) - _extr(_disc(cx, cy, Ro - 0.1), top - tl - 1, top + 1))
            changed = True
            plug = _thread(Ro - gap, td, pitch, top - tl, top + 0.01, cx, cy)
            pw = max(wall, SCREW_MIN_WALL)
            if Ro - gap - pw > 2.0:
                plug = plug - _extr(_disc(cx, cy, Ro - gap - pw), top - tl - 1, top)
            parts.append(plug)
    # ---------------- Norm-Gewinde (Flaschen- und Glashals): die Kappe passt auf einen gekauften Hals; der Koerper
    #                  bekommt das Gewinde nur, wenn er oben so breit ist wie der Hals unter dem Gewinde
    if std is not None:
        name, major, minor, clear, pitch, flank, crest, start, turns, capd = std
        co = _circle_of(outer)
        ch = _circle_of(holes) if hb is not None else None
        tlow = top - start - turns * pitch
        fits = co is not None and (minor - NECK_SMALLER - 1e-6 <= 2 * co[2] <= minor + NECK_LARGER + 1e-6)
        why = None
        if co is None:
            why = 'Dein Körper ist oben nicht rund, also wird nur der Deckel gemacht.'
        elif not fits:
            why = ('Dein Körper ist oben %s mm breit. Ein Hals nach %s braucht unter dem Gewinde %s bis %s mm, also wird nur der Deckel gemacht.'
                   % (_de(2 * co[2]), name, _de(minor - NECK_SMALLER), _de(minor + NECK_LARGER)))
        elif tlow - 0.4 < bot or capd > height - 0.5:
            fits, why = False, 'Dein Körper ist für dieses Gewinde zu niedrig, also wird nur der Deckel gemacht.'
        else:
            low = _circle_of(_parts(M.slice(tlow))[0])
            if low is None or abs(low[2] - co[2]) > 0.02 * co[2] + 0.05:
                fits, why = False, 'Dein Körper ist unter dem Rand nicht gleichmäßig rund, also wird nur der Deckel gemacht.'
            elif ch is not None and co[2] - ch[2] < SCREW_MIN_WALL - 1e-9:
                fits, why = False, 'Die Wand deines Körpers ist für das Gewinde zu dünn, also wird nur der Deckel gemacht.'
        if co is not None:
            cx, cy = co[0], co[1]
        else:
            cx, cy = (ob[0] + ob[2]) / 2.0, (ob[1] + ob[3]) / 2.0
        if fits:
            R = co[2]
            dep = major / 2.0 - R
            ridge = _thread(R - 0.05, dep + 0.05, pitch, tlow, top - start, cx, cy, flank, crest, zref=top) \
                - _extr(_disc(cx, cy, R - 0.1), tlow - 1, top + 1)
            body = body + ridge
            changed = True
            bodyR = R
            notes.append('Dein Körper ist oben %s mm breit und bekommt das Gewinde nach %s auch.' % (_de(2 * R), name))
        else:
            cap_only = True
            notes.append(why)
        cap_R, cap_from, ccx, ccy = major / 2.0 + gap + wall, top - capd, cx, cy
        cdep = (major - clear) / 2.0
        capm = _extr(_disc(cx, cy, cap_R), top - capd, top + th)
        capm = capm - (_thread(clear / 2.0 + gap, cdep, pitch, top - capd - 0.01, top + 0.0, cx, cy, flank, crest + 2 * gap, zref=top)
                       + _extr(_disc(cx, cy, clear / 2.0 + gap), top - capd - 1.0, top))
        parts.append(capm)
        notes.append('%s: %s mm über das Gewinde, %s mm Steigung; die Kappe reicht %s mm hinunter.' % (name, _de(major), _de(pitch), _de(capd)))
    # ---------------- Bajonett: Nocken aussen am Koerper, L-foermige Nuten innen im Rand des Deckels
    if typ == 'bayonet':
        n, bd, p = o['lugs'], o['bdepth'], LUG_P
        co = _circle_of(outer)
        low = _circle_of(_parts(M.slice(top - min(bd, height - 0.5)))[0])
        if co is None or low is None or abs(low[2] - co[2]) > 0.02 * co[2] + 0.05:
            raise HollowError('Ein Bajonettdeckel braucht einen runden Körper: von oben gesehen muss er außen ein Kreis sein '
                              '(Zylinder, Rohr, runder Topf), vom Rand hinunter, so weit der Deckel reicht.')
        cx, cy, R = co
        ch = _circle_of(holes)
        if ch is not None and R - ch[2] < SCREW_MIN_WALL - 1e-9:
            raise HollowError('Die Wand des Körpers ist zu dünn für die Nocken eines Bajonettdeckels: sie muss mindestens %.1f mm dick sein.' % SCREW_MIN_WALL)
        if gap > p / 2.0 + 1e-9:
            raise HollowError('Der Spalt ist zu groß für diese Nocken: höchstens %.2f mm, halb so viel, wie sie herausstehen, sonst hält der Deckel kaum.' % (p / 2.0))
        need = LUG_TOP + LUG_H + BAY_AXIAL + p + gap + BAY_LEDGE
        if bd < need - 1e-9:
            raise HollowError('Der Rand des Deckels ist zu kurz für diese Nocken: er muss mindestens %.1f mm hinunterreichen. Nimm eine größere Randtiefe.' % need)
        if bd > height - 1.0:
            raise HollowError('Der Körper ist zu niedrig für diesen Deckel, der %.1f mm vom Rand hinunterreicht. Nimm eine kleinere Randtiefe.' % bd)
        lw = max(4.0, min(8.0, 0.35 * R))
        al, play, stop = math.degrees(lw / R), math.degrees(0.5 / R), math.degrees(3.0 / R)
        turn = min(90.0, 360.0 / n - 2 * al - 2 * play - stop)
        if turn < 15.0:
            raise HollowError('Diese Nocken passen nicht mit Platz zum Drehen um den Körper. Nimm weniger Nocken.')
        zt = top - LUG_TOP
        zb = zt - LUG_H
        Rs = R + gap + p + gap                                   # Grund der Nuten im Rand
        ri = R + gap - 0.05
        # Rastnase: eine runde Rippe im Rand hinter jeder verriegelten Nocke, die det weit in den Weg der Nocke ragt
        det, rib = o['detent'], None
        if det > 0:
            ro_ = R + p
            mid = ro_ - det + DETENT_R
            behind = math.degrees(math.acos(min(1.0, (ro_ ** 2 + mid ** 2 - (DETENT_R + gap) ** 2) / (2 * ro_ * mid))))
            farr = behind + math.degrees(math.acos(min(1.0, (Rs ** 2 + mid ** 2 - DETENT_R ** 2) / (2 * Rs * mid))))
            if turn < al + farr + 2 * play + 1.0:
                raise HollowError('Zwischen Einstieg und Nocke ist kein Platz für die Rastnase. Nimm weniger Nocken oder stelle die Rastnase auf 0.')
            rib = (mid, behind)
        lugp = [(R - 0.2, zb - p - 0.2), (R + p, zb), (R + p, zt), (R - 0.2, zt)]
        lockp = [(ri, zb - BAY_AXIAL - (Rs - ri)), (Rs, zb - BAY_AXIAL), (Rs, zt + BAY_AXIAL), (ri, zt + BAY_AXIAL)]
        entp = [(ri, top - bd - 1.0), (Rs, top - bd - 1.0), (Rs, zt + BAY_AXIAL), (ri, zt + BAY_AXIAL)]
        Rc = Rs + wall
        cap = _extr(_disc(cx, cy, Rc), top, top + th) + _extr(_disc(cx, cy, Rc) - _disc(cx, cy, R + gap), top - bd, top + 0.01)
        for i in range(n):
            a = i * 360.0 / n
            body = body + (_wedge(lugp, a - al / 2, a + al / 2, cx, cy) - _extr(_disc(cx, cy, R - 0.1), top - bd - 2, top + 1))
            # Deckel sitzt verriegelt: die Nocke am Ende der Quernut; der Einstieg liegt um den Drehwinkel davor
            cap = cap - _wedge(lockp, a - turn - al / 2 - play, a + al / 2 + play, cx, cy)
            cap = cap - _wedge(entp, a - turn - al / 2 - play, a - turn + al / 2 + play, cx, cy)
        if rib is not None:
            mid, behind = rib
            for i in range(n):
                ar = math.radians(i * 360.0 / n - al / 2 - behind)
                rc = mf.Manifold.cylinder(LUG_H + 2 * BAY_AXIAL, DETENT_R, DETENT_R, 48).translate(
                    (cx + mid * math.cos(ar), cy + mid * math.sin(ar), zb - BAY_AXIAL))
                cap = cap + (rc ^ _extr(_disc(cx, cy, Rs + 0.1), zb - BAY_AXIAL - 1, zt + BAY_AXIAL + 1))
            notes.append('Hinter jeder Nocke eine Rastnase (%s mm): der Deckel schnappt beim Zudrehen ein.' % _de(det))
        parts.append(cap)
        changed = True
        notes.append('Deckel aufstecken und %.0f° im Uhrzeigersinn drehen.' % turn)
        o['turn'] = turn
        cap_R, cap_from, ccx, ccy, bodyR = Rc, top - bd, cx, cy, R
    # ---------------- Halteband (Schraub- und Bajonettdeckel): zwei offene Ringe mit Steg; ein Wulst am Koerper unter der
    #                  Kappe und ein Kragen mit Wulst an der Kappe halten die Ringe, die sich frei drehen
    if o['tether']:
        if cap_only or bodyR is None:
            raise HollowError('Ein Halteband braucht einen Körper, der zum Deckel gehört: hier wird nur der Deckel gemacht.')
        play = max(gap, 0.1)
        ci = cap_R + play
        cbo = ci + TETHER_HOLD
        collar_lo = top + th - TETHER_COLLAR
        c_hi = collar_lo - play
        c_lo = c_hi - TETHER_RING_H
        cr_hi = c_lo - play - TETHER_HOLD
        cr_lo = cr_hi - TETHER_FACE
        root = cap_R - 0.2
        cb_bot = cr_lo - (cbo - root)
        if cb_bot < cap_from - 1e-9:
            raise HollowError('Der Rand des Deckels ist zu kurz für das Halteband: er muss mindestens %s mm hinunterreichen '
                              '(mehr Umdrehungen oder eine größere Randtiefe).' % _de(math.ceil((top - cb_bot) * 10 - 1e-6) / 10.0))
        n_hi = cap_from - play
        n_lo = n_hi - TETHER_RING_H
        b_top = n_lo - play
        b_lo = b_top - TETHER_FACE
        ni = bodyR + play
        bo = ni + TETHER_HOLD
        b_bot = b_lo - (bo - (bodyR - 0.2))
        lowc = _circle_of(_parts(M.slice(max(bot + 0.05, b_bot)))[0]) if b_bot > bot + 0.4 else None
        if lowc is None or abs(lowc[2] - bodyR) > 0.02 * bodyR + 0.05:
            raise HollowError('Unter dem Deckel ist am Körper kein Platz für das Halteband: er muss dort noch %.1f mm rund und gleich breit sein.'
                              % (math.ceil((cap_from - b_bot) * 10 - 1e-6) / 10.0 + 0.4))
        parts.append(_extr(_disc(ccx, ccy, cbo) - _disc(ccx, ccy, root), collar_lo, top + th))
        parts.append(_rev([(root, cr_lo - (cbo - root)), (cbo, cr_lo), (cbo, cr_hi), (root, cr_hi + (cbo - root))], ccx, ccy))
        body = body + _rev([(bodyR - 0.2, b_bot), (bo, b_lo), (bo, b_top), (bodyR - 0.2, b_top)], ccx, ccy)
        changed = True
        no, co_ = ni + TETHER_RING_W, ci + TETHER_RING_W
        ringn = _extr(_disc(ccx, ccy, no) - _disc(ccx, ccy, ni), n_lo, n_hi)
        ringc = _extr(_disc(ccx, ccy, co_) - _disc(ccx, ccy, ci), c_lo, c_hi)
        lifted = c_lo + TETHER_STRAP_T / 2.0 + (top - cap_from) + TETHER_LIFT
        strap = math.ceil(math.hypot(co_ - no, lifted - (n_hi - TETHER_STRAP_T / 2.0)) + TETHER_SLACK - 1e-6)
        # zum Drucken: beide Ringe flach nebeneinander, der Steg dazwischen, jeder Ring gegenueber dem Steg offen
        d0 = mf.CrossSection.circle(no, SEG) - mf.CrossSection.circle(ni, SEG) \
            - mf.CrossSection.square((no + 1.0, TETHER_SLOT)).translate((-no - 1.0, -TETHER_SLOT / 2.0))
        xc2 = no + strap + co_
        d1 = (mf.CrossSection.circle(co_, SEG) - mf.CrossSection.circle(ci, SEG)
              - mf.CrossSection.square((co_ + 1.0, TETHER_SLOT)).translate((0.0, -TETHER_SLOT / 2.0))).translate((xc2, 0.0))
        flat = _extr(d0 + d1, 0.0, TETHER_RING_H) + _box(no - 0.3, -TETHER_STRAP_W / 2.0, 0.0, no + strap + 0.3, TETHER_STRAP_W / 2.0, TETHER_STRAP_T)
        extra.append(('Halteband', ringn + ringc, flat))
        o['tether_strap'] = strap
        notes.append('Halteband: zwei offene Ringe mit %d mm Steg, flach gedruckt (am besten PETG oder TPU); ein Ring schnappt unter '
                     'den Kragen der Kappe, der andere über den Wulst am Körper.' % strap)
    # ---------------- Klappverschluss: runde Oeffnung in der Platte, darin eine Klappe an einem duennen Steg (Scharnier)
    if o['flip']:
        need = math.ceil(max(FLIP_HINGE_T + (FLIP_HINGE_L - gap) / 2.0, FLIP_SEAT + gap * math.sqrt(2) + gap + FLIP_SNAP,
                             FLIP_GROOVE + 0.4) * 10 - 1e-6) / 10.0
        if th < need - 1e-9:
            raise HollowError('Die Platte ist für einen Klappverschluss zu dünn: mach den Deckel mindestens %s mm dick.' % _de(need))
        ch = _circle_of(holes) if hb is not None else None
        if ch is not None:
            room = ch[2] - 0.5
        elif cap_only:
            room = cap_R - wall - gap - 2.0
        else:
            raise HollowError('Ein Klappverschluss braucht eine runde Öffnung im Körper.')
        g2 = gap * math.sqrt(2)
        cw = g2 + gap + FLIP_SNAP

        def layout(d):
            rt = d / 2.0 + FLIP_SEAT - gap
            lean = (FLIP_HINGE_L - gap) / 2.0
            back = max(rt + g2 - FLIP_HINGE_L, d / 2.0 + 0.1 - lean - gap, 0.3 * rt)
            half = math.sqrt(max(1e-9, rt * rt - back * back))
            return rt, lean, back, half, max(rt + g2, d / 2.0 + cw, math.hypot(half + gap, back + FLIP_HINGE_L))

        d = o['flip_d']
        rt, lean, back, half, reach = layout(d)
        if reach > room + 1e-9:
            best = None
            s = math.floor(d * 2) / 2.0
            while s >= 4.0:
                if layout(s)[4] <= room + 1e-9:
                    best = s
                    break
                s -= 0.5
            raise HollowError('Die Öffnung des Klappverschlusses ist für diesen Körper zu groß%s.'
                              % ((': höchstens %s mm' % _de(best)) if best else ' - hier passt keiner hinein'))
        zt_, zs = top + th, top + th - FLIP_HINGE_T
        hs = FLIP_SEAT - gap + g2
        hole = _rev([(0.0, top - 1.0), (d / 2.0, top - 1.0), (d / 2.0, zt_ - hs), (d / 2.0 + hs + 1.0, zt_ + 1.0), (0.0, zt_ + 1.0)], ccx, ccy)
        rmax = d / 2.0 - gap + g2 + cw
        dg = math.degrees(gap / (d / 2.0)) + 1.0
        hole = hole + _wedge([(d / 2.0 - 0.1, zt_ - FLIP_SEAT + g2 - gap + 0.1), (rmax, zt_ - FLIP_SEAT - cw), (rmax, top - 1.0), (d / 2.0 - 0.1, top - 1.0)],
                             -90.0 - FLIP_CATCH - dg, -90.0 + FLIP_CATCH + dg, ccx, ccy)
        by = ccy + back
        pocket = _box(ccx - half - gap, by - 0.1, top - 1.0, ccx + half + gap, by + FLIP_HINGE_L, zs) \
            - _prism_x([(by + FLIP_HINGE_L + 0.5, zs + 0.5), (by + FLIP_HINGE_L + 0.5, top - 2.0), (by + FLIP_HINGE_L - lean, top - 2.0),
                        (by + FLIP_HINGE_L - lean, zs - lean), (by + FLIP_HINGE_L, zs)], ccx - half - gap - 1.0, ccx + half + gap + 1.0)
        # ueber dem Steg bleibt nichts von der Platte stehen (der Steg ist die Platte dort)
        slot = _box(ccx - half - gap, by - 0.1, zs - 0.01, ccx + half + gap, by + FLIP_HINGE_L - 0.01, zt_ + 1.0)
        cuts.append(hole + pocket + slot)
        flap = _rev([(0.0, top), (d / 2.0 - gap, top), (d / 2.0 - gap, zt_ - FLIP_SEAT), (rt, zt_), (0.0, zt_)], ccx, ccy)
        flap = flap + _wedge([(d / 2.0 - gap - 0.2, zt_ - FLIP_SEAT), (d / 2.0 - gap + cw, zt_ - FLIP_SEAT - cw), (d / 2.0 - gap + cw, top),
                              (d / 2.0 - gap - 0.2, top)], -90.0 - FLIP_CATCH, -90.0 + FLIP_CATCH, ccx, ccy)
        flap = flap - _box(ccx - rt - 2.0, by, top - 1.0, ccx + rt + 2.0, by + rt + 5.0, zt_ + 1.0)
        flap = flap + _prism_x([(by - 0.05, top), (by + lean, top), (by + lean, zs - lean), (by, zs), (by - 0.05, zs)], ccx - half, ccx + half)
        flap = flap + _box(ccx - half, by - 0.05, zs, ccx + half, by + FLIP_HINGE_L + 0.05, zt_)
        # Rille fuer den Fingernagel quer ueber die Klappe
        yg = ccy - FLIP_GROOVE_AT * rt
        gl = math.sqrt(max(0.0, rt * rt - (FLIP_GROOVE_AT * rt + FLIP_GROOVE) ** 2)) - 0.6
        if gl > 1.0:
            flap = flap - _box(ccx - gl, yg - FLIP_GROOVE, zt_ - FLIP_GROOVE, ccx + gl, yg, zt_ + 1.0)
        late.append(flap)
        o['flip_plan'] = dict(centre=(ccx, ccy), back=by, zs=zs, radius=rt, opening=d)
        notes.append('Klappverschluss: Öffnung %s mm, die Klappe hängt hinten an einem %s mm dünnen Steg; mit dem Fingernagel in der '
                     'Rille anheben. Am besten PETG oder PP (PLA bricht nach wenigen Biegungen).' % (_de(d), _de(FLIP_HINGE_T)))
    # ---------------- Eingeschoben: Platte laeuft in Nuten in drei Waenden, die Vorderwand ist bis unter den Deckel abgesenkt
    if typ == 'slide':
        frame = o['slide_frame']
        room = gap + (o['bump_h'] if o['bumps'] else 0.0)
        if frame > 0 and frame < room + SLIDE_FRAME_KEEP - 1e-9:
            raise HollowError('Der Rahmen ist zu niedrig: über dem Schlitz für den Deckel muss 1 mm der Wand stehen bleiben. '
                              'Nimm mindestens %s mm (oder 0 für keinen Rahmen).' % _de(math.ceil((room + SLIDE_FRAME_KEEP) * 10 - 1e-6) / 10.0))
        ztop = top - frame
        ro, rh = _rect_of(outer), _rect_of(holes)
        lowh = _rect_of(_parts(M.slice(ztop - th - min(1.0, max(0.1, height - frame - th - 0.5))))[1])
        if ro is None or rh is None or lowh is None or max(abs(lowh[i] - rh[i]) for i in range(4)) > 0.05:
            raise HollowError('Ein Schiebedeckel braucht eine Kiste: von oben gesehen müssen die Wände gerade verlaufen und bis unter '
                              'die Nuten senkrecht stehen. Für einen runden Körper nimm einen Schraubdeckel oder einen Bajonettdeckel.')
        thin = min(rh[0] - ro[0], ro[2] - rh[2], ro[3] - rh[3])
        g = min(SLIDE_GROOVE, thin - SLIDE_KEEP)
        if g - gap < SLIDE_MIN_HOLD - 1e-9:
            raise HollowError('Die Wände sind zu dünn für die Nuten: mit diesem Spalt müssen sie mindestens %.1f mm dick sein. '
                              'Nimm einen kleineren Spalt oder dickere Wände.' % (SLIDE_KEEP + SLIDE_MIN_HOLD + gap))
        if th < 1.0 - 1e-9:
            raise HollowError('Der Deckel ist zu dünn für seine Nuten: mach ihn mindestens 1.0 mm dick.')
        if frame + th > height - 1.0:
            raise HollowError('Die Kiste ist für diesen Deckel zu flach. Nimm einen dünneren Deckel oder einen niedrigeren Rahmen.')
        z0 = ztop - th

        def slab(gr, yfront, zlow, zhigh):
            # unten um gr in die Waende, darueber 45 Grad zurueck (haelt den Deckel unten, druckt ohne Stuetzen), dann senkrecht
            b_ = min(gr, th)
            pts = []
            for z, ins in ((zlow, 0.0), (zlow + b_, b_), (zhigh, b_)):
                x0, x1, y1 = rh[0] - gr + ins, rh[2] + gr - ins, rh[3] + gr - ins
                pts += [(x0, yfront, z), (x1, yfront, z), (x1, y1, z), (x0, y1, z)]
            return mf.Manifold.hull_points(np.asarray(pts, dtype=np.float64))

        # ohne Rahmen ist die Vorderwand bis zum Boden der Nuten abgesenkt; mit Rahmen bleibt sie stehen bis auf einen Schlitz
        body = body - slab(g, ro[1] - 5.0, z0 - 0.05, (top + 1.0) if frame <= 0 else (ztop + room))
        parts.append(slab(g - gap, ro[1], z0, ztop))
        xc = (rh[0] + rh[2]) / 2.0
        if o['bumps']:                                           # eine Noppe unter dem Ende des Deckels rastet hinter der Vorderwand ein
            bh = o['bump_h']
            cr = math.sqrt(BUMP_R ** 2 - (BUMP_R - bh) ** 2)
            parts.append(mf.Manifold.sphere(BUMP_R, 32).translate((xc, rh[1] + cr + 0.15, z0 + BUMP_R - bh))
                         ^ _box(xc - 2 * BUMP_R, rh[1], z0 - bh - 1.0, xc + 2 * BUMP_R, rh[1] + 4 * BUMP_R, z0 + 0.01))
            notes.append('Eine Noppe unter dem Ende des Deckels rastet hinter der Wand an der Einschubseite ein.')
        if o['handle'] == 'notch':                               # Griffrillen quer ueber die Oberseite nahe dem Ende
            gd = min(SLIDE_GRIP_D, th / 3.0)
            gw = min(SLIDE_GRIP_W, (rh[2] - rh[0]) - 4.0)
            if gw < 10.0:
                raise HollowError('Der Deckel ist für Griffrillen zu schmal: sie brauchen 14 mm.')
            for i in range(SLIDE_GRIP_N):
                yc = ro[1] + SLIDE_GRIP_START + gd + i * (2 * gd + 1.0)
                cuts.append(_prism_x([(yc - gd - 0.5, ztop + 0.5), (yc + gd + 0.5, ztop + 0.5), (yc, ztop - gd)], xc - gw / 2.0, xc + gw / 2.0))
        changed = True
        notes.append('Der Deckel wird von der Einschubseite eingeschoben%s.' % (', er liegt %s mm unter dem Rand' % _de(frame) if frame > 0 else ''))
    # ---------------- Scharnier: Knoechel abwechselnd an Koerper und Deckel, ein Loch fuer den Stift durch alle
    if HP is not None and HP['style'] == 'pivot':
        ya, za, rk, pin, ro, rh, x0, x1 = (HP[k] for k in ('ya', 'za', 'rk', 'pin', 'ro', 'rh', 'x0', 'x1'))
        far = (ob[2] - ob[0]) + 20.0
        pl = holes.offset(-gap, J, 2.0, SEG) - mf.CrossSection.square((far, far)).translate((ob[0] - 10.0, ya))
        if pl.is_empty():
            raise HollowError('Die Öffnung ist für einen Drehdeckel zu klein.')
        parts.append(_extr(pl, top - th, top))
        parts.append(_cyl_x(x0, x1, ya, za, rk))
        dp = min(PIVOT_PIN_DEPTH, (x1 - x0) / 4.0)
        cuts.append(_cyl_x(x0 - 1.0, x0 + dp, ya, za, pin / 2.0 + HINGE_PLAY) + _cyl_x(x1 - dp, x1 + 1.0, ya, za, pin / 2.0 + HINGE_PLAY))
        body = body - (_cyl_x(ro[0] - 1.0, rh[0] + 0.01, ya, za, pin / 2.0 + HINGE_GRIP) + _cyl_x(rh[2] - 0.01, ro[2] + 1.0, ya, za, pin / 2.0 + HINGE_GRIP))
        # Auflage innen: traegt den Deckel vorn und an den Seiten, unten in 0,2-mm-Stufen zurueckgesetzt (45 Grad, ohne Stuetzen)
        keep = mf.CrossSection.square((far, far)).translate((ob[0] - 10.0, ya - rk - 1.0 - far))
        zl = top - th
        led = []
        for i in range(6):
            wdt = PIVOT_LEDGE * (i + 1) / 6.0
            led.append(_extr((holes - holes.offset(-wdt, J, 2.0, SEG)) ^ keep, zl - 0.6 - PIVOT_LEDGE + 0.2 * i, zl - 0.6 - PIVOT_LEDGE + 0.2 * (i + 1) + 0.001))
        led.append(_extr((holes - holes.offset(-PIVOT_LEDGE, J, 2.0, SEG)) ^ keep, zl - 0.6, zl))
        outerb = _extr(outer, bot, top)
        body = body + (mf.Manifold.batch_boolean(led, mf.OpType.Add) ^ outerb)
        changed = True
        o['hinge_axis'] = (ya, za)
        notes.append('Drehzapfen: je ein Stift %s mm (ein Stück Filament) von außen durch die Seitenwände in die Enden des Deckels schieben; '
                     'der Deckel liegt auf einer Auflage in der Öffnung und öffnet bis etwa 95°.' % _de(pin))
    elif HP is not None:
        ya, za, rk, pin, ro, segs, back = (HP[k] for k in ('ya', 'za', 'rk', 'pin', 'ro', 'segs', 'back'))
        flush = HP['style'] == 'flush'
        G = HINGE_GAP
        kb, kl, kc = [], [], []
        if flush:
            yin, yedge = HP['yin'], HP['yedge']
            ov = yin - (ya - rk)                                 # so weit ragt ein Knoechel ueber die Wand in die Oeffnung
            zlow = za - rk * math.sqrt(2.0) - (yin - ya)
            if ov > 0 and zlow < bot + 0.4:
                raise HollowError('Der Körper ist für das Scharnier zu niedrig: unter den Knöcheln braucht es Platz für ihre Schräge. '
                                  'Nimm einen dünneren Stift oder einen höheren Körper.')
        for i, (x0, x1) in enumerate(segs):
            cyl = _cyl_x(x0, x1, ya, za, rk)
            if not flush:
                if i % 2 == 0:
                    kb.append(mf.Manifold.batch_hull([cyl, _box(x0, back - 0.2, za - 3.5 * rk, x1, back, top - 1.0)]))
                else:
                    kl.append(mf.Manifold.batch_hull([cyl, _box(x0, back, top + 0.05, x1, back + 0.25, top + th)]))
            elif i % 2 == 0:
                kb.append(mf.Manifold.batch_hull([cyl, _box(x0, yin, zlow, x1, yin + 0.3, za)]) if ov > 0 else cyl)
            else:
                kl.append(mf.Manifold.batch_hull([cyl, _box(x0, yedge - 0.3, top, x1, yedge, top + th)]))
                # Platz fuer den Knoechel des Deckels in der Wand: um das Spiel groesser, darueber und dahinter frei
                kc.append(mf.Manifold.batch_hull([_cyl_x(x0 - G, x1 + G, ya, za, rk + G),
                                                  _box(x0 - G, yedge - 0.3 - 1.5 * G, top, x1 + G, yedge, top + th + 1.0)])
                          + _box(x0 - G, ya, za, x1 + G, back + 1.0, top + th + 1.0)
                          + _box(x0 - G, yedge - 0.3, top, x1 + G, back + 1.0, top + th + 1.0))
        if kc:
            body = body - mf.Manifold.batch_boolean(kc, mf.OpType.Add)
        body = (body + mf.Manifold.batch_boolean(kb, mf.OpType.Add)) - _cyl_x(ro[0] - 1, ro[2] + 1, ya, za, pin / 2.0 + HINGE_GRIP)
        parts.extend(kl)
        cuts.append(_cyl_x(ro[0] - 1, ro[2] + 1, ya, za, pin / 2.0 + HINGE_PLAY))
        changed = True
        o['hinge_axis'] = (ya, za)
        notes.append('Scharnier %s: %d Knöchel, Stift %s mm (ein Stück Filament) durch alle Knöchel schieben%s.'
                     % ('bündig in der Wand' if flush else 'außen', len(segs), _de(pin),
                        '; der Deckel öffnet bis etwa 140°' if flush else ''))
    # ---------------- Verschluesse: Stift unter dem Rand, Stift an der Deckelkante, Clip schnappt ueber beide
    if o['latches']:
        ro = _rect_of(outer)
        k = o['latches']
        full = LATCH_W + 2 * LATCH_CHEEK
        if ro is None or (ro[2] - ro[0]) < k * (full + 4.0):
            raise HollowError('Die Seite für die Verschlüsse hat für so viele kein langes genug gerades Stück. Nimm weniger.')
        rr = LATCH_R + LATCH_PLAY + LATCH_WALL                   # Aussenradius der Clip-Augen
        front = ro[1]
        yp = front - (rr + 0.4)
        zb, zl = top - LATCH_DROP, top + th - LATCH_R
        low = zb - LATCH_R - (rr + 0.4) - 1.0
        if low < bot + 0.5:
            raise HollowError('Der Körper ist für die Verschlüsse zu niedrig: der Clip mit seiner Lasche reicht %.1f mm unter den Rand.' % (top - low))
        prof = (mf.CrossSection.circle(rr, 48) - mf.CrossSection.circle(LATCH_R + LATCH_PLAY, 48))
        m = 2 * LATCH_R - 2 * LATCH_GRIP
        eye = prof - mf.CrossSection.square((rr + 1.0, m)).translate((0.0, -m / 2.0))      # Maul zur Wand hin
        clipcs = (eye.translate((yp, zb)) + eye.translate((yp, zl))
                  + mf.CrossSection.square((LATCH_WALL, zl - zb)).translate((yp - rr, zb))
                  + mf.CrossSection.square((3.0, LATCH_WALL)).translate((yp - rr - 2.5, zb - rr)))
        cl_w = LATCH_W - 0.6
        badd, ladd, clips = [], [], []
        for i in range(k):
            xc = ro[0] + (ro[2] - ro[0]) * (i + 1) / (k + 1.0)
            xa, xb = xc - full / 2.0, xc + full / 2.0
            badd.append(_cyl_x(xa, xb, yp, zb, LATCH_R))
            ladd.append(_cyl_x(xa, xb, yp, zl, LATCH_R))
            for x0 in (xa, xb - LATCH_CHEEK):
                badd.append(mf.Manifold.batch_hull([_cyl_x(x0, x0 + LATCH_CHEEK, yp, zb, LATCH_R),
                                                    _box(x0, front, low, x0 + LATCH_CHEEK, front + 0.2, zb + LATCH_R)]))
                ladd.append(mf.Manifold.batch_hull([_cyl_x(x0, x0 + LATCH_CHEEK, yp, zl, LATCH_R),
                                                    _box(x0, front - 0.25, top + 0.05, x0 + LATCH_CHEEK, front, top + th)]))
            # Clip: Profil (y, z) entlang x gezogen - liegt hier an seinem Platz (fuer die Pruefung); gedruckt wird er auf der Seite
            c = mf.Manifold.extrude(clipcs, cl_w).transform(np.array([[0.0, 0, 1, 0], [1.0, 0, 0, 0], [0, 1.0, 0, 0]]))
            clips.append(c.translate((xc - cl_w / 2.0, 0.0, 0.0)))
        flatT = np.array([[0.0, 1, 0, 0], [0, 0, 1.0, 0], [1.0, 0, 0, 0]])                # x (Zugrichtung) nach oben
        mx, my = (ro[0] + ro[2]) / 2.0, (ro[1] + ro[3]) / 2.0
        sides_ = [0.0] + ([180.0] if (o['latch_back'] and not o['hinge']) else [])
        num = 0
        for ang in sides_:
            def tr(X, ang=ang):
                return X.translate((-mx, -my, 0.0)).rotate((0.0, 0.0, ang)).translate((mx, my, 0.0)) if ang else X
            body = body + tr(mf.Manifold.batch_boolean(badd, mf.OpType.Add))
            parts.append(tr(mf.Manifold.batch_boolean(ladd, mf.OpType.Add)))
            for c in clips:
                num += 1
                extra.append(('Verschluss-Clip %d' % num, tr(c), c.transform(flatT)))
        changed = True
        notes.append('%d Verschluss-Clip%s neben dem Deckel und %s auf der Seite gedruckt.' % (num, ' liegt' if num == 1 else 's liegen', 'wird' if num == 1 else 'werden'))
    # ---------------- Rastnoppen (Lippe bzw. Rand) und Mulden im Koerper
    if o['bumps'] and typ != 'slide':
        bh = o['bump_h']
        zc = top - depth / 2.0
        if depth < 2 * BUMP_R + 0.4:
            raise HollowError('Für Rastnoppen ist die Lippe zu kurz: sie muss mindestens %.1f mm tief sein.' % (2 * BUMP_R + 0.4))
        inside = lip is not None                                # Noppen aussen an der Lippe, sonst innen am Rand
        ref = holes if inside else outer
        rb = ref.bounds()
        cx, cy = (rb[0] + rb[2]) / 2.0, (rb[1] + rb[3]) / 2.0
        made = 0
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if o['handle'] == 'notch' and (dx, dy) == (0, -1):
                continue                                        # vorn sitzt die Griffmulde
            if HP is not None and HP['style'] == 'flush' and (dx, dy) == (0, 1):
                continue                                        # hinten sitzt das Scharnier in der Wand
            d = _reach(ref, cx, cy, dx, dy)
            dw = _reach(outer, cx, cy, dx, dy)
            if d is None or dw is None:
                continue
            if inside:
                if dw - d < bh + DIMPLE_PLAY + DIMPLE_SKIN:
                    continue                                    # Wand zu duenn fuer die Mulde
                c = d + bh - BUMP_R                             # Spitze der Noppe bh tief in der Wand
            else:
                dh = _reach(holes, cx, cy, dx, dy) if not holes.is_empty() else None
                if dh is not None and dw - dh < bh + DIMPLE_PLAY + DIMPLE_SKIN:
                    continue
                c = d - bh + BUMP_R
            pos = (cx + dx * c, cy + dy * c, zc)
            bump = mf.Manifold.sphere(BUMP_R, 32).translate(pos)
            if inside:                                          # nur, was aussen an der Lippe sitzt
                inner = holes.offset(-(gap + wall), J, 2.0, SEG)
                if not inner.is_empty():
                    bump = bump - _extr(inner, zc - 2 * BUMP_R, zc + 2 * BUMP_R)
            else:                                               # nur, was innen am Rand sitzt
                bump = bump ^ _extr(plate, zc - 2 * BUMP_R, zc + 2 * BUMP_R)
            parts.append(bump)
            body = body - mf.Manifold.sphere(BUMP_R + DIMPLE_PLAY, 32).translate(pos)
            made += 1
        if not made:
            raise HollowError('Für Rastnoppen ist kein Platz: die Wand des Körpers ist für die Rastmulden zu dünn.')
        changed = True
    # ---------------- Griffmulde in der Vorderwand
    if o['handle'] == 'notch' and typ != 'slide':
        cx = (ob[0] + ob[2]) / 2.0
        cyo = (ob[1] + ob[3]) / 2.0
        d_out = _reach(outer, cx, cyo, 0, -1)
        d_in = _reach(holes, cx, cyo, 0, -1) if not holes.is_empty() else None
        fw = (d_out - d_in) if (d_out is not None and d_in is not None) else 0.0
        if fw < 1.2 or height < 5.8:
            raise HollowError('In der Wand ist kein Platz für eine Griffmulde: sie braucht eine mindestens 1.2 mm dicke Wand und 5.8 mm Höhe unter der Deckelkante.')
        if (ob[2] - ob[0]) < 14.0:
            raise HollowError('Die Seite für den Griff ist zu kurz: eine Griffmulde braucht 14 mm.')
        dep = fw - NOTCH_SKIN
        sc_ = mf.Manifold.sphere(1.0, 48).scale((NOTCH_W / 2.0, dep, NOTCH_R)).translate((cx, cyo - d_out, top))
        body = body - sc_
        changed = True
    L = mf.Manifold.batch_boolean(parts, mf.OpType.Add) if len(parts) > 1 else parts[0]
    for c in cuts:
        L = L - c
    for a in late:
        L = L + a
    if L.is_empty() or L.volume() <= 1e-6:
        raise HollowError('Der Deckel wäre leer.')
    if len(L.decompose()) != 1:
        raise HollowError('Der Deckel ließ sich nicht in einem Stück machen.')
    if changed and (body.is_empty() or len(body.decompose()) != 1):
        raise HollowError('Gewinde, Nocken, Nuten, Mulden oder Taschen ließen sich nicht mit dem Körper verbinden.')
    o['thickness'] = th
    o['cap_only'] = cap_only
    return dict(closed=L, body=body if changed else None, notes=notes, opts=o, bot=bot, extra=extra)
