# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Technische Zeichnung nach ISO (seit 0.111.0) - EIN Blatt wie in der Werkstatt: Vorderansicht, Draufsicht darunter,
Seitenansicht von links rechts daneben (Projektionsmethode 1, ISO 5456-2), Raumbild, Bemaßung (ISO 129-1), Linienarten
(ISO 128), Rahmen und Schriftfeld (ISO 5457 / ISO 7200).

Auftrag des Nutzers (2026-11-24): die alte Zeichnung (hc/drawing.py: Netzkanten, Koordinatenmaße auf vielen Blaettern) "bringt keinem
Menschen etwas". Vorbilder seine Beispiele 05, 06, 09 (test_modelle/cad-zeichnungen_beispiele): einfache Ansichten, wenige klare
Maße, Radien und Durchmesser mit Hinweislinien, Raumbild, Schriftfeld. Pruefstein: aus der Zeichnung allein (MCP-Werkzeuge) muss
sich das Teil genau nachbauen lassen.

Wie:
  * Linien exakt aus den Koerpern (OpenCascade, verdeckte Kanten mit HLRBRep_Algo - wie FreeCAD TechDraw), gerechnet im Hilfsprozess
    (brep.hlr_job), dazu die exakte Huelle (Gesamtmaße). Sichtbare Kanten breit, verdeckte duenn gestrichelt; Uebergaenge von
    Rundungen (Tangentenkanten) nur im Raumbild.
  * Maße nicht aus den Linien geraten, sondern aus dem Aufbau des Modells (HoneyCAD kennt jede Grundform, Lage, Drehung, Bohrung,
    Rundung). Je Richtung EINE Maßkette (x unter der Draufsicht, y links der Draufsicht, z links der Vorderansicht; runde Formen dort,
    wo sie als Kreis erscheinen), aussen das Gesamtmaß in Klammern (Hilfsmaß). Jede Kante einer Kette wird an den Linien der Ansicht
    geprueft (eine Kante, die im fertigen Koerper verschwunden ist, bekommt kein Maß) und von dort aus mit der Maßhilfslinie geholt.
  * Bohrungen: Durchmesser, Anzahl ("4× Ø8"), "durch" oder Tiefe (aus den Materialabschnitten entlang der Achse, Gruppen und Loecher
    beachtet), Lochkreise ("6× Ø8", "Lochkreis Ø60", "6× 60°"). Gedrehte Teile: Mitte in den Ketten, Winkelmaß, Größe am Hinweis.
    Keil / Dach: Neigungswinkel als Hilfsmaß. Rundungen / Fasen: Hinweis "R2 (alle Kanten)" oder Allgemeinangabe ueber dem Schriftfeld.
  * Freie Plaetze fuer Texte und Hinweislinien ueber ein Belegungsraster (0,5 mm); Blatt und Maßstab (ISO 5455) werden so lange
    vergroessert / verkleinert, bis nichts mehr ueberlappt.
  * Ausgabe ueber hc/drawing.Sheet (PDF ohne fremde Bibliothek, Bild fuer Tests)."""
import datetime
import math

import numpy as np

from . import busy
from . import drawing as dw
from . import i18n, version

# ---------------------------------------------------------------- Normwerte (mm auf dem Blatt)
W_VIS, W_THIN, W_FRAME = 0.5, 0.25, 0.7          # Linienbreiten (ISO 128: Gruppe 0,5)
W_ISO, W_SMOOTH = 0.35, 0.18                      # Raumbild: Kanten, Uebergaenge
TXT = 3.5                                         # Schrifthoehe Maßzahlen (ISO 3098)
DIM1, DIMN = 10.0, 7.0                            # erste Maßlinie vom Koerper, weitere (ISO 129-1, Lehrbuchwerte)
EXT_GAP, EXT_OVER = 1.0, 2.0                      # Maßhilfslinie: Abstand vom Koerper, Ueberstand ueber die Maßlinie
ARROW_L, ARROW_H = 3.0, 0.5                       # Pfeil: Laenge, halbe Breite (gefuellt, ~18 Grad)
DOT_R = 0.45                                      # Punkt als Maßlinienbegrenzung (kurze Kettenstuecke) / Hinweis auf eine Flaeche
DASH = (3.0, 1.2)                                 # verdeckte Kante
CENTER = (8.0, 1.5, 0.6, 1.5)                     # Mittellinie (Strich-Punkt)
CL_OVER = 3.0                                     # Mittellinien ragen so weit ueber den Kreis / das Teil
FRAME = (20.0, 10.0, 10.0, 10.0)                  # Rand links (Heftrand), rechts, oben, unten (ISO 5457)
TB_W, TB_H = 180.0, 32.0                          # Schriftfeld (ISO 7200: 180 mm breit)
SHEETS = (('A4', 297.0, 210.0), ('A3', 420.0, 297.0), ('A2', 594.0, 420.0), ('A1', 841.0, 594.0))
SCALES = (20.0, 10.0, 5.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01)      # ISO 5455
VIEW_GAP = 10.0                                   # Mindestabstand zwischen Ansichten (zusaetzlich zu den Maßraendern)
PAD = 4.0                                         # Abstand vom Rahmen
GRID = 0.5                                        # Belegungsraster (mm)
TOL = 0.01                                        # Modell-mm: ein Linienpunkt liegt "auf" einer Maßkoordinate
SMOOTH_SIDES = 16                                 # ab so vielen Seiten ist ein Zylinder / Kegel rund (wie brep)
ROUND_KINDS = ('cylinder', 'tube', 'cone')
INF = 1e18

VIEWS = {                                         # (Normale zum Betrachter, x-Richtung auf dem Blatt)
    'front': ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0)),
    'top': ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
    'left': ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
    'iso': ((1.0 / math.sqrt(3), -1.0 / math.sqrt(3), 1.0 / math.sqrt(3)), (1.0 / math.sqrt(2), 1.0 / math.sqrt(2), 0.0)),
}
ORTHO = ('front', 'top', 'left')
PRIMARY = {0: ('top', 'bottom'), 1: ('top', 'left'), 2: ('front', 'left')}         # Welt-Achse -> Hauptkette
SECOND = {0: ('front', 'top'), 1: ('left', 'bottom'), 2: ('left', 'right')}
CHAIN_AXIS = dict([(v, k) for k, v in PRIMARY.items()] + [(v, k) for k, v in SECOND.items()])
CIRCLE_VIEW = {2: 'top', 1: 'front', 0: 'left'}                                     # Achse runder Form -> Kreisansicht
CSIDES = {'top': (('top', 'bottom'), ('top', 'left')), 'front': (('front', 'top'), ('front', 'left')),
          'left': (('left', 'bottom'), ('left', 'right'))}
VIS_END = {2: 1, 1: -1, 0: -1}                    # Ende einer Bohrung, das in der Kreisansicht zum Betrachter zeigt
FROM = {(2, -1): '(von unten)', (1, 1): '(von hinten)', (0, 1): '(von rechts)'}
KIND_DE = {'box': 'Quader', 'cylinder': 'Zylinder', 'tube': 'Rohr', 'cone': 'Kegel', 'sphere': 'Kugel', 'dome': 'Halbkugel',
           'torus': 'Ring', 'pyramid': 'Pyramide', 'wedge': 'Keil', 'roof': 'Dach', 'star': 'Stern', 'icosa': 'Ikosaeder', 'mesh': 'Netz'}

CFG = {'comma': True, 'tr': None}                 # fuer einen Lauf: Dezimalkomma, Uebersetzung


def T(s):
    f = CFG['tr']
    return f(s) if f else s


def num(v):
    """Maßzahl: so viele Nachkommastellen wie noetig (hoechstens 3), Komma."""
    s = ('%.3f' % (round(float(v), 3) + 0.0)).rstrip('0').rstrip('.')
    if s in ('', '-0'):
        s = '0'
    return s.replace('.', ',') if CFG['comma'] else s


def _axes(view):
    n, x = VIEWS[view]
    n, x = np.asarray(n, dtype=np.float64), np.asarray(x, dtype=np.float64)
    return x, np.cross(n, x)


def hv(view, p):
    """Weltpunkt -> (h, v) in der Ansicht (Modell-mm)."""
    x, y = _axes(view)
    p = np.asarray(p, dtype=np.float64)
    return float(p @ x), float(p @ y)


def _vsign(view, k, ax):
    """Vorzeichen, mit dem Welt-Achse ax in die Ansichtskoordinate k (0 = h, 1 = v) eingeht (0 = gar nicht)."""
    return float(_axes(view)[k][ax])


# ---------------------------------------------------------------- Abschnitte einer Geraden (fuer Bohrungstiefen)
def _union(iv):
    iv = sorted((a, b) for a, b in iv if b - a > 1e-9)
    out = []
    for a, b in iv:
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _sub(iv, cut):
    out = list(_union(iv))
    for c0, c1 in _union(cut):
        nxt = []
        for a, b in out:
            if c1 <= a or c0 >= b:
                nxt.append((a, b))
                continue
            if c0 > a:
                nxt.append((a, c0))
            if c1 < b:
                nxt.append((c1, b))
        out = nxt
    return _union(out)


def _cap(iv, lo, hi):
    return _union([(max(a, lo), min(b, hi)) for a, b in iv])


def _quad_le0(A, B, C):
    """{t: A t^2 + B t + C <= 0} als Intervalle."""
    if abs(A) < 1e-14:
        if abs(B) < 1e-14:
            return [(-INF, INF)] if C <= 0 else []
        t = -C / B
        return [(-INF, t)] if B > 0 else [(t, INF)]
    D = B * B - 4.0 * A * C
    if D < 0:
        return [(-INF, INF)] if A < 0 else []
    s = math.sqrt(D)
    t1, t2 = sorted(((-B - s) / (2 * A), (-B + s) / (2 * A)))
    return [(t1, t2)] if A > 0 else [(-INF, t1), (t2, INF)]


def _slab(q, e, h):
    """{t: |q + t e| <= h} -> (t0, t1) oder None."""
    if abs(e) < 1e-14:
        return (-INF, INF) if abs(q) <= h + 1e-12 else None
    t0, t1 = sorted(((-h - q) / e, (h - q) / e))
    return (t0, t1)


def _box_iv(q, e, hs):
    lo, hi = -INF, INF
    for i in range(3):
        r = _slab(q[i], e[i], hs[i])
        if r is None:
            return []
        lo, hi = max(lo, r[0]), min(hi, r[1])
    return [(lo, hi)] if hi > lo else []


def _ellcyl_iv(q, e, a, b):
    """{t: ((qx + t ex) / a)^2 + ((qy + t ey) / b)^2 <= 1}"""
    A = (e[0] / a) ** 2 + (e[1] / b) ** 2
    B = 2.0 * (q[0] * e[0] / a ** 2 + q[1] * e[1] / b ** 2)
    C = (q[0] / a) ** 2 + (q[1] / b) ** 2 - 1.0
    return _quad_le0(A, B, C)


def _poly_iv(q, e, n, a, b):
    """Gerade im regelmaessigen n-Eck (Ecke auf +x, Halbachsen a, b) - Cyrus-Beck in der xy-Ebene."""
    th = [2.0 * math.pi * k / n for k in range(n)]
    V = [(a * math.cos(t), b * math.sin(t)) for t in th]
    lo, hi = -INF, INF
    for k in range(n):
        x0, y0 = V[k]
        x1, y1 = V[(k + 1) % n]
        nx, ny = (y1 - y0), -(x1 - x0)                  # aussen (Ecken gegen den Uhrzeigersinn)
        num_ = nx * (q[0] - x0) + ny * (q[1] - y0)
        den = nx * e[0] + ny * e[1]
        if abs(den) < 1e-14:
            if num_ > 1e-12:
                return []
            continue
        t = -num_ / den
        if den > 0:
            hi = min(hi, t)
        else:
            lo = max(lo, t)
    return [(lo, hi)] if hi > lo else []


# ---------------------------------------------------------------- Aufbau des Modells
class Member:
    """Eine Grundform des Modells in der Welt: kind, params, R (Drehung 3x3), c (Mitte), size (eigene Groesse), hole, rnda."""

    def __init__(self, o, R, c, size, flip, hole, own_hole, scale):
        self.obj, self.kind, self.params = o, o.kind, dict(o.params or {})
        self.R = np.asarray(R, dtype=np.float64)
        self.c = np.asarray(c, dtype=np.float64)
        self.size = np.abs(np.asarray(size, dtype=np.float64))
        self.flip = flip
        self.hole = bool(hole)
        self.own_hole = bool(own_hole)
        ra = self.params.get('rnda')
        self.rnda = (float(ra[0]) * scale, int(ra[1]) if len(ra) > 1 else 8) if ra and float(ra[0]) > 0 else None
        self.name = o.name

    def corners(self):
        s = np.array([[a, b, c] for a in (-0.5, 0.5) for b in (-0.5, 0.5) for c in (-0.5, 0.5)])
        return self.c + (s * self.size) @ self.R.T

    def extent(self):
        C = self.corners()
        return C.min(0), C.max(0)

    def view_extent(self, view):
        P = np.array([hv(view, p) for p in self.corners()])
        return P.min(0), P.max(0)

    def aligned(self):
        return bool(np.all(np.minimum(np.abs(self.R), np.abs(np.abs(self.R) - 1.0)) < 1e-9))

    def axis(self):
        """Weltachse (0/1/2) der eigenen z-Achse (Achse runder Formen) oder None, wenn schraeg."""
        z = self.R[:, 2]
        i = int(np.argmax(np.abs(z)))
        return i if abs(abs(z[i]) - 1.0) < 1e-9 else None

    def sides(self):
        return int(self.params.get('sides', 32) or 32)

    def is_round(self):
        return self.kind in ROUND_KINDS and self.sides() >= SMOOTH_SIDES

    def is_poly(self):
        return self.kind in ('cylinder', 'tube') and 3 <= self.sides() < SMOOTH_SIDES

    def circular(self):
        return abs(self.size[0] - self.size[1]) <= 1e-6 * max(1.0, self.size[0])

    def diam(self):
        return float(self.size[0])

    def inner(self):
        """Loch-Anteil hohler Formen (Rohr, hohler Zylinder / Quader)."""
        p = self.params
        if self.kind == 'tube':
            return max(0.001, min(0.95, float(p.get('inner', 0.6))))
        if self.kind in ('cylinder', 'box'):
            return max(0.0, min(0.95, float(p.get('inner', 0) or 0)))
        return 0.0

    def top_ratio(self):
        t = float(self.params.get('top', 0.0) or 0.0)
        return 0.0 if t <= 1e-6 else min(t, 0.95)

    def span(self, p, d):
        """Abschnitte [(t0, t1)] der Geraden p + t d im Koerper (exakt fuer Quader, Zylinder, Rohr, Kegel, Kugel, Halbkugel und
        Vieleck-Prismen; andere Formen: Huelle)."""
        q = self.R.T @ (np.asarray(p, dtype=np.float64) - self.c)
        e = self.R.T @ np.asarray(d, dtype=np.float64)
        hx, hy, hz = self.size / 2.0
        k = self.kind
        if k in ('cylinder', 'tube') and (self.is_round() or self.is_poly()):
            zs = _slab(q[2], e[2], hz)
            if zs is None:
                return []
            if self.is_round():
                iv = _cap(_ellcyl_iv(q, e, hx, hy), *zs)
            else:
                iv = _cap(_poly_iv(q, e, self.sides(), hx, hy), *zs)
            ki = self.inner()
            if ki > 0:
                cut = _ellcyl_iv(q, e, ki * hx, ki * hy) if self.is_round() else _poly_iv(q, e, self.sides(), ki * hx, ki * hy)
                iv = _sub(iv, cut)
            return iv
        if k == 'cone' and self.is_round():
            zs = _slab(q[2], e[2], hz)
            if zs is None:
                return []
            tp = self.top_ratio()
            # Radius-Faktor rho = 1 - (1 - tp) u, u = Hoehe ab der Grundflaeche (0..1); Grundflaeche bei -z (gespiegelt: +z)
            sg = 1.0 if self.flip > 0 else -1.0
            al, be = (sg * q[2] + hz) / (2 * hz), sg * e[2] / (2 * hz)
            g, dl = 1.0 - (1.0 - tp) * al, -(1.0 - tp) * be
            A = (e[0] / hx) ** 2 + (e[1] / hy) ** 2 - dl * dl
            B = 2.0 * (q[0] * e[0] / hx ** 2 + q[1] * e[1] / hy ** 2 - g * dl)
            C = (q[0] / hx) ** 2 + (q[1] / hy) ** 2 - g * g
            return _cap(_quad_le0(A, B, C), *zs)
        if k == 'sphere':
            A = (e[0] / hx) ** 2 + (e[1] / hy) ** 2 + (e[2] / hz) ** 2
            B = 2.0 * (q[0] * e[0] / hx ** 2 + q[1] * e[1] / hy ** 2 + q[2] * e[2] / hz ** 2)
            C = (q[0] / hx) ** 2 + (q[1] / hy) ** 2 + (q[2] / hz) ** 2 - 1.0
            return _union(_quad_le0(A, B, C))
        if k == 'dome':
            sg = 1.0 if self.flip > 0 else -1.0                 # Grundflaeche bei -z (gespiegelt: +z)
            zc = -sg * hz
            c2 = 2.0 * hz
            A = (e[0] / hx) ** 2 + (e[1] / hy) ** 2 + (e[2] / c2) ** 2
            B = 2.0 * (q[0] * e[0] / hx ** 2 + q[1] * e[1] / hy ** 2 + (q[2] - zc) * e[2] / c2 ** 2)
            C = (q[0] / hx) ** 2 + (q[1] / hy) ** 2 + ((q[2] - zc) / c2) ** 2 - 1.0
            zs = _slab(q[2], e[2], hz)
            return _cap(_quad_le0(A, B, C), *zs) if zs else []
        iv = _box_iv(q, e, (hx, hy, hz))
        if k == 'box' and self.inner() > 0:
            ki = self.inner()
            iv = _sub(iv, _box_iv(q, e, (ki * hx, ki * hy, INF)))
        return iv


class Node:
    """Gruppe im Aufbau (fuer Materialabschnitte: Loecher wirken nur in ihrer Gruppe)."""

    def __init__(self, o, own_hole):
        self.obj, self.own_hole, self.kids = o, bool(own_hole), []


# ---------------------------------------------------------------- Ersatzformen fuer die Zeichnung (seit 0.112.4)
# Selektiv geglaettete, gerundete oder verformte Objekte liessen frueher die ganze Zeichnung auf die alte Uebersicht ohne Maße
# zurueckfallen. Jetzt: exakte Ausgangsform + die gewaehlten Kanten (OpenCascade rundet/fast genau diese, brep.drawing_shape),
# sonst das eigene Netz als Vielflaechner - nur dieses Teil verliert dann Einzelmaße, nicht die ganze Zeichnung.
SELR_THR = 25.0            # Knick, ab dem eine Kante der Grundform als Kante gilt (wie "Selektives Glaetten")


def _rotm(o, rot):
    t = o.clone()
    t.rot = list(rot)
    return np.asarray(t.rot_mat(), dtype=np.float64)


def _similar(o, pos_s, size_s, rot_s):
    """Lage seit dem Glaetten: (Drehung, Faktor) wenn nur verschoben / gedreht / gleichmaessig skaliert, sonst None."""
    if list(o.flip) != [1, 1, 1]:
        return None
    k = np.asarray(o.size, dtype=np.float64) / np.maximum(np.abs(np.asarray(size_s, dtype=np.float64)), 1e-12)
    if float(k.max() - k.min()) > 1e-6 * float(k.max()):
        return None
    return _rotm(o, o.rot) @ _rotm(o, rot_s).T, float(k.mean())


def _wrap(src, Rg, k, pos_s, pos_n, name):
    """Quelle in eine Hilfsgruppe: Welt = k * Rg * (P - pos_s) + pos_n."""
    from . import scene as sc
    from .geom import euler_from_matrix
    g = sc.Obj('group', tuple(float(v) for v in pos_n), (k, k, k), tuple(euler_from_matrix(tuple(tuple(float(x) for x in r) for r in Rg))),
               src.color, src.hole, {}, name, new_id=False)
    g.children = [src]
    g.c0, g.s0 = tuple(float(v) for v in pos_s), (1.0, 1.0, 1.0)
    return g


def _mesh_proxy(o, note=None):
    """Das eigene Netz als Vielflaechner (Elternsystem) - fuer Verformtes, Relief, Text, Netze ohne exakte Quelle."""
    from . import scene as sc
    A = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3)
    if not len(A):
        return None
    m = sc.mesh_from_array(A, o.color, o.name)
    m.hole, m.hidden = o.hole, o.hidden
    m._note = note
    return m


def _round_note(name, items, extra=''):
    """Hinweis zu Rundungen/Fasen eines Teils, das nur als Netz gezeichnet wird: items = [(r, Fase?, Anzahl Kanten)]."""
    cnt = {}
    for r, f, n in items:
        k = (round(float(r), 3), bool(f))
        cnt[k] = cnt.get(k, 0) + int(n)
    parts = []
    for (r, f), n in sorted(cnt.items()):
        t = (T('Fase %s × 45°') if f else 'R%s') % num(r)
        parts.append(('%d× ' % n if n > 1 else '') + t)
    return ('„%s“: %s%s' % (name, ', '.join(parts), extra)) if parts else None


def _sel_items(edges, ch):
    """gewaehlte Kanten des Selektiven Glaettens -> [(r, Fase?, Anzahl Kanten)] (Kantenstuecke zu Kanten zusammengefasst)."""
    groups = {}
    for j, v in ch.items():
        if j < len(edges):
            groups.setdefault((round(float(v[0]), 3), int(v[1]) <= 0), []).append(j)
    out = []
    for (r, f), js in groups.items():
        P0 = np.asarray([edges[j]['C0'] for j in js], dtype=np.float64)
        P1 = np.asarray([edges[j]['C1'] for j in js], dtype=np.float64)
        out.append((r, f, _edge_count(P0, P1)))
    return out


def proxy(o):
    """Ersatz fuer die Zeichnung (oder o selbst). Gruppen: Kinder einzeln ersetzt."""
    from . import brep, scene as sc
    if o.hidden:
        return o
    if o.params.get('offs'):                            # Toleranz (hc.offset): die wirkliche Form als Netz, nicht die Nennform
        return _mesh_proxy(o) or o
    if o.kind == 'group' and o.children:
        kids = [proxy(c) for c in o.children]
        if all(a is b for a, b in zip(kids, o.children)) and not any(o.params.get(k) for k in brep.FORM_KEYS):
            return o
        if any(o.params.get(k) for k in brep.FORM_KEYS):
            return _mesh_proxy(o) or o
        g = o.clone()
        g.children = [k for k in kids if k is not None]
        return g
    sb = getattr(o, 'sel_base', None)
    if sb and o.kind == 'mesh':                         # selektiv geglaettetes Netz
        base = sb.get('base') or {}
        ch, edges, src = base.get('chosen') or {}, base.get('edges') or [], base.get('bsrc')
        wants = [tuple(edges[j]['C0']) + tuple(edges[j]['C1']) + (float(v[0]), 1.0 if int(v[1]) <= 0 else 0.0)
                 for j, v in ch.items() if j < len(edges)]
        tf = _similar(o, *sb['state']) if src is not None and wants and not base.get('corners') else None
        if tf is not None and brep.can_shape(src):
            q = src.clone()
            q.hidden, q.name = False, o.name
            q._selr = wants
            Rg, k = tf
            A = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3)   # Rueckfall: das eigene Netz (Quell-System)
            ps, pn = np.asarray(sb['state'][0], dtype=np.float64), np.asarray(o.pos, dtype=np.float64)
            q._fb_tris = ((A - pn) @ Rg / k + ps).reshape(-1, 3, 3)
            if np.allclose(Rg, np.eye(3), atol=1e-9) and abs(k - 1.0) < 1e-9 and np.allclose(o.pos, sb['state'][0], atol=1e-9):
                return q
            return _wrap(q, Rg, k, sb['state'][0], o.pos, o.name)
        c = o.clone()
        c.sel_base = None
        why = T(' (Maße vor dem Strecken)') if src is not None and wants and tf is None and not base.get('corners') else ''
        return _mesh_proxy(c, _round_note(o.name, _sel_items(edges, ch), why)) or o
    if getattr(o, 'fillet_src', None) is not None:      # "Kanten abrunden" (alter Weg): scharfe Quelle + Radius
        src, st = o.fillet_src, o.fillet_state
        same = st is not None and all(abs(a - b) < 1e-6 for a, b in zip(o.size, st[0])) and \
            all(abs(a - b) < 1e-6 for a, b in zip(o.rot, st[1])) and list(o.flip) == [1, 1, 1]
        if same and brep.can_shape(src):
            q = src.clone()
            for i in range(3):
                q.pos[i] += o.pos[i] - o.fillet_t0[i]
            q.hidden, q.name = False, o.name
            q.params = dict(q.params)
            q.params['rndg' if q.kind == 'group' else 'rnda'] = (float(o.fillet_r), int(o.fillet_steps or 8))
            return q
        c = o.clone()
        c.fillet_src = None
        t_ = (T('Fase %s × 45°') if int(o.fillet_steps or 8) <= 0 else 'R%s') % num(o.fillet_r)
        return _mesh_proxy(c, '„%s“: %s %s' % (o.name, t_, T('(alle Kanten)'))) or o
    p = o.params or {}
    if p.get('rnd'):                                    # Rundungs-Merkmal einzelner Kanten (Selektives Glaetten an Grundformen)
        from . import fillet, roundfeat
        if roundfeat.model_type(o):
            src = o.clone()
            src.params = roundfeat._plain(o.params)
            src.touch()
            if brep.can_shape(src):
                E = fillet.find_sharp_edges(sc.world_cpolys(src), SELR_THR)
                ch = roundfeat.chosen_of(o, E)
                wants = [tuple(E[j]['C0']) + tuple(E[j]['C1']) + (float(v[0]), 1.0 if int(v[1]) <= 0 else 0.0) for j, v in ch.items()]
                if wants:
                    src._selr = wants
                    src._fb_tris = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3)
                    return src
        return _mesh_proxy(o, _round_note(o.name, [(float(it[1]), int(it[2]) <= 0, 1) for it in p['rnd']])) or o
    if any(p.get(k) for k in brep.FORM_KEYS) or getattr(o, 'wrap', None) is not None:
        return _mesh_proxy(o) or o                      # verformt, Relief, Schale ...: als Netz
    return o


def members(objs):
    """Alle Grundformen der Objekte (Gruppen aufgeloest) in Weltlage -> (Liste Member, Wurzeln, Hinweise, Rundungen der Gruppen,
    gewaehlte Kanten mit Rundung/Fase in Weltlage)."""
    out, notes, grounds, selrs = [], [], [], []

    def walk(o, M, t, hole_parent=False, top=0):
        if o.hidden:
            return None
        sc_m = abs(np.linalg.det(M)) ** (1.0 / 3.0) if abs(np.linalg.det(M)) > 0 else 1.0
        sw = getattr(o, '_selr', None)
        if sw:                                          # gewaehlte Kanten (im Elternsystem) -> Welt
            W = np.asarray(sw, dtype=np.float64).reshape(-1, 8)
            selrs.append(dict(name=o.name, p0=(M @ W[:, 0:3].T).T + t, p1=(M @ W[:, 3:6].T).T + t, r=W[:, 6] * sc_m,
                              fase=W[:, 7] > 0.5, hole=bool(o.hole or hole_parent)))
        if getattr(o, '_note', None):
            notes.append(o._note)
        if o.kind == 'group':
            Rg = np.asarray(o.rot_mat(), dtype=np.float64)
            k = np.asarray([o.flip[i] * o.size[i] / o.s0[i] for i in range(3)], dtype=np.float64)
            Mg = Rg @ np.diag(k)
            tg = np.asarray(o.pos, dtype=np.float64) - Mg @ np.asarray(o.c0, dtype=np.float64)
            M2, t2 = M @ Mg, M @ tg + t
            rg = o.params.get('rndg')
            if rg and float(rg[0]) > 0:
                grounds.append((float(rg[0]) * sc_m, int(rg[1]) if len(rg) > 1 else 8, o))
            node = Node(o, o.hole)
            for c in o.children:
                kid = walk(c, M2, t2, hole_parent or o.hole, top)
                if kid is not None:
                    node.kids.append(kid)
            return node
        Rl = np.asarray(o.rot_mat(), dtype=np.float64)
        A = M @ Rl @ np.diag(np.asarray(o.flip, dtype=np.float64))
        sz = np.asarray(o.size, dtype=np.float64)
        L = np.linalg.norm(A, axis=0)
        Rw = A / np.where(L > 1e-12, L, 1.0)
        if abs(abs(np.linalg.det(Rw)) - 1.0) > 1e-6 or not np.allclose(Rw.T @ Rw, np.eye(3), atol=1e-6):
            notes.append(T('„%s“ ist schräg verzerrt (Gruppe ungleich skaliert) – nicht maßlich dargestellt.') % o.name)
            return None
        flip = 1
        if np.linalg.det(Rw) < 0:
            Rw[:, 2] = -Rw[:, 2]
            flip = -1
        c = M @ np.asarray(o.pos, dtype=np.float64) + t
        m = Member(o, Rw, c, sz * L, flip, o.hole or hole_parent, o.hole, sc_m)
        m.top = top
        if o.kind == 'mesh':
            try:
                from . import scene as sc_
                Tm = np.asarray(sc_.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3)
                m.tris = (M @ Tm.T).T + t
            except Exception:  # noqa
                m.tris = None
        out.append(m)
        return m

    roots = []
    for k_, o in enumerate(objs):
        r = walk(o, np.eye(3), np.zeros(3), top=k_)
        if r is not None:
            roots.append(r)
    return out, roots, notes, grounds, selrs


def _mat(node, p, d, skip):
    if isinstance(node, Member):
        return [] if node is skip else node.span(p, d)
    sol, hol = [], []
    kids_hole = [k.own_hole for k in node.kids]
    all_holes = bool(node.kids) and all(kids_hole)
    for k, h in zip(node.kids, kids_hole):
        iv = _mat(k, p, d, skip)
        (hol if (h and not all_holes) else sol).extend(iv)
    return _sub(_union(sol), hol)


def column(roots, p, d, skip=None):
    """Material entlang der Geraden p + t d (ohne die Form skip) als Abschnitte (t0, t1)."""
    iv = []
    for r in roots:
        if not r.own_hole:
            iv.extend(_mat(r, p, d, skip))
    return _union(iv)


# ---------------------------------------------------------------- Schnitte
SEC_GAP = 2.5                                      # Abstand der Schraffurlinien (mm auf dem Blatt, ISO 128-50: 45 Grad)


def _through(m, roots):
    """Runde Bohrung entlang einer Weltachse, die das Material an ihrer Stelle ganz durchdringt?"""
    a = m.axis()
    if not m.hole or a is None or not (m.is_round() or m.is_poly()):
        return False
    d = np.zeros(3)
    d[a] = 1.0
    lo, hi = m.extent()
    p = m.c.copy()
    p[a] = 0.0
    C = column(roots, p, d, m)
    return bool(C) and lo[a] <= C[0][0] + 1e-6 and hi[a] >= C[-1][1] - 1e-6


def is_gear(m):
    """Zahnrad: HoneyCAD-Form "gear" oder Generator-Zahnrad (Planetengetriebe: Sonne, Planet, Hohlrad)."""
    if m.kind == 'gear':
        return True
    mech = (m.params or {}).get('mech')
    if m.kind == 'mesh' and isinstance(mech, str):
        try:
            import json
            d = json.loads(mech)
            return d.get('style') == 'planet' and d.get('parts') in ('sun', 'planet', 'ring')
        except Exception:  # noqa
            return False
    return False


def coaxial_runs(mems):
    """Runde Koerper (Zylinder, Rohr, Kegel) auf gemeinsamer Achse, die sich entlang der Achse beruehren -> [(Achse, [Member])]
    mit mindestens zwei Absaetzen (Drehteil)."""
    groups = {}
    for m in mems:
        if m.hole or not m.circular() or m.kind not in ROUND_KINDS or not m.is_round() or m.axis() is None:
            continue
        a = m.axis()
        key = (a,) + tuple(round(float(m.c[i]), 5) for i in range(3) if i != a)
        groups.setdefault(key, []).append(m)
    runs = []
    for key, lst in groups.items():
        a = key[0]
        lst = sorted(lst, key=lambda q: q.extent()[0][a])
        cur = [lst[0]]
        for q in lst[1:]:
            if q.extent()[0][a] <= cur[-1].extent()[1][a] + 1e-6:
                cur.append(q)
            else:
                runs.append((a, cur))
                cur = [q]
        runs.append((a, cur))
    return [(a, r) for a, r in runs if len(r) >= 2]


def plan_sections(mems, roots=None):
    """Schnittebenen, wo innere Formen (Bohrungen, Taschen, Rohre) sonst nur verdeckt zu sehen waeren.
    A-A ersetzt die Vorderansicht (Ebene y = konst.), B-B die Seitenansicht (Ebene x = konst.). Regeln:
      * die Ebene laeuft durch die Mitte moeglichst vieler solcher Formen; die Mittelachse des Teils hat Vorrang, sobald sie
        mindestens halb so viele trifft (Rotationsteile: Schnitt durch die Achse);
      * Bohrungen, die in dieser Ansicht als Kreis bemaßt werden, muessen getroffen werden (sonst zeigte der Ø ins Leere);
      * B-B nur fuer Formen, die A-A nicht trifft und die sonst verdeckt blieben (keine senkrechten Durchgangsbohrungen).
    -> {Ansicht: dict(ax, coord, sign, letter)}"""
    gears = [m for m in mems if is_gear(m) and m.axis() == 2]
    feats = [m for m in mems if m.hole or m.inner() > 0] + gears
    pos = [m for m in mems if not m.hole]
    if not feats or not pos:
        return {}
    lo = np.min([m.extent()[0] for m in pos], axis=0)
    hi = np.max([m.extent()[1] for m in pos], axis=0)
    mid = (lo + hi) / 2.0

    def cut(m, ax, c):
        e0, e1 = m.extent()
        return e0[ax] + 1e-6 < c < e1[ax] - 1e-6

    def best(ax, others, circles):
        if not others:
            return None
        cands = sorted({round(float(m.c[ax]), 6) for m in others} | {round(float(mid[ax]), 6)})
        got, at_mid = None, None
        for c in cands:
            if not (lo[ax] + 1e-6 < c < hi[ax] - 1e-6) or not all(cut(m, ax, c) for m in circles):
                continue
            hit = [m for m in others if cut(m, ax, c)]
            if not hit:
                continue
            key = (len(hit), -abs(c - mid[ax]))
            if got is None or key > got[0]:
                got = (key, c, hit)
            if abs(c - mid[ax]) < 1e-6:
                at_mid = (key, c, hit)
        if got is not None and at_mid is not None and 2 * len(at_mid[2]) >= len(got[2]):
            got = at_mid
        return got

    in_runs = {id(m) for _a, r in coaxial_runs(mems) for m in r}

    def circles(ax):                                       # Formen, die in dieser Ansicht als Kreis bemaßt werden
        return [m for m in mems if m.axis() == ax and (m.hole or (m.is_round() and id(m) not in in_runs and m.kind in ROUND_KINDS))]
    out = {}
    if gears:                                              # Zahnraeder: Vollschnitt durch die Achse (ISO 2203, keine Zahnkanten)
        g = max(gears, key=lambda q: q.size[0])
        circ_ok = lambda ax, c: all(cut(q, ax, c) for q in circles(ax))      # noqa: E731
        if circ_ok(1, float(g.c[1])):
            out['front'] = dict(ax=1, coord=float(g.c[1]), sign=-1, letter='A')
        if circ_ok(0, float(g.c[0])):
            out['left'] = dict(ax=0, coord=float(g.c[0]), sign=-1, letter='B' if out else 'A')
        if out:
            return out
    circ_a = circles(1)
    a = best(1, [m for m in feats if m.axis() != 1], circ_a)
    cut_a = a[2] if a else []
    if a:
        out['front'] = dict(ax=1, coord=a[1], sign=-1, letter='A')
    need = [m for m in feats if m.axis() != 0 and m not in cut_a and not (roots is not None and m.axis() == 2 and _through(m, roots))]
    circ_b = circles(0)
    b = best(0, need, circ_b)
    if b:
        out['left'] = dict(ax=0, coord=b[1], sign=-1, letter='B' if a else 'A')
    return out


def visible_in(m, sec):
    """Ist die Form im Schnitt sec zu sehen (geschnitten oder - als Koerper - hinter der Ebene)?"""
    if m is None or sec is None:
        return True
    ax, c = sec['ax'], sec['coord']
    e0, e1 = m.extent()
    if e0[ax] + 1e-6 < c < e1[ax] - 1e-6:
        return True
    return (not m.hole) and e0[ax] >= c - 1e-6


# ---------------------------------------------------------------- Linien (exakt)
def schritt(frac):
    """Fortschritt melden; hat der Nutzer abgebrochen, endet die Zeichnung hier"""
    if busy.tick(frac):
        raise busy.Cancelled()


def view_lines(objs, keys=('front', 'top', 'left', 'iso'), sections=None, echte=None):
    """Linien der Ansichten: exakt ueber OpenCascade (Hilfsprozess); sonst None. sections = {Ansicht: dict(ax, coord, sign)}:
    diese Ansichten als Schnitt (Klasse 'cut' = Raender der Schnittflaechen, keine verdeckten Kanten).
    Geht das nicht (feines Netz, Zeitueberschreitung ...): Linien aus dem Netz mit Tiefenbild (mesh_view_lines, info['mesh'],
    info['cuts'] = Ansichten, die als Schnitt gelangen) - frueher fiel dann die ganze Zeichnung auf die alte Uebersicht zurueck.
    echte = die Teile vor proxy() (mit Toleranz werden sie dort zu Netzen, ihre runden Loecher sind dann nicht mehr zu erkennen)"""
    from . import brep
    cuts = {keys.index(v): (sec['ax'], sec['coord'], sec['sign']) for v, sec in (sections or {}).items() if v in keys}
    n, knick = _mesh_tris(objs), MESH_EDGE_DEG
    if n > (FORM_HLR_MAX if _grundform(objs) else POLY_HLR_MAX):     # Vielflaechner so fein, dass OpenCascade viele Sekunden braucht
        res, info = None, dict(why=T('sehr feines Netz'))
        if n <= FORM_HLR_MAX:
            knick = EXACT_EDGE_DEG
    else:
        res, info = brep.hlr_job(objs, [VIEWS[k] for k in keys], cuts=cuts)
    if res is None:
        why = info.get('why', '')
        try:
            res2, info2 = mesh_view_lines(objs, keys, sections, knick, echte)
        except Exception:  # noqa
            res2 = None
        if res2 is None:
            return None, info
        info2['why_exact'] = why
        return res2, info2
    return dict(zip(keys, res)), info


POLY_HLR_MAX = 2000        # Zeichnung nur aus Netzen, mehr Dreiecke: Linien gleich aus dem Tiefenbild. OpenCascade: 9000 Dreiecke 6 s (Schrift in
#                            einer verzerrten Gruppe 39 s), Tiefenbild 0.1-0.3 s. Bis 0.190.1 lag die Grenze immer bei FORM_HLR_MAX
FORM_HLR_MAX = 15000       # Grundformen dabei: erst ab so vielen Netz-Dreiecken. Nur OpenCascade kennt ihre runden Flaechen und genauen Masse


def _grundform(objs):
    """Ist ein Koerper dabei, der kein Netz ist (Kugel, Zylinder, Quader ...)?"""
    return any(_grundform(o.children) if o.kind == 'group' and o.children else o.kind not in ('mesh', 'text', 'image')
               for o in objs if not o.hidden and not o.hole)


def _mesh_tris(objs):
    """Zahl der Dreiecke aller Netz-Teile (Vielflaechner in der Zeichnung)."""
    from . import scene as sc
    n = 0
    for o in objs:
        if o.hidden:
            continue
        if o.kind == 'group' and o.children:
            n += _mesh_tris(o.children)
        elif o.kind == 'mesh':
            try:
                n += len(sc.world_tri_array(o)[0])
            except Exception:  # noqa
                pass
    return n


MESH_EDGE_DEG = 30.0       # Linien aus dem Netz: Knick, ab dem eine Netzkante als Koerperkante gezeichnet wird
EXACT_EDGE_DEG = 12.0      # bis FORM_HLR_MAX Dreiecke: ab hier zeichnet auch OpenCascade eine Kante (brep.py), sonst fehlten flache Schraegen


RUNDE_FORMEN = ('sphere', 'dome', 'torus', 'paraboloid', 'roundroof', 'rbox', 'heart', 'text')      # ihre gewoelbten Flaechen bestehen aus Facetten
OHNE_KNICK = ('sphere', 'dome', 'torus', 'paraboloid')                                              # ... und haben selbst nirgends eine Kante


def _runde_loecher(objs):
    """Runde Loecher aus Grundformen (Kugel, Ring, Bohrung ...) in Weltlage, Streckung und Toleranz ihrer Gruppen eingerechnet -> je Loch
    (kleinste Ecke, groesste Ecke, Mitte, KD-Baum ueber Normale und Abstand zur Mitte seiner Facetten, ganz ohne Knick?). Ebene Deckflaechen
    sind nicht dabei: ihr Rand ist eine echte Kante, auch wenn er flach ist (Senkung 40/20, 3 tief: 17 Grad)"""
    from scipy.spatial import cKDTree
    from . import offset, scene as sc
    out = []

    def geh(o, M, t, loch, tol):
        if o.hidden:
            return
        loch, par = loch or o.hole, o.params or {}
        if o.kind == 'group' and o.children:
            G = np.asarray(o.rot_mat(), dtype=np.float64) @ np.diag([o.flip[i] * o.size[i] / o.s0[i] for i in range(3)])
            u = M @ (np.asarray(o.pos, dtype=np.float64) - G @ np.asarray(o.c0, dtype=np.float64)) + t
            v = offset.clean(par.get('offs'))
            for c in o.children:
                geh(c, M @ G, u, loch, tol + (abs(v) if isinstance(v, float) else 0.0))
        elif loch and (o.kind in RUNDE_FORMEN or o.kind in ROUND_KINDS and int(par.get('sides', 32) or 32) >= SMOOTH_SIDES):
            v = offset.clean(par.get('offs'))
            if isinstance(v, float) and o.kind not in OHNE_KNICK:      # die Toleranz rundet den Rand der Deckflaeche: Nennform, um v versetzt
                o, tol = o.clone(), tol + abs(v)
                o.params = {k: w for k, w in par.items() if k != 'offs'}
                o.touch()
            P = (np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3) @ M.T + t).reshape(-1, 3, 3)
            lo, hi = P.min((0, 1)), P.max((0, 1))
            n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            ln = np.linalg.norm(n, axis=1)
            ok, mitte = ln > 1e-9, (lo + hi) / 2.0
            n = n[ok] / ln[ok, None]
            d = np.einsum('ij,ij->i', n, P[ok, 0] - mitte)
            if o.kind not in ('sphere', 'torus', 'rbox'):
                q = np.linalg.inv(M @ np.asarray(o.rot_mat(), dtype=np.float64))[2]        # Richtung der Deckflaechen (Ebene z des Teils)
                w = np.abs(n @ (q / np.linalg.norm(q))) < 1 - 1e-9
                n, d = n[w], d[w]
            e = np.concatenate([np.c_[n, d + s] for s in ((0.0, tol, -tol) if tol else (0.0,))])
            if len(e):
                out.append((lo - tol - TOL, hi + tol + TOL, mitte, cKDTree(np.r_[e, -e]), o.kind in OHNE_KNICK))
    for o in objs:
        geh(o, np.eye(3), np.zeros(3), False, 0.0)
    return out


def _mesh_topo(V, Tr, knick=MESH_EDGE_DEG, loecher=()):
    """Kanten eines Netzes; Knicke unter knick Grad gelten als glatt (Rauschen, Facetten). Auf den runden loecher(n) (_runde_loecher) zaehlt ein
    Knick immer erst ab MESH_EDGE_DEG (Kugel, Ring ...: gar nicht): die Facetten einer Kugelmulde stehen 18 bis 26 Grad zueinander, am Rand
    einer flachen noch steiler, und sind keine Kanten"""
    E, t1, t2, _fixed, Nf = dw.topology(V, Tr)
    two = t2 >= 0
    dot = np.ones(len(E))
    dot[two] = np.einsum('ij,ij->i', Nf[t1[two]], Nf[t2[two]])
    fest = (~two) | (dot < math.cos(math.radians(knick)))
    k = np.flatnonzero(two & fest) if len(loecher) else ()
    if len(k):
        P = V[Tr[np.c_[t1[k], t2[k]]]].reshape(len(k), 6, 3)
        lo, hi = P.min(1), P.max(1)                             # Huelle beider Nachbardreiecke, nach x sortiert: je Loch nur sein Abschnitt
        x = np.argsort(lo[:, 0], kind='stable')
        k, lo, hi = k[x], lo[x], hi[x]
        sanft = dot[k] > math.cos(math.radians(MESH_EDGE_DEG))
        for a, b, mitte, baum, rund in loecher:
            u, v = np.searchsorted(lo[:, 0], (a[0], b[0]))
            i = u + np.flatnonzero((lo[u:v] >= a).all(1) & (hi[u:v] <= b).all(1) & (rund | sanft[u:v]))
            for t in (t1, t2):                                  # beide Nachbardreiecke muessen in Facetten dieses Lochs liegen
                if len(i):
                    n = Nf[t[k[i]]]
                    d = baum.query(np.c_[n, np.einsum('ij,ij->i', n, V[Tr[t[k[i]], 0]] - mitte)], distance_upper_bound=TOL)[0]
                    i = i[np.isfinite(d)]
            fest[k[i]] = False
    return E, t1, t2, fest, Nf


def _mesh_cut(M, sec, knick=MESH_EDGE_DEG, loecher=()):
    """Manifold M eben schneiden, das Material vor der Ebene faellt weg (sec = dict(ax, coord, sign) wie brep._section)
    -> (V, T, Kanten, Rand (r, 2) der Schnittflaechen) oder None"""
    ax, c, sg = int(sec['ax']), float(sec['coord']), int(sec['sign'])
    n = [0.0, 0.0, 0.0]
    n[ax] = -float(sg)
    R = M.trim_by_plane(tuple(n), -sg * c)
    if R.is_empty():
        return None
    me = R.to_mesh64()
    V, Tr = dw.weld(np.asarray(me.vert_properties, dtype=np.float64)[:, :3][np.asarray(me.tri_verts, dtype=np.int64)])
    if not len(Tr):
        return None
    eps = 2e-6 * max(1.0, float(np.abs(V).max()))
    plan = (np.abs(V[:, ax] - c) < eps)[Tr].all(1)             # Dreiecke der Schnittflaeche
    if not plan.any():
        return None
    E, t1, t2, fest, Nf = _mesh_topo(V, Tr, knick, loecher)
    rand = (t2 >= 0) & (plan[t1] != plan[np.maximum(t2, 0)])
    return V, Tr, (E, t1, t2, fest | rand, Nf), E[rand]


def mesh_view_lines(objs, keys=('front', 'top', 'left', 'iso'), sections=None, knick=MESH_EDGE_DEG, echte=None):
    """Linien aus dem vereinigten Netz aller Teile (Loecher abgezogen) mit Tiefenbild je Ansicht (drawing.project) - schnell auch
    fuer Hunderttausende Dreiecke. sections wie view_lines. -> (je Ansicht dict(Klasse -> Linienzuege), info) oder (None, info)."""
    from . import scene as sc
    r = sc.evaluate_arrays(objs)
    if r is None or not len(r[0]):
        return None, dict(why=T('keine exakte Form'))
    schritt(0.08)
    A = np.asarray(r[0], dtype=np.float64).reshape(-1, 3, 3)
    V, Tr = dw.weld(A)
    if not len(Tr):
        return None, dict(why=T('Ansicht leer'))
    schritt(0.13)
    loecher = _runde_loecher(echte or objs) if knick < MESH_EDGE_DEG else ()
    topo = _mesh_topo(V, Tr, knick, loecher)
    res = 2400 if len(Tr) < 150000 else 1600
    schritt(0.2)
    cuts = {}
    if sections:                                                # Schnitte: das geschlossene Netz eben schneiden
        from . import csg
        M = csg.manifold_from_arrays(A, np.zeros(len(A), dtype=np.int64), repair=True) if csg.HAVE_MANIFOLD else None
        for k in keys:
            q = _mesh_cut(M, sections[k], knick, loecher) if M is not None and k in sections else None
            if q is not None:
                cuts[k] = q
        schritt(0.3)

    def one(k):
        x, y = _axes(k)
        R = np.asarray([x, y, VIEWS[k][0]], dtype=np.float64)
        V_, Tr_, topo_, rand = cuts.get(k) or (V, Tr, topo, None)
        pr = dw.project(V_, Tr_, topo_, R, hidden=(k != 'iso' and rand is None), res=res)
        lo = np.asarray(pr['lo'], dtype=np.float64)
        d = dict((c, []) for c in ('vis', 'hid', 'smooth', 'smooth_hid', 'cut'))
        for c in ('vis', 'hid'):
            d[c] = [[(float(p[0] + lo[0]), float(p[1] + lo[1])) for p in pl] for pl in pr[c]]
        if rand is not None:
            d['cut'] = np.stack([V_[rand] @ x, V_[rand] @ y], axis=-1).tolist()
        return d
    # 0.143.0: die Ansichten gleichzeitig (numpy gibt die Sperre frei; jede Ansicht rechnet wie vorher, Linien gleich)
    from . import kerne
    out = dict(zip(keys, kerne.map_ordered(one, keys)))
    schritt(0.65)
    mn, mx = V.min(0), V.max(0)
    return out, dict(box=[float(v) for v in (mn[0], mn[1], mn[2], mx[0], mx[1], mx[2])], sharp=False, poly=True, mesh=True, cuts=tuple(cuts))


def bounds_of(lines, classes=('vis', 'hid')):
    pts = [p for c in classes for pl in lines.get(c, ()) for p in pl]
    if not pts:
        return None
    P = np.asarray(pts, dtype=np.float64)
    return P.min(0), P.max(0)


# ---------------------------------------------------------------- Bemaßung
class Chain:
    """Maßkette einer Ansicht an einer Seite: Werte (Ansichts-Koordinate entlang h oder v) mit Anker quer dazu."""

    def __init__(self, view, side, primary):
        self.view, self.side, self.primary = view, side, primary
        self.axis = 'h' if side in ('top', 'bottom') else 'v'
        self.pts = {}

    def add(self, val, anchor):
        val = float(val)
        for k in list(self.pts):
            if abs(k - val) < 5e-4:                      # naeher als die letzte gedruckte Stelle: derselbe Punkt (sonst "0")
                val = k
                break
        old = self.pts.get(val)
        if old is None:
            self.pts[val] = float(anchor)
        elif self.side in ('top', 'right'):
            self.pts[val] = max(old, float(anchor))
        else:
            self.pts[val] = min(old, float(anchor))


class Leader:
    """Hinweislinie: kind 'circle' (radial an einen Kreis, circle = (h, v, r)), 'arc' (Pfeil auf eine Rundung, Richtung prefer),
    'dot' (Punkt auf eine Flaeche)."""

    def __init__(self, view, at, text, kind='circle', circle=None, prefer=(1.0, 1.0)):
        self.view, self.at, self.text, self.kind = view, (float(at[0]), float(at[1])), text, kind
        self.circle, self.prefer = circle, prefer


class Angle:
    """Winkelmaß in einer Ansicht: Scheitel c (h, v), von a0 nach a1 (Grad, gegen den Uhrzeigersinn), Text; legs: Schenkel zeichnen
    ('center' = Strich-Punkt, 'thin' = duenn, None = liegen schon als Kanten da)."""

    def __init__(self, view, c, a0, a1, text, legs='thin', radii=None, fit=None, optional=False):
        self.view, self.c, self.a0, self.a1, self.text, self.legs = view, (float(c[0]), float(c[1])), a0, a1, text, legs
        self.radii = radii                                # [(Modell-mm, Blatt-mm dazu), ...] - Bogenradien zur Auswahl
        self.fit = fit                                    # Laenge der Schenkel (Modell): Bogen innerhalb der Kanten
        self.optional = optional                          # Hilfsmaß: darf fehlen, wenn kein Platz ist


class Lin:
    """Durchmesser als Längenmaß quer über eine runde Form in ihrer Längsansicht (Drehteile): Kandidaten [((h0, v0), (h1, v1))],
    Text; fallback = Hinweislinie an den Kreis, wenn nirgends Platz ist."""

    def __init__(self, view, cands, text, fallback):
        self.view, self.cands, self.text, self.fallback = view, cands, text, fallback


LONG_VIEW = {0: 'front', 2: 'front', 1: 'top'}             # Achse -> Ansicht, in der sie in der Bildebene liegt


def _ext(vals, side):
    return float(np.min(vals)) if side in ('bottom', 'left') else float(np.max(vals))


class TableNote:
    """Tabelle in den Allgemeinangaben ueber dem Schriftfeld (Verzahnungsdaten nach DIN 3966 / ISO 2203, seit 0.112.4).
    head = Spaltenkoepfe der Werte, rows = [(Benennung, Zeichen, Wert, ...)], text = dieselben Angaben als Textzeilen (info / MCP)."""

    def __init__(self, title, head, rows, text):
        self.title, self.head, self.rows, self.text = title, tuple(head), [tuple(r) for r in rows], list(text)

    def __eq__(self, other):
        return isinstance(other, TableNote) and (self.title, self.head, self.rows) == (other.title, other.head, other.rows)

    def __hash__(self):
        return hash((self.title, self.head, tuple(self.rows)))


def note_texts(notes):
    """Allgemeinangaben als Text (Tabellen als ihre Textzeilen)."""
    out = []
    for n in notes:
        out.extend(n.text if isinstance(n, TableNote) else [n])
    return out


def _gv(v, unit=''):
    return (num(v) + unit) if isinstance(v, (int, float)) else str(v)


def _gear_rows(z, mn, al, beta, hand, b, internal=False):
    """Zeilen einer Stirnrad-Verzahnung (HoneyCAD: Kopfhoehe m, Fusshoehe 1,25 m, ohne Profilverschiebung)."""
    mt = mn / math.cos(math.radians(beta))
    d = mt * z
    da, df = (d - 2.0 * mn, d + 2.5 * mn) if internal else (d + 2.0 * mn, d - 2.5 * mn)
    rows = [(T('Zähnezahl'), 'z', str(int(z))), (T('Normalmodul') if beta else T('Modul'), 'mn' if beta else 'm', num(mn)),
            (T('Eingriffswinkel'), 'α', num(al) + '°')]
    if beta:
        rows.append((T('Schrägungswinkel'), 'β', '%s° %s' % (num(beta), T('rechts') if hand == 'r' else T('links'))))
    rows += [(T('Profilverschiebung'), 'x', '0'), (T('Teilkreis-Ø'), 'd', num(d)),
             (T('Kopfkreis-Ø (innen)') if internal else T('Kopfkreis-Ø'), 'da', num(da)),
             (T('Fußkreis-Ø (außen)') if internal else T('Fußkreis-Ø'), 'df', num(df)), (T('Zahnbreite'), 'b', num(b))]
    return rows, d, da, df


def _table(title, rows, head=('',)):
    txt = '%s: %s' % (title, '; '.join('%s %s = %s' % (r[0], r[1], ' / '.join(r[2:])) if r[1] else '%s %s' % (r[0], ' / '.join(r[2:]))
                                      for r in rows))
    return TableNote(title, head, rows, [txt])


def gear_tables(d, name):
    """Verzahnungsdaten eines Mechanik-Generators (normierte Einstellungen d) -> [TableNote] (ohne Planetengetriebe-Einzelrad)."""
    from . import gearcalc as gc
    st = d['style']
    out = []
    hand = d.get('hand', 'r')
    if st == 'planet':
        mn, al = float(d['module']), float(d['alpha'])
        beta = 0.0 if d['tooth'] == 'spur' else float(d['helix'])
        zs, zp = int(d['z_sun']), int(d['z_planet'])
        ot = 'l' if hand == 'r' else 'r'
        rs, ds, _a, _f = _gear_rows(zs, mn, al, beta, hand, float(d['width']))
        rp, dp, _a, _f = _gear_rows(zp, mn, al, beta, ot, float(d['width']))
        rr, dr, _a, _f = _gear_rows(zs + 2 * zp, mn, al, beta, ot, float(d['width']), internal=True)
        rows = [(r0[0], r0[1], r0[2], r1[2], r2[2]) for r0, r1, r2 in zip(rs, rp, rr)]
        rows.append((T('Achsabstand Sonne – Planet'), 'a', num((ds + dp) / 2.0), '', ''))
        rows.append((T('Anzahl Planeten'), '', str(int(d.get('planets', 3))), '', ''))
        if d['tooth'] == 'herring':
            rows.append((T('Pfeilverzahnung'), '', T('ja'), T('ja'), T('ja')))
        out.append(_table(T('Verzahnungsdaten „%s“') % name, rows, (T('Sonne'), T('Planet'), T('Hohlrad'))))
    elif st == 'screwgear':
        b1 = float(d['helix'])
        b2 = float(d['shaft']) - b1
        r1, d1, _a, _f = _gear_rows(int(d['z1']), float(d['module']), float(d['alpha']), b1, hand, float(d['width']))
        r2, d2, _a, _f = _gear_rows(int(d['z2']), float(d['module']), float(d['alpha']), b2, hand, float(d.get('width2') or d['width']))
        if d.get('mate', True):
            rows = [(a[0], a[1], a[2], b[2]) for a, b in zip(r1, r2)]
            rows += [(T('Achswinkel'), 'Σ', num(d['shaft']) + '°', ''), (T('Achsabstand'), 'a', num((d1 + d2) / 2.0), '')]
            out.append(_table(T('Verzahnungsdaten „%s“') % name, rows, (T('Rad 1'), T('Rad 2'))))
        else:
            out.append(_table(T('Verzahnungsdaten „%s“') % name, r1 + [(T('Gegenrad (Achswinkel %s°)') % num(d['shaft']), 'z2',
                                                                         str(int(d['z2'])))]))
    elif st == 'worm':
        m, z1, z2, d1 = float(d['module']), int(d['starts']), int(d['z_wheel']), float(d['d_worm'])
        gam = math.degrees(math.atan(m * z1 / d1))
        d2 = m * z2
        b2 = float(d['width'])
        lim = 2.0 * 0.96 * (d1 / 2.0 + 1.25 * m)
        b2 = min(b2, lim)
        rows = [(T('Zähnezahl / Gangzahl'), 'z', str(z1), str(z2)), (T('Axialmodul'), 'mx', num(m), num(m)),
                (T('Eingriffswinkel'), 'α', num(d['alpha']) + '°', num(d['alpha']) + '°'),
                (T('Mittenkreis- / Teilkreis-Ø'), 'd', num(d1), num(d2)), (T('Kopfkreis-Ø'), 'da', num(d1 + 2 * m), num(d2 + 2 * m)),
                (T('Fußkreis-Ø'), 'df', num(d1 - 2.5 * m), num(d2 - 2.5 * m)),
                (T('Steigungswinkel'), 'γ', '%s° %s' % (num(gam), T('rechts') if hand == 'r' else T('links')), ''),
                (T('Steigung'), 'pz', num(gc.PI * m * z1), ''), (T('Länge / Radbreite'), 'b', num(d['length']), num(b2)),
                (T('Achsabstand'), 'a', num((d1 + d2) / 2.0), ''), (T('Übersetzung'), 'i', '%s : 1' % num(z2 / float(z1)), '')]
        which = d.get('parts', 'both')
        if which in ('worm', 'wheel'):                   # nur ein Teil: nur seine Spalte (+ Gegenstueck als Angabe)
            k = 2 if which == 'worm' else 3
            rows = [(r_[0], r_[1], r_[k] if len(r_) > k and r_[k] else r_[2]) for r_ in rows if not (k == 3 and r_[1] in ('γ', 'pz'))]
            out.append(_table(T('Verzahnungsdaten „%s“') % name, rows, (T('Schnecke') if which == 'worm' else T('Rad'),)))
        else:
            out.append(_table(T('Verzahnungsdaten „%s“') % name, rows, (T('Schnecke'), T('Rad'))))
    elif st == 'hypoid':
        zp, zg, m = int(d['z_pinion']), int(d['z_gear']), float(d['module'])
        rows = [(T('Zähnezahl'), 'z', str(zp), str(zg)), (T('Modul (außen)'), 'm', num(m), num(m)),
                (T('Eingriffswinkel'), 'α', num(d['alpha']) + '°', num(d['alpha']) + '°'),
                (T('Spiralwinkel'), 'βm', '%s° %s' % (num(d['spiral']), T('rechts') if hand == 'r' else T('links')), ''),
                (T('Achsversatz'), 'a', num(d['offset']), ''), (T('Teilkreis-Ø außen (Tellerrad)'), 'd2', '', num(m * zg)),
                (T('Übersetzung'), 'i', '%s : 1' % num(zg / float(zp)), '')]
        out.append(_table(T('Verzahnungsdaten „%s“') % name, rows, (T('Ritzel'), T('Tellerrad'))))
    elif st == 'rack':
        mn, n = float(d['module']), int(d['teeth'])
        beta = float(d['helix']) if d.get('tooth', 'spur') != 'spur' else 0.0
        mt = mn / math.cos(math.radians(beta))
        rows = [(T('Modul'), 'm', num(mn)), (T('Zähnezahl'), 'z', str(n)), (T('Teilung'), 'p', num(gc.PI * mt)),
                (T('Eingriffswinkel'), 'α', num(d['alpha']) + '°')]
        if beta:
            rows.append((T('Schrägungswinkel'), 'β', '%s° %s' % (num(beta), T('rechts') if hand == 'r' else T('links'))))
        rows += [(T('Länge'), 'l', num(n * gc.PI * mt)), (T('Höhe (Rücken bis Kopf)'), 'h', num(2.25 * mn + float(d['base']))),
                 (T('Zahnbreite'), 'b', num(d['width']))]
        out.append(_table(T('Verzahnungsdaten „%s“') % name, rows))
        if d.get('mate'):
            rr, _d, _a, _f = _gear_rows(int(d['z_pinion']), mn, float(d['alpha']), beta, 'l' if hand == 'r' else 'r', float(d['width']))
            out.append(_table(T('Ritzel zu „%s“') % name, rr))
    elif st in ('pulley', 'belt'):
        from . import beltcalc as bc
        pr = bc.PROFILES.get(d.get('profile'), None)
        if pr is not None:
            p = float(pr['p'])
            if st == 'pulley' or d.get('form') == 'two':
                z1 = int(d['z1'])
                rp = z1 * p / (2.0 * gc.PI)
                rows = [(T('Profil'), '', str(pr['name'])), (T('Zähnezahl'), 'z', str(z1)), (T('Teilung'), 'p', num(p)),
                        (T('Wirk-Ø'), 'dw', num(2 * rp)), (T('Außen-Ø'), 'da', num(2 * (rp - pr['u']))),
                        (T('Zahnbereich breit'), 'b', num(float(d['width']) + 1.0)), (T('Bordscheiben'), '', str(int(d.get('flanges', 2))))]
                out.append(_table(T('Zahnriemenscheibe „%s“') % name, rows))
            if st == 'belt' or d.get('mate'):
                zb = int(d.get('zb', 0))
                if zb:
                    rows = [(T('Profil'), '', str(pr['name'])), (T('Zähnezahl'), 'z', str(zb)), (T('Teilung'), 'p', num(p)),
                            (T('Länge'), 'l', num(zb * p)), (T('Breite'), 'b', num(d['width'])), (T('Dicke'), 'h', num(pr['H']))]
                    out.append(_table(T('Zahnriemen „%s“') % name, rows))
    return out


class Dimensioner:
    """Sammelt Ketten, Hinweise, Mittellinien, Winkel und Allgemeinangaben aus dem Aufbau (members) und den Linien."""

    def __init__(self, mems, roots, lines, box=None):
        self.mems, self.roots, self.lines = mems, roots, lines
        self.V = {}
        for v in ORTHO:
            self.V[v] = {}
            for c in ('vis', 'hid'):
                pts = [p for pl in lines[v].get(c, ()) for p in pl]
                self.V[v][c] = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        # Pruefpunkte je Richtung k: Enden der Linienzuege (gerade Kanten, Ecken) und Extrempunkte von Kurven entlang k -
        # ein Kreis, der eine Hoehe nur schraeg durchlaeuft, zaehlt dort nicht als Kante (Fehler am Nachbau "Zaehe Rampe")
        self.Q = {}
        for v in ORTHO:
            self.Q[v] = {}
            for c in ('vis', 'hid'):
                acc = {0: [], 1: []}
                for pl in lines[v].get(c, ()):
                    P = np.asarray(pl, dtype=np.float64).reshape(-1, 2)
                    if not len(P):
                        continue
                    for k in (0, 1):
                        acc[k].append(P[[0, -1]])
                        if len(P) > 2:
                            a_, b_, c_ = P[:-2, k], P[1:-1, k], P[2:, k]
                            ext = (a_ - b_) * (c_ - b_) >= -1e-12
                            if ext.any():
                                acc[k].append(P[1:-1][ext])
                self.Q[v][c] = {k: (np.concatenate(acc[k]) if acc[k] else np.zeros((0, 2))) for k in (0, 1)}
        self.bnd = {v: bounds_of(lines[v]) for v in ORTHO}
        b = self.bnd
        if box is not None and len(box) == 6:
            mn, mx = np.array(box[:3], dtype=np.float64), np.array(box[3:], dtype=np.float64)
        else:
            mn = np.array([b['top'][0][0], b['top'][0][1], b['front'][0][1]])
            mx = np.array([b['top'][1][0], b['top'][1][1], b['front'][1][1]])
        # exakte Huelle (Kreise der Linien sind unterteilt: ihre aeussersten Punkte liegen bis 0,002 mm innen)
        self.ext = (mn, mx)
        D = mx - mn                                       # Maßstab, mit dem das Teil voraussichtlich auf A4 passt (fuer enge Ketten)
        self.s_est = next((q for q in SCALES if (D[0] + D[1]) * q <= 190.0 and (D[2] + D[1]) * q <= 120.0), SCALES[-1])
        self.chains, self.leaders, self.centers, self.axes, self.notes = {}, [], [], [], []
        self.angles, self.pcircles = [], []
        self.covered = set()                              # Weltachsen, deren Gesamtmaß schon ein Durchmesser angibt
        self.mid_cov = {}                                 # ... und die Mitte dort (Welt)
        self.symlines = []                                # (Ansicht, k, Wert): durchgehende Symmetrielinien
        self.lins = []                                    # Durchmesser als Längenmaß (Drehteile)
        self.circ_done = set()                            # Kreise, die schon einen Durchmesser tragen
        self.S = {}                                       # sichtbare Strecken je Ansicht (Abstand Punkt - Linie)
        for v in ORTHO:
            A_, B_ = [], []
            for pl in lines[v].get('vis', ()):
                for a, b in zip(pl[:-1], pl[1:]):
                    A_.append(a)
                    B_.append(b)
            self.S[v] = (np.asarray(A_, dtype=np.float64).reshape(-1, 2), np.asarray(B_, dtype=np.float64).reshape(-1, 2))

    def near_vis(self, view, q):
        """Abstand des Punkts q (h, v) zur naechsten sichtbaren Kante der Ansicht."""
        A_, B_ = self.S[view]
        if not len(A_):
            return INF
        d = B_ - A_
        L2 = (d * d).sum(1)
        t = np.clip(((np.asarray(q) - A_) * d).sum(1) / np.where(L2 > 0, L2, 1.0), 0.0, 1.0)
        P = A_ + t[:, None] * d
        return float(np.min(np.hypot(P[:, 0] - q[0], P[:, 1] - q[1])))

    # ------------------------------------------------------------ Hilfen
    def probe(self, view, k, val, rng=None):
        """Andere Koordinate der Linienpunkte der Ansicht, deren Koordinate k (0 = h, 1 = v) gleich val ist (sichtbare zuerst)."""
        for c in ('vis', 'hid'):
            P = self.Q[view][c][k]
            if not len(P):
                continue
            m = np.abs(P[:, k] - val) <= TOL
            if rng is not None:
                m &= (P[:, 1 - k] >= rng[0] - TOL) & (P[:, 1 - k] <= rng[1] + TOL)
            if m.any():
                return P[m, 1 - k]
        return None

    def view_range(self, view, k):
        """Bereich des Teils in der Ansicht entlang k (aus der exakten Huelle)."""
        ax = _axes(view)[k]
        mn, mx = self.ext
        i = int(np.argmax(np.abs(ax)))
        a, b = mn[i] * ax[i], mx[i] * ax[i]
        return min(a, b), max(a, b)

    def chain(self, view, side):
        key = (view, side)
        if getattr(self, '_mute', False):                # Merkmal eines gedrehten Teils: Lage steht auf dem Zusatzblatt
            return Chain(view, side, False)
        ch = self.chains.get(key)
        if ch is None:
            ch = Chain(view, side, key in PRIMARY.values())
            k = 0 if side in ('top', 'bottom') else 1
            b = self.bnd[view]
            for val in self.view_range(view, k):
                o = self.probe(view, k, val)
                an = _ext(o, side) if o is not None else (b[0][1 - k] if side in ('bottom', 'left') else b[1][1 - k])
                ch.add(val, an)
            self.chains[key] = ch
        return ch

    def edge(self, ax, val, m=None, second=True):
        """Kante bei Weltkoordinate val (Achse ax) in die Kette der Hauptansicht (sonst Nebenansicht) - nur wenn dort eine Linie liegt.
        -> True, wenn eingetragen."""
        for view, side in ((PRIMARY[ax], SECOND[ax]) if second else (PRIMARY[ax],)):
            k = 0 if side in ('top', 'bottom') else 1
            vv = val * _vsign(view, k, ax)
            rng = None
            if m is not None:
                lo, hi = m.view_extent(view)
                rng = (lo[1 - k], hi[1 - k])
            o = self.probe(view, k, vv, rng)
            if o is not None:
                self.chain(view, side).add(vv, _ext(o, side))
                return True
        return False

    def put_center(self, view, h, v, r, whole=False):
        """Mitte (h, v) einer runden Form in die beiden Ketten ihrer Kreisansicht (Maßhilfslinie ab dem Kreisrand). whole: der Kreis
        ist der Umriss des Teils in dieser Richtung (Mitte und Gesamtmaß folgen aus dem Durchmesser) -> nicht eintragen."""
        (vh, sh_), (vv_, sv_) = CSIDES[view]
        for k, (cv, cs), val, an in ((0, (vh, sh_), h, v - r if sh_ == 'bottom' else v + r),
                                     (1, (vv_, sv_), v, h - r if sv_ == 'left' else h + r)):
            lo, hi = self.view_range(view, k)
            ax = CHAIN_AXIS[(cv, cs)]
            if whole and abs(val - r - lo) < 1e-6 and abs(val + r - hi) < 1e-6:
                self.covered.add(ax)
                self.mid_cov[ax] = (lo + hi) / 2.0 * _vsign(view, k, ax)
                continue
            if ax in self.mid_cov and abs(val * _vsign(view, k, ax) - self.mid_cov[ax]) < 1e-6:
                continue                                  # mittig in einem runden Umriss (gleiche Mittellinie): folgt aus dem Ø
            self.chain(cv, cs).add(val, an)

    def simplify(self):
        """Enge symmetrische Ketten (z. B. Rippe 7,5 breit mittig, Bohrungen auf der Mitte): der Punkt auf der Mitte entfaellt, eine
        durchgehende Mittellinie (Symmetrielinie) zeigt die Lage - wie in der Werkstattzeichnung ueblich."""
        for key, ch in self.chains.items():
            vals = sorted(ch.pts)
            if len(vals) < 5:
                continue
            lo, hi = vals[0], vals[-1]
            mid = (lo + hi) / 2.0
            mids = [v for v in vals if abs(v - mid) < 1e-6]
            if not mids:
                continue
            if not all(any(abs((2.0 * mid - v) - w) < 1e-6 for w in vals) for v in vals):
                continue
            gap = min(abs(v - mid) for v in vals if abs(v - mid) >= 1e-6)
            if gap * self.s_est >= dw.text_width(num(gap), TXT) + 1.0:
                continue                                  # die Zahl passt zwischen die Maßhilfslinien: Kette bleibt vollstaendig
            del ch.pts[mids[0]]
            self.symlines.append((key[0], 0 if ch.axis == 'h' else 1, mid))

    def drop_covered(self):
        """Ketten ohne Zwischenmaß, deren Gesamtmaß ein Durchmesser schon angibt, entfallen (keine Doppelbemaßung)."""
        for key, ch in list(self.chains.items()):
            if len(ch.pts) <= 2 and CHAIN_AXIS[key] in self.covered:
                del self.chains[key]

    # ------------------------------------------------------------ Merkmale
    def run(self, grounds, selrs=()):
        self._main = set()
        if getattr(self, 'brief_rot', False):          # gedrehte Teile: nur der groesste Koerper je Teil in die Ketten (Rest: Zusatzblatt)
            best = {}
            for m in self.mems:
                if not m.hole and (m.top not in best or np.prod(m.size) > np.prod(best[m.top].size)):
                    best[m.top] = m
            self._main = {id(m) for m in best.values()}
        for ax in range(3):
            self.chain(*PRIMARY[ax])
        rounds = []
        for m in self.mems:
            self._mute = self._muted(m)
            circ_ok = m.axis() is not None and m.is_round() and (m.circular() or m.aligned())
            mech = m.kind == 'mesh' and isinstance((m.params or {}).get('mech'), str)
            if (m.kind == 'gear' or mech) and m.axis() == 2 and not m.aligned():   # um die eigene Achse gedreht: bleibt Zahnrad
                self.gear_prim(m) if m.kind == 'gear' else self.mech_part(m)
            elif m.is_poly() and m.aligned():
                self.poly_prism(m)
            elif circ_ok:
                self.round_member(m, rounds)
            elif not m.aligned():
                self.rotated(m)
                if mech:                                     # schraeg liegendes Generator-Teil: trotzdem die Angaben fuer den Nachbau
                    self.gen_note(m)
            elif m.kind in ('sphere', 'dome'):
                self.sphere(m)
            elif m.kind == 'torus':
                self.torus(m)
            elif m.kind == 'gear':
                self.gear_prim(m)
            elif m.kind == 'mesh' and isinstance((m.params or {}).get('mech'), str):
                self.mech_part(m)
            else:
                self.prism(m)
            if m.rnda and not m.hole:
                self.rounding(m)
        self._mute = False
        self.stacks(rounds)
        self.round_leaders(rounds)
        self.drop_covered()
        self.simplify()
        seen = set()
        for r_, st, g in grounds:
            t = (T('Alle Kanten gefast %s × 45°') if int(st) <= 0 else T('Alle Kanten gerundet R%s')) % num(r_)
            if len(grounds) > 1:
                t = '„%s“: %s' % (g.name, t)
            if t not in seen:
                seen.add(t)
                self.notes.append(t)
        self.selr_leaders(selrs)

    def selr_leaders(self, selrs):
        """Selektiv gerundete / gefaste Kanten (seit 0.112.4): je Teil und Maß EIN Hinweis "R2" bzw. "Fase 1 × 45°" (mit Anzahl der
        Kanten, z. B. "4× R2") an einer Stelle, an der die Kante als Punkt erscheint - dort ist die Rundung als Bogen bzw. die Fase als
        Schraege zu sehen; findet sich keine, steht die Angabe unter den Hinweisen."""
        for s in selrs:
            R, F = np.asarray(s['r'], dtype=np.float64), np.asarray(s['fase'], dtype=bool)
            for r, f in sorted({(round(float(a), 3), bool(b)) for a, b in zip(R, F)}):
                idx = np.nonzero((np.abs(R - r) < 5e-4) & (F == f))[0]
                n = _edge_count(s['p0'][idx], s['p1'][idx])
                txt = (T('Fase %s × 45°') if f else 'R%s') % num(r)
                if n > 1:
                    txt = '%d× %s' % (n, txt)
                if s.get('hole') or not self._selr_place(s['p0'][idx], s['p1'][idx], r, f, txt):
                    self.notes.append('„%s“: %s' % (s['name'], txt))

    def _selr_place(self, P0, P1, r, f, txt):
        """Hinweislinie an eine Kante, die in einer Ansicht als Punkt Q erscheint: der Bogen (Fase) liegt auf der Winkelhalbierenden
        der Ecke - gesucht ringsum in 24 Richtungen (auch gedrehte Ecken) im Abstand fuer 90-Grad-Ecken, dann etwas naeher/weiter."""
        D = P1 - P0
        L = np.linalg.norm(D, axis=1)
        ok = L > 1e-9
        if not ok.any():
            return False
        D, Mid = D[ok] / L[ok, None], 0.5 * (P0 + P1)[ok]
        cands = []
        for view in ORTHO:
            sc_ = np.abs(D @ np.asarray(VIEWS[view][0], dtype=np.float64))
            for i in np.argsort(-sc_)[:12]:
                if sc_[i] < 0.9:
                    break
                cands.append((float(sc_[i]), view, Mid[i]))
        cands.sort(key=lambda c: -c[0])
        tol = max(0.01, 0.05 * r)
        U = [np.array([math.cos(a), math.sin(a)]) for a in np.radians(np.arange(0.0, 360.0, 15.0))]
        for fac in ((0.7071, 0.5, 0.9) if f else (0.4142, 0.3, 0.55)):
            for _s, view, p in cands[:30]:
                Q = np.asarray(hv(view, p), dtype=np.float64)
                best = None
                for u in U:
                    q = Q - u * (fac * r)
                    dd = self.near_vis(view, q)
                    if dd < tol and (best is None or dd < best[0]):
                        best = (dd, q, u)
                if best is not None:
                    self.leaders.append(Leader(view, tuple(best[1]), txt, 'arc', None, (float(best[2][0]), float(best[2][1]))))
                    return True
        # sonst (Kante liegt z. B. vor der Schnittebene): auf die Kante selbst zeigen, wo sie in einer Ansicht als Linie zu sehen ist
        order = np.argsort(-L[ok])
        for view in ('top', 'front', 'left'):
            if view in (getattr(self, 'sections', None) or {}):
                continue
            ctr = np.asarray(hv(view, 0.5 * (self.ext[0] + self.ext[1])), dtype=np.float64)
            for i in order[:40]:
                Q = np.asarray(hv(view, Mid[i]), dtype=np.float64)
                if self.near_vis(view, Q) < max(0.01, 0.05 * r):
                    u = Q - ctr
                    u = u / max(float(np.linalg.norm(u)), 1e-9)
                    self.leaders.append(Leader(view, tuple(Q), txt, 'arc', None, (float(u[0]), float(u[1]))))
                    return True
        return False

    def hole_class(self, m):
        """Wirkung einer runden Bohrung entlang ihrer Achse: None (schneidet nichts), ('durch',), ('tief', Tiefe, Ende +1/-1),
        ('hohl', Ende +1/-1) (von dort bis in einen Hohlraum), ('innen', a, b) (beide Enden im Material) und der wirksame Bereich (a, b) auf der Achse."""
        a = m.axis()
        d = np.zeros(3)
        d[a] = 1.0
        lo, hi = m.extent()
        h0, h1 = lo[a], hi[a]
        r = min(m.size[0], m.size[1]) / 2.0
        others = [i for i in range(3) if i != a]
        probes = [m.c.copy()]
        for i in others:
            for sg in (1.0, -1.0):
                p = m.c.copy()
                p[i] += sg * 0.9 * r
                probes.append(p)
        cols = []
        for p in probes:
            p = p.copy()
            p[a] = 0.0
            C = column(self.roots, p, d, m)
            cols.append((sum(b - a_ for a_, b in _cap(C, h0, h1)), C))
        best = cols[0] if cols[0][0] > 1e-9 else max(cols, key=lambda t: t[0])   # Mitte zuerst (Tiefe auf der Achse gemessen)
        if best[0] <= 1e-9:
            return None, None
        C = best[1]
        cmin, cmax = C[0][0], C[-1][1]
        eff = (max(h0, cmin), min(h1, cmax))
        if h0 <= cmin + 1e-6 and h1 >= cmax - 1e-6:
            return ('durch',), eff

        def void(v):                                    # Ende in einem Hohlraum (zwischen Material) - an allen Messstellen
            for tot, cl in cols:
                if tot <= 1e-9:
                    continue
                if not (cl[0][0] < v - 1e-6 and v < cl[-1][1] - 1e-6) or any(a_ - 1e-6 <= v <= b + 1e-6 for a_, b in cl):
                    return False
            return True
        if h1 >= cmax - 1e-6:
            if void(h0):                                # bricht in eine Bohrung / Tasche durch (Fehler 0.111: "5,931 tief")
                return ('hohl', 1), (min(a_ for a_, b in C if a_ > h0), cmax)
            return ('tief', cmax - h0, 1), eff
        if h0 <= cmin + 1e-6:
            if void(h1):
                return ('hohl', -1), (cmin, max(b for a_, b in C if b < h1))
            return ('tief', h1 - cmin, -1), eff
        return ('innen', h0, h1), eff

    def round_member(self, m, rounds):
        a = m.axis()
        cview = CIRCLE_VIEW[a]
        r = m.diam() / 2.0 if m.circular() else max(m.size[0], m.size[1]) / 2.0
        lo, hi = m.extent()
        cls, eff = (None, (lo[a], hi[a]))
        if m.hole:
            cls, eff = self.hole_class(m)
            if cls is None:
                return
        ch_, cv_ = hv(cview, m.c)
        self.centers.append((cview, ch_, cv_, r, m))          # Mitte in die Ketten erst in round_leaders (Lochkreise ausgenommen)
        # Achse (Mittellinie) in den anderen Ansichten - ueber den wirksamen Bereich
        d = np.zeros(3)
        d[a] = 1.0
        p0, p1 = m.c.copy(), m.c.copy()
        p0[a], p1[a] = eff
        for view in ORTHO:
            if view != cview:
                self.axes.append((view, hv(view, p0), hv(view, p1), m))
        # Laenge entlang der Achse
        if not m.hole or m.kind == 'cone':
            for val in (lo[a], hi[a]):
                if not self.edge(a, val, m) and m.hole:
                    self._axis_point(a, val, m)
        elif cls[0] == 'innen':
            for val in (cls[1], cls[2]):
                if not self.edge(a, val, m):
                    self._axis_point(a, val, m)
        rounds.append((m, cls, cview, ch_, cv_, r))

    def _axis_point(self, a, val, m):
        """Achsen-Ende ohne Kante (z. B. Spitze eines Senkkegels): Maßhilfslinie ab dem Achsenpunkt."""
        view, side = PRIMARY[a]
        k = 0 if side in ('top', 'bottom') else 1
        p = m.c.copy()
        p[a] = val
        h, v = hv(view, p)
        self.chain(view, side).add((h, v)[k], (h, v)[1 - k])

    def round_text(self, m, cls):
        if m.is_poly():
            n = m.sides()
            t = '%d-%s Ø%s' % (n, T('Kant, Umkreis'), num(m.diam()))
            if not m.circular():
                t = '%d-%s %s × %s' % (n, T('Kant, Umkreis'), num(m.size[0]), num(m.size[1]))
            ang = self._poly_angle(m)
            if ang:
                t += ', %s %s°' % (T('Ecke bei'), num(ang))
        elif not m.circular():
            t = '%s %s × %s' % (T('Ellipse'), num(m.size[0]), num(m.size[1]))
        else:
            t = 'Ø%s' % num(m.diam())
        if m.hole and m.kind == 'cone':                          # Senkung: Kegelwinkel als Hilfsangabe
            ang = 2.0 * math.degrees(math.atan2(m.diam() / 2.0 * (1.0 - m.top_ratio()), m.size[2]))
            t = '%s %s (%s°)' % (T('Senkung'), t, num(ang))
        if m.hole and cls is not None and m.kind != 'cone':
            a = m.axis()
            if cls[0] == 'durch':
                t += ' ' + T('durch')
            elif cls[0] == 'tief':
                t += ', %s %s' % (num(cls[1]), T('tief'))
                if cls[2] != VIS_END[a]:
                    t += ' ' + T(FROM[(a, cls[2])])
            elif cls[0] == 'hohl':
                t += ', ' + T('bis in den Hohlraum')
                if cls[1] != VIS_END[a]:
                    t += ' ' + T(FROM[(a, cls[1])])
        return t

    def _poly_angle(self, m):
        """Winkel der ersten Ecke eines Vielecks in seiner Kreisansicht (0 = Ecke rechts auf der Waagerechten)."""
        a = m.axis()
        view = CIRCLE_VIEW[a]
        hx, vy = hv(view, m.R[:, 0])
        ang = math.degrees(math.atan2(vy, hx)) % (360.0 / m.sides())
        if abs(ang) < 1e-6 or abs(ang - 360.0 / m.sides()) < 1e-6:
            return 0.0
        return ang

    def _ckey(self, view, h, v, r):
        return (view, round(h, 5), round(v, 5), round(r, 5))

    def stacks(self, rounds):
        """Drehteile: mehrere runde Koerper auf EINER Achse, die sich beruehren -> Durchmesser als Längenmaß quer ueber jeden
        Absatz in der Längsansicht (statt vieler Hinweise auf konzentrische Kreise); Kegel: kleiner Ø als Hinweis an die Endflaeche."""
        info = {id(q[0]): q for q in rounds}
        for a, run in coaxial_runs(self.mems):
            view = LONG_VIEW[a]
            x_, y_ = _axes(view)
            k_ax = 0 if abs(x_[a]) > 0.5 else 1               # Achse liegt entlang h (0) oder v (1) der Ansicht
            for m in run:
                q = info.get(id(m))
                if q is None:
                    continue
                _m, cls, cview, ch_, cv_, r = q
                lo, hi = m.extent()
                if m.kind == 'cone':                          # grosser Ø = Nachbarabsatz (sonst Längenmaß), Spitze als Hinweis
                    tp = m.top_ratio()
                    sg = 1.0 if m.flip > 0 else -1.0
                    end = m.c + m.R[:, 2] * (m.size[2] / 2.0) * sg          # schmales Ende
                    base_r = r
                    if not any(abs(o.diam() / 2.0 - base_r) < 1e-6 for o in run if o is not m and o.kind != 'cone'):
                        cands = []
                        for f in (0.12, 0.2):
                            p = m.c - m.R[:, 2] * (m.size[2] / 2.0) * sg * (1.0 - 2 * f)
                            h, v = hv(view, p)
                            cands.append(((h, v - base_r), (h, v + base_r)) if k_ax == 0 else ((h - base_r, v), (h + base_r, v)))
                        txt = 'Ø%s' % num(m.diam())
                        self.lins.append(Lin(view, cands, txt, Leader(cview, (ch_ + r * 0.7071, cv_ + r * 0.7071), txt, 'circle',
                                                                      (ch_, cv_, r))))
                    if tp > 0:
                        rt = base_r * tp
                        h, v = hv(view, end)
                        out_ = np.array(hv(view, end)) - np.array(hv(view, m.c))
                        out_ = out_ / (np.linalg.norm(out_) or 1.0)
                        at = (h, v + rt) if k_ax == 0 else (h + rt, v)
                        pref = (out_[0] if k_ax == 0 else 1.0, 1.0 if k_ax == 0 else out_[1])
                        self.leaders.append(Leader(view, at, 'Ø%s' % num(2 * rt), 'arc', None, pref))
                        self.circ_done.add(self._ckey(cview, ch_, cv_, rt))
                    m.lin = True
                    self.circ_done.add(self._ckey(cview, ch_, cv_, r))
                    continue
                cands = []
                for f in (0.5, 0.3, 0.7, 0.15, 0.85):
                    p = m.c.copy()
                    p[a] = lo[a] + (hi[a] - lo[a]) * f
                    h, v = hv(view, p)
                    if k_ax == 0:
                        cands.append(((h, v - r), (h, v + r)))
                    else:
                        cands.append(((h - r, v), (h + r, v)))
                txt = 'Ø%s' % num(m.diam())
                fb = Leader(cview, (ch_ + r * 0.7071, cv_ + r * 0.7071), txt, 'circle', (ch_, cv_, r))
                self.lins.append(Lin(view, cands, txt, fb))
                m.lin = True
                self.circ_done.add(self._ckey(cview, ch_, cv_, r))

    def _circle_leader(self, view, at, text, circle, prefer=(1.0, 1.0)):
        key = self._ckey(view, circle[0], circle[1], circle[2])
        if key in self.circ_done:
            return
        self.circ_done.add(key)
        self.leaders.append(Leader(view, at, text, 'circle', circle, prefer))

    def _muted(self, m):
        """Merkmal eines gedrehten Teils, dessen Lage auf dem Zusatzblatt (Teil ungedreht) steht: nicht in die Ketten."""
        return bool(getattr(self, '_main', None)) and id(m) not in self._main and not m.aligned()

    def round_leaders(self, rounds):
        groups = {}
        later = []
        for (m, cls, cview, ch_, cv_, r) in rounds:
            t = self.round_text(m, cls)
            key = (cview, t, m.hole, m.kind == 'cone')
            groups.setdefault(key, []).append((m, cls, ch_, cv_, r))
        for (cview, t, hole, cone), lst in sorted(groups.items(), key=lambda kv: (kv[0][2], -max(q[4] for q in kv[1]))):
            pat = _bolt([(q[2], q[3]) for q in lst]) if len(lst) >= 3 else None
            n = len(lst)
            pre = ('%d× ' % n) if n > 1 else ''
            if pat is None:
                for q in lst:
                    self._mute = self._muted(q[0])
                    self.put_center(cview, q[2], q[3], q[4], whole=not hole and q[0].circular())
                    self._mute = False
            else:
                (pc, R, angs) = pat
                self.pcircles.append((cview, pc[0], pc[1], R))
                self._mute = all(self._muted(q[0]) for q in lst)
                self.put_center(cview, pc[0], pc[1], R)
                self._mute = False
                self.centers.append((cview, pc[0], pc[1], 0.0))
                # Lochkreis-Hinweis an eine freie Stelle des Kreises
                gaps = sorted(angs)
                mid = (gaps[0] + (gaps[1] if len(gaps) > 1 else gaps[0] + 360.0)) / 2.0
                self.leaders.append(Leader(cview, (pc[0] + R * math.cos(math.radians(mid)), pc[1] + R * math.sin(math.radians(mid))),
                                           '%s Ø%s' % (T('Lochkreis'), num(2 * R)), 'circle', (pc[0], pc[1], R)))
                step = 360.0 / n
                a0 = min(angs, key=lambda q: q % 360.0)
                Pv = self.V[cview]['vis']
                Rout = float(np.max(np.hypot(Pv[:, 0] - pc[0], Pv[:, 1] - pc[1]))) if len(Pv) else R
                if not any(abs(((a_ % 90.0) + 45.0) % 90.0 - 45.0) < 1e-6 for a_ in angs):
                    self.angles.append(Angle(cview, pc, 0.0, a0 % 360.0, '%s°' % num(a0 % 360.0), 'center',
                                             [(R * 1.18, 0.0), (Rout, 5.0), (Rout, 11.0), (Rout, 17.0)]))
                self.angles.append(Angle(cview, pc, a0 % 360.0, a0 % 360.0 + step, '%d× %s°' % (n, num(step)), 'center',
                                         [(R * 0.72, 0.0), (R * 1.18, 0.0), (Rout, 5.0), (Rout, 11.0), (Rout, 17.0)]))
            m, cls, ch_, cv_, r = max(lst, key=lambda q: (q[2] + q[3]))
            rest = [q for q in lst if not getattr(q[0], 'lin', False)]      # ohne Absaetze mit Längenmaß-Durchmesser
            if rest:
                mm, _c, h_, v_, rr = max(rest, key=lambda q: (q[2] + q[3]))
                if len(rest) > 1:                                          # einmal mit Anzahl; die anderen Kreise gelten als bemaßt
                    self.leaders.append(Leader(cview, (h_ + rr * 0.7071, v_ + rr * 0.7071), '%d× %s' % (len(rest), t), 'circle',
                                               (h_, v_, rr)))
                    for q in rest:
                        self.circ_done.add(self._ckey(cview, q[2], q[3], q[4]))
                else:
                    self._circle_leader(cview, (h_ + rr * 0.7071, v_ + rr * 0.7071), t, (h_, v_, rr))
            if m.kind == 'tube' or (m.kind == 'cylinder' and m.inner() > 0):
                ri = r * m.inner()
                later.append((cview, (ch_ - ri * 0.7071, cv_ + ri * 0.7071), pre + 'Ø%s' % num(2 * ri), (ch_, cv_, ri), (-1.0, 1.0)))
            if m.kind == 'cone' and m.top_ratio() > 0:
                ri = r * m.top_ratio()
                later.append((cview, (ch_ - ri * 0.7071, cv_ + ri * 0.7071), pre + 'Ø%s' % num(2 * ri), (ch_, cv_, ri), (-1.0, 1.0)))
        for args in later:                                  # Innen-/Oben-Kreise zuletzt: eine Bohrung gleicher Groesse ("durch") gewinnt
            self._circle_leader(*args)

    def sphere(self, m):
        r = m.size[0] / 2.0
        if m.kind == 'sphere':
            h, v = hv('top', m.c)
            self.put_center('top', h, v, r, whole=not m.hole and np.allclose(m.size, m.size[0]))
            h, v = hv('front', m.c)
            self.chain('front', 'left').add(v, h - r)
            for view in ORTHO:
                self.centers.append((view,) + hv(view, m.c) + (r,))
            if np.allclose(m.size, m.size[0]):
                t = 'SØ%s' % num(m.size[0])
            else:
                t = '%s %s × %s × %s' % (T('Ellipsoid'), num(m.size[0]), num(m.size[1]), num(m.size[2]))
            h, v = hv('front', m.c)
            self.leaders.append(Leader('front', (h + r * 0.7071, v + r * 0.7071), t, 'circle', (h, v, r)))
            return
        # Halbkugel: Mitte der Grundflaeche, Grundflaeche und Scheitel als Kanten
        lo, hi = m.extent()
        sg = 1.0 if m.flip > 0 else -1.0
        base = m.c - sg * m.R[:, 2] * (m.size[2] / 2.0)
        if m.axis() == 2:
            h, v = hv('top', base)
            self.put_center('top', h, v, r)
            self.centers.append(('top', h, v, r))
            for val in (lo[2], hi[2]):
                self.edge(2, val, m)
            if abs(m.size[2] - r) < 1e-6 and m.circular():
                t = 'SR%s' % num(r)
            else:
                t = '%s Ø%s, %s %s' % (T('Kuppel'), num(m.size[0]), num(m.size[2]), T('hoch'))
                if not m.circular():
                    t = '%s %s × %s, %s %s' % (T('Kuppel'), num(m.size[0]), num(m.size[1]), num(m.size[2]), T('hoch'))
            h, v = hv('front', base)
            top = (h + r * 0.7071, v + sg * m.size[2] * 0.7071)
            self.leaders.append(Leader('front', top, t, 'arc', None, (1.0, sg)))
        else:
            self.prism(m)

    def torus(self, m):
        k = max(0.001, min(0.95, float(m.params.get('inner', 0.5))))
        R, r = (1 + k) / 4.0 * m.size[0], (1 - k) / 4.0 * m.size[0]
        a = m.axis()
        if a is None:
            self.rotated(m)
            return
        view = CIRCLE_VIEW[a]
        h, v = hv(view, m.c)
        self.put_center(view, h, v, R + r)
        self.centers.append((view, h, v, R + r))
        lo, hi = m.extent()
        for val in (lo[a], hi[a]):
            self.edge(a, val, m)
        t = '%s Ø%s, %s Ø%s' % (T('Ring außen'), num(m.size[0]), T('Wulst'), num(2 * r))
        if abs(m.size[2] - 2 * r) > 1e-6:
            t += ', %s %s' % (num(m.size[2]), T('hoch'))
        self.leaders.append(Leader(view, (h + (R + r) * 0.7071, v + (R + r) * 0.7071), t, 'circle', (h, v, R + r)))

    def poly_prism(self, m):
        """Vieleck-Prisma (Zylinder / Rohr unter 16 Seiten): HoneyCAD streckt das Vieleck auf seine Groesse (geom.normalize) -
        darum keine Umkreis-Angabe, sondern Huelle und alle Ecken in den Ketten (so ist die Form fuer jeden eindeutig)."""
        lo, hi = m.extent()
        for ax in range(3):
            for val in (lo[ax], hi[ax]):
                self.edge(ax, val, m)
        n = m.sides()
        ring = [(0.5 * math.cos(2 * math.pi * i / n), 0.5 * math.sin(2 * math.pi * i / n)) for i in range(n)]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        cx, cy, wx, wy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)
        a = m.axis()
        for px, py in ring:
            loc = np.array([(px - cx) / wx * m.size[0], (py - cy) / wy * m.size[1], 0.0])
            w = m.c + m.R @ loc
            for ax in range(3):
                if ax != a:
                    self.edge(ax, float(w[ax]), m)
        view = CIRCLE_VIEW[a]
        self.centers.append((view,) + hv(view, m.c) + (0.0,))
        txt = '%d-%s' % (n, T('Kant'))
        if m.kind == 'tube' or m.inner() > 0:
            txt += ', %s %s × %s' % (T('innen gleiches Vieleck'), num(m.size[0] * m.inner()), num(m.size[1] * m.inner()))
        h, v = hv(view, m.c)
        self.leaders.append(Leader(view, (h + m.size[0] * 0.25, v), txt + ((' (%s)' % T('Loch')) if m.hole else ''), 'dot'))

    def _gear_axis(self, m, center, r_tip, r_pitch=None):
        """Mitte, Achse, Mittellinien und Teilkreis eines Zahnrads (Achse = eigene z-Achse, muss an einer Weltachse liegen)."""
        a = m.axis()
        if a is None:
            return None
        view = CIRCLE_VIEW[a]
        h, v = hv(view, center)
        self.centers.append((view, h, v, r_tip, m))
        if r_pitch:
            self.pcircles.append((view, h, v, r_pitch))
        lo, hi = m.extent()
        p0, p1 = np.array(center, dtype=np.float64), np.array(center, dtype=np.float64)
        p0[a], p1[a] = lo[a], hi[a]
        for vw in ORTHO:
            if vw != view:
                self.axes.append((vw, hv(vw, p0), hv(vw, p1), m))
                if r_pitch:                                # Teilkreislinie (ISO 2203) beidseits der Achse
                    x_, y_ = _axes(vw)
                    side = x_ if abs(x_[a]) < 0.5 else y_
                    for sg in (-1.0, 1.0):
                        q0, q1 = p0 + side * r_pitch * sg, p1 + side * r_pitch * sg
                        self.axes.append((vw, hv(vw, q0), hv(vw, q1), m))
        return view, h, v

    def gear_prim(self, m):
        """HoneyCAD-Zahnrad (Form "gear": Trapez-Zaehne, auf die Groesse gestreckt): Huelle in den Ketten, Achse, Formangaben."""
        self.prism(m)
        p = m.params
        n = max(5, int(p.get('teeth', 16)))
        dep = max(0.03, min(0.45, float(p.get('depth', 0.18))))
        bore = float(p.get('bore', 0.25) or 0.0)
        tw = float(p.get('twist', 0) or 0.0)
        A = 2 * math.pi / n
        pts = [(r * math.cos(k * A + dA * A), r * math.sin(k * A + dA * A)) for k in range(n)
               for dA, r in ((-0.30, 0.5 * (1 - dep)), (-0.15, 0.5), (0.15, 0.5), (0.30, 0.5 * (1 - dep)), (0.5, 0.5 * (1 - dep)))]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        kx, ky = 1.0 / (max(xs) - min(xs)), 1.0 / (max(ys) - min(ys))
        got = self._gear_axis(m, m.c, m.size[0] / 2.0)
        name = m.name
        if m.circular():                                # Kopf- / Fusskreis (Form auf die Groesse gestreckt: Zahnspitzen bei 0,5 * kx)
            rt = 0.5 * kx * m.size[0]
            rows = [(T('Zähnezahl'), 'z', str(n)), (T('Kopfkreis-Ø'), 'da', num(2 * rt)), (T('Fußkreis-Ø'), 'df', num(2 * rt * (1 - dep))),
                    (T('Zahnbreite'), 'b', num(m.size[2]))]
            if bore > 0.02:
                rows.append((T('Bohrung-Ø'), '', num(min(bore, 0.8) * (1 - dep) * kx * m.size[0])))
            if tw:
                rows.append((T('Verdrehung'), '', num(tw) + '°'))
            self.notes.append(TableNote(T('Zahnrad „%s“ (HoneyCAD-Form, Trapezzähne)') % name, ('',), rows, []))
        txt = T('Zahnrad (HoneyCAD-Form „gear“): %d Zähne, Zahnhöhe-Anteil %s, Bohrung-Anteil %s') % (n, num(dep), num(bore))
        if tw:
            txt += ', ' + T('Verdrehung %s°') % num(tw)
        if m.axis() == 2:                               # Lage der Zaehne (Zahn 0 bei 0°); bei gestreckter Form nicht periodisch
            txt += ', ' + T('Drehung um z %s°') % num(math.degrees(math.atan2(m.R[1, 0], m.R[0, 0])))
        self.notes.append('„%s“: %s' % (name, txt))
        if got:
            view, h, v = got
            self.leaders.append(Leader(view, (h, v + m.size[1] * 0.25 * (1 - dep)), T('Zahnrad, %d Zähne') % n, 'dot'))
            if bore > 0.02:
                rb = 0.5 * min(bore, 0.8) * (1 - dep)
                rx, ry = rb * kx * m.size[0], rb * ky * m.size[1]
                t = ('Ø%s' % num(2 * rx)) if abs(rx - ry) < 1e-6 else '%s %s × %s' % (T('Ellipse'), num(2 * rx), num(2 * ry))
                self._circle_leader(view, (h + rx * 0.7071, v + ry * 0.7071), t + ' (%s)' % T('32-Eck'), (h, v, rx))

    def mech_part(self, m):
        """Generator-Teil (Netz mit params['mech']): Huelle in den Ketten; Zahnraeder (Planetengetriebe: Sonne / Planet / Hohlrad)
        mit Achse, Teilkreis und Verzahnungsdaten; immer die Generator-Angaben fuer den Nachbau ueber MCP (add_generator)."""
        self.prism(m)
        d = self._mech_defn(m)
        if d is None:
            return
        st = d['style']
        c = m.c
        if getattr(m, 'tris', None) is not None and len(m.tris):
            c = self._centroid(m.tris)
        if st == 'planet' and d.get('parts') in ('sun', 'planet', 'ring'):
            part = d['parts']
            mn, al = float(d['module']), float(d['alpha'])
            beta = 0.0 if d['tooth'] == 'spur' else float(d['helix'])
            mt = mn / math.cos(math.radians(beta))
            zs, zp = int(d['z_sun']), int(d['z_planet'])
            z = {'sun': zs, 'planet': zp, 'ring': zs + 2 * zp}[part]
            dd = mt * z
            name = {'sun': T('Sonnenrad'), 'planet': T('Planetenrad'), 'ring': T('Hohlrad')}[part]
            if part == 'ring':
                r_out = dd / 2.0 + 1.25 * mn + float(d['wall'])
                got = self._gear_axis(m, c, r_out, dd / 2.0)
                line2 = T('Teilkreis Ø%s (Strich-Punkt), Außen-Ø %s, Zahnbreite %s') % (num(dd), num(2 * r_out), num(d['width']))
            else:
                da, df = dd + 2 * mn, dd - 2.5 * mn
                got = self._gear_axis(m, c, da / 2.0, dd / 2.0)
                line2 = T('Teilkreis Ø%s (Strich-Punkt), Kopfkreis Ø%s, Fußkreis Ø%s, Zahnbreite %s') % (num(dd), num(da), num(df),
                                                                                                      num(d['width']))
                if got:
                    view, h, v = got
                    self._circle_leader(view, (h + da / 2.0 * 0.7071, v + da / 2.0 * 0.7071), 'Ø%s' % num(da), (h, v, da / 2.0))
                    key = 'bore_sun' if part == 'sun' else 'bore_planet'
                    bd = float(d.get(key, 0) or 0)
                    if bd > 0:
                        form = d.get(key + '_f', 'round')
                        bt = ('Ø%s' % num(bd)) if form == 'round' else '%s %s' % (T({'hex': 'Sechskant SW', 'square': 'Vierkant SW'}.get(form, form)), num(bd))
                        if part == 'sun' and float(d.get('flat', 0) or 0) > 0:
                            bt += ', ' + T('Abflachung %s') % num(d['flat'])
                        self._circle_leader(view, (h - bd / 2.0 * 0.7071, v + bd / 2.0 * 0.7071), bt, (h, v, bd / 2.0), (-1.0, 1.0))
            hd = d.get('hand', 'r')
            if part != 'sun':                           # Planeten und Hohlrad laufen gegensinnig zur Sonne (gearcalc.planetary: -hs)
                hd = 'l' if hd == 'r' else 'r'
            ot = 'l' if hd == 'r' else 'r'
            if d['tooth'] == 'herring':                 # Pfeil: untere Haelfte des Generators (eigenes -z) in Richtung hd, obere gegensinnig
                ax = m.axis() if m.axis() is not None else 2
                halves = {0: ('linke', 'rechte'), 1: ('vordere', 'hintere'), 2: ('untere', 'obere')}[ax]
                neg, pos = (hd, ot) if m.R[ax, 2] > 0 else (ot, hd)          # Haelfte bei -Achse / +Achse der Welt (kopfueber: getauscht)
                sd = {'r': T('rechtssteigend'), 'l': T('linkssteigend')}
                kind_t = T('Pfeilverzahnung β = %s° (%s Hälfte %s, %s %s)') % (num(beta), T(halves[0]), sd[neg], T(halves[1]), sd[pos])
            elif d['tooth'] == 'helical':
                kind_t = T('schräg β = %s° (%s)') % (num(beta), T('rechts') if hd == 'r' else T('links'))
            else:
                kind_t = T('gerade')
            rows, _d0, _da, _df = _gear_rows(z, mn, al, beta, hd, float(d['width']), internal=(part == 'ring'))
            rows = [r_ for r_ in rows if r_[1] != 'β']
            rows.insert(3, (T('Verzahnung'), 'β' if beta else '', kind_t))
            if part == 'ring':
                rows.append((T('Außen-Ø'), 'D', num(2 * r_out)))
            self.notes.append(TableNote(T('Verzahnungsdaten „%s“') % name, ('',), rows,
                                        [T('Verzahnung „%s“: z = %d, m = %s, α = %s°, %s') % (name, z, num(mn), num(al), kind_t), line2]))
        else:
            for tb in gear_tables(d, m.name):
                if tb not in self.notes:
                    self.notes.append(tb)
            self._mech_single(m, d, c, st)
        self.gen_note(m, d)

    def _mech_single(self, m, d, c, st):
        """Generator mit nur EINEM runden Teil (Achse = z des Netzes): Achse, Teilkreis (Strich-Punkt), Kopfkreis-Ø, Bohrung."""
        from . import gearcalc as gc
        r_tip = r_p = None
        if st == 'screwgear' and not d.get('mate', True):
            b1 = float(d['helix'])
            mt = float(d['module']) / math.cos(math.radians(b1))
            r_p = mt * int(d['z1']) / 2.0
            r_tip = r_p + float(d['module'])
            bore = float(d.get('bore', 0) or 0)
        elif st == 'worm' and d.get('parts') == 'wheel':
            r_p = float(d['module']) * int(d['z_wheel']) / 2.0
            r_tip = r_p + float(d['module'])
            bore = float(d.get('bore_wheel', 0) or 0)
        elif st == 'pulley' and not d.get('mate'):
            from . import beltcalc as bc
            pr = bc.PROFILES.get(d.get('profile'))
            if pr is None:
                return
            r_p = int(d['z1']) * float(pr['p']) / (2.0 * gc.PI)
            r_tip = r_p - float(pr['u'])
            bore = float(d.get('bore', 0) or 0)
        elif st == 'planet' and d.get('parts') == 'all':
            self._gear_axis(m, c, 0.0)
            return
        else:
            return
        got = self._gear_axis(m, c, r_tip, r_p)
        if not got:
            return
        view, h, v = got
        self._circle_leader(view, (h + r_tip * 0.7071, v + r_tip * 0.7071), 'Ø%s' % num(2 * r_tip), (h, v, r_tip))
        if bore > 0:
            self._circle_leader(view, (h - bore / 2.0 * 0.7071, v + bore / 2.0 * 0.7071), 'Ø%s' % num(bore), (h, v, bore / 2.0), (-1.0, 1.0))

    @staticmethod
    def _mech_defn(m):
        """Einstellungen eines Generator-Teils (vervollstaendigt) oder None"""
        import json
        from . import mechgen as mg
        try:
            return None if mg.fremd(m) else mg.norm(json.loads(m.params['mech']))
        except Exception:  # noqa
            return None

    def gen_note(self, m, d=None):
        """Angaben fuer den Nachbau ueber MCP: Generator, abweichende Einstellungen und Drehlage - aufrecht nur um z (add_generator
        rotation_z), sonst X, Y, Z wie bei schraegen Formen (add_generator, danach update_object rotation); Mitte = Huelle."""
        from . import mechgen as mg
        d = d or self._mech_defn(m)
        if d is None:
            return
        st = d['style']
        d0 = mg.norm(mg.default(st))
        par = ', '.join('%s %s' % (k, num(v) if isinstance(v, float) else v) for k, v in sorted(d.items())
                        if k not in ('color', 'style') and d0.get(k) != v)
        R = m.R
        if R[2, 2] > 1.0 - 1e-9:                        # aufrecht: nur um die Hochachse gedreht
            rot_t = T('Drehung um z %s°') % num(math.degrees(math.atan2(R[1, 0], R[0, 0])))
        else:                                           # gekippt, liegend oder kopfueber
            from .geom import euler_from_matrix
            e = euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R))
            rot_t = '%s X %s°, Y %s°, Z %s°' % (T('gedreht'), num(e[0]), num(e[1]), num(e[2]))
            note = T('Drehungen: zuerst um X, dann Y, dann Z (Weltachsen); Maße der Lage ab Mitte des Teils')
            if note not in self.notes:
                self.notes.append(note)
        self.notes.append(T('HoneyCAD-Generator „%s“ (style %s): %s; %s, Mitte = Hülle') % (T(dict(mg.STYLES).get(st, st)), st,
                                                                                            par or T('Vorgabe'), rot_t))

    @staticmethod
    def _centroid(P):
        """Schwerpunkt eines geschlossenen Dreiecksnetzes (Punkte je 3 = ein Dreieck)."""
        Tr = np.asarray(P, dtype=np.float64).reshape(-1, 3, 3)
        v = np.einsum('ij,ij->i', Tr[:, 0], np.cross(Tr[:, 1], Tr[:, 2])) / 6.0
        V = float(v.sum())
        if abs(V) < 1e-12:
            return Tr.reshape(-1, 3).mean(0)
        return (v[:, None] * (Tr[:, 0] + Tr[:, 1] + Tr[:, 2]) / 4.0).sum(0) / V

    def prism(self, m):
        lo, hi = m.extent()
        for ax in range(3):
            for val in (lo[ax], hi[ax]):
                self.edge(ax, val, m)
        label = None
        if m.kind == 'box' and m.inner() > 0:
            ki = m.inner()
            label = '%s %s × %s' % (T('Vierkantrohr, innen'), num(ki * m.size[0]), num(ki * m.size[1]))
        elif m.kind == 'cone':                               # Vieleck-Kegel (unter 16 Seiten)
            label = '%d-%s' % (m.sides(), T('Kant-Kegel'))
            if m.top_ratio() > 0:
                label += ', %s %s × %s' % (T('oben'), num(m.size[0] * m.top_ratio()), num(m.size[1] * m.top_ratio()))
        elif m.kind in ('star', 'icosa', 'pyramid'):
            label = T(KIND_DE.get(m.kind, m.kind))
            if m.kind == 'star':
                label += ' %d %s' % (int(m.params.get('points', 5)), T('Zacken'))
        if label:
            view = 'top'
            h, v = hv(view, m.c)
            self.leaders.append(Leader(view, (h, v), label + (' (%s)' % T('Loch') if m.hole else ''), 'dot'))
        if m.kind in ('wedge', 'roof'):
            self.slope(m)

    def slope(self, m):
        """Neigungswinkel von Keil / Dach als Hilfsmaß in der Ansicht, in der das Profil (lokal x-z) zu sehen ist."""
        ny = m.R[:, 1]
        view = {0: 'left', 1: 'front', 2: 'top'}[int(np.argmax(np.abs(ny)))]
        hx, hz = m.size[0] / 2.0, m.size[2] / 2.0
        if m.kind == 'wedge':
            A, B, C = (-hx, -hz), (hx, -hz), (hx, hz)
        else:
            A, B, C = (-hx, -hz), (hx, -hz), (0.0, hz)
        W = [m.c + m.R @ np.array([p[0], 0.0, p[1]]) for p in (A, B, C)]
        Pa, Pb, Pc = (np.array(hv(view, w)) for w in W)
        a0 = math.degrees(math.atan2(*(Pb - Pa)[::-1]))
        a1 = math.degrees(math.atan2(*(Pc - Pa)[::-1]))
        dlt = (a1 - a0 + 540.0) % 360.0 - 180.0
        ang = math.degrees(math.atan2(2 * hz, (2 * hx if m.kind == 'wedge' else hx)))
        if dlt < 0:
            a0 = a1
        fit = min(float(np.linalg.norm(Pb - Pa)), float(np.linalg.norm(Pc - Pa)))
        self.angles.append(Angle(view, tuple(Pa), a0, a0 + abs(dlt), '(%s°)' % num(ang), None, fit=fit, optional=True))

    def rotated(self, m):
        """Schraeg gedrehte Form: Mitte in die Ketten der Ansicht, in der die Drehung zu sehen ist, Mittelkreuze, Winkelmaß
        (Drehung um eine Weltachse) und Größe am Hinweis; entlang der Drehachse die echten Kanten."""
        ax = None
        for i in range(3):                                       # Drehung nur um EINE Weltachse: lokale Achse i = Weltachse i
            if abs(abs(m.R[i, i]) - 1.0) < 1e-9:
                ax = i
        cls = None
        if m.hole and ax is not None and m.axis() == ax:
            cls, _eff = self.hole_class(m)
            if cls is None:
                return
        if ax is not None:
            view = CIRCLE_VIEW[ax]
            h, v = hv(view, m.c)
            (vh, sh_), (vv_, sv_) = CSIDES[view]
            self.chain(vh, sh_).add(h, v)
            self.chain(vv_, sv_).add(v, h)
            if cls is None:
                lo, hi = m.extent()
                for val in (lo[ax], hi[ax]):
                    self.edge(ax, val, m)
        else:
            for view, side, k in (('top', 'bottom', 0), ('top', 'left', 1), ('front', 'left', 1)):
                h, v = hv(view, m.c)
                self.chain(view, side).add((h, v)[k], (h, v)[1 - k])
        for view in ORTHO:
            self.centers.append((view,) + hv(view, m.c) + (0.0,))
        kind = T(KIND_DE.get(m.kind, m.kind))
        s = m.size
        hole = (' (%s)' % T('Loch')) if m.hole else ''
        if cls is not None and cls[0] == 'durch':
            hole = ' ' + T('durch')
        elif cls is not None and cls[0] == 'tief':
            hole = ', %s %s' % (num(cls[1]), T('tief')) + ('' if cls[2] == VIS_END[ax] else ' ' + T(FROM[(ax, cls[2])]))
        elif cls is not None and cls[0] == 'hohl':
            hole = ', ' + T('bis in den Hohlraum') + ('' if cls[1] == VIS_END[ax] else ' ' + T(FROM[(ax, cls[1])]))
        if ax is not None:
            view = CIRCLE_VIEW[ax]
            loc = [i for i in range(3) if i != ax]               # lokale Achsen in der Bildebene
            rnd = m.kind in ROUND_KINDS and (m.is_round() or m.is_poly())
            if m.is_poly() and ax == 2:                          # Vieleck um die eigene Achse gedreht: Huelle vor der Drehung
                lead = 0
                txt = '%d-%s %s × %s (%s), %s %s' % (m.sides(), T('Kant'), num(s[0]), num(s[1]), T('Hülle ungedreht'), T('Länge'),
                                                    num(s[2]))
            elif rnd and ax == 2:                                # um die eigene Achse gedreht (Ellipse)
                lead = 0 if s[0] >= s[1] else 1
                txt = '%s %s × %s, %s %s' % (T('Ellipse'), num(s[lead]), num(s[1 - lead]), T('Länge'), num(s[2]))
            elif rnd:                                            # Achse der runden Form liegt schraeg in der Bildebene
                lead = 2
                txt = ('%s Ø%s, %s %s' % (kind, num(s[0]), T('Länge'), num(s[2]))) if m.circular() else \
                    ('%s %s × %s, %s %s' % (kind, num(s[0]), num(s[1]), T('Länge'), num(s[2])))
                if m.kind == 'cone':
                    txt += ', %s Ø%s' % (T('Spitze') if m.top_ratio() <= 0 else T('oben'), num(s[0] * m.top_ratio()))
            else:
                lead = max(loc, key=lambda i: s[i])
                oth = [i for i in loc if i != lead][0]
                if cls is not None and m.kind == 'box':         # Durchbruch / Tasche: Tiefe steht hinten dran
                    txt = '%s %s × %s' % (T('Rechteck'), num(s[lead]), num(s[oth]))
                else:
                    txt = '%s %s × %s × %s' % (kind, num(s[lead]), num(s[oth]), num(s[ax]))
            dh, dv = hv(view, m.R[:, lead])
            ang = math.degrees(math.atan2(dv, dh))
            if m.kind in ('box', 'cylinder', 'tube') and not m.is_poly():
                ang = (ang + 90.0) % 180.0 - 90.0                 # symmetrische Formen: Richtung egal
            c = hv(view, m.c)
            self.angles.append(Angle(view, c, min(0.0, ang), max(0.0, ang), '%s°' % num(abs(ang)), 'center'))
            self.leaders.append(Leader(view, c, txt + hole, 'dot'))
        else:
            from .geom import euler_from_matrix
            R0 = m.R.copy()
            e = euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R0))
            if m.kind in ROUND_KINDS and m.is_round() and m.circular():
                size_t = '%s Ø%s, %s %s' % (kind, num(s[0]), T('Länge'), num(s[2]))
            else:
                size_t = '%s %s × %s × %s' % (kind, num(s[0]), num(s[1]), num(s[2]))
            txt = '%s, %s X %s°, Y %s°, Z %s°' % (size_t, T('gedreht'), num(e[0]), num(e[1]), num(e[2]))
            self.leaders.append(Leader('top', hv('top', m.c), txt + (' (%s)' % T('Loch') if m.hole else ''), 'dot'))
            note = T('Drehungen: zuerst um X, dann Y, dann Z (Weltachsen); Maße der Lage ab Mitte des Teils')
            if note not in self.notes:
                self.notes.append(note)

    def edge_state(self, m, r):
        """Eigene Kanten einer gerundeten Grundform: wie viele liegen frei, wie viele stecken im Nachbarteil (der Bereich, den die
        Rundung wegnimmt, ist dort mit fremdem Material gefuellt)? -> (frei, verdeckt). Quader und runde Formen; sonst alle frei."""
        loc = []                                         # (Punkt, Normale 1, Normale 2) je Kanten-Messpunkt, lokal
        hx, hy, hz = m.size / 2.0
        if m.kind == 'box' and m.inner() <= 0:
            h = (hx, hy, hz)
            for ax in range(3):
                o1, o2 = [i for i in range(3) if i != ax]
                for s1 in (-1.0, 1.0):
                    for s2 in (-1.0, 1.0):
                        pts = []
                        for f in (0.2, 0.5, 0.8):
                            p = np.zeros(3)
                            p[ax] = -h[ax] + 2 * h[ax] * f
                            p[o1], p[o2] = s1 * h[o1], s2 * h[o2]
                            n1, n2 = np.zeros(3), np.zeros(3)
                            n1[o1], n2[o2] = s1, s2
                            pts.append((p, n1, n2))
                        loc.append(pts)
        elif m.kind in ROUND_KINDS and m.is_round() and m.kind != 'cone':
            rims = [(1.0, 1.0)]
            if m.inner() > 0:
                rims.append((m.inner(), -1.0))
            for k_, sgn in rims:
                for sz in (-1.0, 1.0):
                    pts = []
                    for i in range(8):
                        t = 2 * math.pi * i / 8.0
                        cx, cy = math.cos(t), math.sin(t)
                        pts.append((np.array([k_ * hx * cx, k_ * hy * cy, sz * hz]), sgn * np.array([cx, cy, 0.0]), np.array([0.0, 0.0, sz])))
                    loc.append(pts)
        else:
            return 1, 0
        free = buried = 0
        for pts in loc:
            cov = 0
            for p, n1, n2 in pts:
                b = -(n1 + n2)
                b = b / (np.linalg.norm(b) or 1.0)
                q = m.c + m.R @ (p + b * 0.25 * r)
                iv = column(self.roots, q, np.array([0.0, 0.0, 1.0]), m)
                cov += any(a_ <= 1e-9 and b_ >= -1e-9 for a_, b_ in iv)
            if cov == len(pts):
                buried += 1
            else:
                free += 1
        return free, buried

    def rounding(self, m):
        """Hinweis an eine sichtbare Rundung / Fase einer Grundform: "R2 (alle Kanten)"."""
        r, st = m.rnda
        fase = int(st) <= 0
        free, buried = self.edge_state(m, r)
        if buried and not free:
            return                                         # alle Kanten stecken im Nachbarteil: Rundung unsichtbar
        txt = (T('Fase %s × 45°') if fase else 'R%s') % num(r) + ' ' + (T('(alle freien Kanten des Teils)') if buried else
                                                                       T('(alle Kanten des Teils)'))
        if buried:
            note = T('Gerundete Teile, die in ein Nachbarteil ragen: dort ohne Rundung (das Teil steckt im Nachbarteil)')
            if note not in self.notes:
                self.notes.append(note)
        if not m.aligned():
            self.notes.append('„%s“: %s' % (m.name, txt))
            return
        k = r * (0.5 if fase else (1.0 - 0.7071))
        for view in ('front', 'top', 'left'):
            lo, hi = m.view_extent(view)
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                cx = hi[0] if sx > 0 else lo[0]
                cy = hi[1] if sy > 0 else lo[1]
                q = np.array([cx - sx * k, cy - sy * k])
                if self.near_vis(view, q) < max(0.01, 0.05 * r):
                    self.leaders.append(Leader(view, tuple(q), txt, 'arc', None, (sx, sy)))
                    return
        self.notes.append('„%s“: %s' % (m.name, txt))


def _edge_count(P0, P1, tol=1e-4, ang_deg=30.0):
    """Wie viele Kanten bilden die Kantenstuecke (Strecken P0 -> P1)? Stuecke mit gemeinsamem Endpunkt und fast gleicher Richtung
    gehoeren zu einer Kante (Kreisrand aus Sehnen), an Ecken (Knick) beginnt eine neue."""
    n = len(P0)
    if n <= 1:
        return n
    D = P1 - P0
    D = D / np.maximum(np.linalg.norm(D, axis=1), 1e-12)[:, None]
    par = list(range(n))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    at = {}
    for i in range(n):
        for p in (P0[i], P1[i]):
            at.setdefault(tuple(np.round(np.asarray(p) / tol).astype(np.int64).tolist()), []).append(i)
    cmax = math.cos(math.radians(ang_deg))
    for lst in at.values():
        for a in lst:
            for b in lst:
                if a < b and abs(float(D[a] @ D[b])) > cmax:
                    par[root(a)] = root(b)
    return len({root(i) for i in range(n)})


def _bolt(P):
    """Lochkreis: Mitten P auf einem Kreis, gleich verteilt -> (Mitte, Radius, Winkel) oder None."""
    P = np.asarray(P, dtype=np.float64)
    A = 2.0 * (P[1:] - P[0])
    bb = (P[1:] ** 2).sum(1) - (P[0] ** 2).sum()
    try:
        c = np.linalg.lstsq(A, bb, rcond=None)[0]
    except Exception:  # noqa
        return None
    R = np.hypot(P[:, 0] - c[0], P[:, 1] - c[1])
    if R.mean() < 1e-6 or R.max() - R.min() > 1e-6:
        return None
    ang = np.sort(np.degrees(np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0])) % 360.0)
    steps = np.diff(np.r_[ang, ang[0] + 360.0])
    if steps.max() - steps.min() > 1e-6:
        return None
    return c, float(R.mean()), [float(a) for a in ang]


# ---------------------------------------------------------------- Zeichenflaeche mit Belegungsraster
def _text_rect(x, y, s, size, anchor='start', angle=0.0, bold=False):
    w = dw.text_width(s, size, bold)
    off = 0.0 if anchor == 'start' else (w / 2.0 if anchor == 'middle' else w)
    if abs(angle) < 1e-6:
        return (x - off, y - 0.22 * size, x - off + w, y + 0.78 * size)
    return (x - 0.78 * size, y - off, x + 0.22 * size, y - off + w)


class Paper:
    def __init__(self, W, H, title):
        self.sh = dw.Sheet(W, H, title)
        self.W, self.H = W, H
        self.nx, self.ny = int(math.ceil(W / GRID)) + 2, int(math.ceil(H / GRID)) + 2
        self.gl = np.zeros((self.ny, self.nx), dtype=bool)          # Linien (Koerper, Maßlinien)
        self.gt = np.zeros((self.ny, self.nx), dtype=bool)          # Schrift, Pfeile
        self.gc = np.zeros((self.ny, self.nx), dtype=bool)          # Mittellinien (Schrift darf darueber, besser nicht)
        self.fails = []
        self.moved = 0                                              # Maßzahlen, die nicht mittig im Maß stehen konnten

    def _pts(self, pts):
        P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        if len(P) == 1:
            return P
        out = [P[:1]]
        for a, b in zip(P[:-1], P[1:]):
            n = max(1, int(np.hypot(*(b - a)) / (GRID * 0.5)))
            t = np.linspace(0.0, 1.0, n + 1)[1:, None]
            out.append(a + t * (b - a))
        return np.concatenate(out)

    def _idx(self, P):
        ix = np.clip((P[:, 0] / GRID).astype(int), 0, self.nx - 1)
        iy = np.clip((P[:, 1] / GRID).astype(int), 0, self.ny - 1)
        return iy, ix

    def mark(self, pts, text=False, soft=False):
        g = self.gc if soft else (self.gt if text else self.gl)
        g[self._idx(self._pts(pts))] = True

    def mark_viele(self, zuege, soft=False):
        """Wie mark fuer jeden Linienzug, aber alle auf einmal (0.191.0: die Ansicht einer Figur hat 200 000 davon)"""
        zuege = [z for z in zuege if len(z)]
        if not zuege:
            return
        g = self.gc if soft else self.gl
        P = np.asarray([p for z in zuege for p in z], dtype=np.float64).reshape(-1, 2)
        ende = np.cumsum([len(z) for z in zuege])
        g[self._idx(P[np.r_[0, ende[:-1]]])] = True
        a = np.ones(len(P), bool)
        a[ende - 1] = False                                         # am letzten Punkt eines Zugs beginnt keine Strecke
        a = np.flatnonzero(a)
        D = P[a + 1] - P[a]
        n = np.maximum(1, (np.hypot(D[:, 0], D[:, 1]) / (GRID * 0.5)).astype(np.int64))
        i = np.repeat(np.arange(len(a)), n)
        j = np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n) + 1
        t = j * (1.0 / n)[i]
        t[j == n[i]] = 1.0
        g[self._idx(P[a][i] + t[:, None] * D[i])] = True

    def fill(self, r, text=True):
        g = self.gt if text else self.gl
        x0, y0, x1, y1 = r
        i0, i1 = max(0, int(x0 / GRID)), min(self.nx, int(math.ceil(x1 / GRID)))
        j0, j1 = max(0, int(y0 / GRID)), min(self.ny, int(math.ceil(y1 / GRID)))
        g[j0:j1, i0:i1] = True

    def free(self, r, lines=True, pad=0.4, soft=False):
        x0, y0, x1, y1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad
        if x0 < FRAME[0] + 0.5 or y0 < FRAME[3] + 0.5 or x1 > self.W - FRAME[1] - 0.5 or y1 > self.H - FRAME[2] - 0.5:
            return False
        i0, i1 = max(0, int(x0 / GRID)), min(self.nx, int(math.ceil(x1 / GRID)))
        j0, j1 = max(0, int(y0 / GRID)), min(self.ny, int(math.ceil(y1 / GRID)))
        if self.gt[j0:j1, i0:i1].any():
            return False
        if soft and self.gc[j0:j1, i0:i1].any():
            return False
        return not (lines and self.gl[j0:j1, i0:i1].any())

    def hits(self, pts, text=False, skip=0.0):
        """Wie viele Rasterzellen des Linienzugs schon belegt sind (ab skip mm vom Anfang)."""
        P = self._pts(pts)
        if skip > 0 and len(P) > 1:
            d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
            P = P[d >= skip]
        if not len(P):
            return 0
        g = self.gt if text else self.gl
        return int(g[self._idx(P)].sum())

    def line(self, pts, w=W_THIN, dash=None, mark=True):
        self.sh.line(pts, w, dash)
        if mark:
            self.mark(pts, soft=(dash is CENTER))       # Mittellinien: weiches Raster

    def text(self, x, y, s, size=TXT, anchor='start', angle=0.0, bold=False, gray=0.0, mark=True):
        self.sh.text(x, y, s, size, anchor, angle, bold, gray)
        r = _text_rect(x, y, s, size, anchor, angle, bold)
        if mark:
            self.fill(r)
        return r

    def arrow(self, x, y, dx, dy):
        ln = math.hypot(dx, dy) or 1.0
        dx, dy = dx / ln, dy / ln
        nx, ny = -dy, dx
        pts = [(x, y), (x - dx * ARROW_L + nx * ARROW_H, y - dy * ARROW_L + ny * ARROW_H),
               (x - dx * ARROW_L - nx * ARROW_H, y - dy * ARROW_L - ny * ARROW_H)]
        self.sh.poly(pts)
        self.mark(pts + [pts[0]], text=True)

    def dot(self, x, y, r=DOT_R):
        n = 12
        pts = [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
        self.sh.poly(pts)
        self.fill((x - r, y - r, x + r, y + r))


# ---------------------------------------------------------------- Blatt: Aufteilung
def _margins(dz, view):
    m = {'top': 2.0, 'bottom': 2.0, 'left': 2.0, 'right': 2.0}
    for (v, side), ch in dz.chains.items():
        if v != view or len(ch.pts) < 2:
            continue
        rows = 2 if (ch.primary and len(ch.pts) > 2) else 1
        m[side] = DIM1 + DIMN * (rows - 1) + TXT + 1.8
    if view in getattr(dz, 'sections', {}):
        m['top'] += 9.0                                   # Bezeichnung "A-A" ueber der Schnittansicht
    if view == 'top' and getattr(dz, 'sections', None):
        for side in ('left', 'right', 'top', 'bottom'):
            m[side] = max(m[side], 9.0)                   # Schnittverlauf mit Pfeilen und Buchstaben
    return m


def layout(dz, s, W, H, iso_b, notes_h):
    """Lage der Ansichten fuer Maßstab s auf einem Blatt W x H (mm) -> dict oder None (passt nicht)."""
    b = dz.bnd
    mf, mt, ml = (_margins(dz, v) for v in ORTHO)
    (fh0, fv0), (fh1, fv1) = b['front']
    (th0, tv0), (th1, tv1) = b['top']
    (lh0, lv0), (lh1, lv1) = b['left']
    L1, R1 = max(mf['left'], mt['left']), max(mf['right'], mt['right'])
    B1, T1 = max(mf['bottom'], ml['bottom']), max(mf['top'], ml['top'])
    w1 = L1 + s * (max(fh1, th1) - min(fh0, th0)) + R1
    w3 = ml['left'] + s * (lh1 - lh0) + ml['right']
    h1 = B1 + s * (max(fv1, lv1) - min(fv0, lv0)) + T1
    h2 = mt['bottom'] + s * (tv1 - tv0) + mt['top']
    tbx, tby = W - FRAME[1] - TB_W, FRAME[3] + TB_H + notes_h
    for fx, fy, gap, pad in ((0.2, 0.2, VIEW_GAP, PAD), (0.1, 0.0, VIEW_GAP, PAD), (0.0, 0.0, VIEW_GAP, PAD), (0.0, 0.0, 6.0, 1.5)):
        X0, Y0 = FRAME[0] + pad, FRAME[3] + pad
        X1, Y1 = W - FRAME[1] - pad, H - FRAME[2] - pad
        ex_w = (X1 - X0) - (w1 + gap + w3)
        ex_h = (Y1 - Y0) - (h1 + gap + h2)
        if ex_w < 0 or ex_h < 0:
            continue
        xa = X0 + ex_w * fx
        gx = gap + ex_w * fx
        ya = Y1 - ex_h * fy
        gy = gap + ex_h * fy
        col1_r = xa + w1
        row1_b = ya - h1
        top_b = row1_b - gy - h2
        left_l = col1_r + gx
        left_r = left_l + w3
        ok = not (col1_r > tbx - 1.0 and top_b < tby + 1.0) and not (left_r > tbx - 1.0 and row1_b < tby + 1.0)
        ok = ok and top_b >= Y0 - 1e-9 and left_r <= X1 + 1e-9
        if ok:
            break
    else:
        return None
    ox = xa + L1 - s * min(fh0, th0)
    oy_f = ya - T1 - s * max(fv1, lv1)
    oy_t = row1_b - gy - mt['top'] - s * tv1
    ox_l = left_l + ml['left'] - s * lh0
    iso = None
    if iso_b is not None:
        iw, ih = iso_b[1][0] - iso_b[0][0], iso_b[1][1] - iso_b[0][1]
        regs = [(col1_r + VIEW_GAP, tby + 3.0, X1, row1_b - VIEW_GAP),          # rechts neben der Draufsicht
                (left_r + VIEW_GAP, tby + 3.0, X1, Y1),                          # rechts neben der Seitenansicht
                (X0, Y0, tbx - VIEW_GAP, top_b - VIEW_GAP)]                     # unter der Draufsicht, links vom Schriftfeld
        best = None
        for (rx0, ry0, rx1, ry1) in regs:
            rw, rh = rx1 - rx0, ry1 - ry0
            if rw < 28.0 or rh < 28.0:
                continue
            si = min(s, (rw - 4.0) / max(iw, 1e-9), (rh - 4.0) / max(ih, 1e-9))
            if best is None or si > best[0]:
                best = (si, rx0, ry0, rx1, ry1)
        if best is not None and best[0] * max(iw, ih) >= 22.0:
            si, rx0, ry0, rx1, ry1 = best
            iso = (si, (rx0 + rx1) / 2.0 - (iso_b[0][0] + iw / 2.0) * si, (ry0 + ry1) / 2.0 - (iso_b[0][1] + ih / 2.0) * si)
    return dict(scale=s, org={'front': (ox, oy_f), 'top': (ox, oy_t), 'left': (ox_l, oy_f)}, iso=iso)


def scale_text(s):
    if s >= 1:
        return '%s:1' % num(s)
    return '1:%s' % num(1.0 / s)


# ---------------------------------------------------------------- Zeichnen
def _draw_lines(P, lines, org, s, classes):
    ox, oy = org
    for cls, width, dash in classes:
        zuege = [[(ox + h * s, oy + v * s) for h, v in pl] for pl in lines.get(cls, ())]
        for pts in zuege:
            P.line(pts, width, dash, mark=False)
        P.mark_viele(zuege, soft=(dash is CENTER))


def _draw_chain(P, ch, org, s, b):
    """Maßkette (Reihe 0) und - bei Hauptketten mit Zwischenmaßen - das Gesamtmaß als Hilfsmaß in Klammern (Reihe 1).
    Reihenfolge: Linien, dann Maßzahlen (freier Platz: mittig, sonst neben der Maßhilfslinie, sonst jenseits der Maßlinie),
    zuletzt Pfeile / Punkte."""
    vals = sorted(ch.pts)
    if len(vals) < 2:
        return
    ox, oy = org
    horiz = ch.axis == 'h'
    S = (lambda val: ox + val * s) if horiz else (lambda val: oy + val * s)
    A = (lambda an: oy + an * s) if horiz else (lambda an: ox + an * s)
    if ch.side == 'bottom':
        base, sg = oy + b[0][1] * s, -1.0
    elif ch.side == 'top':
        base, sg = oy + b[1][1] * s, 1.0
    elif ch.side == 'left':
        base, sg = ox + b[0][0] * s, -1.0
    else:
        base, sg = ox + b[1][0] * s, 1.0
    rows = [(vals, False)]
    if ch.primary and len(vals) > 2:
        rows.append(([vals[0], vals[-1]], True))
    ends = []                                            # (Art, Lage) - nach den Texten zeichnen
    placed = []
    for ri in reversed(range(len(rows))):                # aussen zuerst: das Gesamtmaß steht mittig
        vv, aux = rows[ri]
        line = base + sg * (DIM1 + DIMN * ri)
        pos = [S(v) for v in vv]
        for v, p in zip(vv, pos):
            a = A(ch.pts[v]) + sg * EXT_GAP
            e = line + sg * EXT_OVER
            if sg * (e - a) <= 0.2:
                continue
            P.line([(p, a), (p, e)] if horiz else [(a, p), (e, p)], W_THIN)
        segs = []
        for k in range(len(vv) - 1):
            txt = num(vv[k + 1] - vv[k])
            segs.append((pos[k], pos[k + 1], ('(%s)' % txt) if aux else txt))
        lo_, hi_ = pos[0], pos[-1]
        single = len(segs) == 1 and (pos[1] - pos[0]) < 2 * ARROW_L + 0.6
        for k, (p0, p1, txt) in enumerate(segs):
            if p1 - p0 >= 2 * ARROW_L + 0.6:
                ends += [('arrow', p0, line, -1.0), ('arrow', p1, line, 1.0)]
            elif single:                                     # einzelnes kurzes Maß: Pfeile von aussen
                ends += [('arrow', p0, line, 1.0), ('arrow', p1, line, -1.0)]
                lo_, hi_ = p0 - ARROW_L - 2.5, p1 + ARROW_L + 2.5
            else:
                ends += [('dot', p0, line, 0.0), ('dot', p1, line, 0.0)]
        P.line([(lo_, line), (hi_, line)] if horiz else [(line, lo_), (line, hi_)], W_THIN)
        order = sorted(range(len(segs)), key=lambda k: -(segs[k][1] - segs[k][0]))
        for k in order:
            p0, p1, txt = segs[k]
            tw = dw.text_width(txt, TXT)
            mid = (p0 + p1) / 2.0
            fits = p1 - p0 >= tw + 0.8
            out = ARROW_L + 1.5 if single else 1.2
            cands = []
            if fits:
                cands.append((mid, 0, True))
            if k == len(segs) - 1:
                cands.append((p1 + out + tw / 2.0, 0, False))
            if k == 0:
                cands.append((p0 - out - tw / 2.0, 0, False))
            cands += [(mid, 1, False), (p1 + 1.2 + tw / 2.0, 0, False), (p0 - 1.2 - tw / 2.0, 0, False)]
            done = False
            for c, lev, inside in cands:
                if horiz:
                    y = line + 1.0 if lev == 0 else line - 2.5 - 0.78 * TXT
                    r = _text_rect(c, y, txt, TXT, 'middle')
                    lo_t, hi_t = r[0], r[2]
                else:
                    x = line - 1.0 if lev == 0 else line + 2.5 + 0.78 * TXT
                    r = _text_rect(x, c, txt, TXT, 'middle', 90.0)
                    lo_t, hi_t = r[1], r[3]
                if lev == 0 and not inside and any(lo_t - 0.4 < q < hi_t + 0.4 for q in pos):
                    continue                                 # keine Maßhilfslinie durch die Zahl
                if not P.free(r, lines=False, pad=0.3) or any(_ov(r, q) for q in placed):
                    continue
                if horiz:
                    placed.append(P.text(c, y, txt, TXT, 'middle'))
                else:
                    placed.append(P.text(x, c, txt, TXT, 'middle', 90.0))
                if not inside:
                    P.moved += 1
                done = True
                break
            if not done:                                  # sehr kleines Maß: Zahl daneben, kurze Hinweislinie zur Maßlinie
                for dist in (1.0, 2.0, 3.0, 4.0, 5.0):
                    for sgn in (1.0, -1.0):
                        c = mid + sgn * dist * (tw + 1.5)
                        for lev, off in ((1, 2.5), (1, 6.5), (0, 5.5)):
                            if horiz:
                                y = line - off - 0.78 * TXT if lev == 1 else line + off
                                r = _text_rect(c, y, txt, TXT, 'middle')
                                lo_t, hi_t = r[0], r[2]
                                tip = (mid, line)
                                end = (c - sgn * tw / 2.0, (r[3] if lev == 1 else r[1]))
                            else:
                                x = line + off + 0.78 * TXT if lev == 1 else line - off
                                r = _text_rect(x, c, txt, TXT, 'middle', 90.0)
                                lo_t, hi_t = r[1], r[3]
                                tip = (line, mid)
                                end = ((r[0] if lev == 1 else r[2]), c - sgn * tw / 2.0)
                            if lev == 0 and any(lo_t - 0.4 < q < hi_t + 0.4 for q in pos):
                                continue
                            if not P.free(r, lines=False, pad=0.3) or any(_ov(r, q) for q in placed):
                                continue
                            if P.hits([tip, end], text=True, skip=0.6):
                                continue
                            P.line([tip, end], W_THIN)
                            if horiz:
                                placed.append(P.text(c, y, txt, TXT, 'middle'))
                            else:
                                placed.append(P.text(x, c, txt, TXT, 'middle', 90.0))
                            P.moved += 1
                            done = True
                            break
                        if done:
                            break
                    if done:
                        break
            if not done:
                P.fails.append('Kette %s/%s: %s' % (ch.view, ch.side, txt))
                if horiz:
                    placed.append(P.text(mid, line + 1.0, txt, TXT, 'middle'))
                else:
                    placed.append(P.text(line - 1.0, mid, txt, TXT, 'middle', 90.0))
    for kind, p, line, d in ends:
        x, y = (p, line) if horiz else (line, p)
        if kind == 'dot':
            P.dot(x, y)
        elif horiz:
            P.arrow(x, y, d, 0.0)
        else:
            P.arrow(x, y, 0.0, d)


def _ov(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _leader_draw(P, L, org, s):
    ox, oy = org
    tw = dw.text_width(L.text, TXT)
    best = None
    if L.kind == 'circle' and L.circle is not None:
        ch_, cv_, r = L.circle
        C = np.array([ox + ch_ * s, oy + cv_ * s])
        R = r * s
        a_pref = math.degrees(math.atan2(L.at[1] - cv_, L.at[0] - ch_))
        angs = [a_pref + d for d in (0, 15, -15, 30, -30, 45, -45, 90, -90, 60, -60, 120, -120, 135, -135, 180, 75, -75, 105, -105,
                                     150, -150, 165, -165)]
        starts = []
        for a in angs:
            u = np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
            starts.append((C + u * R, u, abs(((a - a_pref + 180) % 360) - 180)))
    else:
        tip = np.array([ox + L.at[0] * s, oy + L.at[1] * s])
        px, py = L.prefer
        base_a = math.degrees(math.atan2(py, px))
        starts = []
        for d in (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180):
            a = base_a + d
            starts.append((tip, np.array([math.cos(math.radians(a)), math.sin(math.radians(a))]), abs(d)))
    for tip, u, apen in starts:
        for ln in (6.0, 9.0, 13.0, 18.0, 24.0, 31.0, 40.0):
            if abs(u[1]) > 0.985:                              # fast senkrecht: Schulter braucht etwas Schraege
                continue
            knee = tip + u * ln
            sx = 1.0 if u[0] >= 0 else -1.0
            end = knee + np.array([sx * (tw + 2.0), 0.0])
            ty = knee[1] + 0.8
            tx = knee[0] + sx * 1.0
            r = _text_rect(tx, ty, L.text, TXT, 'start' if sx > 0 else 'end')
            if not P.free(r):
                continue
            soft_pen = 0.0 if P.free(r, soft=True) else 8.0
            path = [tuple(tip), tuple(knee)]
            if P.hits(path, text=True, skip=1.0) or P.hits([tuple(knee), tuple(end)], text=True):
                continue
            if P.hits([tuple(knee), tuple(end)]) > 0:
                continue
            cross = P.hits(path, skip=1.5)
            score = ln + 6.0 * cross + 0.08 * apen + soft_pen
            if best is None or score < best[0]:
                best = (score, tip, knee, end, tx, ty, sx)
        if best is not None and best[0] < 12.0:
            break
    if best is None:
        P.fails.append('Hinweis: %s' % L.text)
        tip, u = starts[0][0], starts[0][1]
        knee = tip + u * 12.0
        sx = 1.0 if u[0] >= 0 else -1.0
        best = (0, tip, knee, knee + np.array([sx * (tw + 2.0), 0.0]), knee[0] + sx * 1.0, knee[1] + 0.8, sx)
    _sc, tip, knee, end, tx, ty, sx = best
    P.line([tuple(tip), tuple(knee), tuple(end)], W_THIN)
    if L.kind == 'dot':
        P.dot(tip[0], tip[1])
    else:
        P.arrow(tip[0], tip[1], tip[0] - knee[0], tip[1] - knee[1])
    P.text(tx, ty, L.text, TXT, 'start' if sx > 0 else 'end')


def _angle_draw(P, A, org, s):
    """Winkelmaß: Bogen um den Scheitel, Pfeile (bei Platzmangel Punkte), Zahl aussen am Bogen - Radius und Lage der Zahl werden
    gesucht, bis Bogen und Zahl frei liegen. Hilfsmaße (optional) entfallen ohne Platz."""
    ox, oy = org
    C = np.array([ox + A.c[0] * s, oy + A.c[1] * s])
    a0, a1 = A.a0, A.a1
    if a1 - a0 < 1e-9:
        return
    if A.fit:
        radii = [max(4.0, min(14.0, 0.6 * A.fit * s)), max(4.0, min(20.0, 0.85 * A.fit * s))]
    elif A.radii:
        radii = [rm * s + extra for rm, extra in A.radii]
    else:
        radii = [10.0, 14.0, 18.0, 24.0, 30.0]
    span = a1 - a0
    best = None
    for R in radii:
        n = max(8, int(span / 3.0))
        arc = [tuple(C + R * np.array([math.cos(math.radians(a0 + span * i / n)), math.sin(math.radians(a0 + span * i / n))]))
               for i in range(n + 1)]
        if P.hits(arc, text=True):
            continue
        for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
            th = math.radians(a0 + span * frac)
            u = np.array([math.cos(th), math.sin(th)])
            for off in (2.2, 4.5):
                tp = C + u * (R + off + (1.2 if u[1] < -0.3 else 0.0))
                y = tp[1] - 1.2
                r = _text_rect(tp[0] + 0.0, y, A.text, TXT, 'middle')
                # Zahl liegt ausserhalb des Bogens: Rechteck von der Bogenmitte weg verschieben
                w = r[2] - r[0]
                cx = tp[0] + u[0] * (w / 2.0)
                r = _text_rect(cx, y + u[1] * 1.6, A.text, TXT, 'middle')
                if P.free(r):
                    best = (R, arc, cx, y + u[1] * 1.6)
                    break
            if best:
                break
        if best:
            break
    if best is None:
        if A.optional:
            return
        P.fails.append('Winkel: %s' % A.text)
        R = radii[0]
        n = max(8, int(span / 3.0))
        arc = [tuple(C + R * np.array([math.cos(math.radians(a0 + span * i / n)), math.sin(math.radians(a0 + span * i / n))]))
               for i in range(n + 1)]
        th = math.radians(a0 + span * 0.5)
        best = (R, arc, C[0] + math.cos(th) * (R + 4.0), C[1] + math.sin(th) * (R + 4.0) - 1.2)
    R, arc, tx, ty = best
    if A.legs:
        for a in (a0, a1):
            u = np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
            if A.legs == 'center':
                P.line([tuple(C - u * 3.0), tuple(C + u * (R + 3.0))], W_THIN, CENTER)
            else:
                P.line([tuple(C + u * 1.0), tuple(C + u * (R + 2.0))], W_THIN)
    P.line(arc, W_THIN)
    if span * math.pi / 180.0 * R >= 2 * ARROW_L + 1.0:
        for a, sgn in ((a0, -1.0), (a1, 1.0)):
            u = np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
            t = np.array([-u[1], u[0]]) * sgn
            p = C + u * R
            P.arrow(p[0], p[1], t[0], t[1])
    else:
        for a in (a0, a1):
            u = np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
            p = C + u * R
            P.dot(p[0], p[1])
    P.text(tx, ty, A.text, TXT, 'middle')


def _lin_draw(P, L, org, s):
    """Durchmesser quer ueber einen Absatz (Pfeile innen an den Umrisslinien, Zahl an der Maßlinie) -> True, wenn Platz war."""
    ox, oy = org
    tw = dw.text_width(L.text, TXT)
    for a, b in L.cands:
        A = np.array([ox + a[0] * s, oy + a[1] * s])
        B = np.array([ox + b[0] * s, oy + b[1] * s])
        d = B - A
        ln = float(np.linalg.norm(d))
        if ln < 2 * ARROW_L + 1.0 or ln < tw + 2.0:
            continue
        if P.hits([tuple(A), tuple(B)], text=True):
            continue
        vertical = abs(d[0]) < abs(d[1])
        lo, hi = (min(A[1], B[1]), max(A[1], B[1])) if vertical else (min(A[0], B[0]), max(A[0], B[0]))
        for f in (0.72, 0.28, 0.5, 0.85, 0.15):
            c = A + d * f
            if vertical:
                cy = min(max(c[1], lo + tw / 2.0 + 0.5), hi - tw / 2.0 - 0.5)
                r = _text_rect(c[0] - 1.0, cy, L.text, TXT, 'middle', 90.0)
            else:
                cx = min(max(c[0], lo + tw / 2.0 + 0.5), hi - tw / 2.0 - 0.5)
                r = _text_rect(cx, c[1] + 1.0, L.text, TXT, 'middle')
            if not P.free(r):
                continue
            P.line([tuple(A), tuple(B)], W_THIN)
            P.arrow(A[0], A[1], -d[0], -d[1])
            P.arrow(B[0], B[1], d[0], d[1])
            if vertical:
                P.text(c[0] - 1.0, cy, L.text, TXT, 'middle', 90.0)
            else:
                P.text(cx, c[1] + 1.0, L.text, TXT, 'middle')
            return True
    return False


def _hatch(P, segs, org, s, gap=SEC_GAP):
    """Schraffur (45 Grad, duenn) der Schnittflaechen: Raender = Linienzuege (Modell, beliebige Reihenfolge); gerade-ungerade-Regel."""
    ox, oy = org
    A_, B_ = [], []
    for pl in segs:
        Q = [(ox + h * s, oy + v * s) for h, v in pl]
        A_ += Q[:-1]
        B_ += Q[1:]
    if not A_:
        return
    A_, B_ = np.asarray(A_, dtype=np.float64), np.asarray(B_, dtype=np.float64)
    u = np.array([math.sqrt(0.5), math.sqrt(0.5)])
    n = np.array([-math.sqrt(0.5), math.sqrt(0.5)])
    ca, cb = A_ @ n, B_ @ n
    c0, c1 = min(ca.min(), cb.min()), max(ca.max(), cb.max())
    for c in np.arange(c0 + gap * 0.5, c1, gap):
        m = (ca - c) * (cb - c) < 0
        if not m.any():
            continue
        t = (c - ca[m]) / (cb[m] - ca[m])
        X = A_[m] + (B_[m] - A_[m]) * t[:, None]
        tt = np.sort(X @ u)
        for i in range(0, len(tt) - 1, 2):
            if tt[i + 1] - tt[i] < 0.2:
                continue
            P.line([tuple(c * n + tt[i] * u), tuple(c * n + tt[i + 1] * u)], W_SMOOTH)


def _section_mark(P, dz, lay, s, view, sec):
    """Schnittverlauf in der Draufsicht (Strich-Punkt, breite Enden, Pfeile in Blickrichtung, Buchstaben) und Bezeichnung "A-A"
    ueber der Schnittansicht."""
    L = sec['letter']
    (th0, tv0), (th1, tv1) = dz.bnd['top']
    ox, oy = lay['org']['top']
    if sec['ax'] == 1:                                     # Ebene y = c: waagerecht in der Draufsicht, Blick nach +y (oben)
        y = oy + sec['coord'] * s
        x0, x1 = ox + th0 * s - 4.5, ox + th1 * s + 4.5        # innerhalb des Abstands zur ersten Maßlinie (10 mm)
        P.line([(x0, y), (x1, y)], W_THIN, CENTER)
        for xa, xb in ((x0, x0 + 4.0), (x1 - 4.0, x1)):
            P.line([(xa, y), (xb, y)], W_FRAME)
        for xm, sd in ((x0 + 1.5, -1.0), (x1 - 1.5, 1.0)):
            P.line([(xm, y), (xm, y + 5.0)], W_THIN)
            P.arrow(xm, y + 5.0, 0.0, 1.0)
            P.text(xm + sd * 1.2, y + 1.2, L, 4.0, 'end' if sd < 0 else 'start', bold=True)
    else:                                                  # Ebene x = c: senkrecht in der Draufsicht, Blick nach +x (rechts)
        x = ox + sec['coord'] * s
        y0, y1 = oy + tv0 * s - 4.5, oy + tv1 * s + 4.5
        P.line([(x, y0), (x, y1)], W_THIN, CENTER)
        for ya, yb in ((y0, y0 + 4.0), (y1 - 4.0, y1)):
            P.line([(x, ya), (x, yb)], W_FRAME)
        for ym, sd in ((y0 + 1.5, -1.0), (y1 - 1.5, 1.0)):
            P.line([(x, ym), (x + 5.0, ym)], W_THIN)
            P.arrow(x + 5.0, ym, 1.0, 0.0)
            P.text(x + 6.2, ym - 1.6 if sd < 0 else ym - 0.2, L, 4.0, 'start', bold=True)
    (h0, v0), (h1, v1) = dz.bnd[view]
    vx, vy = lay['org'][view]
    top = vy + v1 * s + _margins(dz, view)['top'] - 6.0
    P.text(vx + (h0 + h1) / 2.0 * s, top, '%s–%s' % (L, L), 5.0, 'middle', bold=True)


def _frame_draw(P):
    W, H = P.W, P.H
    x0, y0, x1, y1 = FRAME[0], FRAME[3], W - FRAME[1], H - FRAME[2]
    P.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], W_FRAME)
    for (a, b) in (((W / 2.0, y1), (W / 2.0, H - 4.0)), ((W / 2.0, y0), (W / 2.0, 4.0)),
                   ((x0, H / 2.0), (9.0, H / 2.0)), ((x1, H / 2.0), (W - 4.0, H / 2.0))):
        P.line([a, b], W_FRAME)                            # Mittenmarken (ISO 5457)


def _title_draw(P, info):
    """Schriftfeld (angelehnt an ISO 7200, 180 mm breit) unten rechts."""
    x1, y0 = P.W - FRAME[1], FRAME[3]
    bx = x1 - TB_W
    P.line([(bx, y0), (bx, y0 + TB_H), (x1, y0 + TB_H)], W_FRAME)
    for y in (8.0, 16.0):
        P.line([(bx, y0 + y), (x1, y0 + y)], W_THIN)
    P.line([(bx + 125.0, y0 + 16.0), (bx + 125.0, y0 + TB_H)], W_THIN)
    for x in (30.0, 55.0, 75.0, 110.0):
        P.line([(bx + x, y0 + 8.0), (bx + x, y0 + 16.0)], W_THIN)
    for x in (75.0, 110.0):
        P.line([(bx + x, y0), (bx + x, y0 + 8.0)], W_THIN)

    def cell(x, y, hgt, head, val, size=3.5, bold=False, wmax=None):
        P.text(bx + x + 1.2, y0 + y + hgt - 2.6, T(head), 1.8, gray=0.4)
        if wmax:
            while len(val) > 3 and dw.text_width(val, size, bold) > wmax - 2.5:
                val = val[:-1]
        P.text(bx + x + 1.2, y0 + y + 1.6, val, size, bold=bold)
    cell(0.0, 16.0, 16.0, 'Benennung', info['title'], 6.0, True, 125.0)
    cell(125.0, 16.0, 16.0, 'Zeichnungsnummer', info['number'], 3.5, False, 55.0)
    cell(0.0, 8.0, 8.0, 'Maßstab', info['scale_txt'], 3.5, True)
    cell(30.0, 8.0, 8.0, 'Format', info['sheet'])
    cell(55.0, 8.0, 8.0, 'Blatt', '')                   # Nummer: _stamp_page, wenn die Zahl der Blaetter feststeht
    cell(75.0, 8.0, 8.0, 'Projektion', '')
    # Sinnbild Projektionsmethode 1 (ISO 5456-2): Kreise links, Kegelstumpf rechts (breites Ende zu den Kreisen)
    sx, sy = bx + 81.0, y0 + 11.4
    P.sh.circle(sx, sy, 2.4, W_THIN)
    P.sh.circle(sx, sy, 1.2, W_THIN)
    P.line([(sx + 4.6, sy - 2.4), (sx + 11.0, sy - 1.2), (sx + 11.0, sy + 1.2), (sx + 4.6, sy + 2.4), (sx + 4.6, sy - 2.4)], W_THIN)
    P.line([(sx - 3.4, sy), (sx + 12.4, sy)], W_SMOOTH, CENTER)
    cell(110.0, 8.0, 8.0, 'Werkstoff', info.get('material') or '–', 3.5, False, 70.0)
    cell(0.0, 0.0, 8.0, 'Erstellt', 'HoneyCAD %s' % version.VERSION, 3.0)
    cell(75.0, 0.0, 8.0, 'Datum', datetime.date.today().strftime('%d.%m.%Y' if i18n.LANG == 'de' else '%Y-%m-%d'), 3.0)
    cell(110.0, 0.0, 8.0, 'Maßeinheit', T('mm'), 3.0)
    P.fill((bx, y0, x1, y0 + TB_H))
    y = y0 + TB_H + 3.0
    for t in reversed(wrap_notes(info.get('notes') or [])):
        if isinstance(t, tuple):
            _table_row(P, bx, y, t)
        else:
            P.text(bx + 1.0, y, t, 3.5)
        y += 5.2
    return y - y0 - TB_H


def _table_row(P, bx, y, t):
    """Eine Zeile einer Tabelle (TableNote) ueber dem Schriftfeld: Benennung | Zeichen | Wert(e); Rahmenlinien duenn."""
    tab = t[1]
    nv = max(1, len(tab.head))
    xs = [bx, bx + 72.0, bx + 86.0] + [bx + 86.0 + (TB_W - 86.0) * (k + 1) / nv for k in range(nv)]
    if t[0] == 'thead':
        P.text(bx + 1.0, y, tab.title, 3.5, bold=True)
    elif t[0] == 'tcols':
        for k, hd in enumerate(tab.head):
            if hd:
                P.text(xs[2 + k] + 1.0, y, hd, 3.0, bold=True)
    else:
        r = t[2]
        P.text(bx + 1.0, y, r[0], 3.0)
        if r[1]:
            P.text(xs[1] + 1.0, y, r[1], 3.0)
        for k, v in enumerate(r[2:2 + nv]):
            if v:
                P.text(xs[2 + k] + 1.0, y, v, 3.0)
        for x in xs[1:-1]:
            P.line([(x, y - 1.6), (x, y + 3.6)], W_THIN)
    P.line([(bx, y - 1.6), (bx + TB_W, y - 1.6)], W_THIN)


def wrap_notes(notes, width=TB_W - 4.0, size=3.5):
    """Allgemeinangaben auf die Breite des Schriftfelds umbrechen (an Komma / Semikolon / Leerzeichen). Die Bildschrift (Arial,
    auf ganze Pixel gerundet) laeuft bis gut 3 % breiter als die PDF-Metrik: mit 5 % Reserve messen (sonst ueber den Rahmen)."""
    width = width / 1.05
    out = []
    for t in notes:
        if isinstance(t, TableNote):
            out.append(('thead', t))
            if any(t.head):
                out.append(('tcols', t))
            for r in t.rows:
                out.append(('trow', t, r))
            continue
        if dw.text_width(t, size) <= width:
            out.append(t)
            continue
        words, cur = t.split(' '), ''
        for w in words:
            cand = (cur + ' ' + w) if cur else w
            if dw.text_width(cand, size) <= width or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = '   ' + w
        if cur:
            out.append(cur)
    return out


def notes_height(notes):
    n = len(wrap_notes(notes))
    return (5.2 * n + 3.0) if n else 0.0


def render(dz, lay, lines, W, H, title, number, material=None, hidden=True, iso=True, sheet_name=''):
    P = Paper(W, H, title)
    _frame_draw(P)
    s = lay['scale']
    _title_draw(P, dict(title=title, number=number, scale_txt=scale_text(s), sheet=sheet_name, material=material, notes=dz.notes))
    secs = getattr(dz, 'sections', {}) or {}
    for v in ORTHO:
        org = lay['org'][v]
        if v in secs:
            _hatch(P, lines[v].get('cut', ()), org, s)
            _draw_lines(P, lines[v], org, s, (('vis', W_VIS, None),))
            continue
        cls = (('hid', W_THIN, DASH), ('vis', W_VIS, None)) if hidden else (('vis', W_VIS, None),)
        _draw_lines(P, lines[v], org, s, cls)
    for v, sec in secs.items():
        _section_mark(P, dz, lay, s, v, sec)
    # Mittellinien, Achsen, Lochkreise
    secs_ = getattr(dz, 'sections', {}) or {}
    for it in dz.centers:
        v, h, vv, r = it[:4]
        if len(it) > 4 and v in secs_ and not visible_in(it[4], secs_[v]):
            continue                                       # Form liegt im Schnitt verdeckt oder vor der Ebene
        ox, oy = lay['org'][v]
        x, y, rr = ox + h * s, oy + vv * s, r * s
        if rr <= 0:
            P.line([(x - 2.5, y), (x + 2.5, y)], W_THIN)
            P.line([(x, y - 2.5), (x, y + 2.5)], W_THIN)
            continue
        e = rr + CL_OVER
        if rr < 2.5:
            P.line([(x - e, y), (x + e, y)], W_THIN)
            P.line([(x, y - e), (x, y + e)], W_THIN)
        else:
            P.line([(x - e, y), (x + e, y)], W_THIN, CENTER)
            P.line([(x, y - e), (x, y + e)], W_THIN, CENTER)
    for it in dz.axes:
        v, p0, p1 = it[:3]
        if len(it) > 3 and v in secs_ and not visible_in(it[3], secs_[v]):
            continue
        ox, oy = lay['org'][v]
        a = np.array([ox + p0[0] * s, oy + p0[1] * s])
        b = np.array([ox + p1[0] * s, oy + p1[1] * s])
        d = b - a
        ln = float(np.linalg.norm(d))
        if ln < 1e-6:
            continue
        d /= ln
        P.line([tuple(a - d * CL_OVER), tuple(b + d * CL_OVER)], W_THIN, CENTER)
    for v, k, val in dz.symlines:
        ox, oy = lay['org'][v]
        (h0, v0), (h1, v1) = dz.bnd[v]
        if k == 0:
            x = ox + val * s
            P.line([(x, oy + v0 * s - CL_OVER), (x, oy + v1 * s + CL_OVER)], W_THIN, CENTER)
        else:
            y = oy + val * s
            P.line([(ox + h0 * s - CL_OVER, y), (ox + h1 * s + CL_OVER, y)], W_THIN, CENTER)
    for v, h, vv, R in dz.pcircles:
        ox, oy = lay['org'][v]
        n = 120
        P.line([(ox + (h + R * math.cos(2 * math.pi * i / n)) * s, oy + (vv + R * math.sin(2 * math.pi * i / n)) * s)
                for i in range(n + 1)], W_THIN, CENTER)
    bnd = {v: dz.bnd[v] for v in ORTHO}
    for key in sorted(dz.chains, key=lambda k: (ORTHO.index(k[0]), k[1])):
        ch = dz.chains[key]
        _draw_chain(P, ch, lay['org'][key[0]], s, bnd[key[0]])
    for A in dz.angles:
        _angle_draw(P, A, lay['org'][A.view], s)
    extra, seen_fb = [], set()
    for L in dz.lins:
        if not _lin_draw(P, L, lay['org'][L.view], s):
            fb = L.fallback
            key = (fb.view, fb.text) + tuple(round(v, 4) for v in fb.circle)
            if key not in seen_fb:                       # gleicher Kreis nur einmal
                seen_fb.add(key)
                extra.append(fb)
    for L in sorted(dz.leaders + extra, key=lambda q: (q.kind != 'circle', -len(q.text))):
        _leader_draw(P, L, lay['org'][L.view], s)
    if iso and lay['iso'] is not None and 'iso' in lines:
        si, ixo, iyo = lay['iso']
        _draw_lines(P, lines['iso'], (ixo, iyo), si, (('smooth', W_SMOOTH, None), ('vis', W_ISO, None)))
    P.sh.meta = dict(scale=s)
    return P


# ---------------------------------------------------------------- Ablauf
def prepare(objs, section=True, brief_rot=False):
    """Aufbau, Linien und Maße -> (Dimensioner, Linien, info) oder (None, None, info mit 'why'). section: Schnitte, wo innen etwas
    nur verdeckt zu sehen waere."""
    objs = [o for o in objs if not o.hidden and not o.hole]
    if not objs:
        return None, None, dict(why=T('Nichts zu zeichnen'))
    echte, objs = objs, [q for q in (proxy(o) for o in objs) if q is not None]
    mems, roots, notes, grounds, selrs = members(objs)
    if not mems:
        return None, None, dict(why=T('Keine Grundformen'))
    secs = plan_sections(mems, roots) if section else {}
    lines, linfo = view_lines(objs, sections=secs, echte=echte)
    if lines is not None and linfo.get('poly') and 'iso' in lines:
        lines['iso']['smooth'] = []                        # Vielflaechner: Facettenkanten sind keine Tangentenkanten
    if lines is not None and linfo.get('mesh'):
        da = {v: s for v, s in secs.items() if v in linfo.get('cuts', ())}     # Netz nicht geschlossen: diese Ansicht ungeschnitten
        dz_note = T('Ansichten aus dem Netz gezeichnet (feine Form)') if len(da) == len(secs) else \
            T('Ansichten aus dem Netz gezeichnet (sehr feine Form) - ohne Schnitte')
        secs = da
    else:
        dz_note = None
    if lines is not None:
        for v in secs:
            lines[v]['hid'] = []                           # im Schnitt keine verdeckten Kanten
    if lines is None:
        return None, None, dict(why=linfo.get('why', T('keine exakte Form')))
    if any(bounds_of(lines[v]) is None for v in ORTHO):
        return None, None, dict(why=T('Ansicht leer'))
    dz = Dimensioner(mems, roots, lines, linfo.get('box'))
    dz.sections = secs
    dz.brief_rot = bool(brief_rot)
    dz.notes.extend(notes)
    if dz_note:
        dz.notes.append(dz_note)
    dz.run(grounds, selrs)
    if linfo.get('sharp'):
        dz.notes.append(T('Rundungen / Fasen in den Ansichten nicht gezeichnet (Maße siehe Angaben)'))
    return dz, lines, linfo


MAX_PAGES = 4               # Blatt 1 + hoechstens 3 Zusatzblaetter (Einzelteile, ungedreht, Rueckseite, Unterseite)


def build(objs, title=None, number=None, sheet='auto', scale=None, hidden=True, comma=True, tr=None, material=None, iso=True,
          section=True, pages=True):
    """Zeichnung der Objekte -> (Sheet, info) oder (None, info mit 'why'). Blatt 1 = alles in Weltlage; mit pages bis zu drei
    Zusatzblaetter mit weiteren bemaßten Ansichten (seit 0.112.4, sh.extra / info['extra']): jedes Teil einer Baugruppe einzeln,
    gedrehte Teile ungedreht, Rueckseite / Unterseite, wenn dort etwas nur verdeckt zu sehen ist."""
    CFG['comma'], CFG['tr'] = bool(comma), tr
    try:
        vis = [o for o in objs if not o.hidden and not o.hole]
        title = title or (vis[0].name if len(vis) == 1 else T('Baugruppe'))
        number = number or 'HC-%s' % datetime.datetime.now().strftime('%Y%m%d-%H%M')
        plans = page_plans(vis) if pages else []
        brief = any(p_[2] == 'unrot' for p_ in plans)
        dz, lines, linfo = prepare(objs, section, brief_rot=brief)
        if dz is None:
            return None, linfo
        if pages and not linfo.get('poly') and not linfo.get('mesh') and len(dz.mems) >= 2:
            plans += hidden_plans(vis, lines, len(plans))     # nur exakte, zusammengesetzte Teile (Netze: zu teuer, nichts Neues)
        plans = plans[:MAX_PAGES - 1]
        if brief:
            dz.notes.append(T('Lage der Merkmale gedrehter Teile: siehe Zusatzblatt (Teil ungedreht)'))
        schritt(0.8)
        sh, info = _build_page((dz, lines, linfo), title, number, sheet, scale, hidden, material, iso)
        if sh is None:
            return None, info
        extra = []
        for objs2, sub, kind_ in plans:
            schritt(0.85)
            try:
                prep2 = prepare(objs2, section)
            except Exception:  # noqa
                continue
            if prep2[0] is None:
                continue
            if kind_ in ('back', 'bottom'):             # nur, wenn dort wirklich etwas Verdecktes sichtbar wird
                vv = ('front', 'left') if kind_ == 'back' else ('top',)
                h1, h2 = _hid_len(lines, vv), _hid_len(prep2[1], vv)
                if not h1 or h2 > 0.7 * h1:
                    continue
            prep2[0].notes.insert(0, sub)
            sh2, info2 = _build_page(prep2, title, number, sheet, scale, hidden, material, iso)
            if sh2 is not None:
                info2['subtitle'] = sub
                extra.append((sh2, info2))
        n = 1 + len(extra)
        _stamp_page(sh, '1/%d' % n)
        for i, (sh2, _i2) in enumerate(extra):
            _stamp_page(sh2, '%d/%d' % (i + 2, n))
        sh.extra = [x[0] for x in extra]
        info['pages'] = n
        info['extra'] = [dict(subtitle=x[1]['subtitle'], sheet=x[1]['sheet'], scale_txt=x[1]['scale_txt'], chains=x[1]['chains'],
                              leaders=x[1]['leaders'], notes=x[1]['notes'], fails=x[1]['fails']) for x in extra]
        return sh, info
    finally:
        CFG['tr'] = None


def _hid_len(lines, views, tol=0.05):
    """Laenge der verdeckten Kanten dieser Ansichten, die NICHT unter einer sichtbaren Linie liegen (Modell-mm) - nur die zeigen etwas,
    das von der anderen Seite zu sehen waere."""
    from scipy.spatial import cKDTree
    n = 0.0
    for v in views:
        d = (lines or {}).get(v, {})
        pts = []
        for pl in list(d.get('vis', ())) + list(d.get('smooth', ())):
            P = np.asarray(pl, dtype=np.float64)
            for p0, p1 in zip(P[:-1], P[1:]):
                k = max(1, int(np.linalg.norm(p1 - p0) / 0.1))
                pts.extend(p0 + (p1 - p0) * t for t in np.linspace(0.0, 1.0, k + 1))
        tree = cKDTree(np.asarray(pts)) if pts else None
        for pl in d.get('hid', ()):
            P = np.asarray(pl, dtype=np.float64)
            if len(P) < 2:
                continue
            M = 0.5 * (P[:-1] + P[1:])
            L = np.linalg.norm(np.diff(P, axis=0), axis=1)
            if tree is None:
                n += float(L.sum())
                continue
            dd, _i = tree.query(M)
            n += float(L[dd > tol].sum())
    return n


def _stamp_page(sh, txt):
    """Blattnummer ins Schriftfeld (Feld "Blatt"), wenn feststeht, wie viele Blaetter es werden."""
    bx, y0 = sh.w - FRAME[1] - TB_W, FRAME[3]
    sh.text(bx + 55.0 + 1.2, y0 + 8.0 + 1.6, txt, 3.5)


def _axis_aligned(R):
    return bool(np.all(np.minimum(np.abs(R), np.abs(np.abs(R) - 1.0)) < 1e-9))


def _turned(o, Rx):
    """Kopie des Objekts um seine Mitte gedreht (Rx nach der eigenen Drehung)."""
    from .geom import euler_from_matrix
    q = o.clone(new_id=True)
    R = Rx @ np.asarray(o.rot_mat(), dtype=np.float64)
    q.rot = list(euler_from_matrix(tuple(tuple(float(x) for x in r) for r in R)))
    q.touch()
    return q


def _unrot(o):
    q = o.clone(new_id=True)
    q.rot = [0.0, 0.0, 0.0]
    q.touch()
    return q


def page_plans(vis):
    """Zusatzblaetter, die schon vor dem Zeichnen feststehen: Einzelteile (mehrere Objekte) und gedrehte Teile ungedreht.
    -> [(Objekte, Untertitel, Art)]"""
    out = []
    if len(vis) >= 2:
        big = sorted(vis, key=lambda o: -float(np.prod(np.abs(np.asarray(o.size, dtype=np.float64)))))
        for o in big[:MAX_PAGES - 1]:
            if _axis_aligned(np.asarray(o.rot_mat(), dtype=np.float64)):
                out.append(([o], T('Einzelteil „%s“') % o.name, 'part'))
            else:
                out.append(([_unrot(o)], T('Einzelteil „%s“, ungedreht') % o.name, 'unrot'))
    elif len(vis) == 1 and not _axis_aligned(np.asarray(vis[0].rot_mat(), dtype=np.float64)):
        out.append(([_unrot(vis[0])], T('„%s“ ungedreht (eigene Lage, alle Maße der Merkmale)') % vis[0].name, 'unrot'))
    return out


def hidden_plans(vis, lines, have):
    """Rueckseite / Unterseite als eigenes Blatt, wenn in den Ansichten von Blatt 1 etwas nur verdeckt zu sehen ist (ein Teil)."""
    if len(vis) != 1 or have >= MAX_PAGES - 1:
        return []
    o = vis[0]
    if not _axis_aligned(np.asarray(o.rot_mat(), dtype=np.float64)):
        o = _unrot(o)
    out = []
    if lines.get('front', {}).get('hid') or lines.get('left', {}).get('hid'):
        Rz = np.array([[-1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, 1.0]])
        out.append(([_turned(o, Rz)], T('Ansicht von hinten und von rechts: Teil um 180° um z gedreht (Vorderansicht = Rückseite)'),
                    'back'))
    if lines.get('top', {}).get('hid'):
        Rx = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]])
        out.append(([_turned(o, Rx)], T('Unterseite: Teil um 180° um x gedreht (Draufsicht = Unterseite)'), 'bottom'))
    return out


def _build_page(prep, title, number, sheet, scale, hidden, material, iso):
    """Ein Blatt aus vorbereiteten Ansichten (prepare) -> (Sheet, info) oder (None, info mit 'why')."""
    dz, lines, linfo = prep
    if True:
        iso_b = bounds_of(lines.get('iso', {}), ('vis',)) if iso else None
        sheets = [q for q in SHEETS if sheet in (None, 'auto', q[0])] or [SHEETS[0]]
        if sheet in (None, 'auto'):
            sheets = list(SHEETS)
        scales = list(SCALES)
        if scale:
            scales = [float(scale)] + [q for q in SCALES if q < float(scale)]
        nh = notes_height(dz.notes)
        dmax = float(np.max(dz.ext[1] - dz.ext[0]))

        def on_sheet(name, W, H):
            """Groesster Maßstab ohne Ueberlappung auf diesem Blatt -> (Paper, Layout, Name) oder das beste mit Fehlern."""
            got, tried = None, 0
            for s in scales:
                lay = layout(dz, s, W, H, iso_b, nh)
                if lay is None:
                    continue
                P = render(dz, lay, lines, W, H, title, number, material, hidden, iso, name)
                if got is None or len(P.fails) < len(got[0].fails):
                    got = (P, lay, name)
                if not P.fails:
                    break
                tried += 1
                if tried >= 3:
                    break
            return got

        best = None
        for name, W, H in sheets:
            got = on_sheet(name, W, H)
            if got is None:
                continue
            if best is None:
                best = got
            elif (not got[0].fails and best[0].fails) or (
                    not got[0].fails and got[1]['scale'] >= 2 * best[1]['scale'] - 1e-9 and got[0].moved <= best[0].moved
                    and (best[1]['scale'] * dmax < 40.0 or (best[0].moved > 1 and best[2] == 'A4'))):
                best = got                                # groesseres Blatt: ohne Fehler, mindestens doppelter Maßstab
            else:
                break
            # gross genug und fehlerfrei (auf A4 zudem hoechstens 1 Zahl verschoben): groessere Blaetter nicht versuchen
            if not best[0].fails and best[1]['scale'] * dmax >= 40.0 and (best[0].moved <= 1 or best[2] != 'A4'):
                break
        if best is None:
            return None, dict(why=T('Passt auf kein Blatt'))
        P, lay, name = best
        mn, mx = dz.ext
        info = dict(scale=lay['scale'], scale_txt=scale_text(lay['scale']), sheet=name, size=[float(v) for v in (mx - mn)],
                    members=len(dz.mems), fails=list(P.fails), notes=note_texts(dz.notes),
                    chains={'%s/%s' % k: [num(v) for v in sorted(c.pts)] for k, c in dz.chains.items()},
                    leaders=[L.text for L in dz.leaders], angles=[A.text for A in dz.angles],
                    sections={v: '%s–%s %s = %s' % (q['letter'], q['letter'], 'xyz'[q['ax']], num(q['coord'])) for v, q in dz.sections.items()})
        P.sh.info = info
        return P.sh, info


def export(path, objs, **kw):
    """Zeichnung als PDF schreiben -> (Sheet, info mit 'bytes') oder (None, info mit 'why')."""
    sh, info = build(objs, **kw)
    if sh is None:
        return None, info
    schritt(0.88)
    info['bytes'] = dw.save_pdf(path, [sh] + list(getattr(sh, 'extra', []) or []))
    info['file'] = path
    return sh, info
