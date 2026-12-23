# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Hirth-Verzahnung (seit 0.115.0) - Stirnverzahnung zum formschluessigen Verbinden zweier Scheiben (Rechnung ohne Tk).

Vorbild fuer die Einstellungen: layerling (nur Verhalten, kein Code). Die Zaehne laufen zur Achse zusammen: alle Kamm- und
Grundlinien sind Strahlen durch einen Punkt auf der Achse (Hoehe z0), jede Flanke ist eine Ebene durch diesen Punkt - die Zaehne
werden nach aussen hoeher, alle Flanken haben dieselbe Neigung. Das Profil (Hoehe ueber dem Winkel) ist ungerade gewaehlt, deshalb
greift eine Kopie, um 180 Grad um X gedreht, ohne weiteres Verdrehen hinein (alle 360/Zaehne Grad wieder). Symmetrisch oder
Saegezahn (steile Flanke, auf Wunsch etwas geneigt und andersherum). Das Spiel wird als Abstand senkrecht zu den Flanken
eingehalten: jedes Teil liegt um Spiel / (2 cos Flankenneigung) tiefer. Innen eine flache Mitte (auf Grundhoehe), Bohrung mit den
Lochformen der Zahnraeder."""
import math

import numpy as np

from . import gearcalc as gc
from . import hollow as hw
from .gearcalc import MechError, _num
from .i18n import T

mf = hw.mf
PROFILES = (('sym', 'Symmetrisch'), ('saw', 'Sägezahn'))
SEGS = (90, 180, 360, 720)          # Teilung des Umfangs je Feinheit (Flanken werden dazwischen genau auf ihrer Ebene geteilt)


def breaks(d):
    """Knickstrahlen des Profils ueber eine Umdrehung: [(Winkel, z/h-Anteil -1..1)], ungerades Profil (Kopie umgedreht greift)."""
    n = int(d['teeth'])
    p = 2.0 * math.pi / n
    out = []
    if d.get('profile') == 'saw':
        r_o = d['d_out'] / 2.0
        dl = max(1e-3, d['tooth_h'] * math.tan(math.radians(d.get('steep', 0.0))) / r_o)   # Breite der steilen Flanke (Bogen)
        dl = min(dl, 0.45 * p)
        for k in range(n):
            c = k * p
            out += [(c - p / 2.0 + dl / 2.0, -1.0), (c + p / 2.0 - dl / 2.0, 1.0)]
    else:
        for k in range(n):
            c = k * p
            out += [(c - p / 4.0, -1.0), (c + p / 4.0, 1.0)]
    if d.get('reverse') and d.get('profile') == 'saw':
        out = [(a, -z) for a, z in out]
    return out


def _plane_z(apex_z, ra, rb, x, y):
    """Hoehe der Flankenebene durch die Spitze (0, 0, apex_z) und die Strahlen ra, rb (Richtung je Radius 1) bei (x, y)"""
    nrm = np.cross(ra, rb)
    return apex_z - (nrm[0] * x + nrm[1] * y) / nrm[2]


def _disc(d, r_t, r_o, z0, h, seg, z_flat):
    """Ganze Scheibe als EIN geschlossenes Netz (ohne Vereinigen - das hinterliess Splitter auf der Unterseite): unten z = 0,
    innen bis r_t flach auf z_flat, dann eine kleine Stufe, aussen bis r_o die Flanken (Ebenen durch die Spitze)."""
    br = breaks(d)
    br = br + [(br[0][0] + 2.0 * math.pi, br[0][1])]
    k = h / (2.0 * r_o)
    step = 2.0 * math.pi / seg
    pts = []
    for (a0, z_a), (a1, z_b) in zip(br[:-1], br[1:]):
        ra = np.array([math.cos(a0), math.sin(a0), z_a * k])
        rb = np.array([math.cos(a1), math.sin(a1), z_b * k])
        m = max(1, int(math.ceil((a1 - a0) / step)))
        for j in range(m):
            a = a0 + (a1 - a0) * j / m
            if j == 0:
                zi, zo = z0 + z_a * k * r_t, z0 + z_a * k * r_o
            else:
                zi = _plane_z(z0, ra, rb, r_t * math.cos(a), r_t * math.sin(a))
                zo = _plane_z(z0, ra, rb, r_o * math.cos(a), r_o * math.sin(a))
            pts.append((a, zi, zo))
    M = len(pts)
    V = np.zeros((4 * M + 2, 3))
    for j, (a, zi, zo) in enumerate(pts):
        c, s = math.cos(a), math.sin(a)
        V[4 * j] = (r_t * c, r_t * s, zi)                        # Zahn innen
        V[4 * j + 1] = (r_o * c, r_o * s, zo)                    # Zahn aussen
        V[4 * j + 2] = (r_t * c, r_t * s, z_flat)                # flache Mitte, Rand
        V[4 * j + 3] = (r_o * c, r_o * s, 0.0)                   # unten aussen
    ct, cb = 4 * M, 4 * M + 1
    V[ct] = (0.0, 0.0, z_flat)
    V[cb] = (0.0, 0.0, 0.0)
    F = []
    for j in range(M):
        q = (j + 1) % M
        ti, to, fi, bo = 4 * j, 4 * j + 1, 4 * j + 2, 4 * j + 3
        ti2, to2, fi2, bo2 = 4 * q, 4 * q + 1, 4 * q + 2, 4 * q + 3
        F += [(ti, to, to2), (ti, to2, ti2)]                     # Flanken
        F += [(fi2, fi, ti), (fi2, ti, ti2)]                     # Stufe innen (zeigt zur Mitte)
        F += [(ct, fi, fi2)]                                     # flache Mitte
        F += [(bo, bo2, to2), (bo, to2, to)]                     # aussen
        F += [(cb, bo2, bo)]                                     # unten
    mesh = mf.Mesh(vert_properties=np.ascontiguousarray(V, dtype=np.float32), tri_verts=np.ascontiguousarray(F, dtype=np.uint32))
    return mf.Manifold(mesh)


def slope(d):
    """Neigung der (flachen) Flanke gegen die Scheibe am Rand, in Grad"""
    n, r_o, h = int(d['teeth']), d['d_out'] / 2.0, d['tooth_h']
    p = 2.0 * math.pi / n
    if d.get('profile') == 'saw':
        dl = max(1e-3, h * math.tan(math.radians(d.get('steep', 0.0))) / r_o)
        run = r_o * (p - min(dl, 0.45 * p))
    else:
        run = r_o * p / 2.0
    return math.degrees(math.atan2(h, run))


def angle_text(d):
    """Hinweis unter der Zahnhoehe: Flankenwinkel am Rand und wie das Gegenstueck greift"""
    try:
        sl = slope(d)
    except Exception:   # noqa
        return ''
    step = _num(360.0 / max(1, int(d.get('teeth', 1))), 2).rstrip('0').rstrip(',')
    if d.get('profile') == 'saw':
        return T('Flache Flanke %s° zur Fläche am Rand. Eine Kopie, um 180° um X gedreht, greift hinein - alle %s°.') % (_num(sl, 1), step)
    return T('%s° zwischen den Flanken am Rand. Eine Kopie, um 180° um X gedreht, greift hinein - alle %s°.') % (_num(180.0 - 2.0 * sl, 1), step)


def hirth(d):
    """-> dict(parts, facts, notes) wie die anderen Generatoren; Mitte bei x = y = 0, Unterseite z = 0"""
    n = int(d['teeth'])
    r_o, r_t = d['d_out'] / 2.0, d['d_in'] / 2.0
    h, base, c = d['tooth_h'], d['base'], d['tol']
    if r_t > r_o - 2.0:
        raise MechError(T('Der Innendurchmesser der Zähne muss mindestens 4 mm kleiner sein als der Außendurchmesser.'))
    bore = float(d.get('bore', 0.0))
    if bore > 0 and bore / 2.0 > r_o - 1.6:
        raise MechError(T('Die Bohrung ist zu groß für die Scheibe.'))
    r_t = max(r_t, 0.5)
    seg = SEGS[max(0, min(3, int(d.get('fine', 1))))]
    sl = math.radians(slope(d))
    dz = c / (2.0 * math.cos(sl))                                 # jedes Teil um so viel tiefer -> Spiel senkrecht zur Flanke
    z0 = base + h / 2.0 - dz
    z_flat = max(0.2, z0 - h / 2.0 * r_t / r_o - 0.1)             # flache Mitte knapp unter dem Zahngrund am inneren Rand
    P = _disc(d, r_t, r_o, z0, h, seg, z_flat)
    if bore > 0:
        P = gc.bore_of(P, d, 'bore')
    if P.is_empty() or P.status() != mf.Error.NoError:
        raise MechError(T('Die Hirth-Verzahnung ließ sich mit diesen Maßen nicht aufbauen.'))
    notes = []
    if math.degrees(sl) > 50.0:
        notes.append(T('Die Flanken sind sehr steil - die Teile drücken sich unter Last auseinander. Mehr Zähne oder weniger Zahnhöhe.'))
    if math.degrees(sl) < 20.0:
        notes.append(T('Die Flanken sind sehr flach - die Verbindung rutscht unter Drehmoment leicht durch. Weniger Zähne oder mehr Zahnhöhe.'))
    facts = [(T('Zähne'), T('%d, Teilung %s°') % (n, _num(360.0 / n, 2))),
             (T('Flanken'), angle_text(d)),
             (T('Gegenstück'), T('dasselbe Teil, um 180° um X gedreht; Spiel %s mm senkrecht zu den Flanken') % _num(c, 2))]
    out = [dict(mesh=P, color=d['color'], name=T('Hirth-Scheibe'))]
    if d.get('mate', True):
        Q = P.translate((0.0, 0.0, -(z0 + dz))).rotate((180.0, 0.0, 0.0)).translate((0.0, 0.0, z0 + dz))
        out.append(dict(mesh=Q, flat=P, color=d.get('color2', '#3b6fd6'), name=T('Hirth-Scheibe (Gegenstück)')))
    return dict(parts=out, facts=facts, notes=notes, z0=z0, dz=dz)
